"""AI Code Lockout: command for AIs and people (no admin needed).

RULES FOR AIs:
  - When you FINISH a CORE file (a foundation piece nobody should need to revisit: engine, finished
    module, data format, approved asset), offer it for locking. A green "Lock?" popup asks the user:
        python lockout.py lock <file> --by NAME --note "why it's core"
    Don't offer every file as it's done, work in progress, settings, or content that changes often.
  - When you NEED TO CHANGE a locked file, send the EXACT change (best: the file never opens, and a rival AI
    referee can approve it without bothering the user). This waits for the answer:
        python lockout.py propose-edit <file> --old "exact text now" --new "replacement" --by NAME --why "what the user asked for"
        (or --old-file a.txt --new-file b.txt, or --content-file whole_new_file.txt)
    Only if the change is too big to describe, ask to open the whole file (red "Unlock?" popup):
        python lockout.py ask-unlock <file> --by NAME --why "what you need to change"
  - The user says "don't lock X" -> python lockout.py nolock X
  - Only part of a file is finished? Lock just that part (the rest stays open):
        python lockout.py lock-section <file> <name> --lines 120-180 --by NAME --note "what it does"
  - A write fails with "permission denied" / EPERM under the user's folders? It's locked. If you used Desktop Commander,
    your change was already sent to the user/the referee: python lockout.py result <file>
  - Before anything that goes LIVE (deploy --prod, publish, force-push): python lockout.py go-live "<command>" --by NAME

  python lockout.py lock <file or folder> [...] --by NAME --note TEXT   (asks the user; --direct = the user's own lock)
  python lockout.py nolock <file or folder>      (the user said don't lock it)
  python lockout.py allow  <file or folder>      (take it off the don't-lock list)
  python lockout.py watch  <file>                (changes allowed, every version kept)
  python lockout.py status | list | log [N] | report | result <file or id>
  python lockout.py seal <project folder> [--name works]   (the user: "Seal What Works": snapshot + lock what's there)
  python lockout.py rewind <project folder>                (the user: put the whole project back to its last seal)
  python lockout.py check <file>                           (run the project's "feature still works" checks)
  python lockout.py gate-repo <git repo>                   (force-pushes need the user's Num +)

Before locking, if a .lockout.json with {"test": "<command>"} is found in the file's folder
or above, that command must pass, so broken work never gets locked.
Approvals use Windows Admin 1-key popups (Num + / Num -) or the Rival AI Referee — zero PIN needed.
"""
import argparse, datetime as dt, html, json, os, re, subprocess, sys, time, uuid
from pathlib import Path

APP_VERSION = "7.8.1"

MAC = sys.platform == "darwin"
WIN = os.name == "nt"
ROOT = Path(os.environ.get("AICL_ROOT") or (r"C:\ProgramData\AI-Code-Lockout" if WIN else
                                            "/Library/Application Support/AI-Code-Lockout" if MAC else "/var/lib/ai-code-lockout"))
PUBLIC, INBOX, SETTINGS = ROOT / "public", ROOT / "inbox", ROOT / "settings"
NOLOCK = PUBLIC / "nolock.txt" if WIN else SETTINGS / "nolock.txt"   # Windows: only the guard can write it
LAST_REQUEST = ""   # the id of the request sent last, so a chat can be told the answer later
PIPE = "\\\\.\\pipe\\" + os.environ.get("AICL_PIPE", "AICodeLockout")
PY = "python" if WIN else "python3"
FROZEN = bool(getattr(sys, "frozen", False))   # running as the packaged AICodeLockout programs (no Python needed)
BIN = Path(sys.executable).resolve().parent if FROZEN else Path(__file__).resolve().parent
if (BIN / "pro").is_dir() and str(BIN / "pro") not in sys.path:
    sys.path.append(str(BIN / "pro"))   # Pro add-on (private), when present


def windows_tool(name):
    """Locate a fixed Windows executable via the OS, never PATH, WINDIR or COMSPEC."""
    import ctypes
    import ntpath
    tools = {"powershell": r"WindowsPowerShell\v1.0\powershell.exe",
             "whoami": "whoami.exe", "cmd": "cmd.exe", "explorer": "explorer.exe"}
    if name not in tools:
        raise ValueError("Unknown Windows tool")
    if not WIN:
        raise OSError("This tool requires Windows")
    kernel = ctypes.windll.kernel32
    directory = (kernel.GetSystemWindowsDirectoryW if name == "explorer"
                 else kernel.GetSystemDirectoryW)
    buf = ctypes.create_unicode_buffer(32768)
    length = directory(buf, len(buf))
    if not 0 < length < len(buf) or not ntpath.isabs(buf.value):
        raise OSError("Windows could not locate its system directory")
    return ntpath.join(buf.value, tools[name])


def pro_msg(feature):
    """None if this Pro feature may run, else the message to show (see lockout_license.py)."""
    try:
        import lockout_license
        return lockout_license.need(feature)
    except Exception:
        return "Lockout could not confirm Pro activation for this feature."


def cli_cmd():
    """How an AI (or a git hook) runs this command on this PC."""
    return f'"{BIN / "lockout.exe"}"' if FROZEN else f'{PY} "{BIN / "lockout.py"}"'


def read(p, default):
    """The guard swaps its lists for new ones all the time. Looking in that very moment fails, and "couldn't look" must never
    be taken for "nothing is locked" or "nobody is asking", so those files get a few more tries."""
    p = Path(p)
    missing = {"locks.json": 35, "status.json": 8}.get(p.name, 0) if p.parent == PUBLIC else 0
    for left in range(40 if p.parent == PUBLIC else 0, -1, -1):
        try:
            return json.loads(p.read_text(encoding="utf-8-sig"))
        except FileNotFoundError:
            missing -= 1
            if missing < 0:
                return default
        except (OSError, ValueError):                            # busy, or only half written so far
            pass
        except Exception:
            return default
        if left:
            time.sleep(0.008)
    return default


def installed():
    return INBOX.exists()


def guard_on():
    return time.time() - read(PUBLIC / "status.json", {}).get("t", 0) < 10


def state():
    return read(PUBLIC / "locks.json", {})


def locks():
    return state().get("locks") or {}


def temp_unlocked():
    return state().get("temp") or {}


def norm(p):
    # Windows and Mac disks ignore upper/lower case by default, so comparisons do too
    return os.path.normcase(os.path.abspath(str(p))) if WIN else os.path.abspath(str(p)).lower()


# ---------- don't-lock list ----------
def nolock_list():
    for f in (NOLOCK, SETTINGS / "nolock.txt"):   # the second one: a guard from before this moved
        try:
            return [l.strip() for l in f.read_text(encoding="utf-8-sig").splitlines() if l.strip()]
        except OSError:
            continue
    return []


def is_nolock(p):
    k = norm(p)
    return any(k == n or k.startswith(n.rstrip(os.sep) + os.sep) for n in map(norm, nolock_list()))


def set_nolock(paths, add=True, by="", wait=4):
    """Change the skip list. The guard writes it and notes who asked, so no AI can quietly rewrite it. True once it's done."""
    want = [norm(p) for p in paths]
    if not WIN:
        cur = [norm(x) for x in nolock_list()]
        cur = cur + [k for k in want if k not in cur] if add else [c for c in cur if c not in want]
        SETTINGS.mkdir(parents=True, exist_ok=True)
        NOLOCK.write_text("\n".join(cur) + ("\n" if cur else ""), encoding="utf-8")
        return True
    send_request({"kind": "skip_list", "add": want if add else [], "remove": [] if add else want, "by": by})
    end = time.time() + wait
    while time.time() < end:
        have = [norm(x) for x in nolock_list()]
        if all((k in have) == add for k in want):
            return True
        time.sleep(0.2)
    return False


def is_secret_name(p):
    n = os.path.basename(str(p)).lower()
    return n.startswith(".env") or n.endswith((".pem", ".key"))


