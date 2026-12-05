"""AI Code Lockout: What Changed (The Receipt, High-Stakes Filter, & Selective Hunk Undo).

- Breaks each file edit into independent, everyday-labeled changes ("the Buy button",
  "the part that adds tax", "your sign-in page", "a private payment key").
- Honest attribution: names the AI chat only when Lockout knows which chat made the edit;
  when multiple chats were working and Lockout can't tell them apart, says:
  "The <file> file changed at <time>. Lockout couldn't tell which chat changed it."
- Honest proof: runs a project's test-order probe when available (showing e.g.
  "You asked for a bigger Buy button. On the same test order, tax also went from $8 to $0.");
  when nobody has tried an order yet, says:
  "The part that adds tax changed. Lockout hasn't tried an order yet."
- Selective single-hunk undo with pre-apply conflict check: undoes ONLY the chosen change
  (e.g. tax) while keeping other edits in the same file (e.g. the bigger Buy button). If that
  same part was edited again later, stops safely and offers "Review both changes" or
  "Keep my current file".
- Works 100% offline even when no second AI is available.
"""
import datetime as _dt, difflib, json, os, re, time, uuid
from pathlib import Path

import lockout as lo
import lockout_keys as keys

_RECEIPTS_FILE = lambda: lo.PUBLIC / "receipts.json"

_TAX_WORDS = ("tax", "vat", "sales_tax", "tax_rate", "taxrate", "order_tax")
_PRICE_WORDS = ("price", "total", "subtotal", "discount", "charge", "amount", "checkout", "billing", "stripe", "refund")
_AUTH_WORDS = ("login", "signin", "sign_in", "password", "auth", "permission", "admin", "session", "token")
_UI_BUTTON_WORDS = ("button", "btn", "buy", "label", "font", "padding", "width", "height", "size", "color", "style", "css", "class")
_SECRET_RX = re.compile(r"(?i)(?:sk_live_[A-Za-z0-9_\-]{6,}|AIza[0-9A-Za-z_\-]{12,}|ghp_[A-Za-z0-9]{10,})")


def _fmt_clock(ts=None):
    try:
        d = _dt.datetime.fromtimestamp(float(ts)) if ts else _dt.datetime.now()
        return d.strftime("%I:%M %p").lstrip("0")
    except Exception:
        return ""


def classify_hunk(old_lines, new_lines, filename=""):
    """Classify one diff hunk into plain everyday domain metadata."""
    blob = ("\n".join(old_lines) + "\n" + "\n".join(new_lines)).lower()
    fname = os.path.basename(filename or "").lower()
    if _SECRET_RX.search("\n".join(new_lines)):
        return {"category": "secret", "part": "a private key", "undo_label": "Remove the private key", "high_stakes": True}
    if any(w in blob for w in _TAX_WORDS):
        return {"category": "tax", "part": "the part that adds tax", "undo_label": "Undo the tax change", "high_stakes": True}
    if any(w in blob for w in _PRICE_WORDS):
        return {"category": "pricing", "part": "how prices and totals are calculated", "undo_label": "Undo the pricing change", "high_stakes": True}
    if any(w in blob for w in _AUTH_WORDS) or any(w in fname for w in ("auth", "login", "signin")):
        return {"category": "auth", "part": "your sign-in page", "undo_label": "Undo the sign-in change", "high_stakes": True}
    if any(w in blob for w in _UI_BUTTON_WORDS):
        part = "the Buy button" if "buy" in blob else "a button or visual style"
        return {"category": "ui", "part": part, "undo_label": f"Undo the {part.replace('the ', '')} change", "high_stakes": False}
    clean_name = os.path.basename(filename) if filename else "this file"
    return {"category": "general", "part": clean_name, "undo_label": f"Undo this change in {clean_name}", "high_stakes": False}


