"""Reconcile old review items only against exact persisted delivery receipts."""
from datetime import datetime, timezone
from .normalizer import canonicalize_url, is_draft_title
from .date_verifier import parse_date, VIETNAM_TZ
from .persistent_memory import REVIEW_QUEUE_PATH, _read_json, _write_json


def reconcile(state, path=REVIEW_QUEUE_PATH, limit=40):
    queue = _read_json(path, {"items": {}})
    updates = []
    today = datetime.now(VIETNAM_TZ).date()
    for url, row in queue.get("items", {}).items():
        if len(updates) >= limit:
            break
        if row.get("status") not in {"pending", "not_found", "fetch_error"}:
            continue
        if (row.get("manual_choice") or row.get("deep_number_conflict") or
                row.get("require_original_header") or row.get("deep_file") or
                not url or row.get("link") != url):
            continue
        key = state.get("urls", {}).get(url)
        if not key or key != row.get("identity"):
            continue
        known = state.get("documents", {}).get(key) or {}
        number, agency = row.get("doc_number"), row.get("agency")
        if (not number or not agency or not row.get("title") or
                known.get("doc_number") != number or known.get("agency") != agency or
                known.get("title") != row["title"] or known.get("link") != url or
                known.get("sheets_receipt") != [number, agency, url] or
                canonicalize_url(url) != url or is_draft_title(row["title"], row, number)):
            continue
        day = parse_date(known.get("document_date"))
        basis = known.get("date_basis", "")
        if not day or day.date() > today or basis not in {"issue_date", "issue_date_attachment"}:
            continue
        if row.get("verified_date") and row["verified_date"] != day.date().isoformat():
            continue
        update = dict(link=url, status="already_seen", verified_date=day.date().isoformat(),
                      date_basis="issue_date", reason="Khớp URL, số hiệu, cơ quan, tiêu đề và biên nhận Sheets.")
        row.update(update, verification_status="already_seen", date_evidence=update["reason"])
        updates.append(update)
    if updates:
        queue["updated_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        _write_json(path, queue)
    return updates
