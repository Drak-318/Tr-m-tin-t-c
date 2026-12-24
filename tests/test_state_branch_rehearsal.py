"""Offline migration rehearsal; never contacts GitHub or Sheets.

The test-only generation gate is deliberately conservative: a stale complete
queue snapshot cannot prove which missing entries were acknowledged. A future
cutover must enforce this gate (or an equivalent serialized CAS protocol).
"""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

from scanner.state_merge import merge_state_files, validate_state_tree
from scripts.state_inventory import RUNTIME, inventory
from scripts.state_snapshot import create, restore


def put(root, name, value):
    path = root / "data" / (name + ".json")
    path.parent.mkdir(exist_ok=True, parents=True)
    path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")


def read(root, name):
    return json.loads((root / "data" / (name + ".json")).read_text(encoding="utf-8"))


def git(root, *args):
    return subprocess.check_output(["git", "-C", str(root), *args], stderr=subprocess.STDOUT).decode().strip()


def commit(root, message):
    git(root, "add", "data")
    git(root, "commit", "-m", message)
    return git(root, "rev-parse", "HEAD")


def guarded_shadow_merge(writer, branch, expected):
    """Test-only generation check before invoking existing merge protocol."""
    if inventory(branch) != expected:
        raise ValueError("Stale generation; rebuild writer from current state")
    validate_state_tree(writer)
    merge_state_files(writer, branch)
    return inventory(branch)


class StateBranchRehearsalTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.main = self.root / "main"
        self.main.mkdir()
        git(self.main, "init", "-b", "code-main")
        git(self.main, "config", "user.email", "test@example.invalid")
        git(self.main, "config", "user.name", "Offline state fixture")
        initial = {
            "seen_documents": {"documents": {"old": {"last_seen": "2026-12-23"}}, "urls": {"https://example.invalid/old": "old"}},
            "scan_history": [{"finished_at": "2026-12-23"}],
            "document_relationships": [],
            "relationship_scan_state": {"next_candidate": 2},
            "review_queue": {"items": {"lead": {"attempts": 1, "status": "pending"}}},
            "sheets_export_queue": {"items": [{"queued_at": "old", "new_docs": [{"identity": "old"}]}]},
            "discovered_sources": {"items": {}},
            "source_retry_queue": {"items": {}},
            "sequence_audit_state": {"references": {}},
            "document_trace": {"documents": {}},
            "pdf_completion_queue": {"items": {"conflict": {"status": "ready", "last_error": "URL_CONFLICT"}, "pdf": {"status": "ready"}}},
            "deep_article_memory": {"items": {}},
            "sheets_bootstrap": {"completed_at": "2026-12-23"},
            "scheduler_health": {"last_success": "2026-12-23"},
        }
        self.assertEqual(set(initial), set(RUNTIME))
        for name, value in initial.items():
            put(self.main, name, value)
        self.base = commit(self.main, "Initial fixture")
        self.snapshot = self.root / "snapshot"
        create(self.main, self.base, self.snapshot)
        self.shadow = self.root / "data-shadow"
        git(self.main, "worktree", "add", "-b", "data-shadow", str(self.shadow), self.base)
        self.initial = inventory(self.main)
        self.assertEqual(inventory(self.shadow), self.initial)

    def test_serialized_scanner_and_publisher_branch_parity_and_rollback(self):
        scan = self.root / "scan"
        put(scan, "seen_documents", {"documents": {"new": {"last_seen": "2026-12-24"}}, "urls": {"https://example.invalid/new": "new"}})
        put(scan, "review_queue", {"items": {"lead": {"attempts": 2, "status": "pending"}}})
        put(scan, "sheets_export_queue", {"items": [
            {"queued_at": "old", "new_docs": [{"identity": "old"}]},
            {"queued_at": "new", "new_docs": [{"identity": "new"}]}]})
        after_scan = guarded_shadow_merge(scan, self.main, self.initial)
        self.assertEqual(guarded_shadow_merge(scan, self.shadow, self.initial), after_scan)
        commit(self.main, "Scan")
        commit(self.shadow, "Shadow scan")

        # Publisher fixture represents an explicit per-document ACK for old.
        # The new document remains unacknowledged; a PDF conflict stays pending.
        publisher = self.root / "publisher"
        put(publisher, "sheets_export_queue", {"items": [{"queued_at": "new", "new_docs": [{"identity": "new"}]}]})
        put(publisher, "pdf_completion_queue", {"items": {
            "conflict": {"status": "ready", "last_error": "URL_CONFLICT"},
            "pdf": {"status": "delivered"}}})
        put(publisher, "document_trace", {"documents": {
            "old": {"latest_status": "sheets_acknowledged", "last_updated_at": "2026-12-24"}}})
        after_publish = guarded_shadow_merge(publisher, self.main, after_scan)
        self.assertEqual(guarded_shadow_merge(publisher, self.shadow, after_scan), after_publish)
        commit(self.main, "Publisher")
        commit(self.shadow, "Shadow publisher")

        for branch in (self.main, self.shadow):
            self.assertEqual(set(read(branch, "seen_documents")["documents"]), {"old", "new"})
            self.assertEqual([doc["identity"] for job in read(branch, "sheets_export_queue")["items"] for doc in job["new_docs"]], ["new"])
            self.assertEqual(read(branch, "document_trace")["documents"]["old"]["latest_status"], "sheets_acknowledged")
            self.assertEqual(read(branch, "pdf_completion_queue")["items"]["pdf"]["status"], "delivered")
            self.assertEqual(read(branch, "pdf_completion_queue")["items"]["conflict"]["last_error"], "URL_CONFLICT")
            self.assertEqual(read(branch, "review_queue")["items"]["lead"]["attempts"], 2)
            self.assertEqual(inventory(branch)["scheduler_health"], self.initial["scheduler_health"])
        # Roll back into a brand-new staging directory, never over either branch.
        rolled_back = self.root / "rollback"
        restore(self.snapshot, rolled_back, root=self.main)
        self.assertEqual(inventory(rolled_back), self.initial)
        self.assertEqual(inventory(self.main), after_publish)
        self.assertEqual(inventory(self.shadow), after_publish)

    def test_stale_complete_writer_rejected_before_any_state_write(self):
        stale = self.root / "stale"
        stale.mkdir()
        for name in ("sheets_export_queue", "pdf_completion_queue"):
            put(stale, name, read(self.shadow, name))
        publisher = self.root / "publisher"
        put(publisher, "sheets_export_queue", {"items": []})
        put(publisher, "pdf_completion_queue", {"items": {
            "conflict": {"status": "ready", "last_error": "URL_CONFLICT"},
            "pdf": {"status": "delivered"}}})
        current = guarded_shadow_merge(publisher, self.shadow, self.initial)
        with self.assertRaisesRegex(ValueError, "Stale generation"):
            guarded_shadow_merge(stale, self.shadow, self.initial)
        self.assertEqual(inventory(self.shadow), current)
        self.assertEqual(read(self.shadow, "sheets_export_queue")["items"], [])
        self.assertEqual(read(self.shadow, "pdf_completion_queue")["items"]["pdf"]["status"], "delivered")
        self.assertEqual(inventory(self.main), self.initial)