def everyday_locks():
    """Locked files that change all the time (changelogs, logs, databases). They were locked before Lockout learned to leave them open."""
    import lockout_shell
    out = []
    for e in locks().values():
        p = e.get("path") or ""
        if e.get("secret") or e.get("human_only") or not os.path.isfile(p):
            continue
        if lockout_shell.is_living(p, project_of_path(p)[0]):
            out.append(p)
    return sorted(out)


def changes_often(path, days=14, need=4):
    """True when a locked file had to be opened or changed on several different days lately: locking it again would only nag."""
    since = (dt.datetime.now() - dt.timedelta(days=days)).strftime("%Y-%m-%d")
    k, seen = norm(path).lower(), set()
    try:
        with open(PUBLIC / "log.txt", encoding="utf-8-sig", errors="replace") as f:
            for l in f:
                if l[:10] >= since and (l[21:].startswith(("UNLOCKED", "EDITED"))) and k in l.lower():
                    seen.add(l[:10])
    except OSError:
        pass
    return len(seen) >= need


# ---------- tests before locking ----------
def find_test(p):
    d = Path(p).resolve()
    d = d if d.is_dir() else d.parent
    for x in [d, *d.parents]:
        cfg = read(x / ".lockout.json", None)
        if cfg and cfg.get("test"):
            return cfg["test"], x
    return None, None


def run_tests(paths):
    done = set()
    for p in paths:
        cmd, where = find_test(p)
        if not cmd or (cmd, where) in done:
            continue
        done.add((cmd, where))
        print(f"Running tests first: {cmd}  (in {where})")
        r = subprocess.run(cmd, shell=True, cwd=where)
        if r.returncode != 0:
            return f"Tests failed ({cmd}). Not locked: broken work never gets locked."
    return None


# ---------- talking to the guard ----------
def send_request(req):
    INBOX.mkdir(parents=True, exist_ok=True)
    tmp = INBOX / f"{uuid.uuid4().hex}.tmp"
    tmp.write_text(json.dumps(req), encoding="utf-8")
    os.replace(tmp, tmp.with_suffix(".json"))


def pipe_call(req, timeout=8):
    """Send one request to the guard over its private pipe. Returns {'ok':..,'msg':..}."""
    end = time.time() + timeout
    while True:
        try:
            with open(PIPE, "r+b", buffering=0) as f:
                f.write((json.dumps(req) + "\n").encode())
                buf = b""
                while not buf.endswith(b"\n"):
                    ch = f.read(4096)
                    if not ch:
                        break
                    buf += ch
                return json.loads(buf.decode() or '{"ok":false,"msg":"No answer"}')
        except FileNotFoundError:
            return {"ok": False, "msg": "The guard is not running."}
        except OSError:
            if time.time() > end:
                return {"ok": False, "msg": "The guard is busy. Try again."}
            time.sleep(0.2)


SHELLS = {"python.exe", "pythonw.exe", "py.exe", "cmd.exe", "powershell.exe", "pwsh.exe", "bash.exe", "sh.exe", "conhost.exe",
          "openconsole.exe", "wsl.exe", "git.exe", "uv.exe", "npx.exe", "language_server.exe", "language_server_windows_x64.exe"}
BROWSERS = {"chrome.exe", "msedge.exe", "firefox.exe", "brave.exe", "opera.exe", "vivaldi.exe", "arc.exe"}

PROJECT_MARKERS = (".git", "CHANGELOG.md", "package.json", "pyproject.toml", "Cargo.toml", "go.mod", ".lockout-project")
SERIES_ORDER = ("green", "amber", "red", "blue", "violet")
SERIES_META = {
    "green": ("Green", "Lock"),
    "amber": ("Amber", "Edit / Check"),
    "red": ("Red", "Unlock / Publish"),
    "blue": ("Blue", "Save Copy"),
    "violet": ("Violet", "Bring Back / Undo"),
}
KIND_TO_SERIES = {
    "propose_lock": "green", "lock": "green", "propose_section": "green",
    "propose_edit": "amber", "broken": "amber",
    "ask_unlock": "red", "publish": "red",
    "seal": "blue", "blackbox": "blue", "alerts": "blue",
    "rewind": "violet", "blackbox_restore": "violet", "receipt_undo": "violet",
}


def is_secret_path(path, protected=None):
    name = Path(path).name.casefold()
    if (name.startswith(".env") and not name.endswith(".keys")) or name.endswith((".pem", ".key", ".pfx", ".p12")):
        return True
    return bool((protected if protected is not None else locks()).get(norm(path), {}).get("secret"))


def request_has_secret(req):
    protected = locks()
    return any(is_secret_path(path, protected) for path in req.get("paths") or [])


def series_for_kind(kind):
    return KIND_TO_SERIES.get(str(kind or "").lower(), "green")


def project_of_path(path, roots=None):
    """Canonical project folder for a file or folder path (used for per-project counters and stats)."""
    if not path:
        return "_global", "All Projects"
    p = os.path.normpath(os.path.abspath(str(path)))
    d = p if os.path.isdir(p) else os.path.dirname(p)
    cur = d
    while cur:
        try:
            if any(os.path.exists(os.path.join(cur, m)) for m in PROJECT_MARKERS):
                return cur, os.path.basename(cur) or cur
        except OSError:
            pass
        up = os.path.dirname(cur)
        if up == cur:
            break
        cur = up
    # Fallback: top subfolder under a configured protected root
    for r in (roots or state().get("roots") or []):
        rn = norm(r).rstrip(os.sep) + os.sep
        if norm(d).startswith(rn):
            rel = os.path.relpath(d, str(r)).split(os.sep)[0]
            if rel and rel != ".":
                proj = os.path.join(str(r), rel)
                return proj, os.path.basename(proj) or proj
    return d, os.path.basename(d) or d


def series_counts():
    """All-time per-project color series counters from the Guard (never resets across AIs or restarts)."""
    return state().get("series_counts") or {}


def is_helper_shell(exe_name):
    n = (exe_name or "").lower()
    return n in SHELLS or n.startswith("language_server")


def _processes():
    """pid -> (parent pid, exe name), from Windows' process list."""
    import ctypes, ctypes.wintypes as wt

    class PE(ctypes.Structure):
        _fields_ = [("dwSize", wt.DWORD), ("cntUsage", wt.DWORD), ("th32ProcessID", wt.DWORD), ("th32DefaultHeapID", ctypes.c_void_p),
                    ("th32ModuleID", wt.DWORD), ("cntThreads", wt.DWORD), ("th32ParentProcessID", wt.DWORD), ("pcPriClassBase", ctypes.c_long),
                    ("dwFlags", wt.DWORD), ("szExeFile", ctypes.c_wchar * 260)]
    k = ctypes.windll.kernel32
    snap = k.CreateToolhelp32Snapshot(2, 0); e = PE(); e.dwSize = ctypes.sizeof(PE); out = {}
    ok = k.Process32FirstW(snap, ctypes.byref(e))
    while ok:
        out[e.th32ProcessID] = (e.th32ParentProcessID, e.szExeFile.lower())
        ok = k.Process32NextW(snap, ctypes.byref(e))
    k.CloseHandle(snap)
    return out


def _windows():
    """Visible top-level windows with a title: list of (hwnd, pid, title)."""
    import ctypes, ctypes.wintypes as wt
    u = ctypes.windll.user32; res = []
    def cb(h, _):
        if u.IsWindowVisible(h) and not u.GetWindow(h, 4):  # visible and not owned by another window
            n = u.GetWindowTextLengthW(h)
            if n:
                buf = ctypes.create_unicode_buffer(n + 1); u.GetWindowTextW(h, buf, n + 1)
                pid = wt.DWORD(); u.GetWindowThreadProcessId(h, ctypes.byref(pid))
                res.append((h, pid.value, buf.value))
        return True
    u.EnumWindows(ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HWND, wt.LPARAM)(cb), 0)
    return res


