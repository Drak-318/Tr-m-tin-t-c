"""Consumer parity tests use only synthetic local state."""
import json
from pathlib import Path
import tempfile
import unittest

from scripts.state_consumer_rehearsal import compare_mcp


class StateConsumerRehearsalTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.raw = Path(tmp.name) / "raw"
        self.restored = Path(tmp.name) / "restored"
        for root in (self.raw, self.restored):
            root.mkdir()
            self.put(root, "scan_history", [{"run_id": "fixture", "sources": 2}])
            self.put(root, "review_queue", {"items": {}})
            self.put(root, "pdf_completion_queue", {"items": {"conflict": {"status": "ready"}}})
            self.put(root, "sheets_export_queue", {"items": []})
            self.put(root, "seen_documents", {"documents": {"x": {
                "agency": "Bộ Giáo dục và Đào tạo", "doc_number": "08/2026/TT-BGDĐT",
                "title": "Thông tư", "sheets_receipt": "ack"}}})

    @staticmethod
    def put(root, name, value):
        (root / (name + ".json")).write_text(json.dumps(value), encoding="utf-8")

    def test_all_mcp_consumers_match(self):
        self.assertEqual(compare_mcp(self.raw, self.restored), 6)

    def test_lost_receipt_is_detected(self):
        self.put(self.restored, "seen_documents", {"documents": {}})
        with self.assertRaisesRegex(ValueError, "MCP parity mismatch"):
            compare_mcp(self.raw, self.restored)

    def test_missing_queue_is_not_equal_to_empty(self):
        (self.restored / "pdf_completion_queue.json").unlink()
        with self.assertRaisesRegex(ValueError, "did not load"):
            compare_mcp(self.raw, self.restored)
