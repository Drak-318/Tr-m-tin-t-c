# -*- coding: utf-8 -*-
"""One-off, read-only audit of sources already recorded as failed.

This command does not export documents to Google Sheets. It tests the registered
source URL, lets scan_source use its guarded HTTP/Chromium fallback, and emits a
per-source JSON report plus updated retry-queue metadata.
"""
from __future__ import annotations

import json
import os
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

from scanner.config import load_source_config, config_for_source
from scanner.collectors import scan_source
from scanner.normalizer import canonicalize_url
from scanner.persistent_memory import load_source_retry_queue, record_source_scan_result
from scanner.source_registry import load_sources_from_csv

HARD_BLOCKS = {401, 403, 407, 429, 451}  # 503 is a retryable outage, not a permission denial


def main() -> int:
    registered = load_sources_from_csv()
    by_url = {canonicalize_url(row.get("url", "")): row for row in registered}
    retry_rows = load_source_retry_queue()
    pending = [
        row for url, row in retry_rows.items()
        if row.get("status") == "retry_pending" and canonicalize_url(url) in by_url
    ]
    pending.sort(key=lambda row: (str(row.get("last_failed_at", "")), str(row.get("name", ""))))
    limit = max(1, int(os.getenv("SOURCE_AUDIT_MAX_SOURCES", "500")))
    pending = pending[:limit]
    config_data = load_source_config()
    workers = max(1, min(3, int(os.getenv("SOURCE_AUDIT_WORKERS", "3"))))
    print(f"[AUDIT] Nguồn đang bật: {len(registered)} | Nguồn lỗi được kiểm tra: {len(pending)} | Đồng thời: {workers}")

    results = []
    to_persist = []
    def run_one(row):
        url = canonicalize_url(row.get("url", ""))
        source = by_url[url]
        if row.get("http_status") in HARD_BLOCKS:
            return source, {
                "items": [], "status": f"Bỏ qua HTTP {row.get('http_status')} theo chính sách",
                "http_status": row.get("http_status"), "duration": 0,
                "error": "Không thử lại mã từ chối truy cập/giới hạn tốc độ.",
                "primary_access_ok": False, "retrieval_method": "skipped",
                "browser_attempted": False, "browser_status": "blocked_by_policy",
            }, True, None
        cfg = config_for_source(source, config_data)
        cfg["browser_fallback_auto"] = True
        cfg["browser_timeout_ms"] = min(30000, max(10000, int(cfg.get("browser_timeout_ms", 20000))))
        result = scan_source(source, cfg)
        return source, result, False, datetime.now(timezone.utc)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(run_one, row) for row in pending]
        for future in as_completed(futures):
            try:
                source, result, skipped, observed_at = future.result()
            except Exception as exc:
                results.append({
                    "name": "Lỗi khi chạy audit", "url": "", "status": "audit_exception",
                    "error": f"{type(exc).__name__}: {exc}"[:500],
                })
                continue
            if not skipped:
                to_persist.append((source, result, observed_at))
            results.append({
                "name": source.get("name", ""), "url": source.get("url", ""),
                "status": result.get("status", ""),
                "http_status": result.get("http_status"),
                "primary_access_ok": result.get("primary_access_ok", False),
                "items_collected": len(result.get("items", [])),
                "retrieval_method": result.get("retrieval_method", "unknown"),
                "browser_attempted": result.get("browser_attempted", False),
                "browser_status": result.get("browser_status", "unknown"),
                "duration_seconds": result.get("duration", 0),
                "error": result.get("error", "")[:500],
                "skipped_by_policy": skipped,
                "observed_at": observed_at.isoformat(timespec="seconds") if observed_at else None,
            })
            print(
                f"[AUDIT] {source.get('name')}: {result.get('status')} | "
                f"HTTP={result.get('http_status')} | method={result.get('retrieval_method', 'unknown')} | "
                f"Chromium={result.get('browser_status', 'unknown')} | items={len(result.get('items', []))}"
            )

    # Persist sequentially: the queue is one JSON file and must not be written
    # concurrently by worker threads.
    for source, result, observed_at in to_persist:
        record_source_scan_result(source, result, observed_at=observed_at)

    results.sort(key=lambda row: (row.get("skipped_by_policy", False), row.get("name", "")))
    summary = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "registered_sources": len(registered),
        "failed_sources_selected": len(pending),
        "audited_sources": len(to_persist),
        "skipped_by_policy": sum(1 for row in results if row.get("skipped_by_policy")),
        "primary_access_recovered": sum(1 for row in results if row.get("primary_access_ok")),
        "chromium_attempted": sum(1 for row in results if row.get("browser_attempted")),
        "chromium_success": sum(1 for row in results if row.get("browser_status") == "success"),
        "sources_with_items": sum(1 for row in results if row.get("items_collected", 0) > 0),
        "remaining_retry_pending": sum(1 for row in load_source_retry_queue().values() if row.get("status") == "retry_pending"),
        "results": results,
    }
    Path("source_audit_report.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    report_lines = [
        "## Kiểm tra thực tế các nguồn đang lỗi",
        f"- Nguồn lỗi được chọn: **{summary['failed_sources_selected']}**",
        f"- Đã kiểm tra trực tiếp: **{summary['audited_sources']}**",
        f"- Bỏ qua theo chính sách truy cập: **{summary['skipped_by_policy']}**",
        f"- Truy cập nguồn chính được khôi phục: **{summary['primary_access_recovered']}**",
        f"- Đã thử Chromium: **{summary['chromium_attempted']}**",
        f"- Chromium lấy được danh sách mục: **{summary['chromium_success']}**",
        f"- Nguồn thu được ít nhất một mục: **{summary['sources_with_items']}**",
        f"- Nguồn còn chờ thử lại: **{summary['remaining_retry_pending']}**",
        "",
        "| Nguồn | Trạng thái | HTTP | Cách truy cập | Chromium | Mục |",
        "|---|---|---:|---|---|---:|",
    ]
    for row in results:
        report_lines.append(
            f"| {row.get('name','').replace('|','/')} | {row.get('status','')} | "
            f"{row.get('http_status') or '-'} | {row.get('retrieval_method','')} | "
            f"{row.get('browser_status','')} | {row.get('items_collected',0)} |"
        )
    summary_path = os.getenv("GITHUB_STEP_SUMMARY")
    if summary_path:
        with open(summary_path, "a", encoding="utf-8") as handle:
            handle.write("\n".join(report_lines) + "\n")
    print("[AUDIT-SUMMARY] " + json.dumps({k: v for k, v in summary.items() if k != "results"}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
