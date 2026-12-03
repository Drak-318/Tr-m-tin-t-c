import unittest
from datetime import datetime, timezone, timedelta
from scanner.pdf_completion import pending_original_reviews, completion_document

class PendingOriginalVisibilityTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 3, 2, 19, tzinfo=timezone.utc)
        self.ref = "101/2026/TT-BGDĐT"
        self.url = "https://luatvietnam.vn/giao-duc/thong-tu-101-2026.html"
        self.queue = {"items": {self.ref: {
            "doc_number": self.ref, "title": "Thông tư 101/2026/TT-BGDĐT",
            "status": "pending", "origin": "discovery",
            "first_discovered_at": (self.now-timedelta(days=2)).isoformat(),
            "retry_after": (self.now+timedelta(hours=2)).isoformat(),
            "sources": [self.url]}}}

    def test_visible_during_cooldown_and_after_24_hours(self):
        rows = pending_original_reviews(self.queue, {}, now=self.now)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["doc_number"], self.ref)

    def test_unacknowledged_review_remains_visible(self):
        rows = pending_original_reviews(self.queue, {}, now=self.now)
        self.assertEqual(len(rows), 1)
        self.assertEqual(len(pending_original_reviews(self.queue, {self.url: rows[0]}, now=self.now)), 1)
        self.assertEqual(pending_original_reviews(self.queue, {self.url: dict(rows[0], exported_to_sheets=True)}, now=self.now), [])

    def test_old_proof_not_exported(self):
        entry = {"doc_number": self.ref, "proof": {
            "date": "2026-09-01", "attachment_url": "https://moet.gov.vn/test.pdf",
            "attachment_kind": "pdf", "date_source": "document_first_page",
            "doc_number": self.ref}}
        self.assertIsNone(completion_document(entry, now=self.now))

if __name__ == "__main__":
    unittest.main()
