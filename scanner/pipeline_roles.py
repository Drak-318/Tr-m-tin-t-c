"""Explicit specialist boundaries and stage-level audit records for Tram Tin Tuc.

Each role owns one concern. The orchestrator may pass validated records between
roles, but a specialist must not silently perform another role's work.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any


PIPELINE_ROLES = {
    "source_registry": {
        "owner": "scanner.source_registry",
        "responsibility": "Load and validate registered source URLs and groups.",
        "must_not": ["fetch pages", "classify documents", "write Google Sheets"],
    },
    "source_fallback": {
        "owner": "scanner.fallback_policy + scanner.browser_collector",
        "responsibility": "Choose a permitted secondary retrieval method based on the failure class and source policy.",
        "must_not": ["bypass HTTP access denials", "treat aggregator timestamps as issuance dates"],
    },
    "source_collection": {
        "owner": "scanner.collectors + scanner.browser_collector",
        "responsibility": "Fetch source pages and extract raw listing items.",
        "must_not": ["decide the 60-day eligibility", "deduplicate globally", "write Google Sheets"],
    },
    "date_verification": {
        "owner": "scanner.date_verifier + review queue",
        "responsibility": "Resolve issue date first, preserve publication-date provenance, queue unknown dates.",
        "must_not": ["invent issue dates", "silently substitute scan time"],
    },
    "classification": {
        "owner": "scanner.classification",
        "responsibility": "Classify document type and business category using explicit rules.",
        "must_not": ["change source URLs", "write source retry state"],
    },
    "deduplication": {
        "owner": "scanner.deduplication + scanner.persistent_memory",
        "responsibility": "Deduplicate by canonical URL and issuer-aware identity.",
        "must_not": ["discard ambiguous identities without review"],
    },
    "delivery": {
        "owner": "scanner.sheets",
        "responsibility": "Send batches and require explicit Apps Script acknowledgement.",
        "must_not": ["change document dates", "classify or deduplicate documents"],
    },
    "quality_audit": {
        "owner": "scanner.run_health + pipeline stage ledger",
        "responsibility": "Compare stage counts, expose omissions and block false-success runs.",
        "must_not": ["repair source content by guessing", "mark unverified data as complete"],
    },
}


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

    def validate(self) -> list[str]:
        errors = []
        seen = set()
        for record in self._records:
            if record.stage in seen:
                errors.append(f"Bộ phận {record.stage} ghi nhận nhiều lần trong cùng lượt.")
            seen.add(record.stage)
            if record.status == "error":
                errors.append(f"Bộ phận {record.stage} ghi nhận lỗi.")
        return errors
