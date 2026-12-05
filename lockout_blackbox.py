"""AI Code Lockout: Saved Copies (Black Box) — 214-File Recovery & Zero-Click Project Protection.

- Keeps starting and rolling copies of project files (even unlocked code & images) outside every
  project in Lockout's protected Vault + secret\\blackbox folder so ordinary AI tools cannot alter
  or erase saved history.
- Skips throwaway/build folders (.git, node_modules, __pycache__, dist, build, .venv, etc.),
  refuses symlink escapes outside the project root, and hides secret values from public summaries.
- Verifies SHA-256 of every saved blob before offering or performing a restore.
- Crash-safe journaled recovery: never deletes newer files created after a deletion, and resumes
  idempotently if interrupted partway through bringing back files.
"""
import datetime as _dt, hashlib, json, os, shutil, time
from pathlib import Path

import lockout as lo

SKIP_DIRS = {
    ".git", "node_modules", "__pycache__", "dist", "build", ".venv", "venv",
    ".next", "_internal", "target", ".turbo", ".cache", ".pytest_cache",
}
DEFAULT_MAX_MB = 500
DEFAULT_RETENTION_DAYS = 30
MAX_FILE_BYTES = 20 * 1024 * 1024  # 20 MB per file


def _vault_dir():
    return lo.ROOT / "secret" / "vault"


def _bb_dir():
    return lo.ROOT / "secret" / "blackbox"


def _pub_manifest():
    return lo.PUBLIC / "blackbox.json"


def _journal_path():
    return _bb_dir() / "restore_journal.json"


def _cfg_path():
    return lo.SETTINGS / "blackbox.json"


def load_bb_cfg():
    c = {"enabled": True, "max_mb": DEFAULT_MAX_MB, "retention_days": DEFAULT_RETENTION_DAYS}
    raw = lo.read(_cfg_path(), {}) or {}
    if isinstance(raw, dict):
        if "enabled" in raw:
            c["enabled"] = bool(raw["enabled"])
        if "max_mb" in raw:
            try:
                c["max_mb"] = max(1, int(raw["max_mb"]))
            except Exception:
                pass
        if "retention_days" in raw:
            try:
                c["retention_days"] = max(1, int(raw["retention_days"]))
            except Exception:
                pass
    return c


def save_bb_cfg(cfg):
    c = load_bb_cfg()
    c.update({k: cfg[k] for k in ("enabled", "max_mb", "retention_days") if k in cfg})
    p = _cfg_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(c, indent=2), encoding="utf-8")
    return c


def project_id(project_root):
    norm = lo.norm(project_root).rstrip("\\")
    return hashlib.sha1(norm.encode("utf-8", errors="replace")).hexdigest()[:12]


def _sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def _is_inside(path, root):
    try:
        rp = os.path.normcase(os.path.realpath(str(path)))
        rr = os.path.normcase(os.path.realpath(str(root))).rstrip("\\")
        return rp == rr or rp.startswith(rr + "\\")
    except Exception:
        return False


def _is_link(path):
    try:
        p = Path(path)
        return p.is_symlink() or bool(os.lstat(path).st_file_attributes & 0x400)
    except Exception:
        return False


def verify_blob(sha):
    """Confirm the saved blob exists in Vault and its bytes match its recorded SHA-256."""
    if not sha:
        return False
    vf = _vault_dir() / f"{sha}.bin"
    if not vf.is_file():
        return False
    try:
        return _sha256_bytes(vf.read_bytes()) == sha
    except Exception:
        return False


def read_blob(sha):
    if not verify_blob(sha):
        return None
    return (_vault_dir() / f"{sha}.bin").read_bytes()


def store_blob(data, max_bytes=None, current_bytes=0):
    """Store bytes content-addressed in Vault; returns (sha, added_bytes, storage_full)."""
    h = _sha256_bytes(data)
    vd = _vault_dir()
    vd.mkdir(parents=True, exist_ok=True)
    vf = vd / f"{h}.bin"
    if vf.exists():
        return h, 0, False
    if max_bytes is not None and (current_bytes + len(data)) > max_bytes:
        return None, 0, True
    tmp = vf.with_suffix(".bin.tmp")
    tmp.write_bytes(data)
    os.replace(tmp, vf)
    return h, len(data), False


