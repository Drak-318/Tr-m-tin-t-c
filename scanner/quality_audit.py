"""Independent, source-level quality audit for each scan run."""
from __future__ import annotations


def primary_source_failed(result):
    """Use the collector's access outcome rather than optional file/feed errors."""
    outcome=result.get("primary_access_ok")
    if outcome is not None:
        return not bool(outcome)
    return bool(result.get("error"))


def audit_source_outcomes(source_results, deferred_sources=None):
    """Separate unreachable sources from reachable sources returning no items.

    Input rows are normalized dictionaries with source identity and collector result.
    The function never treats an empty successful response as a source failure.
    """
    rows = []
    for entry in source_results or []:
        source = dict(entry.get("source") or {})
        result = dict(entry.get("result") or {})
        error = str(result.get("error") or "").strip()
        items = result.get("items") or []
        fallback = bool(result.get("fallback_used"))
        primary_access_ok = result.get("primary_access_ok")
        # A successful fallback feed does not mean the registered primary
        # source was reachable. Keep that outage visible in the source audit.
        primary_failed = primary_source_failed(result)
        status = "failed" if primary_failed else ("accessible_with_items" if items else "accessible_no_items")
        if primary_failed and not error:
            error = "Nguồn chính không truy cập được; dữ liệu (nếu có) đến từ nguồn dự phòng."
        rows.append({
            "name": str(source.get("name") or "Nguồn không tên"),
            "url": str(source.get("url") or ""),
            "status": status,
            "http_status": result.get("http_status"),
            "item_count": len(items),
            "fallback_used": fallback,
            "coverage_warning": bool(error or result.get("attachment_missing_count") or result.get("pdf_missing_count") or not items),
            "attachment_pending": int(result.get("attachment_missing_count",0) or 0),
            "pdf_pending": int(result.get("pdf_missing_count",0) or 0),
            "primary_access_ok": primary_access_ok,
            "retrieval_method": str(result.get("retrieval_method") or "unknown"),
            "error": error[:300],
        })

    for source in deferred_sources or []:
        rows.append({
            "name": str(source.get("name") or "Nguồn đang hoãn thử lại"),
            "url": str(source.get("url") or ""),
            "status": "deferred_retry",
            "http_status": source.get("http_status"),
            "item_count": int(source.get("last_items_collected", 0) or 0),
            "fallback_used": bool(source.get("fallback_used", False)),
            "primary_access_ok": source.get("primary_access_ok", False),
            "retrieval_method": str(source.get("retrieval_method") or "unknown"),
            "error": str(source.get("last_error") or source.get("last_status") or "")[:300],
            "retry_after": str(source.get("retry_after") or ""),
            "retry_attempts": int(source.get("retry_attempts", 0) or 0),
        })

    counts = {
        "total": len(rows),
        "failed": sum(row["status"] == "failed" for row in rows),
        "accessible_with_items": sum(row["status"] == "accessible_with_items" for row in rows),
        "accessible_no_items": sum(row["status"] == "accessible_no_items" for row in rows),
        "deferred_retry": sum(row["status"] == "deferred_retry" for row in rows),
        "fallback_used": sum(row["fallback_used"] for row in rows),
        "items_collected": sum(row["item_count"] for row in rows),
        "coverage_warnings": sum(bool(row.get("coverage_warning")) for row in rows),
        "attachments_pending": sum(int(row.get("attachment_pending",0))+int(row.get("pdf_pending",0)) for row in rows),
    }
    counts["accounted_sources"] = (
        counts["failed"] + counts["accessible_with_items"] +
        counts["accessible_no_items"] + counts["deferred_retry"]
    )
    counts["reconciled"] = counts["accounted_sources"] == counts["total"]
    return {"counts": counts, "sources": rows}
