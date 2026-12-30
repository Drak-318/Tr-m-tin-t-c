from unittest import TestCase
from unittest.mock import patch
from scanner import persistent_memory as pm
from scripts import mcp_server as server


class DeliveryTest(TestCase):
    @patch.object(pm, "_write_json")
    def test_receipt(self, write):
        state = {"documents": {}, "urls": {}}
        args = ("id", "12/QĐ-UBND", "UBND tỉnh Bắc Ninh", "https://example.org/a.pdf")
        doc = dict(zip(("identity", "doc_number", "agency", "link"), args),
                   title="Quyết định", category="local")
        pm.record_documents(state, [doc])
        self.assertFalse(pm.confirmed_delivery(state, *args))
        pm.record_documents(state, [doc], confirmed=True)
        self.assertTrue(pm.confirmed_delivery(state, *args))
        for i, value in enumerate(("other", "13/QĐ-UBND", "UBND tỉnh Lâm Đồng", "https://example.org/b.pdf")):
            self.assertFalse(pm.confirmed_delivery(state, *args[:i], value, *args[i+1:]))

    def test_summary(self):
        with patch.object(server, "read", return_value=[{"secret": "x", "duplicates": 2}]):
            self.assertEqual(server.scan_health(), {"runs": [{"duplicates": 2}]})
        with patch.object(server, "read", side_effect=FileNotFoundError):
            self.assertEqual(server.delivery_health()["review_queue"], "unavailable")

    def test_pdf_health_partitions_active_history_and_conflicts(self):
        queue = {"items": {
            "a": {"status": "pending"}, "b": {"status": "ready", "delivery_error": "URL_CONFLICT"},
            "c": {"status": "ready"}, "d": {"status": "manual_review"},
            "e": {"status": "delivered"}, "f": {"status": "excluded_old"},
            "g": {"status": "resolved_number_alias"}, "h": {"status": "unexpected"},
        }, "subjects": {"i": {"status": "pending"}, "j": {"status": "resolved_numbered_pdf"}}}
        with patch.object(server, "read", side_effect=lambda name: {
            "pdf_completion_queue": queue, "review_queue": {"items": {
                "a": {"status": "pending"}, "b": {"status": "already_seen"}}},
            "sheets_export_queue": {"items": []}, "seen_documents": {"documents": {}}
        }[name]):
            health = server.delivery_health()
        self.assertEqual(health["pdf_completion_queue"], 8)
        backlog = health["pdf_backlog"]
        self.assertEqual(backlog["numbered_active"], 4)
        self.assertEqual(backlog["ready_manual_conflicts"], 1)
        self.assertEqual(backlog["ready_without_manual_conflict"], 1)
        self.assertEqual(backlog["numbered_by_status"]["unknown"], 1)
        self.assertEqual(sum(backlog["numbered_by_status"].values()), 8)
        self.assertEqual(backlog["unnumbered_by_status"]["pending"], 1)
        self.assertEqual(health["review_by_status"]["already_seen"], 1)

    def test_corrupt_or_absent_state_is_not_zero(self):
        self.assertEqual(server.pdf_backlog_counts({"items": {}})["unnumbered_by_status"], "unavailable")
        counts = server.pdf_backlog_counts({"items": {"a": None, "b": {"status": []}}, "subjects": {}})
        self.assertEqual(counts["numbered_by_status"]["unknown"], 2)
        with patch.object(server, "read", return_value={"items": []}):
            health = server.delivery_health()
            self.assertEqual(health["pdf_backlog"], "unavailable")
            self.assertEqual(health["review_by_status"], "unavailable")

    def test_pdf_schema_matches_scanner(self):
        from scanner.pdf_completion import MANUAL_CONFLICT_CODES
        self.assertEqual(server.PDF_CONFLICTS, MANUAL_CONFLICT_CODES)
