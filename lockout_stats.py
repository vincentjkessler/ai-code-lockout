"""AI Code Lockout: User Statistics & Estimated Human Time Saved.

Tracks all-time, 7-day, and today's protection metrics across every project and every AI,
backfilling automatically and idempotently from public\\log.txt, public\\court.log,
public\\request_trail.jsonl, and Guard state (locks, seals, permanent color series_counts).
"""
import datetime as _dt, hashlib, json, os, re, time
from pathlib import Path

import lockout as lo

DEFAULT_WEIGHTS = {
    "caught_edit": 25.0,       # stopped an unauthorized edit and restored the locked copy
    "tamper_blocked": 35.0,    # caught lock stripping, link swap, or chat log rewrite
    "referee_auto": 4.0,       # rival AI referee handled a check without interrupting the user
    "popup_saved": 1.5,        # bundled request or quiet autopilot avoided an extra popup
    "rewind_recovery": 45.0,   # restored a saved feature, project, or Black Box backup
    "secret_protected": 60.0,  # kept a password / .env private key hidden from AIs
    "broken_caught": 20.0,     # caught a broken feature check right after an edit
    "exact_edit": 5.0,         # applied an exact-line change while keeping the file locked
}

WEIGHT_LABELS = {
    "caught_edit": "Mistake stopped and file put back",
    "tamper_blocked": "Protection tamper attempt blocked",
    "referee_auto": "Review handled by a second AI",
    "popup_saved": "Extra popup avoided (bundles & Quiet Autopilot)",
    "rewind_recovery": "Saved copy brought back",
    "secret_protected": "Password / private key shielded",
    "broken_caught": "Broken feature caught right after an edit",
    "exact_edit": "Exact-line edit applied safely",
}

_CACHE = {"ts": 0.0, "root": "", "summary": None}


def _stats_path():
    return lo.PUBLIC / "stats.json"


def _weights_path():
    return lo.SETTINGS / "stats_weights.json"


def load_weights():
    w = dict(DEFAULT_WEIGHTS)
    raw = lo.read(_weights_path(), {}) or {}
    for k, default_v in DEFAULT_WEIGHTS.items():
        if k in raw:
            try:
                val = float(raw[k])
                if 0.0 <= val <= 480.0:
                    w[k] = val
            except Exception:
                pass
    return w


def save_weights(weights):
    clean = {}
    for k, default_v in DEFAULT_WEIGHTS.items():
        try:
            v = float(weights.get(k, default_v))
            clean[k] = max(0.0, min(480.0, round(v, 2)))
        except Exception:
            clean[k] = default_v
    p = _weights_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(clean, indent=2), encoding="utf-8")
    _CACHE["ts"] = 0.0
    return clean


def format_duration_human(minutes):
    """Turn a minute count into a clean everyday duration ('45 min', '3h 15m', '2d 4h')."""
    try:
        m = float(minutes or 0)
    except Exception:
        m = 0.0
    if m <= 0:
        return "0 min"
    if m < 1.0:
        return "1 min"
    total_m = int(round(m))
    if total_m < 60:
        return f"{total_m} min"
    hrs, rem_m = divmod(total_m, 60)
    if hrs < 24:
        return f"{hrs}h {rem_m}m" if rem_m else f"{hrs}h"
    days, rem_h = divmod(hrs, 24)
    return f"{days}d {rem_h}h" if rem_h else f"{days}d"


def _empty_store():
    return {
        "version": 1,
        "log_cursor": {"size": 0, "lines": 0},
        "court_cursor": {"size": 0, "lines": 0},
        "seen_hashes": [],
        "events": [],
    }


def _load_store():
    st = lo.read(_stats_path(), None)
    if not isinstance(st, dict) or not isinstance(st.get("events"), list):
        return _empty_store()
    st.setdefault("log_cursor", {"size": 0, "lines": 0})
    st.setdefault("court_cursor", {"size": 0, "lines": 0})
    st.setdefault("seen_hashes", [])
    return st


def _save_store(st):
    try:
        p = _stats_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        # Keep hash dedup set bounded to recent 10,000 entries and events to 10,000
        if len(st.get("seen_hashes") or []) > 10000:
            st["seen_hashes"] = st["seen_hashes"][-10000:]
        if len(st.get("events") or []) > 10000:
            st["events"] = st["events"][-10000:]
        tmp = p.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(st, ensure_ascii=True), encoding="utf-8")
        os.replace(tmp, p)
    except Exception:
        pass


