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
