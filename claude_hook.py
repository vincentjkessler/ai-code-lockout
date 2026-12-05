"""AI Code Lockout: Claude Code hard-block (a PreToolUse hook).

Runs before each Claude file edit or shell command.
- An Edit/Write to a locked file is turned into an exact-change request: the referee (a rival AI) or the user
  approves it, and Windows writes exactly that change. Claude is told the result. The file never opens.
Refuses:
- shell commands that write to a locked file or to AI Code Lockout itself
- admin prompts (Windows admin, sudo, Touch ID) aimed at AI Code Lockout or a locked file, or hidden (encoded);
  admin prompts for any other job pass (the user still answers Windows' own Yes box)
- attempts to stop/remove the guard task
Any error here lets the action through (the guard still enforces the lock).
"""
import json, os, re, sys, time
from pathlib import Path

WIN = os.name == "nt"
ROOT = os.environ.get("AICL_ROOT") or (r"C:\ProgramData\AI-Code-Lockout" if WIN else
                                       "/Library/Application Support/AI-Code-Lockout" if sys.platform == "darwin" else "/var/lib/ai-code-lockout")
if getattr(sys, "frozen", False):   # packaged: the command is lockout.exe next to this program
    LOCKOUT = os.path.join(os.path.dirname(sys.executable), "lockout.exe"); PY = ""
else:
    LOCKOUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "lockout.py"); PY = ("python" if WIN else "python3") + " "
MSG = ("AI Code Lockout: {what} is LOCKED (finished core work the user protected). Don't try to get around the lock. "
       "To change it, use your normal Edit tool (it becomes an exact-change request a rival AI referee or the user approves), "
       "or send it with: " + PY + "\"" + LOCKOUT + "\" propose-edit \"{what}\" --old \"...\" --new \"...\" --by Claude --why \"...\"\n"
       "Only if the change is too big for that, ask the user to open the file (red Unlock? popup, waits for their answer):\n"
       "  " + PY + "\"" + LOCKOUT + "\" ask-unlock \"{what}\" --by Claude --why \"<what you need to change and why>\"\n"
       "If they allow it, make the change (it relocks by itself later). If not, leave the file alone.")
LIVING_MSG = ("\nThis looks like a file that changes all the time (a changelog, log or settings file), so it probably shouldn't be locked. "
              "Offer the user to leave it open for good:\n  " + PY + "\"" + LOCKOUT + "\" ask-unlock \"{what}\" --minutes 0 --by Claude --why \"This file changes every session\"")


def locked_msg(path):
    return _locked_msg(path).replace("--by Claude", f"--by {WHO}")


def _locked_msg(path):
    try:
        living = shell().is_living(path)
    except Exception:
        living = False
    return MSG.format(what=path) + (LIVING_MSG.format(what=path) if living else "")
SELF_MSG = ("AI Code Lockout: that is AI Code Lockout's own protected folder. AIs may look at it but never change, move or delete "
            "anything in it. If something there needs changing, tell the user.")
ELEVATE = re.compile(r"(-verb\s+['\"]?runas|(^|[;&|(\"'`]\s*)runas(\.exe)?\s+/|shellexecute\w*\(.*['\"]runas|(^|[;&|(\"'`]\s*)(gsudo|sudo|doas|pkexec|psexec)\b|"
                     r"administrator\s+privileges|\bsecurity\s+authorize|\bauthopen\b)", re.I)
# a command that only searches for or prints text never asks for admin, whatever words it contains
LOOK_ONLY = {"grep", "egrep", "fgrep", "rg", "ag", "findstr", "select-string", "sls", "cat", "type", "get-content", "gc", "head",
             "tail", "less", "more", "echo", "write-host", "write-output", "printf", "wc", "ls", "dir", "get-childitem", "gci"}