def tab_title(window_title):
    """A browser window's title is its showing tab's title plus the browser's name: keep just the tab part."""
    import re
    t = re.sub(r"[​‎‏]", "", window_title or "")
    t = re.sub(r"\s+-\s+(Google Chrome|Microsoft\s*Edge|Mozilla Firefox|Brave|Opera|Vivaldi|Arc)\s*$", "", t)
    t = re.sub(r"\s+and \d+ more pages?(?=\s+-\s+|$)", "", t)      # Edge: "<tab> and 13 more pages - <profile>"
    t = re.sub(r"^\(\d+\)\s*", "", t)                               # "(2) ChatGPT" unread counters
    return t.strip()


def _native_cmdline(pid):
    """Return a command line with a bounded, read-only native query, or None if unavailable.

    Never request debug or write access. Windows 10/11 support process information class
    60; retain the existing CIM query as a fallback for older implementations.
    """
    if not WIN:
        return None
    import ctypes as c
    from ctypes import wintypes as w
    class US(c.Structure):
        _fields_ = [("Length", w.USHORT), ("MaximumLength", w.USHORT), ("Buffer", c.c_void_p)]
    try:
        k = c.WinDLL("kernel32", use_last_error=True)
        n = c.WinDLL("ntdll")
        op = k.OpenProcess; op.argtypes = [w.DWORD, w.BOOL, w.DWORD]; op.restype = w.HANDLE
        close = k.CloseHandle; close.argtypes = [w.HANDLE]; close.restype = w.BOOL
        q = n.NtQueryInformationProcess
        q.argtypes = [w.HANDLE, w.ULONG, c.c_void_p, w.ULONG, c.POINTER(w.ULONG)]
        q.restype = w.LONG
        h = op(0x1000, False, int(pid))  # PROCESS_QUERY_LIMITED_INFORMATION, read only
        if not h:
            return None
        try:
            size = w.ULONG()
            q(h, 60, None, 0, c.byref(size))
            if not c.sizeof(US) <= size.value <= 1024 * 1024:
                return None
            for _ in range(2):
                buf = c.create_string_buffer(size.value)
                needed = w.ULONG()
                status = q(h, 60, c.addressof(buf), len(buf), c.byref(needed))
                if status == 0:
                    s = US.from_buffer_copy(buf)
                    if s.Length == 0:
                        return ""
                    offset = (s.Buffer or 0) - c.addressof(buf)
                    if (s.Length % 2 or s.Length > s.MaximumLength or offset < c.sizeof(US)
                            or offset + s.Length > len(buf)):
                        return None
                    return bytes(buf[offset:offset+s.Length]).decode("utf-16-le").lower()
                if not len(buf) < needed.value <= 1024 * 1024:
                    return None
                size = needed
        finally:
            close(h)
    except (OSError, AttributeError, ValueError, OverflowError, UnicodeError):
        pass
    return None


def _cmdline(pid):
    native = _native_cmdline(pid)
    if native is not None:
        return native
    try:
        r = subprocess.run([windows_tool("powershell"), "-NoProfile", "-Command", f"(Get-CimInstance Win32_Process -Filter 'ProcessId={pid}').CommandLine"],
                           capture_output=True, text=True, timeout=8, creationflags=0x08000000)
        return r.stdout.lower()
    except Exception:
        return ""


def _cmdlines(pids):
    """Fetch command lines of candidate processes in a single bounded Windows query."""
    ids = sorted({int(p) for p in pids if int(p) > 0})
    if not ids or not WIN:
        return {}
    try:
        where = " OR ".join(f"ProcessId={p}" for p in ids)
        command = ("[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false); "
                   "Get-CimInstance Win32_Process -Filter '" + where + "' | "
                   "Select-Object ProcessId,CommandLine | ConvertTo-Json -Compress")
        r = subprocess.run([windows_tool("powershell"), "-NoProfile", "-Command", command],
                           capture_output=True, encoding="utf-8", errors="replace", timeout=8,
                           creationflags=0x08000000)
        if r.returncode or not r.stdout.strip():
            return {}
        rows = json.loads(r.stdout)
        if isinstance(rows, dict):
            rows = [rows]
        return {int(row["ProcessId"]): (row.get("CommandLine") or "").lower()
                for row in rows if int(row["ProcessId"]) in ids}
    except (OSError, ValueError, TypeError, KeyError, subprocess.TimeoutExpired):
        return {}


MAC_SHELLS = {"python", "python3", "python3.9", "python3.11", "python3.12", "python3.13", "bash", "zsh", "sh", "fish", "login",
              "env", "uv", "npx", "node", "git", "sudo", "osascript", "timeout", "nohup", "script"}


def caller_mac(chat_hint=""):
    """Mac: which app is asking (Claude, Cursor, Terminal...), from the chain of parent programs."""
    try:
        out = subprocess.run(["/bin/ps", "-axo", "pid=,ppid=,comm="], capture_output=True, text=True, timeout=5).stdout
        procs = {}
        for line in out.splitlines():
            parts = line.strip().split(None, 2)
            if len(parts) == 3 and parts[0].isdigit():
                procs[int(parts[0])] = (int(parts[1]), parts[2])
        chain, pid = [], os.getppid()
        while pid in procs and len(chain) < 30 and pid > 1:
            chain.append((pid, procs[pid][1])); pid = procs[pid][0]
        app = next(((p, c) for p, c in chain if ".app/" in c), None)
        agent = next(((p, c) for p, c in chain if os.path.basename(c).lower() not in MAC_SHELLS), None) or (chain[0] if chain else None)
        name = app[1].split(".app/")[0].rsplit("/", 1)[-1] if app else (os.path.basename(agent[1]) if agent else "AI")
        chat_id = f"{os.path.basename(agent[1])}:{agent[0]}" if agent else "unknown"
        return {"app": {"exe": name, "pid": app[0] if app else 0, "title": name}, "chat": {"id": chat_hint or chat_id, "label": chat_hint or f"{name} chat (process {agent[0] if agent else '?'})"}}
    except Exception:
        return {"app": None, "chat": {"id": chat_hint or "unknown", "label": chat_hint or "unknown chat"}}


def mac_admin(payload, prompt):
    """Mac: ask for the user's Touch ID / Mac password, then pass their "yes" to the guard. Returns the guard's answer."""
    import base64
    helper = str(ROOT / "app" / "approve_mac.py")
    script = ['on run argv',
              'do shell script (quoted form of item 1 of argv) & " -I " & (quoted form of item 2 of argv) & " " & (quoted form of item 3 of argv) '
              'with administrator privileges with prompt (item 4 of argv)', 'end run']
    args = ["/usr/bin/osascript"] + [x for line in script for x in ("-e", line)]
    args += ["/usr/bin/python3", helper, base64.b64encode(json.dumps(payload).encode()).decode(), prompt[:300]]
    r = subprocess.run(args, capture_output=True, text=True)
    if r.returncode != 0:
        return "cancelled (no Touch ID / password)" if "-128" in r.stderr or "canceled" in r.stderr.lower() else (r.stderr.strip() or "failed")
    return r.stdout.strip()


