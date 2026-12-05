"""AI-Code-Lockout-Setup.exe: the one-click, 100% self-contained installer.

1. Pick the folder your projects live in (in-app folder picker — no File Explorer) and accept the license (read in-app — no Notepad).
2. Windows asks "Yes" once (admin), then everything installs quietly to C:\\ProgramData\\AI-Code-Lockout (no PowerShell window).
3. AI Code Lockout opens. Uninstall anytime from Settings > Apps, the Start menu app, or inside the app window.
"""
import base64, ctypes, ctypes.wintypes as wt, os, string, subprocess, sys, threading, tkinter as tk
from tkinter import ttk
try:
    from lockout import APP_VERSION, windows_tool
except ImportError:
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from lockout import APP_VERSION, windows_tool

BG, CARD, INPUT, FG, DIM, GRN, BLU, RED, LINE = "#0b0e14", "#141923", "#0f141d", "#f1f5f9", "#94a3b8", "#10b981", "#3b82f6", "#ef4444", "#222938"
ROOT = r"C:\ProgramData\AI-Code-Lockout"
HERE = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
PAYLOAD_SHA256 = ""  # Filled by build_exe.py before packaging.


def my_sid():
    out = subprocess.run([windows_tool("whoami"), "/user", "/fo", "csv", "/nh"], capture_output=True, text=True, creationflags=0x08000000).stdout
    return out.strip().split(",")[-1].strip('"')


def license_text():
    import re
    for cand in (
        os.path.join(HERE, "LICENSE-BETA.txt"),
        os.path.join(HERE, "LICENSE.txt"),
        os.path.join(HERE, "..", "release", "LICENSE-BETA.txt"),
    ):
        if os.path.isfile(cand):
            try:
                raw = open(cand, encoding="utf-8", errors="replace").read().strip()
                # Unwrap soft 3-space continuation lines from the plain-text file so paragraphs wrap smoothly at any width.
                return re.sub(r"\r?\n[ \t]{2,}", " ", raw)
            except OSError:
                pass
    return (
        "AI Code Lockout · Founder Beta License\n"
        "Copyright (c) 2026 VJK Productions. All rights reserved.\n\n"
        "Beta software provided \"as is\", without warranty of any kind. Keep your own backups."
    )


def list_drives():
    out = []
    for ch in string.ascii_uppercase:
        d = f"{ch}:\\"
        if os.path.exists(d):
            out.append(d)
    return out


class SEI(ctypes.Structure):
    _fields_ = [("cbSize", wt.DWORD), ("fMask", wt.ULONG), ("hwnd", wt.HWND), ("lpVerb", wt.LPCWSTR), ("lpFile", wt.LPCWSTR),
                ("lpParameters", wt.LPCWSTR), ("lpDirectory", wt.LPCWSTR), ("nShow", ctypes.c_int), ("hInstApp", wt.HINSTANCE),
                ("lpIDList", ctypes.c_void_p), ("lpClass", wt.LPCWSTR), ("hkeyClass", wt.HKEY), ("dwHotKey", wt.DWORD),
                ("hIconOrMonitor", wt.HANDLE), ("hProcess", wt.HANDLE)]


def run_elevated_wait(exe, params, show=0):
    """Windows' Yes prompt, then wait quietly (nShow=0 hides console windows). Returns exit code, or None if cancelled."""
    sei = SEI(); sei.cbSize = ctypes.sizeof(SEI); sei.fMask = 0x40  # SEE_MASK_NOCLOSEPROCESS
    sei.lpVerb, sei.lpFile, sei.lpParameters, sei.nShow = "runas", exe, params, show
    if not ctypes.windll.shell32.ShellExecuteExW(ctypes.byref(sei)):
        return None
    ctypes.windll.kernel32.WaitForSingleObject(sei.hProcess, 0xFFFFFFFF)
    code = wt.DWORD(); ctypes.windll.kernel32.GetExitCodeProcess(sei.hProcess, ctypes.byref(code)); ctypes.windll.kernel32.CloseHandle(sei.hProcess)
    return code.value


def quote_ps(value):
    return "'" + value.replace("'", "''") + "'"