def _proj_manifest_path(project_root):
    return _bb_dir() / f"{project_id(project_root)}.json"


def _load_proj_manifest(project_root):
    p = _proj_manifest_path(project_root)
    data = lo.read(p, None)
    if isinstance(data, dict):
        return data
    return {
        "id": project_id(project_root),
        "root": str(Path(project_root).resolve()),
        "name": Path(project_root).resolve().name or str(project_root),
        "created_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "oldest_copy": "",
        "last_scan": "",
        "bytes_used": 0,
        "storage_full": False,
        "missed_windows": [],
        "files": {},          # rel_path -> {"sha", "size", "mtime_ns", "saved_at", "history": [{"sha","t","size"}]}
        "deleted": {},        # rel_path -> {"sha", "size", "deleted_at", "batch_id", "renamed_to": ""}
        "batches": [],        # [{"id", "time", "deleted": [rel...], "changed": [rel...]}]
    }


def _save_proj_manifest(man):
    d = _bb_dir()
    d.mkdir(parents=True, exist_ok=True)
    p = d / f"{man['id']}.json"
    tmp = p.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(man, ensure_ascii=True), encoding="utf-8")
    os.replace(tmp, p)


def publish_summary():
    """Write a safe read-only summary in public\\blackbox.json (never includes secret file contents)."""
    d = _bb_dir()
    out = {"updated_at": time.strftime("%Y-%m-%d %H:%M:%S"), "projects": {}}
    if d.exists():
        for mf in sorted(d.glob("*.json")):
            if mf.name == "restore_journal.json":
                continue
            man = lo.read(mf, None)
            if not isinstance(man, dict) or not man.get("root"):
                continue
            deleted = man.get("deleted") or {}
            del_total = len(deleted)
            del_ok = sum(1 for rec in deleted.values() if verify_blob(rec.get("sha")))
            out["projects"][man["id"]] = {
                "id": man["id"],
                "root": man["root"],
                "name": man.get("name") or Path(man["root"]).name,
                "tracked_files": len(man.get("files") or {}),
                "deleted_count": del_total,
                "recoverable_count": del_ok,
                "oldest_copy": man.get("oldest_copy") or "",
                "last_scan": man.get("last_scan") or "",
                "bytes_used": int(man.get("bytes_used") or 0),
                "storage_full": bool(man.get("storage_full")),
                "missed_windows": list(man.get("missed_windows") or [])[-10:],
                "batches": list(man.get("batches") or [])[-20:],
            }
    pub = _pub_manifest()
    pub.parent.mkdir(parents=True, exist_ok=True)
    tmp = pub.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(out, ensure_ascii=True), encoding="utf-8")
    os.replace(tmp, pub)
    return out


def read_summary():
    return lo.read(_pub_manifest(), {"projects": {}}) or {"projects": {}}


