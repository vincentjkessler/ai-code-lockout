"""Cursor (now also called Grok Build): the same quiet helper Claude Code has.

Cursor asks this program before a tool runs. A change to a locked file becomes an exact-change request, secret files stay
unread, going live asks the person, and a Git step that would hit a locked file is stopped before it starts.
The answer Cursor gets is always allow or deny, never "ask": only Lockout's own popup asks the person.

  lockout.exe cursor-hook                      (Cursor runs this and passes the details in)
  lockout_mcp_setup.py add/remove              (puts the entry in ~/.cursor/hooks.json, or takes it out again)
"""
import contextlib, io, json, os, re, shutil, sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
MARK = re.compile(r"cursor-hook|lockout_cursor\.py", re.I)
EVENTS = {"preToolUse": ("", 200), "postToolUse": ("Write|Shell", 120), "beforeSubmitPrompt": ("", 10), "sessionStart": ("", 10)}
NAMES = {"pretooluse": "PreToolUse", "posttooluse": "PostToolUse", "beforesubmitprompt": "UserPromptSubmit", "sessionstart": "SessionStart"}
TOOLS = {"shell": "Bash", "bash": "Bash", "powershell": "PowerShell", "read": "Read", "grep": "Grep", "glob": "Glob", "write": "Write", "edit": "Edit",
         "strreplace": "Edit", "multiedit": "MultiEdit", "delete": "Delete"}


def hooks_file():
    return Path(os.environ.get("AICL_HOME") or Path.home()) / ".cursor" / "hooks.json"


def _load(f):
    try:
        t = f.read_text(encoding="utf-8-sig")
        d = json.loads(t) if t.strip() else {}
        return d if isinstance(d, dict) and isinstance(d.get("hooks", {}), dict) else None
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        return None


def installed():
    d = _load(hooks_file()) or {}
    return any(MARK.search(str(h.get("command", ""))) for h in (d.get("hooks") or {}).get("preToolUse") or [] if isinstance(h, dict))


def _strip(d):
    hooks = d.get("hooks") or {}
    for ev in list(hooks):
        if isinstance(hooks[ev], list):
            hooks[ev] = [h for h in hooks[ev] if not (isinstance(h, dict) and MARK.search(str(h.get("command", ""))))]
            if not hooks[ev]:
                del hooks[ev]
    return hooks


def _save(f, d):
    bak = f.with_name(f.name + ".before-aicl-install")
    if f.exists() and not bak.exists():
        shutil.copy2(f, bak)
    tmp = f.with_name(f.name + ".aicl-tmp"); tmp.write_text(json.dumps(d, indent=2), encoding="utf-8"); os.replace(tmp, f)


def add(server):
    """server: lockout.exe, or any file in the folder this module sits in. Other people's entries are never touched."""
    f = hooks_file()
    if not f.parent.exists():
        return None
    d = _load(f)
    if d is None:
        return f"Cursor helper: skipped (couldn't read {f.name}; nothing was changed)"
    if os.name == "nt":                      # Cursor runs this line through PowerShell
        cmd = f'& "{server}" cursor-hook' if str(server).lower().endswith(".exe") else f'& python "{Path(server).parent / "lockout_cursor.py"}"'
    else:
        cmd = f'/usr/bin/python3 -I "{Path(server).parent / "lockout_cursor.py"}"'
    hooks = _strip(d)
    for ev, (matcher, timeout) in EVENTS.items():
        # not failClosed: if Lockout is ever missing, Cursor just carries on. Windows still refuses changes to locked files.
        hooks.setdefault(ev, []).append({"command": cmd, "timeout": timeout, **({"matcher": matcher} if matcher else {})})
    d["hooks"] = hooks; d.setdefault("version", 1)
    _save(f, d)
    return "Cursor helper: added"


def remove():
    f = hooks_file(); d = _load(f)
    if not d or not MARK.search(json.dumps(d)):
        return None
    d["hooks"] = _strip(d)
    if not d["hooks"] and set(d) <= {"hooks", "version"}:
        f.unlink()
    else:
        _save(f, d)
    return "Cursor helper: removed"


def _path(p):
    p = str(p or "")
    return re.sub(r"^/([A-Za-z]):", r"\1:", p) if os.name == "nt" else p


