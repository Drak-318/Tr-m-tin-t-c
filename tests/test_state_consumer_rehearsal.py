"""Consumer parity tests use only synthetic local state."""
import json
from pathlib import Path
import tempfile
import unittest

from scripts.state_consumer_rehearsal import compare_mcp, prove_complete_writer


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

    def test_complete_writer_preserves_queues_and_detects_divergent_snapshot(self):
        from scripts.state_inventory import RUNTIME
        defaults={
            "seen_documents":{"documents":{"x":{"last_seen":"2026-12-31"}},"urls":{"https://example.invalid/x":"x"}},
            "scan_history":[{"run_id":"fixture","finished_at":"2026-12-31"}],
            "document_relationships":[],
            "relationship_scan_state":{},
            "review_queue":{"items":{}},
            "sheets_export_queue":{"items":[{"queued_at":"pending","new_docs":[{"identity":"x"}]}]},
            "discovered_sources":{"items":{}},
            "source_retry_queue":{"items":{}},
            "sequence_audit_state":{"references":{}},
            "document_trace":{"documents":{}},
            "pdf_completion_queue":{"items":{"conflict":{"status":"ready","last_error":"URL_CONFLICT"}}},
            "deep_article_memory":{"items":{}},
            "sheets_bootstrap":{},
            "scheduler_health":{"last_success":"2026-12-31"},
        }
        self.assertEqual(set(defaults),set(RUNTIME))
        for root in (self.raw,self.restored):
            for name,value in defaults.items():self.put(root,name,value)
        expected={f:f.read_bytes() for root in (self.raw,self.restored) for f in root.glob("*.json")}
        result=prove_complete_writer(self.raw,self.restored)
        self.assertEqual(result["complete_writer_checks"],1)
        self.assertEqual(result["complete_writer_documents"],1)
        self.assertEqual(result["complete_writer_history"],1)
        for f,value in expected.items():self.assertEqual(f.read_bytes(),value)
        self.put(self.restored,"pdf_completion_queue",{"items":{}})
        with self.assertRaisesRegex(ValueError,"hydration parity mismatch"):
            prove_complete_writer(self.raw,self.restored)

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
