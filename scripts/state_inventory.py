"""Read-only inventory of runtime state to prepare a coordinated migration."""
import hashlib
import json
from pathlib import Path

RUNTIME = (
    "seen_documents", "scan_history", "document_relationships",
    "relationship_scan_state", "review_queue", "sheets_export_queue",
    "discovered_sources", "source_retry_queue", "sequence_audit_state",
    "document_trace", "pdf_completion_queue", "deep_article_memory",
    "sheets_bootstrap", "scheduler_health",
)


def inventory(root=Path(".")):
    records = {}
    for name in RUNTIME:
        path = root / "data" / (name + ".json")
        raw = path.read_bytes()
        value = json.loads(raw)
        if not isinstance(value, (dict, list)):
            raise ValueError(f"Invalid state container: {name}")
        records[name] = {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
    return records


if __name__ == "__main__":
    print(json.dumps(inventory(), indent=2))