def scan_project(project_root, max_mb=None):
    """Capture starting and updated copies for every ordinary file inside project_root."""
    root = Path(project_root).resolve()
    if not root.is_dir():
        return None
    cfg = load_bb_cfg()
    cap_bytes = int((max_mb if max_mb is not None else cfg["max_mb"]) * 1024 * 1024)
    man = _load_proj_manifest(root)
    now_str = time.strftime("%Y-%m-%d %H:%M:%S")
    now_clock = _dt.datetime.now().strftime("%I:%M %p").lstrip("0")

    seen_rel = {}
    for cur_dir, dirs, files in os.walk(str(root)):
        dirs[:] = [dn for dn in dirs if dn not in SKIP_DIRS and not _is_link(os.path.join(cur_dir, dn)) and _is_inside(os.path.join(cur_dir, dn), root)]
        for fn in files:
            full = os.path.join(cur_dir, fn)
            if _is_link(full) or not _is_inside(full, root):
                continue
            try:
                st = os.stat(full)
            except OSError:
                continue
            if st.st_size > MAX_FILE_BYTES:
                continue
            rel = os.path.relpath(full, str(root))
            seen_rel[rel] = (full, st.st_size, st.st_mtime_ns)

    prev_files = man.get("files") or {}
    deleted = man.get("deleted") or {}
    changed_rels = []
    added_by_sha = {}
    storage_full = False

    for rel, (full, sz, mtime_ns) in seen_rel.items():
        # If file returned after deletion, clear deleted flag
        deleted.pop(rel, None)
        old = prev_files.get(rel)
        if old and old.get("mtime_ns") == mtime_ns and old.get("size") == sz and old.get("sha"):
            continue
        try:
            data = Path(full).read_bytes()
        except OSError:
            continue
        sha, added, full_hit = store_blob(data, max_bytes=cap_bytes, current_bytes=int(man.get("bytes_used") or 0))
        if full_hit:
            storage_full = True
            continue
        man["bytes_used"] = int(man.get("bytes_used") or 0) + added
        added_by_sha[sha] = rel
        if not man.get("oldest_copy"):
            man["oldest_copy"] = now_str
        hist = list((old or {}).get("history") or [])
        if old and old.get("sha") and old.get("sha") != sha:
            hist.append({"sha": old["sha"], "t": old.get("saved_at") or now_str, "size": old.get("size", 0)})
            hist = hist[-20:]
            changed_rels.append(rel)
        prev_files[rel] = {"sha": sha, "size": sz, "mtime_ns": mtime_ns, "saved_at": now_str, "history": hist}

    # Detect disappeared files (deletions or renames)
    missing = [rel for rel in list(prev_files.keys()) if rel not in seen_rel]
    batch_id = time.strftime("%Y%m%d-%H%M%S")
    if missing:
        for rel in missing:
            old = prev_files.pop(rel)
            renamed_to = added_by_sha.get(old.get("sha"), "")
            deleted[rel] = {
                "sha": old.get("sha") or "",
                "size": old.get("size", 0),
                "deleted_at": now_str,
                "clock": now_clock,
                "batch_id": batch_id,
                "renamed_to": renamed_to,
            }
        man["batches"].append({"id": batch_id, "time": now_str, "clock": now_clock, "deleted": missing, "changed": changed_rels})
        man["batches"] = man["batches"][-30:]
    elif changed_rels:
        man["batches"].append({"id": batch_id, "time": now_str, "clock": now_clock, "deleted": [], "changed": changed_rels})
        man["batches"] = man["batches"][-30:]

    man["files"] = prev_files
    man["deleted"] = deleted
    man["last_scan"] = now_str
    man["storage_full"] = storage_full
    _save_proj_manifest(man)
    publish_summary()
    return man


def describe_deletion_recovery(project_root):
    """Build the plain-language preview shown before bringing back deleted files."""
    man = _load_proj_manifest(project_root)
    deleted = man.get("deleted") or {}
    total = len(deleted)
    recoverable = {}
    missing = []
    renamed = {}
    clock = ""
    for rel, rec in deleted.items():
        if not clock and rec.get("clock"):
            clock = rec["clock"]
        if rec.get("renamed_to"):
            renamed[rel] = rec["renamed_to"]
        if verify_blob(rec.get("sha")):
            recoverable[rel] = rec["sha"]
        else:
            missing.append(rel)
    n_ok = len(recoverable)
    if total == 0:
        msg = "No deleted files waiting to be brought back."
        btn = ""
    elif n_ok == total:
        when = f" at {clock}" if clock else ""
        msg = f"{total} files were deleted{when}. Lockout has a copy of each one."
        btn = f"Bring back {n_ok} files" if n_ok != 1 else "Bring back 1 file"
    else:
        msg = f"{total} files were deleted. Lockout has copies of {n_ok}."
        btn = f"Bring back {n_ok} files" if n_ok != 1 else "Bring back 1 file"
    return {
        "project_root": man["root"],
        "project_name": man["name"],
        "deleted_total": total,
        "recoverable_count": n_ok,
        "recoverable": recoverable,
        "missing": missing,
        "renamed": renamed,
        "message": msg,
        "button_label": btn,
        "storage_full": bool(man.get("storage_full")),
        "oldest_copy": man.get("oldest_copy") or "",
    }


