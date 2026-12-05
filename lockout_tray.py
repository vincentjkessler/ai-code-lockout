"""AI Code Lockout: Windows System Tray Icon (pure ctypes Win32 Shell_NotifyIconW, zero extra packages).

- Always visible in the Windows system tray while the approval watcher runs.
- Hover tooltip shows live protection status, waiting requests, and Human Time Saved.
- Left-click: brings waiting popups to the front (even if hidden/snoozed), or opens the main window.
- Right-click: plain-language menu (Show Waiting Requests, Open AI Code Lockout, Your Stats, What Changed,
  Saved Copies & Bring Back, Relock Open Files Now).
"""
import ctypes, ctypes.wintypes as wt, os, subprocess, sys, threading
from pathlib import Path

WIN = os.name == "nt"
WM_USER = 0x0400
WM_TRAY = WM_USER + 42
WM_COMMAND = 0x0111
WM_DESTROY = 0x0002
WM_LBUTTONUP = 0x0202
WM_LBUTTONDBLCLK = 0x0203
WM_RBUTTONUP = 0x0205
WM_CONTEXTMENU = 0x007B

NIM_ADD = 0x00000000
NIM_MODIFY = 0x00000001
NIM_DELETE = 0x00000002
NIF_MESSAGE = 0x00000001
NIF_ICON = 0x00000002
NIF_TIP = 0x00000004

IMAGE_ICON = 1
LR_LOADFROMFILE = 0x00000010
LR_DEFAULTSIZE = 0x00000040
IDI_SHIELD = 32518
IDI_APPLICATION = 32512

MF_STRING = 0x00000000
MF_SEPARATOR = 0x00000800
MF_GRAYED = 0x00000001
TPM_RIGHTBUTTON = 0x0002
TPM_RETURNCMD = 0x0100

CMD_SHOW_WAITING = 1001
CMD_OPEN_APP = 1002
CMD_OPEN_STATS = 1003
CMD_OPEN_CHANGES = 1004
CMD_OPEN_SEALS = 1005
CMD_RELOCK_OPEN = 1006
CMD_EXIT = 1007

if WIN:
    LRESULT = ctypes.c_ssize_t
    WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)

    class WNDCLASSW(ctypes.Structure):
        _fields_ = [
            ("style", wt.UINT),
            ("lpfnWndProc", WNDPROC),
            ("cbClsExtra", ctypes.c_int),
            ("cbWndExtra", ctypes.c_int),
            ("hInstance", wt.HINSTANCE),
            ("hIcon", wt.HICON),
            ("hCursor", wt.HANDLE),
            ("hbrBackground", wt.HBRUSH),
            ("lpszMenuName", wt.LPCWSTR),
            ("lpszClassName", wt.LPCWSTR),
        ]

    class GUID(ctypes.Structure):
        _fields_ = [
            ("Data1", wt.DWORD),
            ("Data2", wt.WORD),
            ("Data3", wt.WORD),
            ("Data4", wt.BYTE * 8),
        ]

    class NOTIFYICONDATAW(ctypes.Structure):
        _fields_ = [
            ("cbSize", wt.DWORD),
            ("hWnd", wt.HWND),
            ("uID", wt.UINT),
            ("uFlags", wt.UINT),
            ("uCallbackMessage", wt.UINT),
            ("hIcon", wt.HICON),
            ("szTip", wt.WCHAR * 128),
            ("dwState", wt.DWORD),
            ("dwStateMask", wt.DWORD),
            ("szInfo", wt.WCHAR * 256),
            ("uVersion", wt.UINT),
            ("szInfoTitle", wt.WCHAR * 64),
            ("dwInfoFlags", wt.DWORD),
            ("guidItem", GUID),
            ("hBalloonIcon", wt.HICON),
        ]


