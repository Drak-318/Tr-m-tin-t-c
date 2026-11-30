"""Explicit specialist boundaries and stage-level audit records for Tram Tin Tuc.

Each role owns one concern. The orchestrator may pass validated records between
roles, but a specialist must not silently perform another role's work.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any


PIPELINE_ROLES = {
    "orchestration": {
        "owner": "quet_vb.py + GitHub Actions",
        "responsibility": "Schedule and dispatch specialist work, enforce concurrency and hand-off order.",
        "reads": ["role_contracts", "scan_profile", "stage_results"],
        "writes": ["stage_dispatch", "run_summary", "persistent_state_merge"],
        "must_not": ["rewrite specialist decisions", "mark incomplete source coverage as complete"],
    },
    "source_registry": {
        "owner": "scanner.source_registry",
        "responsibility": "Load and validate registered source URLs and groups.",
        "reads": ["source_registry","source_config"],
        "writes": ["validated_source_definitions"],
        "must_not": ["fetch pages", "classify documents", "write Google Sheets"],
    },
    "source_fallback": {
        "owner": "scanner.fallback_policy + scanner.browser_collector",
        "responsibility": "Choose a permitted secondary retrieval method based on the failure class and source policy.",
        "reads": ["source_config","source_fetch_error"],
        "writes": ["retrieval_method_decision"],
        "must_not": ["bypass HTTP access denials", "treat aggregator timestamps as issuance dates"],
    },
    "source_collection": {
        "owner": "scanner.collectors + scanner.browser_collector",
        "responsibility": "Fetch source pages and extract raw listing items.",
        "reads": ["source_definition","source_config"],
        "writes": ["raw_source_items","source_fetch_diagnostics"],
        "must_not": ["decide the 60-day eligibility", "deduplicate globally", "write Google Sheets"],
    },
    "date_verification": {
        "owner": "scanner.date_verifier + review queue",
        "responsibility": "Resolve issue date first, preserve publication-date provenance, queue unknown dates.",
        "reads": ["raw_source_items","detail_page_evidence"],
        "writes": ["date_decision","review_queue_record"],
        "must_not": ["invent issue dates", "silently substitute scan time"],
    },
    "classification": {
        "owner": "scanner.classification",
        "responsibility": "Classify document type and business category using explicit rules.",
        "reads": ["document_metadata","date_decision"],
        "writes": ["document_category"],
        "must_not": ["change source URLs", "write source retry state"],
    },
    "deduplication": {
        "owner": "scanner.deduplication + scanner.persistent_memory",
        "responsibility": "Deduplicate by canonical URL and issuer-aware identity.",
        "reads": ["document_identity_fields","persistent_seen_index"],
        "writes": ["identity_decision","seen_memory_record"],
        "must_not": ["discard ambiguous identities without review"],
    },
    "delivery": {
        "owner": "scanner.sheets",
        "responsibility": "Send batches and require explicit Apps Script acknowledgement.",
        "reads": ["accepted_document_batch","source_status","review_queue_record"],
        "writes": ["sheets_export_package","GoogleSheets","delivery_receipt"],
        "must_not": ["change document dates", "classify or deduplicate documents"],
    },
    "quality_audit": {
        "owner": "scanner.run_health + pipeline stage ledger",
        "responsibility": "Compare stage counts, expose omissions and block false-success runs.",
        "reads": ["stage_ledger","source_outcomes","delivery_receipt"],
        "writes": ["quality_warnings","run_health_verdict"],
        "must_not": ["repair source content by guessing", "mark unverified data as complete"],
    },
}


def assert_role_can_write(role: str, resource: str) -> None:
    """Enforce specialist write boundaries at runtime, not only in documentation."""
    if role not in PIPELINE_ROLES:
        raise PermissionError(f"Vai trò không được đăng ký: {role}")
    allowed = PIPELINE_ROLES[role]["writes"]
    if resource not in allowed:
        raise PermissionError(
            f"Vai trò {role} không có quyền ghi {resource}; "
            f"chỉ được ghi: {', '.join(allowed)}"
        )


@dataclass
class StageRecord:
    stage: str
    status: str
    started_at: str
    finished_at: str
    input_count: int = 0
    output_count: int = 0
    rejected_count: int = 0
    error_count: int = 0
    details: dict[str, Any] = field(default_factory=dict)


class StageLedger:
    """Small per-run ledger; records responsibility hand-offs, not just job status."""

    def __init__(self) -> None:
        self._records: list[StageRecord] = []

    def record(
        self,
        stage: str,
        *,
        input_count: int = 0,
        output_count: int = 0,
        rejected_count: int = 0,
        error_count: int = 0,
        details: dict[str, Any] | None = None,
        status: str | None = None,
    ) -> StageRecord:
        if stage not in PIPELINE_ROLES:
            raise ValueError(f"Vai trò pipeline không được đăng ký: {stage}")
        counts = (input_count, output_count, rejected_count, error_count)
        if any(int(value) < 0 for value in counts):
            raise ValueError("Số liệu bàn giao giữa các bộ phận không được âm")
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        record = StageRecord(
            stage=stage,
            status=status or ("completed_with_errors" if error_count else "completed"),
            started_at=now,
            finished_at=now,
            input_count=int(input_count),
            output_count=int(output_count),
            rejected_count=int(rejected_count),
            error_count=int(error_count),
            details=dict(details or {}),
        )
        self._records.append(record)
        return record

    def as_dict(self) -> list[dict[str, Any]]:
        return [asdict(record) for record in self._records]

    def validate(self, required_stages: list[str] | None = None) -> list[str]:
        errors = []
        seen = set()
        for record in self._records:
            if record.stage in seen:
                errors.append(f"Bộ phận {record.stage} ghi nhận nhiều lần trong cùng lượt.")
            seen.add(record.stage)
            if record.status not in {"completed", "completed_with_warnings", "completed_with_errors", "error"}:
                errors.append(f"Bộ phận {record.stage} có trạng thái không hợp lệ: {record.status}.")
            if record.status == "error":
                errors.append(f"Bộ phận {record.stage} ghi nhận lỗi.")
        if required_stages:
            actual = [record.stage for record in self._records]
            missing = [stage for stage in required_stages if stage not in seen]
            if missing:
                errors.append("Thiếu nhật ký bộ phận bắt buộc: " + ", ".join(missing) + ".")
            positions = [actual.index(stage) for stage in required_stages if stage in actual]
            if positions != sorted(positions):
                errors.append("Thứ tự bàn giao giữa các bộ phận không đúng quy trình.")
        return errors