def install_command(folder, sid):
    payload = quote_ps(os.path.join(HERE, "payload.zip"))
    roots = " -Roots " + quote_ps(folder) if folder else ""
    return f"""
$ErrorActionPreference = 'Stop'
$payload = [IO.File]::ReadAllBytes({payload})
$sha = [Security.Cryptography.SHA256]::Create()
try {{ $actual = [BitConverter]::ToString($sha.ComputeHash($payload)).Replace('-', '').ToLowerInvariant() }}
finally {{ $sha.Dispose() }}
if ($actual -cne '{PAYLOAD_SHA256}') {{ exit 13 }}
$base = [Environment]::GetFolderPath([Environment+SpecialFolder]::ProgramFiles)
$stage = Join-Path $base ('AICL-Setup-' + [guid]::NewGuid().ToString('N'))
try {{
    [void][IO.Directory]::CreateDirectory($stage)
    Add-Type -AssemblyName System.IO.Compression
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $bytes = [IO.MemoryStream]::new($payload)
    try {{
        $zip = [IO.Compression.ZipArchive]::new($bytes)
        try {{ [IO.Compression.ZipFileExtensions]::ExtractToDirectory($zip, $stage) }}
        finally {{ $zip.Dispose() }}
    }} finally {{ $bytes.Dispose() }}
    & (Join-Path $stage 'install.ps1') -Silent -UserSid {quote_ps(sid)}{roots}
    if (-not $?) {{ exit 1 }}
}} catch {{ exit 1 }}
finally {{ Remove-Item -LiteralPath $stage -Force -Recurse -ErrorAction SilentlyContinue }}
"""


