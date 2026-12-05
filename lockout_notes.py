"""The quiet helpers: the short note a new chat gets, offers to save what you said works, "don't lock this", and late answers.

What the person types is only looked at while it passes by. The one thing kept is a short name such as "sign-in"
(so the same offer never comes twice) and which files the chat changed."""
import json, os, re, time
import lockout as lo
import lockout_shell as sh

SESSIONS = lo.SETTINGS / "sessions"
OFFERED = lo.SETTINGS / "save-offers.json"
WEEK = 7 * 86400


def _save(f, d):
    try:
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_name(f"{f.name}.{os.getpid()}.tmp"); tmp.write_text(json.dumps(d), encoding="utf-8"); os.replace(tmp, f)
    except OSError:
        pass


def _session_file(sid):
    return SESSIONS / (re.sub(r"[^\w-]", "", str(sid or "none"))[:60] + ".json")


def session(sid):
    d = lo.read(_session_file(sid), {}) or {}
    return d if isinstance(d, dict) else {}


def put_session(sid, d):
    _save(_session_file(sid), d)
    try:
        for f in SESSIONS.glob("*.json"):
            if time.time() - f.stat().st_mtime > WEEK:
                f.unlink()
    except OSError:
        pass


# ---------- the note a new chat gets ----------
def project_note(cwd, how="edit"):
    """Under ten lines, and nothing at all when this project has nothing locked (it would only use up the person's AI allowance)."""
    if not lo.installed() or not cwd:
        return "", ""
    root, name = lo.project_of_path(cwd)
    if root == "_global":
        return "", ""
    r = lo.norm(root).rstrip(os.sep) + os.sep
    mine = sorted(e["path"] for e in lo.locks().values() if lo.norm(e["path"]).startswith(r))
    if not mine:
        return "", name
    few = ", ".join(os.path.relpath(p, root).replace("\\", "/") for p in mine[:5]) + (f" and {len(mine) - 5} more" if len(mine) > 5 else "")
    send = ("edit them the normal way; Lockout turns it into an exact-change request and tells you the answer" if how == "edit"
            else "send the exact change with lockout_propose_edit and wait for the answer")
    return (f"AI Code Lockout: {len(mine)} finished file(s) in {name} are locked: {few}.\n"
            f"- You can read them. To change one, {send}.\n"
            "- Never work around a lock (no copying over, renaming, deleting or permission changes).\n"
            "- Several files for one job go in one request. Say why in the user's own words.\n"
            "- Before a Git pull, merge, branch switch or stash, check it doesn't touch locked files.\n"
            "- Ask before anything goes live. If the user says not to lock a file, don't offer it."), name


def note_step(ai, project, step, text=""):
    """Tell the guard the note was really sent, or that the AI really used it. Shown under Instructions for My AI."""
    try:
        lo.send_request({"kind": "note_event", "by": ai, "project": project, "step": step, "text": text[:1500]})
    except OSError:
        pass


# ---------- answers that came after the chat stopped waiting ----------
def waiting(sid, rid, path):
    if rid:
        d = session(sid); d.setdefault("waiting", {})[rid] = path; put_session(sid, d)


def late_answers(sid):
    """Answers to this chat's earlier requests that it hasn't been told yet."""
    d = session(sid); w = d.get("waiting") or {}
    if not w:
        return ""
    ans, out = lo.state().get("answers") or {}, []
    for rid, path in list(w.items()):
        a, hops = ans.get(rid), 0
        while a and a.startswith("same as ") and hops < 5:
            a, hops = ans.get(a[8:]), hops + 1
        if a:
            out.append(f"- {path}: {lo.edit_message(a)[1]}"); del w[rid]
    if out:
        d["waiting"] = w; put_session(sid, d)
        return "AI Code Lockout: the user answered while you were busy.\n" + "\n".join(out)
    return ""


# ---------- "don't lock this file" ----------
DONT = re.compile(r"\b(?:don'?t|do not|never|stop)\s+(?:ever\s+)?(?:offer(?:ing)?\s+to\s+|try(?:ing)?\s+to\s+|ask(?:ing)?\s+(?:me\s+)?to\s+)?lock(?:ing)?\s+((?:[\w.\\/:*-]+\s*(?:,|and|or)?\s*){1,12})", re.I)


def dont_lock(text, cwd):
    """-> (files named that really exist, True when they said it without naming a file)."""
    files, vague = [], False
    if len(text or "") > 1500 or (text or "").lstrip().startswith(("<", "{")):
        return [], False                                               # pasted material, not something they said
    for m in DONT.finditer(text or ""):
        got = False
        if re.search(r"\b(out|up|down|in)\b", m.group(1), re.I):       # "don't lock me out"
            continue
        for w in re.findall(r"[\w.\\/:-]+", m.group(1)):
            w = w.rstrip(".,:")
            if "." not in w and "/" not in w and "\\" not in w:
                continue
            p = os.path.join(cwd or ".", w)
            if os.path.exists(p):
                files.append(os.path.abspath(p)); got = True
            elif "/" not in w and "\\" not in w:
                found = _find(w, cwd)
                if found:
                    files.append(found); got = True
        vague = vague or (not got and bool(re.match(r"(this|that|it|these|those)\b", m.group(1).strip(), re.I)))
    return files, vague


def _find(name, cwd, cap=6000):
    """The only file with this name in the project, or None."""
    root = lo.project_of_path(cwd)[0] if cwd else ""
    if not root or root == "_global":
        return None
    hits, n = [], 0
    for d, dirs, fs in os.walk(root):
        dirs[:] = [x for x in dirs if x not in ("node_modules", ".git", "dist", "build", ".venv", "__pycache__")]
        n += len(fs)
        hits += [os.path.join(d, f) for f in fs if f.lower() == name.lower()]
        if len(hits) > 1 or n > cap:
            break
    return os.path.abspath(hits[0]) if len(hits) == 1 else None