def start_restore_journal(project_root, rel_to_sha=None):
    """Create a crash-safe recovery journal before restoring files."""
    preview = describe_deletion_recovery(project_root)
    items = dict(rel_to_sha if rel_to_sha is not None else preview["recoverable"])
    verified = {rel: sha for rel, sha in items.items() if verify_blob(sha)}
    skipped = [rel for rel in items if rel not in verified]
    journal = {
        "id": time.strftime("%Y%m%d-%H%M%S"),
        "project_root": str(Path(project_root).resolve()),
        "started_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "items": verified,
        "completed": [],
        "skipped_bad_hash": skipped,
        "done": False,
    }
    _bb_dir().mkdir(parents=True, exist_ok=True)
    tmp = _journal_path().with_suffix(".json.tmp")
    tmp.write_text(json.dumps(journal, ensure_ascii=True), encoding="utf-8")
    os.replace(tmp, _journal_path())
    return journal


def execute_restore_journal(stop_after=None):
    """Run (or resume) the crash-safe recovery journal. Preserves all newer files on disk.
    stop_after: tests only, interrupts mid-restore to prove idempotent resume on restart."""
    jp = _journal_path()
    if not jp.exists():
        return {"ok": True, "restored": 0, "remaining": 0, "done": True, "skipped": []}
    j = lo.read(jp, None)
    if not isinstance(j, dict) or j.get("done"):
        return {"ok": True, "restored": 0, "remaining": 0, "done": True, "skipped": []}

    root = Path(j["project_root"]).resolve()
    done_set = set(j.get("completed") or [])
    items = j.get("items") or {}
    skipped = list(j.get("skipped_bad_hash") or [])
    restored_now = 0

    for rel, sha in items.items():
        if rel in done_set:
            continue
        if stop_after is not None and restored_now >= stop_after:
            # Persist partial progress and return interrupted state
            j["completed"] = sorted(done_set)
            j["skipped_bad_hash"] = skipped
            tmp = jp.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(j, ensure_ascii=True), encoding="utf-8")
            os.replace(tmp, jp)
            remaining = len(items) - len(done_set) - len([x for x in skipped if x in items])
            return {"ok": True, "restored": restored_now, "total_completed": len(done_set), "remaining": max(0, remaining), "done": False, "skipped": skipped}
        target = root / rel
        if not _is_inside(target.resolve(), root) or any(_is_link(p) for p in (target, *target.parents) if p != root):
            skipped.append(rel)
            continue
        data = read_blob(sha)
        if data is None:
            skipped.append(rel)
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            with target.open("xb") as recovered:
                recovered.write(data)
        except FileExistsError:
            # A file created since planning belongs to the user. Only mark a previous identical restore complete.
            if not target.is_file() or _is_link(target) or hashlib.sha256(target.read_bytes()).hexdigest() != sha:
                skipped.append(rel)
                continue
            done_set.add(rel)
            continue
        done_set.add(rel)
        restored_now += 1
        # Checkpoint every 25 files
        if restored_now % 25 == 0:
            j["completed"] = sorted(done_set)
            tmp = jp.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(j, ensure_ascii=True), encoding="utf-8")
            os.replace(tmp, jp)

    j["completed"] = sorted(done_set)
    j["skipped_bad_hash"] = skipped
    j["done"] = True
    j["finished_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
    tmp = jp.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(j, ensure_ascii=True), encoding="utf-8")
    os.replace(tmp, jp)

    # Update project manifest so restored files leave deleted{} cleanly without touching newer files
    man = _load_proj_manifest(root)
    for rel in done_set:
        rec = (man.get("deleted") or {}).pop(rel, None)
        sha = items.get(rel) or (rec or {}).get("sha") or ""
        fp = root / rel
        if fp.is_file():
            st = fp.stat()
            man["files"][rel] = {"sha": sha, "size": st.st_size, "mtime_ns": st.st_mtime_ns, "saved_at": time.strftime("%Y-%m-%d %H:%M:%S"), "history": []}
    _save_proj_manifest(man)
    publish_summary()
    return {
        "ok": True,
        "restored": restored_now,
        "total_completed": len(done_set),
        "remaining": 0,
        "done": True,
        "skipped": skipped,
    }


def latest_before_after(project_root, rel_path):
    """Return (before_bytes, after_bytes) for a changed file in Black Box history, or (None, None)."""
    man = _load_proj_manifest(project_root)
    rec = (man.get("files") or {}).get(rel_path)
    if not rec:
        return None, None
    hist = rec.get("history") or []
    after = read_blob(rec.get("sha"))
    before = read_blob(hist[-1].get("sha")) if hist else None
    return before, after