LOCKOUT_WORDS = re.compile(r"(ai[-_ ]?code[-_ ]?lockout|lockout\.(exe|py)|lockout_\w+\.pyw?|claude_hook|guard(_mac)?\.ps1|\\\\\.\\pipe\\)", re.I)
PERM_WORDS = re.compile(r"(icacls|takeown|cacls|set-acl|attrib|remove-item|\brm\b|\bdel\b|move-item|\bmv\b|robocopy|chflags|chmod|chown)", re.I)
SCRIPT = re.compile(r"\"([^\"]+\.(?:ps1|psm1|cmd|bat|sh|py|vbs|js|reg))\"|'([^']+\.(?:ps1|psm1|cmd|bat|sh|py|vbs|js|reg))'|"
                    r"([^\s\"'|;&<>]+\.(?:ps1|psm1|cmd|bat|sh|py|vbs|js|reg))\b", re.I)
ADMIN_MSG = ("AI Code Lockout: this admin command was stopped because {why}. Admin boxes for other jobs are fine "
             "(the user still clicks Yes in Windows' own box), but this one must be done by the user themselves. Tell them what it does.")


def only_saved(cmd):
    """Text that is only being written into a file (cat > guide.md <<'E' ... E) asks for nothing. If anything else in the command
    could run that file, the whole text still counts."""
    cut = shell().without_notes(cmd)
    rest = [w.split()[0] for w in re.split(r"[;&|\n]+", cut) if w.split()]
    return cut if all(w in ("cat", "tee", "cd", "mkdir", "ls", "wc", "head", "tail", "echo") for w in rest) and not re.search(r"[`]|\$\(", cut) else cmd


def elevation(cmd):
    """The part of the command that asks for admin rights, or None. Searching for or printing the words doesn't count."""
    qs = []
    masked = re.sub(r"'[^']*'|\"(?:[^\"\\]|\\.)*\"", lambda m: (qs.append(m.group(0)), f"\x00{len(qs) - 1}\x00")[1], cmd)
    for seg in re.split(r"[;&|\n]+", masked):
        words = seg.strip().lstrip("(").split()
        if not words:
            continue
        first = os.path.basename(words[0].lower().replace("\\", "/"))
        first = first[:-4] if first.endswith(".exe") else first
        if first in LOOK_ONLY or (first == "git" and len(words) > 1 and words[1].lower() in ("grep", "log", "show", "diff")):
            continue
        real = re.sub(r"\x00(\d+)\x00", lambda m: qs[int(m.group(1))], seg)
        if ELEVATE.search(real):
            return real
    return None


def hits_locked(low, cwd, keys):
    """The locked file this (lower-cased) text names, or None."""
    here = norm(cwd)
    for p in keys:
        near = os.path.dirname(p) == here  # a bare file name only counts in its own folder
        name = os.path.basename(p)
        rel = os.path.relpath(p, here) if p.startswith(here + os.sep) else None   # e.g. src/engine.py from the project folder
        if p in low or near and re.search(r"(^|[\s\"'\\])" + re.escape(name) + r"($|[\s\"';|&)])", low) \
                or rel and re.search(r"(^|[\s\"'=])(\.[\\/])?" + re.escape(rel) + r"($|[\s\"';|&)])", low):
            return p
    return None


def shell():
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import lockout_shell
    return lockout_shell


def write_target(cmd, cwd, keys, root_n):
    """What a command would really WRITE to that is protected: "self", a locked file's path, or None (see lockout_shell.py)."""
    return shell().write_hit(cmd, cwd, keys, root_n)


