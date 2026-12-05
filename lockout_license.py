"""AI Code Lockout license (Free vs Pro).

The split (the owner agreed on Dec 4, 2026; the list for people is docs/13-FREE-AND-PRO.md):
FREE: locks, popups, exact changes + Undo, the AI plug-ins, the Tests list, Live Work, Check a Download, bringing back deleted files.
PRO:  saved copies of what works, a second AI, part-of-a-file locks, secret files, asking before publishing, finding private keys,
      "does it still work?" checks, alerts on your phone, undoing one part of a change in What Changed.

Keys:
- From the store (sent automatically with the receipt): Gumroad or Lemon Squeezy keys, checked online once at activation.
- Made by VJK Productions by hand ("AICL-..."): signed, checked offline (python make_license.py "Name" email).
Settings for the store live in store.json next to this file.
"""
import base64, datetime as dt, json, os, platform, sys, time, urllib.parse, urllib.request
from pathlib import Path

PRO_FEATURES = {"referee": "Having a second AI check changes", "seal": "Saving copies of what works and going back to them",
                "sections": "Locking part of a file", "golive": "Asking you before anything is published", "secret": "Hiding secret files",
                "checks": "Checking that features still work", "keys": "Finding private keys in the wrong place",
                "alerts": "Alerts on your phone", "partundo": "Undoing one part of a change"}
# public half of the VJK Productions signing key (the private half never ships)
PUBLIC_KEY_B64 = "eb2h5nythB4YgraGlj/nLujEXo9XIpgFqxrDVd/5gzI="


def _here():
    return Path(getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__))))


def store():
    try:
        return json.loads((_here() / "store.json").read_text(encoding="utf-8"))
    except Exception:
        return {}


def _lic_file():
    import lockout as lo
    return lo.SETTINGS / "license.json"


def _kept_file():
    """Windows: the guard's own copy. Ordinary programs can read it but not change or delete it, so no AI can switch Pro (and its protections) off."""
    return Path(os.environ.get("AICL_ROOT", r"C:\ProgramData\AI-Code-Lockout")) / "public" / "license.json"


def _b32d(s):
    s = s.replace("-", "").upper()
    return base64.b32decode(s + "=" * (-len(s) % 8))


def check_offline(key):
    """AICL-... keys signed by VJK Productions. Returns the owner info, or None."""
    try:
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
        raw = _b32d(key[5:])
        sig, body = raw[:64], raw[64:]
        Ed25519PublicKey.from_public_bytes(base64.b64decode(PUBLIC_KEY_B64)).verify(sig, body)
        t = body.decode()
        if t.startswith("P|"):
            _, issued, name = (t.split("|", 2) + ["", ""])[:3]
            return {"name": name, "issued": issued, "edition": "pro", "via": "vjk"}
        return json.loads(t)
    except Exception:
        return None


def _post(url, data, timeout=15):
    req = urllib.request.Request(url, data=urllib.parse.urlencode(data).encode(), headers={"Accept": "application/json", "User-Agent": "AI-Code-Lockout"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())


def check_store(key):
    """Store keys, checked online once. Returns (owner info or None, message)."""
    st = store()
    try:
        if st.get("gumroad_product_id"):
            r = _post("https://api.gumroad.com/v2/licenses/verify", {"product_id": st["gumroad_product_id"], "license_key": key})
            if r.get("success") and not (r.get("purchase") or {}).get("refunded"):
                p = r["purchase"]; return {"name": p.get("full_name") or "", "email": p.get("email", ""), "via": "gumroad"}, "ok"
        if st.get("lemonsqueezy"):
            r = _post("https://api.lemonsqueezy.com/v1/licenses/activate", {"license_key": key, "instance_name": platform.node() or "pc"})
            if r.get("activated") or (r.get("error") or "").lower().startswith("this license key has reached"):
                m = r.get("meta") or {}; return {"name": m.get("customer_name", ""), "email": m.get("customer_email", ""), "via": "lemonsqueezy"}, "ok"
        return None, "That key wasn't accepted by the store."
    except Exception as e:
        return None, f"Couldn't reach the store to check the key ({e.__class__.__name__}). Check your internet and try again."


def _read(f):
    try:
        d = json.loads(f.read_text(encoding="utf-8-sig"))
        return d if isinstance(d, dict) and d.get("key") else None
    except (OSError, ValueError):
        return None


def _keep(d, admin_pipe=None):
    """Save a verified key through the same Windows Admin channel on first use and replacement."""
    import lockout as lo
    if os.name != "nt" or not lo.installed() or not lo.guard_on():
        return False
    old = _read(_kept_file())
    if old and old.get("key") == d["key"]:
        return True
    return bool(admin_pipe and admin_pipe({"action": "set_license", "license": d}).get("ok"))


def activate(key, admin_pipe=None):
    key = (key or "").strip()
    if not key:
        return False, "Paste your license key."
    info = check_offline(key) if key.upper().startswith("AICL-") else None
    msg = "ok"
    if not info and not key.upper().startswith("AICL-"):
        info, msg = check_store(key)
    if not info:
        return False, msg if msg != "ok" else "That key isn't valid."
    d = {"key": key, "info": info, "activated": dt.datetime.now().isoformat(timespec="seconds")}
    if not _keep(d, admin_pipe):
        if os.name == "nt":
            return False, "Start protection and approve the Windows prompt to save your verified key."
        f = _lic_file()
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(d), encoding="utf-8")
    if not has_pro_files():
        return True, GET_PRO_SETUP
    return True, f"Pro is on. Thank you{', ' + info.get('name') if info.get('name') else ''}!"


def status():
    """('pro', info) or ('free', None)."""
    import lockout as lo
    if lo.test_mode() and os.environ.get("AICL_PRO", "1") != "0":
        return "pro", {"name": "test"}
    try:
        d = (_read(_kept_file()) if os.name == "nt" else _read(_lic_file())) or {}
        k = d.get("key", "")
        if k.upper().startswith("AICL-"):
            info = check_offline(k)
            return ("pro", info) if info else ("free", None)
        return ("pro", d.get("info")) if d.get("info") else ("free", None)
    except Exception:
        return "free", None


def is_pro():
    return status()[0] == "pro"


def has_pro_files():
    """The free installer doesn't contain the Pro parts, so a code alone can't switch them on there."""
    import lockout as lo
    return os.name != "nt" or any((p / "guard_pro.ps1").exists() for p in (lo.ROOT / "app", lo.BIN / "pro", lo.BIN / "app"))


GET_PRO_SETUP = "Your Pro code is saved, but this is the free version of Lockout. Run the Pro installer from your purchase page. Your locks stay."


def need(feature):
    """None if allowed, else the message to show."""
    if is_pro():
        return None if has_pro_files() else GET_PRO_SETUP
    buy = store().get("buy_url", "")
    return (f"{PRO_FEATURES.get(feature, feature)} is a Pro feature. Get Pro" + (f" at {buy}" if buy else "") +
            ", then enter your code in Lockout: Settings & Help > Turn on Pro.")
