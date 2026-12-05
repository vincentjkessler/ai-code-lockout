"""AI Code Lockout: Step-by-Step Request Trail ("See what happened" & "Copy support details").

Every important request keeps a plain-language, timestamped record under the same project
color & number (e.g. Amber #1), even if a popup reopens or the app restarts:
  created -> shown -> referee_started / referee_done -> input_received -> pipe_reply / pipe_error -> applied / already_applied / conflict / denied / snoozed

Privacy: support details NEVER include file contents, secret values (.env / API keys), or chat text.
"""
import datetime as _dt, json, os, re, time
from pathlib import Path

import lockout as lo

TRAIL_PUBLIC = lambda: lo.PUBLIC / "request_trail.jsonl"
TRAIL_LOCAL = lambda: lo.ROOT / "secret" / "approver_trail.jsonl"

STEP_LABELS = {
    "created": "Request created",
    "shown": "Popup shown on screen",
    "referee_started": "Second AI started checking",
    "referee_done": "Second AI finished checking",
    "input_received": "Lockout received your answer",
    "pipe_sent": "Sent answer to Windows protection",
    "pipe_reply": "Windows protection answered",
    "pipe_error": "Couldn't reach Windows protection",
    "applied": "Change written to file",
    "already_applied": "Change was already written safely",
    "conflict": "File changed since you reviewed it",
    "unlocked": "File opened for changes",
    "locked": "File locked",
    "sealed": "Working copy saved",
    "rewound": "Earlier copy brought back",
    "denied": "Request turned down",
    "snoozed": "Hidden for later",
    "expired": "Request timed out with no answer",
}

_SECRET_PATTERNS = [
    re.compile(r"(?i)\b(?:sk|pk|rk)_(?:live|test)_[A-Za-z0-9_\-]{6,}\b"),
    re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{10,}\b"),
    re.compile(r"\bAIza[0-9A-Za-z_\-]{12,}\b"),
    re.compile(r"(?i)\b(?:api[_\-]?key|secret|token|password|passwd|auth)\s*[:=]\s*[^\s,;\"']+"),
    re.compile(r"-----BEGIN [A-Z0-9 ]+-----.*?-----END [A-Z0-9 ]+-----", re.S),
]


def redact_private(text):
    """Strip any accidental key, token, or password assignment before storing or copying diagnostics."""
    s = str(text or "")
    for rx in _SECRET_PATTERNS:
        s = rx.sub("[hidden]", s)
    return s.strip()[:260]


def _fmt_clock(ts):
    try:
        t = float(ts)
        return _dt.datetime.fromtimestamp(t).strftime("%I:%M %p").lstrip("0")
    except Exception:
        return ""


def _fmt_iso(ts):
    try:
        return _dt.datetime.fromtimestamp(float(ts)).strftime("%Y-%m-%d %H:%M:%S")
    except Exception:
        return str(ts or "")


def _req_meta(req_or_id):
    if isinstance(req_or_id, dict):
        rid = str(req_or_id.get("id") or req_or_id.get("request_id") or "").strip()
        series = str(req_or_id.get("series") or lo.series_for_kind(req_or_id.get("kind") or "")).lower()
        s_label = lo.SERIES_META.get(series, (series.title(), ""))[0]
        s_num = req_or_id.get("series_num")
        paths = req_or_id.get("paths") or []
        proj_name = req_or_id.get("project_name") or (lo.project_of_path(paths[0])[1] if paths else "Project")
        return {
            "request_id": rid,
            "kind": str(req_or_id.get("kind") or ""),
            "series": series,
            "series_label": s_label,
            "series_num": int(s_num) if s_num else 0,
            "project_name": str(proj_name),
            "files": [os.path.basename(str(p)) for p in paths[:8] if p],
            "by": str(req_or_id.get("by") or ""),
        }
    return {"request_id": str(req_or_id or "").strip(), "kind": "", "series": "", "series_label": "", "series_num": 0, "project_name": "", "files": [], "by": ""}


def _append_jsonl(path, row):
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=True) + "\n")
        return True
    except Exception:
        return False


