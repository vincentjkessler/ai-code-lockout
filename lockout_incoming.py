"""Check a downloaded copy of a project (from Lovable, Bolt, v0, a friend...) before any of it touches your real files.

1. The zip is opened in its own folder, away from the project. Nothing in it is ever run.
2. Every file is compared: new, changed, and the ones where your own copy is newer than the download.
3. Only the files you tick come in. Locked files still ask you, one exact change at a time. Whatever gets replaced is put aside first,
   and the whole thing can be undone.
"""
import datetime as dt, hashlib, json, os, re, shutil, stat, time, uuid, zipfile
from pathlib import Path
import lockout as lo

HERE = lo.SETTINGS / "downloads"
MAX_FILES, MAX_TOTAL, MAX_ONE = 20000, 1_000_000_000, 200_000_000
SKIP = {".git", "node_modules", "__pycache__", ".venv", "venv", "dist", "build", ".next", ".turbo", ".cache", "target", "__macosx"}
BAD_NAME = re.compile(r'^(con|prn|aux|nul|com\d|lpt\d)(\.|$)|[<>:"|?*\x00-\x1f]|[ .]$', re.I)


class Refused(ValueError):
    pass


def safe_parts(name):
    """The folders and file name of one zip entry, or None when it tries to land somewhere it shouldn't."""
    name = name.replace("\\", "/")
    if name.startswith("/") or re.match(r"^[A-Za-z]:", name):
        return None
    parts = [p for p in name.split("/") if p not in ("", ".")]
    return None if not parts or any(p == ".." or BAD_NAME.search(p) for p in parts) else parts


def open_zip(zip_path):
    """Opens the zip in a fresh folder. -> (folder with the project in it, [names left out])"""
    HERE.mkdir(parents=True, exist_ok=True)
    for old in HERE.glob("open-*"):                       # copies opened more than a day ago
        if time.time() - old.stat().st_mtime > 86400:
            shutil.rmtree(old, ignore_errors=True)
    out = HERE / f"open-{uuid.uuid4().hex[:10]}"
    left, total, n = [], 0, 0
    try:
        with zipfile.ZipFile(zip_path) as z:
            items = [i for i in z.infolist() if not i.is_dir()]
            if len(items) > MAX_FILES:
                raise Refused(f"This zip holds {len(items)} files. Lockout checks up to {MAX_FILES}.")
            out.mkdir()
            for i in items:
                parts = safe_parts(i.filename)
                if parts and SKIP & {p.lower() for p in parts[:-1]}:
                    continue                              # things a project can rebuild
                if not parts or stat.S_ISLNK(i.external_attr >> 16) or i.flag_bits & 1 or i.file_size > MAX_ONE:
                    left.append(i.filename[:120]); continue
                dest = out.joinpath(*parts)
                dest.parent.mkdir(parents=True, exist_ok=True)
                size = 0
                with z.open(i) as src, open(dest, "xb") as f:
                    while chunk := src.read(1 << 20):     # counts what really comes out, not what the zip claims
                        size += len(chunk); total += len(chunk)
                        if size > MAX_ONE or total > MAX_TOTAL:
                            raise Refused("This zip unpacks to far more than it should. It was not opened.")
                        f.write(chunk)
                try:
                    t = time.mktime(i.date_time + (0, 0, -1)); os.utime(dest, (t, t))
                except (ValueError, OverflowError):
                    pass
                n += 1
    except zipfile.BadZipFile:
        shutil.rmtree(out, ignore_errors=True); raise Refused("That isn't a zip file Lockout can open.")
    except (Refused, OSError, RuntimeError, NotImplementedError) as e:
        shutil.rmtree(out, ignore_errors=True)
        raise e if isinstance(e, Refused) else Refused(f"The zip couldn't be opened safely ({type(e).__name__}).")
    if not n:
        shutil.rmtree(out, ignore_errors=True); raise Refused("There's nothing in that zip to check.")
    top = out
    while len(kids := list(top.iterdir())) == 1 and kids[0].is_dir() and kids[0].name.lower() not in ("src", "app", "public", "pages", "lib"):
        top = kids[0]                                     # "my-shop-main/..." is only a wrapper
    return top, left


def _bytes(p):
    with open(p, "rb") as f:
        return f.read()


def _same(a, b):
    """Windows and Mac end their lines differently. That alone is not a change."""
    return a == b or (b"\0" not in a[:8000] and b"\0" not in b[:8000] and a.replace(b"\r\n", b"\n") == b.replace(b"\r\n", b"\n"))


def walk(root):
    for d, dirs, files in os.walk(root):
        dirs[:] = sorted(x for x in dirs if x.lower() not in SKIP and not os.path.islink(os.path.join(d, x)))
        for f in sorted(files):
            yield os.path.relpath(os.path.join(d, f), root)


def inside(root, rel):
    """The real place this file would land, or None when a folder link would take it out of the project."""
    f = os.path.join(root, rel)
    real, base = lo.norm(os.path.realpath(f)), lo.norm(os.path.realpath(root)).rstrip(os.sep) + os.sep
    return f if real.startswith(base) else None


