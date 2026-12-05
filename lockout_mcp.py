"""AI Code Lockout MCP server (stdio, no extra packages).

Gives any MCP-capable AI (Claude Code, Codex, Antigravity, Cursor, Claude/ChatGPT desktop...) native tools:
  lockout_status        what's locked, and whether protection is on
  lockout_propose_edit  the RIGHT way to change a locked file: send the exact change; Windows writes it only if approved
  lockout_ask_unlock    open a whole locked file for a while (only when the change is too big to describe)
  lockout_offer_lock    offer a finished CORE file for locking (green popup)

Add it to an AI:  python <this folder>\\lockout_mcp.py   (the installer does this for Claude Code and Codex)
"""
import json, os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lockout as lo

AI_NAME = os.environ.get("AICL_AI", "")
PRETTY_CLIENTS = {
    "claude-code": "Claude Code", "claude-ai": "Claude", "claude-desktop": "Claude",
    "cursor": "Cursor", "cursor-vscode": "Cursor", "windsurf": "Windsurf",
    "antigravity": "Antigravity", "gemini-cli": "Gemini", "codex": "Codex", "codex-cli": "Codex",
}
TOOLS = [
    {"name": "lockout_health", "description": "Read whether Lockout is installed and whether the Guard is watching.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "lockout_list_seals", "description": "List saved seals for one exact project folder. Metadata only, with no file contents or restore action.",
     "inputSchema": {"type": "object", "required": ["project"], "properties": {"project": {"type": "string"}}}},
    {"name": "lockout_status", "description": "List files protected by AI Code Lockout (locked = no AI may change them). Check before editing core files.",
     "inputSchema": {"type": "object", "properties": {"folder": {"type": "string", "description": "only show locks under this folder"}}}},
    {"name": "lockout_propose_edit",
     "description": "Change a LOCKED file by sending the exact change. The file stays locked; if a rival AI referee or the user approves, Windows writes exactly this "
                    "change. Waits for the answer (up to ~3 min). Use edits (old/new text, old must appear once) or content (whole new file).",
     "inputSchema": {"type": "object", "required": ["path", "why"], "properties": {
         "path": {"type": "string"}, "why": {"type": "string", "description": "what the user asked for, in their words if possible"},
         "edits": {"type": "array", "items": {"type": "object", "required": ["old", "new"], "properties": {
             "old": {"type": "string"}, "new": {"type": "string"}, "all": {"type": "boolean"}}}},
         "content": {"type": "string"}, "by": {"type": "string"}, "chat": {"type": "string", "description": "your conversation's title"}}}},
    {"name": "lockout_ask_unlock",
     "description": "Ask the user to open one or more locked files for a while (bundled checkmark popup). Prefer lockout_propose_edit. Waits up to 3 min.",
     "inputSchema": {"type": "object", "required": ["paths", "why"], "properties": {
         "paths": {"type": "array", "items": {"type": "string"}}, "why": {"type": "string"}, "minutes": {"type": "integer"},
         "lease_feature": {"type": "string", "description": "optional feature name: automatically relocks these files when that feature is saved"},
         "by": {"type": "string"}, "chat": {"type": "string"}}}},
    {"name": "lockout_offer_lock",
     "description": "Offer a FINISHED CORE file (foundation nobody should need to revisit) for locking. Not for work in progress. Doesn't wait.",
     "inputSchema": {"type": "object", "required": ["paths", "note"], "properties": {
         "paths": {"type": "array", "items": {"type": "string"}}, "note": {"type": "string", "description": "why it's core / what it must keep doing"},
         "by": {"type": "string"}, "chat": {"type": "string"}}}},
    {"name": "lockout_lock_section",
     "description": "Offer to lock just PART of a file (finished code next to unfinished work). Give the line range; markers are added for you.",
     "inputSchema": {"type": "object", "required": ["path", "name"], "properties": {
         "path": {"type": "string"}, "name": {"type": "string", "description": "short name, e.g. magnifier"},
         "lines": {"type": "string", "description": "e.g. 120-180 (leave out if LOCKOUT:START/END markers are already there)"},
         "note": {"type": "string"}, "by": {"type": "string"}, "chat": {"type": "string"}}}},
    {"name": "lockout_seal_features",
     "description": "When features WORK (tested), offer to seal each one: a protected snapshot of just that feature's files, with labels so the "
                    "user can filter them. Send all working features of a project in one call; the user approves the batch with one key. "
                    "Later, a broken feature can be rewound alone.",
     "inputSchema": {"type": "object", "required": ["project", "features"], "properties": {
         "project": {"type": "string", "description": "the project folder"},
         "features": {"type": "array", "items": {"type": "object", "required": ["name", "files"], "properties": {
             "name": {"type": "string", "description": "plain name, e.g. 'One-key popups'"},
             "files": {"type": "array", "items": {"type": "string"}, "description": "files that make it work (relative to the project)"},
             "about": {"type": "string", "description": "one plain sentence: what it does"},
             "importance": {"type": "string", "enum": list(lo.FEATURE_LABELS["importance"])},
             "role": {"type": "string", "enum": list(lo.FEATURE_LABELS["role"]), "description": "core = the product itself; supporting = helps a core feature; dependency = others rely on it"},
             "power": {"type": "string", "enum": list(lo.FEATURE_LABELS["power"]), "description": "how much breaks if this goes wrong"},
             "proof": {"type": "string", "enum": list(lo.FEATURE_LABELS["proof"])},
             "check": {"type": "string", "description": "command that proves it works, e.g. python tests/test_login.py"},
             "depends_on": {"type": "array", "items": {"type": "string"}, "description": "names of other features it needs"}}}},
         "lock": {"type": "boolean", "description": "also lock the files (default false)"},
         "by": {"type": "string"}, "chat": {"type": "string"}}}},
    {"name": "lockout_save_tests",
     "description": "After you test something, write it down so the person can read it in Lockout next to the project's saved copies. Use plain everyday words, "
                    "with the steps you really did. Say honestly what you did not test. It is shown as what you say, not as proof.",
     "inputSchema": {"type": "object", "required": ["project", "tests"], "properties": {
         "project": {"type": "string", "description": "the project folder"},
         "tests": {"type": "array", "items": {"type": "object", "required": ["part", "question", "outcome"], "properties": {
             "part": {"type": "string", "description": "the part of the app, e.g. Checkout"},
             "question": {"type": "string", "description": "what you wanted to know, e.g. Does the total include tax?"},
             "steps": {"type": "array", "items": {"type": "string"}, "description": "how you tested it, one plain step each"},
             "result": {"type": "string", "description": "what happened"},
             "outcome": {"type": "string", "enum": ["passed", "failed", "not tested"]},
             "not_tested": {"type": "array", "items": {"type": "string"}, "description": "what this didn't cover"},
             "try_it": {"type": "array", "items": {"type": "string"}, "description": "how the person can try it, one click or tap per step"},
             "check": {"type": "string", "description": "name of a check in .lockout.json that Lockout can run itself, if there is one"}}}},
         "by": {"type": "string"}}}},
    {"name": "lockout_go_live",
     "description": "REQUIRED before anything that goes live: deploy to production, publish a package, force-push, deleting branches or folders. "
                    "Asks the user (only they can say yes). Waits up to ~3 min. Run the command only if allowed.",
     "inputSchema": {"type": "object", "required": ["command"], "properties": {"command": {"type": "string"}, "project": {"type": "string", "description": "the project folder this is for"}, "by": {"type": "string"}, "chat": {"type": "string"}}}},
    {"name": "lockout_check",
     "description": "Run the project's 'feature still works' checks (from .lockout.json) after your edits. If one fails, fix what you broke.",
     "inputSchema": {"type": "object", "required": ["path"], "properties": {"path": {"type": "string"}, "by": {"type": "string"}}}},
    {"name": "lockout_git_check",
     "description": "Before a Git pull, merge, branch switch, stash, rebase or reset: would it change a locked file and stop halfway? Changes nothing.",
     "inputSchema": {"type": "object", "required": ["command", "folder"], "properties": {"command": {"type": "string", "description": "e.g. git pull"}, "folder": {"type": "string"}}}},
    {"name": "lockout_result",
     "description": "What happened to your last request for a file (e.g. after a write failed with permission denied).",
     "inputSchema": {"type": "object", "required": ["path"], "properties": {"path": {"type": "string"}}}},
]