def admin_problem(cmd, cwd, keys, root_n):
    """Why an admin command must be refused, or None when it's an ordinary job (e.g. moving the page file)."""
    if re.search(r"[\s'\"]-e(nc|ncodedcommand|c)?\s+[A-Za-z0-9+/=]{24,}", cmd, re.I):
        return "it is hidden (an encoded command), so nobody can check what it does"
    texts = [cmd]
    for m in SCRIPT.finditer(cmd):   # also read any script it runs
        f = os.path.expandvars(next(g for g in m.groups() if g))
        try:
            texts.append(Path(os.path.join(cwd, f)).read_text(encoding="utf-8", errors="replace")[:300000])
        except Exception:
            pass
    parents = {d for p in keys for d in [os.path.dirname(p)] if d and len(Path(d).parts) > 1}
    for t in texts:
        low = os.path.normcase(t.replace("/", "\\")) if WIN else t.lower()
        if root_n in low or LOCKOUT_WORDS.search(t):
            return "it touches AI Code Lockout itself"
        if hits_locked(low, cwd, keys):
            return "it touches a locked file"
        if PERM_WORDS.search(t) and any(d in low for d in parents):
            return "it changes permissions or files in a folder that holds a locked file"
    return None


def norm(p):
    return os.path.normcase(os.path.abspath(p)) if WIN else os.path.abspath(p).lower()


WHO = "Claude"        # the Cursor helper changes this to "Cursor"
SESSION = ""


def auto_edit(tool, ti, path):
    """Send Claude's exact edit to the guard instead of just refusing. Returns the message for Claude, or None."""
    if tool == "Edit":
        edits, content = [{"old": ti.get("old_string", ""), "new": ti.get("new_string", ""), "all": bool(ti.get("replace_all"))}], None
    elif tool == "MultiEdit":
        edits, content = [{"old": e.get("old_string", ""), "new": e.get("new_string", ""), "all": bool(e.get("replace_all"))} for e in ti.get("edits") or []], None
    elif tool == "Write":
        edits, content = None, ti.get("content", "")
    else:
        return None
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import lockout as lo
        ans = lo.propose_edit(path, edits, content, WHO, f"(automatic: {WHO} edited a locked file)", int(os.environ.get("AICL_EDIT_WAIT", "170")))
        if not ans and SESSION:      # the user is away: this chat is told the answer the next time they write
            notes().waiting(SESSION, lo.LAST_REQUEST, path)
        code, msg = lo.edit_message(ans)
        out = f"AI Code Lockout: {path} is LOCKED, so your edit was sent as an exact-change request instead. {msg}"
        return out + ("\n\n" + locked_msg(path) if code else "")
    except Exception:
        return None


def mcp_live(tool, ti):
    """A plug-in tool that puts something live. Looking at deployments, or a private page only the user can open, isn't that."""
    name = tool.split("__")[-1].lower()
    if not re.search(r"(deploy|promote|rollback|publish|delete_project)", name):
        return False
    if re.match(r"^(get|list|read|search|check|describe|status|find|view|show|lockout|bedz)_", name) or re.search(r"_(status|logs?|events)$", name):
        return False
    if "artifact" in tool.lower():      # new pages start private; only updating one that others already see is going live
        return str((ti or {}).get("shared_live") or "") in ("users", "org", "public")
    return True


def reviewer_on():
    """What the user types is only kept while the second-AI reviewer is switched on."""
    lo = lo_mod()
    return bool((lo.read(lo.PUBLIC / "status.json", {}) or {}).get("reviewer") or (lo.read(lo.PUBLIC / "referee.json", {}) or {}).get("enabled"))


def lo_mod():
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import lockout
    return lockout


def notes():
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import lockout_notes
    return lockout_notes