def format_tooltip(waiting=0, locked=0, guard_on=True, time_saved_text=""):
    """Plain-language hover tooltip that always fits Win32's 127-character szTip limit."""
    if waiting > 0:
        word = "request" if waiting == 1 else "requests"
        tip = f"AI Code Lockout · {waiting} {word} waiting — click to show"
    elif not guard_on:
        tip = f"AI Code Lockout · Stopped watching ({locked} locked) — click to open"
    else:
        tip = f"AI Code Lockout · Watching ({locked} locked)"
        if time_saved_text:
            tip += f" · {time_saved_text} saved"
    return tip[:127]


def open_dashboard(page="overview", here=None):
    """Launch or focus the main AI Code Lockout window on the requested page."""
    base = Path(here or Path(__file__).resolve().parent)
    if getattr(sys, "frozen", False):
        exe = Path(sys.executable).resolve().parent / "AICodeLockout.exe"
        if exe.is_file():
            subprocess.Popen([str(exe), "--page", page], cwd=str(exe.parent))
            return True
    pyw = sys.executable.replace("python.exe", "pythonw.exe")
    app = base / "lockout_app.pyw"
    if app.is_file():
        subprocess.Popen([pyw, str(app), "--page", page], cwd=str(base))
        return True
    return False


def _load_icon(icon_path=None):
    if not WIN:
        return None
    u32 = ctypes.windll.user32
    u32.LoadImageW.argtypes = [wt.HINSTANCE, wt.LPCWSTR, wt.UINT, ctypes.c_int, ctypes.c_int, wt.UINT]
    u32.LoadImageW.restype = wt.HANDLE
    candidates = []
    if icon_path:
        candidates.append(Path(icon_path))
    here = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
    candidates += [here / "lockout_icon.ico", Path(getattr(sys, "_MEIPASS", here)) / "lockout_icon.ico"]
    for p in candidates:
        if p and p.is_file():
            h = u32.LoadImageW(None, str(p), IMAGE_ICON, 0, 0, LR_LOADFROMFILE | LR_DEFAULTSIZE)
            if h:
                return h
    u32.LoadIconW.argtypes = [wt.HINSTANCE, ctypes.c_void_p]
    u32.LoadIconW.restype = wt.HICON
    return u32.LoadIconW(None, ctypes.c_void_p(IDI_SHIELD)) or u32.LoadIconW(None, ctypes.c_void_p(IDI_APPLICATION))


