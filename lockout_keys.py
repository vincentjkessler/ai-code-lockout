"""Finds private keys that ended up in the wrong file. Never returns, prints or logs the key itself: only its name, the file and the line.

Two kinds of finds:
  exact  a value from one of the project's own locked secret files (.env) turned up somewhere else. This is certain.
  shape  text that looks like a well-known kind of key (Stripe, OpenAI, GitHub...). This is only a warning.
"""
import os, re, time
from pathlib import Path

SHAPES = [
    ("a Stripe live key", r"\b(?:sk|rk)_live_[A-Za-z0-9]{16,}"),
    ("an Anthropic key", r"\bsk-ant-[A-Za-z0-9_-]{24,}"),
    ("an OpenAI key", r"\bsk-(?:proj-|svcacct-)?[A-Za-z0-9_-]{32,}"),
    ("a GitHub key", r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,})"),
    ("a GitLab key", r"\bglpat-[A-Za-z0-9_-]{20,}"),
    ("an Amazon (AWS) key", r"\bAKIA[0-9A-Z]{16}\b"),
    ("a Slack key", r"\bxox[abprs]-[A-Za-z0-9-]{20,}"),
    ("a SendGrid key", r"\bSG\.[A-Za-z0-9_-]{16,}\.[A-Za-z0-9_-]{16,}"),
    ("a private key file", r"-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----"),
]
SHAPES = [(n, re.compile(p)) for n, p in SHAPES]
PRETEND = re.compile(r"example|sample|dummy|fake|placeholder|redacted|changeme|your[-_]?|xxxx|\.\.\.|<|1234567|abcdefg|0000000", re.I)
SECRET_NAME = re.compile(r"KEY|SECRET|TOKEN|PASS|PWD|PRIVATE|CREDENTIAL|WEBHOOK|DATABASE_URL|DB_URL|MONGO|DSN|AUTH", re.I)
MEANT_PUBLIC = re.compile(r"^(NEXT_PUBLIC_|VITE_|PUBLIC_|REACT_APP_|EXPO_PUBLIC_|NUXT_PUBLIC_)|PUBLISHABLE|PUBLIC_KEY|ANON_KEY", re.I)
OPEN_DIRS = {"public", "static", "www", "htdocs", "_site"}
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", "target", ".turbo", ".cache", ".pytest_cache", "site-packages"}
NOT_TEXT = re.compile(r"\.(png|jpe?g|gif|webp|ico|svgz|mp[34]|wav|ogg|mov|webm|avi|pdf|zip|gz|7z|rar|exe|dll|pyd|so|dylib|woff2?|ttf|otf|eot|glb|gltf|fbx|blend|bin|dat|db|sqlite3?|pack|wasm|pyc|psd)$", re.I)
PRACTICE = re.compile(r"(^|/)(tests?|specs?|__tests__|fixtures?|mocks?|examples?|docs?)(/|$)|\.(test|spec)\.|\.(md|mdx|rst)$|\.env\.(example|sample|template|keys)$", re.I)
MAX_FILE = 2_000_000


def is_secret_file(name):
    n = os.path.basename(str(name)).lower()
    return (n.startswith(".env") and not re.search(r"\.(example|sample|template|keys)$", n)) or n.endswith((".pem", ".key"))


def values_in(text):
    """{NAME: value} for the lines of a .env file that really hold something private."""
    out = {}
    for line in (text or "").splitlines():
        m = re.match(r"^\s*(?:export\s+)?([A-Za-z_][\w.]*)\s*[=:]\s*(.*?)\s*$", line)
        if not m:
            continue
        name, v = m.group(1), m.group(2)
        v = v[1:-1] if len(v) > 1 and v[0] == v[-1] and v[0] in "\"'" else re.sub(r"\s+#.*$", "", v)
        if len(v) < 12 or len(set(v)) < 6 or PRETEND.search(v) or MEANT_PUBLIC.search(name) or not SECRET_NAME.search(name):
            continue
        if re.match(r"^https?://(localhost|127\.)", v) or re.match(r"^[\w. /-]*$", v) and " " in v:
            continue
        out[name] = v
    return out


def project_secrets(root, locks):
    """The values in this project's locked secret files."""
    r = os.path.normcase(os.path.abspath(str(root))).rstrip("\\/") + os.sep
    out = {}
    for e in (locks or {}).values():
        p = str(e.get("path") or "")
        if e.get("secret") and os.path.normcase(os.path.abspath(p)).startswith(r):
            try:
                out.update(values_in(Path(p).read_text(encoding="utf-8-sig", errors="replace")))
            except OSError:
                pass
    return out


def find(text, secrets=None, rel=""):
    """[{name, line, sure}] for every private key in this text."""
    out, seen = [], set()
    for name, v in (secrets or {}).items():
        at = text.find(v)
        if at >= 0:
            out.append({"name": name, "line": text.count("\n", 0, at) + 1, "sure": True}); seen.add(v)
    if not PRACTICE.search(rel.replace("\\", "/")):
        for name, rx in SHAPES:
            for m in rx.finditer(text):
                v = m.group(0)
                if v in seen or any(v in s or s in v for s in seen) or PRETEND.search(v) or len(set(v)) < 8:
                    continue
                line_at = text.rfind("\n", 0, m.start()) + 1
                if PRETEND.search(text[line_at:m.start()][-60:]):
                    continue
                out.append({"name": name, "line": text.count("\n", 0, m.start()) + 1, "sure": False}); seen.add(v)
                break
    return out


def customers_can_open(rel, root=""):
    """Only True when it's known: the file sits in a folder websites hand out to visitors."""
    parts = [p.lower() for p in str(rel).replace("\\", "/").split("/")[:-1]]
    if any(p in OPEN_DIRS for p in parts):
        return True
    return bool(root and parts and parts[0] in ("dist", "out", "build") and os.path.isfile(os.path.join(str(root), parts[0], "index.html")))


def check_file(path, root, secrets):
    rel = os.path.relpath(str(path), str(root)) if root else os.path.basename(str(path))
    opened = customers_can_open(rel, root)
    if is_secret_file(path) and not opened:
        return []
    if NOT_TEXT.search(str(path)):
        return []
    try:
        if os.path.getsize(path) > MAX_FILE:
            return []
        text = Path(path).read_text(encoding="utf-8-sig", errors="replace")
    except OSError:
        return []
    return [dict(h, file=rel.replace("\\", "/"), open=opened) for h in find(text, secrets, rel)]


def check_project(root, secrets, budget=6.0, cap=200):
    """Look through a project before it goes online. Returns (finds, finished?)."""
    end, out = time.time() + budget, []
    for d, dirs, files in os.walk(str(root)):
        dirs[:] = [x for x in dirs if x not in SKIP_DIRS and not os.path.islink(os.path.join(d, x))]
        for f in files:
            if time.time() > end:
                return out, False
            out += check_file(os.path.join(d, f), root, secrets)
            if len(out) >= cap:
                return out, True
    out.sort(key=lambda h: (not h["open"], not h["sure"]))
    return out, True


def say(h):
    """One plain sentence about a find. Never the key itself."""
    what = f"Your private key {h['name']}" if h["sure"] else f"Something that looks like {h['name']}"
    return f"{what} is in {h['file']}" + (", a file customers can open." if h.get("open") else ".")


REPLACE = "If this was ever online, deleting it isn't enough: make a new key where you got it, and switch the old one off."
