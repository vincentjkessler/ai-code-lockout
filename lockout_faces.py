"""The five popup shapes: what you see first. Shape and color say how careful to be, and the numbers say where to look.

  red stop sign     going online, or opening a whole file. "No" is the big button and "Yes" has to be held down.
  violet tall card  going back to an older copy: where you land, then what you leave behind.
  amber rectangle   an exact change: now and after, and a solid bar for anything you didn't ask for.
  blue square       saving a copy. It looks like a photo because it's a snapshot.
  green strip       locking finished work. Small, because it's the safe one.

Everything else (the whole change, every file, the exact command) is one click away under "See details".
Words never shrink to fit: the most important part is shown and the rest is in the details.
"""
import ctypes, ctypes.wintypes as wt, datetime as dt, difflib, hashlib, os, re, threading, time, tkinter as tk, tkinter.font as tkfont
import lockout as lo
import lockout_diff as diffs
from lockout_ui import PillButton

PANEL, DEEP, LINE, INK, SOFT, FAINT, DARK = "#121823", "#0b0f16", "#2a3649", "#f3f6fc", "#b4c1d6", "#8494ad", "#080b10"
COLOR = {"green": "#2fd08f", "amber": "#ffb020", "red": "#b3121d", "blue": "#1c58ae", "violet": "#b48bff"}
SIZE = {"red": (600, 600), "violet": (390, 560), "amber": (880, 430), "blue": (420, 420), "green": (690, 112)}
FACE_PADDING = {"red": (0, 0, 0), "violet": (88, 12, 18), "amber": (95, 12, 105), "blue": (18, 24, 12), "green": (12, 56, 10)}
GRAY, GRAY_H = "#243147", "#2f3f5b"
OCT = ((.293, 0), (.707, 0), (1, .293), (1, .707), (.707, 1), (.293, 1), (0, .707), (0, .293))
AUTOMATIC = re.compile(r"^\(automatic", re.I)


def shape_of(kind):
    return lo.series_for_kind(kind)


# ---------- what to say (plain functions, so they can be checked without a window) ----------
def few(paths, n=2):
    names = [os.path.basename(str(p)) for p in paths or []]
    return ", ".join(names[:n]) + (f" and {len(names) - n} more" if len(names) > n else "")


def reason(req, who=""):
    why = re.sub(r"\s+", " ", str(req.get("why") or "")).strip()
    return "" if not why or AUTOMATIC.match(why) else why


def _first(path, rx):
    try:
        with open(path, encoding="utf-8-sig", errors="replace") as f:
            m = re.search(rx, f.read(20000), re.M)
        return m.group(1).strip() if m else ""
    except OSError:
        return ""


def goes_to(req):
    """Where a publish ends up, as far as the project's own files say. "" when nothing says so."""
    cmd, here = str(req.get("command") or ""), str(req.get("cwd") or "")
    root = lo.project_of_path(here)[0] if here else ""
    dirs = [d for d in (here, root) if d and d != "_global"]
    look = lambda rel, rx: next((v for d in dirs for v in [_first(os.path.join(d, rel), rx)] if v), "")
    low = cmd.lower()
    if "vercel" in low:
        n = look(os.path.join(".vercel", "project.json"), r'"projectName"\s*:\s*"([^"]+)"') or look("vercel.json", r'"name"\s*:\s*"([^"]+)"')
        return f"{n}, on Vercel" if n else "Vercel"
    if "wrangler" in low:
        n = look("wrangler.toml", r'^\s*name\s*=\s*"([^"]+)"') or look("wrangler.jsonc", r'"name"\s*:\s*"([^"]+)"') or look("wrangler.json", r'"name"\s*:\s*"([^"]+)"')
        return f"{n}, on Cloudflare" if n else "Cloudflare"
    if "netlify" in low:
        return "Netlify"
    if "firebase" in low:
        n = look(".firebaserc", r'"default"\s*:\s*"([^"]+)"')
        return f"{n}, on Firebase" if n else "Firebase"
    if re.search(r"\b(npm|pnpm|yarn)\s+publish", low):
        n = look("package.json", r'"name"\s*:\s*"([^"]+)"')
        return f"npm, as {n}. Anyone can download it" if n else "npm. Anyone can download it"
    if re.search(r"\bgit\b.*\bpush\b|\bgh\b", low):
        u = re.sub(r"^.*@|\.git$", "", look(os.path.join(".git", "config"), r"^\s*url\s*=\s*(\S+)"))   # never shows a password inside the address
        return re.sub(r"^https?://", "", u).replace("github.com:", "github.com/") or "GitHub"
    for word, name in (("heroku", "Heroku"), ("fly ", "Fly.io")):
        if word in low:
            return name
    return ""