class TrayIcon:
    """Background Win32 system tray icon that safely dispatches clicks back to the caller."""

    def __init__(self, on_show_waiting=None, on_open_page=None, on_relock_open=None, icon_path=None, uid=1, on_exit=None):
        self.on_show_waiting = on_show_waiting or (lambda: None)
        self.on_open_page = on_open_page or (lambda page="overview": open_dashboard(page))
        self.on_relock_open = on_relock_open or (lambda: None)
        self.on_exit = on_exit
        self.icon_path = icon_path
        self.uid = int(uid)
        self.waiting = 0
        self.locked = 0
        self.guard_on = True
        self.time_saved_text = ""
        self.tooltip = format_tooltip()
        self.hwnd = None
        self.hicon = None
        self.window_ready = False
        self.registered = False
        self._thread = None
        self._ready = threading.Event()
        self._stopped = threading.Event()
        self._class_name = f"AICodeLockoutTray_{os.getpid()}_{id(self)}"
        self._wndproc_ref = None

    def start(self):
        if not WIN or self._thread:
            return False
        self._thread = threading.Thread(target=self._run, name="AICLTray", daemon=True)
        self._thread.start()
        self._ready.wait(timeout=4.0)
        return bool(self.registered or self.window_ready)

    def update(self, waiting=0, locked=0, guard_on=True, time_saved_text=""):
        self.waiting = int(waiting or 0)
        self.locked = int(locked or 0)
        self.guard_on = bool(guard_on)
        self.time_saved_text = str(time_saved_text or "")
        new_tip = format_tooltip(self.waiting, self.locked, self.guard_on, self.time_saved_text)
        if new_tip == self.tooltip:
            return
        self.tooltip = new_tip
        if WIN and self.registered and self.hwnd:
            try:
                nid = NOTIFYICONDATAW()
                nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
                nid.hWnd = self.hwnd
                nid.uID = self.uid
                nid.uFlags = NIF_TIP
                nid.szTip = self.tooltip
                ctypes.windll.shell32.Shell_NotifyIconW(NIM_MODIFY, ctypes.byref(nid))
            except Exception:
                pass

    def handle_left_click(self):
        if self.waiting > 0:
            self.on_show_waiting()
        else:
            self.on_open_page("overview")

    def dispatch_command(self, cmd_id):
        if cmd_id == CMD_SHOW_WAITING:
            self.on_show_waiting()
        elif cmd_id == CMD_OPEN_APP:
            self.on_open_page("overview")
        elif cmd_id == CMD_OPEN_STATS:
            self.on_open_page("stats")
        elif cmd_id == CMD_OPEN_CHANGES:
            self.on_open_page("changes")
        elif cmd_id == CMD_OPEN_SEALS:
            self.on_open_page("seals")
        elif cmd_id == CMD_RELOCK_OPEN:
            self.on_relock_open()
        elif cmd_id == CMD_EXIT and self.on_exit is not None:
            self.on_exit()

    def menu_items(self):
        """Plain-language menu entries (cmd_id, label, enabled)."""
        w_lbl = f"Show Waiting Requests ({self.waiting})" if self.waiting > 0 else "No Requests Waiting"
        s_lbl = f"Your Stats  ({self.time_saved_text} saved)" if self.time_saved_text else "Your Stats & Time Saved"
        return [
            (CMD_SHOW_WAITING, w_lbl, self.waiting > 0),
            (None, None, True),
            (CMD_OPEN_APP, "Open AI Code Lockout", True),
            (CMD_OPEN_STATS, s_lbl, True),
            (CMD_OPEN_CHANGES, "What Changed", True),
            (CMD_OPEN_SEALS, "Saved Copies & Bring Back", True),
            (None, None, True),
            (CMD_RELOCK_OPEN, "Lock Open Files Again Now", True),
            (None, None, True),
            (CMD_EXIT, "Exit AI Code Lockout", self.on_exit is not None),
        ]

    def _show_menu(self):
        u32 = ctypes.windll.user32
        hmenu = u32.CreatePopupMenu()
        if not hmenu:
            return
        try:
            for cmd_id, label, enabled in self.menu_items():
                if cmd_id is None:
                    u32.AppendMenuW(hmenu, MF_SEPARATOR, 0, None)
                else:
                    flags = MF_STRING | (0 if enabled else MF_GRAYED)
                    u32.AppendMenuW(hmenu, flags, cmd_id, label)
            pt = wt.POINT()
            u32.GetCursorPos(ctypes.byref(pt))
            u32.SetForegroundWindow(self.hwnd)
            chosen = u32.TrackPopupMenu(hmenu, TPM_RIGHTBUTTON | TPM_RETURNCMD, pt.x, pt.y, 0, self.hwnd, None)
            u32.PostMessageW(self.hwnd, 0, 0, 0)
            if chosen:
                self.dispatch_command(int(chosen))
        finally:
            u32.DestroyMenu(hmenu)

    def _setup_win_apis(self):
        u32 = ctypes.windll.user32
        k32 = ctypes.windll.kernel32
        s32 = ctypes.windll.shell32
        k32.GetModuleHandleW.argtypes = [wt.LPCWSTR]
        k32.GetModuleHandleW.restype = wt.HMODULE
        u32.DefWindowProcW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
        u32.DefWindowProcW.restype = LRESULT
        u32.RegisterClassW.argtypes = [ctypes.POINTER(WNDCLASSW)]
        u32.RegisterClassW.restype = wt.ATOM
        u32.UnregisterClassW.argtypes = [wt.LPCWSTR, wt.HINSTANCE]
        u32.UnregisterClassW.restype = wt.BOOL
        u32.CreateWindowExW.argtypes = [
            wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD,
            ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
            wt.HWND, wt.HMENU, wt.HINSTANCE, wt.LPVOID,
        ]
        u32.CreateWindowExW.restype = wt.HWND
        u32.DestroyWindow.argtypes = [wt.HWND]
        u32.DestroyWindow.restype = wt.BOOL
        u32.PostMessageW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
        u32.PostMessageW.restype = wt.BOOL
        u32.GetMessageW.argtypes = [ctypes.POINTER(wt.MSG), wt.HWND, wt.UINT, wt.UINT]
        u32.GetMessageW.restype = ctypes.c_int
        u32.TranslateMessage.argtypes = [ctypes.POINTER(wt.MSG)]
        u32.DispatchMessageW.argtypes = [ctypes.POINTER(wt.MSG)]
        u32.RegisterWindowMessageW.argtypes = [wt.LPCWSTR]
        u32.RegisterWindowMessageW.restype = wt.UINT
        s32.Shell_NotifyIconW.argtypes = [wt.DWORD, ctypes.POINTER(NOTIFYICONDATAW)]
        s32.Shell_NotifyIconW.restype = wt.BOOL
        return u32, k32, s32

    def _run(self):
        u32, k32, s32 = self._setup_win_apis()
        hinst = k32.GetModuleHandleW(None)
        wm_taskbar_created = u32.RegisterWindowMessageW("TaskbarCreated")

        def _add_icon():
            if not self.hwnd:
                return False
            nid = NOTIFYICONDATAW()
            nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
            nid.hWnd = self.hwnd
            nid.uID = self.uid
            nid.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP
            nid.uCallbackMessage = WM_TRAY
            nid.hIcon = self.hicon
            nid.szTip = self.tooltip
            self.registered = bool(s32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(nid)))
            return self.registered

        def wndproc(hwnd, msg, wparam, lparam):
            if msg == WM_TRAY:
                ev = lparam & 0xFFFF
                if ev in (WM_LBUTTONUP, WM_LBUTTONDBLCLK):
                    try:
                        self.handle_left_click()
                    except Exception:
                        pass
                    return 0
                if ev in (WM_RBUTTONUP, WM_CONTEXTMENU):
                    try:
                        self._show_menu()
                    except Exception:
                        pass
                    return 0
            elif wm_taskbar_created and msg == wm_taskbar_created:
                try:
                    _add_icon()
                except Exception:
                    pass
                return 0
            elif msg == WM_DESTROY:
                u32.PostQuitMessage(0)
                return 0
            return u32.DefWindowProcW(hwnd, msg, wparam, lparam)

        self._wndproc_ref = WNDPROC(wndproc)
        wc = WNDCLASSW()
        wc.lpfnWndProc = self._wndproc_ref
        wc.hInstance = hinst
        wc.lpszClassName = self._class_name
        atom = u32.RegisterClassW(ctypes.byref(wc))
        if not atom:
            self._ready.set()
            return
        self.hwnd = u32.CreateWindowExW(0, self._class_name, "AI Code Lockout Tray", 0, 0, 0, 0, 0, 0, 0, hinst, None)
        if not self.hwnd:
            self._ready.set()
            return
        self.window_ready = True
        self.hicon = _load_icon(self.icon_path)
        _add_icon()
        self._ready.set()

        msg = wt.MSG()
        while not self._stopped.is_set() and u32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            u32.TranslateMessage(ctypes.byref(msg))
            u32.DispatchMessageW(ctypes.byref(msg))

        self.window_ready = False

        if self.registered and self.hwnd:
            try:
                nid_del = NOTIFYICONDATAW()
                nid_del.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
                nid_del.hWnd = self.hwnd
                nid_del.uID = self.uid
                s32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(nid_del))
            except Exception:
                pass
            self.registered = False
        try:
            u32.UnregisterClassW(self._class_name, hinst)
        except Exception:
            pass

    def stop(self):
        self._stopped.set()
        if WIN and self.hwnd:
            try:
                u32 = ctypes.windll.user32
                u32.PostMessageW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
                u32.PostMessageW(self.hwnd, 0x0010, 0, 0)  # WM_CLOSE -> WM_DESTROY
            except Exception:
                pass
        if self._thread:
            self._thread.join(timeout=3.0)
            self._thread = None