def caller(chat_hint="", start=None):
    """Which AI app window and which chat (conversation) is asking.
    The chat is the AI's own process (one per conversation); the app is the nearest ancestor with a window."""
    if not WIN:
        return caller_mac(chat_hint)
    try:
        procs, wins = _processes(), _windows()
        chain, pid = [], (start or os.getpid())
        while pid in procs and pid not in [c[0] for c in chain] and len(chain) < 30:
            chain.append((pid, procs[pid][1])); pid = procs[pid][0]
        agent = next(((p, n) for p, n in chain[(0 if start else 1):] if not is_helper_shell(n)), None)
        app = None
        for p, n in chain[(0 if start else 1):]:
            ws = [w for w in wins if w[1] == p]
            if ws:
                app = {"exe": n, "pid": p, "hwnd": ws[0][0], "title": ws[0][2]}; break
        web = chat_hint and (not app or app["exe"] in ("windowsterminal.exe", "explorer.exe"))
        if not web and agent and agent[1] == "node.exe" and (not app or app["exe"] not in ("claude.exe", "chatgpt.exe")):
            web = "desktop-commander" in _cmdline(agent[0])   # Desktop Commander serving a web chat
        if not app or web:
            # a web chat (e.g. ChatGPT/Claude in a browser using Desktop Commander): find its browser window
            for h, p, t in wins:
                if procs.get(p, (0, ""))[1] in BROWSERS and (chat_hint and chat_hint.lower() in t.lower()
                                                             or not chat_hint and any(s in t for s in ("ChatGPT", "Claude", "Gemini"))):
                    app = {"exe": procs[p][1], "pid": p, "hwnd": h, "title": t}; break
        if app and app["exe"] in BROWSERS:
            app["tab"] = tab_title(app["title"])   # the popup only shows while THIS tab is the one showing
        chat_id = f"{agent[1]}:{agent[0]}" if agent else "unknown"
        name = (app or {}).get("exe", (agent or (0, "AI"))[1]).replace(".exe", "").capitalize()
        return {"app": app, "chat": {"id": chat_hint or chat_id, "label": chat_hint or f"{name} chat (process {agent[0] if agent else '?'})"}}
    except Exception:
        return {"app": None, "chat": {"id": chat_hint or "unknown", "label": chat_hint or "unknown chat"}}


def ask(kind, paths, by="", why="", minutes=60, wait=0, chat="", **extra):
    """File a request for the user (popup). Returns (answer or None, message)."""
    rid = uuid.uuid4().hex[:10]
    send_request({"kind": kind, "id": rid, "paths": [str(Path(p).resolve()) for p in paths], "by": by, "why": why, "minutes": minutes, **extra, **caller(chat)})
    end = time.time() + wait
    while True:
        ans = (state().get("answers") or {}).get(rid)
        if ans and ans.startswith("same as "):
            rid = ans[8:]  # the same request was already waiting; wait for that one
            continue
        if ans:
            return ans, ans
        if time.time() >= end:
            return None, rid
        time.sleep(0.5)


# Feature seals: the labels a sealed feature can carry (the Sealed tab filters by these)
FEATURE_LABELS = {
    "importance": ("critical", "high", "normal", "low"),
    "role": ("core", "supporting", "dependency", "ui", "data", "build", "safety"),
    "power": ("high", "medium", "low"),          # how much breaks if this goes wrong
    "proof": ("tested live", "checks pass", "untested"),
}


def clean_features(features, root):
    """Tidy a list of features ({name, files, importance, role, power, proof, check, depends_on, about}) for sealing.
    Files are kept relative to the project folder; files outside it or missing are dropped. Returns (features, problems)."""
    root = Path(root).resolve(); out, problems = [], []
    for i, ft in enumerate(features or []):
        if not isinstance(ft, dict) or not str(ft.get("name") or "").strip():
            problems.append(f"feature {i + 1} has no name"); continue
        files = []
        for f in ft.get("files") or []:
            p = (root / f).resolve() if not Path(f).is_absolute() else Path(f).resolve()
            try:
                rel = p.relative_to(root)
            except ValueError:
                problems.append(f"{ft['name']}: {f} is outside the project"); continue
            if not p.is_file():
                problems.append(f"{ft['name']}: {f} not found"); continue
            if str(rel) not in files:
                files.append(str(rel))
        if not files:
            problems.append(f"{ft['name']}: no files"); continue
        c = {"name": str(ft["name"]).strip()[:80], "files": files,
             "check": str(ft.get("check") or "")[:300], "about": str(ft.get("about") or "")[:300],
             "built_by": str(ft.get("built_by") or "")[:40],
             "depends_on": [str(d)[:80] for d in (ft.get("depends_on") or []) if d][:20]}
        for k, allowed in FEATURE_LABELS.items():
            v = str(ft.get(k) or "").strip().lower()
            c[k] = v if v in allowed else ("untested" if k == "proof" else "normal" if k == "importance" else
                                            "medium" if k == "power" else "supporting")
        out.append(c)
    return out, problems


def seal_features(root, features, by="", lock=False, chat=""):
    """Offer a batch of feature seals: ONE popup, the user presses Num + once. Returns (message, problems)."""
    feats, problems = clean_features(features, root)
    if not feats:
        return "Nothing to seal: " + ("; ".join(problems) or "no features given"), problems
    names = ", ".join(f["name"] for f in feats[:6]) + (f" +{len(feats) - 6} more" if len(feats) > 6 else "")
    ans, info = ask("seal", [root], by, f"Seal {len(feats)} working feature(s): {names}", wait=0, chat=chat,
                    name=f"{len(feats)} features", lock=bool(lock), features=feats)
    return (f"Not sealed: {ans}" if ans else
            f"A SEAL FEATURES? popup is up for {len(feats)} feature(s). The user presses Num + to seal them."), problems


def propose_edit(path, edits=None, content=None, by="", why="", wait=180, chat=""):
    """Ask for one exact change to a locked file. Windows writes it only if approved; the file never opens."""
    req_extra = {"edits": edits} if content is None else {"content": content}
    global LAST_REQUEST
    rid = LAST_REQUEST = uuid.uuid4().hex[:10]
    send_request({"kind": "propose_edit", "id": rid, "paths": [str(Path(path).resolve())], "by": by, "why": why, **req_extra, **caller(chat)})
    end = time.time() + wait
    while True:
        ans = (state().get("answers") or {}).get(rid)
        if ans and ans.startswith("same as "):
            rid = ans[8:]; continue
        if ans:
            return ans
        if time.time() >= end:
            return None
        time.sleep(0.5)


def edit_message(ans):
    if not ans:
        return 1, "No answer yet (the user may be away). Work on something else; the request stays on their screen."
    if ans.startswith("applied"):
        return 0, f"Done: your exact change was written into the locked file ({ans}). Re-read the file; don't write it again."
    if ans == "not locked":
        return 0, "That file isn't locked. Edit it normally."
    if ans == "no change":
        return 0, "That change makes no difference to the file."
    return 1, f"Not applied: {ans}. Don't try to get around the lock; adjust the change or work somewhere else."



# ---------- section locks (lock part of a file; the rest stays open) ----------
COMMENT = {"#": ("py", "sh", "rb", "yaml", "yml", "toml", "ps1", "r", "pl", "cfg", "ini", "conf", "mk", "dockerfile", "gd"),
           "//": ("js", "mjs", "cjs", "ts", "tsx", "jsx", "c", "h", "cpp", "hpp", "cc", "java", "cs", "go", "rs", "swift", "kt", "dart", "php", "scss", "less", "glsl", "hlsl", "shader", "gdshader"),
           "--": ("sql", "lua", "hs"), "<!--": ("html", "htm", "xml", "svg", "vue", "svelte", "md"), "/*": ("css",)}


def comment_for(path):
    ext = Path(path).suffix.lower().lstrip(".") or Path(path).name.lower()
    for c, exts in COMMENT.items():
        if ext in exts:
            return c
    return "#"


def add_markers(path, start, end, name):
    """Wrap lines start..end (1-based) in LOCKOUT:START/END markers, in the file's own comment style."""
    p = Path(path); raw = p.read_bytes(); nl = "\r\n" if b"\r\n" in raw else "\n"
    lines = raw.decode("utf-8-sig").splitlines()
    c = comment_for(path); close = {"<!--": " -->", "/*": " */"}.get(c, "")
    ind = lines[start - 1][:len(lines[start - 1]) - len(lines[start - 1].lstrip())] if 0 < start <= len(lines) else ""
    lines.insert(end, f"{ind}{c} LOCKOUT:END {name}{close}")
    lines.insert(start - 1, f"{ind}{c} LOCKOUT:START {name}{close}")
    p.write_bytes((b"\xef\xbb\xbf" if raw.startswith(b"\xef\xbb\xbf") else b"") + (nl.join(lines) + nl).encode("utf-8"))