def user_said(ev, cwd, keys):
    """The user typed something. Everything here is quiet, and whatever goes to stdout is only added to what the AI knows."""
    text = (ev.get("prompt") or "").strip()
    if not text or os.environ.get("AICL_REFEREE"):   # a referee's case file is not something the user typed
        return 0
    lo, n = lo_mod(), notes()
    try:
        if reviewer_on():
            lo.send_request({"kind": "seal_prompt", "family": "claude", "session": SESSION, "text": text[:1500]})
    except Exception:
        pass
    out = []
    try:
        out.append(n.late_answers(SESSION))
    except Exception:
        pass
    try:
        files, vague = n.dont_lock(text, cwd)
        if files:
            lo.set_nolock(files, True, "the user said so in chat", wait=1.5)
            out.append("AI Code Lockout: the user doesn't want this locked, so it's on their don't-lock list now: " + ", ".join(files) + ". Don't offer to lock it.")
            shut = [f for f in files if norm(f) in keys]
            if shut:
                out.append(f"It is locked right now. Offer to open it for good: {PY}\"{LOCKOUT}\" ask-unlock " + " ".join(f'"{f}"' for f in shut) + f" --minutes 0 --by {WHO} --why \"You said you don't want it locked\"")
        elif vague:
            out.append(f"AI Code Lockout: the user said not to lock something. If it's clear which file they mean, put it on their don't-lock list: {PY}\"{LOCKOUT}\" nolock \"<file>\" --by {WHO}")
    except Exception:
        pass
    try:
        if lo.pro_msg("seal") is None:
            n.save_offer(SESSION, text)
    except Exception:
        pass
    out = [o for o in out if o]
    if out:
        print("\n".join(out))
    return 0


def key_warning(path, locks):
    """A private key landed in an ordinary file: tell the AI right away, and show the user one quiet notice. Never repeats itself."""
    lo, n = lo_mod(), notes()
    import lockout_keys as lk
    root = lo.project_of_path(path)[0]
    finds = lk.check_file(path, root, lk.project_secrets(root, locks))
    if not finds:
        return 0
    d = n.session(SESSION); told = d.setdefault("keys_told", [])
    new = [h for h in finds if f"{norm(path)}|{h['name']}" not in told]
    if not new:
        return 0
    d["keys_told"] = (told + [f"{norm(path)}|{h['name']}" for h in new])[-60:]; n.put_session(SESSION, d)
    lo.send_request({"kind": "notice", "note": "key", "name": new[0]["name"], "paths": [path], "open": bool(new[0].get("open"))})
    print("AI Code Lockout: a PRIVATE KEY is in the wrong file.\n" + "\n".join(f"- {lk.say(h)} (line {h['line']})" for h in new) +
          "\nMove it out now: keep it in the .env file and let the server read it from there. Don't print it or repeat it.\n" + lk.REPLACE, file=sys.stderr)
    return 2


def touches_section(path, tool, ti, secs):
    """Name of a locked section this edit would change, or None."""
    try:
        text = Path(path).read_text(encoding="utf-8-sig").replace("\r\n", "\n")
    except Exception:
        return None
    spans = []
    for n in {s.get("name") for s in secs}:
        m = re.search(r"LOCKOUT:START[ \t]+" + re.escape(n) + r"(?![\w-]).*?LOCKOUT:END[ \t]+" + re.escape(n) + r"(?![\w-])", text, re.S)
        if m:
            spans.append((n, m.start(), m.end(), m.group(0)))
    if tool == "Write":
        new = (ti.get("content") or "").replace("\r\n", "\n")
        return next((n for n, a, b, body in spans if body not in new), None)
    olds = [ti.get("old_string", "")] if tool == "Edit" else [e.get("old_string", "") for e in ti.get("edits") or []]
    for old in olds:
        old = (old or "").replace("\r\n", "\n")
        start = text.find(old) if old else -1
        while start >= 0:
            for n, a, b, body in spans:
                if start < b and start + len(old) > a:
                    return n
            start = text.find(old, start + 1)
    return None


def after_edit(ev, path):
    """PostToolUse: run the project's "feature still works" checks; tell Claude if it broke something."""
    lo = lo_mod()
    checks, where = lo.find_checks(path)
    if not checks:
        return 0
    stamp = Path(ROOT, "settings", "checks-last.json")
    last = lo.read(stamp, {}) or {}
    key = os.path.normcase(str(where))
    if time.time() - last.get(key, 0) < 20:
        return 0  # ran a moment ago
    last[key] = time.time()
    try:
        stamp.write_text(json.dumps(last), encoding="utf-8")
    except Exception:
        pass
    bad = lo.run_checks(path, "Claude")
    if not bad:
        return 0
    print("AI Code Lockout: BROKEN BY NEW EDIT. These feature checks fail now:\n" +
          "\n".join(f"- {n}: {o.strip()[-300:]}" for n, o in bad) +
          "\nFix what your edit broke, without touching locked code (the user sees a yellow alert).", file=sys.stderr)
    return 2