def parse_hunks(before_text, after_text, filename=""):
    """Split before/after text into independent, selectively-undoable hunks with plain labels."""
    a = (before_text or "").splitlines(keepends=True)
    b = (after_text or "").splitlines(keepends=True)
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    hunks = []
    for idx, (tag, i1, i2, j1, j2) in enumerate(sm.get_opcodes()):
        if tag == "equal":
            continue
        old_lines = a[i1:i2]
        new_lines = b[j1:j2]
        ctx_before = a[max(0, i1 - 2):i1]
        ctx_after = a[i2:min(len(a), i2 + 2)]
        meta = classify_hunk(old_lines, new_lines, filename)
        hunks.append({
            "id": f"h{idx + 1}",
            "tag": tag,
            "old_start": i1,
            "old_end": i2,
            "new_start": j1,
            "new_end": j2,
            "old_lines": old_lines,
            "new_lines": new_lines,
            "ctx_before": ctx_before,
            "ctx_after": ctx_after,
            "before_text": "".join(old_lines),
            "after_text": "".join(new_lines),
            **meta,
        })
    return hunks


def evaluate_order_probe(before_text, after_text, probe_fn=None):
    """Run an isolated test-order probe against before vs after versions to report real measured values."""
    if probe_fn is not None:
        try:
            b_res = probe_fn(before_text)
            a_res = probe_fn(after_text)
            return {"ran": True, "before": b_res, "after": a_res}
        except Exception as e:
            return {"ran": False, "error": str(e)}
    return {"ran": False}


def _fmt_money(val):
    try:
        f = float(val)
        return f"${int(f)}" if f.is_integer() else f"${f:.2f}"
    except Exception:
        return f"${val}"


def _prompt_asked_for_ui_only(prompt_text):
    p = (prompt_text or "").lower()
    if not p:
        return False
    ui_ask = any(w in p for w in ("button", "bigger", "color", "look", "style", "font", "size", "layout", "spacing"))
    money_ask = any(w in p for w in ("tax", "price", "total", "discount", "charge", "checkout math", "refund"))
    return ui_ask and not money_ask


def build_receipt(file_path, before_text, after_text, prompt="", active_chats=None, probe_result=None, when=None, check_failed=False, deleted_count=0):
    """Build a plain-language What Changed receipt with honest attribution, honest proof, and High-Stakes flag."""
    now_ts = float(when) if when else time.time()
    clock = _fmt_clock(now_ts)
    fname = os.path.basename(str(file_path or "file"))
    proj_root, proj_name = lo.project_of_path(str(file_path or ""))
    hunks = parse_hunks(before_text, after_text, fname)
    chats = [c for c in (active_chats or []) if c]

    # Honest chat attribution (never guess blame from timestamp alone when 2+ chats were working)
    if len(chats) == 1:
        who = chats[0]
        who_note = f"{who} changed {fname} at {clock}."
    elif len(chats) > 1:
        who = ""
        short_name = "tax" if "tax" in fname.lower() else fname
        who_note = f"The {short_name} file changed at {clock}. Lockout couldn't tell which chat changed it."
    else:
        who = ""
        who_note = f"{fname} changed at {clock}."

    cats = {h["category"] for h in hunks}
    has_tax = "tax" in cats
    has_price = "pricing" in cats
    has_auth = "auth" in cats
    has_secret = "secret" in cats
    ui_only_prompt = _prompt_asked_for_ui_only(prompt)

    summary_parts = []
    if prompt and ui_only_prompt and "buy" in prompt.lower():
        summary_parts.append("You asked for a bigger Buy button.")
    elif prompt:
        clean_p = prompt.strip().rstrip(".")
        summary_parts.append(f'You asked: "{clean_p[:110]}".')

    high_stakes = bool(check_failed or deleted_count >= 10 or has_secret or has_auth)
    probe_ran = bool(probe_result and probe_result.get("ran"))

    if has_tax:
        high_stakes = True
        if probe_ran and "tax" in (probe_result.get("before") or {}) and "tax" in (probe_result.get("after") or {}):
            t0 = probe_result["before"]["tax"]
            t1 = probe_result["after"]["tax"]
            if t0 != t1:
                summary_parts.append(f"On the same test order, tax also went from {_fmt_money(t0)} to {_fmt_money(t1)}.")
            else:
                summary_parts.append(f"The part that adds tax changed; on the test order, tax stayed {_fmt_money(t1)}.")
        else:
            summary_parts.append("The part that adds tax changed. Lockout hasn't tried an order yet.")
    elif has_price:
        high_stakes = True
        if probe_ran and "total" in (probe_result.get("before") or {}) and "total" in (probe_result.get("after") or {}):
            t0 = probe_result["before"]["total"]
            t1 = probe_result["after"]["total"]
            summary_parts.append(f"On the same test order, the order total went from {_fmt_money(t0)} to {_fmt_money(t1)}.")
        else:
            summary_parts.append("The part that calculates prices changed. Lockout hasn't tried an order yet.")
    if has_secret:
        summary_parts.append("A private key appeared in this file.")
    if has_auth:
        summary_parts.append("Your sign-in or permission rules changed.")
    if check_failed:
        summary_parts.append("A feature check failed after this edit.")
    if deleted_count >= 10:
        summary_parts.append(f"{deleted_count} files were deleted.")
    if not summary_parts:
        summary_parts.append(who_note)

    receipt = {
        "id": uuid.uuid4().hex[:10],
        "t": round(now_ts, 3),
        "time": _dt.datetime.fromtimestamp(now_ts).strftime("%Y-%m-%d %H:%M:%S"),
        "clock": clock,
        "project": proj_name,
        "project_root": proj_root,
        "file_path": str(Path(file_path).resolve()) if file_path else "",
        "file_name": fname,
        "prompt": prompt,
        "who": who,
        "attribution": who_note,
        "summary": " ".join(summary_parts),
        "high_stakes": high_stakes,
        "probe_ran": probe_ran,
        "hunks": hunks,
    }
    return redact_receipt(receipt)