class Setup:
    def __init__(self, root, force_update=None):
        self.root = root
        root.title(f"AI Code Lockout Setup v{APP_VERSION}"); root.configure(bg=BG); root.geometry("640x555"); root.resizable(False, False)
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("VJKProductions.AICodeLockout.Setup")
            for ico in (os.path.join(HERE, "lockout_icon.ico"), os.path.join(HERE, "..", "lockout_icon.ico")):
                if os.path.isfile(ico):
                    root.iconbitmap(default=ico)
                    break
        except Exception:
            pass
        self.update = os.path.exists(os.path.join(ROOT, "app", "AICodeLockout.exe")) if force_update is None else bool(force_update)
        self.folder = tk.StringVar(value="" if self.update else os.path.expanduser("~"))
        self.agree = tk.BooleanVar(value=False)
        self.busy = False
        self.last_log = ""
        self.view = "main"

        w = tk.Frame(root, bg=BG, padx=28, pady=22); w.pack(fill="both", expand=True)
        tk.Label(w, text=f"🔒  AI Code Lockout v{APP_VERSION}", bg=BG, fg=FG, font=("Segoe UI Semibold", 20)).pack(anchor="w")
        tk.Label(w, text="Stop AIs from breaking code that already works.", bg=BG, fg=DIM, font=("Segoe UI", 10)).pack(anchor="w", pady=(2, 16))
        # Pack bottom button bar FIRST so expanding content (License text / Folder list) can NEVER squeeze or clip it!
        self.bar = tk.Frame(w, bg=BG); self.bar.pack(fill="x", side="bottom", pady=(14, 0))
        self.body = tk.Frame(w, bg=BG); self.body.pack(fill="both", expand=True)
        try:
            root.update_idletasks()
            hwnd = ctypes.windll.user32.GetParent(root.winfo_id()) or root.winfo_id()
            ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(ctypes.c_int(1)), 4)
        except Exception:
            pass
        self.show_main()

    def btn(self, parent, text, cmd, bg, fg=FG, padx=16, pady=8, font=("Segoe UI Semibold", 10)):
        b = tk.Label(parent, text=text, bg=bg, fg=fg, font=font, padx=padx, pady=pady, cursor="hand2")
        b.bind("<Button-1>", lambda e: cmd())
        return b

    def _clear(self):
        for c in self.body.winfo_children():
            c.destroy()
        for c in self.bar.winfo_children():
            c.destroy()

    def show_main(self, msg_text=None, msg_color=DIM):
        self.view = "main"
        self._clear()
        if self.update:
            tk.Label(
                self.body,
                text="AI Code Lockout is already on this PC. Updating keeps your locked files, saved copies, and settings.",
                bg=BG, fg=FG, justify="left", wraplength=570, font=("Segoe UI", 11),
            ).pack(anchor="w", pady=(0, 6))
        else:
            tk.Label(self.body, text="Choose the folder where you keep the apps you build.", bg=BG, fg=FG, font=("Segoe UI Semibold", 11)).pack(anchor="w")
            tk.Label(
                self.body,
                text="Lockout can only protect files inside this folder. Pick your main projects folder (you can add more later).",
                bg=BG, fg=DIM, wraplength=570, justify="left", font=("Segoe UI", 9),
            ).pack(anchor="w", pady=(2, 8))
            row = tk.Frame(self.body, bg=BG); row.pack(fill="x")
            tk.Entry(
                row, textvariable=self.folder, bg=CARD, fg=FG, insertbackground=FG, relief="flat",
                highlightbackground=LINE, highlightthickness=1, font=("Segoe UI", 10),
            ).pack(side="left", fill="x", expand=True, ipady=7)
            self.btn(row, "Browse…", self.show_folder_picker, CARD, padx=14, pady=7).pack(side="left", padx=(8, 0))

        # License card: generous vertical layout so NOTHING ever clips at 100%, 125%, or 150% DPI.
        lcard = tk.Frame(self.body, bg=CARD, highlightbackground=LINE, highlightthickness=1, padx=14, pady=12)
        lcard.pack(fill="x", pady=(18, 0))
        tk.Checkbutton(
            lcard,
            text="I accept the license (beta software, provided as-is; keep your own backups).",
            variable=self.agree,
            bg=CARD, fg=FG, selectcolor=INPUT, activebackground=CARD, activeforeground=FG,
            wraplength=520, justify="left", anchor="w", font=("Segoe UI", 9),
        ).pack(anchor="w", fill="x")
        lrow = tk.Frame(lcard, bg=CARD); lrow.pack(fill="x", pady=(8, 0))
        lk = tk.Label(lrow, text="📄  Read License inside Setup →", bg=CARD, fg=GRN, cursor="hand2", font=("Segoe UI Semibold", 9))
        lk.pack(side="left", padx=(22, 0))
        lk.bind("<Button-1>", lambda e: self.show_license())

        self.msg = tk.Label(
            self.body,
            text=msg_text or "Windows will ask once for permission (click Yes). Everything runs quietly inside Setup.",
            bg=BG, fg=msg_color, font=("Segoe UI", 9), wraplength=570, justify="left",
        )
        self.msg.pack(anchor="w", pady=(16, 0))

        self.log_row = tk.Frame(self.body, bg=BG)
        self.log_row.pack(anchor="w", pady=(8, 0))
        if self.last_log:
            self.btn(self.log_row, "View Install Log", self.show_log, CARD, padx=12, pady=5, font=("Segoe UI Semibold", 9)).pack(side="left")

        action_label = "Update" if self.update else "Install"
        self.go = self.btn(self.bar, action_label, self.install, GRN, "#04130d")
        self.go.pack(side="right")
        self.btn(self.bar, "Cancel", self.root.destroy, CARD).pack(side="right", padx=8)
        tk.Label(self.bar, text="VJK Productions", bg=BG, fg="#64748b", font=("Segoe UI", 8)).pack(side="left")

    def show_license(self):
        """Show LICENSE-BETA.txt right inside Setup (never opens Notepad)."""
        self.view = "license"
        self._clear()
        tk.Label(self.body, text="License", bg=BG, fg=FG, font=("Segoe UI Semibold", 13)).pack(anchor="w", pady=(0, 8))
        box = tk.Frame(self.body, bg=CARD, highlightbackground=LINE, highlightthickness=1)
        box.pack(fill="both", expand=True)
        txt = tk.Text(box, bg=INPUT, fg=FG, relief="flat", wrap="word", height=1, font=("Segoe UI", 9), padx=14, pady=12)
        sb = ttk.Scrollbar(box, orient="vertical", command=txt.yview)
        txt.configure(yscrollcommand=sb.set)
        txt.pack(side="left", fill="both", expand=True); sb.pack(side="right", fill="y")
        txt.insert("1.0", license_text())
        txt.config(state="disabled")

        def accept_back():
            self.agree.set(True)
            self.show_main()

        self.btn(self.bar, "✓  Accept & Return", accept_back, GRN, "#04130d").pack(side="right")
        self.btn(self.bar, "← Back", self.show_main, CARD).pack(side="right", padx=8)
        tk.Label(self.bar, text="Stays inside Setup · no Notepad", bg=BG, fg="#64748b", font=("Segoe UI", 8)).pack(side="left")

    def show_folder_picker(self):
        """Pick the projects folder right inside Setup (never opens Windows File Explorer)."""
        self.view = "picker"
        self._clear()
        home = os.path.expanduser("~")
        start = self.folder.get().strip()
        cur = [start if start and os.path.isdir(start) else home]
        picked = [""]

        tk.Label(self.body, text="Choose your projects folder", bg=BG, fg=FG, font=("Segoe UI Semibold", 12)).pack(anchor="w")
        qbar = tk.Frame(self.body, bg=BG); qbar.pack(fill="x", pady=(6, 6))
        quick = [("Home", home), ("Desktop", os.path.join(home, "Desktop")), ("Documents", os.path.join(home, "Documents"))]
        for d in list_drives():
            quick.append((d.rstrip("\\"), d))
        pvar = tk.StringVar(value=cur[0])
        err_lbl = tk.Label(self.body, text="", bg=BG, fg=RED, font=("Segoe UI", 8))

        nav = tk.Frame(self.body, bg=BG); nav.pack(fill="x", pady=(0, 6))
        ent = tk.Entry(nav, textvariable=pvar, bg=INPUT, fg=FG, insertbackground=FG, relief="flat",
                       highlightbackground=LINE, highlightthickness=1, font=("Consolas", 9))

        lbox_wrap = tk.Frame(self.body, bg=CARD, highlightbackground=LINE, highlightthickness=1)
        lbox = tk.Listbox(lbox_wrap, bg=INPUT, fg=FG, selectbackground=BLU, selectforeground="#ffffff",
                          relief="flat", highlightthickness=0, height=1, font=("Segoe UI", 9), activestyle="none")
        sb = ttk.Scrollbar(lbox_wrap, orient="vertical", command=lbox.yview)
        lbox.configure(yscrollcommand=sb.set)
        entries = []

        def load_dir(path):
            path = os.path.normpath(path.strip().strip('"'))
            if not os.path.isdir(path):
                err_lbl.config(text="That folder doesn't exist.")
                return
            err_lbl.config(text="")
            cur[0] = path; picked[0] = ""; pvar.set(path)
            lbox.delete(0, "end"); entries.clear()
            try:
                subs = sorted(
                    (e for e in os.scandir(path) if e.is_dir() and not e.name.startswith(("$", "."))),
                    key=lambda e: e.name.lower(),
                )
                for e in subs:
                    entries.append(e.path)
                    lbox.insert("end", "📁  " + e.name)
            except OSError as ex:
                err_lbl.config(text=f"Cannot open folder: {ex}")

        for label, path in quick:
            if os.path.isdir(path):
                self.btn(qbar, label, lambda p=path: load_dir(p), CARD, padx=8, pady=3, font=("Segoe UI Semibold", 8)).pack(side="left", padx=(0, 4))

        self.btn(nav, "↑ Up", lambda: load_dir(os.path.dirname(cur[0])), CARD, padx=10, pady=4, font=("Segoe UI Semibold", 9)).pack(side="left", padx=(0, 6))
        ent.pack(side="left", fill="x", expand=True, ipady=4)
        ent.bind("<Return>", lambda e: load_dir(pvar.get()))
        self.btn(nav, "Open", lambda: load_dir(pvar.get()), CARD, padx=10, pady=4, font=("Segoe UI Semibold", 9)).pack(side="left", padx=(6, 0))

        lbox_wrap.pack(fill="both", expand=True)
        lbox.pack(side="left", fill="both", expand=True); sb.pack(side="right", fill="y")
        err_lbl.pack(anchor="w", pady=(4, 0))

        def on_sel(_e):
            s = lbox.curselection()
            if s:
                picked[0] = entries[s[0]]

        def on_dbl(_e):
            s = lbox.curselection()
            if s:
                load_dir(entries[s[0]])

        lbox.bind("<<ListboxSelect>>", on_sel)
        lbox.bind("<Double-Button-1>", on_dbl)
        load_dir(cur[0])

        def use_folder():
            target = picked[0] or pvar.get().strip().strip('"') or cur[0]
            if not os.path.isdir(target):
                err_lbl.config(text="Pick an existing folder first.")
                return
            self.folder.set(os.path.normpath(target))
            self.show_main()

        self.btn(self.bar, "Use This Folder", use_folder, GRN, "#04130d").pack(side="right")
        self.btn(self.bar, "← Cancel", self.show_main, CARD).pack(side="right", padx=8)
        tk.Label(self.bar, text="Double-click a folder to open it", bg=BG, fg="#64748b", font=("Segoe UI", 8)).pack(side="left")

    def show_log(self):
        """Show the install log inside Setup (never tells the user to open a .log file in Notepad)."""
        self.view = "log"
        self._clear()
        tk.Label(self.body, text="Install Log", bg=BG, fg=FG, font=("Segoe UI Semibold", 13)).pack(anchor="w", pady=(0, 8))
        box = tk.Frame(self.body, bg=CARD, highlightbackground=LINE, highlightthickness=1)
        box.pack(fill="both", expand=True)
        txt = tk.Text(box, bg=INPUT, fg=FG, relief="flat", wrap="word", height=1, font=("Consolas", 8), padx=12, pady=10)
        sb = ttk.Scrollbar(box, orient="vertical", command=txt.yview)
        txt.configure(yscrollcommand=sb.set)
        txt.pack(side="left", fill="both", expand=True); sb.pack(side="right", fill="y")
        txt.insert("1.0", self.last_log or "No install log was written.")
        txt.config(state="disabled")

        def copy_log():
            self.root.clipboard_clear(); self.root.clipboard_append(self.last_log); self.root.update()

        self.btn(self.bar, "Copy Log", copy_log, BLU, "#ffffff").pack(side="right")
        self.btn(self.bar, "← Back", lambda: self.show_main("Install didn't finish. Review the log or try again.", RED), CARD).pack(side="right", padx=8)

    def say(self, text, color=DIM):
        if hasattr(self, "msg") and self.msg.winfo_exists():
            self.msg.config(text=text, fg=color)

    def install(self):
        if self.busy:
            return
        if not self.agree.get():
            self.say("Please tick \"I accept the license\" first.", RED); return
        folder = self.folder.get().strip().rstrip("\\")
        if not self.update and not os.path.isdir(folder):
            self.say("That folder doesn't exist. Pick your projects folder.", RED); return
        self.busy = True
        self.last_log = ""
        self.say(("Updating" if self.update else "Installing") + "… click Yes on the Windows permission prompt.")
        threading.Thread(target=self.work, args=(folder,), daemon=True).start()

    def work(self, folder):
        try:
            if not PAYLOAD_SHA256:
                raise ValueError("Setup is missing its build-time integrity check.")
            ps = windows_tool("powershell")
            encoded = base64.b64encode(install_command(folder, my_sid()).encode("utf-16le")).decode("ascii")
            code = run_elevated_wait(ps, f"-NoProfile -NonInteractive -ExecutionPolicy Bypass -EncodedCommand {encoded}", show=0)
            action_word = "Update" if self.update else "Install"
            if code is None:
                self.root.after(0, lambda: self.fail(f"Windows permission wasn't given, so nothing was changed. Press {action_word} to try again.")); return
            gui = os.path.join(ROOT, "app", "AICodeLockout.exe")
            if code == 13:
                self.root.after(0, lambda: self.fail("Setup's files failed the integrity check. Use a fresh copy of Setup.")); return
            if code != 0 or not os.path.exists(gui):
                log_path = os.path.join(os.environ.get("TEMP", ""), "AI-Code-Lockout-install.log")
                try:
                    self.last_log = open(log_path, encoding="utf-8", errors="replace").read()
                except OSError:
                    self.last_log = f"Install exited with code {code}."
                self.root.after(0, lambda: self.fail(f"{action_word} didn't finish (code {code}). Click 'View Install Log' below or press {action_word} to try again.")); return
            subprocess.Popen([gui], cwd=os.path.dirname(gui))
            self.root.after(0, self.done)
        except (OSError, ValueError) as exc:
            detail = str(exc)
            self.root.after(0, lambda: self.fail(detail))

    def fail(self, text):
        self.busy = False
        self.show_main(text, RED)

    def done(self):
        self.busy = False
        self.view = "done"
        self._clear()
        tk.Label(self.body, text="✔  You're protected.", bg=BG, fg=GRN, font=("Segoe UI Semibold", 16)).pack(anchor="w")
        tk.Label(
            self.body,
            text="AI Code Lockout is open. Restart your AI apps (Claude, Cursor, Codex…) so they connect to Lockout.\n\n"
                 "• Bought Pro? Click '🔑 Turn on Pro' in the left sidebar and enter the code from your purchase email.\n"
                 "• Desktop: press Num + to approve or lock, Num − to say no.\n"
                 "• Laptop (no numpad)? Click '⌨ Choose my keys → Laptop' on any popup (Alt+Shift+L brings up waiting requests).",
            bg=BG, fg=FG, justify="left", wraplength=570, font=("Segoe UI", 10),
        ).pack(anchor="w", pady=10)
        self.btn(self.bar, "Close", self.root.destroy, GRN, "#04130d").pack(side="right")
        tk.Label(self.bar, text="VJK Productions", bg=BG, fg="#64748b", font=("Segoe UI", 8)).pack(side="left")


if __name__ == "__main__":
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    r = tk.Tk(); Setup(r); r.mainloop()
