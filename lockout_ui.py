"""Shared High-DPI, Windows 11 DWM styling, focus helpers, and modern rounded pill widgets."""
import ctypes, ctypes.wintypes as wt, json, os, tkinter as tk
from tkinter import font as tkfont, ttk

CFG_DIR = os.path.join(os.environ.get("APPDATA", "."), "AI-Code-Lockout")
CFG = os.path.join(CFG_DIR, "pad.json")
u32 = ctypes.windll.user32

# Studio dark palette
BG_APP = "#0e1117"
BG_SIDE = "#11161f"
BG_CARD = "#121823"
BG_INPUT = "#101620"
BORDER = "#273244"
FG = "#edf2fb"
DIM = "#a7b5cb"
MUTED = "#8f9fb7"

GRN, GRN_H = "#10b981", "#059669"
BLU, BLU_H = "#2861c5", "#3472d9"
VIO, VIO_H = "#8b5cf6", "#7c3aed"
AMB, AMB_H = "#f59e0b", "#d97706"
RED, RED_H = "#ef4444", "#dc2626"
SLATE, SLATE_H = "#1a2333", "#25344c"


def enable_dpi():
    """Turn on crisp Per-Monitor High-DPI rendering before Tk starts."""
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            u32.SetProcessDPIAware()
        except Exception:
            pass


def _colorref(hex_color):
    h = hex_color.lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return wt.DWORD(r | (g << 8) | (b << 16))


def style_window(win, border_hex=BORDER, caption_hex=BG_SIDE, small_round=False):
    """Apply Windows 11 dark titlebar, rounded corners, and 1px accent border."""
    try:
        win.update_idletasks()
        hwnd = int(win.wm_frame(), 16) if not win.overrideredirect() else u32.GetParent(win.winfo_id()) or win.winfo_id()
        dwm = ctypes.windll.dwmapi
        dark = ctypes.c_int(1)
        dwm.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(dark), ctypes.sizeof(dark))  # DWMWA_USE_IMMERSIVE_DARK_MODE
        corner = ctypes.c_int(3 if small_round else 2)  # 2 = ROUND, 3 = ROUNDSMALL
        dwm.DwmSetWindowAttribute(hwnd, 33, ctypes.byref(corner), ctypes.sizeof(corner))
        if border_hex:
            bc = _colorref(border_hex)
            dwm.DwmSetWindowAttribute(hwnd, 34, ctypes.byref(bc), ctypes.sizeof(bc))
        if caption_hex and not win.overrideredirect():
            cc = _colorref(caption_hex)
            dwm.DwmSetWindowAttribute(hwnd, 35, ctypes.byref(cc), ctypes.sizeof(cc))
    except Exception:
        pass


