"""AI Code Lockout — Modern High-DPI Studio Dashboard (Zero PIN needed)."""
import ctypes, difflib, os, re, secrets, subprocess, sys, time, tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk   # no Windows file pickers: every choice happens inside the app
import lockout as lo
import lockout_j226 as j226
try:
    import lockout_trail
except Exception:
    lockout_trail = None
try:
    import lockout_stats
except Exception:
    lockout_stats = None
try:
    import lockout_blackbox
except Exception:
    lockout_blackbox = None
try:
    import lockout_receipt
except Exception:
    lockout_receipt = None
from lockout_ui import (
    BG_APP, BG_CARD, BG_INPUT, BG_SIDE, BORDER, DIM, FG, MUTED,
    AMB, AMB_H, BLU, BLU_H, GRN, GRN_H, RED, RED_H, SLATE, SLATE_H, VIO, VIO_H,
    PillButton, enable_dpi, load_cfg, save_cfg, style_window, ColorTally, Table, dot_headings)

FROZEN = bool(getattr(sys, "frozen", False))
HERE = os.path.dirname(sys.executable) if FROZEN else os.path.dirname(os.path.abspath(__file__))


def elevate(script, args=""):
    params = f'-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "{script}" -Silent {args}'
    return ctypes.windll.shell32.ShellExecuteW(None, "runas", lo.windows_tool("powershell"), params, None, 0) > 32


def my_sid():
    out = subprocess.run([lo.windows_tool("whoami"), "/user", "/fo", "csv", "/nh"], capture_output=True, text=True, creationflags=0x08000000).stdout
    return out.strip().split(",")[-1].strip('"')


PROJECT_MARKERS = (".git", "CHANGELOG.md", "package.json", "pyproject.toml", "Cargo.toml", "go.mod", ".lockout-project")
_project_cache = {}


def project_of(path):
    """The project folder a file belongs to: the nearest folder above it with a project marker
    (.git, CHANGELOG.md, package.json...). If none is found, the file's own folder."""
    folder = os.path.dirname(os.path.normpath(path))
    if folder in _project_cache:
        return _project_cache[folder]
    d, found = folder, None
    while True:
        try:
            if any(os.path.exists(os.path.join(d, m)) for m in PROJECT_MARKERS):
                found = d
                break
        except OSError:
            pass
        up = os.path.dirname(d)
        if up == d:
            break
        d = up
    _project_cache[folder] = found or folder
    return _project_cache[folder]


def flow(frame, widgets, gap=6):
    """Lay buttons out left to right, wrapping to a new row when the window is too narrow (nothing gets cut off)."""
    last = [None]
    def relayout(e=None):
        W = frame.winfo_width()
        if W < 50 or W == last[0]:
            return
        last[0] = W; x = y = rh = 0
        for w in widgets:
            ww, wh = w.winfo_reqwidth(), w.winfo_reqheight()
            if x and x + ww > W:
                x, y = 0, y + rh + gap; rh = 0
            w.place(x=x, y=y); x += ww + gap; rh = max(rh, wh)
        frame.configure(height=y + rh)
    frame.configure(height=max(w.winfo_reqheight() for w in widgets))
    frame.bind("<Configure>", relayout)
    sizes = {}

    def grew(e):                                             # its words changed (a count went from 9 to 10): lay the row out again
        s = (e.widget.winfo_reqwidth(), e.widget.winfo_reqheight())
        if sizes.get(e.widget) != s:
            sizes[e.widget] = s; last[0] = None; relayout()
    for w in widgets:
        w.bind("<Configure>", grew, add="+")


def sized(win, w, h):
    """Opens a small window big enough for its words on this screen's scaling, never bigger than the screen, and never draggable smaller than its words."""
    sc, sw, sh = max(1.0, win.winfo_fpixels("1i") / 96.0), win.winfo_screenwidth() - 60, win.winfo_screenheight() - 110
    win.geometry(f"{min(int(w * sc), sw)}x{min(int(h * sc), sh)}")

    def fit():
        try:
            wrap_words(win); win.update_idletasks()
            nw, nh = min(max(win.winfo_width(), win.winfo_reqwidth()), sw), min(max(win.winfo_height(), win.winfo_reqheight()), sh)
            win.geometry(f"{nw}x{nh}"); win.minsize(min(nw, int(w * sc)), min(nh, win.winfo_reqheight()))
            x, y = max(0, min(win.winfo_x(), sw + 40 - nw)), max(0, min(win.winfo_y(), sh + 40 - nh))
            if (x, y) != (win.winfo_x(), win.winfo_y()):
                win.geometry(f"+{x}+{y}")
        except tk.TclError:
            pass
    win.after(30, fit)


def wrap_words(top):
    """Every line of text under `top` wraps to the room it has, so a narrow window or big Windows scaling never cuts a word off."""
    todo = [top]
    while todo:
        w = todo.pop(); todo += w.winfo_children()
        if type(w) is tk.Label and w.winfo_manager() == "pack" and w.pack_info()["side"] == "top" and not w.bind("<Configure>"):
            gap = w.pack_info()["padx"]; gap = sum(gap) if isinstance(gap, tuple) else 2 * int(gap)

            def fit(e=None, l=w, par=w.master, gap=gap):
                room = par.winfo_width() - gap - 2 * (par.winfo_pixels(str(par.cget("padx"))) + l.winfo_pixels(str(l.cget("padx")))) - 6
                if room > 40 and int(l.cget("wraplength") or 0) != room:
                    l.configure(wraplength=room, justify="left")
            w.master.bind("<Configure>", fit, add="+")


