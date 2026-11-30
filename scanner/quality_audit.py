"""Independent, source-level quality audit for each scan run."""
from __future__ import annotations


def audit_source_outcomes(source_results):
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
        status = "failed" if error else ("accessible_with_items" if items else "accessible_no_items")
        rows.append({
            "name": str(source.get("name") or "Nguồn không tên"),
            "url": str(source.get("url") or ""),
            "status": status,
            "http_status": result.get("http_status"),
            "item_count": len(items),
            "fallback_used": fallback,
            "retrieval_method": str(result.get("retrieval_method") or "unknown"),
            "error": error[:300],
        })

    counts = {
        "total": len(rows),
        "failed": sum(row["status"] == "failed" for row in rows),
        "accessible_with_items": sum(row["status"] == "accessible_with_items" for row in rows),
        "accessible_no_items": sum(row["status"] == "accessible_no_items" for row in rows),
        "fallback_used": sum(row["fallback_used"] for row in rows),
        "items_collected": sum(row["item_count"] for row in rows),
    }
    counts["accounted_sources"] = (
        counts["failed"] + counts["accessible_with_items"] + counts["accessible_no_items"]
    )
    counts["reconciled"] = counts["accounted_sources"] == counts["total"]
    return {"counts": counts, "sources": rows}