def offer_section(path, name, lines="", by="", note="", chat=""):
    details = {"section": name}
    if lines:
        start, _, end = lines.partition("-")
        if not re.fullmatch(r"[0-9]+(?:-[0-9]+)?", lines):
            return "refused: use a positive line number or range", ""
        first, last = int(start), int(end or start)
        if not 1 <= first <= last <= 2147483647:
            return "refused: use a positive line number or range", ""
        if WIN:
            details["section_lines"] = {"start": first, "end": last}
        else:
            add_markers(path, first, last, name)
    return ask("propose_section", [path], by, note, wait=0, chat=chat, **details)


def sections():
    return state().get("sections") or {}


# ---------- "feature still works" checks ----------
def find_checks(p):
    d = Path(p).resolve(); d = d if d.is_dir() else d.parent
    for x in [d, *d.parents]:
        cfg = read(x / ".lockout.json", None)
        if cfg and cfg.get("checks"):
            return cfg["checks"], x
    return [], None


def run_checks(p, by="", timeout=60):
    """Run the project's feature checks. Returns a list of (name, output) that FAILED."""
    checks, where = find_checks(p)
    bad = []
    for c in checks:
        name, cmd = (c.get("name", c.get("cmd")), c.get("cmd")) if isinstance(c, dict) else (c, c)
        try:
            r = subprocess.run(cmd, shell=True, cwd=where, capture_output=True, text=True, timeout=timeout)
            if r.returncode != 0:
                bad.append((name, ((r.stdout or "") + (r.stderr or ""))[-600:]))
        except subprocess.TimeoutExpired:
            bad.append((name, "took too long"))
    if bad and installed():
        send_request({"kind": "broken", "id": uuid.uuid4().hex[:10], "paths": [str(Path(p).resolve())], "by": by or "a recent edit",
                      "why": "; ".join(f"{n} check failed" for n, _ in bad), **caller()})
    return bad


# ---------- go-live gate (publishing, force-push, wiping folders: always the user, never a referee) ----------
LIVE = __import__("re").compile(r"(vercel\b.*(--prod|\bdeploy\b|\bpromote\b)|wrangler\b.*\b(deploy|publish)\b|netlify\b.*deploy|firebase\b.*deploy|"
                                r"\bnpm\s+publish|\bpnpm\s+publish|\byarn\s+publish|\bgh\s+release\s+create|\bfly\s+deploy|\bheroku\b.*\bpush|"
                                r"git\s+(?:-C\s+\S+\s+)?push\b[^;&|\n]*\s(--force\S*|-f\b|--mirror|--delete)|git\s+push\s+\S+\s+:|\brm\s+-(rf?|fr)\s+(/|~/?|\*|/\*|~/\*|/[a-z]/?|/[a-z]/\*)(?=\s|$|[;&|])|remove-item\b.*-recurse.*\b[a-z]:\\\\?\s*$)", 2)


def is_live(cmd, cwd=None):
    """Would this command really go live? Searching for, printing or writing about such a command doesn't count."""
    if not LIVE.search(cmd or "") and not _re.search(r"(subprocess|exec|spawn|popen)", cmd or "", _re.I):
        return False
    try:
        import lockout_shell
        return bool(lockout_shell.goes_live(cmd, LIVE, cwd))
    except Exception:
        return bool(LIVE.search(cmd or ""))


_re = __import__("re")
LIVE_WHY = [  # (pattern, plain-language reason for vibe coders) checked in order; first match wins
    (r"vercel\b.*(--prod|\bpromote\b)", "This would put your website live on the internet (on Vercel). Everyone visiting your site would see the new version right away."),
    (r"vercel\b.*\bdeploy\b", "This would upload your website to Vercel, the company that hosts it online."),
    (r"wrangler\b.*\b(deploy|publish)\b", "This would put your website or app live on the internet (through Cloudflare). Visitors would see the change right away."),
    (r"netlify\b.*deploy", "This would put your website live on the internet (on Netlify). Visitors would see the change right away."),
    (r"firebase\b.*deploy", "This would put your app live on the internet (on Google's Firebase). Users would see the change right away."),
    (r"\b(npm|pnpm|yarn)\s+publish", "This would share your code publicly so anyone in the world can download it. Once it's out, it can't be fully taken back."),
    (r"\bgh\s+release\s+create", "This would make a public download page for your project on GitHub (a \"release\")."),
    (r"\bfly\s+deploy", "This would put your app live on the internet (on Fly.io). Users would see the change right away."),
    (r"\bheroku\b.*\bpush", "This would put your app live on the internet (on Heroku). Users would see the change right away."),
    (r"git\s+push\b.*--delete|git\s+push\s+\S+\s+:", "This would delete one of your saved copies of the project on GitHub (a \"branch\"). Work saved only there would be gone."),
    (r"git\s+(?:-C\s+\S+\s+)?push\b.*\s(--force\S*|-f\b|--mirror)", "This would overwrite your project's saved history on GitHub. Older saved versions could be lost for good."),
    (r"git\s+push", "This would change your project's saved history on GitHub in a way that's hard to undo."),
    (r"\brm\s+-(rf?|fr)\s+", "This would delete EVERYTHING in a whole drive or your whole user folder. It can't be undone."),
    (r"remove-item\b.*-recurse", "This would delete EVERYTHING on a whole drive. It can't be undone."),
    (r"(deploy|promote|rollback|publish|delete_project|create_deployment)", "An AI tool wants to put something live on the internet, or delete a live project."),
]


def live_reason(cmd):
    """Plain words for WHY a command was stopped at the go-live gate, plus the exact bit that set it off."""
    cmd = cmd or ""
    m = LIVE.search(cmd)
    hit = m.group(0).strip() if m else ""
    for pat, why in LIVE_WHY:
        mm = _re.search(pat, hit or cmd, _re.I)
        if mm:
            return f"{why}\nThe part that set it off: {(hit or mm.group(0))[:80]}"
    return "This looks like it would put something live on the internet or delete something you can't get back."


def leaks_in(cwd, budget=6.0):
    """Private keys sitting in files that are about to go online: [{name, file, line, open, sure}], never the key itself."""
    try:
        import lockout_keys
        root = project_of_path(cwd)[0]
        if root == "_global" or len(Path(root).parts) < 2:
            return []
        return lockout_keys.check_project(root, lockout_keys.project_secrets(root, locks()), budget)[0]
    except Exception:
        return []


def go_live(command, by="", wait=170, chat="", cwd=""):
    rid = uuid.uuid4().hex[:10]
    try:
        import lockout_shell
        cwd = lockout_shell.works_in(command, cwd)
    except Exception:
        pass
    leaks = leaks_in(cwd) if cwd else []
    send_request({"kind": "publish", "id": rid, "paths": [], "cwd": cwd, "command": command, "by": by, "why": live_reason(command),
                  **({"leaks": leaks} if leaks else {}), **caller(chat)})
    end = time.time() + wait
    while time.time() < end:
        ans = (state().get("answers") or {}).get(rid)
        if ans and ans.startswith("same as "):
            rid = ans[8:]; continue
        if ans:
            return ans
        time.sleep(0.5)
    return None


PRE_PUSH = """#!/bin/sh
# AI Code Lockout go-live gate: a push that rewrites or deletes history needs the user's Num +.
force=0
while read local_ref local_sha remote_ref remote_sha; do
  if [ "$local_sha" = "0000000000000000000000000000000000000000" ]; then force=1; fi
  if [ "$remote_sha" != "0000000000000000000000000000000000000000" ] && ! git merge-base --is-ancestor "$remote_sha" "$local_sha" 2>/dev/null; then force=1; fi
done
[ "$force" = "0" ] && [ -z "$AICL_GATE_ALL" ] && exit 0
{cli} go-live "git push (rewrites or deletes history) in $(pwd)" --by "git" || exit 1
"""