# ---------- "sign-in works": offer to save it ----------
NOT_YET = re.compile(r"\b(not|\w+n'?t|never|no longer|stopped|if|when|once|until|unless|whether|should|would|could|might|will|can|make sure|does|do|did|how|why|what|which|"
                     r"want|wants|need|needs|hopefully|ideally|almost|barely|kinda|sort of|sometimes|so that|till|because|like|as if|think|maybe|probably|supposed|only)\b|"
                     r"\bworks? (?:on|for|by|as|in|out|at|from|through)\b", re.I)
LEAD = r"(?:(?:ok(?:ay)?|yes|yep|yeah|great|nice|perfect|awesome|cool|sweet|wow|finally|good|thanks|thank you|and|so|now)\b[\s,]*)*"
WORKS = re.compile(r"^\s*" + LEAD + r"(?:the |my |our |your )?(?P<w>[\w'/-]+(?: [\w'/-]+){0,3}?)\s+(?:(?:is|are|now|all|both|finally|totally|just|actually)\s+)*(?:works?|working)"
                   r"(?:\s+(?:now|great|perfectly|well|again|fine|good|properly|like a charm|beautifully|correctly|as expected|too|so|really|very|just))*\s*$", re.I)
PRONOUN = {"it", "that", "this", "everything", "all", "it all", "that all", "this one", "that one"}
NOT_A_THING = {"i", "we", "you", "he", "she", "they", "who", "someone", "claude", "codex", "cursor", "lockout", "keep", "get", "make", "start", "stop", "try", "have", "let", "see",
               "test", "check", "ensure", "fix", "nothing", "none", "is", "are", "be", "been", "was", "were", "still", "to", "for"}
SAME = [{"sign", "signin", "login", "log", "auth", "signup", "account"}, {"checkout", "cart", "buy", "order", "payment", "pay"}, {"menu", "nav", "navigation", "header"},
        {"search", "find", "filter"}, {"home", "index", "landing"}, {"colors", "colour", "color", "style", "styles", "css", "theme"}, {"email", "mail", "contact"}]


def what_works(text):
    """-> ([names; "" for "it works"], True when something else in the same message is broken).
    Only short, plain statements count. Questions, wishes and "doesn't work" don't."""
    t = (text or "").strip()
    if not t or len(t) > 400 or t.startswith(("<", "{", "[")) or "```" in t:
        return [], False
    names, broken = [], False
    for c, end in re.findall(r"([^.!?;\n,]+)([.!?;\n,]*)", re.sub(r"\s+\b(?:but|however|although|though|except|and)\b\s+", ". ", t, flags=re.I)):
        c = c.strip()
        if "?" in end or not c:
            continue
        if NOT_YET.search(c) or re.search(r"\b(broken|broke|fails?|failed|wrong|crash\w*|stuck|bug\w*)\b", c, re.I):
            broken = broken or bool(re.search(r"\b(not|\w+n'?t|broken|broke|stopped|fails?|failed|wrong|crash\w*|stuck|bug\w*)\b", c, re.I))
            continue
        m = WORKS.match(c)
        if not m:
            continue
        w = m.group("w").strip().lower()
        if w.split()[0] in NOT_A_THING or w.split()[-1] in NOT_A_THING:
            continue
        names.append("" if w in PRONOUN else w[:40])
    return names, broken


def _words(s):
    ws = {w for w in re.split(r"[^a-z0-9]+", re.sub(r"([a-z])([A-Z])", r"\1 \2", s).lower()) if len(w) > 2}
    for group in SAME:
        if ws & group:
            ws = ws | group
    return ws


def changed_file(sid, path):
    """Remember that this chat changed this file (the newest 60)."""
    d = session(sid); e = d.setdefault("edits", {}); e[os.path.abspath(path)] = round(time.time())
    d["edits"] = dict(sorted(e.items(), key=lambda kv: kv[1])[-60:])
    put_session(sid, d)


def save_offer(sid, text):
    """When the person says something works: one quiet corner notice with a Save button. At most once per thing."""
    names, broken = what_works(text)
    if not names:
        return None
    d = session(sid); edits = d.get("edits") or {}
    files = [p for p in edits if os.path.isfile(p) and not sh.is_living(p) and not lo.is_secret_name(p)]
    if not files:
        return None
    name = names[0]
    if name:
        near = [p for p in files if _words(name) & _words(os.path.join(os.path.basename(os.path.dirname(p)), os.path.basename(p)))]
        if not near and (broken or len(names) > 1):
            return None                                                # some of it works, and there's no telling which files that is
        files = near or files
    elif broken:
        return None
    root = lo.project_of_path(files[-1])[0]
    r = lo.norm(root).rstrip(os.sep) + os.sep
    files = [p for p in files if lo.norm(p).startswith(r)][-12:]
    if root == "_global":
        return None
    key = lo.norm(root) + "|" + (name or "|".join(sorted(os.path.relpath(p, root).lower() for p in files)))
    done = {k: t for k, t in (lo.read(OFFERED, {}) or {}).items() if time.time() - t < 14 * 86400}
    if key in done:
        return None
    done[key] = round(time.time()); _save(OFFERED, done)
    d["edits"] = {p: t for p, t in edits.items() if p not in files}; put_session(sid, d)
    req = {"kind": "notice", "note": "save", "name": name, "project": root, "paths": files}
    lo.send_request(req)
    return req