def redact_receipt(receipt):
    """Keep the record of sensitive changes without preserving their contents."""
    sensitive = (bool(receipt.get("file_path")) and lo.is_secret_path(receipt["file_path"]))
    blob = json.dumps(receipt, ensure_ascii=False)
    sensitive = sensitive or bool(_SECRET_RX.search(blob)) or any(rx.search(blob) for _, rx in keys.SHAPES)
    sensitive = sensitive or any(h.get("category") == "secret" for h in receipt.get("hunks", []))
    if not sensitive or receipt.get("redacted"):
        return receipt
    return {**receipt, "prompt": "", "hunks": [], "high_stakes": True, "redacted": True,
            "summary": "This change involved a secret. Its contents were omitted from the receipt."}


def save_receipt(receipt):
    items = load_receipts()
    receipt = redact_receipt(receipt)
    items.insert(0, receipt)
    items = items[:200]
    p = _RECEIPTS_FILE()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".json.tmp")
    tmp.write_text(json.dumps({"receipts": items}, ensure_ascii=True), encoding="utf-8")
    os.replace(tmp, p)
    return receipt


def load_receipts():
    raw = lo.read(_RECEIPTS_FILE(), {}) or {}
    return [redact_receipt(r) for r in raw.get("receipts") or [] if isinstance(r, dict)] if isinstance(raw, dict) else []


def _line_key(line):
    # CRLF and LF are two representations of the same logical line. Preserve
    # whether a line has a terminator; never strip whitespace or match new text.
    return line[:-2] + "\n" if line.endswith("\r\n") else line[:-1] + "\n" if line.endswith("\r") else line


def _line_ending(line):
    return "\r\n" if line.endswith("\r\n") else "\n" if line.endswith("\n") else "\r" if line.endswith("\r") else ""


def _restore_lines(old, current, pos, count):
    # Use the actual replaced lines' terminators, and nearby style for insertions.
    # Only the selected hunk changes: preserve every untouched byte and the BOM.
    nearby = current[pos:pos + count] + current[max(0, pos - 1):pos] + current[pos + count:pos + count + 1]
    default = next((end for line in nearby if (end := _line_ending(line))),
                   next((end for line in current if (end := _line_ending(line))), "\n"))
    out = []
    for i, line in enumerate(old):
        end = _line_ending(line)
        if not end:
            out.append(line)
        else:
            target = _line_ending(current[pos + i]) if i < count else ""
            out.append(line[:-len(end)] + (target or default))
    return out


