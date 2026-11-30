import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scanner import document_trace


class DocumentTraceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "document_trace.json"
        document_trace.reset_document_trace_cache()
        self.patch = patch.object(document_trace, "TRACE_PATH", self.path)
        self.patch.start()

    def tearDown(self):
        document_trace.flush_document_trace()
        self.patch.stop()
        document_trace.reset_document_trace_cache()
        self.temp.cleanup()

    def test_tracks_lifecycle_by_canonical_url(self):
        doc = {"link": "https://example.gov.vn/a?utm_source=x", "title": "Nghị định 1/2026/NĐ-CP"}
        first = document_trace.record_document_trace(doc, "collection", "collected")
        second = document_trace.record_document_trace(
            {**doc, "link": "https://example.gov.vn/a"}, "date", "pending_date_verification",
            "Chưa có ngày ban hành"
        )
        self.assertEqual(first, second)
        row = document_trace.load_document_trace()[first]
        self.assertEqual(row["latest_status"], "pending_date_verification")
        self.assertEqual(row["stages"]["collection"]["status"], "collected")
        self.assertEqual(row["stages"]["date"]["reason"], "Chưa có ngày ban hành")

    def test_tracks_old_duplicate_ready_and_delivery_states(self):
        doc = {"link": "https://example.gov.vn/doc", "title": "Văn bản thử"}
        for status in ("excluded_old", "duplicate", "ready_for_delivery", "sheets_acknowledged"):
            document_trace.record_document_trace(doc, "lifecycle", status)
        counts = document_trace.document_trace_counts()
        self.assertEqual(counts["records"], 1)
        self.assertEqual(counts["by_status"]["sheets_acknowledged"], 1)
        row = next(iter(document_trace.load_document_trace().values()))
        self.assertEqual(len(row["events"]), 4)

    def test_trace_flush_writes_buffered_state_atomically(self):
        key = document_trace.record_document_trace(
            {"link": "https://example.gov.vn/flush", "title": "Văn bản thử"},
            "collection", "collected"
        )
        self.assertFalse(self.path.exists())
        document_trace.flush_document_trace()
        self.assertTrue(self.path.exists())
        self.assertIn(key, document_trace.load_document_trace())

    def test_trace_does_not_store_unapproved_metadata_or_content(self):
        doc = {"link": "https://example.gov.vn/doc", "title": "Văn bản thử", "body": "private full text"}
        key = document_trace.record_document_trace(
            doc, "delivery", "delivery_retry", metadata={"token": "secret", "http_status": 503}
        )
        row = document_trace.load_document_trace()[key]
        self.assertNotIn("body", row)
        self.assertNotIn("token", str(row))
        self.assertEqual(row["events"][-1]["metadata"]["http_status"], "503")


if __name__ == "__main__":
    unittest.main()