def compare(source, project):
    """source: a zip or an already opened folder. Nothing in the project changes."""
    project = os.path.abspath(project)
    if not os.path.isdir(project):
        raise Refused("That project folder isn't there.")
    top, left = (Path(source), []) if os.path.isdir(source) else open_zip(source)
    locked = {lo.norm(e["path"]): e for e in lo.locks().values()}
    rows, same, have = [], 0, set()
    for rel in walk(top):
        have.add(rel.lower())
        src, mine = os.path.join(top, rel), inside(project, rel)
        if not mine:
            left.append(rel); continue
        private = lo.is_secret_name(rel)
        row = {"rel": rel, "private": private, "locked": lo.norm(mine) in locked, "newer_here": False}
        if not os.path.exists(mine):
            rows.append({**row, "what": "new"}); continue
        try:
            if _same(_bytes(src), _bytes(mine)):
                same += 1; continue
        except OSError:
            left.append(rel); continue
        row["newer_here"] = os.path.getmtime(mine) > os.path.getmtime(src) + 120
        rows.append({**row, "what": "changed"})
    only = [r for r in walk(project) if r.lower() not in have]
    return {"source": str(source), "folder": str(top), "project": project, "rows": rows, "same": same, "only_here": only, "left_out": left,
            "different_project": same == 0 and not [r for r in rows if r["what"] == "changed"] and len(only) > 3}


def wants(row):
    """Ticked to begin with: ordinary new and changed files. Not your private settings, and not where your own copy is newer."""
    return not row["private"] and not row["newer_here"]


def says(row):
    if row["private"]:
        return "Holds private settings. Keep your own."
    if row["newer_here"]:
        return "Your copy is newer. Bringing this in would undo that work."
    if row["what"] == "new":
        return "New file"
    return "Changed. Locked, so it will ask you." if row["locked"] else "Changed"


def in_words(c):
    new, ch = [r for r in c["rows"] if r["what"] == "new"], [r for r in c["rows"] if r["what"] == "changed"]
    newer = [r for r in ch if r["newer_here"]]
    out = [f"{len(new)} new file(s), {len(ch)} changed, {c['same']} the same. Nothing was brought in."]
    if c["different_project"]:
        out.append("Nothing in this download matches this project. Is it the right one?")
    if newer:
        out.append(f"In {len(newer)} file(s) your own copy is newer. Bringing those in would undo that work:")
        out += ["  - " + r["rel"] for r in newer[:12]]
    out += [f"{'NEW' if r['what'] == 'new' else 'CHANGED'}  {r['rel']}" + ("  (locked)" if r["locked"] else "") + ("  (private settings)" if r["private"] else "") for r in c["rows"][:60]]
    if c["only_here"]:
        out.append(f"{len(c['only_here'])} file(s) are only in your project. They stay.")
    if c["left_out"]:
        out.append(f"{len(c['left_out'])} item(s) in the download were unsafe or unreadable and were left out.")
    return "\n".join(out)


def _write(path, data):
    tmp = path + f".aicl-{uuid.uuid4().hex[:6]}"
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, path)


def bring_in(c, rels):
    """Only these files. -> {"done": [...], "asked": [...], "problems": [(file, why)], "aside": folder or ""}"""
    rows = {r["rel"]: r for r in c["rows"]}
    aside = HERE / ("replaced-" + dt.datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:4])
    out, log = {"done": [], "asked": [], "problems": [], "aside": ""}, []
    locked = {lo.norm(e["path"]) for e in lo.locks().values()}
    for rel in rels:
        if rel not in rows:
            continue
        src, mine = os.path.join(c["folder"], rel), inside(c["project"], rel)
        try:
            if not mine:
                raise OSError("a folder link would take it out of the project")
            data = _bytes(src)
            if lo.norm(mine) in locked:                  # stays locked: an ordinary amber popup with exactly this change
                try:
                    text = data.decode("utf-8-sig")
                except UnicodeDecodeError:
                    out["problems"].append((rel, "It's locked and isn't text. Unlock it first if you want it.")); continue
                lo.propose_edit(mine, None, text.replace("\r\n", "\n"), "You", f"Bring in {rel} from {os.path.basename(c['source'])}", wait=0)
                out["asked"].append(rel); continue
            was = os.path.exists(mine)
            if was:
                old = aside / rel; old.parent.mkdir(parents=True, exist_ok=True); shutil.copy2(mine, old)
            os.makedirs(os.path.dirname(mine), exist_ok=True)
            _write(mine, data)
            log.append({"rel": rel, "was": was, "sha": hashlib.sha256(data).hexdigest()}); out["done"].append(rel)
        except OSError as e:
            out["problems"].append((rel, str(e.strerror or e)))
    if log:
        aside.mkdir(parents=True, exist_ok=True)
        (aside / "_lockout.json").write_text(json.dumps({"project": c["project"], "files": log, "from": os.path.basename(c["source"])}), encoding="utf-8")
        out["aside"] = str(aside)
    return out


def undo(aside):
    """Puts back what bring_in replaced. Files you changed since then are left alone. -> (put back, left alone)"""
    aside = Path(aside); d = json.loads((aside / "_lockout.json").read_text(encoding="utf-8"))
    back, kept = [], []
    for e in d["files"]:
        mine = inside(d["project"], e["rel"])
        try:
            if not mine or not os.path.exists(mine) or hashlib.sha256(_bytes(mine)).hexdigest() != e["sha"]:
                kept.append(e["rel"]); continue
            if e["was"]:
                _write(mine, _bytes(aside / e["rel"])); shutil.copystat(aside / e["rel"], mine)      # it's as old as it was, too
            else:
                new = aside / "_came-in" / e["rel"]; new.parent.mkdir(parents=True, exist_ok=True); shutil.move(mine, new)
            back.append(e["rel"])
        except OSError:
            kept.append(e["rel"])
    return back, kept


def zips(limit=60):
    """Zip files in Downloads and on the Desktop, newest first."""
    home, out = Path(os.environ.get("AICL_HOME") or Path.home()), []
    for d in (home / "Downloads", home / "Desktop", home / "OneDrive" / "Desktop", home / "OneDrive" / "Downloads"):
        try:
            out += [p for p in d.iterdir() if p.suffix.lower() == ".zip" and p.is_file()]
        except OSError:
            pass
    return sorted(out, key=lambda p: p.stat().st_mtime, reverse=True)[:limit]