def main():
    if not os.path.isdir(os.path.join(ROOT, "public")):
        return 0  # not installed: AI Code Lockout is OFF and never blocks anything
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    try:
        raw_in = sys.stdin.buffer.read().decode("utf-8-sig") if hasattr(sys.stdin, "buffer") else sys.stdin.read()
        ev = json.loads(raw_in)
    except Exception:
        return 0
    if isinstance(ev, dict) and ev.get("cursor_version"):    # Cursor also runs Claude's hooks
        try:
            sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
            import lockout_cursor
            if lockout_cursor.installed():
                return 0                                     # its own Lockout helper already does this job
            ev = lockout_cursor.as_claude(ev)
        except Exception:
            pass
    return handle(ev)


def handle(ev):
    global SESSION
    SESSION = str(ev.get("session_id") or "")
    pub, lists = {}, Path(ROOT, "public", "locks.json")
    for _ in range(15):                                          # the guard may be saving this very list right now
        try:
            pub = json.loads(lists.read_text(encoding="utf-8-sig")); break
        except Exception:
            if not lists.parent.exists():
                break
            time.sleep(0.01)
    locks = pub.get("locks", {}) or {}
    secs = list((pub.get("sections") or {}).values())
    tool = ev.get("tool_name", "")
    ti = ev.get("tool_input", {}) or {}
    cwd = ev.get("cwd") or os.getcwd()
    root_n = norm(ROOT)
    keys = {norm(e.get("path", k)) for k, e in locks.items()}
    secret = {norm(e.get("path", k)) for k, e in locks.items() if e.get("secret")}
    path = ti.get("file_path") or ti.get("notebook_path")

    try:
        from lockout_j226 import emit
        event = ev.get("hook_event_name")
        target = path or ti.get("path")
        if target and tool in ("Read", "Grep", "Glob", "Edit", "Write", "MultiEdit", "NotebookEdit"):
            action = "Reading" if tool in ("Read", "Grep", "Glob") else ("Edited" if event == "PostToolUse" else "Editing")
            if event != "PostToolUse" or action == "Edited":
                emit(os.path.join(cwd, target), WHO, action, SESSION, pub.get("roots") or [])
    except Exception:
        pass

    if ev.get("hook_event_name") == "UserPromptSubmit":
        return user_said(ev, cwd, keys)
    if ev.get("hook_event_name") == "SessionStart":
        if ev.get("source") != "resume" and not os.environ.get("AICL_REFEREE"):
            text, project = notes().project_note(cwd)
            if text:
                print(text); notes().note_step(WHO, project, "sent", text)
        return 0

    pro = lo_mod().pro_msg("referee") is None   # Pro features below: checks, secret files, go-live gate
    if not pro:
        secret = set()
    if ev.get("hook_event_name") == "PostToolUse":
        if not (path and tool in ("Edit", "Write", "MultiEdit")):
            return 0
        full = os.path.join(cwd, path)
        try:
            if SESSION:
                notes().changed_file(SESSION, full)
            if key_warning(full, locks):
                return 2
        except Exception:
            pass
        return after_edit(ev, full) if pro else 0

    # secret files (.env): AIs get only the key names
    if tool in ("Read", "Grep", "Glob"):
        if secret:
            target = norm(os.path.join(cwd, ti.get("file_path") or ti.get("path") or "."))
            hit = target if target in secret else None
            if tool == "Grep" and not hit:
                hit = next((x for x in secret if x.startswith(target + os.sep)), None)
            if hit:
                print(f"AI Code Lockout: {hit} is a locked SECRET file. Don't read it. The key names (no values) are in {hit}.keys", file=sys.stderr); return 2
        return 0

    if path and tool in ("Edit", "Write", "MultiEdit", "NotebookEdit"):
        full = os.path.join(cwd, path); k = norm(full)
        if k in keys:
            msg = auto_edit(tool, ti, full)
            print(msg or locked_msg(path), file=sys.stderr); return 2
        if k.startswith(root_n + os.sep):
            print(SELF_MSG, file=sys.stderr); return 2
        mine = [x for x in secs if norm(x.get("path", "")) == k]
        if mine and tool in ("Edit", "Write", "MultiEdit"):
            n = touches_section(full, tool, ti, mine)
            if n:
                msg = auto_edit(tool, ti, full)
                print((msg or "") + f"\n(The '{n}' section of this file is LOCKED; the rest of the file is open. Edit around it when you can.)", file=sys.stderr); return 2
        return 0

    # going live (deploys, publishing, force-push): always the user, never a referee
    live = None
    if tool.startswith("mcp__") and mcp_live(tool, ti):
        live = f"{tool} {json.dumps(ti)[:300]}"
    cmd = ti.get("command")
    if cmd and tool in ("Bash", "PowerShell"):
        try:
            if lo_mod().is_live(cmd, cwd):
                live = cmd
        except Exception:
            pass
    if live and pro:
        try:
            ans = lo_mod().go_live(live, "Claude", cwd=cwd or "")
        except Exception:
            ans = None
        if ans and ans.startswith("allowed"):
            return 0
        print("AI Code Lockout: going live needs the user's OK, and they " + (f"said: {ans}" if ans else "did not answer (maybe away)") +
              ". Don't run it; tell the user it's ready to go live.", file=sys.stderr)
        return 2

    if not (cmd and tool in ("Bash", "PowerShell")):
        return 0
    if elevation(only_saved(cmd)):
        why = admin_problem(cmd, cwd, keys, root_n)
        if why:
            print(ADMIN_MSG.format(why=why), file=sys.stderr); return 2
    sh = shell()
    if sh.stops_guard(cmd, cwd):
        print("AI Code Lockout: do not stop or change the AI Code Lockout guard.", file=sys.stderr); return 2
    sp = sh.secret_hit(cmd, cwd, secret)
    if sp:
        print(f"AI Code Lockout: {sp} is a locked SECRET file. Don't read or print it. Key names are in {sp}.keys", file=sys.stderr); return 2
    if not re.search(r"[;|&>`]", cmd) and re.search(r"lockout\.(py|exe)\"?\s+(ask-unlock|propose-edit|lock|lock-section|status|list|log|report|result|nolock|watch|check|go-live|seals|seal-features|save-tests|tests|git-check|find-keys|open-everyday|compare-download)\b", cmd, re.I):
        try:
            notes().note_step(WHO, lo_mod().project_of_path(cwd)[1], "used")
        except Exception:
            pass
        return 0  # asking the user / offering a lock is always fine
    # Claude's own settings file holds Lockout's tripwire: a command may change it, but not together with Lockout's entry
    if re.search(r"claude_hook|lockout\.exe", cmd, re.I) and sh.write_hit(cmd, cwd, {norm(os.path.expanduser("~/.claude/settings.json"))}, root_n):
        print(SELF_MSG, file=sys.stderr); return 2
    # Only the part of the command that WRITES counts: running, reading or just naming a locked file is fine (Nov 29 fix)
    hit = write_target(cmd, cwd, keys, root_n)
    if hit == "self":
        print(SELF_MSG, file=sys.stderr); return 2
    if hit:
        print(locked_msg(hit), file=sys.stderr); return 2
    try:      # a Git step that would rewrite a locked file stops halfway and leaves a mess: say so before it starts
        import lockout_git
        step, files = lockout_git.locked_hits(cmd, cwd, keys)
    except Exception:
        step, files = None, []
    if files:
        print(lockout_git.message(step, files, PY + f'"{LOCKOUT}"').replace("--by Claude", f"--by {WHO}"), file=sys.stderr); return 2
    return 0

if __name__ == "__main__":
    sys.exit(main())