def _parse_date(stamp_str):
    s = str(stamp_str or "").strip()
    if len(s) >= 19:
        try:
            return _dt.datetime.strptime(s[:19], "%Y-%m-%d %H:%M:%S")
        except Exception:
            pass
    if len(s) >= 10:
        try:
            return _dt.datetime.strptime(s[:10], "%Y-%m-%d")
        except Exception:
            pass
    return _dt.datetime.now()


def _extract_path(body):
    m = re.search(r"(?i)([a-z]:\\[^\r\n|<>\"']+?)(?=(?:,\s*[a-z]:\\)|\s{2,}|\s+\(|;\s|$)", body or "")
    return m.group(1).strip() if m else ""


def _extract_ai(body):
    m = re.search(r"\(by\s+([^:;\r\n)]+)", body or "")
    if not m:
        return ""
    who = re.sub(r"\s*\(.*?\)\s*", "", m.group(1)).strip()
    return who[:32]


def _project_name_from_path(path):
    if not path:
        return "All Projects"
    try:
        _, name = lo.project_of_path(path)
        return name or os.path.basename(os.path.dirname(path)) or "Project"
    except Exception:
        return os.path.basename(os.path.dirname(path)) or "Project"


def _add_event(st, seen_set, kind, dt_obj, project="", ai="", count=1, dedup_key=""):
    if dedup_key:
        h = hashlib.sha1(dedup_key.encode("utf-8", errors="replace")).hexdigest()[:16]
        if h in seen_set:
            return False
        seen_set.add(h)
        st["seen_hashes"].append(h)
    st["events"].append({
        "t": dt_obj.strftime("%Y-%m-%d %H:%M:%S"),
        "kind": str(kind),
        "project": str(project or "All Projects"),
        "ai": str(ai or ""),
        "count": max(1, int(count or 1)),
    })
    return True


def record_event(kind, project="", ai="", count=1, when=None, dedup_key=""):
    """Explicitly record a stats event (used by Quiet Autopilot, bundled approvals, Black Box, etc.)."""
    st = _load_store()
    seen = set(st.get("seen_hashes") or [])
    dt_obj = when if isinstance(when, _dt.datetime) else _dt.datetime.now()
    added = _add_event(st, seen, kind, dt_obj, project=project, ai=ai, count=count, dedup_key=dedup_key)
    if added:
        _save_store(st)
        _CACHE["ts"] = 0.0
    return added


