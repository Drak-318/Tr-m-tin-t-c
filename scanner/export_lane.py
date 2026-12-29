"""Isolate fresh verified deliveries from the FIFO metadata/retry backlog.

All queue changes remain under the existing single GitHub writer lock.
Only explicitly acknowledged packages are removed, by exact package ID.
"""
from time import monotonic
from uuid import uuid4

from .persistent_memory import (
    enqueue_sheets_exports, load_sheets_export_queue, acknowledge_sheets_exports,
)
from .normalizer import is_personal_or_one_off_document
from .sheets import save_results_in_batches, empty_delivery_receipts, accumulate_delivery_receipts
from .document_trace import record_document_trace


def is_fresh_package(payload):
    return str(payload.get("package_id", "")).startswith(("fresh-", "fast-")) and bool(payload.get("new_docs")) and not any(
        payload.get(key) for key in ("source_status", "review_docs", "review_updates")
    )


def legacy_request_timeout(payload, remaining):
    """Give radar-bearing metadata one bounded chance to finish.

    Two actual scans timed out after 20 s on a review-only/radar package,
    although fresh documents had already received their exact readbacks.
    Preserve the ordinary timeout, fresh lane, FIFO ordering and single
    attempt. Allow a longer read only within the remaining legacy budget,
    reserving the configured 15 s HTTP connect timeout.
    """
    ordinary=min(20,max(1,int(remaining)))
    if payload.get("refresh_radar") is True and not payload.get("new_docs"):
        return min(40,max(ordinary,int(remaining)-15))
    return ordinary



def enqueue_scan_exports(payload, batch_size=10):
    """Keep metadata FIFO, but give the current run's eligible docs their own lane."""
    docs = list(payload.get("new_docs", []))
    batch_size = max(1, min(20, int(batch_size)))
    packages = []
    for offset in range(0, len(docs), batch_size):
        packages.append({
            "package_id": "fresh-" + uuid4().hex,
            "new_docs": docs[offset:offset + batch_size],
            "source_status": [], "review_docs": [], "review_updates": [],
        })
    metadata = {**payload, "new_docs": []}
    if any(metadata.get(key) for key in ("source_status", "review_docs", "review_updates")):
        packages.append(metadata)
    if packages:
        enqueue_sheets_exports(packages)


def drain_fresh(state, receiver, *, deadline, max_batches=6, clock=monotonic):
    """Reserve a bounded lane; one failed fresh batch cannot block all others.

    A filtered historic package stays queued for the established policy/audit
    path (which records exclusions). It is never silently acknowledged here.
    """
    candidates = [p for p in load_sheets_export_queue() if is_fresh_package(p)]
    # Latest scan first; preserve ordering within that scan's timestamp.
    candidates.sort(key=lambda p: p.get("queued_at", ""), reverse=True)
    stats = {"added": 0, "review_added": 0, "review_updated": 0, "confirmed": 0, "failed": 0, **empty_delivery_receipts()}
    for payload in candidates[:max(0, max_batches)]:
        remaining = deadline - clock()
        if remaining < 2:
            break
        docs = payload["new_docs"]
        if any(is_personal_or_one_off_document(d.get("title", ""), d.get("doc_type", ""), d.get("doc_number", "")) for d in docs):
            continue
        try:
            result = save_results_in_batches(docs, [], 10, receiver=receiver,
                request_timeout=min(15, max(1, int(remaining))), request_attempts=1,refresh_radar=False)
            acknowledge_sheets_exports(state, [payload], package_id=payload["package_id"],defer_radar=True)
        except Exception as exc:
            stats["failed"] += 1
            print("[FRESH-DELIVERY] Retained package:", type(exc).__name__)
            continue
        for doc in docs:
            record_document_trace(doc,"delivery","sheets_acknowledged","Apps Script confirmed fresh package.")
        stats["confirmed"] += 1
        accumulate_delivery_receipts(stats, result)
        for key in ("added", "review_added", "review_updated"):
            stats[key] += int(result.get(key, 0))
    print("[FRESH-DELIVERY]", stats)
    return stats