LATE = {}        # requests the user hadn't answered when this chat stopped waiting


def late():
    """Answers that came in since: told once, with the next thing this chat asks Lockout."""
    if not LATE:
        return ""
    ans, out = lo.state().get("answers") or {}, []
    for rid, path in list(LATE.items()):
        if ans.get(rid):
            out.append(f"- {path}: {lo.edit_message(ans[rid])[1]}"); del LATE[rid]
    return "The user answered an earlier request:\n" + "\n".join(out) + "\n\n" if out else ""


def project_note():
    """A few lines about this project's locks, unless this AI already gets them from its own helper."""
    try:
        import lockout_cursor, lockout_notes
        if AI_NAME.startswith("Claude Code") or AI_NAME == "Cursor" and lockout_cursor.installed():
            return ""
        text, project = lockout_notes.project_note(os.getcwd(), "ask")
        if text:
            lockout_notes.note_step(AI_NAME or "An AI", project, "sent", text)
        return "\n\n" + text if text else ""
    except Exception:
        return ""


def call(name, a):
    if name == "lockout_health":
        installed = lo.installed()
        return json.dumps({"installed": bool(installed), "guardOn": bool(installed and lo.guard_on())})
    if not lo.installed():
        return "AI Code Lockout is not installed (protection is OFF). Edit normally."
    by = a.get("by") or AI_NAME
    try:
        from lockout_j226 import emit
        action = {"lockout_propose_edit":"Editing", "lockout_ask_unlock":"Blocked", "lockout_check":"Testing", "lockout_result":"Reading"}.get(name)
        if action:
            for path in (a.get("paths") or ([a["path"]] if a.get("path") else [])):
                emit(path, by, action, a.get("chat", ""))
    except Exception:
        pass
    if name == "lockout_list_seals":
        project = str(a["project"]).strip()
        if not project or not os.path.isabs(project):
            raise ValueError("Pick the full path to one project folder.")
        own = lo.norm(project)
        seals = [seal for seal in (lo.state().get("seals") or {}).values()
                 if seal.get("root") and lo.norm(seal["root"]) == own]
        fields = ("id", "name", "count", "time", "kind", "importance", "role", "power", "proof")
        metadata = [{field: seal[field] for field in fields if field in seal} for seal in seals]
        return json.dumps(sorted(metadata, key=lambda seal: str(seal.get("time", "")), reverse=True))
    if name == "lockout_save_tests":
        import lockout_tests
        msg, problems = lockout_tests.save(a["project"], a.get("tests"), by)
        return msg + ("\nLeft out: " + "; ".join(problems) if problems else "")
    if name == "lockout_status":
        f = lo.norm(a["folder"]) if a.get("folder") else ""
        rows = [f"LOCKED  {e['path']}" + (f"  ({e['note']})" if e.get("note") else "") for e in lo.locks().values() if lo.norm(e["path"]).startswith(f)]
        rows += [f"OPEN for a while  {e['path']}" for e in lo.temp_unlocked().values() if lo.norm(e["path"]).startswith(f)]
        return ("Guard ON. " if lo.guard_on() else "Guard OFF. ") + (f"{len(rows)} file(s):\n" + "\n".join(rows) if rows else "Nothing locked here.")
    if name == "lockout_git_check":
        import lockout_git
        step, hits = lockout_git.locked_hits(a["command"], a["folder"], {lo.norm(e["path"]) for e in lo.locks().values()})
        return lockout_git.message(step, hits, lo.cli_cmd()).replace("--by Claude", f"--by {by or 'AI'}") if hits else "That Git step doesn't touch any locked file. Go ahead."
    if name == "lockout_propose_edit":
        content = a.get("content")
        if content is None and not a.get("edits"):
            return "Give edits (old/new) or content."
        ans = lo.propose_edit(a["path"], a.get("edits"), content, by, a.get("why", ""), 170, a.get("chat", ""))
        if not ans:
            LATE[lo.LAST_REQUEST] = a["path"]
        return lo.edit_message(ans)[1]
    if name == "lockout_ask_unlock":
        extra_u = {"lease_feature": a["lease_feature"]} if a.get("lease_feature") else {}
        ans, _ = lo.ask("ask_unlock", a["paths"], by, a.get("why", ""), a.get("minutes", 60), wait=170, chat=a.get("chat", ""), **extra_u)
        if ans and ans.startswith("allowed"):
            return f"The user {ans}. Make the change; it relocks by itself."
        return "That file isn't locked. Go ahead." if ans == "not locked" else (f"Not unlocked: {ans}." if ans else "No answer yet. Work on something else.")
    if name == "lockout_offer_lock":
        paths = [p for p in a["paths"] if not lo.is_nolock(p)]
        if not paths:
            return "Not offered: the user said don't lock these."
        bad = lo.run_tests(paths)
        if bad:
            return bad
        lo.ask("propose_lock", paths, by, a.get("note", ""), wait=0, chat=a.get("chat", ""))
        return "Offered: a green Lock? popup (or the referee) will decide. Carry on."
    feat = {"lockout_lock_section": "sections", "lockout_go_live": "golive", "lockout_check": "checks", "lockout_seal_features": "seal"}.get(name)
    if feat and lo.pro_msg(feat):
        return ("Free edition: no go-live gate, go ahead." if feat == "golive" else lo.pro_msg(feat))
    if name == "lockout_lock_section":
        ans, _ = lo.offer_section(a["path"], a["name"], a.get("lines", ""), by, a.get("note", ""), a.get("chat", ""))
        return f"Not offered: {ans}" if ans else f"Offered: section '{a['name']}' will be locked after user approval. The rest of the file stays open."
    if name == "lockout_seal_features":
        feats = [dict(f, built_by=f.get("built_by") or by) for f in (a.get("features") or []) if isinstance(f, dict)]
        msg, problems = lo.seal_features(a["project"], feats, by, bool(a.get("lock")), a.get("chat", ""))
        return msg + ("\nSkipped: " + "; ".join(problems) if problems else "") + "\nCarry on; the user answers when they can."
    if name == "lockout_go_live":
        ans = lo.go_live(a["command"], by, chat=a.get("chat", ""), cwd=a.get("project", ""))
        return "The user allowed it. Run it now, this one time." if ans and ans.startswith("allowed") else f"NOT allowed ({ans or 'no answer'}). Don't run it."
    if name == "lockout_check":
        bad = lo.run_checks(a["path"], by)
        try:
            from lockout_j226 import emit
            emit(a["path"], by, "Broken" if bad else "Works", a.get("chat", ""))
        except Exception: pass
        return "All feature checks pass." if not bad else "BROKEN BY NEW EDIT:\n" + "\n".join(f"- {n}: {o}" for n, o in bad)
    if name == "lockout_result":
        return lo.result_for(a["path"])
    return f"Unknown tool {name}"


