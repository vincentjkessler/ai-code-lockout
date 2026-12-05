"""AI Code Lockout + Desktop Commander (used by ChatGPT, Claude Desktop and others to edit files on this PC).

Desktop Commander writes every tool call, with its exact arguments, to its own log
(~/.claude-server-commander/claude_tool_call.log). This watcher reads new lines as they appear:
- an edit_block / write_file on a LOCKED file (or one that changes a locked section): Windows already refused
  the write; the exact change is sent as an EDIT? request, so the referee or the user can approve it.
  The AI can see the outcome with: python lockout.py result <file>
It runs inside the approval popup program (no extra window, no admin prompt).
"""
import json, os, re, sys, time
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lockout as lo

LOG = Path(os.environ.get("AICL_DC_LOG") or Path.home() / ".claude-server-commander" / "claude_tool_call.log")
SHELLS = {"cmd.exe", "powershell.exe", "pwsh.exe", "conhost.exe", "windowsterminal.exe", "openconsole.exe", "node.exe", "explorer.exe", ""}
NICE = {"msedge.exe": "Edge", "chrome.exe": "Chrome", "firefox.exe": "Firefox", "brave.exe": "Brave", "opera.exe": "Opera",
        "chatgpt.exe": "ChatGPT", "claude.exe": "Claude", "cursor.exe": "Cursor", "windsurf.exe": "Windsurf", "antigravity.exe": "Antigravity"}
LINE = re.compile(r"^\S+\s*\|\s*(\w+)\s*\|\s*Arguments:\s*(\{.*\})\s*$")


class Watcher:
    def __init__(self, from_start=False):
        self.pos = 0 if from_start or not LOG.exists() else LOG.stat().st_size   # only new calls, not history
        self.buf = b""
        self.app = None
        self.app_t = 0

    def dc_app(self):
        """Which window the Desktop Commander chat lives in (Claude Desktop, or a ChatGPT/Claude browser tab)."""
        if time.time() - self.app_t < 30:
            return self.app
        self.app_t = time.time(); self.app = None
        try:
            candidates = [pid for pid, (_, exe) in lo._processes().items() if exe == "node.exe"]
            lines = lo._cmdlines(candidates)
            for pid in candidates:
                if "desktop-commander" in lines.get(pid, ""):
                    self.app = lo.caller(start=pid); break
        except Exception:
            pass
        return self.app

    def front_app(self):
        """The window the user is looking at right now (DC started from a console is used by a web chat, e.g. ChatGPT in a browser)."""
        try:
            import ctypes, ctypes.wintypes as wt
            u = ctypes.windll.user32; h = u.GetForegroundWindow(); pid = wt.DWORD(); u.GetWindowThreadProcessId(h, ctypes.byref(pid))
            exe = (lo._processes().get(pid.value) or (0, ""))[1].lower()
            n = u.GetWindowTextLengthW(h); b = ctypes.create_unicode_buffer(n + 1); u.GetWindowTextW(h, b, n + 1)
            if not h or exe in SHELLS or exe in ("aicodelockout.exe", "pythonw.exe", "python.exe", "lockout.exe"):
                return None
            name = "ChatGPT" if "chatgpt" in b.value.lower() else NICE.get(exe, exe.replace(".exe", "").capitalize())
            return {"exe": exe, "pid": pid.value, "hwnd": h, "title": b.value, "name": name}
        except Exception:
            return None

    def scan(self):
        """Read new log lines; returns the list of requests sent (for tests)."""
        sent = []
        self.last_front = self.front_app() or getattr(self, "last_front", None)   # the last real app window the user was in
        try:
            size = LOG.stat().st_size
        except Exception:
            return sent
        if size < self.pos:  # log was rotated
            self.pos = 0
        if size == self.pos:
            return sent
        with open(LOG, "rb") as f:
            f.seek(self.pos); data = f.read(min(size - self.pos, 8 << 20)); self.pos += len(data)
        data = self.buf + data
        lines = data.split(b"\n"); self.buf = lines.pop()
        for raw in lines:
            m = LINE.match(raw.decode("utf-8", "replace").strip())
            if not m or m.group(1) not in ("edit_block", "write_file", "read_file"):
                continue
            try:
                a = json.loads(m.group(2))
            except Exception:
                continue
            try:
                from lockout_j226 import emit
                path = a.get("file_path") or a.get("path")
                if path:
                    front = getattr(self, "last_front", None) or {}
                    emit(path, front.get("name") or "Desktop Commander", "Reading" if m.group(1) == "read_file" else "Editing", "Desktop Commander")
            except Exception:
                pass
            if m.group(1) == "read_file": continue
            r = self.handle(m.group(1), a)
            if r:
                sent.append(r)
        return sent

    def handle(self, tool, a):
        path = a.get("file_path") or a.get("path")
        if not path or not lo.installed():
            return None
        k = lo.norm(path)
        locked = any(lo.norm(e["path"]) == k for e in lo.locks().values())
        secs = [s for s in lo.sections().values() if lo.norm(s.get("path", "")) == k]
        req = {"kind": "propose_edit", "id": __import__("uuid").uuid4().hex[:10], "paths": [str(Path(path))],
               "by": "Desktop Commander", "why": "(automatic: a Desktop Commander chat edited a locked file)"}
        if tool == "edit_block":
            req["edits"] = [{"old": a.get("old_string", ""), "new": a.get("new_string", ""), "all": int(a.get("expected_replacements") or 1) > 1}]
            ti = {"old_string": a.get("old_string", "")}; htool = "Edit"
        elif (a.get("mode") or "rewrite") == "append":
            req["append"] = a.get("content", ""); ti = None; htool = None
        else:
            req["content"] = a.get("content", ""); ti = {"content": a.get("content", "")}; htool = "Write"
        if not locked and secs:
            import claude_hook
            if not (ti and claude_hook.touches_section(path, htool, ti, secs)):
                secs = []
        if locked or secs:
            app = self.dc_app() or {}
            if ((app.get("app") or {}).get("exe") or "").lower() in SHELLS:
                fg = self.front_app() or getattr(self, "last_front", None)
                app = {"app": fg, "chat": {"id": "desktop-commander", "label": f"{fg['name']} chat (via Desktop Commander)"}} if fg else {}
            req.update({"app": app.get("app"), "chat": app.get("chat") or {"id": "desktop-commander", "label": "Desktop Commander chat"}})
            lo.send_request(req)
            return req
        return None


if __name__ == "__main__":   # run on its own (normally the approval popup program runs it)
    w = Watcher()
    while True:
        for r in w.scan():
            print("sent", r["kind"], r["paths"][0], flush=True)
        time.sleep(0.5)
