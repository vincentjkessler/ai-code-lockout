"""AI Code Lockout approval popups (Modern High-DPI Windows 11 UI, zero PIN needed).

Runs with admin rights (started at login by the installer), so Windows doesn't let normal programs
(any AI) click or type into it. That's why ONE key is enough.

  Orange "EDIT?" - an AI wants one exact change to a locked file. Num +  apply it · Num -  deny
  Red "UNLOCK?"  - an AI needs a locked file opened.              Num +  allow · Num *  how long · Num -  deny
  Green "LOCK?"  - an AI finished a core file.                    Num +  lock  · Num -  not now · Never
  Only the real NUMPAD keys count (typing + - * on the main keyboard never answers a popup).
  If the Rival AI Referee is on, it checks first and you only see what it can't decide.
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # runs isolated (-I): only load our own files
import ctypes, ctypes.wintypes as wt, json, math, queue, re, threading, time, tkinter as tk, winsound
import subprocess
from tkinter import messagebox
import lockout as lo
import lockout_diff as diffs
try:
    import lockout_referee as ref   # Pro add-on
except ImportError:
    ref = None
import lockout_dc
try:
    import lockout_faces as faces
except Exception:
    faces = None            # the plain popup still works
try:
    import lockout_tray
except Exception:
    lockout_tray = None
try:
    import lockout_trail
except Exception:
    lockout_trail = None
try:
    import lockout_stats
except Exception:
    lockout_stats = None
from lockout_ui import (
    BG_APP, BG_CARD, BG_INPUT, BG_SIDE, BORDER, DIM, FG, MUTED,
    AMB, AMB_H, BLU, BLU_H, GRN, GRN_H, RED, RED_H, SLATE, SLATE_H, VIO, VIO_H,
    PillButton, crosses, enable_dpi, force_foreground, load_cfg, save_cfg, style_window, ColorTally)

u32 = ctypes.windll.user32
SPECIAL = {  # kind: (title, color, hover, heading)
    "propose_section": ("🔒  PROTECT PART OF FILE?", GRN, GRN_H, "Finished this part of the file. Protect only this part while keeping the rest open?"),
    "seal": ("📦  SAVE A WORKING COPY?", BLU, BLU_H, "Save a copy of what works right now so you can bring it back later:"),
    "rewind": ("⏪  BRING BACK SAVED COPY?", VIO, VIO_H, "Replace current files with this saved copy (newer files are put aside safely):"),
    "blackbox_restore": ("⏪  BRING BACK SAVED FILES?", VIO, VIO_H, "Restore deleted or earlier files from Lockout's automatic saved copies (newer files stay untouched):"),
    "publish": ("🚀  ALLOW PUBLISHING?", RED, RED_H, "Your AI wants to publish or replace shared work. Only you can allow this:"),
    "alerts": ("📱  ALERTS ON MY PHONE?", BLU, BLU_H, "Confirm updating your phone alert settings:"),
    "broken": ("⚠  CHECK FAILED AFTER EDIT", AMB, AMB_H, "Something that worked before failed its check after this change:"),
}

APP_PRETTY = {
    "claude": "Claude", "claude.exe": "Claude Desktop", "codex": "Codex", "codex.exe": "Codex",
    "chatgpt": "ChatGPT", "chatgpt.exe": "ChatGPT", "cursor": "Cursor", "cursor.exe": "Cursor",
    "windsurf": "Windsurf", "windsurf.exe": "Windsurf", "antigravity": "Antigravity", "antigravity.exe": "Antigravity",
    "code": "VS Code", "code.exe": "VS Code", "windowsterminal": "Terminal", "windowsterminal.exe": "Terminal",
    "powershell": "PowerShell", "powershell.exe": "PowerShell", "pwsh.exe": "PowerShell", "cmd.exe": "Command Prompt",
    "msedge.exe": "Edge", "chrome.exe": "Chrome", "firefox.exe": "Firefox", "brave.exe": "Brave",
    "aicodelockout.exe": "Lockout App", "pythonw.exe": "Lockout App", "python.exe": "Terminal",
}


def presenter_info(req):
    """Return (short_who, full_who, where_app, is_you) so every lock clearly names which AI is presenting it."""
    raw_by = (req.get("by") or "").strip()
    app = req.get("app") or {}
    exe = (app.get("exe") or "").lower()
    tab = (app.get("tab") or app.get("title") or "").strip()
    where = APP_PRETTY.get(exe) or (app.get("name") or exe.replace(".exe", "")).strip()
    if where.lower() in ("ai", "lockout app", ""):
        where = ""
    who = raw_by
    if not who or who.lower() in ("ai", "an ai", "the ai"):
        for ai in ("Claude", "ChatGPT", "Codex", "Gemini", "Cursor", "Windsurf", "Antigravity", "Copilot"):
            if ai.lower() in tab.lower() or ai.lower() in exe:
                who = ai
                break
        if not who:
            who = where or "AI Assistant"
    if who.casefold() in ("you", "the user", "user", "human", "me", (os.environ.get("USERNAME") or "you").casefold()):
        return "Local request", "A request from this PC", "", False
    short = re.sub(r"\s*\(.*?\)\s*", "", who).strip() or who
    if len(short) > 18:
        short = short[:17] + "…"
    if where and where.lower() in who.lower():
        where = ""
    return short, who, where, False
TYPING_QUIET = 3.0
PROTECTED = lo.ROOT / "secret" / "approver.json"
DURATIONS = [(60, "1 hour"), (240, "4 hours"), (15, "15 min"), (0, "until relocked")]
ARM_MS = 700
WHY_PINNED = 420   # letters of the reason that stay above the part that scrolls
HOLD_MS = 1500      # red popups: how long Yes has to be held down
GW_HWNDPREV, SWP = 3, 0x0001 | 0x0002 | 0x0010


def load_protected():
    return lo.read(PROTECTED, {}) or {}


def run_with_reply(root, task, reply):
    replies = queue.SimpleQueue()

    def work():
        try:
            replies.put(task())
        except Exception:
            replies.put({"ok": False, "msg": "Lockout could not finish this request."})

    def check():
        try:
            result = replies.get_nowait()
        except queue.Empty:
            root.after(30, check)
        else:
            reply(result)

    threading.Thread(target=work, daemon=True).start()
    root.after(30, check)


def is_secret_path(path):
    name = os.path.basename(str(path or "")).lower()
    return name.startswith(".env") or name.endswith((".pem", ".key"))


def quiet_autopilot_action(req, pcfg=None):
    """Decide whether a safe, non-destructive request can run quietly with a toast instead of blocking the user.
    Only saving a copy qualifies. Locks, unlocks, locked-file edits, publishing, rewinds and locking seals always ask."""
    cfg = pcfg if isinstance(pcfg, dict) else load_protected()
    if not cfg.get("quiet_autopilot", True):
        return None
    if os.environ.get("AICL_QUIET_AUTOPILOT") == "0" or req.get("force_popup"):
        return None
    kind = (req.get("kind") or "").lower()
    if kind == "seal" and not req.get("lock"):
        feats = req.get("features") or []
        label = (f"{len(feats)} feature(s)" if len(feats) > 1
                 else (feats[0].get("name") if feats else (req.get("name") or os.path.basename((req.get("paths") or ["project"])[0]))))
        return "allow", f"📦  Saved working copy quietly: {label}"
    return None


def save_protected(d):
    try:
        PROTECTED.write_text(json.dumps(d), encoding="utf-8")
    except Exception:
        pass


DEFAULT_KEYS = {"yes": [107, "Num +"], "no": [109, "Num −"], "time": [106, "Num *"]}   # Windows key numbers + names
NUMPAD_NAMES = {**{96 + i: f"Num {i}" for i in range(10)}, 106: "Num *", 107: "Num +", 108: "Num Enter", 109: "Num −", 110: "Num ."}
BAD_KEYS = {"Return", "BackSpace", "Tab", "Escape", "space", "Shift_L", "Shift_R", "Control_L", "Control_R", "Alt_L", "Alt_R",
            "Win_L", "Win_R", "Caps_Lock", "Num_Lock", "App"}


def keymap():
    """The three popup keys the user picked (or the numpad defaults). Kept in Lockout's admin-only folder, so no AI can change them."""
    k = dict(DEFAULT_KEYS)
    for role, v in (load_protected().get("keys") or {}).items():
        if role in k and isinstance(v, list) and len(v) == 2 and isinstance(v[0], int):
            k[role] = v
    return k


# With Num Lock OFF, the numpad digits arrive as Insert/End/Down/Page Down/... (and "." as Delete). Windows marks the
# real arrow/Page keys as "extended" (Tk state bit 0x40000) and the numpad ones not, so we can turn them back into
# "Num 0"-"Num 9" / "Num ." and a picked numpad key works with Num Lock on OR off. Num + - * / never change.
NUMLOCK_OFF = {45: 96, 35: 97, 40: 98, 34: 99, 37: 100, 12: 101, 39: 102, 36: 103, 38: 104, 33: 105, 46: 110}


def norm_key(e):
    """Same key number for a numpad key whether Num Lock is on or off (changes e.keycode in place)."""
    code = getattr(e, "keycode", 0)
    if code in NUMLOCK_OFF and not (int(getattr(e, "state", 0) or 0) & 0x40000):
        try:
            e.keycode = NUMLOCK_OFF[code]
        except Exception:
            pass
    return e


def key_name(e):
    code = getattr(e, "keycode", 0)
    if code in NUMPAD_NAMES:
        return NUMPAD_NAMES[code]
    s = getattr(e, "keysym", "") or "?"
    return {"Prior": "Page Up", "Next": "Page Down", "Insert": "Insert", "Delete": "Delete", "Pause": "Pause",
            "Scroll_Lock": "Scroll Lock"}.get(s, s.replace("_", " ").title() if len(s) > 1 else s.upper())


def key_problem(e, hotkey_vk=0x6F):
    """Why this key can't answer popups, or None. Keys that type text in a chat could answer a popup by accident."""
    code, sym, ch = getattr(e, "keycode", 0), getattr(e, "keysym", ""), getattr(e, "char", "") or ""
    if code == hotkey_vk:
        return "that key already brings up waiting popups"
    if sym in BAD_KEYS:
        return "that key is used for typing"
    if code not in NUMPAD_NAMES and len(ch) == 1 and ch.isprintable():
        return "that key types text in chats, so it could answer by accident"
    return None


def rect(h):
    r = wt.RECT(); u32.GetWindowRect(h, ctypes.byref(r)); return (r.left, r.top, r.right, r.bottom)


def slot_offset(n):
    """Popup #1 sits in the center; #2-#7 on a ring around it, #8-#19 on a bigger ring, and so on."""
    if n <= 1:
        return 0, 0
    k, ring, size = n - 2, 1, 6
    while k >= size:
        k -= size; ring += 1; size = 6 * ring
    a = 2 * math.pi * k / size - math.pi / 2
    return int(math.cos(a) * 190 * ring), int(math.sin(a) * 130 * ring)


def pid_of(h):
    p = wt.DWORD(); u32.GetWindowThreadProcessId(h, ctypes.byref(p)); return p.value


def exe_of(pid):
    k = ctypes.windll.kernel32
    h = k.OpenProcess(0x1000, False, pid)
    if not h:
        return ""
    buf = ctypes.create_unicode_buffer(520); n = wt.DWORD(520)
    ok = k.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)); k.CloseHandle(h)
    return os.path.basename(buf.value).lower() if ok else ""


def cloaked(h):
    v = ctypes.c_int(0)
    try:
        ctypes.windll.dwmapi.DwmGetWindowAttribute(h, 14, ctypes.byref(v), ctypes.sizeof(v))
    except Exception:
        pass
    return bool(v.value)


def flash(h, on):
    class FI(ctypes.Structure):
        _fields_ = [("cbSize", wt.UINT), ("hwnd", wt.HWND), ("dwFlags", wt.DWORD), ("uCount", wt.UINT), ("dwTimeout", wt.DWORD)]
    fi = FI(ctypes.sizeof(FI), h, (0x2 | 0xC) if on else 0, 0, 0)
    u32.FlashWindowEx(ctypes.byref(fi))


GUARD_QUIET, GUARD_ALARM = 15, 75      # seconds without a sign of life; how long that may last (Windows restarts the guard every minute)


def skip_words(paths):
    """The corner notice when something was put on the Don't Lock list."""
    names = [f"everything in {os.path.basename(p) or p}" if os.path.isdir(p) else os.path.basename(p) for p in paths]
    show = ", ".join(names[:3]) + (f" and {len(names) - 3} more" if len(names) > 3 else "")
    return (f"{show} {'is' if len(names) == 1 else 'are'} now on your Don't Lock list, so AIs won't offer to lock {'it' if len(names) == 1 else 'them'}. "
            "Anything already locked stays locked. Take it back?")


