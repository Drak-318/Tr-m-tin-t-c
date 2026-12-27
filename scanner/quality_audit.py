"""Independent, source-level quality audit for each scan run."""
from __future__ import annotations
from collections import defaultdict, deque
from urllib.parse import urlsplit
from .source_strategy import yield_counts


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
        signals=yield_counts(items,result.get("document_leads",[]))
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
            **signals,
            "duration_seconds": max(0, float(result.get("duration") or 0)),
            "primary_item_count": result.get("primary_item_count"),
            "browser_status": str(result.get("browser_status") or "not_reported"),
            "fallback_used": fallback,
            "coverage_warning": bool(error or result.get("attachment_missing_count") or result.get("pdf_missing_count") or not (signals["document_candidates"] or signals["numbered_leads"])),
            "attachment_pending": int(result.get("attachment_missing_count",0) or 0),
            "pdf_pending": int(result.get("pdf_missing_count",0) or 0),
            "primary_access_ok": primary_access_ok,
            "retrieval_method": str(result.get("retrieval_method") or "unknown"),
            "listing_metrics":result.get("listing_metrics") or {},
            "sitemap_metrics":result.get("sitemap_metrics") or {},
            "error": error[:300],
        })

    for source in deferred_sources or []:
        rows.append({
            "name": str(source.get("name") or "Nguồn đang hoãn thử lại"),
            "url": str(source.get("url") or ""),
            "status": ("deferred_worker" if source.get("defer_reason")=="worker_coverage" else "deferred_budget" if source.get("defer_reason") in {"collection_budget","host_transport","school_archive_rotation"} else "deferred_retry"),
            "defer_reason":source.get("defer_reason",""),
            "worker": source.get("worker",""),
            "http_status": source.get("http_status"),
            "item_count": 0,
            "last_items_collected": int(source.get("last_items_collected", 0) or 0),
            "fallback_used": False,
            "last_fallback_used": bool(source.get("fallback_used", False)),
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
        "deferred_budget": sum(row["status"] == "deferred_budget" for row in rows),
        "deferred_worker": sum(row["status"] == "deferred_worker" for row in rows),
        "deferred_host_transport": sum(row.get("defer_reason")=="host_transport" for row in rows),
        "fallback_used": sum(row["fallback_used"] for row in rows),
        "items_collected": sum(row["item_count"] for row in rows),
        "document_candidates": sum(row.get("document_candidates",0) for row in rows),
        "numbered_leads": sum(row.get("numbered_leads",0) for row in rows),
        "coverage_warnings": sum(bool(row.get("coverage_warning")) for row in rows),
        "attachments_pending": sum(int(row.get("attachment_pending",0))+int(row.get("pdf_pending",0)) for row in rows),
    }
    counts["accounted_sources"] = (
        counts["failed"] + counts["accessible_with_items"] +
        counts["accessible_no_items"] + counts["deferred_retry"] + counts["deferred_budget"] + counts["deferred_worker"]
    )
    counts["reconciled"] = counts["accounted_sources"] == counts["total"]
    methods={}
    for row in rows:
        if row["status"].startswith("deferred_"):continue
        metric=methods.setdefault(row["retrieval_method"],{"attempts":0,"reachable":0,"items":0,"numbered_leads":0,"duration_seconds":0.0})
        metric["attempts"]+=1
        metric["reachable"]+=int(row["status"]!="failed")
        metric["items"]+=row["item_count"]
        metric["numbered_leads"]+=row.get("numbered_leads",0)
        metric["duration_seconds"]=round(metric["duration_seconds"]+row.get("duration_seconds",0),2)
    sitemap={k:sum(int(row.get("sitemap_metrics",{}).get(k,0)) for row in rows)
             for k in ("attempted","leads","errors")}
    listing={k:sum(int(row.get("listing_metrics",{}).get(k,0)) for row in rows)
             for k in ("raw_listing_links","native_rss_items","unique_links","priority_links","selected_links","pages")}
    for row in rows:
        metrics=row.get("listing_metrics") or {}
        total=int(metrics.get("unique_links") or 0)
        selected=metrics.get("selected_links")
        if total and selected is not None and 0<=int(selected)<=total:
            row["unselected_link_percent"]=round(100*(total-int(selected))/total,1)
    return {"counts": counts, "sources": rows,"methods":methods,"sitemap":sitemap,"listing":listing}


def summarize_source_quality(history, current_audit, window=10):
    """Last ten *attempts per source*, not last ten mixed-profile runs.

    Inspect at most 50 retained reports; deferred sources are not attempts.
    This avoids frequent priority reports hiding slower broad-lane streaks.
    """
    observations={}
    per_source=defaultdict(lambda: deque(maxlen=max(1,int(window))))
    audits=[row.get("source_outcome_audit",{}) for row in (history or [])[-50:]]
    audits.append(current_audit or {})
    for audit in audits:
        for row in audit.get("sources",[]):
            url=row.get("url")
            if not url or row.get("status") in {"deferred_retry","deferred_budget","deferred_worker"}:
                continue
            per_source[url].append(row)
    for url,rows in per_source.items():
        for row in rows:
            metric=observations.setdefault(url,{"name":row.get("name",""),"attempts":0,"reachable":0,"with_items":0,"empty":0,"warnings":0,"fallback":0,"duration_total":0.0,"methods":{},"consecutive_empty":0})
            metric["attempts"]+=1
            metric["reachable"]+=int(row.get("status")!="failed")
            metric["with_items"]+=int(bool(row.get("item_count")))
            metric["empty"]+=int(row.get("status")=="accessible_no_items")
            metric["consecutive_empty"]=metric["consecutive_empty"]+1 if row.get("status")=="accessible_no_items" else 0
            metric["warnings"]+=int(bool(row.get("coverage_warning")))
            metric["fallback"]+=int(bool(row.get("fallback_used")))
            metric["duration_total"]+=float(row.get("duration_seconds") or 0)
            if row.get("item_count") and row.get("status")!="failed":
                method=row.get("retrieval_method","unknown")
                metric["methods"][method]=metric["methods"].get(method,0)+1
    for metric in observations.values():
        attempts=metric["attempts"]
        metric["reachability_percent"]=round(100*metric["reachable"]/attempts,1)
        metric["yield_percent"]=round(100*metric["with_items"]/attempts,1)
        metric["mean_duration_seconds"]=round(metric.pop("duration_total")/attempts,2)
        metric["preferred_observed_method"]=max(metric["methods"],key=metric["methods"].get) if metric["methods"] else None
    return observations


def select_empty_recovery_sources(metrics, sources, epoch_seconds, limit=3, config_for=None):
    """At most three eligible lane-local sources, one per host, rotating fairly.

    Sources already given provincial recovery, or deferred by the scheduler,
    do not consume slots. This selects optional recovery candidates, not a new
    dispatch or permission to bypass a transport/access restriction.
    """
    hosts=defaultdict(list)
    provincial=("ninhbinh.gov.vn","lamdong.gov.vn","bacninh.gov.vn")
    by_url={s["url"]:s for s in sources if s.get("url")}
    for url in sorted(by_url):
        if metrics.get(url,{}).get("consecutive_empty",0)<3:
            continue
        parsed=urlsplit(url)
        host=parsed.hostname or ""
        # Some registered Google News RSS query variants are mode=auto.
        # Retain primary feed parsing; do not spend HTML/Chromium slots on it.
        if host=="news.google.com" and (parsed.path=="/rss" or parsed.path.startswith("/rss/")):
            continue
        if not host or any(host==p or host.endswith("."+p) for p in provincial):
            continue
        if config_for is not None:
            config=config_for(by_url[url])
            if (config.get("mode")=="rss" or config.get("parser") in {"ninhbinh_hdnd","egp_public_catalog"}
                    or config.get("quality_recovery") is False or config.get("network_documents")
                    or config.get("browser_fallback") is False
                    or (config.get("browser_fallback_auto") is False and not config.get("browser_fallback"))):
                continue
        hosts[host].append(url)
    names=sorted(hosts)
    if not names:
        return []
    tick=int(epoch_seconds//1800)
    capacity=min(3,max(0,int(limit)))
    if not capacity:
        return []
    # Rotate hosts by the number of slots. Rotate URLs within each host on
    # successive host-list cycles instead of concentrating work on one domain.
    pivot=tick*capacity%len(names)
    chosen=(names[pivot:]+names[:pivot])[:capacity]
    cycle=tick*capacity//len(names)
    return [hosts[h][cycle%len(hosts[h])] for h in chosen]
