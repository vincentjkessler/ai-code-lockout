"""Show the exact change in an EDIT? request (free; also used by the Pro referee)."""
import difflib, hashlib, re
from pathlib import Path

import lockout as lo

SECRET = lo.ROOT / "secret"


def texts(req):
    """(before, after) text of a proposed edit, from the protected store."""
    rid, base = req["id"], req.get("base_sha", "")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", rid) or not re.fullmatch(r"[a-f0-9]{64}", base):
        raise ValueError("Invalid edit metadata")
    before = (SECRET / "vault" / f"{base}.bin").read_bytes()
    after = (SECRET / "proposals" / f"{rid}.bin").read_bytes()
    if hashlib.sha256(before).hexdigest() != base or (req.get("new_sha") and hashlib.sha256(after).hexdigest() != req["new_sha"]):
        raise ValueError("The saved change failed its integrity check")
    return before.decode("utf-8-sig"), after.decode("utf-8-sig")


def diff_text(before, after, name, ctx=20, cap=400):
    d = list(difflib.unified_diff(before.splitlines(), after.splitlines(), f"{name} (locked)", f"{name} (proposed)", n=ctx, lineterm=""))
    return "\n".join(d[:cap]) + (f"\n... ({len(d) - cap} more diff lines)" if len(d) > cap else "")


NAME_RE = re.compile(r"^\s*(?:export\s+)?(?:async\s+)?(?:def|class|function|const|let|var|fn|func|sub|procedure)\s+([A-Za-z_$][\w$]*)", re.M)


def machine_checks(before, after):
    sm = difflib.SequenceMatcher(None, before.splitlines(), after.splitlines())
    added = removed = 0
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op in ("replace", "delete"):
            removed += i2 - i1
        if op in ("replace", "insert"):
            added += j2 - j1
    gone = sorted(set(NAME_RE.findall(before)) - set(NAME_RE.findall(after)))
    flags = []
    if removed > 60 or (before.count("\n") > 20 and removed > before.count("\n") * 0.4):
        flags.append(f"LARGE DELETION: {removed} lines removed")
    if gone:
        flags.append("functions/classes that disappear: " + ", ".join(gone[:12]))
    if re.search(r"\b(TODO|FIXME|placeholder|lorem ipsum|not implemented)\b", after, re.I) and not re.search(r"\b(TODO|FIXME|placeholder|not implemented)\b", before, re.I):
        flags.append("adds TODO/placeholder text")
    return {"added": added, "removed": removed, "gone": gone, "flags": flags}
