"""Run-level health gates and data-quality audit rules."""


def summarize_source_counts(scanned_registry_sources, deferred_sources, supplemental_lookup_sources=0):
    """Keep configured source totals separate from temporary reference-search tasks."""
    scanned = max(0, int(scanned_registry_sources or 0))
    deferred = max(0, int(deferred_sources or 0))
    supplemental = max(0, int(supplemental_lookup_sources or 0))
    return {
        "scanned_registry_sources": scanned,
        "deferred_sources": deferred,
        "registered_sources": scanned + deferred,
        "supplemental_lookup_sources": supplemental,
        "retrieval_tasks": scanned + supplemental,
    }


def build_quality_warnings(totals, source_count, discovered_added=0,
                           discovery_activated=0, detail_stats=None):
    """Build durable warnings before the quality-audit stage is recorded."""
    stats = dict(totals or {})
    detail = dict(detail_stats or {})
    warnings = []
    unknown = int(stats.get("unknown_date", 0) or 0)
    failed = int(stats.get("failed", 0) or 0)
    fallback = int(stats.get("fallback_sources", 0) or 0)
    if unknown:
        warnings.append(
            f"Còn {unknown} mục chưa xác định ngày; không được xem là đã xác minh đủ điều kiện 60 ngày."
        )
    if failed:
        warnings.append(f"{failed}/{int(source_count or 0)} nguồn gặp lỗi trong lượt quét.")
    if failed and fallback == 0:
        warnings.append("Có nguồn lỗi nhưng không thu được văn bản nào qua nguồn dự phòng.")
    if discovered_added and discovery_activated < discovered_added:
        warnings.append(
            f"{discovered_added} liên kết danh mục mới phát hiện, chỉ {discovery_activated} nguồn được kích hoạt; phần còn lại cần kiểm định."
        )
    checked = int(detail.get("checked", 0) or 0)
    dated = int(detail.get("dated", 0) or 0)
    if checked and dated == 0:
        warnings.append(
            f"Đã kiểm tra {checked} trang chi tiết nhưng chưa xác minh thêm được ngày ban hành/ngày đăng."
        )
    return warnings




def validate_run_outcome(total_sources, failed_sources, pending_exports, sheets_configured):
    """Return blocking errors instead of silently reporting incomplete scans as success."""
    errors = []
    total = max(0, int(total_sources or 0))
    failed = max(0, int(failed_sources or 0))
    pending = max(0, int(pending_exports or 0))

    if total == 0:
        errors.append("Không có nguồn nào được xử lý.")
    elif failed >= total:
        errors.append(f"Tất cả {total} nguồn đều lỗi; không có nguồn truy cập thành công.")

    if pending and not sheets_configured:
        errors.append(
            f"Còn {pending} gói dữ liệu chờ đồng bộ nhưng chưa cấu hình Apps Script URL."
        )
    elif pending:
        errors.append(
            f"Còn {pending} gói dữ liệu chưa được Google Sheets xác nhận; hàng đợi được giữ lại."
        )

    return errors