def as_claude(ev):
    """Cursor's description of what's about to happen, in the shape the Claude helper already understands."""
    ti = ev.get("tool_input")
    if isinstance(ti, str):
        try:
            ti = json.loads(ti)
        except ValueError:
            ti = {}
    ti = dict(ti or {})
    roots = ev.get("workspace_roots") or []
    cwd = _path(ti.get("working_directory") or ev.get("cwd") or (roots[0] if roots else "") or os.getcwd())
    tool = str(ev.get("tool_name") or "")
    name = TOOLS.get(tool.lower().replace("_", ""), tool)
    p = _path(ti.get("file_path") or ti.get("path") or ti.get("target_file") or "")
    if name in ("Write", "Edit", "MultiEdit", "Read", "Delete") and p:
        ti["file_path"] = p
    if name == "Write":
        for k in ("content", "contents", "file_text", "code_edit"):
            if isinstance(ti.get(k), str) and k != "code_edit":
                ti["content"] = ti[k]; break
        else:
            if ti.get("edits"):
                name = "MultiEdit"
            elif "old_string" in ti:
                name = "Edit"
            elif not ti.get("content"):
                name = "NotebookEdit"           # only part of the new text is known: refuse it and say how to ask, never guess
    if name == "Delete" and p:
        name, ti = "Bash", {"command": f'rm "{p}"' if os.name != "nt" else 'rm "' + p.replace("\\", "/") + '"'}
    if tool.upper().startswith("MCP:"):
        name = "mcp__cursor__" + tool[4:].strip()
    event = str(ev.get("hook_event_name") or "")
    return {**ev, "hook_event_name": NAMES.get(event.lower(), event), "session_id": ev.get("conversation_id") or ev.get("session_id") or "",
            "tool_name": name, "tool_input": ti, "cwd": cwd}


def _run(ev):
    import claude_hook as H
    H.WHO = "Cursor"
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = H.handle(ev)
    return code, out.getvalue().strip(), err.getvalue().strip()


def answer(raw):
    """-> what Cursor is told."""
    import claude_hook as H
    if not os.path.isdir(os.path.join(H.ROOT, "public")):
        return {}                                            # Lockout isn't installed: never in the way
    ev = as_claude(raw)
    kind = ev["hook_event_name"]
    try:
        code, out, err = _run(ev)
    except Exception as e:
        if kind != "PreToolUse" or not _locked_here(ev["cwd"]):
            return {"permission": "allow"} if kind == "PreToolUse" else {}
        return {"permission": "deny", "user_message": "AI Code Lockout couldn't check this step, so it was stopped. Try again.",
                "agent_message": f"AI Code Lockout hit a problem while checking this ({type(e).__name__}). Try once more; if it keeps happening, tell the user."}
    n = H.notes()
    if kind == "PreToolUse":
        if code != 2:
            return {"permission": "allow"}
        return {"permission": "deny", "user_message": (err.splitlines() or ["AI Code Lockout stopped this."])[0][:220], "agent_message": err}
    if kind == "SessionStart":
        return {"additional_context": out} if out else {}
    if kind == "UserPromptSubmit":                           # Cursor can't add to what was typed, so Cursor hears it after its next step
        if out:
            d = n.session(ev["session_id"]); d["say"] = out[:4000]; n.put_session(ev["session_id"], d)
        return {"continue": True}
    if kind == "PostToolUse":
        d = n.session(ev["session_id"]); say = d.pop("say", "")
        if say:
            n.put_session(ev["session_id"], d)
        text = "\n".join(x for x in (say, err if code == 2 else "") if x)
        return {"additional_context": text} if text else {}
    return {}


def _locked_here(cwd):
    try:
        import lockout as lo
        root = lo.norm(lo.project_of_path(cwd)[0]).rstrip(os.sep) + os.sep
        return any(lo.norm(e["path"]).startswith(root) for e in lo.locks().values())
    except Exception:
        return False


def main():
    try:
        raw = json.loads(sys.stdin.buffer.read().decode("utf-8-sig"))
    except Exception:
        raw = None
    try:
        res = answer(raw) if isinstance(raw, dict) else {}
    except Exception:
        res = {}
    sys.stdout.buffer.write(json.dumps(res).encode("ascii")); sys.stdout.flush()
    return 0


if __name__ == "__main__":
    if sys.argv[1:2] == ["add"] or sys.argv[1:2] == ["remove"]:
        print((add(os.path.abspath(__file__)) if sys.argv[1] == "add" else remove()) or "Cursor isn't on this computer.")
    else:
        sys.exit(main())
