"""AICodeLockout.exe: the window, the approval popups, and the referee settings (no console)."""
import sys


def run():
    a = sys.argv[1:]
    if a[:1] == ["approver"]:
        import lockout_approver_main as m; m.main()
    elif a[:1] == ["referee-setup"]:
        import lockout_referee as r; r.setup()
    elif a[:1] == ["admin-send"]:   # a setting only you can change (Windows asked for its Yes first)
        import lockout_admin; sys.exit(lockout_admin.main(a[1] if len(a) > 1 else ""))
    elif a[:1] == ["cli"]:   # right-click "Lock with AI Code Lockout" (shows a message box instead of printing)
        import lockout; sys.exit(lockout.main(a[1:]))
    else:
        import lockout_app_main as m; m.main()


if __name__ == "__main__":
    run()