def red_lines(req, who):
    """(1 what would happen, 2 the detail, 3 the question)"""
    ask = "Did you ask for this just now?"
    if req.get("kind") == "ask_unlock":
        paths = req.get("paths") or []
        one = f"While it's open, any AI on this PC can change {few(paths, 1) if len(paths) == 1 else f'these {len(paths)} files'}, not only {who}"
        why = reason(req, who)
        two = (f"{few(paths, 3)}. " if len(paths) > 1 else "") + (f"{who} says: {why}" if why else f"{who} didn't say why.")
        return one, two, ask
    what = re.split(r"\n|(?<=[.!])\s", str(req.get("why") or "").strip())[0]
    what = re.sub(r"\s*\((?:on|through|a)\b[^)]*\)", "", what).rstrip(".")
    what = re.sub(r"^This would ", "This will ", what) or "This would put something online"
    to = goes_to(req)
    leaks = [x for x in req.get("leaks") or [] if isinstance(x, dict)]
    if leaks:
        x, sure = leaks[0], sum(1 for v in leaks if v.get("sure"))
        if len(leaks) > 1:                                             # every name, always: the one left out could be the one that matters
            one = f"{len(leaks)} private keys {'would' if sure == len(leaks) else 'may'} go online"
            two = "; ".join(f"{v.get('name')} in {v.get('file')}" + (" (customers can open it)" if v.get("open") else "") for v in leaks) + "."
        else:
            one = f"Your private key {x.get('name')} would go online" if sure else "A private key may go online"
            two = ("" if sure else f"It looks like {x.get('name')}. ") + f"It's in {x.get('file')}" + (", which customers can open." if x.get("open") else ".")
        two += f" Goes to: {to}." if to else ""
        return one, two, f"Say No, even if you asked. Then have {'it' if len(leaks) == 1 else 'them'} taken out"
    return what, f"Goes to: {to}" if to else f"{who} didn't say where it goes", ask


def clock(d):
    return d.strftime("%I:%M %p").lstrip("0")


def day(d, now=None):
    n = ((now or dt.datetime.now()).date() - d.date()).days
    return "Today" if n == 0 else "Yesterday" if n == 1 else d.strftime("%A") if 1 < n < 7 else d.strftime("%B ") + str(d.day)


