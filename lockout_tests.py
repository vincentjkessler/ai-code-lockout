"""The Tests tile: what was tested in a project, how, and what happened, in words anyone can follow.

The steps live in one small file inside the project (.lockout-tests.json). An AI writes it, so nothing in it is ever shown as proven:
it always reads "Claude says it passed". Only a check the owner starts here, which Lockout runs itself, reads "Lockout ran this".
Those results are kept in memory and never read back from a file, so a file can't pretend to be one.
"""
import json, os, re, subprocess, threading, time
from pathlib import Path
import lockout as lo

FILE = ".lockout-tests.json"
MOST = 500
OUTCOMES = {"passed": "passed", "pass": "passed", "works": "passed", "ok": "passed", "failed": "failed", "fail": "failed", "broken": "failed",
            "not tested": "not tested", "untested": "not tested", "skipped": "not tested"}
MARK = {"passed": ("✔", "#34d399"), "failed": ("✖", "#f87171"), "not tested": ("○", "#f59e0b")}


def words(v, n=400):
    return re.sub(r"\s+", " ", str(v if v is not None else "")).strip()[:n]


def several(v, most=20):
    v = [v] if isinstance(v, str) else v if isinstance(v, (list, tuple)) else []
    return [w for w in (words(x) for x in v[:most]) if w]


def clean(t):
    """One test, tidied. None when it doesn't say what was tested."""
    if not isinstance(t, dict) or not words(t.get("part")) or not words(t.get("question")):
        return None
    return {"part": words(t["part"], 80), "question": words(t["question"]), "steps": several(t.get("steps")), "result": words(t.get("result"), 800),
            "outcome": OUTCOMES.get(words(t.get("outcome")).lower(), "not tested"), "not_tested": several(t.get("not_tested")),
            "try_it": several(t.get("try_it")), "by": words(t.get("by"), 40), "when": words(t.get("when"), 20), "check": words(t.get("check"), 200)}


def load(root):
    """-> (tests, problem in plain words or "")"""
    f = Path(root) / FILE
    if not f.is_file():
        return [], ""
    try:
        if f.stat().st_size > 2_000_000:
            return [], "The list of tests is too big to show. Ask your AI to shorten it."
        d = json.loads(f.read_text(encoding="utf-8-sig"))
        rows = d.get("tests") if isinstance(d, dict) else d
        if not isinstance(rows, list):
            raise ValueError
    except (OSError, ValueError):
        return [], "The list of tests can't be read. Ask your AI to write it again."
    return [t for t in map(clean, rows[:MOST]) if t], ""