class App:
    def __init__(self, root, start_page="overview"):
        self.root = root
        root.title(f"AI Code Lockout v{lo.APP_VERSION}")
        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        sc = self.sc = max(1.0, root.winfo_fpixels("1i") / 96.0)         # Windows screen scaling: 125% needs a quarter more room for the same words
        w, h = min(max(int(1180 * sc), int(sw * 0.72)), sw - 40), min(max(int(740 * sc), int(sh * 0.78)), sh - 80)
        root.geometry(f"{w}x{h}+{(sw - w) // 2}+{max(0, (sh - h) // 2 - 20)}")
        root.minsize(min(int(1000 * sc), sw - 40), min(int(660 * sc), sh - 80))
        root.configure(bg=BG_APP)
        self._configure_styles()
        self.mode = None
        self._last_exit = self._exit_stamp()
        self.page = start_page if start_page in ("overview", "changes", "seals", "stats", "logs", "settings") else "overview"
        self.log_kind = "guard"
        self.search_var = tk.StringVar()
        self.search_var.trace_add("write", lambda *_: self.populate_tree())
        self._last_rows = []
        self._nav_items = {}
        self.shell = tk.Frame(root, bg=BG_APP)
        self.shell.pack(fill="both", expand=True)
        style_window(root, border_hex=BORDER, caption_hex=BG_SIDE)
        self._j_inventory = j226.Inventory()
        root.bind("<Unmap>", lambda e: self._j_inventory.cancel() if e.widget is root else None, add="+")
        self._j_snapshot = None
        self._j_live = None
        self._dashboard_open_t = time.time()
        self.refresh()

    def _configure_styles(self):
        st = ttk.Style()
        st.theme_use("clam")
        st.configure("Modern.Treeview", background=BG_CARD, fieldbackground=BG_CARD, foreground=FG,
                     borderwidth=0, relief="flat", rowheight=36, font=("Segoe UI", 10))
        st.configure("Modern.Treeview.Heading", background=BG_SIDE, foreground=DIM,
                     borderwidth=0, relief="flat", font=("Segoe UI Semibold", 9), padding=(10, 9))
        st.map("Modern.Treeview", background=[("selected", "#17263d")], foreground=[("selected", FG)])
        st.map("Modern.Treeview.Heading", background=[("active", SLATE)])
        st.configure("TCombobox", fieldbackground=BG_INPUT, background=SLATE, foreground=FG,
                     bordercolor=BORDER, arrowcolor=FG, padding=(6, 4))
        st.map("TCombobox", fieldbackground=[("readonly", BG_INPUT)], foreground=[("readonly", FG)],
               selectbackground=[("readonly", BG_INPUT)], selectforeground=[("readonly", FG)])
        st.configure("Lockout.Vertical.TScrollbar", background=SLATE, troughcolor=BG_CARD,
                     bordercolor=BG_CARD, arrowcolor=MUTED, lightcolor=SLATE, darkcolor=SLATE)
        st.configure("Activity.Treeview", background=BG_CARD, fieldbackground=BG_CARD, foreground=FG,
                     borderwidth=0, relief="flat", rowheight=55, font=("Segoe UI", 10))
        st.layout("Activity.Treeview", [("Treeview.treearea", {"sticky": "nswe"})])
        st.map("Activity.Treeview", background=[("selected", "#1b2e4a")], foreground=[("selected", FG)])
        st.configure("TPanedwindow", background=BG_APP)
        st.configure("Sash", sashthickness=9, sliderlength=0, background=BG_APP)

    # ---------- shell switching (uninstalled onboarding vs installed studio) ----------
    def build_shell(self, mode):
        if mode == self.mode:
            return
        self.mode = mode
        for c in self.shell.winfo_children():
            c.destroy()
        self._nav_items.clear()
        if mode == "new":
            self._build_onboarding()
        else:
            self._build_dashboard()

    def _build_onboarding(self):
        wrap = tk.Frame(self.shell, bg=BG_APP)
        wrap.place(relx=0.5, rely=0.5, anchor="center")
        card = tk.Frame(wrap, bg=BG_CARD, highlightbackground=BORDER, highlightthickness=1, padx=42, pady=36)
        card.pack()

        badge = tk.Label(card, text="●  PROTECTION IS OFF — NOTHING IS BLOCKED", bg="#1f161b", fg="#f87171",
                         font=("Segoe UI Semibold", 8), padx=12, pady=4)
        badge.pack(anchor="w")
        tk.Label(card, text=f"AI Code Lockout v{lo.APP_VERSION}", bg=BG_CARD, fg=FG, font=("Segoe UI Semibold", 22)).pack(anchor="w", pady=(14, 4))
        tk.Label(card, text="Stop AIs from rewriting parts of your app that already work — enforced by Windows itself across Claude,\n"
                            "Codex, ChatGPT, Cursor, Windsurf, and Gemini, with 1-key answers and no PIN to remember.",
                 bg=BG_CARD, fg=DIM, justify="left", font=("Segoe UI", 10)).pack(anchor="w")

        cols = tk.Frame(card, bg=BG_CARD)
        cols.pack(fill="x", pady=24)
        features = [
            ("🔒  Windows File Locks", "Every AI can still read finished files,\nno AI can overwrite or delete them."),
            ("⌨  Answer With One Key", "Click an answer or press one key on\neach request popup — no PIN needed."),
            ("⚖  Second-AI Review", "Let a second AI review small edits for\nyou, and ask you when it's unsure."),
        ]
        for i, (h, sub) in enumerate(features):
            f = tk.Frame(cols, bg=BG_SIDE, highlightbackground=BORDER, highlightthickness=1, padx=16, pady=14)
            f.grid(row=0, column=i, padx=(0 if i == 0 else 10, 0), sticky="nsew")
            cols.columnconfigure(i, weight=1)
            tk.Label(f, text=h, bg=BG_SIDE, fg=FG, font=("Segoe UI Semibold", 10)).pack(anchor="w")
            tk.Label(f, text=sub, bg=BG_SIDE, fg=DIM, justify="left", font=("Segoe UI", 9)).pack(anchor="w", pady=(6, 0))

        cta_row = tk.Frame(card, bg=BG_CARD)
        cta_row.pack(fill="x")
        PillButton(cta_row, text="Turn On Protection  →", command=self.install, bg=GRN, hover=GRN_H,
                   parent_bg=BG_CARD, font=("Segoe UI Semibold", 11), pad_x=24, height=42, radius=10).pack(side="left")
        tk.Label(cta_row, text="One click  ·  Windows permission 'Yes'  ·  No PIN needed", bg=BG_CARD, fg=MUTED,
                 font=("Segoe UI", 9), padx=16).pack(side="left")

    def _build_dashboard(self):
        # Left sidebar rail
        side = tk.Frame(self.shell, bg=BG_SIDE, width=int(258 * self.sc))
        side.pack(side="left", fill="y")
        side.pack_propagate(False)
        tk.Frame(self.shell, bg=BORDER, width=1).pack(side="left", fill="y")

        brand = tk.Frame(side, bg=BG_SIDE, padx=18, pady=18)
        brand.pack(fill="x")
        tk.Label(brand, text="🔒  AI Code Lockout", bg=BG_SIDE, fg=FG, font=("Segoe UI Semibold", 12)).pack(anchor="w")
        tk.Label(brand, text=f"v{lo.APP_VERSION}", bg=BG_SIDE, fg=MUTED, font=("Segoe UI Semibold", 9)).pack(anchor="w")
        self.version_warning = tk.Label(brand, text="Update not active yet", bg=BG_SIDE, fg=AMB, font=("Segoe UI", 8), wraplength=int(204*self.sc))
        self.guard_badge = tk.Label(brand, text="●  Watching & Protecting", bg="#0d281e", fg=GRN, font=("Segoe UI Semibold", 8), padx=8, pady=3)
        self.guard_badge.pack(anchor="w", pady=(8, 0))
        self.guard_badge.bind("<Button-1>", self.start_guard)
        is_pro = __import__("lockout_license").is_pro()
        self.pro_badge = tk.Label(
            brand,
            text="⭐  Pro Active" if is_pro else "🔑  Turn on Pro →",
            bg="#1c2438" if is_pro else "#251b38",
            fg="#fbbf24" if is_pro else "#c084fc",
            font=("Segoe UI Semibold", 8), padx=8, pady=3, cursor="hand2",
        )
        self.pro_badge.pack(anchor="w", pady=(6, 0))
        self.pro_badge.bind("<Button-1>", lambda e: self.license_dlg())
        self.saved_time_badge = tk.Label(
            brand, text="⏱  Saved: 0 min", bg="#0d281e", fg="#34d399",
            font=("Segoe UI Semibold", 8), padx=8, pady=3, cursor="hand2",
        )
        self.saved_time_badge.pack(anchor="w", pady=(6, 0))
        self.saved_time_badge.bind("<Button-1>", lambda e: self.show_page("stats"))

        nav = tk.Frame(side, bg=BG_SIDE, padx=10, pady=6)
        nav.pack(fill="x")
        for key, label in (("overview", "My Projects & Locks"), ("changes", "What Changed"),
                           ("seals", "Saved Copies & Bring Back"), ("stats", "Your Stats & Time Saved"),
                           ("logs", "What Lockout Did"), ("settings", "Settings & Help")):
            row = tk.Frame(nav, bg=BG_SIDE, cursor="hand2")
            row.pack(fill="x", pady=2)
            bar = tk.Frame(row, bg=BG_SIDE, width=3, height=34)
            bar.pack(side="left", fill="y")
            lbl = tk.Label(row, text=label, bg=BG_SIDE, fg=DIM, anchor="w", justify="left", wraplength=int(204 * self.sc), font=("Segoe UI Semibold", 10), padx=14, pady=9)
            lbl.pack(side="left", fill="x", expand=True)
            for w in (row, bar, lbl):
                w.bind("<Button-1>", lambda e, k=key: self.show_page(k))
            row.bind("<Enter>", lambda event, k=key: self._paint_nav(k, hovered=True))
            row.bind("<Leave>", lambda event, k=key: self._paint_nav(k))
            self._nav_items[key] = (row, bar, lbl)

        tip = tk.Frame(side, bg=BG_CARD, highlightbackground=BORDER, highlightthickness=1, padx=10, pady=9)
        tip.pack(side="bottom", fill="x", padx=10, pady=14)
        tk.Label(tip, text="Answer With One Key", bg=BG_CARD, fg=FG, font=("Segoe UI Semibold", 9)).pack(anchor="w")
        tk.Label(tip, text="Num / · Alt+Shift+L : Show waiting\nNum + : Approve / Lock\nNum − : Keep as is / Later\nLaptop: Choose my keys on popup",
                 bg=BG_CARD, fg=MUTED, justify="left", anchor="w", wraplength=int(200 * self.sc), font=("Segoe UI", 8)).pack(anchor="w", pady=(4, 0))

        def tip_fits(e=None):                       # no room on a small screen: leave the key help out instead of showing half of it
            fits = brand.winfo_reqheight() + nav.winfo_reqheight() + tip.winfo_reqheight() + 28 <= side.winfo_height()
            if fits and not tip.winfo_manager():
                tip.pack(side="bottom", fill="x", padx=10, pady=14)
            elif not fits and tip.winfo_manager():
                tip.pack_forget()
        side.bind("<Configure>", tip_fits)

        # Main workspace container
        self.main = tk.Frame(self.shell, bg=BG_APP, padx=24, pady=20)
        self.main.pack(side="left", fill="both", expand=True)
        self.pages = {}
        self._build_overview_page()
        self._build_changes_page()
        self._build_seals_page()
        self._build_stats_page()
        self._build_logs_page()
        self._build_settings_page()
        wrap_words(self.main)
        self.show_page(self.page)

    def _paint_nav(self, key, hovered=False):
        row, marker, label = self._nav_items[key]
        selected = key == self.page
        background = "#17263d" if selected else SLATE if hovered else BG_SIDE
        row.configure(bg=background)
        marker.configure(bg=GRN if selected else background)
        label.configure(bg=background, fg=FG if selected or hovered else DIM)

    def _page_header(self, parent, title):
        descriptions = {
            "My Projects & Locks": "See what’s protected and choose which files to lock or open for changes.",
            "What Changed": "See what the AI changed and bring back just the part you didn’t ask for.",
            "Saved Copies & Bring Back": "Find a working copy or recover files that changed or disappeared.",
            "Your Stats & Human Time Saved": "See what Lockout handled and how it adds up your time saved.",
            "What Lockout Did": "See what happened, which files were involved, and what you can do next.",
            "Settings & Help": "Choose how Lockout protects your work and when it asks you to decide.",
        }
        header = tk.Frame(parent, bg=BG_APP)
        header.pack(fill="x", pady=(0, 12))
        heading = header.heading = tk.Frame(header, bg=BG_APP)
        heading.pack(side="left", fill="x", expand=True)
        tk.Label(heading, text=title, bg=BG_APP, fg=FG,
                 font=("Segoe UI Semibold", 23)).pack(anchor="w")
        caption = tk.Label(parent, text=descriptions.get(title, ""), bg=BG_APP, fg=DIM,
                           anchor="w", justify="left", font=("Segoe UI", 10))
        caption.pack(fill="x", pady=(0, 12))
        caption.bind("<Configure>", lambda event: caption.configure(wraplength=max(160, event.width - 6)))
        tk.Frame(parent, bg=BORDER, height=1).pack(fill="x", pady=(0, 12))
        return header

    def show_page(self, key):
        self.page = key
        if key != "overview": self._j_inventory.cancel()
        for nav_key in self._nav_items:
            self._paint_nav(nav_key)
        for k, frame in self.pages.items():
            if k == key:
                frame.pack(fill="both", expand=True)
            else:
                frame.pack_forget()
        if key == "stats":
            self.refresh_stats_page()
        elif key == "changes":
            self.refresh_changes_page()
        elif key == "seals":
            self.refresh_blackbox_bar(); self.populate_seals()      # an AI may have written down new tests since

    def _build_overview_page(self):
        p = tk.Frame(self.main, bg=BG_APP)
        self.pages["overview"] = p
        self._page_header(p, "My Projects & Locks")

        # Metric cards
        cards = tk.Frame(p, bg=BG_APP)
        cards.pack(fill="x")
        self.stat_lbls = {}
        defs = [
            ("locks", "Locked Files", GRN),
            ("sections", "Protected Parts", BLU),
            ("open", "Open for Changes", AMB),
            ("seals", "Saved Copies", VIO),
        ]
        for i, (k, title, col) in enumerate(defs):
            c = tk.Frame(cards, bg=BG_CARD, highlightbackground=BORDER, highlightthickness=1, padx=16, pady=12)
            c.grid(row=0, column=i, padx=(0 if i == 0 else 10, 0), sticky="nsew")
            cards.columnconfigure(i, weight=1, uniform="card")
            tk.Label(c, text=title, bg=BG_CARD, fg=MUTED, font=("Segoe UI Semibold", 8)).pack(anchor="w")
            v = tk.Label(c, text="0", bg=BG_CARD, fg=col, font=("Segoe UI Semibold", 20))
            v.pack(anchor="w", pady=(2, 0))
            self.stat_lbls[k] = v

        # Permanent per-project color series counters bar (never resets across AIs or restarts)
        sc_bar = tk.Frame(p, bg=BG_CARD, highlightbackground=BORDER, highlightthickness=1, padx=14, pady=8)
        sc_bar.pack(fill="x", pady=(10, 0))
        sc_row = tk.Frame(sc_bar, bg=BG_CARD); sc_row.pack(fill="x")
        self.series_summary_lbl = ColorTally(sc_row, "All-time popups (all AIs):")
        flow(sc_row, [self.series_summary_lbl,
                      PillButton(sc_row, text="🔢  Popup Counters by Project", command=self.show_series_counters, bg=SLATE, hover=SLATE_H, parent_bg=BG_CARD, pad_x=12, height=28),
                      PillButton(sc_row, text="🛡  What's Covered & Limits", command=self.show_protection_limits, bg=SLATE, hover=SLATE_H, parent_bg=BG_CARD, pad_x=12, height=28)], gap=10)

        # Action toolbar + search
        bar = tk.Frame(p, bg=BG_APP, pady=14)
        bar.pack(fill="x")
        sbox = tk.Frame(bar, bg=BG_INPUT, highlightbackground=BORDER, highlightthickness=1, padx=8, pady=4)
        sbox.pack(side="right", anchor="n")
        tk.Label(sbox, text="🔎", bg=BG_INPUT, fg=MUTED, font=("Segoe UI", 9)).pack(side="left")
        tk.Entry(sbox, textvariable=self.search_var, bg=BG_INPUT, fg=FG, insertbackground=FG, relief="flat",
                 width=18, font=("Segoe UI", 9)).pack(side="left", padx=4)
        fl = tk.Frame(bar, bg=BG_APP); fl.pack(side="left", fill="x", expand=True, padx=(0, 10))
        flow(fl, [PillButton(fl, text=t, command=c, bg=b, hover=h, parent_bg=BG_APP) for t, c, b, h in (
            ("📦  Save a Working Copy", self.seal, BLU, BLU_H), ("⏪  Bring Back Version", self.rewind, VIO, VIO_H),
            ("+  Lock Files", self.lock_files, GRN, GRN_H), ("+  Lock Folder", self.lock_folder, SLATE, SLATE_H),
            ("👤  Human Only", self.toggle_human_only, SLATE, SLATE_H),
            ("🔓  Unlock Selected", self.unlock, SLATE, SLATE_H), ("🔓  Unlock All Projects", self.unlock_all, SLATE, SLATE_H),
            ("🔒  Lock Open Files Again", self.relock_open, SLATE, SLATE_H), ("Review Lock Rules", lambda: j226.review(self), BLU, BLU_H), ("Live Work", self.open_live_work, BLU, BLU_H))])


        # Protected files table
        tcard = tk.Frame(p, bg=BG_CARD, highlightbackground=BORDER, highlightthickness=1)
        tcard.pack(fill="both", expand=True)
        tk.Label(tcard, text="Protected projects and files", bg=BG_CARD, fg=FG, padx=12, pady=9,
                 font=("Segoe UI Semibold", 11)).pack(fill="x", anchor="w")
        self.tree = Table(tcard, style="Modern.Treeview", columns=("state", "when", "by", "path"), show="tree headings")
        self.tree.heading("#0", text="PROJECT", anchor="w")
        self.tree.column("#0", width=230, minwidth=150, stretch=False, anchor="w")
        self._iid_path, self._open_projects = {}, set()
        self.tree.bind("<<TreeviewOpen>>", lambda e: self._open_projects.add(self.tree.item(self.tree.focus(), "text")))
        self.tree.bind("<<TreeviewClose>>", lambda e: self._open_projects.discard(self.tree.item(self.tree.focus(), "text")))
        for c, w, t in (("state", 110, "STATUS"), ("when", 150, "SINCE"), ("by", 200, "LOCKED BY"), ("path", 300, "FILE (inside the project)")):
            self.tree.heading(c, text=t, anchor="w")
            self.tree.column(c, width=w, minwidth=w if c != "path" else 200, stretch=(c == "path"), anchor="w")
        sb = ttk.Scrollbar(tcard, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.tree.tag_configure("locked", foreground="#34d399")
        self.tree.tag_configure("secret", foreground="#f59e0b")
        self.tree.tag_configure("section", foreground="#60a5fa")
        self.tree.tag_configure("open", foreground="#f87171")
        self.tree.tag_configure("project", foreground=FG, font=("Segoe UI Semibold", 9))
        tk.Label(p, text="Tip: click a project row, then 🔓 Unlock to open that whole project, or + Lock Folder to lock every file in it. Click files, then + Lock Files, to lock just those.",
                 bg=BG_APP, fg=MUTED, font=("Segoe UI", 8)).pack(anchor="w", pady=(4, 0))

    def _build_changes_page(self):
        p = self.pages["changes"] = tk.Frame(self.main, bg=BG_APP)
        hdr = self._page_header(p, "What Changed")
        flt = tk.Frame(hdr, bg=BG_APP); flt.pack(side="right", before=hdr.heading)
        self.changes_filter = tk.StringVar(value="All Changes")
        cb = ttk.Combobox(flt, textvariable=self.changes_filter, state="readonly", width=18,
                          values=("All Changes", "Needs Attention"))
        cb.pack(side="left", padx=(0, 8))
        cb.bind("<<ComboboxSelected>>", lambda _e: self.refresh_changes_page())
        PillButton(flt, text="Refresh", command=self.refresh_changes_page, bg=SLATE, hover=SLATE_H, parent_bg=BG_APP, pad_x=12, height=30).pack(side="left")
        tk.Label(p, text="Routine changes stay quietly here. Unexpected changes to prices, tax, sign-in, private keys, or many deleted files are highlighted so you can undo just the part you didn't ask for.",
                 bg=BG_APP, fg=DIM, font=("Segoe UI", 9), justify="left", anchor="w", wraplength=820).pack(fill="x", pady=(0, 10))

        panes = ttk.Panedwindow(p, orient="horizontal")
        panes.pack(fill="both", expand=True)
        left = tk.Frame(panes, bg=BG_CARD, highlightbackground=BORDER, highlightthickness=1)
        right = tk.Frame(panes, bg=BG_CARD, padx=16, pady=14, highlightbackground=BORDER, highlightthickness=1)
        tk.Label(left, text="Change receipts", bg=BG_CARD, fg=FG, padx=12, pady=10,
                 font=("Segoe UI Semibold", 11)).pack(anchor="w")
        tk.Label(right, text="Selected change", bg=BG_CARD, fg=DIM, font=("Segoe UI Semibold", 10)).pack(anchor="w", pady=(0, 6))
        panes.add(left, weight=3); panes.add(right, weight=3)

        self.changes_tree = Table(left, columns=("when", "project", "what"), show="headings", selectmode="browse", style="Modern.Treeview")
        for col, lbl, w in (("when", "WHEN", 110), ("project", "PROJECT", 120), ("what", "WHAT CHANGED", 320)):
            self.changes_tree.heading(col, text=lbl, anchor="w")
            self.changes_tree.column(col, width=w, stretch=(col == "what"), anchor="w")
        sb = ttk.Scrollbar(left, orient="vertical", command=self.changes_tree.yview)
        self.changes_tree.configure(yscrollcommand=sb.set)
        self.changes_tree.pack(side="left", fill="both", expand=True); sb.pack(side="right", fill="y")
        self.changes_tree.bind("<<TreeviewSelect>>", lambda _e: self._show_change_detail())
        self.changes_tree.tag_configure("high", foreground="#fbbf24")
        self.changes_tree.tag_configure("normal", foreground=FG)

        self.change_title = tk.Label(right, text="Pick a change to inspect it.", bg=BG_CARD, fg=FG, font=("Segoe UI Semibold", 12), anchor="w", justify="left", wraplength=400)
        self.change_title.pack(fill="x")
        self.change_meta = tk.Label(right, text="", bg=BG_CARD, fg=DIM, font=("Segoe UI", 9), anchor="w", justify="left", wraplength=400)
        self.change_meta.pack(fill="x", pady=(4, 8))
        self.change_hunks_box = tk.Frame(right, bg=BG_CARD)
        self.change_hunks_box.pack(fill="x", pady=(0, 8))
        self.change_diff = tk.Text(right, height=12, bg=BG_INPUT, fg=FG, relief="flat", font=("Consolas", 9), padx=10, pady=8, wrap="none")
        self.change_diff.pack(fill="both", expand=True)
        self.change_diff.tag_config("add", foreground="#34d399")
        self.change_diff.tag_config("del", foreground="#f87171")
        self.change_diff.tag_config("hdr", foreground=MUTED)
        self._receipt_rows = []

    def refresh_changes_page(self):
        if not hasattr(self, "changes_tree") or not lockout_receipt:
            return
        all_r = lockout_receipt.load_receipts()
        want_high = self.changes_filter.get() == "Needs Attention"
        self._receipt_rows = [r for r in all_r if (not want_high or r.get("high_stakes"))]
        tv = self.changes_tree
        for i in tv.get_children():
            tv.delete(i)
        for idx, r in enumerate(self._receipt_rows):
            tag = "high" if r.get("high_stakes") else "normal"
            prefix = "⚠ " if r.get("high_stakes") else ""
            tv.insert("", "end", iid=str(idx), tags=(tag,),
                      values=(r.get("clock") or r.get("time", "")[-8:], r.get("project", ""), prefix + (r.get("summary") or r.get("file_name", ""))))
        if self._receipt_rows:
            tv.selection_set("0")
        self._show_change_detail()

    def _show_change_detail(self):
        for w in self.change_hunks_box.winfo_children():
            w.destroy()
        self.change_diff.config(state="normal"); self.change_diff.delete("1.0", "end")
        sel = self.changes_tree.selection()
        if not sel or not self._receipt_rows:
            self.change_title.config(text="No recorded changes yet.")
            self.change_meta.config(text="When Lockout sees changes in your projects, plain-English receipts appear here.")
            self.change_diff.config(state="disabled")
            return
        r = self._receipt_rows[int(sel[0])]
        self.change_title.config(text=r.get("summary") or r.get("file_name", ""))
        self.change_meta.config(text=f"{r.get('attribution', '')}\nFile: {r.get('file_path', '')}")
        for h in (r.get("hunks") or []):
            row = tk.Frame(self.change_hunks_box, bg="#131c2c", highlightbackground=BORDER, highlightthickness=1, padx=8, pady=5)
            row.pack(fill="x", pady=2)
            tk.Label(row, text=("⚠ " if h.get("high_stakes") else "• ") + f"Changed {h.get('part', 'code')}",
                     bg="#131c2c", fg=("#fbbf24" if h.get("high_stakes") else FG), font=("Segoe UI Semibold", 9), anchor="w").pack(side="left", fill="x", expand=True)
            PillButton(row, text=h.get("undo_label") or "Undo this change",
                       command=lambda rec=r, hk=h: self._undo_receipt_hunk(rec, hk),
                       bg=(AMB if h.get("high_stakes") else SLATE), hover=(AMB_H if h.get("high_stakes") else SLATE_H),
                       fg=("#081018" if h.get("high_stakes") else "#ffffff"), parent_bg="#131c2c", pad_x=10, height=26).pack(side="right")
            self.change_diff.insert("end", f"── {h.get('part', 'Changed section')} ──\n", "hdr")
            for ln in (h.get("old_lines") or []):
                self.change_diff.insert("end", "- " + ln.rstrip("\r\n") + "\n", "del")
            for ln in (h.get("new_lines") or []):
                self.change_diff.insert("end", "+ " + ln.rstrip("\r\n") + "\n", "add")
        self.change_diff.config(state="disabled")

    def _undo_receipt_hunk(self, receipt, hunk):
        if not lockout_receipt or self.need_pro("partundo"):
            return
        res = lockout_receipt.undo_hunk(receipt.get("file_path", ""), hunk)
        if res.get("status") == "conflict":
            messagebox.showwarning("Change Conflict", res["message"] + "\n\nChoose 'Review both changes' in the diff above or keep your current file.")
        else:
            messagebox.showinfo("AI Code Lockout", res.get("message") or "Done.")
        self.refresh_changes_page()

    def _build_stats_page(self):
        p = self.pages["stats"] = tk.Frame(self.main, bg=BG_APP)
        hdr = self._page_header(p, "Your Stats & Human Time Saved")
        PillButton(hdr, text="ℹ  How Lockout adds this up", command=self.show_how_stats_work, bg=BLU, hover=BLU_H, parent_bg=BG_APP, pad_x=14, height=32).pack(side="right", before=hdr.heading)      # first, so a long title can't squeeze it

        hero = tk.Frame(p, bg="#0d2219", highlightbackground=GRN, highlightthickness=1, padx=20, pady=16)
        hero.pack(fill="x", pady=(0, 12))
        tk.Label(hero, text="ESTIMATED HUMAN TIME SAVED", bg="#0d2219", fg="#6ee7b7", font=("Segoe UI Semibold", 9)).pack(anchor="w")
        self.stats_hero_lbl = tk.Label(hero, text="0 min", bg="#0d2219", fg="#ffffff", font=("Segoe UI Semibold", 28))
        self.stats_hero_lbl.pack(anchor="w", pady=(2, 0))
        self.stats_sub_lbl = tk.Label(hero, text="This week: 0 min  ·  Today: 0 min", bg="#0d2219", fg="#a7f3d0", font=("Segoe UI", 10))
        self.stats_sub_lbl.pack(anchor="w", pady=(2, 0))

        cards = tk.Frame(p, bg=BG_APP); cards.pack(fill="x", pady=(0, 12))
        self.stats_cards = {}
        for i, (k, title, col) in enumerate((
            ("mistakes_stopped", "Mistakes Stopped", RED),
            ("reviews_handled", "Second-AI Reviews", BLU),
            ("popups_saved", "Popups Avoided", GRN),
            ("recoveries", "Copies Brought Back", VIO),
        )):
            c = tk.Frame(cards, bg=BG_CARD, highlightbackground=BORDER, highlightthickness=1, padx=14, pady=10)
            c.grid(row=0, column=i, padx=(0 if i == 0 else 10, 0), sticky="nsew")
            cards.columnconfigure(i, weight=1, uniform="card")
            tk.Label(c, text=title, bg=BG_CARD, fg=MUTED, font=("Segoe UI Semibold", 8)).pack(anchor="w")
            v = tk.Label(c, text="0", bg=BG_CARD, fg=col, font=("Segoe UI Semibold", 18))
            v.pack(anchor="w", pady=(2, 0))
            self.stats_cards[k] = v

        panes = ttk.Panedwindow(p, orient="horizontal")
        panes.pack(fill="both", expand=True)
        p_left = tk.Frame(panes, bg=BG_CARD, highlightbackground=BORDER, highlightthickness=1)
        p_right = tk.Frame(panes, bg=BG_CARD, highlightbackground=BORDER, highlightthickness=1)
        panes.add(p_left, weight=3); panes.add(p_right, weight=2)

        tk.Label(p_left, text="By Project (Time Saved & Permanent Request Counters)", bg=BG_CARD, fg=FG, font=("Segoe UI Semibold", 10), padx=10, pady=8).pack(anchor="w")
        self.stats_proj_tree = Table(p_left, columns=("saved", "caught", *lo.SERIES_ORDER), show="tree headings", style="Modern.Treeview")
        self.stats_proj_tree.heading("#0", text="PROJECT", anchor="w"); self.stats_proj_tree.column("#0", width=150, anchor="w")
        for c, w, t in (("saved", 90, "TIME SAVED"), ("caught", 70, "STOPPED")):
            self.stats_proj_tree.heading(c, text=t, anchor="w"); self.stats_proj_tree.column(c, width=w, stretch=False, anchor="w")
        dot_headings(self.stats_proj_tree, 78)
        self.stats_proj_tree.pack(fill="both", expand=True)

        tk.Label(p_right, text="By AI Assistant (Clean Rate)", bg=BG_CARD, fg=FG, font=("Segoe UI Semibold", 10), padx=10, pady=8).pack(anchor="w")
        self.stats_ai_tree = Table(p_right, columns=("clean", "stopped", "rate"), show="tree headings", style="Modern.Treeview")
        self.stats_ai_tree.heading("#0", text="AI ASSISTANT", anchor="w"); self.stats_ai_tree.column("#0", width=130, anchor="w")
        for c, w, t in (("clean", 70, "CLEAN"), ("stopped", 75, "STOPPED"), ("rate", 85, "CLEAN RATE")):
            self.stats_ai_tree.heading(c, text=t, anchor="w"); self.stats_ai_tree.column(c, width=w, stretch=(c == "rate"), anchor="w")
        self.stats_ai_tree.pack(fill="both", expand=True)

    def refresh_stats_page(self):
        if not lockout_stats:
            return
        try:
            sm = lockout_stats.summary()
        except Exception:
            return
        if hasattr(self, "saved_time_badge"):
            self.saved_time_badge.config(text=f"⏱  Saved: {sm['all_time_text']}")
        if not hasattr(self, "stats_hero_lbl"):
            return
        self.stats_hero_lbl.config(text=sm["all_time_text"])
        self.stats_sub_lbl.config(text=f"This week: {sm['week_text']}  ·  Today: {sm['today_text']}  ·  {sm['locked_files']} locked file(s) · {sm['saved_copies']} saved copy/copies")
        for k, lbl in self.stats_cards.items():
            lbl.config(text=str(sm.get(k, 0)))
        for i in self.stats_proj_tree.get_children():
            self.stats_proj_tree.delete(i)
        for pr in sorted((sm.get("projects") or {}).values(), key=lambda x: (-x["minutes_saved"], x["name"].lower())):
            self.stats_proj_tree.insert("", "end", text=pr["name"], values=(lockout_stats.format_duration_human(pr["minutes_saved"]), pr["caught"], *(pr[c] for c in lo.SERIES_ORDER)))
        for i in self.stats_ai_tree.get_children():
            self.stats_ai_tree.delete(i)
        for ar in sorted((sm.get("ais") or {}).values(), key=lambda x: (-x["total"], x["name"].lower())):
            self.stats_ai_tree.insert("", "end", text=ar["name"], values=(ar["clean"], ar["caught"] + ar["referee_rejected"], f"{ar['clean_rate']}%"))

    def show_how_stats_work(self):
        if not lockout_stats:
            return
        sm = lockout_stats.summary()
        win = tk.Toplevel(self.root); win.title("How Lockout Adds Up Time Saved"); win.configure(bg=BG_APP); sized(win, 640, 520); win.transient(self.root)
        try:
            style_window(win, border_hex=BORDER, caption_hex=BG_SIDE)
        except Exception:
            pass
        tk.Label(win, text="How Lockout Adds Up Estimated Time Saved", bg=BG_APP, fg=FG, font=("Segoe UI Semibold", 14)).pack(anchor="w", padx=18, pady=(14, 4))
        tk.Label(win, text=lockout_stats.how_calculated_text(sm), bg=BG_CARD, fg=DIM, justify="left", anchor="w",
                 wraplength=580, padx=12, pady=10, font=("Segoe UI", 9)).pack(fill="x", padx=18, pady=(4, 10))
        form = tk.Frame(win, bg=BG_APP); form.pack(fill="x", padx=18)
        vars_w = {}
        for r_i, (k, label) in enumerate(lockout_stats.WEIGHT_LABELS.items()):
            tk.Label(form, text=label + " (min)", bg=BG_APP, fg=FG, font=("Segoe UI", 9), anchor="w").grid(row=r_i, column=0, sticky="w", pady=2, padx=(0, 12))
            v = tk.StringVar(value=f"{sm['weights'][k]:g}")
            vars_w[k] = v
            tk.Entry(form, textvariable=v, width=8, bg=BG_INPUT, fg=FG, insertbackground=FG, relief="flat", font=("Segoe UI", 9)).grid(row=r_i, column=1, sticky="w", pady=2)
        def save_w():
            lockout_stats.save_weights({k: v.get() for k, v in vars_w.items()})
            self.refresh_stats_page()
            win.destroy()
        bar = tk.Frame(win, bg=BG_APP); bar.pack(fill="x", padx=18, pady=12)
        PillButton(bar, text="Save My Estimates", command=save_w, bg=GRN, hover=GRN_H, parent_bg=BG_APP, pad_x=16).pack(side="left")
        PillButton(bar, text="Reset Defaults", command=lambda: (lockout_stats.save_weights(lockout_stats.DEFAULT_WEIGHTS), self.refresh_stats_page(), win.destroy()), bg=SLATE, hover=SLATE_H, parent_bg=BG_APP, pad_x=12).pack(side="left", padx=8)
        PillButton(bar, text="Close", command=win.destroy, bg=SLATE, hover=SLATE_H, parent_bg=BG_APP, pad_x=12).pack(side="right")
        return win

    def _build_seals_page(self):
        p = tk.Frame(self.main, bg=BG_APP)
        self.pages["seals"] = p
        hdr = self._page_header(p, "Saved Copies & Bring Back")
        btns = tk.Frame(p, bg=BG_APP)
        btns.pack(fill="x", pady=(0, 12))
        d = tk.Label(p, text="Save a working copy of any feature or project so you can bring it back later. "
                             "Saving a copy and locking files are separate choices. Bring back one feature and the rest of your project stays untouched.",
                     bg=BG_APP, fg=DIM, font=("Segoe UI", 9), justify="left", anchor="w")
        d.pack(fill="x", pady=(0, 12)); d.bind("<Configure>", lambda e: d.configure(wraplength=max(200, e.width - 10)))
        flow(btns, [PillButton(btns, text="🧩  Save a Feature Copy", command=self.feature_dlg, bg=GRN, hover=GRN_H, parent_bg=BG_APP),
                    PillButton(btns, text="📦  Save Project Copy", command=self.seal, bg=BLU, hover=BLU_H, parent_bg=BG_APP),
                    PillButton(btns, text="⏪  Bring Back Selected", command=self.rewind_selected, bg=VIO, hover=VIO_H, parent_bg=BG_APP),
                    PillButton(btns, text="🧪  See the Tests", command=self.see_tests, bg=SLATE, hover=SLATE_H, parent_bg=BG_APP)], gap=8)

        # Automatic Saved Copies (Black Box) recovery bar
        bb_bar = tk.Frame(p, bg=BG_CARD, highlightbackground=BORDER, highlightthickness=1, padx=14, pady=8)
        bb_bar.pack(fill="x", pady=(0, 10))
        self.bb_summary_lbl = tk.Label(bb_bar, text="Automatic Saved Copies (Black Box): watching your projects in the background.",
                                       bg=BG_CARD, fg=FG, anchor="w", justify="left", font=("Segoe UI Semibold", 9))
        PillButton(bb_bar, text="Bring Back Deleted Files", command=self.show_blackbox_recovery, bg=VIO, hover=VIO_H,
                   parent_bg=BG_CARD, pad_x=12, height=28).pack(side="right", padx=(10, 0))
        self.bb_summary_lbl.pack(side="left", fill="x", expand=True)
        self.bb_summary_lbl.bind("<Configure>", lambda event: self.bb_summary_lbl.configure(wraplength=max(140, event.width)))

        # Filters: project, importance, role, power, proof, plus a search box
        fbar = tk.Frame(p, bg=BG_APP); fbar.pack(fill="x", pady=(0, 8))
        self.seal_filters = {}
        filter_controls = []
        for key, title, opts in (("project", "Project", ["All"]), ("importance", "How important", ["All"] + list(lo.FEATURE_LABELS["importance"])),
                                 ("role", "Part of app", ["All"] + list(lo.FEATURE_LABELS["role"])), ("power", "What could break", ["All"] + list(lo.FEATURE_LABELS["power"])),
                                 ("proof", "Tried yet?", ["All"] + list(lo.FEATURE_LABELS["proof"])),
                                 ("kind", "Show", ["Everything", "Features only", "Whole-project seals"])):
            field = tk.Frame(fbar, bg=BG_APP)
            filter_controls.append(field)
            tk.Label(field, text=title, bg=BG_APP, fg=DIM, font=("Segoe UI Semibold", 9)).pack(anchor="w")
            v = tk.StringVar(value=opts[0])
            cb = ttk.Combobox(field, textvariable=v, values=opts, state="readonly", width=min(19, max(8, max(len(o) for o in opts) + 1)), font=("Segoe UI", 9))
            cb.pack(anchor="w", pady=(4, 0))
            cb.bind("<<ComboboxSelected>>", lambda e: self.populate_seals())
            self.seal_filters[key] = (v, cb)
        self.seal_search = tk.StringVar(); self.seal_search.trace_add("write", lambda *a: self.populate_seals())
        search_field = tk.Frame(fbar, bg=BG_APP)
        filter_controls.append(search_field)
        tk.Label(search_field, text="Find a copy", bg=BG_APP, fg=DIM, font=("Segoe UI Semibold", 9)).pack(anchor="w")
        tk.Entry(search_field, textvariable=self.seal_search, bg=BG_INPUT, fg=FG, insertbackground=FG, relief="flat", width=16,
                 font=("Segoe UI", 9)).pack(anchor="w", pady=(4, 0), ipady=5)
        flow(fbar, filter_controls, gap=10)

        tcard = tk.Frame(p, bg=BG_CARD, highlightbackground=BORDER, highlightthickness=1)
        tcard.pack(fill="both", expand=True)
        cols = ("importance", "role", "power", "proof", "files", "time", "by")
        self.seal_tree = Table(tcard, style="Modern.Treeview", columns=cols, show="tree headings")
        self.seal_tree.heading("#0", text="PROJECT / FEATURE", anchor="w"); self.seal_tree.column("#0", width=420, minwidth=260, anchor="w")
        for c, w, t in (("importance", 85, "IMPORTANCE"), ("role", 85, "ROLE"), ("power", 70, "POWER"), ("proof", 95, "PROOF"),
                        ("files", 50, "FILES"), ("time", 140, "SEALED"), ("by", 90, "BUILT BY")):
            self.seal_tree.heading(c, text=t, anchor="w", command=lambda c=c: self.sort_seals(c))
            self.seal_tree.column(c, width=w, minwidth=40, anchor="w")
        ssb = ttk.Scrollbar(tcard, orient="vertical", command=self.seal_tree.yview)
        horizontal = ttk.Scrollbar(tcard, orient="horizontal", command=self.seal_tree.xview)
        self.seal_tree.configure(yscrollcommand=ssb.set, xscrollcommand=horizontal.set)
        horizontal.pack(side="bottom", fill="x")
        ssb.pack(side="right", fill="y")
        self.seal_tree.pack(fill="both", expand=True)
        for tag, col in (("critical", "#f87171"), ("high", "#f59e0b"), ("normal", FG), ("low", MUTED), ("project", FG), ("whole", "#a78bfa")):
            self.seal_tree.tag_configure(tag, foreground=col)
        self.seal_tree.tag_configure("project", font=("Segoe UI Semibold", 9))
        self.seal_tree.bind("<<TreeviewSelect>>", lambda e: self.show_seal_detail())
        self.seal_tree.bind("<Double-1>", lambda e: self._seal_iid.get(self.seal_tree.identify_row(e.y), {}).get("tests") and self.see_tests())
        self.seal_tree.bind("<<TreeviewOpen>>", lambda e: self._seal_open.add(self._seal_iid.get(self.seal_tree.focus(), {}).get("root")))
        self.seal_tree.bind("<<TreeviewClose>>", lambda e: self._seal_open.discard(self._seal_iid.get(self.seal_tree.focus(), {}).get("root")))
        self.seal_detail = tk.Label(p, text="Click a feature to see its files, what it depends on, and the check that proves it works.",
                                    bg=BG_APP, fg=DIM, font=("Segoe UI", 9), justify="left", anchor="w")
        self.seal_detail.pack(fill="x", pady=(6, 0))
        self.seal_detail.bind("<Configure>", lambda e: self.seal_detail.configure(wraplength=max(200, e.width - 10)))
        self._seal_rows, self._seal_iid, self._seal_open, self._seal_sort = [], {}, set(), ("importance", False)

    def refresh_blackbox_bar(self):
        if not hasattr(self, "bb_summary_lbl") or not lockout_blackbox:
            return
        sm = lockout_blackbox.read_summary()
        projs = list((sm.get("projects") or {}).values())
        if not projs:
            self.bb_summary_lbl.config(text="Automatic Saved Copies (Black Box): ready — new projects get background copies automatically.")
            return
        tracked = sum(int(x.get("tracked_files") or 0) for x in projs)
        del_tot = sum(int(x.get("deleted_count") or 0) for x in projs)
        rec_tot = sum(int(x.get("recoverable_count") or 0) for x in projs)
        if del_tot > 0:
            self.bb_summary_lbl.config(text=f"Automatic Saved Copies: {del_tot} deleted file(s) found — Lockout has verified copies of {rec_tot}.", fg=AMB)
        else:
            self.bb_summary_lbl.config(text=f"Automatic Saved Copies: {len(projs)} project(s) · {tracked} file(s) backed up continuously.", fg=FG)

    def show_blackbox_recovery(self):
        if not lockout_blackbox:
            return
        sm = lockout_blackbox.read_summary()
        projs = list((sm.get("projects") or {}).values())
        if not projs:
            messagebox.showinfo("Saved Copies", "No automatic saved copies have been captured yet.")
            return
        picked = self.pick_list("Saved Copies: choose a project", "Pick a project to check for deleted files you can bring back.",
                                [(x["root"], (x.get("name", ""), f"{x.get('deleted_count', 0)} deleted ({x.get('recoverable_count', 0)} copies ready)", x.get("oldest_copy", ""))) for x in projs],
                                ok_text="Check Copies", cols=(("name", "PROJECT", 220), ("kind", "STATUS", 260), ("info", "OLDEST COPY", 160)))
        if not picked:
            return
        prev = lockout_blackbox.describe_deletion_recovery(picked)
        if prev["recoverable_count"] == 0:
            messagebox.showinfo("Saved Copies", prev["message"])
            return
        if messagebox.askyesno("Bring Back Saved Files", f"{prev['message']}\n\nNewer files created after the deletion will NOT be touched.\n\nPress Yes to send the 1-key approval request ({prev['button_label']})."):
            lo.ask("blackbox_restore", [picked], "You", prev["message"], wait=0, count=prev["recoverable_count"])

    def _build_logs_page(self):
        p = self.pages["logs"] = tk.Frame(self.main, bg=BG_APP)
        self._page_header(p, "What Lockout Did")
        toggles = tk.Frame(p, bg=BG_CARD, padx=5, pady=5, highlightbackground=BORDER, highlightthickness=1)
        toggles.pack(anchor="w", pady=(0, 12))
        self.btn_guard = PillButton(toggles, text="All Activity", command=lambda: self._set_log_kind("guard"), bg=BLU, hover=BLU_H, parent_bg=BG_CARD)
        self.btn_court = PillButton(toggles, text="Second-AI Reviews", command=lambda: self._set_log_kind("court"), bg=SLATE, hover=SLATE_H, parent_bg=BG_CARD)
        self.btn_files_view = PillButton(toggles, text="Project Files", command=lambda: self._set_activity_view("files"), bg=SLATE, hover=SLATE_H, parent_bg=BG_CARD)
        for button in (self.btn_guard, self.btn_court, self.btn_files_view):
            button.pack(side="left", padx=3)
        self.activity_view = "activity"
        self.activity_wrap = tk.Frame(p, bg=BG_APP)
        self.activity_wrap.pack(fill="both", expand=True)

        filters = tk.Frame(self.activity_wrap, bg=BG_APP)
        filters.pack(fill="x", pady=(0, 12))
        self.activity_search = tk.StringVar()
        search = tk.Frame(filters, bg=BG_INPUT, highlightbackground=BORDER, highlightthickness=1, padx=10)
        search.pack(side="left", fill="x", expand=True)
        tk.Label(search, text="Find a project, file, or action", bg=BG_INPUT, fg=DIM).pack(side="left", padx=(0, 8))
        tk.Entry(search, textvariable=self.activity_search, bg=BG_INPUT, fg=FG, insertbackground=FG,
                 relief="flat", width=12).pack(side="left", fill="x", expand=True, ipady=7)
        self.activity_filter = tk.StringVar(value="Everything")
        category = ttk.Combobox(filters, textvariable=self.activity_filter, state="readonly", width=19,
                                values=("Everything", "Locks and unlocks", "Changes", "Saved copies", "Warnings", "Requests"))
        category.pack(side="left", padx=(10, 0))
        category.bind("<<ComboboxSelected>>", lambda _event: self.refresh_logs())
        self.activity_search.trace_add("write", lambda *_args: self.refresh_logs())

        panes = ttk.Panedwindow(self.activity_wrap, orient="horizontal")
        panes.pack(fill="both", expand=True)
        left = tk.Frame(panes, bg=BG_CARD, highlightbackground=BORDER, highlightthickness=1)
        right = tk.Frame(panes, bg=BG_CARD, padx=16, pady=14, highlightbackground=BORDER, highlightthickness=1)
        panes.add(left, weight=1)
        panes.add(right, weight=1)
        list_header = tk.Frame(left, bg=BG_CARD, padx=12, pady=10)
        list_header.pack(fill="x")
        self.activity_list_title = tk.Label(list_header, text="Recent activity", bg=BG_CARD, fg=FG, font=("Segoe UI Semibold", 11))
        self.activity_list_title.pack(side="left")
        self.activity_count = tk.Label(list_header, bg=BG_CARD, fg=MUTED, font=("Segoe UI", 9))
        self.activity_count.pack(side="right")
        tk.Frame(left, bg=BORDER, height=1).pack(fill="x")
        self.activity_tree = ttk.Treeview(left, columns=("time",), show="tree", selectmode="browse", style="Activity.Treeview")
        self.activity_tree.column("#0", width=250, minwidth=120)
        self.activity_tree.column("time", width=83, minwidth=70, stretch=False, anchor="center")
        self.activity_tree.tag_configure("alternate", background=BG_SIDE)
        self.activity_icons = {}
        for kind, (ink, background) in {
            "Everything": (BLU_H, "#1c2b47"), "Locks and unlocks": (GRN, "#143128"),
            "Changes": (BLU_H, "#1c2b47"), "Saved copies": (VIO, "#29243c"),
            "Warnings": (AMB, "#362918"), "Requests": (AMB, "#362918"),
        }.items():
            icon = tk.PhotoImage(master=left, width=46, height=36)
            icon.put(background, to=(7, 4, 37, 32))
            icon.put(ink, to=(13, 11, 17, 25))
            icon.put(ink, to=(21, 11, 31, 14))
            icon.put(ink, to=(21, 17, 31, 20))
            icon.put(ink, to=(21, 23, 28, 26))
            self.activity_icons[kind] = icon
        scroll = ttk.Scrollbar(left, orient="vertical", style="Lockout.Vertical.TScrollbar", command=self.activity_tree.yview)
        scroll.pack(side="right", fill="y")
        self.activity_tree.configure(yscrollcommand=scroll.set)
        self.activity_tree.pack(fill="both", expand=True)
        self.activity_tree.bind("<<TreeviewSelect>>", self._show_activity)

        self.activity_kind_label = tk.Label(right, bg=BG_CARD, fg=BLU_H, anchor="w", font=("Segoe UI Semibold", 10))
        self.activity_kind_label.pack(fill="x")
        self.activity_title = tk.Label(right, text="Pick an item to see what happened", bg=BG_CARD, fg=FG,
                                       justify="left", anchor="w", font=("Segoe UI Semibold", 19), wraplength=260)
        self.activity_title.pack(fill="x", pady=(3, 4))
        self.activity_when = tk.Label(right, bg=BG_CARD, fg=MUTED, anchor="w", font=("Segoe UI", 9))
        self.activity_when.pack(fill="x")
        tk.Frame(right, bg=BORDER, height=1).pack(fill="x", pady=13)
        tk.Label(right, text="What happened", bg=BG_CARD, fg=FG, anchor="w", font=("Segoe UI Semibold", 10)).pack(fill="x")
        self.activity_detail = tk.Label(right, bg=BG_CARD, fg=DIM, justify="left", anchor="nw", wraplength=260, font=("Segoe UI", 10))
        self.activity_detail.pack(fill="x", pady=(5, 12))
        right.bind("<Configure>", lambda event: [label.configure(wraplength=max(100, event.width - 36))
                   for label in (self.activity_title, self.activity_detail, self.activity_path)])

        self.activity_file_card = tk.Frame(right, bg=BG_INPUT, padx=10, pady=9, highlightbackground=BORDER, highlightthickness=1)
        self.activity_file_heading = tk.Label(self.activity_file_card, text="Files involved", bg=BG_INPUT, fg=FG, anchor="w", font=("Segoe UI Semibold", 10))
        self.activity_file_heading.pack(fill="x")
        self.activity_files = tk.Listbox(self.activity_file_card, height=1, bg=BG_INPUT, fg=FG, selectbackground="#274264",
                                         borderwidth=0, highlightthickness=0, activestyle="none", exportselection=False, font=("Segoe UI", 10))
        self.activity_files.pack(fill="x", pady=(6, 4))
        self.activity_path = tk.Label(self.activity_file_card, bg=BG_INPUT, fg=DIM, justify="left", anchor="w", wraplength=235)
        self.activity_path.pack(fill="x", pady=(0, 8))
        self.activity_files.bind("<<ListboxSelect>>", self._show_activity_file)
        file_actions = tk.Frame(self.activity_file_card, bg=BG_INPUT)
        file_actions.pack(fill="x")
        flow(file_actions, [PillButton(file_actions, text=text, command=action, bg=bg, hover=hover, parent_bg=BG_INPUT, pad_x=10, height=29)
                            for text, action, bg, hover in (
                                ("Browse in Lockout", self._browse_activity_file_in_app, BLU, BLU_H),
                                ("See file history", self._show_file_history, SLATE, SLATE_H),
                                ("Show in File Explorer", self._open_activity_file, SLATE, SLATE_H),
                            )])
        support = tk.Frame(right, bg=BG_CARD)
        support.pack(side="bottom", fill="x", pady=(12, 0))
        flow(support, [PillButton(support, text=text, command=action, bg=SLATE, hover=SLATE_H, parent_bg=BG_CARD, pad_x=10, height=29)
                       for text, action in (("Latest request details", self._show_latest_trail), ("Copy support details", self._copy_latest_support))])
        self.activity_rows = []
        self.activity_paths = ()
        self._last_log_txt = None

        # Built-in Project Files Explorer view (stays 100% inside Lockout, shares activity history)
        self.files_wrap = tk.Frame(p, bg=BG_APP)
        f_top = tk.Frame(self.files_wrap, bg=BG_APP); f_top.pack(fill="x", pady=(0, 8))
        tk.Label(f_top, text="Project:", bg=BG_APP, fg=DIM, font=("Segoe UI Semibold", 9)).pack(side="left", padx=(0, 6))
        self.browser_proj_var = tk.StringVar()
        self.browser_proj_cb = ttk.Combobox(f_top, textvariable=self.browser_proj_var, state="readonly", width=26)
        self.browser_proj_cb.pack(side="left", padx=(0, 10))
        self.browser_proj_cb.bind("<<ComboboxSelected>>", lambda _e: self.refresh_file_browser())
        self.browser_search = tk.StringVar()
        tk.Entry(f_top, textvariable=self.browser_search, bg=BG_INPUT, fg=FG, insertbackground=FG, relief="flat", width=24).pack(side="left", ipady=4)
        self.browser_search.trace_add("write", lambda *_: self.refresh_file_browser())
        f_panes = ttk.Panedwindow(self.files_wrap, orient="horizontal"); f_panes.pack(fill="both", expand=True)
        f_left = tk.Frame(f_panes, bg=BG_CARD); f_right = tk.Frame(f_panes, bg=BG_CARD, padx=12, pady=10)
        f_panes.add(f_left, weight=3); f_panes.add(f_right, weight=2)
        self.browser_tree = Table(f_left, columns=("status",), show="tree headings", style="Modern.Treeview")
        self.browser_tree.heading("#0", text="FILE OR FOLDER", anchor="w"); self.browser_tree.column("#0", width=280, anchor="w")
        self.browser_tree.heading("status", text="LOCKOUT STATUS", anchor="w"); self.browser_tree.column("status", width=130, anchor="w")
        fsb = ttk.Scrollbar(f_left, orient="vertical", command=self.browser_tree.yview)
        self.browser_tree.configure(yscrollcommand=fsb.set)
        self.browser_tree.pack(side="left", fill="both", expand=True); fsb.pack(side="right", fill="y")
        self.browser_tree.bind("<<TreeviewSelect>>", lambda _e: self._show_browser_file_info())
        self.browser_title = tk.Label(f_right, text="Pick a file to see its Lockout status & history.", bg=BG_CARD, fg=FG, font=("Segoe UI Semibold", 11), anchor="w", justify="left", wraplength=280)
        self.browser_title.pack(fill="x")
        self.browser_history = tk.Text(f_right, height=14, bg=BG_INPUT, fg=FG, relief="flat", font=("Segoe UI", 9), padx=10, pady=8, wrap="word")
        self.browser_history.pack(fill="both", expand=True, pady=(8, 0))
        self._browser_iid = {}

    def _set_activity_view(self, view):
        self.activity_view = view
        if view == "files":
            self.activity_wrap.pack_forget()
            self.files_wrap.pack(fill="both", expand=True)
            self.btn_files_view._bg, self.btn_files_view._cur_bg = BLU, BLU
            self.btn_guard._bg, self.btn_guard._cur_bg = SLATE, SLATE
            self.btn_court._bg, self.btn_court._cur_bg = SLATE, SLATE
            self.btn_files_view._draw(); self.btn_guard._draw(); self.btn_court._draw()
            self.refresh_file_browser()
        else:
            self.files_wrap.pack_forget()
            self.activity_wrap.pack(fill="both", expand=True)
            self.btn_files_view._bg, self.btn_files_view._cur_bg = SLATE, SLATE
            self.btn_files_view._draw()

    def refresh_file_browser(self, select_path=""):
        if not hasattr(self, "browser_tree"):
            return
        projs = self.known_projects()
        names = [os.path.basename(p) or p for p in projs]
        self.browser_proj_cb.configure(values=names)
        if select_path:
            sp_low = lo.norm(select_path)
            for p, nm in zip(projs, names):
                if sp_low.startswith(lo.norm(p).rstrip("\\") + "\\"):
                    self.browser_proj_var.set(nm); break
        if not self.browser_proj_var.get() and names:
            self.browser_proj_var.set(names[0])
        chosen_name = self.browser_proj_var.get()
        proj_root = next((p for p, nm in zip(projs, names) if nm == chosen_name), projs[0] if projs else "")
        tv = self.browser_tree
        for i in tv.get_children():
            tv.delete(i)
        self._browser_iid = {}
        if not proj_root or not os.path.isdir(proj_root):
            return
        st = lo.state() or {}
        locks_k = set((st.get("locks") or {}).keys())
        temp_k = set((st.get("temp") or {}).keys())
        q = self.browser_search.get().strip().lower()
        skip = {".git", "node_modules", "__pycache__", "dist", "build", ".venv", "venv", "_internal"}
        sel_iid = None
        count = 0
        for cur_d, dirs, files in os.walk(proj_root):
            dirs[:] = sorted(d for d in dirs if d not in skip)
            for fn in sorted(files):
                full = os.path.join(cur_d, fn)
                rel = os.path.relpath(full, proj_root)
                if q and q not in rel.lower():
                    continue
                k = lo.norm(full)
                status = "🔒 Locked" if k in locks_k else ("🔓 Open" if k in temp_k else "Saved copy / Open")
                iid = tv.insert("", "end", text=rel, values=(status,))
                self._browser_iid[iid] = full
                if select_path and lo.norm(select_path) == k:
                    sel_iid = iid
                count += 1
                if count >= 400:
                    break
            if count >= 400:
                break
        if sel_iid:
            tv.selection_set(sel_iid); tv.see(sel_iid)
            self._show_browser_file_info()

    def _show_browser_file_info(self):
        sel = self.browser_tree.selection()
        fp = self._browser_iid.get(sel[0]) if sel else ""
        self.browser_history.config(state="normal"); self.browser_history.delete("1.0", "end")
        if not fp:
            self.browser_title.config(text="Pick a file to see its Lockout status & history.")
            self.browser_history.config(state="disabled")
            return
        self.browser_title.config(text=f"{os.path.basename(fp)}\n{fp}")
        k = lo.norm(fp)
        st = lo.state() or {}
        if k in (st.get("locks") or {}):
            self.browser_history.insert("end", "Status: Locked by Windows (changes need your approval)\n\n")
        elif k in (st.get("temp") or {}):
            self.browser_history.insert("end", "Status: Temporarily open for changes\n\n")
        else:
            self.browser_history.insert("end", "Status: Open (watched by Saved Copies)\n\n")
        hist = [r for r in reversed(getattr(self, "_activity_history", [])) if any(lo.norm(p) == k for p in r[4])]
        if hist:
            self.browser_history.insert("end", "Lockout history for this file:\n")
            for stamp, title, _, detail, _ in hist[:20]:
                self.browser_history.insert("end", f"• {stamp} — {title}" + (f" ({detail})" if detail else "") + "\n")
        else:
            self.browser_history.insert("end", "No Lockout events recorded for this file yet.\n")
        self.browser_history.config(state="disabled")

    def _browse_activity_file_in_app(self):
        sel = self.activity_files.curselection()
        path = self.activity_paths[sel[0]] if sel else ""
        self._set_activity_view("files")
        if path:
            self.refresh_file_browser(select_path=path)

    def _show_latest_trail(self):
        if not lockout_trail:
            return
        reqs = lockout_trail.recent_requests(limit=15)
        if not reqs:
            messagebox.showinfo("See What Happened", "No request trail recorded yet. New popups automatically record every step.")
            return
        picked = reqs[0]["request_id"]
        if len(reqs) > 1:
            picked = self.pick_list("See What Happened: pick a request", "Pick any request to inspect every step Lockout recorded.",
                                    [(r["request_id"], (f"{r.get('series', '').title()} #{r.get('series_num', '')}", r.get("project_name", ""), r.get("step", ""))) for r in reqs],
                                    ok_text="See Steps", cols=(("name", "REQUEST", 150), ("kind", "PROJECT", 180), ("info", "LAST STEP", 160)))
        if not picked:
            return
        info = lockout_trail.explain_request_trail(picked)
        txt = f"{info['series_tag']} ({info['project_name']})\n\n{info['headline']}\nNext: {info['next_action']}\n\nSTEPS RECORDED\n" + ("\n".join(info["steps"]) or "None")
        self.show_text("See What Happened", txt)

    def _copy_latest_support(self):
        if not lockout_trail:
            return
        reqs = lockout_trail.recent_requests(limit=1)
        if not reqs:
            messagebox.showinfo("Copy Support Details", "No request trail recorded yet.")
            return
        txt = lockout_trail.format_support_details(reqs[0]["request_id"])
        self.root.clipboard_clear(); self.root.clipboard_append(txt); self.root.update()
        messagebox.showinfo("Copied", "Support details copied (private keys, file contents, and chat text are excluded).")

    def _set_log_kind(self, kind):
        if getattr(self, "activity_view", "activity") != "activity":
            self._set_activity_view("activity")
        self.log_kind = kind
        self.btn_court._bg, self.btn_court._cur_bg = (BLU, BLU) if kind == "court" else (SLATE, SLATE)
        self.btn_guard._bg, self.btn_guard._cur_bg = (BLU, BLU) if kind == "guard" else (SLATE, SLATE)
        self.btn_court._draw(); self.btn_guard._draw()
        self._last_log_txt = None
        self.refresh_logs()

    def _build_settings_page(self):
        p = tk.Frame(self.main, bg=BG_APP)
        self.pages["settings"] = p
        self._page_header(p, "Settings & Help")
        outer = tk.Frame(p, bg=BG_APP); outer.pack(fill="both", expand=True)
        cv = tk.Canvas(outer, bg=BG_APP, highlightthickness=0, bd=0)
        vsb = ttk.Scrollbar(outer, orient="vertical", command=cv.yview); cv.configure(yscrollcommand=vsb.set)
        vsb.pack(side="right", fill="y"); cv.pack(side="left", fill="both", expand=True)
        grid = tk.Frame(cv, bg=BG_APP); gid = cv.create_window(0, 0, window=grid, anchor="nw")
        grid.bind("<Configure>", lambda e: cv.configure(scrollregion=cv.bbox("all")))
        cv.bind("<Configure>", lambda e: cv.itemconfigure(gid, width=e.width - 4))
        cv.bind_all("<MouseWheel>", lambda e: self.page == "settings" and cv.yview_scroll(int(-e.delta / 120), "units"))
        self.settings_canvas = cv
        lic = __import__("lockout_license").status()
        items = [
            ("⭐  Turn on Pro", ("Pro is on" + (f" ({lic[1].get('name')})" if lic[1] and lic[1].get('name') else "") + ". Thank you!") if lic[0] == "pro" else
             "Enter the code from your purchase email. Pro adds saved copies of what works, a second AI, locking part of a file, hiding secret files, checks before publishing, finding private keys and phone alerts.",
             "Turn on Pro" if lic[0] != "pro" else "Pro Details", self.license_dlg, GRN, GRN_H),
            ("🛡  What Lockout Protects & Honest Limits", "See which local AI tools are blocked by Windows, which get line-by-line approval popups, and what Lockout does not cover.",
             "See What's Covered", self.show_protection_limits, BLU, BLU_H),
            ("📥  Check a Downloaded Copy First", "Got a newer version from Lovable, Bolt, a friend or another PC? See what it would change before any of it touches your project.", "Check a Download", self.check_download, GRN, GRN_H),
            ("🔑  Find Private Keys in the Wrong Place", "Looks through a project for passwords and private keys that ended up in ordinary files. The keys themselves are never shown.", "Look for Keys", self.find_keys, BLU, BLU_H),
            ("🤖  Instructions for My AI", "Send these instructions to your AI so it knows how to ask for a change to a locked file instead of guessing.",
             "Copy Instructions", self.copy_ai_note, BLU, BLU_H),
            ("💬  Who Got Your Project's Note", "Claude and Cursor get a short note about your locks when a new chat starts. See who got it, what it says, and whether they used it.", "See What Was Sent", self.show_notes, BLU, BLU_H),
            ("⚖  Let a Second AI Review Changes", "Optional second opinion — by default it advises on your popup and you still press Yes (never a replacement for a real lock).", "Choose Review AIs", self.referee, BLU, BLU_H),
            ("⚡  Quiet Autopilot (Fewer Popups)", "Save working copies with a quiet corner notice instead of interrupting you. Locking a file always asks.", "Autopilot Settings", self.autopilot_settings, GRN, GRN_H),
            ("🚫  Skip Files I Don't Need to Lock", "Files or folders Lockout should stop suggesting to lock (like throwaway logs or files your app rebuilds).", "Edit Skip List", self.nolock, SLATE, SLATE_H),
            ("🔓  Open Files That Change All the Time", "Changelogs, logs and databases only get in the way when they're locked. This finds the ones that are and offers to leave them open.", "Find Them", self.open_everyday, SLATE, SLATE_H),
            ("🔍  Changes Lockout Stopped & Files Put Aside", "Compare any change Lockout stopped with your locked file, or inspect newer files put aside during a restore.", "See Stopped Changes", self.compare, SLATE, SLATE_H),
            ("📄  This Week in Lockout", "Check whether every locked file matches its saved copy and review what Lockout stopped or brought back this week.", "Show Weekly Summary", self.report, SLATE, SLATE_H),
            ("📱  Alerts on My Phone", "Get a message on your phone when Lockout stops a change or a file you're watching changes.", "Phone Alert Settings", self.alerts, SLATE, SLATE_H),
            ("🪟  Choose Which Windows Can Cover a Request", "If you keep a clock or counter on top of other windows, allow your keys to answer a request under it.", "Choose Windows", self.focus_settings, SLATE, SLATE_H),
            ("🚀  Ask Before Replacing Shared Work", "Require your approval before any AI can overwrite or delete saved history on GitHub for a project.", "Protect Shared History", self.gate, SLATE, SLATE_H),
            ("🗑  Remove Lockout", "Removing Lockout will unlock every file it protects on this PC and stop background watching.", "Remove Lockout", self.uninstall, RED, RED_H),
        ]
        for idx, (title, desc, btxt, fn, bg, hov) in enumerate(items):
            r, c = divmod(idx, 2)
            card = tk.Frame(grid, bg=BG_CARD, highlightbackground=BORDER, highlightthickness=1, padx=16, pady=14)
            card.grid(row=r, column=c, padx=(0 if c == 0 else 12, 0), pady=(0, 12), sticky="nsew")
            grid.columnconfigure(c, weight=1, uniform="card")
            tk.Label(card, text=title, bg=BG_CARD, fg=FG, font=("Segoe UI Semibold", 11)).pack(anchor="w")
            dl = tk.Label(card, text=desc, bg=BG_CARD, fg=DIM, justify="left", anchor="w", wraplength=300, font=("Segoe UI", 9))
            dl.pack(fill="x", pady=(4, 10))
            dl.bind("<Configure>", lambda e, l=dl: l.configure(wraplength=max(160, e.width - 4)))
            PillButton(card, text=btxt, command=fn, bg=bg, hover=hov, parent_bg=BG_CARD).pack(anchor="w")

    def admin_pipe(self, req):
        """A setting only you can change: straight through when this window already has admin rights, otherwise Windows asks for its Yes."""
        r = lo.pipe_call(req)
        if r.get("ok") or "admin" not in (r.get("msg") or "").lower():
            return r
        import lockout_admin
        return lockout_admin.send(req, self.root.update)

    # ---------- a downloaded copy ----------
    def check_download(self):
        import lockout_incoming as inc
        found = inc.zips()
        if not found:
            messagebox.showinfo("AI Code Lockout", "No zip files in your Downloads folder or on your Desktop.\n\nDownload the project as a .zip first, then press this again."); return
        z = self.pick_list("📥  Which download?", "Zip files in your Downloads and on your Desktop, newest first. It's opened in its own folder, away from your project, and nothing in it is run.",
                           [(str(p), (p.name, time.strftime("%b %d %I:%M %p", time.localtime(p.stat().st_mtime)))) for p in found], ok_text="Check This One", cols=(("name", "DOWNLOAD", 440), ("info", "WHEN", 260)))
        proj = z and self.choose_project("Which project is it for?", "It's only compared. Nothing comes in until you tick it.")
        if not proj:
            return
        try:
            c = inc.compare(z, proj)
        except inc.Refused as e:
            messagebox.showwarning("AI Code Lockout", str(e)); return
        if not c["rows"]:
            messagebox.showinfo("AI Code Lockout", f"This download is the same as {os.path.basename(proj)}. Nothing to bring in." + (f"\n\n{len(c['only_here'])} file(s) are only in your project." if c["only_here"] else "")); return
        return self.show_download(c)

    def show_download(self, c):
        import lockout_incoming as inc
        name = os.path.basename(c["project"])
        win = tk.Toplevel(self.root); win.title("Check a downloaded copy"); win.configure(bg=BG_APP); sized(win, 900, 640); win.transient(self.root)
        try:
            style_window(win, border_hex=BORDER, caption_hex=BG_SIDE)
        except Exception:
            pass
        new = sum(r["what"] == "new" for r in c["rows"]); newer = [r for r in c["rows"] if r["newer_here"]]
        tk.Label(win, text=f"{new} new, {len(c['rows']) - new} changed. Nothing is in {name} yet.", bg=BG_APP, fg=FG, font=("Segoe UI Semibold", 14)).pack(anchor="w", padx=16, pady=(14, 2))
        tk.Label(win, text="Click a line to tick or untick it. Double-click to see what's different. Files you don't tick stay as they are." +
                 (f" {len(c['only_here'])} file(s) are only in your project, and they stay." if c["only_here"] else "") +
                 (f" {len(c['left_out'])} unsafe or unreadable item(s) were left out." if c["left_out"] else ""), bg=BG_APP, fg=DIM, font=("Segoe UI", 9), justify="left", wraplength=860).pack(anchor="w", padx=16)
        warn = ("Nothing in this download matches this project. Is it the right one?" if c["different_project"] else
                f"In {len(newer)} file(s) your own copy is newer. They're not ticked, because bringing them in would undo that work." if newer else "")
        if warn:
            tk.Label(win, text="⚠  " + warn, bg=AMB, fg="#1c1200", font=("Segoe UI Semibold", 10), padx=10, pady=7, anchor="w", justify="left", wraplength=840).pack(fill="x", padx=16, pady=(8, 0))
        card = tk.Frame(win, bg=BG_CARD, highlightbackground=BORDER, highlightthickness=1); card.pack(fill="both", expand=True, padx=16, pady=(8, 0))
        tv = Table(card, style="Modern.Treeview", columns=("on", "file", "what"), show="headings", selectmode="browse")
        for k, t, w in (("on", "BRING IN", 80), ("file", "FILE", 380), ("what", "WHAT", 380)):
            tv.heading(k, text=t, anchor="w"); tv.column(k, width=w, anchor="w", stretch=k != "on")
        vs = ttk.Scrollbar(card, orient="vertical", command=tv.yview); tv.configure(yscrollcommand=vs.set); tv.pack(side="left", fill="both", expand=True); vs.pack(side="right", fill="y")
        on, row = {}, {}
        for r in sorted(c["rows"], key=lambda r: (not r["newer_here"], r["private"], r["what"] == "new", r["rel"].lower())):
            i = tv.insert("", "end", values=("☑" if inc.wants(r) else "☐", r["rel"].replace("\\", "/"), inc.says(r))); on[i], row[i] = inc.wants(r), r
        bar = tk.Frame(win, bg=BG_APP); bar.pack(fill="x", padx=16, pady=10)
        go = PillButton(bar, text="", command=lambda: done(), bg=GRN, hover=GRN_H, parent_bg=BG_APP, pad_x=18)
        def label():
            n = sum(on.values()); go.set_text(f"Bring in {n} file{'s' if n != 1 else ''}" if n else "Nothing ticked")
        def flip(e):
            i = tv.identify_row(e.y)
            if i in on and tv.identify_column(e.x) == "#1":
                on[i] = not on[i]; tv.set(i, "on", "☑" if on[i] else "☐"); label()
        def every(v):
            for i in on:
                on[i] = v; tv.set(i, "on", "☑" if v else "☐")
            label()
        def look(e=None):
            i = (tv.selection() or [None])[0]
            if i not in row or e is not None and tv.identify_column(e.x) == "#1":
                return
            import lockout_diff
            r = row[i]; rd = lambda p: open(p, encoding="utf-8-sig", errors="replace").read() if os.path.exists(p) else ""
            d = lockout_diff.diff_text(rd(os.path.join(c["project"], r["rel"])), rd(os.path.join(c["folder"], r["rel"])), r["rel"], 3, 1500) if not r["private"] else "This file holds private settings, so it isn't shown."
            self.show_text(r["rel"], "Lines with − are yours now. Lines with + are in the download.\n\n" + d)
        def done():
            rels = [row[i]["rel"] for i in on if on[i]]
            if not rels:
                return
            out = inc.bring_in(c, rels); win.destroy()
            txt = f"{len(out['done'])} file(s) came in." + (f"\n{len(out['asked'])} locked file(s) ask you first. Answer the orange popups." if out["asked"] else "") + \
                  ("\n\nNot brought in:\n" + "\n".join(f"{f}: {w}" for f, w in out["problems"][:10]) if out["problems"] else "")
            if out["aside"] and not messagebox.askyesno("AI Code Lockout", txt + "\n\nYour old versions are kept. Open your project and try it.\n\nKeep the new files? (No puts everything back.)"):
                back, kept = inc.undo(out["aside"])
                messagebox.showinfo("AI Code Lockout", f"{len(back)} file(s) are back the way they were." + (f"\n{len(kept)} were changed since, so they were left alone." if kept else ""))
            elif not out["aside"]:
                messagebox.showinfo("AI Code Lockout", txt)
        tv.bind("<Button-1>", flip); tv.bind("<Double-1>", look)
        go.pack(side="left"); label()
        for t, f in (("Tick all", lambda: every(True)), ("Tick none", lambda: every(False)), ("See the difference", look)):
            PillButton(bar, text=t, command=f, bg=SLATE, hover=SLATE_H, parent_bg=BG_APP).pack(side="left", padx=(8, 0))
        PillButton(bar, text="Close", command=win.destroy, bg=SLATE, hover=SLATE_H, parent_bg=BG_APP).pack(side="right")
        win._go, win._on, win._row = done, on, row
        self._picker = win
        return win

    def find_keys(self):
        if self.need_pro("keys"):
            return
        proj = self.choose_project("Look for private keys in which project?")
        if not proj:
            return
        import lockout_keys as lk
        finds, finished = lk.check_project(proj, lk.project_secrets(proj, lo.locks()), 60)
        more = "" if finished else "\n\nThis project is big. Lockout stopped after a minute, so part of it wasn't checked."
        if not finds:
            messagebox.showinfo("AI Code Lockout", "No private keys found in the wrong place." + more); return
        self.show_text("Private keys in the wrong place", "\n".join(f"•  {lk.say(h)} (line {h['line']})" for h in finds) + "\n\nAsk your AI to move them into the .env file and lock that file.\n" + lk.REPLACE + more)

    def show_notes(self):
        rows = sorted((lo.read(lo.PUBLIC / "notes.json", {}) or {}).values(), key=lambda r: -float(r.get("sent") or 0))
        if not rows:
            messagebox.showinfo("AI Code Lockout", "No AI got a note yet. Claude and Cursor get one when you start a new chat in a project with locked files."); return
        when = lambda t: time.strftime("%b %d %I:%M %p", time.localtime(float(t)))
        self.show_text("Who got your project's note", "\n\n".join(
            f"{r.get('ai')}, {r.get('project')}\nSent: {when(r['sent'])}\n" + (f"Used Lockout: {when(r['used'])}" if float(r.get("used") or 0) >= float(r["sent"]) else "It hasn't used Lockout since, so there's no proof it read this.") +
            f"\n\n{r.get('text')}\n" + "─" * 60 for r in rows))

    def open_everyday(self):
        ev = lo.everyday_locks()
        if not ev:
            messagebox.showinfo("AI Code Lockout", "None of your locked files change all the time. Nothing to do."); return
        pick = self.pick_list("🔓  Files that change all the time", "These are locked, so every AI has to ask about them again and again. Pick the ones to leave open. You confirm it on the red popup.",
                              [(p, (os.path.basename(p), os.path.dirname(p))) for p in ev], multi=True, ok_text="Leave Open")
        if pick:
            lo.ask("ask_unlock", pick, "You", "These files change all the time, so locking them only gets in the way.", minutes=0, wait=0)

    def show_protection_limits(self):
        d = lo.protection_disclosure()
        txt = (
            f"{d['title']}\n\n"
            f"1. BLOCKED BY WINDOWS ON THIS PC\n{d['enforced']}\n\n"
            f"2. EXACT LINE-BY-LINE CHANGE POPUPS\n{d['exact_changes']}\n\n"
            f"3. RIVAL AI REFEREE (OPTIONAL SECOND OPINION)\n{d['referee']}\n\n"
            f"4. HONEST LIMITS\n{d['limits']}"
        )
        self.show_text(d["title"], txt)

    def toggle_human_only(self):
        paths = self.selected()
        if not paths:
            messagebox.showinfo("Human Approval Only", "Select one or more locked files first, then click Human Only.\n\nFiles marked Human Approval Only can never be changed automatically by a second AI.")
            return
        locks = lo.locks() or {}
        cur_flags = [bool((locks.get(lo.norm(p)) or {}).get("human_only")) for p in paths if lo.norm(p) in locks]
        if not cur_flags:
            messagebox.showinfo("Human Approval Only", "Pick locked files (not unlocked ones) to mark Human Approval Only.")
            return
        want = not all(cur_flags)
        r = self.admin_pipe({"action": "set_human_only", "paths": paths, "human_only": want})
        messagebox.showinfo("AI Code Lockout", r.get("msg") or "Done.")

    def copy_ai_note(self):
        self.root.clipboard_clear(); self.root.clipboard_append(lo.ai_note()); self.root.update()
        messagebox.showinfo("AI Code Lockout", "Copied.\n\nIn ChatGPT: your name > Personalization > Custom instructions, paste it in, save.\n"
                            "Claude or Gemini: paste it into a project's or Gem's instructions.")

    def autopilot_settings(self):
        win = tk.Toplevel(self.root); win.title("Quiet Autopilot"); win.configure(bg=BG_APP); sized(win, 560, 300); win.transient(self.root)
        try:
            style_window(win, border_hex=BORDER, caption_hex=BG_SIDE)
        except Exception:
            pass
        cur = lo.read(lo.ROOT / "secret" / "approver.json", {}) or {}
        qa_v = tk.BooleanVar(value=bool(cur.get("quiet_autopilot", True)))
        wr_v = tk.BooleanVar(value=bool(cur.get("wait_short_reset", True)))
        tk.Label(win, text="⚡  Quiet Autopilot", bg=BG_APP, fg=FG, font=("Segoe UI Semibold", 14)).pack(anchor="w", padx=18, pady=(16, 4))
        tk.Label(win, text="Keep your hands off the keyboard for safe, reversible steps. Unlocks, locked-file edits, rewinds, and publishing always still ask.",
                 bg=BG_APP, fg=DIM, font=("Segoe UI", 9), wraplength=520, justify="left").pack(anchor="w", padx=18, pady=(0, 12))
        box = tk.Frame(win, bg=BG_CARD, highlightbackground=BORDER, highlightthickness=1, padx=14, pady=12)
        box.pack(fill="x", padx=18)
        tk.Checkbutton(box, text="Save working copies quietly (4-second corner notice)",
                       variable=qa_v, bg=BG_CARD, fg=FG, selectcolor=SLATE, activebackground=BG_CARD,
                       activeforeground=FG, font=("Segoe UI Semibold", 9), wraplength=480, justify="left").pack(anchor="w", pady=3)
        tk.Checkbutton(box, text="Wait quietly up to 5 minutes if a second AI is out of usage on a background lock offer",
                       variable=wr_v, bg=BG_CARD, fg=FG, selectcolor=SLATE, activebackground=BG_CARD,
                       activeforeground=FG, font=("Segoe UI Semibold", 9), wraplength=480, justify="left").pack(anchor="w", pady=3)
        msg = tk.Label(win, text="", bg=BG_APP, fg=DIM, font=("Segoe UI", 9))
        msg.pack(anchor="w", padx=18, pady=(8, 0))
        def save():
            r = self.admin_pipe({"action": "set_approver_cfg", "quiet_autopilot": qa_v.get(), "wait_short_reset": wr_v.get()})
            if r.get("ok"):
                win.destroy()
            else:
                msg.config(text=r.get("msg") or "Needs Windows Admin permission to save.", fg=AMB)
        bar = tk.Frame(win, bg=BG_APP); bar.pack(fill="x", padx=18, pady=12)
        PillButton(bar, text="Save Settings", command=save, bg=GRN, hover=GRN_H, parent_bg=BG_APP, pad_x=18).pack(side="left")
        PillButton(bar, text="Close", command=win.destroy, bg=SLATE, hover=SLATE_H, parent_bg=BG_APP, pad_x=14).pack(side="right")
        return win

    # ---------- live data refresh ----------
    @staticmethod
    def _exit_stamp():
        try:
            return (lo.PUBLIC / "closed-by-you.txt").read_text(encoding="ascii")
        except OSError:
            return ""

    def open_live_work(self):
        if self._j_live is None: self._j_live = j226.LiveWork(self)
        self._j_live.open()

    def refresh(self):
        request = lo.read(lo.SETTINGS / "dashboard_open.json", {}) if FROZEN and not lo.test_mode() else {}
        if isinstance(request, dict) and isinstance(request.get("t"), (int, float)) and request["t"] > self._dashboard_open_t:
            self._dashboard_open_t = request["t"]
            if request.get("page") in ("overview", "changes", "seals", "stats", "logs", "settings"):
                if self.mode == "on" and request["page"] in self.pages:
                    self.show_page(request["page"])
                else:
                    self.page = request["page"]
            self.root.deiconify(); self.root.lift()
        exited = self._exit_stamp()
        if exited and exited != self._last_exit:
            self.root.destroy()
            return
        self._last_exit = exited
        if not lo.installed():
            self.build_shell("new")
        else:
            if self.root.state() in ("withdrawn", "iconic"):
                self._j_inventory.cancel()
                if self._j_live is None: self._j_live = j226.LiveWork(self)
                # Never construct the dashboard for the resident-only startup.
                # Incoming open requests and exit stamps were processed above.
                self.root.after(1000, self.refresh)
                return
            self.build_shell("on")
            st = lo.state()
            self._j_inventory.update_visible(st.get("roots") or [], self.page == "overview" and j226.visible(self.root))
            inv_changed = self._j_snapshot is not self._j_inventory.result
            self._j_snapshot = self._j_inventory.result
            if self._j_live is None: self._j_live = j226.LiveWork(self)
            running = lo.read(lo.PUBLIC / "status.json", {}).get("version")
            if lo.guard_on() and running != lo.APP_VERSION:
                self.version_warning.pack(anchor="w", pady=(2,0))
            else: self.version_warning.pack_forget()
            locks = st.get("locks") or {}
            temp = st.get("temp") or {}
            secs = st.get("sections") or {}
            seals = st.get("seals") or {}
            on = lo.guard_on()

            self.guard_badge.config(
                text=("●  Watching & Protecting" + ("  ·  Alerts ON" if st.get("alerts_on") else "")) if on else "○  Turn protection back on",
                bg="#0d281e" if on else "#2a161b",
                fg=GRN if on else RED,
                cursor="" if on else "hand2",
            )
            self.stat_lbls["locks"].config(text=str(len(locks)))
            self.stat_lbls["sections"].config(text=str(len(secs)))
            self.stat_lbls["open"].config(text=str(len(temp)))
            self.stat_lbls["seals"].config(text=str(len(seals)))
            self.refresh_series_bar(st.get("series_counts") or {})

            rows = []
            for e in locks.values():
                tag = "secret" if e.get("secret") else "locked"
                label = "SECRET (.env)" if e.get("secret") else ("👤 HUMAN ONLY" if e.get("human_only") else "LOCKED")
                rows.append((label, e.get("locked_at", ""), e.get("by", ""), e.get("path", ""), tag))
            for s in secs.values():
                rows.append((f"SECTION: {s.get('name', '')}", s.get("locked_at", ""), s.get("by", ""), s.get("path", ""), "section"))
            for e in temp.values():
                rows.append(("OPEN", "until " + time.strftime("%H:%M", time.localtime(e["relock_at"])), e.get("by", ""), e.get("path", ""), "open"))
            rows.sort(key=lambda r: str(r[1]), reverse=True)
            if rows != self._last_rows or inv_changed:
                self._last_rows = rows
                self.populate_tree()

            # Seals table
            s_rows = sorted(seals.values(), key=lambda x: x.get("id", ""), reverse=True)
            if s_rows != self._seal_rows:
                self._seal_rows = s_rows
                projs = sorted({os.path.basename(x.get("root", "")) for x in s_rows if x.get("root")}, key=str.lower)
                v, cb = self.seal_filters["project"]; cb.configure(values=["All"] + projs)
                self.populate_seals()

            self.refresh_logs()
            if lockout_stats and hasattr(self, "saved_time_badge"):
                try:
                    sm = lockout_stats.quick_summary(max_age=10.0)
                    self.saved_time_badge.config(text=f"⏱  Saved: {sm['all_time_text']}")
                except Exception:
                    pass
            if self.page == "seals":
                self.refresh_blackbox_bar()
        self.root.after(1000, self.refresh)

    def refresh_series_bar(self, counts=None):
        if not hasattr(self, "series_summary_lbl"):
            return
        sc = counts if counts is not None else (lo.state().get("series_counts") or {})
        picked = self.picked_projects()
        if len(picked) == 1:
            pk = lo.norm(picked[0]).rstrip("\\")
            rec = sc.get(pk) or next((v for k, v in sc.items() if k.rstrip("\\") == pk), None)
            title = os.path.basename(picked[0]) or picked[0]
            self.series_summary_lbl.show(f"{title} popups (all AIs):", rec or {})
            return
        self.series_summary_lbl.show("All-time popups (all AIs):", {c: sum(int(x.get(c) or 0) for x in sc.values() if isinstance(x, dict)) for c in lo.SERIES_ORDER})

    def show_series_counters(self):
        sc = lo.state().get("series_counts") or {}
        win = tk.Toplevel(self.root); win.title("All-Time Popup Counters by Project"); win.configure(bg=BG_APP); sized(win, 880, 480); win.transient(self.root)
        try:
            style_window(win, border_hex=BORDER, caption_hex=BG_SIDE)
        except Exception:
            pass
        tk.Label(win, text="All-Time Popup Counters by Project", bg=BG_APP, fg=FG, font=("Segoe UI Semibold", 14)).pack(anchor="w", padx=16, pady=(14, 2))
        tk.Label(win, text="Each color keeps its own advancing counter per project across every AI, and never resets across updates or restarts.",
                 bg=BG_APP, fg=DIM, font=("Segoe UI", 9)).pack(anchor="w", padx=16, pady=(0, 10))
        card = tk.Frame(win, bg=BG_CARD, highlightbackground=BORDER, highlightthickness=1)
        card.pack(fill="both", expand=True, padx=16, pady=(0, 14))
        cols = ("green", "amber", "red", "blue", "violet", "total", "last_ai", "last_at")
        tv = Table(card, style="Modern.Treeview", columns=cols, show="tree headings")
        tv.heading("#0", text="PROJECT", anchor="w"); tv.column("#0", width=190, anchor="w")
        dot_headings(tv, 88)
        for c, w, t in (("total", 65, "TOTAL"),
                        ("last_ai", 110, "LAST AI"), ("last_at", 130, "LAST TIME")):
            tv.heading(c, text=t, anchor="w"); tv.column(c, width=w, anchor="w")
        sb = ttk.Scrollbar(card, orient="vertical", command=tv.yview); tv.configure(yscrollcommand=sb.set)
        tv.pack(side="left", fill="both", expand=True); sb.pack(side="right", fill="y")
        for rec in sorted((v for v in sc.values() if isinstance(v, dict)), key=lambda x: str(x.get("name", "")).lower()):
            g, a, r, b, v = (int(rec.get(k, 0)) for k in lo.SERIES_ORDER)
            tv.insert("", "end", text=rec.get("name") or rec.get("path") or "Project",
                      values=(g, a, r, b, v, g + a + r + b + v, rec.get("last_ai") or "", rec.get("last_at") or ""))
        win._counters_tree = tv
        return win

    def populate_tree(self):
        if not hasattr(self, "tree"):
            return
        q = self.search_var.get().strip().lower()
        sel_paths = set(self.selected())
        sel_projects = {self.tree.item(i, "text") for i in self.tree.selection() if not self.tree.parent(i)}
        for i in self.tree.get_children():
            self.tree.delete(i)
        self._iid_path = {}
        groups = {}
        for row in self._last_rows:
            state_lbl, when, by, path, tag = row
            if q and q not in path.lower() and q not in state_lbl.lower() and q not in str(by).lower():
                continue
            projects, inv_files = self._j_inventory.result
            groups.setdefault(j226.owner(path, projects) or project_of(path), []).append(row)
        projects, inv_files = self._j_inventory.result
        for project in projects:
            if not q or q in projects[project].lower() or any(q in f.lower() for f in inv_files.get(project, [])):
                groups.setdefault(project, [])
        for proj in sorted(groups, key=lambda k: os.path.basename(k).lower()):
            rows = groups[proj]
            name = projects.get(proj, os.path.basename(proj) or proj)
            n_open = sum(1 for r in rows if r[4] == "open")
            summary = f"{len(rows) - n_open} locked" + (f", {n_open} open" if n_open else "")
            if proj in projects:
                locked_paths = {lo.norm(r[3]) for r in self._last_rows if r[4] in ("locked", "secret", "open") and (j226.owner(r[3], projects) or project_of(r[3])) == proj}
                unlocked = sum(lo.norm(f) not in locked_paths for f in inv_files.get(proj, []))
                summary = f"{len(locked_paths)} Lock · {unlocked} Keep unlocked"
            pid = self.tree.insert("", "end", text=name, values=(summary, rows[0][1] if rows else "", "", proj), tags=("project",),
                                   open=(name in self._open_projects or bool(q)))
            self._iid_path[pid] = None
            if name in sel_projects:
                self.tree.selection_add(pid)
            for state_lbl, when, by, path, tag in rows:
                if proj in projects and tag in ("locked", "secret", "open"):
                    state_lbl = j226.rule(path)
                rel = os.path.relpath(path, proj) if path.lower().startswith(proj.lower()) else path
                iid = self.tree.insert(pid, "end", text="", values=(state_lbl, when, by, rel), tags=(tag,))
                self._iid_path[iid] = path
                if path in sel_paths and name not in sel_projects:
                    self.tree.selection_add(iid)

    # ---------- Sealed tab: projects -> features, filterable ----------
    RANK = {"importance": {"critical": 0, "high": 1, "normal": 2, "low": 3}, "power": {"high": 0, "medium": 1, "low": 2},
            "proof": {"tested live": 0, "checks pass": 1, "untested": 2}}

    def seal_matches(self, x):
        f = {k: v.get() for k, (v, cb) in self.seal_filters.items()}
        feat = x.get("kind") == "feature"
        if f["kind"] == "Features only" and not feat or f["kind"] == "Whole-project seals" and feat:
            return False
        if f["project"] != "All" and os.path.basename(x.get("root", "")) != f["project"]:
            return False
        for k in ("importance", "role", "power", "proof"):
            if f[k] != "All" and (not feat or x.get(k) != f[k]):
                return False
        q = self.seal_search.get().strip().lower()
        hay = " ".join(str(x.get(k, "")) for k in ("name", "about", "check", "by", "built_by", "root")) + " " + " ".join(x.get("files") or [])
        return not q or q in hay.lower()

    def sort_seals(self, col):
        cur, rev = self._seal_sort
        self._seal_sort = (col, not rev if cur == col else False)
        self.populate_seals()

    def populate_seals(self):
        if not hasattr(self, "seal_tree"):
            return
        t = self.seal_tree
        keep = {self._seal_iid.get(i, {}).get("id") for i in t.selection()}
        for i in t.get_children():
            t.delete(i)
        self._seal_iid = {}
        groups = {}
        for x in self._seal_rows:
            if self.seal_matches(x):
                groups.setdefault(x.get("root", ""), []).append(x)
        tests = self.tests_by_project()
        plain = all(v.get() in ("All", "Everything") for v, cb in self.seal_filters.values()) and not self.seal_search.get().strip()
        for r in tests if plain else ():                     # a project can have tests before it has a saved copy
            if not any(lo.norm(r) == lo.norm(g) for g in groups):
                groups[r] = []
        col, rev = self._seal_sort
        def key(x):
            if col in self.RANK:
                return (self.RANK[col].get(x.get(col), 9), x.get("name", "").lower())
            if col == "files":
                return (-int(x.get("count", 0) or 0),)
            if col == "time":
                return (x.get("id", ""),)
            return (str(x.get(col) or x.get("built_by") or "").lower(),)
        filtering = any(v.get() not in ("All", "Everything") for v, cb in self.seal_filters.values()) or self.seal_search.get().strip()
        for root in sorted(groups, key=lambda r: os.path.basename(r).lower()):
            items = groups[root]
            feats = [x for x in items if x.get("kind") == "feature"]
            whole = [x for x in items if x.get("kind") != "feature"]
            name = os.path.basename(root) or root
            crit = sum(1 for x in feats if x.get("importance") == "critical")
            summary = f"{len(feats)} feature(s)" + (f", {crit} critical" if crit else "") + (f" · {len(whole)} whole-project seal(s)" if whole else "")
            pid = t.insert("", "end", text=f"{name}   —   {summary}", values=("", "", "", "", "", "", ""), tags=("project",),
                           open=(root in self._seal_open or bool(filtering) or len(groups) == 1))
            self._seal_iid[pid] = {"root": root, "project": True}
            said = next((s for r, s in tests.items() if lo.norm(r) == lo.norm(root)), "")
            if said:
                iid = t.insert(pid, "end", text=f"🧪 Tests: {said}", values=("", "", "", "", "", "", ""), tags=("normal",))
                self._seal_iid[iid] = {"root": root, "project": True, "tests": True}
            for x in sorted(feats, key=key, reverse=rev):
                iid = t.insert(pid, "end", text="🧩 " + x.get("name", ""), tags=(x.get("importance", "normal"),),
                               values=(x.get("importance", ""), x.get("role", ""), x.get("power", ""), x.get("proof", ""),
                                       x.get("count", 0), x.get("time", ""), x.get("built_by") or x.get("by", "")))
                self._seal_iid[iid] = x
                if x.get("id") in keep:
                    t.selection_add(iid)
            for x in whole:
                iid = t.insert(pid, "end", text="📦 Whole project: " + x.get("name", ""), tags=("whole",),
                               values=("", "", "", "", x.get("count", 0), x.get("time", ""), ""))
                self._seal_iid[iid] = x
                if x.get("id") in keep:
                    t.selection_add(iid)

    def show_seal_detail(self):
        sel = self.seal_tree.selection()
        x = self._seal_iid.get(sel[0]) if sel else None
        if x and x.get("tests"):
            self.seal_detail.config(text="What was tested in this project, how, and what happened. Double-click it, or press See the Tests.")
            return
        if not x or x.get("project"):
            self.seal_detail.config(text="Click a feature to see its files, what it depends on, and the check that proves it works.")
            return
        if x.get("kind") != "feature":
            self.seal_detail.config(text=f"Whole-project seal '{x.get('name')}' ({x.get('count')} files, {x.get('time')}). "
                                         "Rewind puts the whole project back; newer files are moved aside, never deleted.")
            return
        files = x.get("files") or []
        uses = [y.get("name") for y in self._seal_rows if y.get("kind") == "feature" and y is not x and y.get("root") == x.get("root")
                and set(y.get("files") or []) & set(files)]
        self.seal_detail.config(text=
            f"🧩 {x.get('name')}" + (f"  ·  {x['about']}" if x.get("about") else "") +
            f"\nFiles: {', '.join(files[:8])}" + (f" +{len(files) - 8} more" if len(files) > 8 else "") +
            (f"\nDepends on: {', '.join(x['depends_on'])}" if x.get("depends_on") else "") +
            (f"\nShares files with: {', '.join(uses)}" if uses else "") +
            (f"\nCheck that proves it works: {x['check']}" if x.get("check") else "\nNo check command saved.") +
            "\n⏪ Rewind Selected puts back only this feature's files. The rest of the project is left alone.")

    @staticmethod
    def _read_activity(lines, court=False):
        labels = {
            "LOCKED": ("File locked", "Locks and unlocks"),
            "RELOCKED": ("File locked again", "Locks and unlocks"),
            "UNLOCKED": ("File opened for changes", "Locks and unlocks"),
            "EDITED": ("Approved change made", "Changes"),
            "UNDONE": ("Earlier copy brought back", "Saved copies"),
            "SEALED": ("Working copy saved", "Saved copies"),
            "REWOUND": ("Earlier copy brought back", "Saved copies"),
            "CAUGHT": ("Lockout caught a change", "Warnings"),
            "TAMPER": ("Something Lockout watches changed unexpectedly", "Warnings"),
            "DENIED": ("Request turned down", "Requests"),
            "REFUSED": ("Lockout couldn’t allow a request", "Warnings"),
            "ERROR": ("Lockout ran into a problem", "Warnings"),
            "GUARD ON": ("Protection started", "Everything"),
            "GUARD OFF": ("Lockout stopped watching", "Warnings"),
        }
        rows = []
        path_pattern = re.compile(r'(?i)[a-z]:\\[^\r\n|<>"]+?(?=(?:,\s*[a-z]:\\)|\s{2,}|\s+\([^\r\n]*(?:\)$|;\s)|;\s|$)')
        for line in lines:
            stamp, _, body = line.partition("  " if not court else " · ")
            if not body:
                continue
            if court:
                parts = body.split(" · ", 5)
                if len(parts) < 5:
                    continue
                asker, reviewer, path, _, result = parts[:5]
                title = {"YES": "Second AI supported the change", "NO": "Second AI turned down the change",
                         "ASK": "Second AI asked you to decide"}.get(result, "Second AI gave no answer")
                category, paths = "Changes", [path] if re.match(r"(?i)^[a-z]:\\", path) else []
                detail = f"{reviewer} checked a request from {asker}."
            else:
                keyword = next((key for key in labels if body == key or body.startswith(key + " ")), None)
                if keyword:
                    title, category = labels[keyword]
                elif body.startswith("ASKS TO "):
                    title, category = "Request to " + body[8:].split("  ", 1)[0].lower(), "Requests"
                elif body.startswith("CHANGED (watched)"):
                    title, category = "A file you watch changed", "Changes"
                else:
                    continue
                # Old entries can contain AI-written reasons. Only read the recorded action field.
                recorded = re.split(r"\s+\(by |\s+note: ", body, maxsplit=1)[0]
                paths = [match.group().strip() for match in path_pattern.finditer(recorded)]
                who = re.search(r"\(by ([^:;\r\n)]+)", body)
                detail = f"Asked for by {who.group(1)}." if who else ""
                if keyword == "TAMPER" and "chat transcript" in body:
                    title, detail, paths = "A saved chat record changed", "Lockout could not tell who changed it.", []
            if paths and len(paths) == 1:
                if rows and title == "File locked" and rows[-1][0:4] == [stamp, title, category, detail]:
                    if paths[0] not in rows[-1][4]:
                        rows[-1][4].extend(paths)
                    continue
            rows.append([stamp, title, category, detail, paths])
        return rows

    def refresh_logs(self):
        if not hasattr(self, "activity_tree"):
            return
        target = lo.PUBLIC / ("court.log" if self.log_kind == "court" else "log.txt")
        try:
            stat = target.stat()
            signature = (self.log_kind, stat.st_mtime_ns, stat.st_size)
        except OSError:
            signature = (self.log_kind, None, None)
        if signature != getattr(self, "_activity_signature", None):
            try:
                with target.open("rb") as log:
                    offset = max(0, signature[2] - 256 * 1024)
                    log.seek(offset)
                    if offset:
                        log.readline()
                    lines = log.read().decode("utf-8-sig", errors="replace").splitlines()[-350:]
            except (OSError, TypeError):
                lines = []
            self._activity_signature = signature
            self._activity_history = self._read_activity(lines, self.log_kind == "court")
        query = self.activity_search.get().strip().casefold()
        category = self.activity_filter.get()
        cache = (signature, query, category)
        if getattr(self, "_last_log_txt", None) == cache:
            return
        self._last_log_txt = cache
        selected = self.activity_tree.selection()
        prior = self.activity_rows[int(selected[0])] if selected and self.activity_rows else None
        self.activity_rows = [row for row in reversed(self._activity_history)
                              if (category == "Everything" or category == row[2])
                              and query in " ".join([row[1], row[3], *row[4]]).casefold()]
        tree = self.activity_tree
        items = tree.get_children()
        if items:
            tree.delete(*items)
        self.activity_list_title.configure(text="Second-AI reviews" if self.log_kind == "court" else "Recent activity")
        count = len(self.activity_rows)
        self.activity_count.configure(text=f"{count} {'event' if count == 1 else 'events'}")
        for position, (stamp, title, kind, detail, paths) in enumerate(self.activity_rows):
            shown = f"{len(paths)} files locked" if title == "File locked" and len(paths) > 1 else title
            subject = os.path.basename(paths[0].rstrip("\\/")) if len(paths) == 1 else ""
            caption = " · ".join(part for part in (subject, "Protection" if kind == "Everything" else kind) if part)
            tree.insert("", "end", iid=str(position), text=f"{shown}\n{caption}", image=self.activity_icons[kind],
                        values=(stamp[5:10] + "\n" + stamp[11:16] if len(stamp) == 19 else stamp,),
                        tags=("alternate",) if position % 2 else ())
        if self.activity_rows:
            index = self.activity_rows.index(prior) if prior in self.activity_rows else 0
            tree.selection_set(str(index))
        self._show_activity()

    def _show_activity(self, _event=None):
        chosen = self.activity_tree.selection()
        self.activity_files.delete(0, "end")
        self.activity_paths = ()
        self.activity_file_card.pack_forget()
        if not chosen:
            self.activity_when.configure(text="")
            self.activity_kind_label.configure(text="")
            self.activity_title.configure(text="No matching activity.")
            self.activity_detail.configure(text="Try a different search or choose Everything.")
            self._show_activity_file()
            return
        stamp, title, kind, detail, paths = self.activity_rows[int(chosen[0])]
        if title == "File locked" and len(paths) > 1:
            title = f"{len(paths)} files locked"
            detail = "Lockout recorded these locks at the same time. " + detail
        self.activity_kind_label.configure(text="Protection" if kind == "Everything" else kind,
                                           fg=AMB if kind == "Warnings" else DIM)
        self.activity_title.configure(text=title)
        self.activity_when.configure(text=stamp)
        if not detail:
            detail = {
                "Protection started": "Lockout started watching the files it protects.",
                "Lockout stopped watching": "Lockout stopped watching the files it protects.",
                "Approved change made": "Lockout applied the approved change.",
            }.get(title, "Lockout recorded this event.")
        self.activity_detail.configure(text=detail)
        self.activity_paths = tuple(paths)
        if paths:
            self.activity_file_heading.configure(text="File involved" if len(paths) == 1 else f"{len(paths)} files involved")
            self.activity_files.configure(height=min(4, len(paths)))
            self.activity_file_card.pack(fill="x")
        for path in paths:
            self.activity_files.insert("end", os.path.basename(path.rstrip("\\/")))
        if paths:
            self.activity_files.selection_set(0)
        self._show_activity_file()

    def _show_activity_file(self, _event=None):
        selected = self.activity_files.curselection()
        path = self.activity_paths[selected[0]] if selected else ""
        status = ""
        if path:
            state = lo.state()
            key = lo.norm(path)
            if key in (state.get("locks") or {}):
                status = "Locked now"
            elif key in (state.get("temp") or {}):
                status = "Open for a while"
            elif not os.path.isfile(path):
                status = "File not found here"
        self.activity_path.configure(text="\n".join(part for part in (status, path) if part))

    def _show_file_history(self):
        chosen = self.activity_files.curselection()
        if not chosen:
            return
        path = self.activity_paths[chosen[0]]
        self.activity_filter.set("Everything")
        self.log_kind = "guard"
        self.activity_search.set(path)
        self._set_log_kind("guard")

    def _open_activity_file(self):
        selected = self.activity_files.curselection()
        path = self.activity_paths[selected[0]] if selected else ""
        project_paths = self.known_projects() if path else []
        real_path = os.path.normcase(os.path.realpath(path)) if path else ""
        if not real_path or not any(
            real_path.startswith(os.path.normcase(os.path.realpath(folder)).rstrip("\\") + "\\")
            for folder in project_paths
        ) or not os.path.isfile(path):
            self.activity_path.configure(text="Choose a file that’s still in one of your project folders.")
            return
        try:
            subprocess.Popen([lo.windows_tool("explorer"), "/select,", path])
        except OSError:
            self.activity_path.configure(text="File Explorer couldn’t open this file.")

    def selected(self):
        """Full paths of what's selected. A selected project row means every file in it."""
        if not hasattr(self, "tree"):
            return []
        out = []
        for i in self.tree.selection():
            kids = self.tree.get_children(i)
            for k in (kids if kids else (i,)):
                p = self._iid_path.get(k)
                if p and p not in out:
                    out.append(p)
        return out

    # ---------- in-app pickers (never opens File Explorer / "Open File") ----------
    SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", "dist", "build", ".next", ".cache", "target", ".idea", ".vs"}

    def known_projects(self):
        """Every project the app knows: folders inside the protected folders, plus projects that have locks or seals."""
        st = lo.state()
        found = {}
        for r in st.get("roots") or []:
            r = os.path.normpath(str(r)).rstrip("\\")
            try:
                subs = [e.path for e in os.scandir(r) if e.is_dir() and not e.name.startswith((".", "$"))]
            except OSError:
                subs = []
            for d in subs:
                found[lo.norm(d)] = os.path.normpath(d)
            if not subs and os.path.isdir(r):
                found[lo.norm(r)] = r
        for x in (st.get("seals") or {}).values():
            if x.get("root") and os.path.isdir(x["root"]):
                found[lo.norm(x["root"])] = os.path.normpath(x["root"])
        for e in lo.locks().values():
            d = project_of(e["path"])
            found[lo.norm(d)] = d
        known = self._j_inventory.result[0]
        return sorted(known or found.values(), key=lambda d: os.path.basename(d).lower())

    def pick_list(self, title, hint, rows, multi=False, ok_text="Choose", cols=(("name", "NAME", 280), ("info", "WHERE", 420))):
        """A list inside the app with a search box. rows = [(value, (col1, col2...))]. Returns the value(s) picked, or None."""
        win = tk.Toplevel(self.root); win.title(title); win.configure(bg=BG_APP); sized(win, 820, 560); win.transient(self.root)
        try:
            style_window(win, border_hex=BORDER, caption_hex=BG_SIDE)
        except Exception:
            pass
        tk.Label(win, text=title, bg=BG_APP, fg=FG, font=("Segoe UI Semibold", 14)).pack(anchor="w", padx=16, pady=(14, 2))
        tk.Label(win, text=hint, bg=BG_APP, fg=DIM, font=("Segoe UI", 9), justify="left", wraplength=780).pack(anchor="w", padx=16)
        q = tk.StringVar()
        sb_ = tk.Frame(win, bg=BG_INPUT, highlightbackground=BORDER, highlightthickness=1, padx=8, pady=4); sb_.pack(fill="x", padx=16, pady=8)
        tk.Label(sb_, text="🔎", bg=BG_INPUT, fg=MUTED).pack(side="left")
        ent = tk.Entry(sb_, textvariable=q, bg=BG_INPUT, fg=FG, insertbackground=FG, relief="flat", font=("Segoe UI", 10)); ent.pack(side="left", fill="x", expand=True, padx=4)
        card = tk.Frame(win, bg=BG_CARD, highlightbackground=BORDER, highlightthickness=1); card.pack(fill="both", expand=True, padx=16)
        tv = Table(card, style="Modern.Treeview", columns=[c[0] for c in cols], show="headings", selectmode="extended" if multi else "browse")
        for c, t, w in cols:
            tv.heading(c, text=t, anchor="w"); tv.column(c, width=w, anchor="w", stretch=True)
        vs = ttk.Scrollbar(card, orient="vertical", command=tv.yview); tv.configure(yscrollcommand=vs.set)
        tv.pack(side="left", fill="both", expand=True); vs.pack(side="right", fill="y")
        bar = tk.Frame(win, bg=BG_APP); bar.pack(fill="x", padx=16, pady=10)
        count = tk.Label(bar, text="", bg=BG_APP, fg=MUTED, font=("Segoe UI", 8)); count.pack(side="left")
        iid_val, out = {}, [None]
        def fill(*a):
            tv.delete(*tv.get_children()); iid_val.clear()
            needle = q.get().strip().lower()
            for val, shown in rows:
                if needle and needle not in " ".join(map(str, shown)).lower():
                    continue
                iid_val[tv.insert("", "end", values=shown)] = val
            count.config(fg=MUTED, text=f"{len(iid_val)} shown" + ("   ·   click several (Ctrl / Shift) to pick more than one" if multi else ""))
        def done(e=None):
            picked = [iid_val[i] for i in tv.selection() if i in iid_val]
            if not picked:
                count.config(text="Click one in the list first.", fg=RED); return
            out[0] = picked if multi else picked[0]; win.destroy()
        PillButton(bar, text="Cancel", command=win.destroy, bg=SLATE, hover=SLATE_H, parent_bg=BG_APP).pack(side="right")
        if multi:
            PillButton(bar, text="Select All Shown", command=lambda: tv.selection_set(tv.get_children()), bg=SLATE, hover=SLATE_H, parent_bg=BG_APP).pack(side="right", padx=8)
        PillButton(bar, text=ok_text, command=done, bg=GRN, hover=GRN_H, parent_bg=BG_APP).pack(side="right", padx=8)
        q.trace_add("write", fill); fill()
        tv.bind("<Double-1>", done); win.bind("<Return>", done); win.bind("<Escape>", lambda e: win.destroy())
        win._done = done; self._picker = win   # tests can see it and press the button
        ent.focus_set(); win.grab_set(); win.wait_window()
        return out[0]

    def choose_project(self, title, hint="", need_git=False):
        """Pick a project from the app's own list. Uses the project row clicked on the Locks tab if there is one."""
        picked = self.picked_projects()
        if len(picked) == 1 and (not need_git or os.path.isdir(os.path.join(picked[0], ".git"))):
            return picked[0]
        projs = [d for d in self.known_projects() if not need_git or os.path.isdir(os.path.join(d, ".git"))]
        if not projs:
            messagebox.showinfo("AI Code Lockout", ("No Git projects found" if need_git else "No projects found") +
                                " inside your protected folders.\n\nProtected folders: " + (", ".join(lo.state().get("roots") or []) or "none yet (Install Protection first)"))
            return None
        return self.pick_list(title, hint or "Pick the project. (Only projects inside your protected folders are listed.)",
                              [(d, (os.path.basename(d) or d, os.path.dirname(d))) for d in projs], ok_text="Use This Project",
                              cols=(("name", "PROJECT", 260), ("info", "IN FOLDER", 440)))

    def project_files(self, root, cap=8000):
        out = []
        for dp, dns, fns in os.walk(root):
            dns[:] = sorted(d for d in dns if d not in self.SKIP_DIRS)
            for f in sorted(fns):
                out.append(os.path.join(dp, f))
                if len(out) >= cap:
                    return out
        return out

    def choose_files(self, root, title, hint):
        files = self.project_files(root)
        if not files:
            messagebox.showinfo("AI Code Lockout", f"No files found in {root}."); return None
        locked = {lo.norm(e["path"]) for e in lo.locks().values()}
        rows = []
        for f in files:
            rel = os.path.relpath(f, root)
            try:
                t = time.strftime("%b %d %I:%M %p", time.localtime(os.path.getmtime(f)))
            except OSError:
                t = ""
            rows.append((f, (rel, "🔒 locked" if lo.norm(f) in locked else "", t)))
        return self.pick_list(title, hint, rows, multi=True, ok_text="Use These Files",
                              cols=(("name", "FILE (inside " + os.path.basename(root) + ")", 470), ("lock", "STATUS", 90), ("info", "CHANGED", 140)))

    # ---------- actions (100% PIN-free) ----------
    def install(self):
        if messagebox.askyesno("AI Code Lockout",
                               "Turn on protection now?\n\n"
                               "• Windows will ask for permission once (click Yes)\n"
                               "• No PIN needed — answer requests with one key (Num + / Num −)\n"
                               "• Connects Lockout to your installed AI apps\n"
                               "• Numpad '/' or Alt+Shift+L brings up waiting requests"):
            d = self.ask_projects_folder()
            if not d:
                return
            d = os.path.normpath(d).rstrip("\\")
            elevate(os.path.join(HERE, "install.ps1"), f'-UserSid {my_sid()} -Roots "{d}"')

    def ask_projects_folder(self):
        """Which folder holds your projects? Typed or picked from a list inside the app (no File Explorer)."""
        home = os.path.expanduser("~")
        guess = [str(r) for r in (lo.state().get("roots") or [])]
        for d in (os.path.dirname(HERE) if not FROZEN else "", os.path.join(home, "source", "repos"), os.path.join(home, "code"),
                  os.path.join(home, "projects"), os.path.join(home, "Documents"), os.path.join(home, "Desktop"), home):
            if d and os.path.isdir(d) and d not in guess:
                guess.append(d)
        win = tk.Toplevel(self.root); win.title("Your projects folder"); win.configure(bg=BG_APP); sized(win, 700, 420); win.transient(self.root)
        tk.Label(win, text="Which folder holds your projects?", bg=BG_APP, fg=FG, font=("Segoe UI Semibold", 14)).pack(anchor="w", padx=16, pady=(14, 2))
        tk.Label(win, text="AIs can only lock files inside it. Click a suggestion or type/paste the folder path.", bg=BG_APP, fg=DIM,
                 font=("Segoe UI", 9)).pack(anchor="w", padx=16)
        v = tk.StringVar(value=guess[0] if guess else home)
        tk.Entry(win, textvariable=v, bg=BG_INPUT, fg=FG, insertbackground=FG, relief="flat", font=("Consolas", 10)).pack(fill="x", padx=16, pady=10, ipady=6)
        lb = tk.Listbox(win, bg=BG_CARD, fg=FG, selectbackground=BLU, relief="flat", highlightthickness=1, highlightbackground=BORDER, font=("Segoe UI", 10))
        lb.pack(fill="both", expand=True, padx=16)
        for g in guess:
            lb.insert("end", g)
        lb.bind("<<ListboxSelect>>", lambda e: lb.curselection() and v.set(lb.get(lb.curselection()[0])))
        msg = tk.Label(win, text="", bg=BG_APP, fg=RED, font=("Segoe UI", 9)); msg.pack(anchor="w", padx=16)
        out = [None]
        def ok():
            d = os.path.normpath(v.get().strip().strip('"')).rstrip("\\")
            if not os.path.isdir(d):
                msg.config(text="That folder doesn't exist."); return
            out[0] = d; win.destroy()
        bar = tk.Frame(win, bg=BG_APP); bar.pack(fill="x", padx=16, pady=10)
        PillButton(bar, text="Cancel", command=win.destroy, bg=SLATE, hover=SLATE_H, parent_bg=BG_APP).pack(side="right")
        PillButton(bar, text="Use This Folder", command=ok, bg=GRN, hover=GRN_H, parent_bg=BG_APP).pack(side="right", padx=8)
        win.grab_set(); win.wait_window()
        return out[0]

    def picked_projects(self):
        """Project folders whose row is selected in the Locked tab."""
        if not hasattr(self, "tree"):
            return []
        return [self.tree.item(i, "values")[3] for i in self.tree.selection() if not self.tree.parent(i)]

    def lock_files(self):
        picked = [p for p in self.selected() if p]
        if picked:   # files clicked in the list (e.g. open for a while): lock exactly those, no chooser
            lo.ask("propose_lock", picked, "You", f"Lock {len(picked)} selected file(s) from AI Code Lockout window", wait=0)
            return
        root_dir = self.choose_project("Lock Files: which project?")
        fs = root_dir and self.choose_files(root_dir, "Lock Files", "Click the files to lock (Ctrl / Shift for several). The green LOCK? popup confirms with Num +.")
        if fs:
            lo.ask("propose_lock", list(fs), "You", "Locked from AI Code Lockout window", wait=0)

    def lock_folder(self):
        projs = self.picked_projects()
        if projs:   # a project row clicked: lock every file in that project, no chooser
            lo.ask("propose_lock", projs, "You", "Lock every file in " + ", ".join(os.path.basename(p) for p in projs), wait=0)
            return
        d = self.choose_project("Lock Folder: which project?", "Every file in the project you pick will be offered for locking.")
        if d and messagebox.askyesno("AI Code Lockout", f"Offer every file in\n{d}\nfor locking?\n\n(Press Num + on the green LOCK? popup to confirm.)"):
            lo.ask("propose_lock", [d], "You", "Folder lock from AI Code Lockout window", wait=0)

    def unlock(self):
        sel = self.selected()
        targets = sel if sel else [e["path"] for e in lo.locks().values()]
        if not targets:
            messagebox.showinfo("AI Code Lockout", "No locked files right now.")
            return
        projs = {project_of(p) for p in targets}
        lo.ask("ask_unlock", targets, "You", f"Unlock {len(targets)} file(s) across {len(projs)} project(s) for 1 hour", minutes=60, wait=0)

    def unlock_all(self):
        targets = [e["path"] for e in lo.locks().values()]
        if not targets:
            messagebox.showinfo("AI Code Lockout", "No locked files right now.")
            return
        projs = {project_of(p) for p in targets}
        lo.ask("ask_unlock", targets, "You", f"Unlock {len(targets)} locked file(s) across all {len(projs)} project(s) for 1 hour",
               minutes=60, wait=0)

    def relock_open(self):
        r = lo.pipe_call({"action": "relock", "all": True})
        messagebox.showinfo("AI Code Lockout", r.get("msg", "Done."))

    def need_pro(self, feature):
        """Pro features ask for a license key first. True = stop here."""
        msg = lo.pro_msg(feature)
        if not msg:
            return False
        if messagebox.askyesno("AI Code Lockout Pro", msg + "\n\nEnter a license key now?"):
            self.license_dlg()
        return lo.pro_msg(feature) is not None

    def license_dlg(self):
        L = __import__("lockout_license")
        st, info = L.status()
        buy = L.store().get("buy_url")
        win = tk.Toplevel(self.root); win.title("AI Code Lockout License"); win.configure(bg=BG_APP)
        sized(win, *((580, 450) if (buy and st != "pro") else (560, 270)))
        try:
            style_window(win, border_hex=BORDER, caption_hex=BG_SIDE)
        except Exception:
            pass
        tk.Label(win, text="AI Code Lockout Pro", bg=BG_APP, fg=FG, font=("Segoe UI Semibold", 15)).pack(anchor="w", padx=18, pady=(16, 2))
        tk.Label(win, text=("Pro is on" + (f" for {info.get('name')}" if info and info.get("name") else "") + ".") if st == "pro" else
                 "Paste the license key from your purchase email:", bg=BG_APP, fg=DIM, font=("Segoe UI", 10)).pack(anchor="w", padx=18)
        e = tk.Entry(win, bg=BG_INPUT, fg=FG, insertbackground=FG, relief="flat", highlightbackground=BORDER, highlightthickness=1, font=("Consolas", 10))
        e.pack(fill="x", padx=18, pady=10, ipady=6)
        msg = tk.Label(win, text="", bg=BG_APP, fg=DIM, font=("Segoe UI", 9), wraplength=530, justify="left"); msg.pack(anchor="w", padx=18)
        def go():
            ok, m = L.activate(e.get(), self.admin_pipe)
            msg.config(text=m, fg=GRN if ok else RED)
            if ok:
                if hasattr(self, "pro_badge"):
                    p_now = L.is_pro()
                    self.pro_badge.config(text="⭐  Pro Active" if p_now else "🔑  Activate Pro Key →",
                                          bg="#1c2438" if p_now else "#251b38", fg="#fbbf24" if p_now else "#c084fc")
                win.after(1500, win.destroy)
        row = tk.Frame(win, bg=BG_APP); row.pack(anchor="w", padx=18, pady=(6, 10))
        PillButton(row, text="Activate", command=go, bg=GRN, hover=GRN_H, parent_bg=BG_APP).pack(side="left", padx=(0, 8))
        PillButton(row, text="Close", command=win.destroy, bg=SLATE, hover=SLATE_H, parent_bg=BG_APP).pack(side="left")
        if buy and st != "pro":
            # In-App Only Protocol: show Pro details & copyable store link inside Lockout (never opens an external browser).
            card = tk.Frame(win, bg=BG_CARD, highlightbackground=BORDER, highlightthickness=1, padx=14, pady=12)
            card.pack(fill="x", padx=18, pady=(6, 14))
            tk.Label(card, text="Need a Founder Pro key?", bg=BG_CARD, fg=FG, font=("Segoe UI Semibold", 10)).pack(anchor="w")
            tk.Label(card, text="Save copies of what works and go back to them. Have a second AI check changes. Lock part of a file. Hide secret files. Get asked before anything is published. Find private keys. Check that features still work. Alerts on your phone. Undo one part of a change.",
                     bg=BG_CARD, fg=DIM, font=("Segoe UI", 9), wraplength=510, justify="left").pack(anchor="w", pady=(3, 8))
            link_row = tk.Frame(card, bg=BG_CARD); link_row.pack(fill="x")
            url_ent = tk.Entry(link_row, bg=BG_INPUT, fg=FG, readonlybackground=BG_INPUT, relief="flat", font=("Consolas", 9))
            url_ent.insert(0, buy); url_ent.config(state="readonly")
            url_ent.pack(side="left", fill="x", expand=True, ipady=5, padx=(0, 8))
            def copy_buy():
                self.root.clipboard_clear(); self.root.clipboard_append(buy); self.root.update()
                msg.config(text="Store link copied to clipboard. Paste it when ready to grab your Founder Pro key.", fg=GRN)
            PillButton(link_row, text="Copy Store Link", command=copy_buy, bg=BLU, hover=BLU_H, parent_bg=BG_CARD, pad_x=12, height=30).pack(side="right")
        win.wait_window()

    def ask_seal_choice(self, proj_dir, headless_test=False):
        """Clear two-button choice separating saving a working copy from locking files.
        Returns True (save + lock), False (save copy only), or None (cancel)."""
        if not headless_test and (not self.root.winfo_viewable() or messagebox.askyesnocancel.__module__ != "tkinter.messagebox"):
            return messagebox.askyesnocancel(
                "Save a Working Copy",
                f"Save a working copy of {os.path.basename(proj_dir) or proj_dir}?\n\n"
                "Yes = Save and lock these files    No = Save a copy only",
            )
        win = tk.Toplevel(self.root); win.title("Save a Working Copy"); win.configure(bg=BG_APP); sized(win, 560, 260); win.transient(self.root)
        try:
            style_window(win, border_hex=BORDER, caption_hex=BG_SIDE)
        except Exception:
            pass
        name = os.path.basename(proj_dir) or proj_dir
        tk.Label(win, text=f"Save a working copy of {name}?", bg=BG_APP, fg=FG, font=("Segoe UI Semibold", 14)).pack(anchor="w", padx=18, pady=(16, 4))
        tk.Label(
            win,
            text="Saving a working copy lets you bring these files back later.\n"
                 "Locking them also makes your AI ask permission before changing them.",
            bg=BG_APP, fg=DIM, font=("Segoe UI", 9), justify="left", wraplength=520,
        ).pack(anchor="w", padx=18, pady=(0, 16))
        choice = [None]
        def pick(val):
            choice[0] = val; win.destroy()
        bar = tk.Frame(win, bg=BG_APP); bar.pack(fill="x", padx=18, pady=(6, 16))
        b_copy = PillButton(bar, text="Save a Copy", command=lambda: pick(False), bg=BLU, hover=BLU_H, parent_bg=BG_APP, pad_x=16)
        b_copy.pack(side="left", padx=(0, 8))
        b_lock = PillButton(bar, text="Save and Lock These Files", command=lambda: pick(True), bg=GRN, hover=GRN_H, parent_bg=BG_APP, pad_x=16)
        b_lock.pack(side="left", padx=(0, 8))
        b_can = PillButton(bar, text="Cancel", command=lambda: pick(None), bg=SLATE, hover=SLATE_H, parent_bg=BG_APP, pad_x=14)
        b_can.pack(side="right")
        win._choice_buttons = (b_copy, b_lock, b_can)
        if headless_test:
            return win
        win.grab_set(); win.wait_window()
        return choice[0]

    def seal(self):
        if self.need_pro("seal"):
            return
        d = self.choose_project("Save a Working Copy: which project?", "Every file in this project is copied so you can bring it back later.")
        if not d:
            return
        lock = self.ask_seal_choice(d)
        if lock is None:
            return
        lo.ask("seal", [d], "You", f"Save a working copy of {os.path.basename(d) or d}", wait=0, name="works", lock=bool(lock))

    def rewind(self):
        if self.need_pro("seal"):
            return
        seals = list((lo.state().get("seals") or {}).values())
        if not seals:
            messagebox.showinfo("AI Code Lockout", "No rewind points saved yet. Click 'Seal What Works' first.")
            return
        picked = self.picked_projects()   # a project row clicked on the Locks tab: show just that project's rewind points
        mine = [x for x in seals if picked and lo.norm(x.get("root", "")) == lo.norm(picked[0])]
        rows = sorted(mine or seals, key=lambda x: x.get("id", ""), reverse=True)
        x = self.pick_list("⏪  Rewind: pick a rewind point",
                           "Newest first. A 🧩 feature point puts back only that feature's files; a 📦 whole-project point puts the whole project back "
                           "(newer files are moved aside, never deleted). Num + on the REWIND? popup confirms.",
                           [(x, (os.path.basename(x.get("root", "")), ("🧩 " if x.get("kind") == "feature" else "📦 ") + x.get("name", ""),
                                 x.get("count", ""), x.get("time", ""))) for x in rows],
                           ok_text="⏪  Rewind to This",
                           cols=(("proj", "PROJECT", 150), ("name", "REWIND POINT", 360), ("files", "FILES", 60), ("info", "SAVED", 150)))
        if x:
            lo.ask("rewind", [x["root"]], "You", "Rewind feature" if x.get("kind") == "feature" else "Rewind", wait=0, seal=x["id"])

    def feature_dlg(self):
        """You seal one working feature: pick its files, name it, label it."""
        if self.need_pro("seal"):
            return
        root_dir = self.choose_project("Seal a Feature: which project is it in?")
        if not root_dir:
            return
        files = self.choose_files(root_dir, "Seal a Feature: pick its files", "Click the files that make this feature work (Ctrl / Shift for several).")
        if not files:
            return
        win = tk.Toplevel(self.root); win.title("Seal a Feature"); win.configure(bg=BG_APP); sized(win, 560, 470)
        tk.Label(win, text="🧩  Seal a Feature", bg=BG_APP, fg=FG, font=("Segoe UI Semibold", 15)).pack(anchor="w", padx=18, pady=(14, 2))
        tk.Label(win, text=f"{len(files)} file(s) in {os.path.basename(root_dir)}", bg=BG_APP, fg=DIM, font=("Segoe UI", 9)).pack(anchor="w", padx=18)
        form = tk.Frame(win, bg=BG_APP); form.pack(fill="x", padx=18, pady=8)
        vals = {}
        def row(r, label, widget):
            tk.Label(form, text=label, bg=BG_APP, fg=MUTED, font=("Segoe UI Semibold", 9)).grid(row=r, column=0, sticky="w", pady=4, padx=(0, 10))
            widget.grid(row=r, column=1, sticky="we", pady=4)
        form.columnconfigure(1, weight=1)
        for r, (k, label) in enumerate((("name", "Feature name"), ("about", "What it does"), ("check", "Check that proves it works"))):
            vals[k] = tk.StringVar()
            row(r, label, tk.Entry(form, textvariable=vals[k], bg=BG_INPUT, fg=FG, insertbackground=FG, relief="flat", font=("Segoe UI", 10)))
        defaults = {"importance": "high", "role": "core", "power": "medium", "proof": "tested live"}
        for r, (k, label) in enumerate((("importance", "Importance"), ("role", "Role"), ("power", "Power (damage if it breaks)"), ("proof", "Proof")), start=3):
            vals[k] = tk.StringVar(value=defaults[k])
            row(r, label, ttk.Combobox(form, textvariable=vals[k], values=list(lo.FEATURE_LABELS[k]), state="readonly"))
        lock_v = tk.BooleanVar(value=False)
        tk.Checkbutton(win, text="Also lock these files", variable=lock_v, bg=BG_APP, fg=FG, selectcolor=BG_INPUT,
                       activebackground=BG_APP, activeforeground=FG).pack(anchor="w", padx=18)
        msg = tk.Label(win, text="", bg=BG_APP, fg=DIM, font=("Segoe UI", 9), wraplength=520, justify="left"); msg.pack(anchor="w", padx=18)
        def go():
            if not vals["name"].get().strip():
                msg.config(text="Give the feature a name first.", fg=RED); return
            ft = {k: v.get() for k, v in vals.items()}; ft["files"] = list(files); ft["built_by"] = "You"
            m, problems = lo.seal_features(root_dir, [ft], "You", lock_v.get())
            msg.config(text=m + ("\n" + "; ".join(problems) if problems else ""), fg=GRN if "popup" in m else RED)
            if "popup" in m:
                win.after(1800, win.destroy)
        PillButton(win, text="Seal it", command=go, bg=GRN, hover=GRN_H, parent_bg=BG_APP).pack(anchor="w", padx=18, pady=10)

    def tests_by_project(self):
        """{project folder: "6 tested, 1 failed"} for the projects Lockout knows that have tests written down or checks it can run."""
        import lockout_tests
        out, seen = {}, set()
        for r in [x.get("root", "") for x in self._seal_rows] + list(self.known_projects()):
            if r and lo.norm(r) not in seen:
                seen.add(lo.norm(r))
                s = lockout_tests.summary(r)
                if s:
                    out[r] = s
        return out

    def see_tests(self):
        import lockout_tests
        sel = self.seal_tree.selection()
        r = (self._seal_iid.get(sel[0]) or {}).get("root") if sel else None
        r = r or self.choose_project("🧪  See the tests", "Pick a project to see what was tested in it, and how.")
        if r:
            return lockout_tests.Window(self, r, sized, style_window)

    def rewind_selected(self):
        if self.need_pro("seal"):
            return
        sel = self.seal_tree.selection()
        x = self._seal_iid.get(sel[0]) if sel else None
        if not x:
            self.rewind(); return
        if x.get("project"):   # a project row: show that project's rewind points to pick from
            seals = [y for y in (lo.state().get("seals") or {}).values() if lo.norm(y.get("root", "")) == lo.norm(x["root"])]
            rows = sorted(seals, key=lambda y: y.get("id", ""), reverse=True)
            x = self.pick_list(f"⏪  Rewind {os.path.basename(x['root'])}: pick a rewind point", "Newest first.",
                               [(y, (("🧩 " if y.get("kind") == "feature" else "📦 ") + y.get("name", ""), y.get("time", ""))) for y in rows],
                               ok_text="⏪  Rewind to This", cols=(("name", "REWIND POINT", 480), ("info", "SAVED", 180)))
            if not x:
                return
        lo.ask("rewind", [x["root"]], "You", "Rewind feature" if x.get("kind") == "feature" else "Rewind", wait=0, seal=x["id"])

    def gate(self):
        if self.need_pro("golive"):
            return
        d = self.choose_project("Go-Live Gate: which Git project?", need_git=True)
        if d:
            messagebox.showinfo("AI Code Lockout", lo.gate_repo(d))

    def nolock(self):
        win = tk.Toplevel(self.root); win.title("Don't-Lock List"); win.configure(bg=BG_APP); sized(win, 680, 400)
        style_window(win, border_hex=BORDER, caption_hex=BG_SIDE)
        tk.Label(win, bg=BG_APP, fg=DIM, justify="left", anchor="w", font=("Segoe UI", 9),
                 text="AIs will never offer these files or folders for locking (one path per line).\nYou can also tell any AI: \"don't lock <file>\".").pack(fill="x", padx=16, pady=(14, 8))
        t = tk.Text(win, bg=BG_INPUT, fg=FG, insertbackground=FG, relief="flat", highlightbackground=BORDER, highlightthickness=1,
                    font=("Consolas", 9), padx=10, pady=8)
        t.pack(fill="both", expand=True, padx=16)
        t.insert("1.0", "\n".join(lo.nolock_list()))
        def save():
            lines = [l.strip() for l in t.get("1.0", "end").splitlines() if l.strip()]
            had, want = {lo.norm(x) for x in lo.nolock_list()}, {lo.norm(x) for x in lines}
            ok = True
            if want - had:
                ok = lo.set_nolock(sorted(want - had), True, "You")
            if had - want:
                ok = lo.set_nolock(sorted(had - want), False, "You") and ok
            win.destroy()
            if not ok:
                messagebox.showwarning("AI Code Lockout", "Protection isn't answering, so the list may not be saved. Turn protection on and try again.")
        bar = tk.Frame(win, bg=BG_APP, pady=12); bar.pack()
        PillButton(bar, text="Save List", command=save, bg=GRN, hover=GRN_H, parent_bg=BG_APP, pad_x=20).pack()

    def compare(self):
        caught = lo.PUBLIC / "caught"
        found = sorted((p for p in caught.rglob("*") if p.is_file()), key=lambda p: p.stat().st_mtime, reverse=True) if caught.exists() else []
        if not found:
            messagebox.showinfo("AI Code Lockout", "Nothing caught yet. When an AI's blocked edit or a rewind's moved-aside file is saved, it shows up here.")
            return
        f = self.pick_list("🔍  Caught edits & moved-aside files",
                           "Everything the guard caught (an AI's blocked edit) or a Rewind replaced or moved aside, newest first. Pick one to see it.",
                           [(str(p), (p.name.split("_", 1)[-1] if p.parent == caught else p.name,
                                      "Kept by a Rewind" if p.parent != caught else "Blocked AI edit",
                                      time.strftime("%b %d %I:%M %p", time.localtime(p.stat().st_mtime)))) for p in found],
                           ok_text="Show It", cols=(("name", "FILE", 330), ("kind", "WHAT", 170), ("info", "WHEN", 150)))
        if not f:
            return
        name = Path(f).name.split("_", 1)[-1] if Path(f).parent == caught else Path(f).name
        match = [e["path"] for e in lo.locks().values() if Path(e["path"]).name == name]
        if len(match) > 1:
            target = self.pick_list(f"Which locked file is '{name}'?", "More than one locked file has this name.",
                                    [(m, (Path(m).name, str(Path(m).parent))) for m in match], ok_text="Compare")
        else:
            target = match[0] if match else None
        if not target:   # nothing locked to compare against: just show what was caught
            self.show_text(f"Caught: {name}", Path(f).read_text(encoding="utf-8", errors="replace"))
            return
        a = Path(target).read_text(encoding="utf-8", errors="replace").splitlines()
        b = Path(f).read_text(encoding="utf-8", errors="replace").splitlines()
        win = tk.Toplevel(self.root); win.title(f"Locked vs Caught: {name}"); sized(win, 980, 640); win.configure(bg=BG_APP)
        style_window(win, border_hex=BORDER, caption_hex=BG_SIDE)
        tk.Label(win, bg=BG_APP, fg=DIM, font=("Segoe UI", 9),
                 text="Red (−) = your protected file   ·   Green (+) = what the AI tried to write").pack(fill="x", padx=16, pady=10)
        t = tk.Text(win, bg=BG_INPUT, fg=FG, relief="flat", font=("Consolas", 10), padx=12, pady=10)
        t.pack(fill="both", expand=True, padx=16, pady=(0, 16))
        t.tag_config("add", foreground="#34d399"); t.tag_config("del", foreground="#f87171"); t.tag_config("hdr", foreground=MUTED)
        for line in difflib.unified_diff(a, b, "locked", "caught", lineterm="", n=3):
            t.insert("end", line + "\n", "add" if line.startswith("+") else "del" if line.startswith("-") else "hdr" if line.startswith("@") else "")
        if not t.get("1.0", "end").strip():
            t.insert("end", "They are identical.")

    def report(self):
        import hashlib, datetime as dt
        st = lo.state()
        try:
            log_lines = (lo.PUBLIC / "log.txt").read_text(encoding="utf-8-sig").splitlines()
        except Exception:
            log_lines = []
        since = (dt.datetime.now() - dt.timedelta(days=7)).strftime("%Y-%m-%d")
        week = [l for l in log_lines if l[:10] >= since]
        rows, bad = [], 0
        for e in (st.get("locks") or {}).values():
            try:
                same = hashlib.sha256(Path(e["path"]).read_bytes()).hexdigest() == e.get("sha256")
            except Exception:
                same = False
            bad += not same
            rows.append(f"{'✔' if same else '✖'}  {e['path']}   (locked {e.get('locked_at', '')} by {e.get('by', '')})")
        n = lambda w: sum(1 for l in week if w in l)
        saved_hdr = ""
        if lockout_stats:
            try:
                sm = lockout_stats.summary()
                saved_hdr = f"\nEstimated Human Time Saved: {sm['all_time_text']} all-time ({sm['week_text']} this week · {sm['today_text']} today)"
            except Exception:
                pass
        txt = (f"This week in AI Code Lockout · {dt.datetime.now():%A %B %d, %Y %I:%M %p} · last 7 days\n\n"
               + ("Every locked file matches its saved copy." if not bad else f"{bad} locked file(s) differ from their saved copy (Lockout should put them back within a second).")
               + saved_hdr
               + f"\n\n{len(rows)} locked file(s) · {n('CAUGHT')} change(s) stopped and put back · {n('TAMPER')} protection warning(s) · {n('UNLOCKED')} temporary unlock(s) · "
               f"{n('SEALED')} saved copy/copies · {n('REWOUND')} rewind(s)\n\nLOCKED FILES\n" + ("\n".join(rows) or "None yet")
               + "\n\nWHAT LOCKOUT DID THIS WEEK (newest first)\n" + ("\n".join(reversed(week)) or "Nothing. Quiet week."))
        self.show_text("Proof Report", txt)

    def show_text(self, title, txt):
        """Show text in a window inside the app (instead of opening another program)."""
        win = tk.Toplevel(self.root); win.title(title); sized(win, 980, 640); win.configure(bg=BG_APP)
        try:
            style_window(win, border_hex=BORDER, caption_hex=BG_SIDE)
        except Exception:
            pass
        t = tk.Text(win, bg=BG_INPUT, fg=FG, relief="flat", font=("Consolas", 10), padx=12, pady=10, wrap="word")
        t.pack(fill="both", expand=True, padx=16, pady=16)
        t.insert("1.0", txt); t.config(state="disabled")

    def alerts(self):
        st = lo.state()
        if st.get("alerts_on"):
            if messagebox.askyesno("Phone Alerts", "Phone alerts are currently ON.\nTurn them OFF? (Press Num + on the confirmation popup.)"):
                lo.ask("alerts", [], "You", "Turn phone alerts off", wait=0, topic="")
            return
        if self.need_pro("alerts"):
            return
        topic = "aicl-" + secrets.token_hex(8)
        if messagebox.askyesno("Phone Alerts",
                               "Get a phone push alert when an edit is blocked or a watched file changes?\n\n"
                               "1. Install the free 'ntfy' app on your phone.\n"
                               "2. Subscribe to this private topic (copied to your clipboard):\n\n"
                               f"     {topic}\n\n"
                               "Only the file name is sent. Press Num + on the blue popup to confirm."):
            self.root.clipboard_clear(); self.root.clipboard_append(topic)
            lo.ask("alerts", [], "You", "Turn phone alerts on", wait=0, topic=topic)

    def referee(self):
        if self.need_pro("referee"):
            return
        if not lo.installed():
            messagebox.showinfo("AI Code Lockout", "Install protection first."); return
        if FROZEN:
            ctypes.windll.shell32.ShellExecuteW(None, "runas", str(lo.ROOT / "app" / "AICodeLockout.exe"), "referee-setup", None, 1); return
        prog = str(lo.ROOT / "app" / "lockout_referee.py")
        pyw = sys.executable.replace("python.exe", "pythonw.exe")
        if lo.test_mode():
            subprocess.Popen([pyw, os.path.join(HERE, "pro", "lockout_referee.py"), "--setup"])
        else:
            ctypes.windll.shell32.ShellExecuteW(None, "runas", pyw, f'-I "{prog}" --setup', None, 1)

    def focus_settings(self):
        import ctypes.wintypes as wt
        u = ctypes.windll.user32; k = ctypes.windll.kernel32
        def exe(pid):
            h = k.OpenProcess(0x1000, False, pid)
            if not h: return ""
            b = ctypes.create_unicode_buffer(520); n = wt.DWORD(520)
            ok_ = k.QueryFullProcessImageNameW(h, 0, b, ctypes.byref(n)); k.CloseHandle(h)
            return os.path.basename(b.value).lower() if ok_ else ""
        tops = {}
        def cb(h, _):
            if u.IsWindowVisible(h) and (u.GetWindowLongW(h, -20) & 0x8) and not (u.GetWindowLongW(h, -20) & 0x20):
                pid = wt.DWORD(); u.GetWindowThreadProcessId(h, ctypes.byref(pid))
                n = u.GetWindowTextLengthW(h); buf = ctypes.create_unicode_buffer(n + 1); u.GetWindowTextW(h, buf, n + 1)
                e = exe(pid.value)
                if e and e not in ("explorer.exe", "pythonw.exe", "python.exe"):
                    tops.setdefault(e, buf.value)
            return True
        u.EnumWindows(ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HWND, wt.LPARAM)(cb), 0)
        cfg = load_cfg(); ignore = set(cfg.get("focus_ignore", []))
        for e in ignore:
            tops.setdefault(e, "(not open right now)")
        win = tk.Toplevel(self.root); win.title("Focus Layers"); win.configure(bg=BG_APP); sized(win, 620, 420)
        style_window(win, border_hex=BORDER, caption_hex=BG_SIDE)
        tk.Label(win, bg=BG_APP, fg=FG, justify="left", anchor="w", wraplength=580, font=("Segoe UI", 9),
                 text="Popups take keyboard focus only when their AI window is in front and nothing covers them.\n\n"
                      "Tick always-on-top overlays (such as FPS or screen counters) that should NOT count as covering:").pack(fill="x", padx=16, pady=14)
        vars_ = {}
        box = tk.Frame(win, bg=BG_CARD, highlightbackground=BORDER, highlightthickness=1, padx=12, pady=10)
        box.pack(fill="both", expand=True, padx=16)
        if not tops:
            tk.Label(box, text="No always-on-top programs are open right now.", bg=BG_CARD, fg=DIM, font=("Segoe UI", 9)).pack(anchor="w")
        for e, title in sorted(tops.items()):
            v = tk.BooleanVar(value=e in ignore); vars_[e] = v
            tk.Checkbutton(box, text=f"{e}   —   {title[:55]}", variable=v, bg=BG_CARD, fg=FG, selectcolor=SLATE,
                           activebackground=BG_CARD, activeforeground=FG, anchor="w", font=("Segoe UI", 9)).pack(fill="x", pady=2)
        def save():
            c = load_cfg(); c["focus_ignore"] = sorted(e for e, v in vars_.items() if v.get()); save_cfg(c); win.destroy()
        bar = tk.Frame(win, bg=BG_APP, pady=12); bar.pack()
        PillButton(bar, text="Save Focus Settings", command=save, bg=GRN, hover=GRN_H, parent_bg=BG_APP, pad_x=18).pack()

    def start_guard(self, _e=None):
        if lo.guard_on() or not lo.installed():
            return
        commands = ("$ErrorActionPreference = 'Stop'; "
                    "$names = 'AI Code Lockout Guard', 'AI Code Lockout Approver'; "
                    "foreach ($name in $names) { "
                    "$task = Get-ScheduledTask -TaskName $name; "
                    "if ($task.State -eq 'Disabled') { Enable-ScheduledTask -InputObject $task | Out-Null }; "
                    "Start-ScheduledTask -TaskName $name }")
        ctypes.windll.shell32.ShellExecuteW(
            None, "runas", lo.windows_tool("powershell"), f'-NoProfile -WindowStyle Hidden -Command "{commands}"', None, 0,
        )

    def uninstall(self):
        if messagebox.askyesno("Remove Lockout",
                               "Removing Lockout will unlock the files it protects on this PC and stop background watching.\n\nRemove Lockout now?"):
            elevate(str(lo.ROOT / "app" / "uninstall.ps1"))