def record_step(req_or_id, step, detail="", choice="", ok=None, use_pipe=True):
    """Record a single lifecycle step locally (guaranteed) and via Guard pipe when available."""
    meta = _req_meta(req_or_id)
    rid = meta["request_id"]
    if not rid:
        return None
    row = {
        "t": round(time.time(), 3),
        "request_id": rid,
        "step": str(step),
        "detail": redact_private(detail),
        "choice": str(choice or ""),
        "ok": ok,
        "kind": meta["kind"],
        "series": meta["series"],
        "series_num": meta["series_num"],
        "project_name": meta["project_name"],
        "files": meta["files"],
        "by": meta["by"],
    }
    # Always write local fallback first so an immediate crash or pipe failure never loses the click!
    wrote_local = _append_jsonl(TRAIL_LOCAL(), row)
    if use_pipe:
        try:
            r = lo.pipe_call({"action": "trail", "entry": row})
            if not r.get("ok") and not wrote_local:
                _append_jsonl(TRAIL_PUBLIC(), row)
        except Exception:
            if not wrote_local:
                _append_jsonl(TRAIL_PUBLIC(), row)
    elif not wrote_local:
        _append_jsonl(TRAIL_PUBLIC(), row)
    return row


def read_all_steps(limit=800):
    """Load and merge steps from public request_trail.jsonl and local approver_trail.jsonl."""
    rows = []
    seen = set()
    for p in (TRAIL_PUBLIC(), TRAIL_LOCAL()):
        try:
            if not p.exists():
                continue
            lines = p.read_text(encoding="utf-8-sig", errors="replace").splitlines()[-limit:]
        except Exception:
            continue
        for ln in lines:
            ln = ln.strip().lstrip("\ufeff")
            if not ln:
                continue
            try:
                obj = json.loads(ln)
            except Exception:
                continue
            rid = str(obj.get("request_id") or "")
            step = str(obj.get("step") or "")
            if not rid or not step:
                continue
            sig = (rid, step, round(float(obj.get("t") or 0), 1), str(obj.get("detail") or ""))
            if sig in seen:
                continue
            seen.add(sig)
            rows.append(obj)
    rows.sort(key=lambda r: float(r.get("t") or 0))
    return rows


def steps_for_request(req_or_id):
    meta = _req_meta(req_or_id)
    rid = meta["request_id"]
    if not rid:
        return []
    return [r for r in read_all_steps() if str(r.get("request_id")) == rid]


