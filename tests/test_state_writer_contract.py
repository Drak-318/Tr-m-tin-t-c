"""Storage migration safety contract for existing main-branch producers."""
import json
from pathlib import Path
import re
import tempfile
import unittest

from scanner.state_merge import STATE_FILES, merge_state_files, validate_state_tree
from scripts.state_inventory import RUNTIME


ROOT = Path(__file__).resolve().parents[1]


class StateWriterContractTests(unittest.TestCase):
    def test_full_scan_writers_preserve_same_runtime_state(self):
        expected = {"data/" + name + ".json" for name in RUNTIME if name != "scheduler_health"}
        self.assertEqual(set(STATE_FILES), expected)
        for workflow, count in (("auto_scan.yml", 2), ("priority_backup.yml", 1),
                                ("recovery_scan_once.yml", 1)):
            text = (ROOT / ".github/workflows" / workflow).read_text()
            lists = re.findall(r'MEMORY_FILES="([^"]+)"', text)
            self.assertEqual(len(lists), count, workflow)
            for paths in lists:
                self.assertEqual(set(paths.split()), expected, workflow)
                self.assertEqual(len(paths.split()), len(expected), workflow)
            self.assertIn("group: tram-tin-tuc-scan", text)
            self.assertIn("scanner.state_merge", text)
            self.assertEqual(text.count('SCAN_BASE="$(git rev-parse HEAD)"'),count,workflow)
            self.assertEqual(text.count('--expected "$SCAN_BASE" --current HEAD^ --candidate HEAD --writer scanner --branch main'),count,workflow)
            self.assertEqual(text.count("steps.save_state.outcome == 'failure'"),count,workflow)
            self.assertEqual(text.count("/tmp/scanner-memory-local/base_commit.txt"),count,workflow)
            self.assertEqual(text.count("Retain unsaved scanner state for recovery"),count,workflow)
            self.assertNotIn("git push origin HEAD:main",text)

    def test_real_committed_state_schema(self):
        # CI checks actual current state in addition to synthetic fixtures.
        validate_state_tree(ROOT)

    def fixture(self, tmp):
        root, local = Path(tmp) / "repo", Path(tmp) / "local"
        for path in (root, local):
            (path / "data").mkdir(parents=True)
        return root, local

    @staticmethod
    def put(root, name, value):
        (root / "data" / (name + ".json")).write_text(json.dumps(value), encoding="utf-8")

    def test_invalid_local_queue_fails_without_any_remote_writes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, local = self.fixture(tmp)
            self.put(root, "seen_documents", {"documents": {"remote": {"last_seen": "2026-12-24"}}, "urls": {}})
            self.put(local, "seen_documents", {"documents": {"new": {"last_seen": "2026-12-24"}}, "urls": {}})
            self.put(root, "sheets_export_queue", {"items": [{"id": "unacknowledged"}]})
            (local / "data/sheets_export_queue.json").write_text("{broken")
            before = {p.name: p.read_bytes() for p in (root / "data").iterdir()}
            with self.assertRaisesRegex(ValueError, "sheets_export_queue"):
                merge_state_files(local, root)
            self.assertEqual({p.name: p.read_bytes() for p in (root / "data").iterdir()}, before)

    def test_invalid_remote_pdf_queue_cannot_be_replaced_by_local(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, local = self.fixture(tmp)
            # Empty object is not a confirmed empty PDF queue.
            self.put(root, "pdf_completion_queue", {})
            self.put(local, "pdf_completion_queue", {"items": {}})
            with self.assertRaisesRegex(ValueError, "pdf_completion_queue"):
                merge_state_files(local, root)
            self.assertEqual(list((root / "data").iterdir()), [root / "data/pdf_completion_queue.json"])

    def test_scoped_source_writer_cannot_resurrect_delivered_pdf_or_export(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, local = self.fixture(tmp)
            self.put(root, "pdf_completion_queue", {"items": {"ref": {"status": "delivered", "proof": {"sha": "abc"}}}})
            self.put(root, "sheets_export_queue", {"items": []})
            self.put(local, "source_retry_queue", {"items": {"source": {"last_failed_at": "2026-12-24"}}})
            expected = (root / "data/pdf_completion_queue.json").read_bytes()
            merge_state_files(local, root)
            self.assertEqual((root / "data/pdf_completion_queue.json").read_bytes(), expected)
            self.assertEqual(json.loads((root / "data/sheets_export_queue.json").read_text())["items"], [])

    def test_attempt_counts_never_decrease_on_overlapping_writer(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, local = self.fixture(tmp)
            for name in ("review_queue", "discovered_sources"):
                self.put(root, name, {"items": {"url": {"attempts": 9, "status": "active"}}})
                self.put(local, name, {"items": {"url": {"attempts": 2, "status": "active"}}})
            merge_state_files(local, root)
            for name in ("review_queue", "discovered_sources"):
                value = json.loads((root / "data" / (name + ".json")).read_text())
                self.assertEqual(value["items"]["url"]["attempts"], 9)