def main():
    os.chdir(HERE)
    enable_dpi()
    start_page = "overview"
    if "--page" in sys.argv:
        i = sys.argv.index("--page")
        if i + 1 < len(sys.argv):
            start_page = sys.argv[i + 1]
    monitor = "--live-monitor" in sys.argv
    mutex = None
    # A single dashboard per user session. Tray/shortcut clicks reopen the resident window.
    if FROZEN and os.name == "nt" and not lo.test_mode():
        import hashlib, json
        from ctypes import wintypes as wt
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.CreateMutexW.argtypes = [ctypes.c_void_p, wt.BOOL, wt.LPCWSTR]; kernel.CreateMutexW.restype = wt.HANDLE
        kernel.CloseHandle.argtypes = [wt.HANDLE]
        name = "Local\\AICLDashboard-" + hashlib.sha256(str(lo.ROOT).encode()).hexdigest()[:16]
        mutex = kernel.CreateMutexW(None, False, name)
        if mutex and ctypes.get_last_error() == 183:
            if not monitor:
                try:
                    lo.SETTINGS.mkdir(parents=True, exist_ok=True)
                    dest = lo.SETTINGS / "dashboard_open.json"
                    tmp = lo.SETTINGS / ("dashboard_open_" + secrets.token_hex(6) + ".tmp")
                    tmp.write_text(json.dumps({"page": start_page, "t": time.time()}), encoding="utf-8")
                    os.replace(tmp, dest)
                except OSError: pass
            kernel.CloseHandle(mutex); return
    root = tk.Tk()
    if monitor: root.withdraw()
    __import__('lockout_ui').brand(root)
    App(root, start_page=start_page)
    if FROZEN and lo.installed(): root.protocol("WM_DELETE_WINDOW", root.withdraw)
    try: root.mainloop()
    finally:
        if mutex: kernel.CloseHandle(mutex)


if __name__ == "__main__":
    main()