def alarm_words(why, changed=()):
    if why == "stopped":
        return ("Lockout's guard has stopped",
                "Your locked files are still locked: Windows keeps refusing changes to them.\n\n"
                "But nobody is checking them, putting back changes, or answering your AIs until the guard runs again.")
    names = ", ".join(changed[:4]) + (f" and {len(changed) - 4} more" if len(changed) > 4 else "")
    return ("Lockout's own files were changed",
            f"These aren't the files that were installed: {names}.\n\n"
            "If you didn't change them yourself, don't answer any Lockout popups for now. Run the Lockout installer again: it puts the right files back. "
            "Your locks and saved copies stay.")


def start_guard():
    """This program already has admin rights, so it can ask Windows to start the guard again. True once it's alive."""
    script = ("$t = Get-ScheduledTask -TaskName 'AI Code Lockout Guard' -ErrorAction Stop; "
              "if ($t.State -eq 'Disabled') { Enable-ScheduledTask -InputObject $t | Out-Null }; "
              "Stop-ScheduledTask -InputObject $t; Start-ScheduledTask -InputObject $t")
    try:
        subprocess.run([lo.windows_tool("powershell"), "-NoProfile", "-NonInteractive", "-Command", script],
                       creationflags=subprocess.CREATE_NO_WINDOW, capture_output=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return False
    end = time.time() + 20
    while time.time() < end:
        if lo.guard_on():
            return True
        time.sleep(0.5)
    return False


class Popup:
    def __init__(self, app, req):
        self.app, self.req, self.id = app, req, req["id"]
        self.kind = req["kind"]
        self.unlock = self.kind == "ask_unlock"
        self.edit = self.kind == "propose_edit"
        self.special = SPECIAL.get(self.kind)
        if self.kind == "seal" and req.get("features"):   # a batch of feature seals
            self.special = ("📦  SAVE WORKING FEATURES?", BLU, BLU_H, "Save a separate working copy for each feature below so you can bring back any one later:")
        self.dur_i = int(load_protected().get("approve_dur_i", 0)) % len(DURATIONS)
        if self.unlock and str(req.get("minutes")) == "0":   # asked to leave it open for good: start on "until relocked" (you can still change it)
            self.dur_i = next(i for i, d in enumerate(DURATIONS) if d[0] == 0)
        self.want_focus = False
        self.checking = False
        self.armed_at = time.time()
        self.owner = (req.get("app") or {}).get("hwnd") or 0
        self.owner_pid = (req.get("app") or {}).get("pid") or 0
        self.app_name = (req.get("app") or {}).get("name") or ((req.get("app") or {}).get("exe") or "AI").replace(".exe", "").capitalize()
        self.chat = (req.get("chat") or {})
        self.tab = (req.get("app") or {}).get("tab") or ""
        self.was_front = False
        self.looked = self.arrived = False; self.front_at = 0
        self.hidden = False
        used_slots = {getattr(q, "slot", 0) for q in getattr(app, "pops", {}).values()}
        self.slot = next(i for i in range(1, 1000) if i not in used_slots)   # screen placement slot (keeps popups centered even at #55+)
        self.off = slot_offset(self.slot)   # where it sits relative to the center; changes when the user drags it
        self.placed, self.pin, self.no_full, self.came_from = None, None, None, None

        # Permanent per-project, per-color series counter (never resets across AIs or restarts)
        series = str(req.get("series") or "").lower()
        self.series = series if series in lo.SERIES_META else lo.series_for_kind(self.kind)
        self.series_label = lo.SERIES_META.get(self.series, (self.series.title(), ""))[0]
        if req.get("series_num"):
            self.num = int(req["series_num"])
            self.project_name = req.get("project_name") or lo.project_of_path((req.get("paths") or [""])[0])[1]
            self.project_counts = dict(req.get("project_counts") or {})
        else:
            # Local fallback when Popup is instantiated directly in unit tests without guard.ps1
            p_path, p_name = lo.project_of_path((req.get("paths") or [""])[0])
            self.project_name = req.get("project_name") or p_name
            pkey = lo.norm(p_path) if p_path != "_global" else "_global"
            store = getattr(app, "_series_counts", None)
            if store is None:
                store = app._series_counts = {}
            rec = store.setdefault(pkey, {"name": self.project_name, "green": 0, "amber": 0, "red": 0, "blue": 0, "violet": 0})
            rec[self.series] = int(rec.get(self.series, 0)) + 1
            self.num = rec[self.series]
            self.project_counts = {c: int(rec.get(c, 0)) for c in lo.SERIES_ORDER}

        who_short, who_full, where_app, is_you = presenter_info(req)
        self.who_short, self.who_full = who_short, who_full
        self.holding, self.hold_btns, self.face, self.shown, self.panel_kind = 0, [], None, "full", None
        self.red = self.kind in ("publish", "ask_unlock")          # the two where a habit tap must never count as yes
        w = self.win = tk.Toplevel(app.root)
        t_kind = ("Save Features?" if (self.kind == "seal" and req.get("features")) else
                  {"propose_section": "Protect Part?", "seal": "Save Copy?", "rewind": "Bring Back Copy?",
                   "blackbox_restore": "Bring Back Files?",
                   "publish": "Allow Publishing?", "alerts": "Phone Alerts?", "broken": "Check Failed"}.get(
                      self.kind, "Allow Change?" if self.edit else "Unlock File?" if self.unlock else "Lock File?"))
        if self.kind == "propose_section" and req.get("section_first"):
            t_kind += f"  Lines {req['section_first']}–{req['section_last']}."
        w.title(f"{self.series_label} #{self.num} · {t_kind} · AI Code Lockout · {self.project_name} · {who_short}")      # the important part first: narrow windows cut the end off
        w.configure(bg=BG_APP); w.attributes("-toolwindow", True); w.resizable(False, False)
        if not self.owner:
            w.attributes("-topmost", True)

        files = req.get("paths") or []
        self.is_bundle = bool(self.kind in ("ask_unlock", "propose_lock", "lock") and (len(files) > 1 or req.get("bundle")))
        self.bundle_vars = {}
        self.bundle_modes = {}
        self.bundle_pills = {}
        self.bundle_count_lbl = None
        self.lease_var = None
        if self.is_bundle:
            if self.unlock:
                title = "🔓  CHOOSE FILES TO UNLOCK?"
                head = "Uncheck any file to keep it locked (Read Only), or click its access switch. One press of Num + applies your choices:"
            else:
                title = "🔒  CHOOSE FILES TO LOCK?"
                head = "Uncheck any file to leave it open. One press of Num + locks all checked files:"
        elif self.special:
            title, color, hover, head = self.special
        elif self.edit:
            title, color, hover = "✏  ALLOW THIS CHANGE?", AMB, AMB_H
            head = "Wants to change only these exact lines (your file stays locked the whole time):"
        elif self.unlock:
            title, color, hover = "🔓  UNLOCK THIS FILE?", RED, RED_H
            head = "Any AI on your PC can change this file until time runs out, not only the one that asked. Then Lockout locks it again:"
        else:
            n_files = len(files)
            title, color, hover = ("🔒  LOCK FILES?" if n_files > 1 else "🔒  LOCK THIS FILE?"), GRN, GRN_H
            head = "Lock this file so future changes need your approval:" if n_files <= 1 else f"Lock these {n_files} files so future changes need your approval:"
        if self.is_bundle:
            color, hover = (RED, RED_H) if self.unlock else (GRN, GRN_H)

        # The details: everything there is to know. The shape you see first is in lockout_faces.py.
        top = w
        w = self.full = tk.Frame(top, bg=BG_APP); w.pack(fill="both", expand=True)
        # Top accent bar + modern header with permanent color-series pill & AI badge
        tk.Frame(w, bg=color, height=4).pack(fill="x")
        hdr = self.hdr = tk.Frame(w, bg=BG_SIDE, padx=14, pady=10); hdr.pack(fill="x")
        tk.Label(hdr, text=f"{self.series_label.upper()} #{self.num}", bg=color, fg=BG_APP, font=("Segoe UI Black", 10), padx=8, pady=1).pack(side="left", padx=(0, 8))
        tk.Label(hdr, text=title, bg=BG_SIDE, fg=color, font=("Segoe UI Semibold", 11)).pack(side="left")
        badge_icon = "👤" if is_you else "🤖"
        tk.Label(hdr, text=f"{badge_icon}  {who_short}", bg="#182438", fg="#ffffff",
                 font=("Segoe UI Semibold", 9), padx=9, pady=3).pack(side="right")

        # Why you're being asked: always in sight, above the part that scrolls (the owner, Dec 3)
        self.base_why = (req.get("why") or "").strip() if self.kind not in ("alerts", "broken") and req.get("why") != req.get("command") else ""
        if self.base_why.startswith("(automatic"):
            self.base_why = ""
        self.why_bar = tk.Frame(w, bg="#22304a", padx=14, pady=8); self.why_bar.pack(fill="x")
        ask_words = "WHY LOCKOUT IS ASKING" if self.kind == "publish" else "WHY YOU STARTED THIS" if is_you else f"WHY {who_short.upper()} WANTS THIS"
        tk.Label(self.why_bar, text=ask_words, bg="#22304a", fg=color, anchor="w", font=("Segoe UI Semibold", 8)).pack(fill="x")
        shown_why = re.sub(r"\s+", " ", self.base_why)
        self.why_cut = len(shown_why) > WHY_PINNED                  # a very long one can't push the buttons off a small screen
        if self.why_cut:
            shown_why = shown_why[:WHY_PINNED].rsplit(" ", 1)[0] + " …  (the rest is below)"
        self.why_lbl = tk.Label(self.why_bar, text=shown_why or ("It didn't say why." if not is_you else "You started it."), bg="#22304a", fg="#ffffff" if shown_why else AMB,
                                anchor="w", justify="left", wraplength=378, font=("Segoe UI Semibold", 11))
        self.why_lbl.pack(fill="x")
        if self.kind in ("alerts", "broken"):
            self.why_bar.pack_forget()

        # Main body card, inside a scroll box: a long message never pushes the buttons off the screen (see fit())
        self.box = tk.Frame(w, bg=BG_APP); self.box.pack(fill="x")
        self.canvas = tk.Canvas(self.box, bg=BG_APP, highlightthickness=0, bd=0)
        self.sbar = tk.Scrollbar(self.box, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.sbar.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        body = self.body = tk.Frame(self.canvas, bg=BG_APP, padx=14, pady=10)
        self.body_id = self.canvas.create_window(0, 0, window=body, anchor="nw")
        self.fit_pending = False
        self.wraps, self.texts = [], []
        body.bind("<Configure>", lambda e: self.fit_soon())
        top.bind("<MouseWheel>", self.wheel)
        role_lbl = "Started by:" if is_you else (
            "AI Presenting Lock:" if self.kind in ("propose_lock", "lock", "propose_section") else
            "AI Requesting Edit:" if self.edit else
            "AI Requesting Unlock:" if self.unlock else "AI Asking:")
        via_txt = f"  ·  in {where_app}" if where_app else ""
        who_bar = tk.Frame(body, bg="#121b2b", highlightbackground=BORDER, highlightthickness=1, padx=9, pady=5)
        who_bar.pack(fill="x", pady=(0, 6))
        tk.Label(who_bar, text=f"{badge_icon}  {role_lbl}  {who_full}{via_txt}", bg="#121b2b", fg="#ffffff",
                 anchor="w", justify="left", wraplength=326, font=("Segoe UI Semibold", 9)).pack(fill="x")
        if not is_you:
            tk.Label(who_bar, text="That name is what the program told Lockout, which can't check it. Go by what it wants to do, not by the name.",
                     bg="#121b2b", fg=DIM, anchor="w", justify="left", wraplength=326, font=("Segoe UI", 8)).pack(fill="x")
        pc = self.project_counts or {}
        self.series_lbl = ColorTally(who_bar, f"📁 {self.project_name}  ·  {self.series_label} #{self.num} (all AIs)", pc, names=False,
                                     bg="#121b2b", fg=DIM, font=("Segoe UI", 8), stacked=True, wrap=326)
        self.series_lbl.pack(fill="x", pady=(2, 0))
        self.trail_banner = tk.Label(body, text="", bg="#261c0f", fg="#fbbf24", anchor="w", justify="left",
                                     wraplength=340, padx=8, pady=5, font=("Segoe UI Semibold", 8))
        if lockout_trail:
            try:
                ti = lockout_trail.explain_request_trail(self.req)
                if ti.get("has_prior_attempt"):
                    self.trail_banner.config(text="ℹ  " + ti["headline"])
                    self.trail_banner.pack(fill="x", pady=(0, 6))
                lockout_trail.record_step(self.req, "shown", f"{self.series_label} #{self.num} shown", use_pipe=False)
            except Exception:
                pass
        tk.Label(body, text=head, bg=BG_APP, fg=DIM, anchor="w", justify="left", wraplength=352, font=("Segoe UI", 9)).pack(fill="x")

        if files:
            fcard = tk.Frame(body, bg=BG_CARD, highlightbackground=BORDER, highlightthickness=1, padx=10, pady=8)
            fcard.pack(fill="x", pady=(6, 0))
            if self.is_bundle:
                top_b = tk.Frame(fcard, bg=BG_CARD)
                top_b.pack(fill="x", pady=(0, 6))
                self.bundle_count_lbl = tk.Label(top_b, text=f"✔  {len(files)} of {len(files)} files selected",
                                                 bg=BG_CARD, fg=FG, font=("Segoe UI Semibold", 9))
                self.bundle_count_lbl.pack(side="left")
                none_l = tk.Label(top_b, text="None", bg=BG_CARD, fg=DIM, cursor="hand2", font=("Segoe UI", 8, "underline"))
                none_l.pack(side="right", padx=(8, 0))
                none_l.bind("<Button-1>", lambda e: self._set_all_bundle(False))
                all_l = tk.Label(top_b, text="All", bg=BG_CARD, fg=BLU, cursor="hand2", font=("Segoe UI Semibold", 8, "underline"))
                all_l.pack(side="right")
                all_l.bind("<Button-1>", lambda e: self._set_all_bundle(True))
                for fp in files:
                    selected = not (self.unlock and is_secret_path(fp))
                    self.bundle_vars[fp] = v = tk.BooleanVar(value=selected)
                    self.bundle_modes[fp] = ("open" if selected else "locked") if self.unlock else "lock"
                    rf = tk.Frame(fcard, bg="#131c2c", highlightbackground=BORDER, highlightthickness=1, padx=6, pady=4)
                    rf.pack(fill="x", pady=2)
                    cb = tk.Checkbutton(rf, text=os.path.basename(fp), variable=v,
                                        command=lambda p=fp: self._on_bundle_check(p),
                                        bg="#131c2c", fg=FG, selectcolor=SLATE, activebackground="#131c2c",
                                        activeforeground=FG, font=("Segoe UI Semibold", 9), anchor="w")
                    cb.pack(side="left", fill="x", expand=True)
                    pill = tk.Label(rf, text="", bg=GRN, fg="#ffffff", padx=8, pady=2,
                                    cursor="hand2", font=("Segoe UI Semibold", 8))
                    pill.pack(side="right", padx=(6, 0))
                    pill.bind("<Button-1>", lambda e, p=fp: self._cycle_bundle_mode(p))
                    self.bundle_pills[fp] = pill
                if self.unlock:
                    self.lease_var = tk.BooleanVar(value=bool(req.get("lease_feature")))
                    tk.Checkbutton(
                        fcard,
                        text="🔒 Relock automatically when this feature is saved",
                        variable=self.lease_var, bg=BG_CARD, fg=DIM, selectcolor=SLATE,
                        activebackground=BG_CARD, activeforeground=FG, font=("Segoe UI", 8),
                    ).pack(anchor="w", pady=(6, 0))
                tk.Label(fcard, text=os.path.dirname(files[0]), bg=BG_CARD, fg=MUTED, anchor="w",
                         font=("Segoe UI", 8), wraplength=326, justify="left").pack(fill="x", pady=(4, 0))
            else:
                names = "\n".join(os.path.basename(p) for p in files[:4]) + (f"\n+{len(files) - 4} more" if len(files) > 4 else "")
                tk.Label(fcard, text=names, bg=BG_CARD, fg=FG, anchor="w", justify="left", font=("Segoe UI Semibold", 11)).pack(fill="x")
                tk.Label(fcard, text=os.path.dirname(files[0]), bg=BG_CARD, fg=MUTED, anchor="w", font=("Segoe UI", 8), wraplength=326, justify="left").pack(fill="x", pady=(2, 0))

        if self.why_cut:
            tk.Label(body, text="The whole reason: " + self.base_why, bg=BG_APP, fg=FG, anchor="w", justify="left", wraplength=352, font=("Segoe UI", 9)).pack(fill="x", pady=(6, 0))

        detail = {
            "propose_section": lambda: f"Locks only the '{req.get('section')}' part — the rest of this file stays open for normal work.",
            "seal": lambda: ("\n".join(
                f"• {ft.get('name')}  ({ft.get('importance')}, {ft.get('role')}, {ft.get('power')} power, {ft.get('proof')}) · {len(ft.get('files') or [])} file(s)"
                for ft in req["features"][:12]) + (f"\n+{len(req['features']) - 12} more" if len(req["features"]) > 12 else "")
                + "\n\nEach one gets its own snapshot, so you can rewind just that feature later."
                + (" Its files are locked too." if req.get("lock") else " Files stay open for work.")) if req.get("features") else
                f"{req.get('count', '?')} files" + (" — snapshot + lock current files" if req.get("lock") else " — snapshot only") + " · new files stay free",
            "rewind": lambda: f"Restore '{req.get('name')}' ({req.get('time')}) · newer files safely moved aside",
            "blackbox_restore": lambda: f"Bring back {req.get('count', '?')} saved file(s) · newer files stay untouched",
            "publish": lambda: req.get("command", ""),
            "alerts": lambda: (f"Turn ON phone alerts (ntfy topic: {req.get('topic')})" if req.get("topic") else "Turn phone alerts OFF"),
            "broken": lambda: "Failing checks: " + (req.get("why") or ""),
        }.get(self.kind)
        if self.kind == "publish" and req.get("leaks"):     # names and places only; the key itself is never shown
            import lockout_keys
            tk.Label(body, text="⚠  Private keys would go online:\n" + "\n".join("•  " + lockout_keys.say(x) for x in req["leaks"]) + "\nPress No, then ask your AI to take them out. " + lockout_keys.REPLACE,
                     bg="#3b0d11", fg="#ffffff", anchor="w", justify="left", wraplength=336, padx=8, pady=6, font=("Segoe UI Semibold", 9)).pack(fill="x", pady=(6, 0))
        if self.kind == "publish":
            tk.Label(body, text="Press No even if you asked. Once a key is online, anyone can copy it." if req.get("leaks") else "If you didn't ask for this, press No.", bg=BG_APP, fg=AMB, anchor="w", justify="left", wraplength=352,
                     font=("Segoe UI Semibold", 9)).pack(fill="x", pady=(6, 0))

        if detail:
            dcard = tk.Frame(body, bg=BG_CARD, highlightbackground=BORDER, highlightthickness=1, padx=10, pady=7)
            dcard.pack(fill="x", pady=(6, 0))
            tk.Label(dcard, text=detail(), bg=BG_CARD, fg=FG, anchor="w", justify="left", wraplength=326,
                     font=("Consolas" if self.kind == "publish" else "Segoe UI Semibold", 9)).pack(fill="x")

        self.lost_lbl = None
        if self.kind == "rewind":                                    # every file that loses newer edits, filled in once they've been compared
            self.lost_lbl = tk.Label(body, text="Checking which files would lose newer edits...", bg=BG_APP, fg=FG, anchor="w", justify="left", wraplength=352, font=("Segoe UI", 9))
            self.lost_lbl.pack(fill="x", pady=(6, 0))
        self.ref_lbl = tk.Label(body, text="", bg=BG_APP, fg=AMB, anchor="w", justify="left", wraplength=352, font=("Segoe UI Semibold", 9))
        self.ref_lbl.pack(fill="x", pady=(4, 0))

        if self.edit:
            self.add_diff(body)

        row = tk.Frame(w, bg=BG_APP, padx=12, pady=6); row.pack(fill="x")
        self.row = row
        self.plus, self.minus = ("apply" if self.edit else "allow" if self.unlock else "lock"), (self.open_deny if (self.unlock or self.edit) else self.open_later)
        if self.special:
            label, self.plus = {
                "propose_section": ("Protect This Part", "lock"),
                "seal": ("Save Features" if req.get("features") else "Save Copy", "allow"),
                "rewind": ("Bring Back Copy", "allow"),
                "blackbox_restore": (f"Bring Back {req.get('count', '')} Files".replace("  ", " "), "allow"),
                "publish": (self.leak_yes() if req.get("leaks") else "Allow Publishing", "allow"),
                "alerts": ("Save Alert Setting", "allow"),
                "broken": ("Got It", "ok"),
            }[self.kind]
            if self.kind == "publish":      # on red, No is always first (left), like on the stop sign
                self.no_full = self.pbtn(row, "Stop Publishing  (Num −)", SLATE, SLATE_H, self.open_deny); self.minus = self.open_deny
            yes_btn = self.pbtn(row, f"{label}  (Num +)", color, hover, lambda: self.answer(self.plus))
            if self.kind == "publish":
                yes_btn.pack_configure(padx=(int(44 * top.winfo_fpixels("1i") / 96), 3))      # well clear of where No is on the stop sign
            if self.kind == "propose_section":
                self.no_full = self.pbtn(row, "Ask Me Later  (Num −)", SLATE, SLATE_H, self.open_later); self.minus = self.open_later
                self.pbtn(row, "Keep Open", SLATE, SLATE_H, self.open_deny)
            elif self.kind == "publish":
                pass
            elif self.kind == "rewind":
                self.no_full = self.pbtn(row, "Keep Current Files  (Num −)", SLATE, SLATE_H, self.open_deny); self.minus = self.open_deny
            elif self.kind != "broken":
                self.no_full = self.pbtn(row, "Not Now  (Num −)", SLATE, SLATE_H, self.open_deny); self.minus = self.open_deny
            else:
                self.minus = lambda: self.answer("ok")
        elif self.edit:
            self.pbtn(row, "Allow This Change  (Num +)", color, hover, lambda: self.answer("apply"))
            self.no_full = self.pbtn(row, "Keep My Version  (Num −)", SLATE, SLATE_H, self.open_deny)
        elif self.unlock:
            self.no_full = self.pbtn(row, "Keep Locked  (Num −)", SLATE, SLATE_H, self.open_deny)
            self.dur = self.pbtn(row, "Change Time  (Num *)", SLATE, SLATE_H, self.cycle)      # only the Yes button names the time, so there are never two "1 hour" buttons
            self.allow_btn = self.pbtn(row, self._unlock_btn_text(), color, hover, lambda: self.answer("allow"))
        else:
            lock_lbl = f"Lock {len(files)} Files" if len(files) > 1 else "Lock This File"
            self.lock_btn = self.pbtn(row, f"{lock_lbl}  (Num +)", color, hover, lambda: self.answer("lock"))
            self.no_full = self.pbtn(row, "Ask Me Later  (Num −)", SLATE, SLATE_H, self.open_later)
            self.pbtn(row, "Stop Asking", SLATE, SLATE_H, self.open_never)
        if self.is_bundle:
            self._refresh_bundle_ui()

        self.panel = tk.Frame(top, bg=BG_CARD, highlightbackground=BORDER, highlightthickness=1)
        self.panel_kind = None
        self.snooze_until = req.get("snooze_until") or 0

        foot = self.foot = tk.Frame(w, bg=BG_SIDE, padx=14, pady=7); foot.pack(fill="x", pady=(4, 0))
        self.mine = tk.Label(foot, text="", bg=BG_SIDE, fg=MUTED, anchor="w", justify="left", font=("Segoe UI", 8), wraplength=340)
        self.mine.pack(fill="x")
        links = tk.Frame(foot, bg=BG_SIDE); links.pack(fill="x", pady=(3, 0))
        trail_lnk = tk.Label(links, text="🔎 See what happened", bg=BG_SIDE, fg=DIM, cursor="hand2", font=("Segoe UI", 8, "underline"))
        trail_lnk.pack(side="left")
        trail_lnk.bind("<Button-1>", lambda e: self.open_trail())
        self.short_lnk = tk.Label(links, text="▴ Short view", bg=BG_SIDE, fg=DIM, cursor="hand2", font=("Segoe UI", 8, "underline"))
        self.short_lnk.bind("<Button-1>", lambda e: self.show_face())
        keys = tk.Label(links, text="⌨ Choose my keys", bg=BG_SIDE, fg=DIM, cursor="hand2", font=("Segoe UI", 8, "underline"))
        keys.pack(side="right")
        keys.bind("<Button-1>", lambda e: self.open_keys())
        self.msg = tk.Label(foot, text="", bg=BG_SIDE, fg=DIM, anchor="w", font=("Segoe UI", 8))

        w = top
        w.bind("<Key>", self.key)
        w.bind("<KeyRelease>", self.key_up)
        w.bind("<FocusOut>", lambda e: self.hold_stop())
        w.protocol("WM_DELETE_WINDOW", self.x_pressed)   # the red X = "not now": hide for 15 min, never a yes
        self.refresh_mine()
        style_window(w, border_hex=color, caption_hex=BG_SIDE)
        self.wraps = [(c, int(c.cget("wraplength"))) for c in [self.why_lbl, *self.walk(body)] if isinstance(c, tk.Label) and int(c.cget("wraplength") or 0) > 0]
        self.texts = [(c, int(c.cget("width")), int(c.cget("height"))) for c in self.walk(body) if isinstance(c, tk.Text)]
        if faces and not req.get("plain") and not getattr(self, "preview_unavailable", False):
            try:
                self.face = faces.Face(self)
                if self.trail_banner.winfo_manager() and self.kind in ("propose_edit", "propose_lock"):
                    self.face.say(self.trail_banner.cget("text").lstrip("ℹ "))
                self.short_lnk.pack(side="left", padx=(12, 0))
                if not getattr(self.face, "crowded", False):
                    self.show_face()
            except Exception:                   # the details always work
                if lo.test_mode():
                    raise
                if self.face:
                    self.face.destroy()
                self.face, self.shown = None, "full"
                self.hold_btns = [b for b in self.hold_btns if b.winfo_exists()]
                self.full.pack(fill="both", expand=True)
        self.fit()

    def show_face(self):
        """The short view: one shape per color."""
        if not self.face or self.shown == "face":
            return
        if self.panel_kind:
            self.clear_panel()
        self.full.pack_forget(); self.face.pack(fill="both", expand=True)
        self.shown = "face"; self.pin = None; self.fit_soon()

    def show_full(self):
        """Everything there is to know about this request."""
        if self.shown == "full" or not self.face:
            return
        self.hold_stop()
        if self.panel_kind:
            self.clear_panel()
        was = self.middle(getattr(self.face, "no", None))
        self.face.pack_forget(); self.full.pack(fill="both", expand=True)
        self.shown = "full"; self.cut(); self.fit(); self.keep_no_still(was)

    @staticmethod
    def middle(b):
        try:
            return (b.winfo_rootx() + b.winfo_width() // 2, b.winfo_rooty() + b.winfo_height() // 2) if b is not None and b.winfo_ismapped() else None
        except tk.TclError:
            return None

    def keep_no_still(self, was):
        """No stays where it was when the details open, so a second press can't land on Yes. place() does the moving."""
        self.pin = was
        for ms in (1, 40, 120, 250):                 # Windows takes a moment to lay the bigger window out
            self.app.root.after(ms, lambda: self.pin == was and self.win.winfo_exists() and self.follow())

    def show_lost(self, lost):
        """Details of going back: every file that loses newer edits, and where the newer version is kept."""
        if not self.lost_lbl:
            return
        names = [str(n).replace("\\", "/") for n in lost.get("changed") or []]
        if "changed" not in lost:
            t = "Newer edits in these files are replaced."
        elif names:
            t = f"These {len(names)} files lose newer edits:" if len(names) > 1 else "This file loses newer edits:"
            t += "\n" + "\n".join("•  " + n for n in names)
        else:
            t = "No file loses newer edits."
        if names or "changed" not in lost:
            t += "\nLockout keeps the newer versions. To get one back: open Lockout, Settings, See Stopped Changes."
        self.lost_lbl.config(text=t)

    def leak_yes(self):
        n = [x for x in self.req.get("leaks") or [] if isinstance(x, dict)]
        sure = any(x.get("sure") for x in n)
        return f"Publish with my key{'s' if len(n) > 1 else ''} showing" if sure else "Publish anyway"

    def cut(self):
        """The compact view has a silhouette. Details and expanded controls have a title bar."""
        if not self.face:
            return
        want = self.shown == "face" and not self.panel_kind
        try:
            now = (self.hwnd(), self.win.winfo_width(), self.win.winfo_height()) if want else None
            if now != getattr(self, "cut_for", None):
                faces.cut_window(self.hwnd(), self.face if want else None)
                self.cut_for = now
        except Exception:
            pass

    def wmin(self):
        return 10 if self.shown == "face" else 410

    # ---------- red: Yes has to be held ----------
    def hold_start(self):
        if self.holding or getattr(self, "busy", False) or self.panel_kind or (time.time() - self.armed_at) * 1000 < ARM_MS:
            return
        self.holding = time.time(); self.hold_tick()

    def hold_tick(self):
        if not self.holding:
            return
        if self.hidden or getattr(self, "busy", False):
            return self.hold_stop()
        part = (time.time() - self.holding) * 1000 / max(1, HOLD_MS)
        for b in self.hold_btns:
            b.progress(part)
        if part >= 1:
            self.hold_stop(); self.answer(self.plus)
        else:
            self.win.after(25, self.hold_tick)

    def hold_stop(self):
        if self.holding:
            self.holding = 0
            for b in self.hold_btns:
                try:
                    b.progress(0)
                except tk.TclError:
                    pass

    def key_up(self, e):
        norm_key(e)
        if getattr(e, "keycode", 0) == keymap()["yes"][0] or e.keysym == "KP_Add":
            self.hold_stop()

    @staticmethod
    def walk(p):
        for c in p.winfo_children():
            yield c
            yield from Popup.walk(c)

    def fit_soon(self):
        if not self.fit_pending:
            self.fit_pending = True
            self.win.after_idle(self.fit)

    def fit(self):
        """Normal size for a normal message. Lots of text: grow wider (up to 3 popups across) while staying at most
        2 popups tall; past that size the text area scrolls. Never taller than the screen, buttons always visible."""
        self.fit_pending = False
        if getattr(self, "fitting", False):   # resizing below fires <Configure> again; never fit inside a fit
            return
        self.fitting = True
        try:
            self._fit()
        finally:
            self.fitting = False

    def _fit(self):
        w = self.win
        try:
            w.update_idletasks()
            sc = w.winfo_fpixels("1i") / 96.0
            sw = u32.GetSystemMetrics(0); sh = u32.GetSystemMetrics(1)
        except Exception:
            return
        if self.shown == "face":
            return self._fit_face()
        W0 = 410; H0 = int(330 * sc)
        need = max(x.winfo_reqwidth() for x in (self.hdr, self.row, self.foot))     # the buttons can be wider than the text: then use that room
        max_h = min(2 * H0, sh - 120)
        chrome = w.winfo_reqheight() - self.canvas.winfo_reqheight()   # header, buttons, footer: always shown
        for cols in (1, 2, 3):
            width = min(max(cols * W0, need), sw - 40)
            grow = width - W0
            for lbl, base in self.wraps:
                lbl.configure(wraplength=base + grow)
            for t, tw, th in self.texts:   # the diff box gets wider and shows more lines as the popup grows
                t.configure(width=tw + grow // 7, height=max(th, min(int(t.index("end-1c").split(".")[0]), th * cols)))
            self.body.update_idletasks()
            if chrome + self.body.winfo_reqheight() <= max_h or width >= sw - 40:
                break
        bh = self.body.winfo_reqheight()
        view = max(60, min(bh, max_h - chrome))
        scroll = bh > view
        if scroll and not self.sbar.winfo_ismapped():
            self.sbar.pack(side="right", fill="y", before=self.canvas)
        elif not scroll and self.sbar.winfo_ismapped():
            self.sbar.pack_forget()
        inner = width - (self.sbar.winfo_reqwidth() if scroll else 0)
        self.canvas.itemconfigure(self.body_id, width=inner)
        self.canvas.configure(width=inner, height=view, scrollregion=(0, 0, inner, bh))
        w.update_idletasks()
        if self.placed:
            nw, nh = max(w.winfo_reqwidth(), W0), w.winfo_reqheight()
            vx, vy = u32.GetSystemMetrics(76), u32.GetSystemMetrics(77)
            vw, vh = u32.GetSystemMetrics(78), u32.GetSystemMetrics(79)
            px = max(vx, min(self.placed[0], vx + vw - nw))
            py = max(vy, min(self.placed[1], vy + vh - nh - 40))
            w.geometry(f"{nw}x{nh}+{px}+{py}")
            self.placed = (px, py)

    def _fit_face(self):
        w = self.win
        w.update_idletasks()
        if self.placed:
            nw, nh = w.winfo_reqwidth(), w.winfo_reqheight()
            vx, vy = u32.GetSystemMetrics(76), u32.GetSystemMetrics(77)
            vw, vh = u32.GetSystemMetrics(78), u32.GetSystemMetrics(79)
            px, py = max(vx, min(self.placed[0], vx + vw - nw)), max(vy, min(self.placed[1], vy + vh - nh - 40))
            w.geometry(f"{nw}x{nh}+{px}+{py}"); self.placed = (px, py)
            w.update_idletasks()
        self.cut()

    def wheel(self, e):
        if self.sbar.winfo_ismapped() and not isinstance(e.widget, tk.Text):
            self.canvas.yview_scroll(-1 if e.delta > 0 else 1, "units")

    @staticmethod
    def keyed(text):
        """Button text with the user's chosen keys in place of the default numpad names."""
        k = keymap()
        return text.replace("Num +", k["yes"][1]).replace("Num −", k["no"][1]).replace("Num *", k["time"][1])

    def pbtn(self, parent, text, bg, hover, cmd):
        fg = "#081018" if bg == AMB else "#ffffff"
        hold = self.red and "Num +" in text and faces and HOLD_MS
        if hold:
            text = text.replace("(Num +)", "(hold Num +)")
        b = faces.HoldButton(parent, pop=self, text=self.keyed(text), bg=bg, hover=hover, fg=fg, parent_bg=parent.cget("bg"), pad_x=12, height=32) if hold else PillButton(parent, text=self.keyed(text), command=cmd, bg=bg, hover=hover, fg=fg, parent_bg=parent.cget("bg"), pad_x=12, height=32)
        b.pack(side="left", padx=3, expand=True, fill="x")
        if any(s in text for s in ("Num +", "Num −", "Num *")):
            self.key_btns = getattr(self, "key_btns", []) + [(b, text)]
        return b

    def relabel(self):
        for b, text in getattr(self, "key_btns", []):
            try:
                b.set_text(self.keyed(text))
            except Exception:
                pass
        if self.unlock:
            self.show_dur()
        elif self.face:
            self.face.draw()

    def open_trail(self):
        if not lockout_trail:
            return
        info = lockout_trail.explain_request_trail(self.req)
        steps_txt = "\n".join(info["steps"][-6:]) if info["steps"] else "No earlier steps recorded yet."
        btns = self.open_panel("trail", f"{info['series_tag']} — {info['headline']}\n\n{steps_txt}\n\nNext: {info['next_action']}")
        def copy_diag():
            txt = lockout_trail.format_support_details(self.req)
            self.app.root.clipboard_clear(); self.app.root.clipboard_append(txt); self.app.root.update()
            try:
                self.app.toast("Support details copied (keys, code, and chats excluded).", 4500)
            except Exception:
                pass
        self.pbtn(btns, "Copy support details", BLU, BLU_H, copy_diag)
        self.pbtn(btns, "Back  (Esc)", SLATE, SLATE_H, self.clear_panel)

    def open_keys(self):
        """Pick the three keys: press the new key for Yes, then No, then How long. Esc cancels."""
        k = keymap()
        self.new_keys, self.key_step = {}, 0
        btns = self.open_panel("keys", f"Press the key for YES  (now {k['yes'][1]}).  No numpad? Click Laptop below.  Esc = cancel")
        self.keys_lbl = self.panel.winfo_children()[0]
        self.pbtn(btns, "Laptop (F9/F10/F8)", BLU, BLU_H, self.laptop_keys)
        self.pbtn(btns, "Numpad default", SLATE, SLATE_H, self.reset_keys)
        self.pbtn(btns, "Cancel", SLATE, SLATE_H, self.clear_panel)

    def laptop_keys(self):
        preset = {"yes": [120, "F9"], "no": [121, "F10"], "time": [119, "F8"]}
        d = load_protected(); d["keys"] = preset; save_protected(d)
        self.clear_panel(); self.app.relabel_all()
        try:
            self.app.toast("Laptop keys saved: Yes = F9 · No = F10 · How long = F8 · Jump = Alt+Shift+L", 6000)
        except Exception:
            pass

    def reset_keys(self):
        d = load_protected(); d.pop("keys", None); save_protected(d)
        self.clear_panel(); self.app.relabel_all()

    def take_key(self, e):
        roles = [("yes", "YES"), ("no", "NO / Not now"), ("time", "HOW LONG (unlock popups)")]
        bad = key_problem(e, int(self.app.cfg.get("hotkey_vk", 0x6F)) if hasattr(self.app, "cfg") else 0x6F)
        if not bad and any(v[0] == e.keycode for v in self.new_keys.values()):
            bad = "you already picked that key"
        role, word = roles[self.key_step]
        if bad:
            self.keys_lbl.config(text=f"Not {key_name(e)}: {bad}. Press another key for {word}.", fg=RED); return
        self.new_keys[role] = [int(e.keycode), key_name(e)]
        self.key_step += 1
        if self.key_step < len(roles):
            self.keys_lbl.config(text=f"{word} = {key_name(e)}. Now press the key for {roles[self.key_step][1]}.", fg=FG); return
        d = load_protected(); d["keys"] = self.new_keys; save_protected(d)
        self.clear_panel(); self.app.relabel_all()
        try:
            self.app.toast("Keys saved: " + " · ".join(f"{w.split(' ')[0].title()} = {self.new_keys[r][1]}" for r, w in roles), 6000)
        except Exception:
            pass

    def add_diff(self, parent):
        try:
            before, after = diffs.texts(self.req)
            mc = diffs.machine_checks(before, after)
            d = diffs.diff_text(before, after, os.path.basename(self.req["paths"][0]), ctx=2, cap=300).splitlines()[2:]
        except Exception:
            self.preview_unavailable = True
            mc, d = {"added": "?", "removed": "?", "flags": ["The exact change could not be verified. Ask for a new request."]}, []
        tk.Label(parent, text=f"Red (−) = {mc['removed']} old line(s) out   ·   Green (+) = {mc['added']} new line(s) in" + ("   ⚠ " + "; ".join(mc["flags"]) if mc["flags"] else ""),
                 bg=BG_APP, fg=(AMB if mc["flags"] else DIM), anchor="w", justify="left", wraplength=352, font=("Segoe UI Semibold", 9)).pack(fill="x", pady=(6, 2))
        dbox = tk.Frame(parent, bg=BG_INPUT, highlightbackground=BORDER, highlightthickness=1)
        dbox.pack(fill="x")
        t = tk.Text(dbox, height=min(11, max(3, len(d))), width=46, bg=BG_INPUT, fg=FG, relief="flat", font=("Consolas", 8), wrap="none", padx=8, pady=6)
        for line in d:
            if line.startswith("@@"):
                m = re.search(r"\+(\d+)", line)
                line = f"── Around line {m.group(1)} ──" if m else "── Changed section ──"
                tag = "h"
            else:
                tag = "a" if line.startswith("+") else "r" if line.startswith("-") else ""
            t.insert("end", line + "\n", tag)
        t.tag_config("a", foreground="#34d399"); t.tag_config("r", foreground="#f87171"); t.tag_config("h", foreground=MUTED)
        t.config(state="disabled"); t.pack(fill="x")

    def refresh_mine(self):
        cid = self.chat.get("id")
        st = lo.state()
        locked = [e["path"] for e in (st.get("locks") or {}).values() if (e.get("chat") or {}).get("id") == cid]
        opened = [e["path"] for e in (st.get("temp") or {}).values() if (e.get("chat") or {}).get("id") == cid]
        raw_lbl = self.chat.get("label") or ""
        clean_lbl = f"this {self.who_short} chat" if ("process " in raw_lbl or not raw_lbl or raw_lbl == "unknown chat") else raw_lbl
        if not locked and not opened:
            lines = [f"Locked in {clean_lbl} so far: none yet"]
        else:
            lines = [f"In {clean_lbl}: {len(locked)} locked" + (f", {len(opened)} open" if opened else "")]
            lines += ["  🔒 " + os.path.basename(p) for p in locked[:5]] + ([f"  +{len(locked) - 5} more"] if len(locked) > 5 else [])
            lines += ["  🔓 " + os.path.basename(p) for p in opened[:3]]
        if lockout_stats:
            try:
                sm = lockout_stats.quick_summary()
                pt = (sm.get("projects") or {}).get(self.project_name) or {}
                mins = float(pt.get("minutes_saved") or sm.get("all_time_minutes") or 0)
                if mins > 0:
                    lines.append(f"⏱ Estimated time saved: {lockout_stats.format_duration_human(mins)}")
            except Exception:
                pass
        self.mine.config(text="\n".join(lines))

    def clear_panel(self):
        for c in self.panel.winfo_children():
            c.destroy()
        self.panel.pack_forget(); self.panel_kind = None
        if getattr(self, "flip_back", False):
            self.flip_back = False; self.show_face()
        self.fit_soon()
        self.win.focus_force()

    def open_panel(self, kind, text):
        for c in self.panel.winfo_children():
            c.destroy()
        self.hold_stop()
        if self.shown == "face" and self.face.shape == "red":      # there's no room on a stop sign
            self.show_full(); self.flip_back = True
        self.panel_kind = kind
        if self.shown == "face":
            self.panel.pack(fill="x", padx=12, pady=(8, 8))
        else:
            self.panel.pack(in_=self.full, fill="x", padx=12, pady=(0, 8), after=self.row); self.panel.lift()
        tk.Label(self.panel, text=text, bg=BG_CARD, fg=FG, anchor="w", justify="left", wraplength=326,
                 font=("Segoe UI", 9)).pack(fill="x", padx=10, pady=(8, 4))
        btns = tk.Frame(self.panel, bg=BG_CARD); btns.pack(fill="x", padx=8, pady=(2, 8))
        self.fit_soon()
        return btns

    def open_deny(self):
        btns = self.open_panel("deny", f"Tell {self.req.get('by') or 'the AI'} why (optional), then Enter. "
                                       f"Or just press {keymap()['no'][1]} again to say No.")
        self.reason = tk.Entry(self.panel, bg=BG_INPUT, fg=FG, insertbackground=FG, relief="flat",
                               highlightbackground=BORDER, highlightthickness=1, font=("Segoe UI", 10))
        self.reason.pack(fill="x", padx=10, pady=(0, 6), ipady=4, before=btns); self.reason.focus_set()
        self.pbtn(btns, 'Send "No"  (Enter)', RED, RED_H, self.confirm)
        self.pbtn(btns, "Back  (Esc)", SLATE, SLATE_H, self.clear_panel)

    def open_later(self):
        btns = self.open_panel("later", "Ask me again in:")
        for label, sec in (("15 min", 900), ("1 hour", 3600), ("Ask Me Tomorrow", 86400)):
            self.pbtn(btns, label, SLATE, SLATE_H, lambda sec=sec: self.snooze(sec))
        self.pbtn(btns, "Back  (Esc)", SLATE, SLATE_H, self.clear_panel)

    def open_never(self):
        names = ", ".join(os.path.basename(p) for p in (self.req.get("paths") or [])[:3])
        btns = self.open_panel("never", f"Stop asking about {names}? Lockout will take it off the list of suggested locks.")
        self.pbtn(btns, "Stop Asking  (Enter)", RED, RED_H, self.confirm)
        self.pbtn(btns, "Back  (Esc)", SLATE, SLATE_H, self.clear_panel)

    def confirm(self):
        if self.panel_kind == "deny":
            self.answer("deny", self.reason.get().strip())
        elif self.panel_kind == "never":
            self.answer("never")

    def snooze(self, sec):
        self.snooze_until = time.time() + sec
        self.clear_panel()
        self.win.withdraw(); self.hidden = True
        self.app.update_strip()
        req = {"action": "approve", "id": self.id, "approval_token": self.req.get("approval_token"), "choice": "later", "minutes": max(1, sec // 60)}
        threading.Thread(target=lambda: lo.pipe_call(req), daemon=True).start()

    def x_pressed(self):
        """Red X: put it away for 15 minutes. Nothing is allowed or locked; the AI just keeps waiting (or times out)."""
        if getattr(self, "busy", False):
            return
        if self.kind in ("lock", "propose_lock", "propose_section") or self.minus == self.open_later:
            self.snooze(900)
        else:
            self.snooze_until = time.time() + 900
            self.clear_panel()
            self.win.withdraw(); self.hidden = True
            self.app.update_strip()
        try:
            self.app.toast("Hidden for 15 minutes. Nothing was approved.", 5000)
        except Exception:
            pass

    def _resolve_bundle_path(self, target):
        files = list(self.bundle_vars.keys())
        if isinstance(target, int):
            return files[target] if 0 <= target < len(files) else None
        if target in self.bundle_vars:
            return target
        low = str(target).lower()
        for fp in files:
            if fp.lower() == low or os.path.basename(fp).lower() == low:
                return fp
        return None

    def selected_paths(self):
        if not self.bundle_vars:
            return list(self.req.get("paths") or [])
        return [fp for fp, v in self.bundle_vars.items() if v.get()]

    def set_file_checked(self, target, checked):
        fp = self._resolve_bundle_path(target)
        if not fp:
            return
        self.bundle_vars[fp].set(bool(checked))
        self._on_bundle_check(fp)

    def set_file_mode(self, target, mode):
        fp = self._resolve_bundle_path(target)
        if not fp:
            return
        mode = str(mode).lower()
        if self.unlock:
            if mode not in ("open", "exact_only", "locked"):
                mode = "open"
            self.bundle_modes[fp] = mode
            self.bundle_vars[fp].set(mode == "open")
        else:
            if mode not in ("lock", "skip"):
                mode = "lock"
            self.bundle_modes[fp] = mode
            self.bundle_vars[fp].set(mode == "lock")
        self._refresh_bundle_ui()

    def _on_bundle_check(self, fp):
        chk = bool(self.bundle_vars[fp].get())
        if self.unlock:
            self.bundle_modes[fp] = "open" if chk else "locked"
        else:
            self.bundle_modes[fp] = "lock" if chk else "skip"
        self._refresh_bundle_ui()

    def _cycle_bundle_mode(self, fp):
        cur = self.bundle_modes.get(fp, "open" if self.unlock else "lock")
        if self.unlock:
            nxt = {"open": "exact_only", "exact_only": "locked", "locked": "open"}.get(cur, "open")
        else:
            nxt = "skip" if cur == "lock" else "lock"
        self.set_file_mode(fp, nxt)

    def _set_all_bundle(self, checked):
        for fp in list(self.bundle_vars.keys()):
            selected = bool(checked) and not (self.unlock and is_secret_path(fp))
            self.bundle_vars[fp].set(selected)
            self.bundle_modes[fp] = ("open" if selected else "locked") if self.unlock else ("lock" if selected else "skip")
        self._refresh_bundle_ui()

    def _refresh_bundle_ui(self):
        if not self.bundle_vars:
            return
        total = len(self.bundle_vars)
        sel = len(self.selected_paths())
        if self.bundle_count_lbl:
            self.bundle_count_lbl.config(text=f"✔  {sel} of {total} files selected")
        for fp, pill in self.bundle_pills.items():
            mode = self.bundle_modes.get(fp, "open" if self.unlock else "lock")
            sec = is_secret_path(fp)
            if self.unlock:
                if mode == "open":
                    txt, bg, fg = ("Open Secret" if sec else "Open for Task"), AMB, "#081018"
                elif mode == "exact_only":
                    txt, bg, fg = "Exact Change Only", BLU, "#ffffff"
                else:
                    txt, bg, fg = ("Hide Values" if sec else "Keep Locked (Read Only)"), SLATE, "#e2e8f0"
            else:
                if mode == "lock":
                    txt, bg, fg = ("Lock + Hide Values" if sec else "Lock & Protect"), GRN, "#ffffff"
                else:
                    txt, bg, fg = "Leave Open", SLATE, "#e2e8f0"
            pill.config(text=txt, bg=bg, fg=fg)
        if self.unlock and hasattr(self, "allow_btn"):
            self.allow_btn.set_text(self.keyed(self._unlock_btn_text()))
        elif hasattr(self, "lock_btn"):
            lbl = "Skip All  (Num +)" if sel == 0 else f"Lock {sel} of {total} Files  (Num +)"
            self.lock_btn.set_text(self.keyed(lbl))
        if self.face:
            self.face.draw()

    def _unlock_btn_text(self):
        mins, lbl = DURATIONS[self.dur_i]
        if getattr(self, "is_bundle", False) and self.bundle_vars:
            sel = len(self.selected_paths())
            total = len(self.bundle_vars)
            if sel == 0:
                return f"Keep All Locked  ({self.yes_word()}Num +)"
            return f"Unlock {sel} of {total} Files  ({self.yes_word()}Num +)"
        return f"Unlock Until I Lock It Again  ({self.yes_word()}Num +)" if mins == 0 else f"Unlock for {lbl}  ({self.yes_word()}Num +)"

    def yes_word(self):
        return "hold " if self.red and faces and HOLD_MS else ""

    def open_words(self):
        mins, lbl = DURATIONS[self.dur_i]
        return "Open for good" if mins == 0 else f"Open {lbl}"

    def show_dur(self):
        if hasattr(self, "allow_btn"):
            self.allow_btn.set_text(self.keyed(self._unlock_btn_text()))
        if self.face:
            self.face.draw()

    def cycle(self):
        self.dur_i = (self.dur_i + 1) % len(DURATIONS); self.show_dur()
        d = load_protected(); d["approve_dur_i"] = self.dur_i; save_protected(d)

    def key(self, e):
        norm_key(e)
        if (time.time() - self.armed_at) * 1000 < ARM_MS:
            return
        k = e.keysym
        if self.panel_kind == "keys":
            if k == "Escape":
                self.clear_panel()
            else:
                self.take_key(e)
            return
        if self.panel_kind == "deny" and getattr(e, "keycode", 0) == keymap()["no"][0]:
            # second press of the No key = just say No (one key is enough; explaining why is optional)
            try:
                if e.char and self.reason.get().endswith(e.char):
                    self.reason.delete(len(self.reason.get()) - 1)
            except Exception:
                pass
            self.confirm()
            return "break"
        if self.panel_kind:
            if k in ("Return", "KP_Enter"):
                self.confirm()
            elif k == "Escape":
                self.clear_panel()
            return
        # Matched by the Windows key number: newer Tk reports the numpad + - * as plain "plus"/"minus"/"asterisk", and
        # the main keyboard's + - * (187/189/56) must never answer a popup. The user can pick other keys (⌨ Keys).
        code = getattr(e, "keycode", 0)
        km = keymap()
        default = lambda role, sym: km[role] == DEFAULT_KEYS[role] and k == sym
        if code == km["yes"][0] or default("yes", "KP_Add"):
            if self.red and HOLD_MS:
                self.hold_start()
            else:
                self.answer(self.plus)
        elif code == km["no"][0] or default("no", "KP_Subtract"):
            self.minus()
        elif (code == km["time"][0] or default("time", "KP_Multiply")) and self.unlock:
            self.cycle()

    def answer(self, choice, reason=""):
        if choice == "apply" and getattr(self, "preview_unavailable", False):
            return
        if getattr(self, "busy", False):
            return
        self.busy = True
        self.choice = choice
        self.win.withdraw()
        if lockout_trail:
            try:
                lockout_trail.record_step(self.req, "input_received", f"User chose '{choice}'", choice=choice, use_pipe=False)
            except Exception:
                pass
        req = {"action": "approve", "id": self.id, "approval_token": self.req.get("approval_token"), "choice": choice, "reason": reason,
               "minutes": DURATIONS[self.dur_i][0] if self.unlock else None}
        if getattr(self, "is_bundle", False) and self.bundle_vars:
            req["checked_paths"] = self.selected_paths()
            req["per_file_modes"] = dict(self.bundle_modes)
            if self.unlock and self.lease_var and self.lease_var.get():
                req["lease_feature"] = self.req.get("lease_feature") or "*"
        elif self.unlock and self.req.get("lease_feature"):
            req["lease_feature"] = self.req.get("lease_feature")

        def run():
            if lockout_trail:
                try:
                    lockout_trail.record_step(self.req, "pipe_sent", "Sent answer to Windows protection", choice=choice, use_pipe=False)
                except Exception:
                    pass
            r = lo.pipe_call(req)
            if lockout_trail:
                try:
                    if r.get("ok"):
                        lockout_trail.record_step(self.req, "pipe_reply", str(r.get("msg") or "ok"), choice=choice, ok=True, use_pipe=False)
                    else:
                        lockout_trail.record_step(self.req, "pipe_error", str(r.get("msg") or "No reply from Windows protection"), choice=choice, ok=False, use_pipe=False)
                except Exception:
                    pass
            return r
        run_with_reply(self.app.root, run, lambda result: self.done(result) if self.win.winfo_exists() else None)

    def done(self, r):
        if r.get("ok"):
            self.app.close(self.id)
            self.tell_ai(r.get("msg") or "")
        else:
            self.busy = False
            self.win.deiconify(); self.app.grab(self)
            self.msg.pack(fill="x", pady=(2, 0))
            m = r.get("msg", "Didn't work.")
            try:
                if not ctypes.windll.shell32.IsUserAnAdmin() and "Admin" in m:
                    m = "This popup program isn't running with admin rights (an old copy is still open). Restart your PC to fix it."
            except Exception:
                pass
            self.msg.config(text=m, fg=RED)

    def tell_ai(self, msg):
        """A web AI (via Desktop Commander) only saw "access denied"; offer the user a one-click note to paste back to it."""
        if not self.edit or self.req.get("by") != "Desktop Commander" or self.choice not in ("apply", "deny"):
            return
        path = (self.req.get("paths") or [""])[0]; name = os.path.basename(path)
        if self.choice == "apply" and "fail" not in msg.lower() and "refused" not in msg.lower():
            note = f"AI Code Lockout: I approved your exact change to {path}. It's in the file now, so re-read it before changing it again."
            self.app.toast(f"✔  Applied the change to {name}. The AI still thinks it failed.", 15000, copy=note)
        elif self.choice == "deny":
            note = f"AI Code Lockout: I said no to your change to {path}. The file was not changed. Don't try to get around the lock; ask me instead."
            self.app.toast(f"✖  Said no to the change to {name}.", 15000, copy=note)

    def hwnd(self):
        return int(self.win.wm_frame(), 16)

    def owner_ok(self):
        if self.owner and u32.IsWindow(self.owner) and (not self.owner_pid or pid_of(self.owner) == self.owner_pid):
            return True
        if self.owner_pid:
            for h, p, t in lo._windows():
                if p == self.owner_pid:
                    self.owner = h; return True
        self.owner = 0
        return False

    def follow(self):
        if getattr(self, "busy", False):
            return
        if self.snooze_until > time.time() or self.checking:
            if not self.hidden:
                self.win.withdraw(); self.hidden = True
            return
        jumped = getattr(self, "jumped_until", 0) > time.time()   # the user clicked the red count bar: show it no matter what
        owner_away = self.owner_ok() and ((self.tab and not self.tab_showing()) or u32.IsIconic(self.owner)
                                          or not u32.IsWindowVisible(self.owner) or cloaked(self.owner))
        if not self.owner_ok() or (jumped and owner_away):
            if self.hidden:
                self.win.deiconify(); self.hidden = False
            self.win.attributes("-topmost", True)
            w, h = max(self.win.winfo_reqwidth(), self.wmin()), self.win.winfo_reqheight()
            self.place(self.win.winfo_screenwidth() // 2, self.win.winfo_screenheight() // 2, w, h)
            return
        if self.tab and not self.tab_showing():
            if not self.hidden:
                self.win.withdraw(); self.hidden = True
            return
        if u32.IsIconic(self.owner) or not u32.IsWindowVisible(self.owner) or cloaked(self.owner):
            if not self.hidden:
                self.win.withdraw(); self.hidden = True
            return
        if self.hidden:
            self.win.deiconify(); self.hidden = False
        if self.owner and not jumped and self.win.attributes("-topmost"):
            self.win.attributes("-topmost", False)   # back to riding on its AI's window after a count-bar jump
        L, T, R, B = rect(self.owner)
        w, h = max(self.win.winfo_reqwidth(), self.wmin()), self.win.winfo_reqheight()
        self.place((L + R) // 2, (T + B) // 2, w, h)
        me = self.hwnd()
        above = u32.GetWindow(self.owner, GW_HWNDPREV)
        if above != me:
            u32.SetWindowPos(me, above or 0, 0, 0, 0, 0, SWP)

    def place(self, cx, cy, w, h):
        """Keep the popup at its spot around (cx, cy). If the user dragged it, that becomes its new spot (no snapping back)."""
        m = re.match(r"\d+x\d+\+(-?\d+)\+(-?\d+)", self.win.geometry())
        cur = (int(m.group(1)), int(m.group(2))) if m else None
        if self.placed and cur and cur != self.placed and cur != self.came_from:      # still at its old spot = Windows hasn't moved it yet, not a drag
            self.off = (self.off[0] + cur[0] - self.placed[0], self.off[1] + cur[1] - self.placed[1])
            if self.pin:
                self.pin = (self.pin[0] + cur[0] - self.placed[0], self.pin[1] + cur[1] - self.placed[1])
        x, y = cx - w // 2 + self.off[0], cy - h // 2 + self.off[1]
        no = self.middle(self.no_full) if self.pin and self.shown == "full" else None
        if no:
            x, y = self.pin[0] - (no[0] - self.win.winfo_x()), self.pin[1] - (no[1] - self.win.winfo_y())
        vx, vy = u32.GetSystemMetrics(76), u32.GetSystemMetrics(77)          # keep it on screen (all monitors)
        vw, vh = u32.GetSystemMetrics(78), u32.GetSystemMetrics(79)
        x = max(vx, min(x, vx + vw - w)); y = max(vy, min(y, vy + vh - h - 40))
        if cur != (x, y):
            self.win.geometry(f"{w}x{h}+{x}+{y}"); self.came_from = cur
        else:
            self.came_from = None
        self.placed = (x, y)
        self.cut()

    def tab_showing(self):
        def title(h):
            n = u32.GetWindowTextLengthW(h); b = ctypes.create_unicode_buffer(n + 1); u32.GetWindowTextW(h, b, n + 1); return b.value
        def same(t):
            t = lo.tab_title(t).lower(); want = self.tab.lower()
            return bool(t) and (t == want or (len(want) > 6 and (want in t or t in want)))
        if same(title(self.owner)):
            return True
        for h, p, t in lo._windows():
            if p == self.owner_pid and h != self.owner and same(t):
                self.owner = h; return True
        return False

    def covered(self):
        me = self.hwnd(); L, T, R, B = rect(me)
        ignore = {x.lower() for x in self.app.cfg.get("focus_ignore", [])}
        h = u32.GetWindow(me, GW_HWNDPREV)
        while h:
            if u32.IsWindowVisible(h) and not u32.IsIconic(h) and not cloaked(h) and not (u32.GetWindowLongW(h, -20) & 0x20):
                l, t, r, b = rect(h)
                if l < R and r > L and t < B and b > T and r - l > 1 and b - t > 1:
                    p = pid_of(h)
                    if p != os.getpid() and exe_of(p) not in ignore:
                        return True
            h = u32.GetWindow(h, GW_HWNDPREV)
        return False

    def maybe_focus(self):
        if self.hidden or getattr(self, "busy", False) or not self.owner:
            self.arrived = self.arrived or self.hidden; return
        fg = u32.GetForegroundWindow()
        front = fg == self.owner or (fg and pid_of(fg) == self.owner_pid)
        # It takes the keyboard once, when the window it sits on comes to the front. If you're already typing there, it leaves the keys alone:
        # mouse over it, click it, or press the jump key. It never takes them just because you paused.
        if front and not self.was_front:
            switched = self.looked or self.arrived            # you just switched to this window (that key or click isn't typing)
            self.want_focus = switched or not self.app.typing()
            self.front_at = time.time() if switched else 0
        self.looked = True
        if not front or (self.front_at and self.app.key_tick > self.front_at + 0.6):
            self.want_focus = False
        if self.want_focus and time.time() - self.front_at > 1 and not self.covered():
            self.want_focus = False
            self.app.grab(self)
        self.was_front = front or fg == self.hwnd()


def is_human_only_request(req):
    """True when any target file in req is marked Human Approval Only or secret (never auto-applied by a second AI)."""
    locks = lo.locks() or {}
    for p in (req.get("paths") or []):
        e = locks.get(lo.norm(p))
        if isinstance(e, dict) and (e.get("human_only") or e.get("secret")):
            return True
    return False


class App:
    def __init__(self, root):
        self.root, self.cfg, self.pops = root, load_cfg(), {}
        root.withdraw()
        self.last_mouse = None
        self.mouse_tick = 0
        self.key_tick = 0
        self.strip = None
        self.toasts = []
        try:
            self.dc = lockout_dc.Watcher()
        except Exception:
            self.dc = None
        self.tray = None
        if lockout_tray and os.environ.get("AICL_NO_TRAY") != "1":
            try:
                self.tray = lockout_tray.TrayIcon(
                    on_show_waiting=lambda: self.root.after(0, self.jump),
                    on_exit=lambda: self.root.after(0, self.exit_lockout),
                    on_open_page=lambda page="overview": lockout_tray.open_dashboard(page),
                    on_relock_open=lambda: threading.Thread(target=lambda: lo.pipe_call({"action": "relock", "all": True}), daemon=True).start(),
                )
                self.tray.start()
            except Exception:
                self.tray = None
        root.after(300, self.poll)
        root.after(30, self.watch_mouse)
        root.after(150, self.tick)
        root.after(1000, self.reflash)
        threading.Thread(target=self.hotkey_thread, daemon=True).start()

    def poll(self):
        self.cfg = load_cfg()
        if self.dc:
            try:
                self.dc.scan()
            except Exception:
                pass
        pending = (lo.state().get("pending") or {}) if lo.installed() else {}
        rcfg = ref.load_cfg() if ref else {}
        pcfg = load_protected()
        auto_seen = getattr(self, "_auto_handled", None)
        if auto_seen is None:
            auto_seen = self._auto_handled = set()
        auto_seen.intersection_update(pending.keys())
        for pid, req in pending.items():
            existing = self.pops.get(pid)
            if existing and existing.req.get("approval_token") != req.get("approval_token"):
                self.close(pid)
            if pid not in self.pops and pid not in auto_seen:
                qa = quiet_autopilot_action(req, pcfg)
                if qa and not req.get("snooze_until"):
                    choice_q, toast_q = qa
                    auto_seen.add(pid)
                    def _run_quiet(req_id=pid, token=req.get("approval_token"), ch=choice_q, msg=toast_q):
                        r = lo.pipe_call({"action": "approve", "id": req_id, "approval_token": token,
                                          "choice": ch, "reason": "Quiet Autopilot"})
                        if r.get("ok"):
                            self.root.after(0, lambda: self.toast(msg, 4000))
                    threading.Thread(target=_run_quiet, daemon=True).start()
                    continue
                p = self.pops[pid] = Popup(self, req)
                gate = not req.get("force_popup") and rcfg.get("enabled") and lo.pro_msg("referee") is None and ((req["kind"] == "propose_edit" and rcfg.get("gate_edit")) or
                                                (req["kind"] == "propose_lock" and rcfg.get("gate_lock")))
                if gate and not getattr(p, "preview_unavailable", False) and not lo.request_has_secret(req) and not req.get("snooze_until") and not req.get("referee_done"):
                    p.checking = True; p.win.withdraw(); p.hidden = True
                    self.toast(f"⚖  Referee checking {req.get('by') or 'an AI'}'s {'change to' if p.edit else 'lock of'} "
                               f"{os.path.basename((req.get('paths') or [''])[0])}...", 5000)
                    run_with_reply(self.root, lambda popup=p: ref.judge(popup.req),
                                   lambda result, popup=p: self.verdict(popup, result))
                else:
                    self.show_new(p)
            elif pid in self.pops:
                self.pops[pid].snooze_until = max(self.pops[pid].snooze_until, req.get("snooze_until") or 0)
        for pid in [p for p in self.pops if p not in pending]:
            self.close(pid)
        for p in self.pops.values():
            p.refresh_mine()
        try:
            self.notices()
        except Exception:
            pass
        try:
            self.watch_guard()
        except Exception:
            pass
        self.update_strip()
        if self.tray:
            try:
                waiting_n = sum(1 for p in self.pops.values() if not getattr(p, "busy", False) and not p.checking)
                ts_txt = ""
                if lockout_stats:
                    try:
                        sm = lockout_stats.quick_summary()
                        if sm.get("all_time_minutes", 0) > 0:
                            ts_txt = lockout_stats.format_duration_human(sm["all_time_minutes"])
                    except Exception:
                        pass
                self.tray.update(waiting=waiting_n, locked=len(lo.locks()), guard_on=lo.guard_on(), time_saved_text=ts_txt)
            except Exception:
                pass
        self.root.after(400, self.poll)

    def exit_lockout(self):
        if not messagebox.askyesno(
            "Exit AI Code Lockout?",
            "Lockout will close and stop watching in the background. Locked files will stay locked.\n\n"
            "To start again, open AI Code Lockout and choose Turn protection back on.",
            default="no", parent=self.root,
        ):
            return
        temporary = lo.state().get("temp") or {}
        try:
            if temporary:
                result = lo.pipe_call({"action": "relock", "all": True})
                locked = lo.state().get("locks") or {}
                if not result.get("ok") or any(os.path.isfile(entry["path"]) and key not in locked
                                               for key, entry in temporary.items()):
                    raise RuntimeError("Some files are still open for changes. Lock them again, then try Exit.")
            self.stop_background_tasks()
        except (OSError, RuntimeError, subprocess.SubprocessError) as error:
            messagebox.showerror("Lockout is still open", str(error), parent=self.root)
            return
        self.tray.stop()
        self.root.destroy()

    @staticmethod
    def stop_background_tasks():
        # The watcher runs as SYSTEM and Windows restarts it while its task is enabled.
        script = r"""
$ErrorActionPreference = 'Stop'
$scheduler = New-Object -ComObject 'Schedule.Service'
$scheduler.Connect()
$folder = $scheduler.GetFolder('\')
$guard = $folder.GetTask('AI Code Lockout Guard')
$approver = $folder.GetTask('AI Code Lockout Approver')
$enabled = @($guard, $approver) | Where-Object { $_.Enabled }
$marker = Join-Path $env:AICL_EXIT_PUBLIC 'closed-by-you.txt'
$guardStopped = $false
try {
    foreach ($task in $enabled) { $task.Enabled = $false }
    if ($guard.GetInstances(0).Count -gt 0) {
        $guard.Stop(0)
        for ($i = 0; $i -lt 30 -and $guard.GetInstances(0).Count -gt 0; $i++) {
            Start-Sleep -Milliseconds 100
        }
        if ($guard.GetInstances(0).Count -gt 0) { throw 'The background watcher is still running.' }
        $guardStopped = $true
    }
    $status = Join-Path $env:AICL_EXIT_PUBLIC 'status.json'
    if (Test-Path -LiteralPath $status) { Remove-Item -LiteralPath $status }
    [IO.File]::WriteAllText($marker, [Guid]::NewGuid().ToString())
} catch {
    foreach ($task in $enabled) { try { $task.Enabled = $true } catch {} }
    if ($guardStopped) { try { $guard.Run($null) | Out-Null } catch {} }
    throw
}
"""
        powershell = lo.windows_tool("powershell")
        result = subprocess.run([powershell, "-NoProfile", "-NonInteractive", "-Command", script],
                                env=dict(os.environ, AICL_EXIT_PUBLIC=str(lo.PUBLIC)),
                                creationflags=subprocess.CREATE_NO_WINDOW, capture_output=True, timeout=25)
        if result.returncode:
            raise RuntimeError("Windows could not stop Lockout in the background. Try Exit again.")

    def show_new(self, p):
        p.checking = False
        winsound.MessageBeep(0x40)
        p.follow()
        p.maybe_focus()
        if p.owner:
            flash(p.owner, True)
        self.update_strip()

    def verdict(self, p, v):
        if self.pops.get(p.id) is not p:
            return
        name = os.path.basename((p.req.get("paths") or [""])[0])
        who = p.req.get("by") or "the AI"
        court = f"{who} · {v.get('referee') or 'no referee'} · {(p.req.get('paths') or [''])[0]} · {p.req.get('new_sha') or ''} · " \
                f"{v.get('verdict') or 'NO ANSWER'} · {v.get('summary') or '; '.join(v.get('notes') or [])}"
        threading.Thread(target=lambda: lo.pipe_call({"action": "court", "line": court}), daemon=True).start()
        rcfg = ref.load_cfg() if ref else {}
        human_only = is_human_only_request(p.req)
        advise_only = p.edit and (human_only or not bool(rcfg.get("auto_apply_edits", False)))
        if v.get("verdict") == "YES" and not advise_only:
            p.answer("apply" if p.edit else "lock", f"approved by {v['referee']} referee: {v.get('summary', '')}")
            self.toast(f"✔  {v['referee']} approved {who}'s {'change to' if p.edit else 'lock of'} {name}", 6000,
                       undo=(p.req["paths"][0] if p.edit else None))
        elif v.get("verdict") == "NO" and not advise_only:
            p.answer("deny", f"blocked by {v['referee']} referee: {v.get('critique') or v.get('summary', '')}")
            self.toast(f"✖  {v['referee']} sent {who}'s {'change to' if p.edit else 'lock of'} {name} back (they'll sort it out)", 6000)
        elif advise_only and v.get("verdict") in ("YES", "NO"):
            tag = " [Human Approval Only file]" if human_only else ""
            if v.get("verdict") == "YES":
                opinion = f"{v.get('referee') or 'Second AI'} opinion (Looks OK — you still decide){tag}: {v.get('summary') or 'matches what you asked'}"
            else:
                opinion = f"{v.get('referee') or 'Second AI'} opinion (Recommends saying No — you still decide){tag}: {v.get('critique') or v.get('summary') or 'flagged a concern'}"
            p.ref_lbl.config(text="⚖  " + opinion, **({"bg": "#8c0d16", "fg": "#ffffff", "padx": 8, "pady": 6, "font": ("Segoe UI Semibold", 11)} if v.get("verdict") == "NO" else {}))
            if getattr(p, "face", None) and p.kind in ("propose_edit", "propose_lock"):
                p.face.say(p.ref_lbl.cget("text"))
            p.fit_soon()
            self.show_new(p)
        else:
            retry_m = v.get("retry_in_minutes")
            if (not v.get("referee") and p.kind == "propose_lock" and retry_m is not None
                    and 1 <= int(retry_m) <= 5 and not getattr(p, "_retried_reset", False)
                    and not lo.test_mode() and load_protected().get("wait_short_reset", True)):
                p._retried_reset = True
                unit = "minute" if int(retry_m) == 1 else "minutes"
                self.toast(f"⚖  Review AI resets in {int(retry_m)} {unit} — waiting quietly to check {name}.", 6000)
                self.root.after(int(retry_m) * 60 * 1000 + 5000,
                                lambda pid=p.id: pid in self.pops and threading.Thread(target=self.referee, args=(self.pops[pid],), daemon=True).start())
                return
            if v.get("referee"):
                why_note = f"{v['referee']} reviewed this and wants your call: {v.get('summary') or 'needs your approval'}"
            else:
                reasons = [n for n in (v.get("notes") or []) if n] or ["no review AI could answer right now"]
                why_note = "Why Lockout is asking you directly:\n• " + "\n• ".join(reasons)
            p.ref_lbl.config(text="⚖  " + why_note)
            if getattr(p, "face", None) and p.kind in ("propose_edit", "propose_lock"):
                p.face.say(p.ref_lbl.cget("text"))
            p.fit_soon()
            self.show_new(p)

    # ---------- quiet corner notices ----------
    def notices(self):
        """Offers and warnings that don't need an answer. The words are written here, never by whoever asked for the notice."""
        now, st = time.time(), lo.state()
        seen = self.__dict__.setdefault("_notes_seen", set())
        for n in st.get("notices") or []:
            if not isinstance(n, dict) or n.get("id") in seen:
                continue
            seen.add(n.get("id"))
            if now - float(n.get("t") or 0) > 120:             # from before this program started
                continue
            names = ", ".join(os.path.basename(p) for p in (n.get("paths") or [])[:2])
            if n.get("note") == "save" and lo.pro_msg("seal") is None:
                name = (n.get("name") or "").strip()
                self.toast(f"You said {name or 'it'} works. Save a copy, so you can always go back to it?", 25000,
                           action=(f"Save {name}" if 0 < len(name) <= 18 else "Save it", lambda n=n: self.save_works(n)))
            elif n.get("note") == "key":
                self.toast(f"⚠  A private key ({n.get('name')}) ended up in {names}" + (", a file customers can open" if n.get("open") else "") + ". Your AI was told to take it out.", 20000)
            elif n.get("note") == "skip":
                paths = [p for p in n.get("paths") or [] if lo.is_nolock(p)]
                if paths:
                    self.toast(skip_words(paths), 30000, action=(
                        "Undo", lambda ps=paths: threading.Thread(target=lambda: lo.set_nolock(ps, False, "You"), daemon=True).start()))
        self.offer_everyday(now)

    # ---------- the guard itself ----------
    def watch_guard(self):
        """The guard restarts by itself within a minute. If it's still quiet after that, or its own files changed, say so loudly."""
        now = time.monotonic()
        if now < getattr(self, "_guard_look", 0):
            return
        gap, self._guard_look = now - getattr(self, "_guard_last", now), now + 2
        self._guard_last = now
        st = lo.read(lo.PUBLIC / "status.json", {}) if lo.installed() else {"t": time.time()}
        if time.time() - float(st.get("t") or 0) < GUARD_QUIET or gap > 20:      # fine, or this PC just woke up
            self._guard_gone = 0
        else:
            self._guard_gone = getattr(self, "_guard_gone", 0) or now
        gone = self._guard_gone and now - self._guard_gone > GUARD_ALARM
        changed = [str(x) for x in st.get("changed") or []]
        why = "stopped" if gone else "changed" if changed else ""
        box = getattr(self, "alarm", None)
        if box and box.winfo_exists() and box.why != why:
            box.destroy(); box = None                                             # it's fixed (or something else now)
        if not why:
            self._alarm_again = 0
        elif not (box and box.winfo_exists()) and now >= getattr(self, "_alarm_again", 0):
            self._alarm_again = now + 600                                         # closed, but still broken: back in ten minutes
            self.alarm = self.show_alarm(why, changed)

    def show_alarm(self, why, changed=()):
        t = tk.Toplevel(self.root); t.withdraw(); t.why = why
        t.title("AI Code Lockout needs you"); t.configure(bg=BG_APP); t.resizable(False, False); t.attributes("-topmost", True)
        head, text = alarm_words(why, changed)
        tk.Label(t, text=head, bg=RED, fg="#ffffff", font=("Segoe UI Semibold", 14), padx=20, pady=12, anchor="w").pack(fill="x")
        msg = tk.Label(t, text=text, bg=BG_APP, fg=FG, font=("Segoe UI", 10), wraplength=430, justify="left", padx=20, pady=14, anchor="w")
        msg.pack(fill="x")
        row = tk.Frame(t, bg=BG_APP); row.pack(fill="x", padx=20, pady=(0, 16))
        PillButton(row, text="Close", command=t.destroy, bg=SLATE, hover=SLATE_H, parent_bg=BG_APP, pad_x=16, height=32).pack(side="right")
        if why == "stopped":
            def start():
                msg.config(text="Starting it again. This takes a few seconds...")
                def told(good):
                    if t.winfo_exists() and not good:
                        msg.config(text="Windows couldn't start it. Restart this PC. If this message comes back, run the Lockout installer again. Your locks and saved copies stay.")
                run_with_reply(self.root, start_guard, told)
            PillButton(row, text="Start it again", command=start, bg=GRN, hover=GRN_H, parent_bg=BG_APP, pad_x=16, height=32).pack(side="right", padx=(0, 8))
        t.update_idletasks()
        w, h = t.winfo_reqwidth(), t.winfo_reqheight()
        t.geometry(f"+{(t.winfo_screenwidth() - w) // 2}+{(t.winfo_screenheight() - h) // 3}")
        t.deiconify(); t.lift()
        try:
            winsound.MessageBeep(winsound.MB_ICONHAND)
        except Exception:
            pass
        return t

    def save_works(self, n):
        root, name = n.get("project") or "", (n.get("name") or "").strip()
        files = [os.path.relpath(p, root).replace("\\", "/") for p in n.get("paths") or [] if lo.norm(p).startswith(lo.norm(root) + os.sep)]
        feat = {"name": (name[:1].upper() + name[1:]) if name else "What works now", "files": files, "about": "You said it works.", "built_by": "You"}
        threading.Thread(target=lambda: lo.seal_features(root, [feat], "You", False, ""), daemon=True).start()

    def offer_everyday(self, now):
        """Changelogs, logs and databases that were locked before Lockout learned to leave them open: one offer, once."""
        if now < getattr(self, "_everyday_at", 0) or not lo.installed():
            return
        self._everyday_at = now + 3600
        try:
            ev = lo.everyday_locks()
        except Exception:
            return
        told = load_protected().get("everyday_told") or []
        if not [p for p in ev if lo.norm(p) not in told]:
            return
        d = load_protected(); d["everyday_told"] = sorted({lo.norm(p) for p in ev} | set(told))[-500:]; save_protected(d)
        names = ", ".join(os.path.basename(p) for p in ev[:3]) + (f" and {len(ev) - 3} more" if len(ev) > 3 else "")
        self.toast(f"{len(ev)} locked file{'s change' if len(ev) != 1 else ' changes'} all the time ({names}). Leave {'them' if len(ev) != 1 else 'it'} open, so AIs stop asking?", 40000,
                   action=("Leave open", lambda: threading.Thread(target=lambda: lo.pipe_call({"action": "unlock", "paths": ev, "minutes": 0}), daemon=True).start()))

    def toast(self, text, ms, undo=None, copy=None, action=None):
        t = tk.Toplevel(self.root); t.withdraw(); t.overrideredirect(True); t.attributes("-topmost", True)
        t.configure(bg=BG_CARD, highlightbackground=BORDER, highlightthickness=1)
        lbl = tk.Label(t, text=text, bg=BG_CARD, fg=FG, font=("Segoe UI", 9), wraplength=340, justify="left", padx=12, pady=9)
        lbl.pack(side="left")
        if undo:
            b = PillButton(t, text="Undo", command=lambda: (lo.pipe_call({"action": "undo_edit", "path": undo}), t.destroy()),
                           bg=SLATE, hover=SLATE_H, parent_bg=BG_CARD, pad_x=10, height=26)
            b.pack(side="right", padx=8, pady=6)
        if action:
            PillButton(t, text="No", command=t.destroy, bg=SLATE, hover=SLATE_H, parent_bg=BG_CARD, pad_x=10, height=26).pack(side="right", padx=(0, 8), pady=6)
            PillButton(t, text=action[0], command=lambda: (action[1](), t.destroy()), bg=BLU, hover=BLU_H, parent_bg=BG_CARD, pad_x=10, height=26).pack(side="right", padx=8, pady=6)
        if copy:
            def do_copy():
                self.root.clipboard_clear(); self.root.clipboard_append(copy); self.root.update()
                lbl.config(text="Copied. Paste it into the AI's chat so it knows."); cb.destroy()
            cb = PillButton(t, text="Copy for AI", command=do_copy, bg=BLU, hover=BLU_H, parent_bg=BG_CARD, pad_x=10, height=26)
            cb.pack(side="right", padx=8, pady=6)
        t.update_idletasks()
        style_window(t, border_hex=BORDER, small_round=True)
        tray = u32.FindWindowW("Shell_TrayWnd", None)
        L, T, R, B = rect(tray) if tray else (0, self.root.winfo_screenheight() - 40, self.root.winfo_screenwidth(), 0)
        n = len([x for x in self.toasts if x.winfo_exists()])
        t.geometry(f"+{R - t.winfo_reqwidth() - 14}+{T - t.winfo_reqheight() - 42 - n * 58}")
        u32.ShowWindow(int(t.wm_frame(), 16) if not t.overrideredirect() else u32.GetParent(t.winfo_id()) or t.winfo_id(), 4)
        t.deiconify()
        self.toasts.append(t)
        self.root.after(ms, lambda: t.winfo_exists() and t.destroy())

    def typing(self):
        return time.time() - self.key_tick < TYPING_QUIET

    def tick(self):
        for p in list(self.pops.values()):
            try:
                p.follow(); p.maybe_focus()
            except Exception:
                pass
        self.root.after(150, self.tick)

    def reflash(self):
        for p in self.pops.values():
            if p.owner and not getattr(p, "busy", False) and p.snooze_until < time.time() and u32.GetForegroundWindow() not in (p.owner, p.hwnd()):
                flash(p.owner, True)
        self.root.after(15000, self.reflash)

    def close(self, pid):
        p = self.pops.pop(pid, None)
        if p:
            if p.owner and not any(q.owner == p.owner for q in self.pops.values()):
                flash(p.owner, False)
            p.win.destroy()
        self.update_strip()

    def grab(self, p):
        try:
            force_foreground(p.hwnd())
        except Exception:
            pass
        p.win.focus_force()
        p.armed_at = p.last_grab = time.time()

    def update_strip(self):
        counts = {}
        for p in self.pops.values():
            if not getattr(p, "busy", False) and not p.checking and p.snooze_until < time.time():
                counts[p.app_name] = counts.get(p.app_name, 0) + 1
        if not counts:
            if self.strip:
                self.strip.destroy(); self.strip = None
            return
        if not self.strip:
            s = self.strip = tk.Toplevel(self.root)
            s.title("AI Code Lockout count"); s.overrideredirect(True); s.attributes("-topmost", True); s.configure(bg=RED)
            self.strip_lbl = tk.Label(s, bg=RED, fg="white", font=("Segoe UI Semibold", 9), padx=10, pady=3, cursor="hand2")
            self.strip_lbl.pack()
            self.strip_lbl.bind("<Button-1>", lambda e: self.jump())
            style_window(s, border_hex=RED, small_round=True)
        self.strip_lbl.config(text="🔒  " + "   ·   ".join(f"{a}  {n}" for a, n in sorted(counts.items())))
        self.strip.update_idletasks()
        tray = u32.FindWindowW("Shell_TrayWnd", None)
        L, T, R, B = rect(tray) if tray else (0, self.root.winfo_screenheight() - 40, self.root.winfo_screenwidth(), self.root.winfo_screenheight())
        w, h = self.strip.winfo_reqwidth(), self.strip.winfo_reqheight()
        self.strip.geometry(f"+{R - w - 260}+{T - h - 4}")

    def watch_mouse(self):
        pt = wt.POINT(); u32.GetCursorPos(ctypes.byref(pt)); cur = (pt.x, pt.y)
        class LII(ctypes.Structure):
            _fields_ = [("cbSize", wt.UINT), ("dwTime", wt.DWORD)]
        li = LII(ctypes.sizeof(LII), 0); u32.GetLastInputInfo(ctypes.byref(li))
        now_tick = ctypes.windll.kernel32.GetTickCount()
        if cur != self.last_mouse:
            self.mouse_tick = now_tick
        elif li.dwTime != getattr(self, "last_input", 0) and li.dwTime - self.mouse_tick > 60:
            self.key_tick = time.time()
        self.last_input = li.dwTime
        if self.last_mouse and cur != self.last_mouse:
            fg = u32.GetForegroundWindow()
            for p in self.pops.values():
                if p.hidden or getattr(p, "busy", False) or p.checking:
                    continue
                if crosses(self.last_mouse, cur, rect(p.hwnd())) and fg != p.hwnd():
                    self.grab(p); break
        self.last_mouse = cur
        self.root.after(15, self.watch_mouse)

    def hotkey_thread(self):
        vk = int(self.cfg.get("hotkey_vk", 0x6F))  # 0x6F = numpad "/"
        ok1 = bool(vk and u32.RegisterHotKey(None, 1, 0x4000, vk))
        ok2 = bool(u32.RegisterHotKey(None, 2, 0x4000 | 0x0001 | 0x0004, 0x4C))  # Alt+Shift+L for laptops
        if not (ok1 or ok2):
            return
        msg = wt.MSG()
        while u32.GetMessageW(ctypes.byref(msg), None, 0, 0) != 0:
            if msg.message == 0x0312:
                self.root.after(0, self.jump)

    def relabel_all(self):
        for p in self.pops.values():
            p.relabel()

    def jump(self):
        """Red count bar / hotkey: bring the waiting popup up for real, even if its AI's window is behind others,
        minimized, or on another browser tab (then it shows in the middle of the screen for a while)."""
        now = time.time()
        live = [p for p in self.pops.values()
                if not getattr(p, "busy", False) and not p.checking and p.snooze_until <= now]
        if live:
            for p in live:
                p.jumped_until = now + 20
            p = live[-1]
            if p.owner and p.owner_ok():
                if u32.IsIconic(p.owner):
                    u32.ShowWindow(p.owner, 9)
                try:
                    force_foreground(p.owner)
                except Exception:
                    pass
            self.root.after(250, lambda: (p.follow(), self.grab(p)))
        else:
            h = u32.FindWindowW(None, "AI Code Lockout")
            if h:
                force_foreground(h)


def main():
    enable_dpi()
    _m = ctypes.windll.kernel32.CreateMutexW(None, False, "AICodeLockoutApprover" + os.environ.get("AICL_PIPE", ""))   # tests get their own
    if ctypes.windll.kernel32.GetLastError() != 183:
        root = tk.Tk(); __import__('lockout_ui').brand(root); App(root); root.mainloop()


if __name__ == "__main__":
    main()
