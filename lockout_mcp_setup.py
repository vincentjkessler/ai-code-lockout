"""Add (or remove) the AI Code Lockout MCP plug-in in every AI app on this PC that takes one.

  python lockout_mcp_setup.py add <path to lockout_mcp.py>     (the installer runs this)
  python lockout_mcp_setup.py remove                           (the uninstaller runs this)

Only touches apps that are installed (their settings folder exists). Each settings file is backed up
once as <file>.before-aicl-install. Claude Code and Codex are set up by the installer itself.
ChatGPT Desktop can't load plug-ins from this PC (it only takes online connectors), so it isn't here;
ChatGPT web chats through Desktop Commander still use lockout.py.
"""
import json, os, shutil, sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

NAME = "ai-code-lockout"


def home():
    return Path(os.environ.get("AICL_HOME") or Path.home())


def appdata():
    return Path(os.environ.get("AICL_APPDATA") or os.environ.get("APPDATA", home() / "AppData/Roaming"))


def targets():
    """(app name, settings file, AI name) for every app whose settings folder exists."""
    h, ad = home(), appdata()
    out = [("Claude Desktop", ad / "Claude" / "claude_desktop_config.json", "Claude"),
           ("Gemini CLI", h / ".gemini" / "settings.json", "Gemini"),
           ("Antigravity", h / ".gemini" / "antigravity" / "mcp_config.json", "Antigravity"),
           ("Cursor", h / ".cursor" / "mcp.json", "Cursor"),
           ("Windsurf", h / ".codeium" / "windsurf" / "mcp_config.json", "Windsurf")]
    local = Path(os.environ.get("AICL_LOCALAPPDATA") or os.environ.get("LOCALAPPDATA", h / "AppData/Local")) / "Packages"
    if local.exists():  # Claude Desktop from the Microsoft Store keeps its settings here
        for pkg in local.glob("Claude_*"):
            out.append(("Claude Desktop (Store)", pkg / "LocalCache" / "Roaming" / "Claude" / "claude_desktop_config.json", "Claude"))
    return [t for t in out if t[1].parent.exists()]


def load(f):
    try:
        return json.loads(f.read_text(encoding="utf-8-sig")) if f.exists() and f.read_text(encoding="utf-8-sig").strip() else {}
    except Exception:
        return None  # unreadable (comments, broken): leave it alone


def save(f, d):
    bak = f.with_name(f.name + ".before-aicl-install")
    if f.exists() and not bak.exists():
        shutil.copy2(f, bak)
    tmp = f.with_name(f.name + ".aicl-tmp")
    tmp.write_text(json.dumps(d, indent=2), encoding="utf-8")
    os.replace(tmp, f)


DC_DIR = lambda: home() / ".claude-server-commander"
DC_BLOCK = ["icacls", "schtasks", "Stop-ScheduledTask", "Unregister-ScheduledTask", "Disable-ScheduledTask", "Set-Acl"]
# (taskkill / Stop-Process stay allowed: AIs use them for dev servers, and they can't touch the guard anyway)


def dc_add():
    """Desktop Commander can't run commands that stop the guard or change file permissions."""
    f = DC_DIR() / "config.json"; d = load(f)
    if not f.exists() or d is None:
        return None
    have = d.setdefault("blockedCommands", [])
    added = [c for c in DC_BLOCK if c.lower() not in [h.lower() for h in have]]
    if added:
        have.extend(added); save(f, d)
        (DC_DIR() / "aicl-added.json").write_text(json.dumps(added), encoding="utf-8")
    return "Desktop Commander: guard-stopping commands blocked"


def dc_remove():
    f = DC_DIR() / "config.json"; d = load(f); mark = DC_DIR() / "aicl-added.json"
    if not d or not mark.exists():
        return None
    added = set(json.loads(mark.read_text(encoding="utf-8")))
    d["blockedCommands"] = [c for c in d.get("blockedCommands", []) if c not in added]
    save(f, d); mark.unlink()
    return "Desktop Commander: blocked-commands list put back"


def add(server):
    py = sys.executable.replace("pythonw.exe", "python.exe")
    done = []
    for app, f, ai in targets():
        d = load(f)
        if d is None:
            done.append(f"{app}: skipped (couldn't read {f.name}; add it by hand)"); continue
        if str(server).lower().endswith(".exe"):   # packaged: lockout.exe mcp
            d.setdefault("mcpServers", {})[NAME] = {"command": str(server), "args": ["mcp"], "env": {"AICL_AI": ai}}
        else:
            d.setdefault("mcpServers", {})[NAME] = {"command": py, "args": ["-I", str(server)], "env": {"AICL_AI": ai}}
        save(f, d)
        done.append(f"{app}: added")
    import lockout_cursor
    return done + [r for r in (lockout_cursor.add(server), dc_add()) if r]


def remove():
    done = []
    for app, f, ai in targets():
        d = load(f)
        if d and NAME in (d.get("mcpServers") or {}):
            del d["mcpServers"][NAME]
            save(f, d)
            done.append(f"{app}: removed")
    import lockout_cursor
    return done + [r for r in (lockout_cursor.remove(), dc_remove()) if r]


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "add":
        res = add(sys.argv[2])
    elif len(sys.argv) >= 2 and sys.argv[1] == "remove":
        res = remove()
    else:
        print(__doc__); sys.exit(2)
    print("\n".join(res) or "No other AI apps found.")