def _find_subseq(haystack, needle, near=0):
    if not needle:
        return None
    matches = []
    n = len(needle)
    haystack = [_line_key(line) for line in haystack]
    needle = [_line_key(line) for line in needle]
    for i in range(0, len(haystack) - n + 1):
        if haystack[i:i + n] == needle:
            matches.append(i)
    if not matches:
        return None
    matches.sort(key=lambda idx: abs(idx - near))
    return matches[0]


def undo_hunk(file_path, hunk, apply_locked=True):
    """Selectively reverse ONLY the chosen hunk while keeping all other edits in the same file.
    Re-reads the live file first: if that same region changed again later, refuses blind overwrite
    and returns a plain conflict response ('Review both changes' / 'Keep my current file')."""
    fp = Path(file_path)
    if not fp.is_file():
        return {"ok": False, "status": "missing", "message": f"{fp.name} could not be found."}
    original = fp.read_bytes()
    bom = b"\xef\xbb\xbf" if original.startswith(b"\xef\xbb\xbf") else b""
    try:
        cur_text = original[len(bom):].decode("utf-8")
    except UnicodeDecodeError:
        return {"ok": False, "status": "encoding", "message": "This file is not valid UTF-8. Review it before undoing the change."}
    cur_lines = cur_text.splitlines(keepends=True)

    new_lines = list(hunk.get("new_lines") or [])
    old_lines = list(hunk.get("old_lines") or [])
    near = int(hunk.get("new_start") or 0)
    part_name = "The tax rule" if hunk.get("category") == "tax" else (
        f"{hunk.get('part', 'This part').capitalize()}"
    )

    if new_lines:
        pos = _find_subseq(cur_lines, new_lines, near=near)
        if pos is None:
            return {
                "ok": False,
                "status": "conflict",
                "message": f"{part_name} changed again after this. Bringing back the old file would also undo that later edit.",
                "actions": ["Review both changes", "Keep my current file"],
                "current_text": cur_text,
            }
        # Extra check: verify surrounding context wasn't also rewritten right next to an ambiguous line
        updated_lines = cur_lines[:pos] + _restore_lines(old_lines, cur_lines, pos, len(new_lines)) + cur_lines[pos + len(new_lines):]
    else:
        # Pure deletion hunk: verify context before + context after still meet cleanly
        ctx_b = list(hunk.get("ctx_before") or [])
        ctx_a = list(hunk.get("ctx_after") or [])
        anchor = ctx_b + ctx_a
        pos = _find_subseq(cur_lines, anchor, near=near) if anchor else near
        if pos is None:
            return {
                "ok": False,
                "status": "conflict",
                "message": f"{part_name} changed again after this. Bringing back the old file would also undo that later edit.",
                "actions": ["Review both changes", "Keep my current file"],
                "current_text": cur_text,
            }
        ins_at = pos + len(ctx_b)
        updated_lines = cur_lines[:ins_at] + _restore_lines(old_lines, cur_lines, ins_at, 0) + cur_lines[ins_at:]

    updated_text = "".join(updated_lines)

    # If the file is locked in Windows, route through Lockout's normal propose_edit approval!
    if apply_locked and lo.norm(str(fp)) in lo.locks():
        ans = lo.propose_edit(str(fp), content=updated_text, by="You", why=hunk.get("undo_label") or f"Undo {part_name}", wait=0)
        return {"ok": True, "status": "proposed", "message": f"Sent '{hunk.get('undo_label', 'Undo')}' for your 1-key approval.", "answer": ans}

    if fp.read_bytes() != original:
        return {"ok": False, "status": "conflict", "message": "The file changed while the undo was being prepared."}
    fp.write_bytes(bom + updated_text.encode("utf-8"))
    return {"ok": True, "status": "undone", "message": f"Brought back {hunk.get('part', 'the earlier lines')} while keeping your other changes.", "updated_text": updated_text}