def load_cfg():
    try:
        with open(CFG, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_cfg(c):
    os.makedirs(CFG_DIR, exist_ok=True)
    with open(CFG, "w", encoding="utf-8") as f:
        json.dump(c, f, indent=1)


def force_foreground(hwnd):
    """Take keyboard focus cleanly when switching to a popup or window."""
    if not hwnd or not u32.IsWindow(hwnd) or u32.GetForegroundWindow() == hwnd:
        return
    # SetForegroundWindow respects Windows' user-activation policy. Do not
    # attach input queues or synthesize Alt; that can wedge Tk's native loop.
    u32.SetForegroundWindow(hwnd)


def crosses(p0, p1, r):
    """Did the mouse path from p0 to p1 touch rectangle r?"""
    (x0, y0), (x1, y1) = p0, p1
    L, T, R, B = r
    steps = max(1, int(max(abs(x1 - x0), abs(y1 - y0)) / 6))
    for i in range(steps + 1):
        x = x0 + (x1 - x0) * i / steps
        y = y0 + (y1 - y0) * i / steps
        if L <= x <= R and T <= y <= B:
            return True
    return False


class PillButton(tk.Canvas):
    """Modern flat rounded pill button with hover state and crisp typography."""
    def __init__(self, parent, text="", command=None, bg=SLATE, hover=SLATE_H, fg=FG,
                 parent_bg=None, font=("Segoe UI Semibold", 9), pad_x=14, height=32, radius=8):
        pbg = parent_bg or parent.cget("bg")
        super().__init__(parent, bg=pbg, highlightthickness=0, bd=0, cursor="hand2", height=height)
        self._text = text
        self._cmd = command
        self._bg, self._hover, self._fg = bg, hover, fg
        self._cur_bg = bg
        self._font = font
        self._pad_x = pad_x
        self._h = height
        self._r = radius
        self._measure()
        self.bind("<Configure>", lambda e: self._draw())
        self.bind("<Enter>", lambda e: self._set_bg(self._hover))
        self.bind("<Leave>", lambda e: self._set_bg(self._bg))
        self.bind("<ButtonRelease-1>", self._click)

    def _measure(self):
        tmp = tk.Label(self, text=self._text, font=self._font)
        w = tmp.winfo_reqwidth() + self._pad_x * 2
        tmp.destroy()
        self.configure(width=max(w, 48), height=self._h)

    def set_text(self, text):
        self._text = text
        self._measure()
        self._draw()

    def _set_bg(self, c):
        self._cur_bg = c
        self._draw()

    def _click(self, e):
        if 0 <= e.x <= self.winfo_width() and 0 <= e.y <= self.winfo_height() and self._cmd:
            self._cmd()

    def _draw(self):
        self.delete("all")
        w = max(self.winfo_width(), self.winfo_reqwidth())
        h = max(self.winfo_height(), self._h)
        r = min(self._r, h // 2, w // 2)
        c = self._cur_bg
        pts = [
            r, 1, w - r, 1, w - 1, 1, w - 1, r,
            w - 1, h - r, w - 1, h - 1, w - r, h - 1,
            r, h - 1, 1, h - 1, 1, h - r, 1, r, 1, 1
        ]
        self.create_polygon(pts, smooth=True, fill=c, outline=c)
        self.create_text(w / 2, h / 2, text=self._text, fill=self._fg, font=self._font)


# ---- our own name + icon in the taskbar (not Python's) ----
APP_ID = "VJKProductions.AICodeLockout"
ICON = os.path.join(getattr(__import__("sys"), "_MEIPASS", os.path.dirname(os.path.abspath(__file__))), "lockout_icon.ico")


def brand(root):
    """Call right after tk.Tk(): taskbar shows AI Code Lockout's lock icon, grouped as its own app."""
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
    except Exception:
        pass
    try:
        if os.path.exists(ICON):
            root.iconbitmap(default=ICON)   # default= also covers every popup window
    except Exception:
        pass


# ---------- the five colored counters ----------
# Windows' basic text drawing paints colored emoji circles in one flat text color (they all came out grey),
# so every circle here is its own piece of text with its own color.
TALLY = (("green", "Green", GRN), ("amber", "Amber", AMB), ("red", "Red", RED), ("blue", "Blue", "#3b82f6"), ("violet", "Violet", VIO))


class ColorTally(tk.Frame):
    """A row of five real colored circles with their counts. cget("text") gives the same thing as plain words."""
    def __init__(self, parent, title="", counts=None, names=True, bg=BG_CARD, fg=FG, font=("Segoe UI Semibold", 9), stacked=False, wrap=0):
        super().__init__(parent, bg=bg)
        self.names = names
        self.title_lbl = tk.Label(self, text=title, bg=bg, fg=fg, font=font, anchor="w", justify="left", **({"wraplength": wrap} if wrap else {}))
        row = tk.Frame(self, bg=bg)
        if stacked:
            self.title_lbl.pack(side="top", anchor="w"); row.pack(side="top", anchor="w")
        else:
            self.title_lbl.pack(side="left"); row.pack(side="left", padx=(8, 0))
        self.dots, self.nums = {}, {}
        for key, name, col in TALLY:
            d = tk.Label(row, text="\u25cf", bg=bg, fg=col, font=(font[0], font[1] + 2), padx=0, pady=0); d.pack(side="left")
            n = tk.Label(row, bg=bg, fg=fg, font=font, padx=0, pady=0); n.pack(side="left", padx=(3, 12 if names else 9))
            self.dots[key], self.nums[key] = d, n
        self.show(title, counts or {})

    def show(self, title, counts):
        self.title_lbl.config(text=title)
        for key, name, _ in TALLY:
            self.nums[key].config(text=f"{name} {int(counts.get(key) or 0)}" if self.names else str(int(counts.get(key) or 0)))
        self.plain = title + "  " + "  ".join(f"{name} {int(counts.get(key) or 0)}" for key, name, _ in TALLY)

    def cget(self, key):
        return self.plain if key == "text" else super().cget(key)


def dot_image(master, color, bg=BG_CARD, size=12):
    """A small smooth colored circle for table headings (tables can't color part of their text)."""
    rgb = lambda c: [int(c.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4)]
    f, b, r = rgb(color), rgb(bg), size / 2
    img = tk.PhotoImage(master=master, width=size + 4, height=size)
    for y in range(size):
        for x in range(size):
            cover = sum((x + (i + .5) / 4 - r) ** 2 + (y + (j + .5) / 4 - r) ** 2 <= (r - 1) ** 2 for i in range(4) for j in range(4)) / 16
            if cover:
                img.put("#%02x%02x%02x" % tuple(round(f[k] * cover + b[k] * (1 - cover)) for k in range(3)), (x, y))
    return img


class Table(ttk.Treeview):
    """A table whose headings are never cut off, on any screen scaling. Columns also grow to fit what's in them (up to CAP). When the
    window is too narrow for that, the table scrolls sideways, and pointing at a shortened cell shows all of it."""
    CAP = 260

    def __init__(self, *a, **k):
        self._fit_job, self._base, self._tip, self._tip_for = None, {}, None, None
        self._reading = False
        super().__init__(*a, **k)
        self._hs = ttk.Scrollbar(self, orient="horizontal", command=self.xview)
        super().configure(xscrollcommand=self._side)
        self.bind("<Configure>", lambda e: self.fit_soon(), add="+")
        self.bind("<Motion>", self._point, add="+")
        self.bind("<Leave>", lambda e: self._untip(), add="+")

    def configure(self, cnf=None, **k):
        k.pop("xscrollcommand", None)                        # it brings its own
        return super().configure(cnf, **k) if cnf is not None or k else super().configure()
    config = configure

    def _side(self, lo, hi):
        self._hs.set(lo, hi)
        if float(lo) <= 0 and float(hi) >= 1:
            self._hs.place_forget()
        else:
            self._hs.place(relx=0, rely=1, anchor="sw", relwidth=1)

    def insert(self, *a, **k):
        r = super().insert(*a, **k); self.fit_soon(); return r

    def set(self, item, column=None, value=None):
        r = super().set(item, column, value)
        if value is not None:
            self.fit_soon()
        return r

    def item(self, item, option=None, **k):
        r = super().item(item, option, **k)
        if k and not self._reading:
            self.fit_soon()
        return r

    def column(self, column, option=None, **k):
        if not self._reading and "width" in k and column not in self._base:
            self._base[column] = int(k["width"])
        return super().column(column, option, **k)

    def fit_soon(self):
        if self._fit_job is None:
            try:
                self._fit_job = self.after_idle(self.fit)
            except tk.TclError:
                pass

    def fonts(self):
        st, name = ttk.Style(self), str(self.cget("style") or "Treeview")
        get = lambda s, d: tkfont.Font(root=self, font=st.lookup(s, "font") or d)
        pad = st.lookup(name + ".Heading", "padding") or 0
        try:
            px = [self.winfo_pixels(x) for x in (pad if isinstance(pad, (tuple, list)) else str(pad).split())] or [0]
        except tk.TclError:
            px = [10]
        return get(name + ".Heading", "TkHeadingFont"), get(name, "TkDefaultFont"), 2 * px[0]

    def columns(self):
        show = str(self.cget("show"))
        c = self.cget("displaycolumns"); c = [c] if isinstance(c, str) else list(c)
        if [str(x) for x in c] == ["#all"]:
            c = list(self.cget("columns"))
        return (["#0"] if "tree" in show else []) + [str(x) for x in c]

    def heading_need(self, c, hf=None, pad=None):
        """How wide this column must be to show its whole title (and its colored circle)."""
        if hf is None:
            hf, _, pad = self.fonts()
        img = self.heading(c, "image"); img = img[0] if isinstance(img, (tuple, list)) and img else img
        return hf.measure(self.heading(c, "text")) + pad + (self.tk.getint(self.tk.call("image", "width", img)) + 10 if img else 0) + 10

    def fit(self):
        self._fit_job = None
        try:
            hf, bf, pad = self.fonts()
            heads, sc, rows, todo = "headings" in str(self.cget("show")), self.winfo_fpixels("1i") / 96.0, [], [("", 0)]
            while todo and len(rows) < 400:
                p, d = todo.pop(0)
                for i in self.get_children(p):
                    rows.append((i, d)); todo.append((i, d + 1))
            cols, names = self.columns(), [str(c) for c in self.cget("columns")]
            need = {c: self.heading_need(c, hf, pad) if heads else 0 for c in cols}
            self._reading = True
            for i, d in rows:
                it = super().item(i); vals = it["values"] or []
                for c in cols:
                    t = it["text"] if c == "#0" else vals[names.index(c)] if names.index(c) < len(vals) else ""
                    w = bf.measure(str(t).split("\n")[0]) + 16 + (int(24 * sc) * (d + 1) if c == "#0" else 0)
                    need[c] = max(need[c], min(w, int(self.CAP * sc)))
            for c in cols:
                super().column(c, minwidth=need[c])
            room = max(1, self.winfo_width() - 2)
            want = {c: max(need[c], min(self._base.get(c, 0), int(self._base.get(c, 0) * sc))) for c in cols}
            if sum(want.values()) > room > sum(need.values()):
                want = dict(need)
            spare, grow = room - sum(want.values()), [c for c in cols if int(super(Table, self).column(c, "stretch"))] or cols[-1:]
            for c in cols:
                super().column(c, width=want[c] + (max(0, spare) // len(grow) if c in grow else 0))
        except (tk.TclError, ValueError):
            pass
        finally:
            self._reading = False

    def cut(self, i, c):
        """The whole text of a cell when it doesn't fit in its column, otherwise ''."""
        c = self.columns()[int(c[1:]) - (0 if "tree" in str(self.cget("show")) else 1)] if c != "#0" else c
        t = super().item(i, "text") if c == "#0" else super().set(i, c)
        box = self.bbox(i, c)
        return str(t) if t and box and self.fonts()[1].measure(str(t)) + 8 > box[2] else ""

    def _point(self, e):
        i, c = self.identify_row(e.y), self.identify_column(e.x)
        if (i, c) == self._tip_for:
            return
        self._untip(); self._tip_for = (i, c)
        try:
            t = self.cut(i, c) if i and c else ""
        except (tk.TclError, IndexError, ValueError):
            t = ""
        if t:
            self._tip = w = tk.Toplevel(self); w.overrideredirect(True); w.attributes("-topmost", True)
            tk.Label(w, text=t, bg="#22304a", fg="#ffffff", padx=8, pady=5, justify="left", wraplength=700, font=("Segoe UI", 9)).pack()
            w.geometry(f"+{e.x_root + 14}+{e.y_root + 18}")

    def _untip(self):
        self._tip_for = None
        if self._tip:
            self._tip.destroy(); self._tip = None


def dot_headings(tree, widths):
    """Give a table its five colored-circle columns."""
    tree._dots = {}                                    # Tk forgets pictures nobody is holding
    for key, name, col in TALLY:
        tree._dots[key] = dot_image(tree, col)
        tree.heading(key, text=name.upper(), image=tree._dots[key], anchor="w"); tree.column(key, width=widths, minwidth=50, anchor="w")