def save(root, tests, by=""):
    """Add or update tests. The same part and question replaces the old answer. -> (message, problems)"""
    root = Path(root).resolve()
    if not root.is_dir():
        return "That project folder doesn't exist.", []
    old, trouble = load(root)
    if trouble:
        return f"Not saved. {trouble}", []
    problems, rows = [], {(t["part"].lower(), t["question"].lower()): t for t in old}
    now, n = time.strftime("%Y-%m-%d %H:%M"), 0
    for i, t in enumerate(tests if isinstance(tests, list) else []):
        c = clean(t)
        if not c:
            problems.append(f"test {i + 1} needs a part and a question"); continue
        if c["outcome"] != "not tested" and not c["steps"]:
            problems.append(f"{c['part']}: say how it was tested, step by step"); continue
        c["by"], c["when"] = by or c["by"] or "An AI", now
        rows[(c["part"].lower(), c["question"].lower())] = c; n += 1
    if len(rows) > MOST:
        return f"Not saved. A project can list {MOST} tests.", problems
    if n:
        f = root / FILE; tmp = f.with_name(f"{FILE}.{os.getpid()}.tmp")
        try:
            tmp.write_text(json.dumps({"about": "What was tested in this project. Shown in AI Code Lockout, next to the project's saved copies.", "tests": list(rows.values())},
                                      indent=1, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, f)
        except OSError as e:
            tmp.unlink(missing_ok=True)
            return f"Not saved: {e}", problems
    return (f"Saved {n} test{'' if n == 1 else 's'}. The person can read them in Lockout, under Saved Copies & Bring Back." if n else "Nothing saved."), problems


def summary(root):
    """"6 tested, 1 failed, 2 not tested", or "" when there's nothing to show."""
    tests, trouble = load(root)
    if trouble:
        return "the list can't be read"
    n = {o: sum(1 for t in tests if t["outcome"] == o) for o in MARK}
    bits = [f"{n['passed'] + n['failed']} tested"] + [f"{n[o]} {o}" for o in ("failed", "not tested") if n[o]]
    return ", ".join(bits) if tests else ""


def checks(root):
    """The project's own commands that Lockout can run: [(name, command)], only from this project's own file."""
    cfg = lo.read(Path(root) / ".lockout.json", None)
    out = []
    for c in (cfg.get("checks") if isinstance(cfg, dict) else None) or []:
        name, cmd = (c.get("name") or c.get("cmd"), c.get("cmd")) if isinstance(c, dict) else (c, c)
        if isinstance(cmd, str) and cmd.strip():
            out.append((words(name, 200), cmd))
    return out


RAN = {}     # (project, check, command) -> (passed?, when, last words). Only ever filled by run().


def run(root, name, cmd, timeout=60):
    """Lockout runs one check itself."""
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        r = subprocess.run(cmd, shell=True, cwd=str(root), stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, creationflags=flags)
        ok, tail = r.returncode == 0, ((r.stdout or "") + (r.stderr or "")).strip()[-600:]
    except subprocess.TimeoutExpired:
        ok, tail = False, f"It took longer than {timeout} seconds, so Lockout stopped waiting."
    except OSError as e:
        ok, tail = False, str(e)
    RAN[(lo.norm(str(root)), name, cmd)] = (ok, time.strftime("%I:%M %p").lstrip("0"), tail)
    return ok


def who_ran(root, t, cmds):
    """(words, color): did Lockout see this itself, or does an AI only say so?"""
    cmd = next((c for n, c in cmds if n == t["check"]), None) if t["check"] else None
    got = RAN.get((lo.norm(str(root)), t["check"], cmd)) if cmd else None
    who = t["by"] or "An AI"
    if got:
        return (f"Lockout ran this check itself at {got[1]}: it " + ("passed" if got[0] else "FAILED"), "#34d399" if got[0] else "#f87171")
    if t["outcome"] == "not tested":
        return f"Nobody has tested this yet, says {who}", "#f59e0b"
    return f"{who} says it {t['outcome']}. Lockout didn't see it happen." + (" You can have Lockout check it below." if cmd else ""), "#f59e0b"


# ---------- the window ----------
class Window:
    def __init__(self, app, root_dir, sized, studio):
        global tk
        import tkinter as tk                       # only the window needs it (the Mac version has none)
        from lockout_ui import BG_APP, BG_CARD, BG_SIDE, BORDER, DIM, FG, GRN, GRN_H, SLATE, SLATE_H, PillButton, style_window
        self.C = dict(app=BG_APP, card=BG_CARD, border=BORDER, dim=DIM, fg=FG)
        self.app, self.dir, self.Pill, self.busy = app, str(root_dir), PillButton, False
        w = self.win = tk.Toplevel(app.root); w.configure(bg=BG_APP)
        w.title(f"Tests: {os.path.basename(self.dir)}"); sized(w, 900, 680)
        studio(w, border_hex=BORDER, caption_hex=BG_SIDE)
        top = tk.Frame(w, bg=BG_APP, padx=20); top.pack(fill="x", pady=(16, 6))
        tk.Label(top, text=f"What was tested in {os.path.basename(self.dir)}", bg=BG_APP, fg=FG, anchor="w", font=("Segoe UI Semibold", 17)).pack(fill="x")
        self.head = tk.Label(top, text="", bg=BG_APP, fg=DIM, anchor="w", justify="left", font=("Segoe UI", 10)); self.head.pack(fill="x", pady=(4, 0))
        bar = tk.Frame(w, bg=BG_APP, padx=20); bar.pack(side="bottom", fill="x", pady=14)
        self.go = PillButton(bar, text="Have Lockout Run the Checks", command=self.ask_run, bg=GRN, hover=GRN_H, parent_bg=BG_APP, pad_x=14)
        self.go.pack(side="left")
        PillButton(bar, text="Close", command=w.destroy, bg=SLATE, hover=SLATE_H, parent_bg=BG_APP, pad_x=14).pack(side="right")
        mid = tk.Frame(w, bg=BG_APP); mid.pack(fill="both", expand=True, padx=20)
        sb = tk.Scrollbar(mid); sb.pack(side="right", fill="y")
        self.t = tk.Text(mid, bg=BG_CARD, fg=FG, relief="flat", wrap="word", font=("Segoe UI", 11), padx=18, pady=14, spacing1=2, spacing3=3, yscrollcommand=sb.set, cursor="arrow", height=10, width=40)
        self.t.pack(side="left", fill="both", expand=True); sb.config(command=self.t.yview)
        for tag, kw in (("part", dict(font=("Segoe UI Semibold", 15), spacing1=12)), ("q", dict(font=("Segoe UI Semibold", 12), spacing1=10)),
                        ("h", dict(font=("Segoe UI Semibold", 10), foreground=DIM, spacing1=6, lmargin1=24, lmargin2=24)),
                        ("b", dict(lmargin1=24, lmargin2=44)), ("out", dict(font=("Consolas", 10), foreground=DIM, lmargin1=24, lmargin2=24))):
            self.t.tag_configure(tag, **kw)
        self.fill()

    def fill(self):
        tests, trouble = load(self.dir)
        cmds = checks(self.dir)
        t = self.t; t.config(state="normal"); t.delete("1.0", "end")
        put = lambda s, *tags: t.insert("end", s + "\n", tags)
        def color(c):
            tag = "c" + c[1:]; t.tag_configure(tag, foreground=c); return tag
        self.head.config(text=trouble or (summary(self.dir) or "No tests are written down yet") + ". An AI wrote these words. Only a check Lockout runs itself is proof.")
        if not tests and not trouble:
            put("Nothing here yet.", "q")
            put("Ask your AI: “Write down what you tested in this project with Lockout's save-tests, with the steps in plain words.”", "b")
        used = set()
        for part in dict.fromkeys(x["part"] for x in tests):
            put(part, "part")
            for x in (x for x in tests if x["part"] == part):
                mark, c = MARK[x["outcome"]]
                said, sc = who_ran(self.dir, x, cmds)
                if said.startswith("Lockout ran"):
                    mark, c = MARK["failed" if "FAILED" in said else "passed"]
                elif x["outcome"] == "passed":
                    c = self.C["fg"]                   # green is only for what Lockout saw itself
                put(f"{mark}  {x['question']}", "q", color(c))
                put(said + (f"  ({x['when']})" if x["when"] and x["outcome"] != "not tested" else ""), "b", color(sc))
                for title, rows, numbered in (("How it was tested", x["steps"], True), ("What happened", [x["result"]] if x["result"] else [], False),
                                              ("What was not tested", x["not_tested"], False), ("Try it yourself", x["try_it"], True)):
                    if rows:
                        put(title, "h")
                        for i, r in enumerate(rows, 1):
                            put(f"{i}.  {r}" if numbered and len(rows) > 1 else r, "b")
                used.add(x["check"])
        if cmds:
            put("Checks Lockout can run itself", "part")
            put("A check that finishes without an error passes. It only proves what that check looks at.", "b", color(self.C["dim"]))
            for name, cmd in cmds:
                got = RAN.get((lo.norm(self.dir), name, cmd))
                put(("○  " if not got else "✔  " if got[0] else "✖  ") + name, "q", color(self.C["dim"] if not got else "#34d399" if got[0] else "#f87171"))
                put("Not run since you opened Lockout" if not got else f"Lockout ran it at {got[1]}: it {'passed' if got[0] else 'FAILED'}", "b")
                if got and not got[0] and got[2]:
                    put(got[2], "out")
        t.config(state="disabled")
        if cmds and not self.busy:
            self.go.pack(side="left")
        elif not cmds:
            self.go.pack_forget()

    def ask_run(self):
        """The commands come from the project, so the owner sees them before anything runs."""
        if self.busy:
            return
        cmds = checks(self.dir)
        show = "\n".join(f"•  {n}:  {c[:160]}" for n, c in cmds[:12]) + (f"\nand {len(cmds) - 12} more" if len(cmds) > 12 else "")
        from tkinter import messagebox
        if not messagebox.askyesno("Run these checks?", f"Lockout will run these commands from {os.path.basename(self.dir)}, one after another:\n\n{show}\n\nOnly say yes for a project you trust.", parent=self.win):
            return
        self.start(cmds)

    def start(self, cmds):
        self.busy, self.at, self.ended = True, 0, False

        def work():
            for i, (n, c) in enumerate(cmds):
                self.at = i + 1
                run(self.dir, n, c)
            self.ended = True

        def watch():
            if not self.win.winfo_exists():
                return
            if self.ended:
                self.busy = False; self.go.set_text("Run the Checks Again"); self.fill(); return
            self.go.set_text(f"Running {max(1, self.at)} of {len(cmds)}…"); self.app.root.after(150, watch)
        threading.Thread(target=work, daemon=True).start(); watch()