def saved_at(req):
    try:
        return dt.datetime.strptime(str(req.get("time"))[:19], "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return None


SKIP = {".git", "node_modules", "__pycache__", "dist", "build", ".venv", "venv", ".next", "_internal", "target", ".turbo", ".cache"}


def what_is_lost(req, budget=8.0):
    """-> {"changed": [names], "newer": number or None}. Compares the saved copy with the files as they are now."""
    root, end = (req.get("paths") or [""])[0], time.time() + budget
    sid = re.sub(r"[^\w-]", "", str(req.get("seal") or ""))
    saved = lo.read(lo.ROOT / "secret" / "seals" / f"{sid}.json", None)
    if not root or not isinstance(saved, dict):
        return None
    have, changed, newer = set(), [], 0
    for rel, sha in saved.items():
        f = os.path.join(root, rel); have.add(lo.norm(f))
        try:
            if os.path.exists(f):
                with open(f, "rb") as fh:
                    if hashlib.sha256(fh.read()).hexdigest().lower() != str(sha).lower():
                        changed.append(rel)
        except OSError:
            pass
        if time.time() > end:
            return {"changed": changed, "newer": None, "part": True}
    feature = "-f" in sid
    if not feature:
        for d, dirs, fs in os.walk(root):
            dirs[:] = [x for x in dirs if x not in SKIP]
            newer += sum(1 for f in fs if lo.norm(os.path.join(d, f)) not in have)
            if time.time() > end:
                return {"changed": changed, "newer": None}
    return {"changed": changed, "newer": newer, "feature": feature}


TOPICS = {  # (words in the code, words in what the person asked, what to call it)
    "tax": (r"tax|\bvat\b", r"tax|vat", "tax"),
    "price": (r"price|\btotal|discount|refund|coupon|shipping|\bfee\b", r"pric|total|discount|refund|coupon|shipping|fee|cost|cheap|money|pay|checkout|sale|\$|%", "prices"),
    "sign-in": (r"password|log_?in|sign_?in|\bauth|permission|is_?admin|two_?factor", r"password|log|sign|auth|permission|admin|account|user|secur", "sign-in"),
}


def value_change(old, new):
    """"tax_rate goes from 0.0825 to 0" for one line that only got a new value, or ""."""
    rx = re.compile(r"""^\W*(?:(?:const|let|var|export|final|static)\s+)*["']?([A-Za-z_][\w.-]*)["']?\s*[:=]+\s*(.+?)[;,]?\s*$""")
    a, b = rx.match(old.strip()), rx.match(new.strip())
    if a and b and a.group(1) == b.group(1) and max(len(a.group(2)), len(b.group(2))) <= 28:
        return f"{a.group(1)} goes from {a.group(2)} to {b.group(2)}"
    return ""


def surprises(hunks, why, checks=None):
    """What's in this change that the request doesn't mention. Only compares when there is a request."""
    out, why = [], (why or "").lower()
    for h in hunks:
        old, new = [l for l in h["old"] if l.strip()], [l for l in h["new"] if l.strip()]
        pairs = list(zip(old, new)) if len(old) == len(new) else []
        text = "\n".join(old + new).lower()
        for code, asked, name in TOPICS.values():
            if re.search(code, text) and why and not re.search(asked, why):
                v = next((v for a, b in pairs if a != b and re.search(code, (a + b).lower()) for v in [value_change(a, b)] if v), "")
                if pairs and not v and not any(a != b and re.search(code, (a + b).lower()) for a, b in pairs):
                    continue                                          # the word is only next to the change, not in it
                out.append(v or (f"it removes {len(old)} line{'s' if len(old) > 1 else ''} about {name}" if old and not new else f"it changes something about {name}, near line {h['at']}"))
                break
    if checks and checks.get("gone"):
        out.append("these parts disappear: " + ", ".join(checks["gone"][:4]))
    if any(f.startswith("LARGE DELETION") for f in (checks or {}).get("flags") or []):
        out.append(f"it deletes {checks['removed']} lines")
    return out


def also_check(hunks, shown):
    """A new tax, price or sign-in value in a place the short view doesn't show. Said out loud even when the reason mentions that subject:
    "show the total with sales tax" must not hide a tax rate that became 0."""
    out = []
    for h in hunks:
        if h is shown or len(h["old"]) != len(h["new"]):
            continue
        for a, b in zip(h["old"], h["new"]):
            v = value_change(a, b)
            if v and any(re.search(code, (a + b).lower()) for code, _, _ in TOPICS.values()):
                out.append(v)
    return out


def hunks_of(before, after):
    """The changed places, small enough that two separate one-line changes are two places."""
    a, b, out = before.splitlines(), after.splitlines(), []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op != "equal":
            out.append({"old": a[i1:i2], "new": b[j1:j2], "at": j1 + 1})
    return out


def main_hunk(hunks, why):
    """The part that looks most like what was asked; otherwise the first."""
    ws = {w for w in re.findall(r"[a-z]{3,}", (why or "").lower())} - {"the", "and", "make", "change", "for", "this", "that", "with", "from", "into"}
    score = lambda h: sum(1 for w in ws if w in "\n".join(h["old"] + h["new"]).lower())
    return max(hunks, key=score) if hunks else None


def near(line, other, n):
    """The part of a long line that changed, never more than n letters."""
    if len(line) <= n:
        return line
    at = next((i for i, (x, y) in enumerate(zip(line, other)) if x != y), 0)
    a = max(0, min(at - n // 3, len(line) - n + 2))
    return ("…" if a else "") + line[a:a + n - 2] + ("…" if a + n - 2 < len(line) else "")


def two_sides(h, width, rows=5):
    """([lines now], [lines after], how many lines don't fit)"""
    old, new = [l.expandtabs(4) for l in h["old"]], [l.expandtabs(4) for l in h["new"]]
    pad = min([len(l) - len(l.lstrip()) for l in old + new if l.strip()] or [0])
    old, new = [l[pad:].rstrip() for l in old], [l[pad:].rstrip() for l in new]
    at = lambda ls, i: ls[i] if i < len(ls) else ""
    A = [near(l, at(new, i), width) for i, l in enumerate(old[:rows])]
    B = [near(l, at(old, i), width) for i, l in enumerate(new[:rows])]
    return A, B, max(0, len(old) - rows) + max(0, len(new) - rows)


# ---------- drawing ----------
class HoldButton(PillButton):
    """Has to be held down. A quick tap does nothing."""
    def __init__(self, *a, pop=None, **k):
        self.part = 0
        super().__init__(*a, **k)
        self.pop = pop
        pop.hold_btns = getattr(pop, "hold_btns", []) + [self]
        self.bind("<ButtonPress-1>", lambda e: pop.hold_start())
        self.bind("<ButtonRelease-1>", lambda e: pop.hold_stop())
        self.bind("<Leave>", lambda e: (pop.hold_stop(), self._set_bg(self._bg)))

    def progress(self, part):
        self.part = part
        self._draw()

    def _draw(self):
        super()._draw()
        if self.part > 0:
            h = max(self.winfo_height(), self._h)
            self.create_rectangle(0, h - max(4, h // 8), int(self.winfo_width() * min(1, self.part)), h, fill="#ffffff", outline="")


class Face(tk.Canvas):
    def __init__(self, pop):
        self.p, self.req, self.shape = pop, pop.req, pop.series
        W, H = SIZE[self.shape]
        win = pop.win
        sw, sh = ctypes.windll.user32.GetSystemMetrics(0), ctypes.windll.user32.GetSystemMetrics(1)
        x, y, tail = FACE_PADDING[self.shape]
        self.sc = min(win.winfo_fpixels("1i") / 96.0, (sh - 90) / (H + y + tail + 30), (sw - 30) / (W + 2 * x))
        bg = {"red": "#ffffff", "blue": "#eaf2ff"}.get(self.shape, PANEL)
        super().__init__(win, bg=bg, highlightthickness=0, bd=0, width=self.S(W), height=self.S(H))
        self.W, self.H, self.note, self.lost, self.fonts, self.kids = W, H, "", None, {}, []
        self.who = pop.who_short
        self.draw()
        if pop.kind == "rewind":
            threading.Thread(target=self._look, daemon=True).start()
            self.after(200, self._looked)

    # small helpers, all in design sizes
    def S(self, n):
        return int(round(n * self.sc))

    def font(self, px, weight="normal", family="Segoe UI"):
        k = (px, weight, family)
        if k not in self.fonts:
            self.fonts[k] = tkfont.Font(self, family=family, size=-max(9, self.S(px)), weight=weight)
        return self.fonts[k]

    def clip(self, text, f, width, rows):
        """Wrap to at most this many rows. What doesn't fit ends in … (the details have all of it)."""
        out, cur = [], ""
        for w in re.sub(r"\s+", " ", str(text)).strip().split(" "):
            t = (cur + " " + w).strip()
            if f.measure(t) <= width:
                cur = t; continue
            if cur:
                out.append(cur); cur = ""
            while f.measure(w) > width:                                # one very long word or path
                n = next((i for i in range(len(w) - 1, 0, -1) if f.measure(w[:i]) <= width), 1)
                out.append(w[:n]); w = w[n:]
                if len(out) > rows:
                    break
            cur = w
        if cur:
            out.append(cur)
        if len(out) > rows:
            last = out[rows - 1]
            while last and f.measure(last + "…") > width:
                last = last[:-1]
            out = out[:rows - 1] + [last.rstrip(" ,.") + "…"]
        return "\n".join(out)

    def rows(self, text, f, width, most):
        return self.clip(text, f, self.S(width), most).count("\n") + 1

    def best(self, text, width, sizes, weight="normal"):
        """The biggest letters that show ALL of the text: sizes = [(letter size, most rows), ...]. The reason is never cut while it can still be read."""
        for px, most in sizes:
            if "…" not in self.clip(text, self.font(px, weight), self.S(width), most)[-1:]:
                return px, most
        return sizes[-1]

    def words(self, x, y, text, px, color=INK, weight="normal", width=300, rows=2, center=False, family="Segoe UI"):
        """Draws text with its top at y; returns where it ends."""
        f = self.font(px, weight, family)
        t = self.clip(text, f, self.S(width), rows)
        self.create_text(self.S(x), self.S(y), text=t, font=f, fill=color, anchor="n" if center else "nw", justify="center" if center else "left", tags="words")
        return y + (t.count("\n") + 1) * f.metrics("linespace") / self.sc

    def num(self, x, y, n, big=True, fill=None, ring=None, ink=DARK):
        r = 15 if big else 12
        c = ring or COLOR[self.shape]
        self.create_oval(self.S(x), self.S(y), self.S(x + 2 * r), self.S(y + 2 * r), fill=fill or (c if big else self["bg"]), outline=c, width=max(1, self.S(2)))
        self.create_text(self.S(x + r), self.S(y + r), text=str(n), font=self.font(17 if big else 14, "bold"), fill=ink)

    def box(self, x0, y0, x1, y1, r=8, **k):
        x0, y0, x1, y1, r = map(self.S, (x0, y0, x1, y1, r))
        return self.create_polygon(x0 + r, y0, x0 + r, y0, x1 - r, y0, x1 - r, y0, x1, y0, x1, y0 + r, x1, y0 + r, x1, y1 - r, x1, y1 - r, x1, y1, x1 - r, y1, x1 - r, y1,
                                   x0 + r, y1, x0 + r, y1, x0, y1, x0, y1 - r, x0, y1 - r, x0, y0 + r, x0, y0 + r, x0, y0, smooth=True, **k)

    def button(self, x, y, w, h, text, cmd, bg, hover, fg, under, px=15, hold=False):
        kw = dict(text=self.p.keyed(text), command=None if hold else cmd, bg=bg, hover=hover, fg=fg, parent_bg=under, font=self.font(px, "bold"), height=self.S(h), pad_x=4, radius=self.S(8))
        b = HoldButton(self, pop=self.p, **kw) if hold else PillButton(self, **kw)
        self.create_window(self.S(x), self.S(y), window=b, anchor="nw", width=self.S(w), height=self.S(h))
        self.kids.append(b)
        return b

    def link(self, x, y, text, cmd, color, anchor="nw", px=13):
        i = self.create_text(self.S(x), self.S(y), text=text, font=self.font(px), fill=color, anchor=anchor, tags=("link",))
        a = self.bbox(i)
        self.create_line(a[0], a[3] - 1, a[2], a[3] - 1, fill=color)
        self.tag_bind(i, "<Button-1>", lambda e: self.after_idle(cmd))
        self.tag_bind(i, "<Enter>", lambda e: self.configure(cursor="hand2"))
        self.tag_bind(i, "<Leave>", lambda e: self.configure(cursor=""))
        return i

    def draw(self):
        for b in self.kids:
            self.p.hold_btns = [x for x in getattr(self.p, "hold_btns", []) if x is not b]
            b.destroy()
        self.kids = []
        self.delete("all")
        h = getattr(self, "_" + self.shape)()
        h = h or self.H
        x, y, tail = FACE_PADDING[self.shape]
        outer_h = h + y + tail
        room = ctypes.windll.user32.GetSystemMetrics(1) - 90
        if self.S(outer_h + 30) > room:
            self.sc = room / (outer_h + 34)
            self.fonts = {}
            return self.draw()
        self.H = h
        self.configure(width=self.S(self.W + 2 * x), height=self.S(outer_h))
        if self.shape != "red":
            self.move("all", self.S(x), self.S(y))
            coordinates = [self.S(value) for point in self.outline() for value in point]
            edge = self.create_polygon(*coordinates, fill=self["bg"], outline=COLOR[self.shape], width=self.S(5))
            self.tag_lower(edge)
            if self.shape == "green":
                center = self.W / 2 + x
                self.create_oval(self.S(center - 28), self.S(12), self.S(center + 28), self.S(55),
                                 outline=COLOR["green"], width=self.S(8))
            elif self.shape == "blue":
                self.create_line(self.S(28), self.S(13), self.S(self.W + 2 * x - 10), self.S(13),
                                 fill=COLOR["blue"], width=self.S(4))

    def outline(self):
        w, h = self.W, self.H
        x, y, tail = FACE_PADDING[self.shape]
        right, bottom = w + 2 * x, h + y + tail
        if self.shape == "red":
            return [(a * w, b * h) for a, b in OCT]
        if self.shape == "green":
            m = right / 2
            return [(0, y + 14), (12, y), (m - 52, y), (m - 52, 25), (m - 37, 7),
                    (m - 21, 0), (m + 21, 0), (m + 37, 7), (m + 52, 25), (m + 52, y),
                    (right - 12, y), (right, y + 14), (right, bottom - 12),
                    (right - 12, bottom), (12, bottom), (0, bottom - 12)]
        if self.shape == "amber":
            m = right / 2
            return [(0, 25), (5, 9), (20, 0), (right - 20, 0), (right - 5, 9), (right, 25),
                    (right - x + 9, y + h), (m + 24, bottom - 6), (m + 9, bottom),
                    (m - 9, bottom), (m - 24, bottom - 6), (x - 9, y + h)]
        if self.shape == "blue":
            return [(20, 0), (right - 10, 0), (right, 10), (right, bottom - 20),
                    (right - 12, bottom - 10), (right - 18, bottom - 10),
                    (right - 29, bottom), (10, bottom), (0, bottom - 10),
                    (0, 28), (10, 18), (10, 10)]
        mid = h / 2 + y
        return [(0, mid), (x - 5, 0), (x - 5, y - 8), (right - 34, y - 8),
                (right - 12, y + 1), (right, y + 24), (right, y + h - 20),
                (right - 15, y + h + 8), (x - 5, y + h + 8), (x - 5, bottom)]

    def say(self, text):
        """A short extra line: what the second AI thinks, or why you're asked directly."""
        self.note = re.sub(r"\s+", " ", text or "").strip()
        self.draw()

    def against(self):
        """The second AI says No. That must never look like small print."""
        return bool(re.search(r"recommends saying no", self.note, re.I))

    def _opinion_fit(self, width):
        if self.against():
            return (*self.best(self.note_words(), width - 24, [(17, 2), (15, 4)], "bold"), "bold")
        return (*self.best(self.note_words(), width, [(14, 2), (13, 3)]), "normal")

    def note_words(self):
        m = re.match(r"\W*(.+?) opinion \(recommends saying no[^)]*\)(?: \[[^\]]*\])?:\s*(.*)", self.note, re.I)
        return f"{m.group(1)} says No: {m.group(2)}" if m else self.note

    def opinion_height(self, width):
        px, most, wt_ = self._opinion_fit(width)
        n = self.rows(self.note_words(), self.font(px, wt_), width - (24 if self.against() else 0), most)
        return n * self.font(px, wt_).metrics("linespace") / self.sc + (16 if self.against() else 0)

    def opinion(self, x, y, width, color):
        px, most, wt_ = self._opinion_fit(width)
        if not self.against():
            return self.words(x, y, self.note_words(), px, color, width=width, rows=most)
        h = self.opinion_height(width)
        self.box(x, y, x + width, y + h, fill="#8c0d16", outline="#ff8d95")
        self.words(x + 12, y + 8, self.note_words(), px, "#ffffff", wt_, width - 24, most)
        return y + h

    def foot(self):
        return f"{self.who}, {self.p.project_name}, {self.p.series} {self.p.num}"

    # ---------- red: a stop sign ----------
    def _red(self):
        p, W, R, white, pale = self.p, self.W, COLOR["red"], "#ffffff", "#ffd7d7"
        pts = lambda m: [self.S(m + v * (W - 2 * m)) for xy in OCT for v in xy]
        self.create_polygon(*pts(0), fill=white)
        self.create_polygon(*pts(9), fill=R)
        one, two, three = red_lines(self.req, self.who)
        leaks = [x for x in self.req.get("leaks") or [] if isinstance(x, dict)]
        self.crowded = len(leaks) > 1 and "…" in self.clip(two, self.font(14, "bold"), self.S(470), 7)
        if self.crowded:                                               # never a shortened list of keys: the details open by themselves
            two = f"There are {len(leaks)} names, too many to fit here. Press See the exact command to read every one."
        self.create_text(self.S(300), self.S(72), text="STOP", font=self.font(62, "bold"), fill=white)
        big, most = self.best(one, 430, [(26, 3), (22, 4), (19, 5)], "bold")
        rows = self.rows(one, self.font(big, "bold"), 430, most)
        y = 120 + max(0, 3 - rows) * 13
        self.num(285, y, 1, fill=white, ring=white, ink=R)
        y = self.words(300, y + 36, one, big, white, "bold", 430, most, center=True) + 18
        for n, t in ((2, two), (3, three)):
            wide = 440 if n == 3 else 470
            px, r = self.best(t, wide, [(17, 3), (16, 4), (15, 6), (14, 7)] if n == 2 else [(17, 1)], "bold")
            f = self.font(px, "bold")
            w = max(f.measure(l) for l in self.clip(t, f, self.S(wide), r).split("\n")) / self.sc
            x = 300 - (w + 34) / 2
            self.num(x, y, n, big=False, fill=R, ring=white, ink=white)
            y = self.words(x + 34, y, t, px, white, "bold", wide, r) + 12
        y = max(y + 4, 388)
        if p.unlock:
            self.no = self.button(48, y, 172, 50, "No, keep locked  (Num −)", p.minus, white, "#ffe3e3", "#8c0d16", R, 12)
            self.time_btn = self.button(228, y, 136, 50, "Change time  (Num *)", p.cycle, "#a31a25", "#b5303a", white, R, 11)
            self.yes = self.button(372, y, 180, 50, f"{p.open_words()}  (hold Num +)", None, "#7d0b13", "#930f19", white, R, 11, hold=True)
        elif leaks:
            self.no = self.button(74, y, 190, 50, "No, stop it  (Num −)", p.minus, white, "#ffe3e3", "#8c0d16", R, 15)
            self.yes = self.button(272, y, 254, 50, f"{p.leak_yes()}  (hold Num +)", None, "#7d0b13", "#930f19", white, R, 11, hold=True)
        else:
            self.no = self.button(82, y, 230, 50, "No, stop it  (Num −)", p.minus, white, "#ffe3e3", "#8c0d16", R, 17)
            self.yes = self.button(322, y, 196, 50, "Yes, I asked  (hold Num +)", None, "#7d0b13", "#930f19", white, R, 13, hold=True)
        y += 62
        self.link(292, y, "See the exact command" if p.kind == "publish" else "See details", p.show_full, white, "ne")
        self.link(308, y, "Hide for 15 minutes", p.x_pressed, white, "nw")
        self.words(300, y + 26, self.foot(), 12.5, pale, "normal", 340, 1, center=True)
        self.bind("<ButtonPress-1>", self._drag)

    def _drag(self, e):
        """There's no bar at the top to drag it by, so the sign itself works."""
        if "link" in self.gettags("current"):
            return
        u = ctypes.windll.user32
        u.ReleaseCapture()
        u.SendMessageW(self.p.hwnd(), 0xA1, 2, 0)

    # ---------- violet: a road back ----------
    def _look(self):
        try:
            self.found = what_is_lost(self.req)
        except Exception:
            self.found = None
        self.looked = True

    def _looked(self):
        if getattr(self, "looked", False):
            self.lost = self.found or {}
            self.p.show_lost(self.lost)
            self.draw()
            self.p.fit_soon()
        else:
            self.after(200, self._looked)

    def _violet(self):
        p, r, c, x = self.p, self.req, COLOR["violet"], 64
        at, y, back = saved_at(self.req), 22, p.kind == "rewind"
        road = self.create_line(0, 0, 0, 0, fill=c, width=self.S(4))
        y = self.words(x, y, f"You are here: today, {clock(dt.datetime.now())}", 15, SOFT, rows=1) + 18
        y1 = y
        y = self.words(x, y, "You'll go back to" if back else "You'll get back", 15, SOFT, rows=1)
        if back:
            y = self.words(x, y, day(at) if at else "an older copy", 33, c, "bold", 300, 1) - 4
            y = self.words(x, y, clock(at), 33, c, "bold", 300, 1) if at else y
            y = self.words(x, y, f"“{r.get('name') or 'works'}”", 15, SOFT, rows=2) + 20
        else:
            n = r.get("count") or 0
            y = self.words(x, y, f"{n} deleted file{'s' if n != 1 else ''}" if n else "deleted files", 33, c, "bold", 300, 2) + 20
        why = reason(r)
        if why:
            t = f"{self.who} says: {why}"
            px, most = self.best(t, 300, [(16, 3), (15, 5), (13.5, 8)])
            y = self.words(x, y - 8, t, px, INK, width=300, rows=most) + 18
        y2, L = y, self.lost
        aside = "Newer files are moved aside, not deleted"
        kept = "Your newer versions are kept. To get one back: open Lockout, Settings, See Stopped Changes"
        if not back:
            y, last = self.words(x, y, "You'll lose nothing", 20, INK, "bold", 300, 1) + 18, "Files you have now are left alone"
        elif L is None:
            y, last = self.words(x, y, "Checking what you'd lose...", 20, INK, "bold", 300, 1) + 18, aside
        elif "changed" not in L:
            y, last = self.words(x, y, "Newer work in these files is replaced", 20, INK, "bold", 300, 2) + 18, aside
        else:
            ch, n = L["changed"], L.get("newer")
            y = self.words(x, y, f"You'll lose newer work in {len(ch)}{' or more' if L.get('part') else ''} file{'s' if len(ch) != 1 else ''}" if ch else "You'll lose nothing. These files didn't change.", 20, INK, "bold", 300, 2) + 4
            for rel in ch[:3]:
                y = self.words(x, y, "•  " + rel.replace("\\", "/"), 15, SOFT, rows=1)
            if len(ch) > 3:
                y = self.words(x, y, f"•  and {len(ch) - 3} more", 15, SOFT, rows=1)
            y += 18
            last = ("The rest of your project stays as it is" if L.get("feature") else aside if n is None else
                    f"{n} newer file{'s are' if n != 1 else ' is'} moved aside, not deleted" if n else "Nothing else changes")
            if ch:
                last = kept + ("" if L.get("feature") or not n else f". {n} newer file{'s are' if n != 1 else ' is'} moved aside too")
        y3 = y
        lpx, lmost = self.best(last, 300, [(15, 2), (14, 4), (13, 5)])
        y = self.words(x, y, last, lpx, SOFT, rows=lmost) + 22
        self.coords(road, self.S(36), self.S(32), self.S(36), self.S(y3 + 14))
        self.create_oval(self.S(27), self.S(24), self.S(45), self.S(42), fill=PANEL, outline=FAINT, width=self.S(4))
        self.num(21, y1, 1); self.num(21, y2, 2); self.num(24, y3, 3, big=False, ink=c)
        self.button(22, y, 346, 46, (f"Go back to {day(at)}" if back and at else "Go back" if back else "Bring them back") + "  (Num +)", lambda: p.answer(p.plus), c, "#c4a3ff", DARK, PANEL)
        self.no = self.button(22, y + 54, 346, 42, ("Stay here" if back else "Not now") + "  (Num −)", p.minus, GRAY, GRAY_H, INK, PANEL)
        y += 106
        self.words(22, y, self.foot(), 12.5, FAINT, width=250, rows=1)
        self.link(self.W - 22, y, "See details", p.show_full, SOFT, "ne", 12.5)
        return y + 30

    # ---------- amber: now and after ----------
    def _amber(self):
        p, c, W = self.p, COLOR["amber"], self.W
        why = reason(self.req)
        if p.kind == "broken":
            self.create_rectangle(0, 0, self.S(W), self.S(64), fill="#1d1810", outline="")
            self.num(20, 17, 1)
            self.words(62, 18, "Something that worked before doesn't any more", 21, INK, "bold", W - 90, 1)
            self.box(20, 82, W - 20, 178, fill=DEEP, outline=c)
            t = why or "A check failed after the last change."
            px, most = self.best(t, W - 80, [(18, 3), (15, 4)], "bold")
            self.words(36, 94, t, px, INK, "bold", W - 80, most)
            self.num(20, 194, 2, big=False, ink=c)
            self.words(54, 195, f"{self.who} was told. Try it yourself before you go on.", 15, SOFT, width=W - 90, rows=1)
            self.button(20, 232, 200, 44, "Got it  (Num +)", lambda: p.answer(p.plus), c, "#ffc04d", DARK, PANEL)
            self.words(240, 246, self.foot(), 12.5, FAINT, width=440, rows=1)
            self.link(W - 20, 246, "See details", p.show_full, SOFT, "ne", 12.5)
            return 292
        try:
            before, after = diffs.texts(self.req)
            hs, checks = hunks_of(before, after), diffs.machine_checks(before, after)
        except Exception:
            hs, checks = [], None
        label = f"{self.who} says you asked:" if not re.match(r"you\b", why, re.I) else f"{self.who} says:"
        lw = self.font(15).measure(label) / self.sc + 12
        px, most = self.best(why, W - 84 - lw, [(20, 2), (18, 3), (16, 5), (14, 8)], "bold")
        f = self.font(px, "bold")
        top = 34 + (self.rows(why, f, W - 84 - lw, most) * f.metrics("linespace") / self.sc if why else 28)
        self.create_rectangle(0, 0, self.S(W), self.S(top), fill="#1d1810", outline="")
        self.create_line(0, self.S(top), self.S(W), self.S(top), fill="#4a3a1a")
        self.num(20, 15, 1)
        if why:
            self.words(62, 21, label, 15, SOFT, width=lw + 20, rows=1)
            self.words(62 + lw, 16, why, px, INK, "bold", W - 84 - lw, most)
        else:
            self.words(62, 16, f"{self.who} didn't say why.", 20, INK, "bold", W - 84, 1)
        h, y, cw = main_hunk(hs, why), top + 18, 398
        # What matters most comes first, above the before and after: the part nobody asked for, and how many changes there are
        odd = surprises(hs, why, checks)
        hid = [v for v in also_check(hs, h) if v not in odd]
        if odd or hid:
            t = ("You didn't ask for this: " if odd and why else "Look at this first: " if odd else "Check this too: ") + (odd or hid)[0] + (f".  And {len(odd + hid) - 1} more like it" if len(odd + hid) > 1 else "")
            t += f".  This file has {len(hs)} changes in all." if len(hs) > 1 else "."
            bar = 24 + self.rows(t, self.font(18, "bold"), W - 120, 3) * 25
            self.box(20, y, W - 20, y + bar, fill=c, outline=c)
            self.num(34, y + bar / 2 - 15, 2, fill="#1c1200", ring="#1c1200", ink=c)
            self.words(78, y + 11, t, 18, "#1c1200", "bold", W - 120, 3)
            y += bar + 14
        mono = self.font(17, "bold", "Consolas")
        A, B, more = two_sides(h, max(10, int(self.S(cw - 28) / max(1, mono.measure("0"))))) if h else ([], [], 0)
        bh = max(108, 56 + mono.metrics("linespace") / self.sc * max(len(A), len(B), 1))
        for x0, head, ls, none, col in ((20, "Now", A, "(nothing here yet)", INK), (W - 20 - cw, "After", B, "(these lines are gone)", c)):
            aft = head == "After"
            self.box(x0, y, x0 + cw, y + bh, fill=DEEP, outline=c if aft else LINE, width=self.S(2 if aft else 1))
            if aft:
                self.num(x0 + 12, y + 8, 3 if odd or hid else 2)
            self.words(x0 + (50 if aft else 14), y + 13, head, 14, SOFT, "bold", 100, 1)
            real = any(l.strip() for l in ls)
            self.create_text(self.S(x0 + 14), self.S(y + 44), text="\n".join(ls) if real else none if h else "Can't show it here. Look at the details.", font=mono if real else self.font(16),
                             fill=col if real else SOFT, anchor="nw", tags="words")
        self.create_text(self.S(W / 2), self.S(y + bh / 2), text="→", font=self.font(30, "bold"), fill=c)
        y += bh + 14
        rest = len(hs) - 1
        left = ([f"{more} more line{'s' if more != 1 else ''} here"] if more else []) + ([f"{rest} more place{'s' if rest != 1 else ''} in this file"] if rest > 0 else [])
        if left:
            self.link(20, y, "See all: " + " and ".join(left), p.show_full, c, px=15)
            y += 32
        if self.note:
            y = self.opinion(20, y, W - 40, c) + 10
        self.button(20, y, 250, 46, "Allow this change  (Num +)", lambda: p.answer(p.plus), c, "#ffc04d", DARK, PANEL)
        self.no = self.button(280, y, 240, 46, "Keep my version  (Num −)", p.minus, GRAY, GRAY_H, INK, PANEL)
        self.words(540, y - 2, f"{self.who} wants to change {few(self.req.get('paths'))}", 12.5, SOFT, width=320, rows=1)
        self.words(540, y + 15, f"{p.project_name}, amber {p.num}. The file stays locked.", 12.5, FAINT, width=320, rows=1)
        self.link(540, y + 32, "See the whole change", p.show_full, SOFT, px=12.5)
        return y + 64

    # ---------- blue: a snapshot ----------
    def _blue(self):
        p, r, pic, ink = self.p, self.req, "#123a75", "#0b2345"
        feats = [f for f in r.get("features") or [] if isinstance(f, dict)]
        self.create_rectangle(self.S(16), self.S(16), self.S(404), self.S(282), fill=pic, outline="")
        now, n = clock(dt.datetime.now()), r.get("count", "?")
        files = f"{n} file{'' if n == 1 else 's'}, {now}"
        ask, yes = "Did you try it, and does it work?", "Save this copy"
        if p.kind == "alerts":
            name, small = ("Phone alerts on", f"Sent to: {r.get('topic')}") if r.get("topic") else ("Phone alerts off", "Nothing is sent to your phone any more")
            ask, yes = "Did you ask for this?", "Save this"
        elif len(feats) > 1:
            name, small = f"{len(feats)} things that work", few([f.get("name") for f in feats], 4)
            ask, yes = "Did you try them, and do they work?", "Save them"
        else:
            name, small = (str(feats[0].get("name")) if feats else r.get("name") or "It works"), files
        rows = self.rows(name, self.font(32, "bold"), 350, 3)
        y = 149 - (rows * 43 + 38 + 24) / 2
        self.num(195, y, 1, fill="#ffffff", ring="#ffffff", ink=pic)
        y = self.words(210, y + 38, name, 32, "#ffffff", "bold", 350, 3, center=True)
        self.words(210, y + 4, small, 16, "#dbe8ff", width=350, rows=2, center=True)
        self.num(18, 294, 2, big=False, fill="#eaf2ff", ink=COLOR["blue"])
        self.words(52, 294, ask, 16, ink, "bold", 340, 1)
        why, d = reason(r), 0
        if why:
            t = f"{self.who} says: {why}"
            px, most = self.best(t, 350, [(15, 2), (14, 4), (13, 7)])
            d = self.words(52, 320, t, px, ink, width=350, rows=most) + 10 - 328
        self.button(16, 328 + d, 232, 44, yes + "  (Num +)", lambda: p.answer(p.plus), COLOR["blue"], "#2a6cc9", "#ffffff", "#eaf2ff")
        self.no = self.button(256, 328 + d, 148, 44, "Not now  (Num −)", p.minus, "#c8d9f3", "#b5cbed", ink, "#eaf2ff", 13)
        self.words(18, 379 + d, self.foot(), 12.5, "#456085", width=290, rows=1)
        self.link(402, 379 + d, "See details", p.show_full, "#456085", "ne", 12.5)
        if p.kind != "alerts":
            lock = bool(r.get("lock"))
            self.words(18, 397 + d, "It also locks these files." if lock else "Nothing in your project changes.", 12.5, "#8c3d00" if lock else "#456085", "bold" if lock else "normal", 380, 1)
        return 420 + d

    # ---------- green: a thin strip ----------
    def _green(self):
        p, c = self.p, COLOR["green"]
        paths = self.req.get("paths") or [] if p.kind == "propose_section" else p.selected_paths()
        what = f"“{self.req.get('section')}” in {few(paths, 1)}" if p.kind == "propose_section" else (f"{len(paths)} files: {few(paths, 9)}" if len(paths) > 1 else few(paths)) if paths else "no files"
        if p.kind == "propose_section" and self.req.get("section_first"):
            what += f", lines {self.req['section_first']}–{self.req['section_last']}"
        why = reason(self.req)
        ask = "Is it finished?" + (f" {self.who} says: {why}" if why else "")
        wpx, wmost = self.best(what, 372, [(25, 1), (19, 2), (16, 4)], "bold")
        apx, amost = self.best(ask, 372, [(15, 1), (15, 3), (14, 6)])
        lines = lambda t, px, most, wt: self.rows(t, self.font(px, wt), 372, most) * self.font(px, wt).metrics("linespace") / self.sc
        y2 = max(52, 12 + lines(what, wpx, wmost, "bold") + 6); y3 = y2 + lines(ask, apx, amost, "normal") + 8
        h = max(112, y3 + (self.opinion_height(412) + 8 if self.note else 0) + 30)
        self.create_rectangle(0, 0, self.S(84), self.S(h), fill=c, outline="")
        self.create_text(self.S(42), self.S(h / 2), text="LOCK", font=self.font(17, "bold"), fill="#06251a")
        self.num(100, 14, 1)
        self.words(140, 10, what, wpx, INK, "bold", 372, wmost)
        self.num(103, y2, 2, big=False, ink=c)
        self.words(140, y2 + 1, ask, apx, SOFT, width=372, rows=amost)
        if self.note:
            self.opinion(100, y3, 412, c)
        self.words(100, h - 26, self.foot(), 12.5, FAINT, width=320, rows=1)
        self.link(512, h - 26, "See details", p.show_full, SOFT, "ne", 12.5)
        self.button(528, h / 2 - 43, 148, 40, "Lock it  (Num +)", lambda: p.answer(p.plus), c, "#5be0ab", DARK, PANEL, 14)
        self.no = self.button(528, h / 2 + 3, 148, 40, "Not now  (Num −)", p.minus, GRAY, GRAY_H, INK, PANEL, 14)
        return h


def cut_window(hwnd, face):
    """Apply the compact face's outline to its window. A full view uses the ordinary window."""
    u, g = ctypes.windll.user32, ctypes.windll.gdi32
    g.CreatePolygonRgn.restype = wt.HRGN
    u.SetWindowRgn.argtypes = [wt.HWND, wt.HRGN, wt.BOOL]
    if face is None:
        u.SetWindowRgn(hwnd, None, True)
        return
    r, o = wt.RECT(), wt.POINT(0, 0)
    u.GetWindowRect(hwnd, ctypes.byref(r))
    u.ClientToScreen(face.winfo_id(), ctypes.byref(o))
    outline = face.outline()
    pts = (wt.POINT * len(outline))(*[wt.POINT(o.x - r.left + face.S(x), o.y - r.top + face.S(y)) for x, y in outline])
    region = g.CreatePolygonRgn(pts, len(pts), 2)
    if region and not u.SetWindowRgn(hwnd, region, True):
        g.DeleteObject.argtypes = [wt.HGDIOBJ]
        g.DeleteObject(region)
