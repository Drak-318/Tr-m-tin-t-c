"""Conflict-safe merge for scanner state written by overlapping GitHub Actions runs."""
import argparse
import json
from pathlib import Path

from .persistent_memory import SCAN_HISTORY_LIMIT, trim_scan_history

STATE_FILES = (
    "data/seen_documents.json",
    "data/scan_history.json",
    "data/document_relationships.json",
    "data/relationship_scan_state.json",
    "data/review_queue.json",
    "data/sheets_export_queue.json",
    "data/discovered_sources.json",
    "data/source_retry_queue.json",
    "data/sequence_audit_state.json",
    "data/document_trace.json",
    "data/pdf_completion_queue.json",
    "data/deep_article_memory.json",
    "data/sheets_bootstrap.json",
)


def _read(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        # Partial writer snapshots intentionally omit files they do not own.
        return default
    except (OSError, ValueError, TypeError) as exc:
        # Never substitute an empty queue for an existing unreadable file.
        raise ValueError(f"Cannot read runtime state: {path.name}") from exc


# Top-level containers for each state file. Older queue versions may omit
# optional fields (e.g. PDF subjects), but an existing file must have its
# authoritative collection; an empty object is not an acknowledged empty queue.
STATE_COLLECTIONS = {
    "seen_documents": {"documents": dict, "urls": dict},
    "review_queue": {"items": dict},
    "sheets_export_queue": {"items": list},
    "discovered_sources": {"items": dict},
    "source_retry_queue": {"items": dict},
    "sequence_audit_state": {"references": dict},
    "document_trace": {"documents": dict},
    "pdf_completion_queue": {"items": dict},
    "deep_article_memory": {"items": dict},
}
LIST_STATES = {"scan_history", "document_relationships"}


def validate_state_tree(root):
    """Read-only preflight; reject corrupted or invalid snapshots before writes."""
    root = Path(root)
    for relative in STATE_FILES:
        path = root / relative
        try:
            raw = path.read_text(encoding="utf-8")
        except FileNotFoundError:
            # A scoped writer may not have copied this file.
            continue
        except (OSError, UnicodeError) as exc:
            raise ValueError(f"Cannot read runtime state: {path.name}") from exc
        try:
            value = json.loads(raw)
        except (ValueError, TypeError) as exc:
            raise ValueError(f"Invalid JSON runtime state: {path.name}") from exc
        expected = list if path.stem in LIST_STATES else dict
        if not isinstance(value, expected):
            raise ValueError(f"Invalid runtime state container: {path.name}")
        for key, kind in STATE_COLLECTIONS.get(path.stem, {}).items():
            if not isinstance(value.get(key), kind):
                raise ValueError(f"Invalid runtime state collection: {path.name}:{key}")
        if path.stem == "pdf_completion_queue" and "subjects" in value and not isinstance(value["subjects"], dict):
            raise ValueError("Invalid runtime state collection: pdf_completion_queue.json:subjects")


def _write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def merge_seen_documents(remote, local):
    merged = dict(remote or {})
    merged["version"] = max(int((remote or {}).get("version", 1)), int((local or {}).get("version", 1)))
    documents = dict((remote or {}).get("documents", {}))
    for identity, row in (local or {}).get("documents", {}).items():
        current = documents.get(identity)
        if current is None or str(row.get("last_seen", row.get("first_seen", ""))) >= str(current.get("last_seen", current.get("first_seen", ""))):
            documents[identity] = row
    urls = dict((remote or {}).get("urls", {}))
    urls.update((local or {}).get("urls", {}))
    merged["documents"] = documents
    merged["urls"] = urls
    # A union of serialized snapshots normally retains every legacy key.
    # The exact independently read-back KCB correction is a special
    # identity replacement; collapse only if the complete audited old and
    # replacement records agree (including the preserved history).
    old_key="number:4031/QĐ-BYT11|issuer:QĐ-BYT11|locality:|authority:"
    new_key="number:4031/QĐ-BYT|issuer:QĐ-BYT|locality:|authority:"
    # One input must actually carry the completed transition. Merging two
    # identical legacy snapshots is a no-op (including migration rehearsal).
    # The serialized scanner first repairs its own snapshot, so publishing
    # a repaired snapshot cannot resurrect the old key.
    clean_transition=any(new_key in snapshot.get("documents",{}) and old_key not in snapshot.get("documents",{})
                         for snapshot in (remote or {},local or {}))
    if old_key in documents and new_key in documents and clean_transition:
        from scripts.kcb_metadata_repair import reconcile_merged_repair
        merged = reconcile_merged_repair(merged)
    return merged


def merge_scan_history(remote, local, limit=SCAN_HISTORY_LIMIT):
    unique = {}
    for row in list(remote or []) + list(local or []):
        key = json.dumps(row, ensure_ascii=False, sort_keys=True)
        unique[key] = row
    rows = list(unique.values())
    rows.sort(key=lambda row: str(row.get("finished_at", "")))
    return trim_scan_history(rows, limit=limit)


def merge_source_retry_queue(remote, local):
    """Merge observations by timestamp without touching other runtime state."""
    items = dict(remote.get("items", {}))
    for url, row in local.get("items", {}).items():
        current = items.get(url)
        local_time = str(row.get("recovered_at") or row.get("last_failed_at") or "")
        remote_time = str((current or {}).get("recovered_at") or (current or {}).get("last_failed_at") or "")
        if current is None or local_time > remote_time:
            items[url] = row
        # Seconds-resolution ties cannot prove a later observation.
    return {"version": 1, "items": items,
            "updated_at": max(str(remote.get("updated_at", "")),
                              str(local.get("updated_at", "")))}


def merge_state_files(local_dir, repo_root="."):
    # Only the full scanner/receipt merge needs the HTML helper's dependencies.
    # The source audit publisher uses Python's standard library alone.
    from .relationship_tracer import merge_relationships
    local_root = Path(local_dir)
    root = Path(repo_root)
    # Preflight both complete remote state and scoped local snapshot before
    # touching any file, including the last authoritative receipt queue.
    validate_state_tree(root)
    validate_state_tree(local_root)
    seen_path = root / "data/seen_documents.json"
    local_seen_path = local_root / "data/seen_documents.json"
    remote_seen = _read(seen_path, {"version": 1, "documents": {}, "urls": {}})
    local_seen = _read(local_seen_path, {"version": 1, "documents": {}, "urls": {}})
    merged_seen = merge_seen_documents(remote_seen, local_seen)
    _write(seen_path, merged_seen)

    history_path = root / "data/scan_history.json"
    local_history_path = local_root / "data/scan_history.json"
    merged_history = merge_scan_history(_read(history_path, []), _read(local_history_path, []))
    _write(history_path, merged_history)

    relations_path = root / "data/document_relationships.json"
    local_relations_path = local_root / "data/document_relationships.json"
    remote_relations = [
        row for row in _read(relations_path, [])
        if row.get("source_doc_number") and row.get("source_doc_number") != "Đang cập nhật"
    ]
    local_relations = [
        row for row in _read(local_relations_path, [])
        if row.get("source_doc_number") and row.get("source_doc_number") != "Đang cập nhật"
    ]
    relations = merge_relationships(remote_relations, local_relations)
    _write(relations_path, relations)

    cursor_path = root / "data/relationship_scan_state.json"
    local_cursor_path = local_root / "data/relationship_scan_state.json"
    if local_cursor_path.exists():
        _write(cursor_path, _read(local_cursor_path, {"next_candidate": 0}))

    # Merge review records by canonical URL; keep pending items and accumulated evidence.
    review_path = root / "data/review_queue.json"
    local_review_path = local_root / "data/review_queue.json"
    remote_review = _read(review_path, {"version": 1, "items": {}})
    local_review = _read(local_review_path, {"version": 1, "items": {}})
    review_items = dict(remote_review.get("items", {}))
    for url, row in local_review.get("items", {}).items():
        current = dict(review_items.get(url, {}))
        attempts = max(int(current.get("attempts", 0)), int(row.get("attempts", 0)))
        current.update(row)
        current["attempts"] = attempts
        review_items[url] = current
    _write(review_path, {"version": 1, "items": review_items,
                         "updated_at": max(str(remote_review.get("updated_at", "")), str(local_review.get("updated_at", "")))})

    # Export jobs are retained until Apps Script explicitly confirms them.
    export_path = root / "data/sheets_export_queue.json"
    local_export_path = local_root / "data/sheets_export_queue.json"
    remote_export = _read(export_path, {"version": 1, "items": []})
    local_export = _read(local_export_path, {"version": 1, "items": []})
    # The scanner workflow is serialized; its local queue is a complete snapshot
    # including all pre-run jobs plus this run's additions/acknowledgements.
    # Treat it as authoritative so successfully exported jobs can actually be cleared.
    if local_export_path.exists():
        export_items = list(local_export.get("items", []))
    else:
        export_items = list(remote_export.get("items", []))
    _write(export_path, {"version": 1, "items": export_items})

    # Merge discovered source candidates; active sources take precedence.
    discovered_path = root / "data/discovered_sources.json"
    local_discovered_path = local_root / "data/discovered_sources.json"
    remote_discovered = _read(discovered_path, {"version": 1, "items": {}})
    local_discovered = _read(local_discovered_path, {"version": 1, "items": {}})
    discovered_items = dict(remote_discovered.get("items", {}))
    for url, row in local_discovered.get("items", {}).items():
        current = dict(discovered_items.get(url, {}))
        attempts = max(int(current.get("attempts", 0)), int(row.get("attempts", 0)))
        if current.get("status") != "active" or row.get("status") == "active":
            current.update(row)
        current["attempts"] = attempts
        discovered_items[url] = current
    _write(discovered_path, {"version": 1, "items": discovered_items,
                             "updated_at": max(str(remote_discovered.get("updated_at", "")),
                                               str(local_discovered.get("updated_at", "")))})

    # Merge failed-source retry state by the latest event timestamp.
    retry_path = root / "data/source_retry_queue.json"
    local_retry_path = local_root / "data/source_retry_queue.json"
    remote_retry = _read(retry_path, {"version": 1, "items": {}})
    local_retry = _read(local_retry_path, {"version": 1, "items": {}})
    _write(retry_path, merge_source_retry_queue(remote_retry, local_retry))

    # Merge sequence-audit attempts by the newest check timestamp so overlapping
    # runs do not erase retry cooldowns or repeat the same missing-number searches.
    sequence_path = root / "data/sequence_audit_state.json"
    local_sequence_path = local_root / "data/sequence_audit_state.json"
    remote_sequence = _read(sequence_path, {"version": 1, "references": {}})
    local_sequence = _read(local_sequence_path, {"version": 1, "references": {}})
    sequence_items = dict(remote_sequence.get("references", {}))
    for reference, row in local_sequence.get("references", {}).items():
        current = sequence_items.get(reference)
        if current is None or str(row.get("last_checked_at", "")) >= str(current.get("last_checked_at", "")):
            sequence_items[reference] = row
    _write(sequence_path, {"version": 1, "references": sequence_items})

    # Preserve the one-time migration marker across the workflow's reset-to-main merge.
    # Merge per-document trace records by latest lifecycle timestamp.
    trace_path = root / "data/document_trace.json"
    local_trace_path = local_root / "data/document_trace.json"
    remote_trace = _read(trace_path, {"version": 1, "documents": {}})
    local_trace = _read(local_trace_path, {"version": 1, "documents": {}})
    trace_documents = dict(remote_trace.get("documents", {}))
    for key, row in local_trace.get("documents", {}).items():
        current = trace_documents.get(key)
        if current is None or str(row.get("last_updated_at", "")) >= str(current.get("last_updated_at", "")):
            trace_documents[key] = row
    if len(trace_documents) > 5000:
        ordered = sorted(trace_documents.items(), key=lambda item: item[1].get("last_updated_at", ""))
        trace_documents = dict(ordered[-5000:])
    _write(trace_path, {"version": 1, "documents": trace_documents,
                        "updated_at": max(str(remote_trace.get("updated_at", "")),
                                          str(local_trace.get("updated_at", "")))})

    # Scanner jobs share a lock. Preserve the complete current PDF task state;
    # older workflows without this file cannot erase it.
    pdf_path = root / "data/pdf_completion_queue.json"
    local_pdf_path = local_root / "data/pdf_completion_queue.json"
    if local_pdf_path.exists():
        _write(pdf_path,_read(local_pdf_path,{"version":1,"items":{}}))

    deep_path = root / "data/deep_article_memory.json"
    local_deep_path = local_root / "data/deep_article_memory.json"
    if local_deep_path.exists():
        entries=dict(_read(deep_path,{"items":{}}).get("items",{}))
        for key,row in _read(local_deep_path,{"items":{}}).get("items",{}).items():
            if key not in entries or row.get("updated_at","")>=entries[key].get("updated_at",""):
                entries[key]=row
        _write(deep_path,{"version":1,"items":entries})

    bootstrap_path = root / "data/sheets_bootstrap.json"
    local_bootstrap_path = local_root / "data/sheets_bootstrap.json"
    if local_bootstrap_path.exists():
        _write(bootstrap_path, _read(local_bootstrap_path, {}))

    return {
        "documents": len(merged_seen["documents"]),
        "history": len(merged_history),
        "relationships": len(relations),
    }



def merge_scoped_state_files(local_dir, repo_root, writer):
    """Merge only the declared scoped writer's state into a private projection.

    Both authoritative and local containers are preflighted, and the complete
    scoped snapshot must exist. Reuse the existing merge semantics, then copy
    back only paths owned by the writer. No unrelated JSON is reserialized.
    The caller still has to perform the immutable expected-head CAS preflight.
    """
    import os
    import shutil
    import tempfile
    from scripts.state_generation import SCOPES

    if writer not in {"pdf_publish", "delivery", "source_audit"}:
        raise ValueError("Unknown scoped state writer")
    expected=set(SCOPES[writer])
    root=Path(repo_root).resolve()
    local=Path(local_dir).resolve()
    present={str(path.relative_to(local)) for path in (local/"data").glob("*.json")}
    if present!=expected:
        raise ValueError("Incomplete or out-of-scope state snapshot")
    for path in expected:
        for parent in (root,local):
            file=parent/path
            if file.is_symlink() or not file.is_file():
                raise ValueError("Missing or irregular scoped state: "+path)
    validate_state_tree(root)
    validate_state_tree(local)
    # Place staging on the checkout's filesystem so os.replace is atomic for
    # each resulting file. A failed merge never copies a partial projection.
    with tempfile.TemporaryDirectory(prefix=".ttt-scoped-merge-",dir=root) as tmp:
        stage=Path(tmp)
        for path in sorted(expected):
            dest=stage/path
            dest.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(root/path,dest)
        if writer == "source_audit":
            path = "data/source_retry_queue.json"
            merged = merge_source_retry_queue(_read(stage/path, {}), _read(local/path, {}))
            _write(stage/path, merged)
        else:
            merge_state_files(local,stage)
        validate_state_tree(stage)
        changed=[]
        for path in sorted(expected):
            if (root/path).read_bytes()!=(stage/path).read_bytes():
                changed.append(path)
        for path in changed:
            os.replace(stage/path,root/path)
    return {"writer":writer,"scoped_files":len(expected),"changed_files":len(changed)}

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--local-dir", required=True)
    parser.add_argument("--repo-root", default=".")
    parser.add_argument("--writer", choices=("pdf_publish","delivery","source_audit"))
    args = parser.parse_args()
    result = (merge_scoped_state_files(args.local_dir,args.repo_root,args.writer) if args.writer
              else merge_state_files(args.local_dir,args.repo_root))
    print("[MEMORY MERGE] " + json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