def gate_repo(repo):
    hooks = Path(repo) / ".git" / "hooks"
    if not hooks.exists():
        return "Not a git repo (no .git folder)."
    f = hooks / "pre-push"
    if f.exists() and "AI Code Lockout" not in f.read_text(errors="replace"):
        return "That repo already has a pre-push hook; not replacing it."
    f.write_text(PRE_PUSH.replace("{cli}", cli_cmd().replace("\\", "/")), encoding="utf-8", newline="\n")
    if not WIN:
        os.chmod(f, 0o755)
    return f"Go-live gate added to {repo}: force-pushes and branch deletes now need the user's Num +."


def protection_disclosure():
    """Plain-language summary of what Lockout enforces on this PC, which tools get smooth popups, and honest limits."""
    return {
        "title": "What Lockout Protects & Honest Limits",
        "enforced": (
            "Windows-level file locks on this PC: Locked files inside your chosen project folders are blocked by Windows "
            "permissions and watched by Lockout's background service. Normal programs running under your Windows account "
            "(Claude Code, Codex, Cursor, Windsurf, Gemini, Antigravity, Desktop Commander) are blocked from overwriting, "
            "renaming, moving, or deleting them without approval."
        ),
        "exact_changes": (
            "Line-by-line change requests: Claude Code, Desktop Commander, and AI apps connected through Lockout's plug-in "
            "can send exact before/after changes for your approval while the file stays locked. Other local tools simply "
            "hit Windows 'access denied' until you approve a change or temporary unlock."
        ),
        "referee": (
            "Optional Rival AI Referee: A second AI from another company can give you a helpful second opinion, but it is "
            "never treated as a security guarantee. By default, Referee runs in Advise Only mode (you still press Yes), "
            "and files marked Human Approval Only or secret never allow AI auto-approval."
        ),
        "limits": (
            "Honest limits: Lockout does not claim unbreakable immunity. Cloud and browser builders (such as Bolt, Replit, "
            "or Lovable) edit copies on their own servers rather than your PC; unlocked files stay editable (Saved Copies "
            "keeps backups); and clicking Yes on an unfamiliar Windows Admin prompt grants full Windows control."
        ),
    }


AI_WORDS = {"applied": "applied: the user approved your exact change and it is in the file now. Re-read the file before changing it again.",
            "denied": "denied: the user said no. The file was not changed. Don't try to get around the lock; ask the user what they want instead.",
            "locked": "locked: the user approved the lock."}


def ai_note():
    """Text for an AI's custom instructions (ChatGPT, Claude projects, Gemini...) so web AIs know what a blocked write means."""
    return ("Some files on my PC are protected by AI Code Lockout. If writing a file fails with \"EPERM\", \"operation not permitted\" "
            "or \"access denied\", the file is locked: do NOT try to get around it (no copying, renaming, deleting, or permission changes). "
            "Your exact change was sent to me for approval. Wait about 20 seconds, then run this command (with Desktop Commander or a terminal) "
            f"to see what I decided:\n{cli_cmd()} result \"<the file's full path>\"\n"
            "If it says \"applied\", your change is in the file. If it says \"still waiting\", check again in a bit. If it says \"denied\", ask me what I want.")


def result_for(key):
    out = _result_for(key)
    return AI_WORDS.get(out, out) if isinstance(out, str) else out


def _result_for(key):
    st = state()
    if key in (st.get("answers") or {}):
        return st["answers"][key]
    k = norm(key)
    for p in (st.get("pending") or {}).values():
        if any(norm(x) == k for x in p.get("paths") or []):
            return f"still waiting for the user/the referee ({p.get('kind')})"
    for r in reversed(st.get("recent") or []):
        if r.get("id") == key or norm(r.get("path") or "x:\\none") == k:
            return r.get("answer")
    return "Nothing recent for that."


def report_html():
    st, log_lines = state(), []
    try:
        log_lines = (PUBLIC / "log.txt").read_text(encoding="utf-8-sig").splitlines()
    except Exception:
        pass
    since = (dt.datetime.now() - dt.timedelta(days=7)).strftime("%Y-%m-%d")
    week = [l for l in log_lines if l[:10] >= since]
    count = lambda w: sum(1 for l in week if w in l)
    import hashlib
    rows, bad = [], 0
    for e in (st.get("locks") or {}).values():
        try:
            same = hashlib.sha256(Path(e["path"]).read_bytes()).hexdigest() == e.get("sha256")
        except Exception:
            same = False
        bad += not same
        rows.append(f"<tr><td>{'✔' if same else '✖'}</td><td>{html.escape(e['path'])}</td><td>{html.escape(e.get('locked_at',''))}</td><td>{html.escape(e.get('by',''))}</td></tr>")
    events = "".join(f"<li>{html.escape(l)}</li>" for l in reversed(week) if any(w in l for w in ("CAUGHT", "TAMPER", "REFUSED", "UNLOCKED", "CHANGED")))
    verdict = "Every locked file is exactly as it was locked." if not bad else f"{bad} locked file(s) differ from their saved copy (Lockout should put them back within a second)."
    saved_line = ""
    try:
        import lockout_stats as _ls
        sm = _ls.summary()
        saved_line = f"<p><strong>Estimated Human Time Saved:</strong> {html.escape(sm['all_time_text'])} all-time ({html.escape(sm['week_text'])} this week · {html.escape(sm['today_text'])} today)</p>"
    except Exception:
        pass
    return f"""<!doctype html><meta charset="utf-8"><title>This week in AI Code Lockout</title>
<style>body{{font:15px Segoe UI,sans-serif;max-width:980px;margin:30px auto;padding:0 16px;color:#222}}
td{{padding:3px 8px;border-bottom:1px solid #eee}} .big{{font-size:22px;font-weight:600}}</style>
<h1>This week in AI Code Lockout</h1><p>{dt.datetime.now():%A %B %d, %Y %I:%M %p} · last 7 days</p>
<p class="big">{html.escape(verdict)}</p>{saved_line}
<p>{len(rows)} locked file(s) · {count('CAUGHT')} change(s) stopped and put back · {count('TAMPER')} protection warning(s) ·
{count('UNLOCKED')} temporary unlock(s) · {count('CHANGED (watched)')} watched-file change(s)</p>
<h2>Locked files</h2><table>{''.join(rows) or '<tr><td>None yet</td></tr>'}</table>
<h2>What Lockout did this week</h2><ul>{events or '<li>Nothing. Quiet week.</li>'}</ul>"""


def popup(msg):
    try:
        if MAC:
            subprocess.run(["/usr/bin/osascript", "-e", "on run argv\ndisplay alert \"AI Code Lockout\" message (item 1 of argv)\nend run", msg],
                           capture_output=True, timeout=600)
            return
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, msg, "AI Code Lockout", 0x40040)
    except Exception:
        print(msg)


def test_mode():
    if os.environ.get("AICL_TEST") != "1":
        return False
    if not getattr(sys, "frozen", False):
        return True
    # A packaged integration test must explicitly name its disposable root and pipe.
    root = os.environ.get("AICL_ROOT")
    return bool(root and os.environ.get("AICL_TEST_SANDBOX") == root and os.environ.get("AICL_PIPE")
                and Path(root).resolve() != Path(r"C:\ProgramData\AI-Code-Lockout").resolve())


class CLIActor(argparse.Action):
    def __call__(self, parser, namespace, value, option_string=None):
        if value.strip().casefold() in ("you", "human", "user", (os.environ.get("USERNAME") or "you").casefold()):
            parser.error("Use your AI or tool name. Human labels are reserved for the app.")
        setattr(namespace, self.dest, value)