def sync_from_logs():
    """Backfill and incrementally sync stats from log.txt and court.log (100% idempotent)."""
    st = _load_store()
    seen = set(st.get("seen_hashes") or [])
    dirty = False

    # 1. Guard activity log (public\log.txt)
    log_f = lo.PUBLIC / "log.txt"
    if log_f.exists():
        try:
            raw_lines = log_f.read_text(encoding="utf-8-sig", errors="replace").splitlines()
            sz = log_f.stat().st_size
        except Exception:
            raw_lines, sz = [], 0
        cur = st.get("log_cursor") or {"size": 0, "lines": 0}
        start_i = cur.get("lines", 0) if sz >= cur.get("size", 0) else 0
        for idx, line in enumerate(raw_lines[start_i:], start=start_i):
            stamp, _, body = line.partition("  ")
            if not body:
                continue
            dt_obj = _parse_date(stamp)
            path = _extract_path(body)
            proj = _project_name_from_path(path)
            ai = _extract_ai(body)
            dk = f"log|{idx}|{line[:180]}"
            if body.startswith("CAUGHT "):
                dirty |= _add_event(st, seen, "caught_edit", dt_obj, proj, ai or "Unknown AI", 1, dk)
            elif body.startswith("TAMPER "):
                dirty |= _add_event(st, seen, "tamper_blocked", dt_obj, proj, ai or "Unknown AI", 1, dk)
            elif body.startswith("EDITED "):
                dirty |= _add_event(st, seen, "exact_edit", dt_obj, proj, ai, 1, dk)
            elif body.startswith("REWOUND ") or body.startswith("UNDONE ") or body.startswith("RESTORED "):
                dirty |= _add_event(st, seen, "rewind_recovery", dt_obj, proj, ai or "You", 1, dk)
            elif body.startswith("BROKEN FEATURE "):
                dirty |= _add_event(st, seen, "broken_caught", dt_obj, proj, ai, 1, dk)
            elif body.startswith("LOCKED ") and (".env" in body.lower() or "secret" in body.lower()):
                dirty |= _add_event(st, seen, "secret_protected", dt_obj, proj, ai, 1, dk)
            elif body.startswith("ASKS TO UNLOCK ") or body.startswith("ASKS TO LOCK "):
                # Bundled multi-file requests save (N - 1) popups
                n_paths = len(re.findall(r"(?i)[a-z]:\\", body.split("(by ", 1)[0]))
                if n_paths > 1:
                    dirty |= _add_event(st, seen, "popup_saved", dt_obj, proj, ai, n_paths - 1, dk + "|bundle")
            elif "Quiet Autopilot" in body:
                dirty |= _add_event(st, seen, "popup_saved", dt_obj, proj, ai, 1, dk + "|quiet")
            elif body.startswith("RELOCKED (task lease)") or body.startswith("RELOCKED (idle)"):
                dirty |= _add_event(st, seen, "popup_saved", dt_obj, proj, ai, 1, dk + "|auto_relock")
        if sz != cur.get("size") or len(raw_lines) != cur.get("lines"):
            st["log_cursor"] = {"size": sz, "lines": len(raw_lines)}
            dirty = True

    # 2. Second-AI review log (public\court.log)
    court_f = lo.PUBLIC / "court.log"
    if court_f.exists():
        try:
            raw_lines = court_f.read_text(encoding="utf-8-sig", errors="replace").splitlines()
            sz = court_f.stat().st_size
        except Exception:
            raw_lines, sz = [], 0
        cur = st.get("court_cursor") or {"size": 0, "lines": 0}
        start_i = cur.get("lines", 0) if sz >= cur.get("size", 0) else 0
        for idx, line in enumerate(raw_lines[start_i:], start=start_i):
            stamp, _, body = line.partition(" · ")
            if not body:
                continue
            parts = [p.strip() for p in body.split(" · ")]
            if len(parts) < 4:
                continue
            asker = parts[0]
            path = next((p for p in parts[1:] if (":\\" in p or "/" in p)), parts[1])
            verdict = next((p.upper() for p in parts[2:] if p.upper() in ("YES", "NO", "UNSURE")), "")
            dt_obj = _parse_date(stamp)
            proj = _project_name_from_path(path)
            dk = f"court|{idx}|{line[:180]}"
            if verdict in ("YES", "NO"):
                dirty |= _add_event(st, seen, "referee_auto", dt_obj, proj, asker, 1, dk)
            if verdict == "NO":
                dirty |= _add_event(st, seen, "referee_blocked", dt_obj, proj, asker, 1, dk + "|no")
            elif verdict == "YES":
                dirty |= _add_event(st, seen, "referee_approved", dt_obj, proj, asker, 1, dk + "|yes")
        if sz != cur.get("size") or len(raw_lines) != cur.get("lines"):
            st["court_cursor"] = {"size": sz, "lines": len(raw_lines)}
            dirty = True

    if dirty:
        _save_store(st)
    return st