def main():
    try:
        sys.stdin.reconfigure(encoding="utf-8", errors="replace")
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    out = sys.stdout
    for line in sys.stdin:
        try:
            m = json.loads(line)
        except Exception:
            continue
        mid, meth = m.get("id"), m.get("method", "")
        if mid is None:
            continue  # notifications need no answer
        if meth == "initialize":
            global AI_NAME
            cname = (((m.get("params") or {}).get("clientInfo") or {}).get("name") or "").strip()
            if cname and not os.environ.get("AICL_AI"):
                AI_NAME = PRETTY_CLIENTS.get(cname.lower(), cname.replace("-", " ").title())
            res = {"protocolVersion": (m.get("params") or {}).get("protocolVersion", "2025-06-18"), "capabilities": {"tools": {}},
                   "serverInfo": {"name": "ai-code-lockout", "version": "7.1"},
                   "instructions": "Some files in this project are protected by AI Code Lockout at the Windows level. Never try to get around a lock. "
                                   "If you need to change a locked file, tell Lockout exactly what you want to change and why using lockout_propose_edit, and wait for the answer. "
                                   "If Lockout says it already made the change, check the file before trying again. When a feature works and passes its check, offer to save it with "
                                   "lockout_offer_lock or lockout_seal_features using plain everyday names. Always ask with lockout_go_live before publishing or replacing shared work." + project_note()}
        elif meth == "tools/list":
            res = {"tools": TOOLS}
        elif meth == "tools/call":
            p = m.get("params") or {}
            try:
                args = p.get("arguments") or {}
                text, err = call(p.get("name"), args), False
                text = late() + text if isinstance(text, str) and p.get("name") not in ("lockout_health", "lockout_list_seals") else text
                try:
                    import lockout_notes
                    lockout_notes.note_step(AI_NAME or "An AI", lo.project_of_path(os.getcwd())[1], "used")
                except Exception:
                    pass
            except Exception as e:
                text, err = f"Error: {e}", True
            res = {"content": [{"type": "text", "text": text}], "isError": err}
        elif meth == "ping":
            res = {}
        else:
            out.write(json.dumps({"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": "not found"}}) + "\n"); out.flush(); continue
        out.write(json.dumps({"jsonrpc": "2.0", "id": mid, "result": res}) + "\n"); out.flush()


if __name__ == "__main__":
    main()
