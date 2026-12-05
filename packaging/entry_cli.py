"""lockout.exe: the command AIs run, the Claude hook, and the MCP plug-in (console program)."""
import sys


def run():
    a = sys.argv[1:]
    if a[:1] == ["hook"]:
        import claude_hook; sys.exit(claude_hook.main())
    if a[:1] == ["cursor-hook"]:
        import lockout_cursor; sys.exit(lockout_cursor.main())
    if a[:1] == ["mcp"]:
        import lockout_mcp; lockout_mcp.main(); return
    if a[:1] == ["mcp-setup"]:
        import lockout_mcp_setup as s
        res = s.add(a[2]) if len(a) >= 3 and a[1] == "add" else s.remove() if a[1:2] == ["remove"] else ["usage: mcp-setup add <exe> | remove"]
        print("\n".join(res) or "No other AI apps found."); return
    if a[:1] == ["dc"]:
        import lockout_dc, time
        w = lockout_dc.Watcher()
        while True:
            w.scan(); time.sleep(0.5)
    import lockout; sys.exit(lockout.main(a))


if __name__ == "__main__":
    run()