def main(argv=None):
    ap = argparse.ArgumentParser(description="AI Code Lockout")
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("lock"); a.add_argument("paths", nargs="+"); a.add_argument("--by", action=CLIActor, default=""); a.add_argument("--note", default="")
    a.add_argument("--force", action="store_true", help="The user only: offer even if on the don't-lock list")
    a.add_argument("--wait", type=int, default=0, help="seconds to wait for the user's answer")
    a.add_argument("--skip-tests", action="store_true"); a.add_argument("--popup", action="store_true")
    a.add_argument("--chat", default="", help="your conversation's title, so the popup lands on the right window/tab")
    a.add_argument("--secret", action="store_true", help=".env / keys: AIs then see only the key names")
    a = sub.add_parser("ask-unlock"); a.add_argument("paths", nargs="+"); a.add_argument("--by", action=CLIActor, default=""); a.add_argument("--why", default="")
    a.add_argument("--chat", default="", help="your conversation's title, so the popup lands on the right window/tab")
    a.add_argument("--minutes", type=int, default=60); a.add_argument("--wait", type=int, default=180)
    a.add_argument("--lease-feature", default="", help="automatically relock these files once this feature is saved")
    a = sub.add_parser("propose-edit"); a.add_argument("path"); a.add_argument("--by", action=CLIActor, default=""); a.add_argument("--why", default="")
    a.add_argument("--old", default=None); a.add_argument("--new", default=None)
    a.add_argument("--old-file", default=None); a.add_argument("--new-file", default=None); a.add_argument("--content-file", default=None)
    a.add_argument("--all", action="store_true", help="replace every place the old text appears")
    a.add_argument("--chat", default=""); a.add_argument("--wait", type=int, default=180)
    for n in ("nolock", "allow", "watch"):
        a = sub.add_parser(n); a.add_argument("paths", nargs="+"); a.add_argument("--by", action=CLIActor, default="")
    a = sub.add_parser("open-everyday", help="offer to open changelogs, logs and databases that got locked"); a.add_argument("--by", action=CLIActor, default="You")
    a = sub.add_parser("git-check", help="would this Git step change a locked file?"); a.add_argument("command")
    a = sub.add_parser("find-keys", help="look for private keys in the wrong files"); a.add_argument("path")
    a = sub.add_parser("compare-download", help="what would a downloaded copy change?"); a.add_argument("zip"); a.add_argument("project")
    for n in ("status", "list", "report"):
        sub.add_parser(n)
    a = sub.add_parser("log"); a.add_argument("n", nargs="?", type=int, default=20)
    a = sub.add_parser("result"); a.add_argument("id")
    sub.add_parser("ai-note", help="text to paste into an AI's custom instructions")
    a = sub.add_parser("lock-section"); a.add_argument("path"); a.add_argument("name"); a.add_argument("--lines", default="")
    a.add_argument("--by", action=CLIActor, default=""); a.add_argument("--note", default=""); a.add_argument("--chat", default="")
    a = sub.add_parser("seal"); a.add_argument("path"); a.add_argument("--name", default="works"); a.add_argument("--no-lock", action="store_true")
    a.add_argument("--by", action=CLIActor, default="You")
    a = sub.add_parser("rewind"); a.add_argument("path"); a.add_argument("--seal", default=""); a.add_argument("--by", action=CLIActor, default="You")
    a = sub.add_parser("seal-features", help="offer one seal per working feature, from a JSON list")
    a.add_argument("path"); a.add_argument("features_json"); a.add_argument("--lock", action="store_true")
    a.add_argument("--by", action=CLIActor, default=""); a.add_argument("--chat", default="")
    sub.add_parser("seals")
    a = sub.add_parser("save-tests", help="write down what you tested, in plain words, from a JSON list")
    a.add_argument("path"); a.add_argument("tests_json"); a.add_argument("--by", action=CLIActor, default="")
    a = sub.add_parser("tests", help="list what was tested in a project"); a.add_argument("path")
    a = sub.add_parser("check"); a.add_argument("path"); a.add_argument("--by", action=CLIActor, default="")
    a = sub.add_parser("go-live"); a.add_argument("command"); a.add_argument("--by", action=CLIActor, default=""); a.add_argument("--chat", default="")
    a = sub.add_parser("gate-repo"); a.add_argument("path")
    a = sub.add_parser("blackbox"); a.add_argument("action", choices=("status", "scan", "restore")); a.add_argument("path", nargs="?", default="")
    a = sub.add_parser("unlock"); a.add_argument("paths", nargs="*"); a.add_argument("--minutes", type=int, default=60)
    args = ap.parse_args(argv)

    if args.cmd == "unlock":
        if MAC and args.paths and installed():   # the user's own unlock: macOS asks for their Touch ID / password first
            names = ", ".join(Path(p).name for p in args.paths)
            print(mac_admin({"action": "unlock", "paths": [str(Path(p).resolve()) for p in args.paths], "minutes": args.minutes},
                            f"AI Code Lockout: UNLOCK {names} for {args.minutes} min. Only approve if YOU asked for this."))
            return 0
        print("To change a locked file, send the exact edit with 'propose-edit' or ask the user with 'ask-unlock' (1-key popup).")
        return 1
    if not installed():
        msg = "AI Code Lockout is not installed (it's OFF). Open AI Code Lockout and press Install Protection."
        popup(msg) if getattr(args, "popup", False) else print(msg)
        return 1
    if args.cmd == "lock":
        paths = args.paths if args.force else [p for p in args.paths if not is_nolock(p)]
        if not paths:
            print("Not offered: the user said don't lock these."); return 0
        often = [] if args.force or (args.by or "").lower() == "you" else [p for p in paths if os.path.isfile(p) and changes_often(p)]
        paths = [p for p in paths if p not in often]
        if often:
            print("Left out, because it keeps being changed: " + ", ".join(Path(p).name for p in often) + ". The user can still lock it themselves.")
        if not paths:
            return 0
        if not args.skip_tests:
            bad = run_tests(paths)
            if bad:
                popup(bad) if args.popup else print(bad); return 1
        secret = args.secret or any(Path(x).name.lower().startswith(".env") or Path(x).suffix.lower() in (".pem", ".key") for x in paths)
        ans, info = ask("propose_lock", paths, args.by, args.note, wait=args.wait, chat=args.chat, **({"secret": True} if secret else {}))
        out_msg = ({"locked": "The user locked it.", "not now": "The user said not now.", "never lock": "The user said never lock this.",
                    "nothing to lock": "Already locked, or on the don't-lock list."}.get(ans, ans) if ans
                   else f"Offered for locking (request {info}): press Num + on the green Lock? popup (or let the referee decide). "
                        f"Later: python lockout.py result {info}")
        popup(out_msg) if args.popup and not guard_on() else print(out_msg)
    elif args.cmd == "ask-unlock":
        print("Asked the user: a red \"Unlock?\" popup is on their screen. Waiting for their answer...", flush=True)
        extra_u = {"lease_feature": args.lease_feature} if getattr(args, "lease_feature", "") else {}
        ans, info = ask("ask_unlock", args.paths, args.by, args.why, args.minutes, wait=args.wait, chat=args.chat, **extra_u)
        if ans and ans.startswith("allowed"):
            print(f"The user {ans}. Go ahead and make the change; it relocks by itself afterwards (also after 15 minutes without a save; if that happens, just ask again)."); return 0
        if ans == "not locked":
            print("That file isn't locked. Go ahead."); return 0
        print(f"Not unlocked: {ans}." if ans else "No answer yet (the user may be away). Work on something else and ask again later."); return 1
    elif args.cmd == "propose-edit":
        rd = lambda f: Path(f).read_text(encoding="utf-8")
        content = rd(args.content_file) if args.content_file else None
        old = rd(args.old_file) if args.old_file else args.old
        new = rd(args.new_file) if args.new_file else args.new
        if content is None and (old is None or new is None):
            print("Give --old and --new (or --old-file/--new-file, or --content-file)."); return 2
        print("Sent the exact change. Waiting for the answer (referee or the user)...", flush=True)
        code, msg = edit_message(propose_edit(args.path, None if content is not None else [{"old": old, "new": new, "all": args.all}],
                                              content, args.by, args.why, args.wait, args.chat))
        print(msg); return code
    elif args.cmd == "ai-note":
        print(ai_note()); return 0
    elif args.cmd == "result":
        print(result_for(args.id)); return 0
    elif args.cmd in ("lock-section", "seal", "seal-features", "rewind", "check", "go-live", "gate-repo") and pro_msg(
            {"lock-section": "sections", "seal": "seal", "seal-features": "seal", "rewind": "seal", "check": "checks", "go-live": "golive", "gate-repo": "golive"}[args.cmd]):
        print(pro_msg({"lock-section": "sections", "seal": "seal", "seal-features": "seal", "rewind": "seal", "check": "checks", "go-live": "golive", "gate-repo": "golive"}[args.cmd]))
        return 0 if args.cmd == "go-live" else 1   # free edition: going live isn't gated
    elif args.cmd == "lock-section":
        ans, _ = offer_section(args.path, args.name, args.lines, args.by, args.note, args.chat)
        print(f"Not offered: {ans}" if ans else f"Offered: approve the request to lock section '{args.name}'.")
        return 1 if ans and ans.startswith("refused:") else 0
    elif args.cmd == "seal":
        ans, info = ask("seal", [args.path], args.by, f"Seal what works: {args.name}", wait=0, name=args.name, lock=not args.no_lock)
        print(f"Not sealed: {ans}" if ans else "A SEAL? popup is up: press Num + to snapshot" + ("" if args.no_lock else " and lock") + " every file in the project.")
    elif args.cmd == "rewind":
        ans, info = ask("rewind", [args.path], args.by, "Rewind to the last seal", wait=0, seal=args.seal)
        print(f"Not rewound: {ans}" if ans else "A REWIND? popup is up: Num + puts the project back exactly as sealed (newer files are moved aside, not deleted).")
    elif args.cmd == "seal-features":
        try:
            feats = json.loads(Path(args.features_json).read_text(encoding="utf-8-sig"))
        except Exception as e:
            print(f"Couldn't read the features list: {e}"); return 2
        msg, problems = seal_features(args.path, feats.get("features", feats) if isinstance(feats, dict) else feats, args.by, args.lock, args.chat)
        print(msg + ("\nSkipped: " + "; ".join(problems) if problems else ""))
    elif args.cmd == "save-tests":
        import lockout_tests
        try:
            rows = json.loads(Path(args.tests_json).read_text(encoding="utf-8-sig"))
        except Exception as e:
            print(f"Couldn't read the list of tests: {e}"); return 2
        msg, problems = lockout_tests.save(args.path, rows.get("tests", rows) if isinstance(rows, dict) else rows, args.by)
        print(msg + ("\nLeft out: " + "; ".join(problems) if problems else "")); return 0 if msg.startswith("Saved") else 1
    elif args.cmd == "tests":
        import lockout_tests
        rows, trouble = lockout_tests.load(args.path)
        print(trouble or "\n".join(f"{t['outcome'].upper()}  {t['part']}: {t['question']}  (says {t['by'] or 'an AI'}, {t['when']})" for t in rows) or "No tests are written down for this project.")
    elif args.cmd == "seals":
        for x in (state().get("seals") or {}).values():
            tag = f"  [{x.get('importance')}/{x.get('role')}/{x.get('power')} power/{x.get('proof')}]" if x.get("kind") == "feature" else ""
            print(f"{x['id']}  '{x['name']}'  {x['count']} files  {x['root']}  ({x['time']}){tag}")
    elif args.cmd == "check":
        bad = run_checks(args.path, args.by)
        print("All feature checks pass." if not bad else "BROKEN BY NEW EDIT:\n" + "\n".join(f"- {n}: {o}" for n, o in bad)); return 1 if bad else 0
    elif args.cmd == "go-live":
        print("Asked the user (a GO LIVE? popup). Waiting...", flush=True)
        ans = go_live(args.command, args.by, chat=args.chat, cwd=os.getcwd())
        if ans and ans.startswith("allowed"):
            print("The user allowed it. Go ahead, this one time."); return 0
        print(f"Not allowed: {ans}." if ans else "No answer (the user may be away). Don't run it."); return 1
    elif args.cmd == "gate-repo":
        print(gate_repo(args.path))
    elif args.cmd == "blackbox":
        import lockout_blackbox as bb
        if args.action == "status":
            sm = bb.read_summary()
            for p in (sm.get("projects") or {}).values():
                print(f"{p['name']}: {p['tracked_files']} tracked · {p['deleted_count']} deleted ({p['recoverable_count']} recoverable)")
            if not (sm.get("projects") or {}):
                print("No automatic saved copies recorded yet.")
        elif args.action == "scan" and args.path:
            man = bb.scan_project(args.path)
            print(f"Saved copies updated for {man['name']}: {len(man['files'])} file(s) tracked.")
        elif args.action == "restore" and args.path:
            prev = bb.describe_deletion_recovery(args.path)
            if prev["recoverable_count"] == 0:
                print(prev["message"]); return 0
            ans, info = ask("blackbox_restore", [args.path], "You", prev["message"], wait=0, count=prev["recoverable_count"])
            print(f"Restore requested: {prev['message']} (press Num + on the Bring Back Files popup).")
    elif args.cmd == "nolock":
        print("Added to the don't-lock list. AIs won't offer to lock these." if set_nolock(args.paths, True, args.by) else
              "Asked for it, but protection isn't answering. It will be added when protection is back on.")
    elif args.cmd == "allow":
        print("Taken off the don't-lock list." if set_nolock(args.paths, False, args.by) else "Protection isn't answering. Try again when it's on.")
    elif args.cmd == "open-everyday":
        ev = everyday_locks()
        if not ev:
            print("No everyday files are locked."); return 0
        ask("ask_unlock", ev, args.by, "These files change all the time, so locking them only gets in the way.", minutes=0)
        print(f"Asked to open {len(ev)} everyday file(s) for good: " + ", ".join(Path(p).name for p in ev[:8]) + (" ..." if len(ev) > 8 else ""))
    elif args.cmd == "git-check":
        import lockout_git
        step, hits = lockout_git.locked_hits(args.command, os.getcwd(), {norm(e["path"]) for e in locks().values()})
        print(lockout_git.message(step, hits, cli_cmd()) if hits else "That Git step doesn't touch any locked file. Go ahead.")
        return 1 if hits else 0
    elif args.cmd == "find-keys":
        if pro_msg("keys"):
            print(pro_msg("keys")); return 1
        import lockout_keys
        root = project_of_path(args.path)[0]
        finds, done = lockout_keys.check_project(root, lockout_keys.project_secrets(root, locks()), 60)
        print("\n".join(f"- {lockout_keys.say(h)} (line {h['line']})" for h in finds) + "\n" + lockout_keys.REPLACE if finds else "No private keys found in the wrong place.")
        if not done:
            print("Stopped after a minute, so part of the project wasn't checked.")
        return 1 if finds else 0
    elif args.cmd == "compare-download":
        import lockout_incoming
        print(lockout_incoming.in_words(lockout_incoming.compare(args.zip, args.project)))
    elif args.cmd == "watch":
        send_request({"watch": True, "paths": [str(Path(p).resolve()) for p in args.paths]}); print("Watching (changes allowed, every version kept).")
    elif args.cmd == "status":
        print(f"{len(locks())} locked, {len(temp_unlocked())} open for a while. Guard is {'ON' if guard_on() else 'OFF'}.")
    elif args.cmd == "list":
        for e in locks().values():
            print(f"{e.get('locked_at')}  {e.get('path')}" + (f"  [{e['by']}]" if e.get("by") else ""))
        for e in temp_unlocked().values():
            print(f"OPEN until {dt.datetime.fromtimestamp(e['relock_at']):%H:%M}  {e['path']}")
    elif args.cmd == "log":
        try:
            lines = (PUBLIC / "log.txt").read_text(encoding="utf-8-sig").splitlines()
        except Exception:
            lines = []
        print("\n".join(lines[-args.n:]))
    elif args.cmd == "report":
        import tempfile
        out = Path(os.environ.get("TEMP") or tempfile.gettempdir()) / "AI-Code-Lockout-report.html"
        out.write_text(report_html(), encoding="utf-8"); print(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