def summary(now=None, sync=True):
    """Compute Today, Last 7 Days, All-Time, Per-Project, and Per-AI stats with Human Time Saved."""
    st = sync_from_logs() if sync else _load_store()
    weights = load_weights()
    now_dt = now if isinstance(now, _dt.datetime) else _dt.datetime.now()
    today_str = now_dt.strftime("%Y-%m-%d")
    week_cutoff = (now_dt - _dt.timedelta(days=7)).strftime("%Y-%m-%d %H:%M:%S")

    counts_all = {k: 0 for k in DEFAULT_WEIGHTS}
    counts_week = {k: 0 for k in DEFAULT_WEIGHTS}
    counts_today = {k: 0 for k in DEFAULT_WEIGHTS}
    projects = {}
    ais = {}

    def proj_rec(name):
        return projects.setdefault(name, {
            "name": name, "minutes_saved": 0.0, "caught": 0, "popups_saved": 0,
            "recoveries": 0, "referee_auto": 0,
            "green": 0, "amber": 0, "red": 0, "blue": 0, "violet": 0,
        })

    def ai_rec(name):
        return ais.setdefault(name, {
            "name": name, "clean": 0, "caught": 0, "referee_rejected": 0, "total": 0, "clean_rate": 100,
        })

    for ev in st.get("events") or []:
        kind = ev.get("kind", "")
        cnt = int(ev.get("count") or 1)
        ts = str(ev.get("t") or "")
        proj = str(ev.get("project") or "All Projects")
        ai = str(ev.get("ai") or "").strip()

        if kind in weights:
            mins = weights[kind] * cnt
            counts_all[kind] += cnt
            if ts >= week_cutoff:
                counts_week[kind] += cnt
            if ts[:10] == today_str:
                counts_today[kind] += cnt
            pr = proj_rec(proj)
            pr["minutes_saved"] += mins
            if kind in ("caught_edit", "tamper_blocked", "broken_caught"):
                pr["caught"] += cnt
            elif kind == "popup_saved":
                pr["popups_saved"] += cnt
            elif kind == "rewind_recovery":
                pr["recoveries"] += cnt
            elif kind == "referee_auto":
                pr["referee_auto"] += cnt

        if ai and ai.lower() not in ("you", "the user", "seal what works", "feature seal", "task lease"):
            ar = ai_rec(ai)
            if kind in ("exact_edit", "referee_approved"):
                ar["clean"] += cnt
                ar["total"] += cnt
            elif kind in ("caught_edit", "tamper_blocked", "broken_caught"):
                ar["caught"] += cnt
                ar["total"] += cnt
            elif kind == "referee_blocked":
                ar["referee_rejected"] += cnt
                ar["total"] += cnt

    # Merge live Guard state (permanent per-project color series counters, locks, seals)
    gstate = lo.state() or {}
    sc = gstate.get("series_counts") or {}
    for rec in sc.values():
        if not isinstance(rec, dict):
            continue
        pname = str(rec.get("name") or os.path.basename(str(rec.get("path") or "")) or "Project")
        pr = proj_rec(pname)
        for col in lo.SERIES_ORDER:
            pr[col] = max(int(pr.get(col, 0)), int(rec.get(col, 0)))

    for ar in ais.values():
        tot = max(1, ar["total"])
        ar["clean_rate"] = int(round(100.0 * ar["clean"] / tot))

    calc_mins = lambda c: round(sum(c[k] * weights[k] for k in weights), 1)
    all_mins = calc_mins(counts_all)
    week_mins = calc_mins(counts_week)
    today_mins = calc_mins(counts_today)

    out = {
        "all_time_minutes": all_mins,
        "week_minutes": week_mins,
        "today_minutes": today_mins,
        "all_time_text": format_duration_human(all_mins),
        "week_text": format_duration_human(week_mins),
        "today_text": format_duration_human(today_mins),
        "counts_all": counts_all,
        "counts_week": counts_week,
        "counts_today": counts_today,
        "weights": weights,
        "projects": projects,
        "ais": ais,
        "locked_files": len(gstate.get("locks") or {}),
        "saved_copies": len(gstate.get("seals") or {}),
        "mistakes_stopped": counts_all["caught_edit"] + counts_all["tamper_blocked"] + counts_all["broken_caught"],
        "reviews_handled": counts_all["referee_auto"],
        "popups_saved": counts_all["popup_saved"],
        "recoveries": counts_all["rewind_recovery"],
    }
    _CACHE.update(ts=time.time(), root=str(lo.ROOT), summary=out)
    return out


def quick_summary(max_age=5.0):
    if _CACHE["summary"] is not None and _CACHE["root"] == str(lo.ROOT) and (time.time() - _CACHE["ts"]) < max_age:
        return _CACHE["summary"]
    return summary()


def how_calculated_text(sm=None):
    sm = sm or summary()
    w = sm["weights"]
    c = sm["counts_all"]
    lines = [
        f"Estimated Human Time Saved: {sm['all_time_text']} all-time ({sm['week_text']} this week · {sm['today_text']} today)",
        "",
        "How Lockout adds this up (you can change any minute estimate below):",
    ]
    for k, label in WEIGHT_LABELS.items():
        n = c.get(k, 0)
        wt = w.get(k, DEFAULT_WEIGHTS[k])
        sub = format_duration_human(n * wt)
        lines.append(f"• {n} × {wt:g} min = {sub}  —  {label}")
    return "\n".join(lines)
