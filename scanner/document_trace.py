"""Bounded, privacy-safe lifecycle trace for individual legal documents."""
import hashlib
from datetime import datetime, timezone
from pathlib import Path

from .normalizer import canonicalize_url

ROOT = Path(__file__).resolve().parent.parent
TRACE_PATH = ROOT / "data" / "document_trace.json"
MAX_RECORDS = 5000
MAX_EVENTS_PER_DOCUMENT = 12
_TRACE_CACHE = None
_TRACE_CACHE_PATH = None
_TRACE_DIRTY = 0


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _read():
    if not TRACE_PATH.exists():
        return {"version": 1, "documents": {}}
    import json
    try:
        data = json.loads(TRACE_PATH.read_text(encoding="utf-8"))
    except Exception as exc:
        raise RuntimeError(f"Không đọc được bộ nhớ truy vết văn bản: {exc}") from exc
    if not isinstance(data, dict) or not isinstance(data.get("documents"), dict):
        raise RuntimeError("Cấu trúc bộ nhớ truy vết văn bản không hợp lệ.")
    return data


def _write(data):
    import json
    TRACE_PATH.parent.mkdir(parents=True, exist_ok=True)
    temp = TRACE_PATH.with_suffix(TRACE_PATH.suffix + ".tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    temp.replace(TRACE_PATH)


def document_trace_key(url, identity="", title=""):
    canonical = canonicalize_url(url)
    seed = canonical or str(identity or title or "").strip()
    return hashlib.sha256(seed.encode("utf-8")).hexdigest() if seed else ""


def _get_cache():
    global _TRACE_CACHE, _TRACE_CACHE_PATH
    current_path = Path(TRACE_PATH)
    if _TRACE_CACHE is None or _TRACE_CACHE_PATH != current_path:
        _TRACE_CACHE = _read()
        _TRACE_CACHE_PATH = current_path
    return _TRACE_CACHE


def flush_document_trace():
    """Atomically persist buffered trace events to GitHub's workflow workspace."""
    global _TRACE_DIRTY
    if _TRACE_CACHE is None:
        return
    _write(_TRACE_CACHE)
    _TRACE_DIRTY = 0


def reset_document_trace_cache():
    """Reset the in-process cache; primarily useful for isolated tests."""
    global _TRACE_CACHE, _TRACE_CACHE_PATH, _TRACE_DIRTY
    _TRACE_CACHE = None
    _TRACE_CACHE_PATH = None
    _TRACE_DIRTY = 0


def record_document_trace(doc, stage, status, reason="", metadata=None):
    """Buffer one lifecycle transition; flush in bounded chunks, not per document."""
    global _TRACE_DIRTY
    url = canonicalize_url(doc.get("link") or doc.get("url") or "")
    key = document_trace_key(url, doc.get("identity", ""), doc.get("title", ""))
    if not key:
        return ""
    data = _get_cache()
    documents = data.setdefault("documents", {})
    now = _now()
    row = documents.get(key, {})
    row.update({
        "key": key,
        "url": url,
        "title": str(doc.get("title", row.get("title", "")))[:300],
        "doc_number": str(doc.get("doc_number", row.get("doc_number", "")))[:100],
        "category": str(doc.get("category", row.get("category", "")))[:80],
        "first_seen_at": row.get("first_seen_at", now),
        "last_updated_at": now,
        "latest_status": str(status)[:80],
    })
    if stage=="collection":
        row.setdefault("discovered_at",now)
    if status=="sheets_acknowledged" and row.get("discovered_at") and "ack_seconds" not in row:
        try:
            seconds=(datetime.fromisoformat(now)-datetime.fromisoformat(row["discovered_at"])).total_seconds()
            if seconds>=0:
                row["ack_seconds"]=round(seconds,1)
                print("[SHEETS-LATENCY]",row["ack_seconds"])
        except (TypeError,ValueError):
            pass
    stages = row.setdefault("stages", {})
    event = {"status": str(status)[:80], "at": now}
    if reason:
        event["reason"] = str(reason)[:300]
    if metadata and isinstance(metadata, dict):
        safe = {}
        for name in ("source_name", "date_basis", "matched_identity", "batch_index", "http_status"):
            value = metadata.get(name)
            if value not in (None, ""):
                safe[name] = str(value)[:160]
        if safe:
            event["metadata"] = safe
    stages[str(stage)[:50]] = event
    events = row.setdefault("events", [])
    events.append({"stage": str(stage)[:50], **event})
    row["events"] = events[-MAX_EVENTS_PER_DOCUMENT:]
    documents[key] = row
    if len(documents) > MAX_RECORDS:
        ordered = sorted(documents.items(), key=lambda item: item[1].get("last_updated_at", ""))
        for old_key, _ in ordered[:len(documents) - MAX_RECORDS]:
            documents.pop(old_key, None)
    data["updated_at"] = now
    _TRACE_DIRTY += 1
    if _TRACE_DIRTY >= 100:
        flush_document_trace()
    return key


def load_document_trace():
    return _get_cache().get("documents", {})


def document_trace_counts():
    rows = load_document_trace().values()
    counts = {}
    for row in rows:
        status = row.get("latest_status", "unknown")
        counts[status] = counts.get(status, 0) + 1
    return {"records": sum(counts.values()), "by_status": counts}
