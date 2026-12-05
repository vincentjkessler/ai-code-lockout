"""The few settings only you can change. Windows asks for its own Yes first, then this says in plain words what will change.

Nothing else can be sent this way: the list below is all it accepts, and what it does is always shown before it happens."""
import base64, ctypes, ctypes.wintypes as wt, json, os, sys, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
MAX = 24000


def words(req):
    """What this would do, in plain words. None = not allowed this way."""
    a = req.get("action")
    if a == "set_human_only":
        names = [os.path.basename(str(p)) for p in req.get("paths") or []]
        if not names:
            return None
        show = "\n".join("  " + n for n in names[:12]) + (f"\n  and {len(names) - 12} more" if len(names) > 12 else "")
        return (f"From now on only you can approve changes to:\n\n{show}" if req.get("human_only") else
                f"A second AI may approve changes to these files again, if you use one:\n\n{show}")
    if a == "set_license":
        return "Use this new Pro code on this PC instead of the one that's there now." if (req.get("license") or {}).get("key") else None
    if a == "set_approver_cfg":
        yes = lambda k: "on" if req.get(k) else "off"
        return (f"Save working copies quietly, without a popup: {yes('quiet_autopilot')}\nWait a few minutes when the review AI is almost back: {yes('wait_short_reset')}")
    return None


def main(arg):
    """Runs with admin rights. 0 = done."""
    import lockout as lo
    try:
        req = json.loads(base64.urlsafe_b64decode(arg.encode()).decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return 2
    say = words(req) if isinstance(req, dict) else None
    if not say:
        return 2
    if ctypes.windll.user32.MessageBoxW(None, say + "\n\nDid you ask for this?", "AI Code Lockout", 0x04 | 0x20 | 0x100 | 0x40000 | 0x10000) != 6:   # Yes/No, No is the default
        return 3
    return 0 if lo.pipe_call(req).get("ok") else 4


class _Info(ctypes.Structure):
    _fields_ = [("cbSize", wt.DWORD), ("fMask", wt.ULONG), ("hwnd", wt.HWND), ("lpVerb", wt.LPCWSTR), ("lpFile", wt.LPCWSTR), ("lpParameters", wt.LPCWSTR),
                ("lpDirectory", wt.LPCWSTR), ("nShow", ctypes.c_int), ("hInstApp", wt.HINSTANCE), ("lpIDList", ctypes.c_void_p), ("lpClass", wt.LPCWSTR),
                ("hkeyClass", wt.HKEY), ("dwHotKey", wt.DWORD), ("hIcon", wt.HANDLE), ("hProcess", wt.HANDLE)]


def program():
    """The protected, installed copy, so nothing can slip its own version in."""
    import lockout as lo
    app = lo.ROOT / "app"
    if (app / "AICodeLockout.exe").exists():
        return str(app / "AICodeLockout.exe"), "admin-send "
    py = sys.executable.replace("python.exe", "pythonw.exe")
    return py, f'-I "{app / "lockout_admin.py"}" '


def send(req, pump=None):
    """From the ordinary window: Windows asks for its Yes, then the setting changes. -> {"ok", "msg"}"""
    if not words(req):
        return {"ok": False, "msg": "That can't be changed here."}
    arg = base64.urlsafe_b64encode(json.dumps(req, separators=(",", ":")).encode()).decode()
    if len(arg) > MAX:
        return {"ok": False, "msg": "That's a lot of files at once. Pick fewer."}
    exe, pre = program()
    i = _Info(); i.cbSize = ctypes.sizeof(_Info); i.fMask = 0x40; i.lpVerb, i.lpFile, i.lpParameters, i.nShow = "runas", exe, pre + arg, 1
    sh, k = ctypes.windll.shell32, ctypes.windll.kernel32
    if not sh.ShellExecuteExW(ctypes.byref(i)) or not i.hProcess:
        return {"ok": False, "msg": "Nothing changed. Windows needs your Yes for this."}
    k.WaitForSingleObject.argtypes = [wt.HANDLE, wt.DWORD]; k.GetExitCodeProcess.argtypes = [wt.HANDLE, ctypes.POINTER(wt.DWORD)]; k.CloseHandle.argtypes = [wt.HANDLE]
    end, code = time.time() + 180, wt.DWORD(9)
    while k.WaitForSingleObject(i.hProcess, 50) == 258 and time.time() < end:
        if pump:
            pump()
    k.GetExitCodeProcess(i.hProcess, ctypes.byref(code)); k.CloseHandle(i.hProcess)
    return {"ok": code.value == 0, "msg": {0: "Done.", 3: "Nothing changed. You pressed No."}.get(code.value, "That didn't work. Is protection on?")}


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else ""))