def explain_request_trail(req_or_id):
    """Return plain-language diagnosis of what happened to a request, where it stopped, and what to do next."""
    meta = _req_meta(req_or_id)
    steps = steps_for_request(req_or_id)
    # Fill in any missing metadata from recorded steps
    for r in steps:
        if not meta["series_num"] and r.get("series_num"):
            meta["series_num"] = int(r["series_num"])
        if not meta["series"] and r.get("series"):
            meta["series"] = str(r["series"]).lower()
            meta["series_label"] = lo.SERIES_META.get(meta["series"], (meta["series"].title(), ""))[0]
        if not meta["project_name"] and r.get("project_name"):
            meta["project_name"] = str(r["project_name"])
        if not meta["files"] and r.get("files"):
            meta["files"] = list(r["files"])
        if not meta["kind"] and r.get("kind"):
            meta["kind"] = str(r["kind"])
        if not meta["by"] and r.get("by"):
            meta["by"] = str(r["by"])

    s_tag = f"{meta['series_label']} #{meta['series_num']}" if meta["series_label"] and meta["series_num"] else (meta["request_id"] or "This request")
    fname = meta["files"][0] if meta["files"] else "the file"
    step_names = [s.get("step") for s in steps]
    last = steps[-1] if steps else None

    if "conflict" in step_names:
        headline = "Your approval reached Lockout, but the file had changed since you reviewed it. Review the new change."
        next_action = "Review the updated change before approving."
    elif "already_applied" in step_names:
        headline = f"Lockout already applied this change to {fname}. You don't need to approve it again."
        next_action = "Close this notice — the file is already updated."
    elif "applied" in step_names:
        headline = f"Lockout received your approval and updated {fname}."
        next_action = "No further action needed."
    elif "unlocked" in step_names:
        headline = f"Lockout received your approval and opened {fname} for changes."
        next_action = "Lockout will lock it again automatically when time is up or the feature is saved."
    elif "locked" in step_names:
        headline = f"Lockout received your approval and locked {fname}."
        next_action = "Future changes will require approval."
    elif "sealed" in step_names:
        headline = "Lockout saved your working copy."
        next_action = "You can bring this copy back anytime from Saved Copies & Bring Back."
    elif "denied" in step_names:
        headline = "You turned this request down. Nothing was changed."
        next_action = "Your file stayed exactly as it was."
    elif "pipe_error" in step_names:
        err_row = next(r for r in reversed(steps) if r.get("step") == "pipe_error")
        why_err = err_row.get("detail") or "Windows protection didn't reply"
        headline = f"Your answer was received, but the change couldn't be completed ({why_err})."
        next_action = "Check that Lockout is watching, then click the button again — retrying is safe."
    elif "input_received" in step_names or "pipe_sent" in step_names:
        headline = "Lockout received your approval. It's checking whether the change went through."
        next_action = "Wait a moment, or approve again — retrying is safe even if Windows already wrote the change."
    elif "snoozed" in step_names:
        headline = "You asked Lockout to hide this request for later. Nothing was approved."
        next_action = "Lockout will show it again when the snooze ends."
    elif "shown" in step_names:
        shown_row = next(r for r in steps if r.get("step") == "shown")
        when = _fmt_clock(shown_row.get("t"))
        headline = f"Lockout showed this request{(' at ' + when) if when else ''}. It has no record of receiving an answer."
        next_action = "Click a button or press your answer key on the popup."
    elif "created" in step_names:
        created_row = steps[0]
        when = _fmt_clock(created_row.get("t"))
        headline = f"Lockout recorded this request{(' at ' + when) if when else ''}, waiting to show the popup."
        next_action = "Press Num / (or click the tray icon) to bring waiting requests to the front."
    else:
        headline = "Lockout has no recorded steps for this request yet."
        next_action = "Check that Lockout is watching in the main window."

    timeline = []
    for s in steps:
        lbl = STEP_LABELS.get(s.get("step"), str(s.get("step") or ""))
        when = _fmt_clock(s.get("t"))
        det = s.get("detail") or ""
        timeline.append(f"{when}  ·  {lbl}" + (f" — {det}" if det else ""))

    return {
        "request_id": meta["request_id"],
        "series_tag": s_tag,
        "project_name": meta["project_name"],
        "files": meta["files"],
        "headline": headline,
        "next_action": next_action,
        "steps": timeline,
        "raw_steps": steps,
        "last_step": last.get("step") if last else "",
        "has_prior_attempt": any(st in step_names for st in ("input_received", "pipe_error", "conflict", "pipe_sent")),
    }


def format_support_details(req_or_id):
    """Build a privacy-safe diagnostic summary for an AI or engineer (no file contents, no secrets, no chats)."""
    info = explain_request_trail(req_or_id)
    lines = [
        "AI Code Lockout — Support Details (private info excluded)",
        f"Request: {info['series_tag']}  (id: {info['request_id'] or 'unknown'})",
        f"Project: {info['project_name'] or 'unknown'}",
        f"Files: {', '.join(info['files']) if info['files'] else '(none)'}",
        f"Status: {info['headline']}",
        f"Last confirmed step: {info['last_step'] or 'none'}",
        "Steps:",
    ]
    if info["raw_steps"]:
        for s in info["raw_steps"]:
            det = redact_private(s.get("detail") or "")
            lines.append(f"  - {_fmt_iso(s.get('t'))}  [{s.get('step')}]" + (f"  {det}" if det else ""))
    else:
        lines.append("  - (no recorded steps yet)")
    return "\n".join(lines)


def recent_requests(limit=25):
    """Return latest unique requests seen in the trail, newest first."""
    by_id = {}
    for r in read_all_steps():
        rid = r.get("request_id")
        if rid:
            by_id[rid] = r
    return sorted(by_id.values(), key=lambda x: float(x.get("t") or 0), reverse=True)[:limit]
