import unittest
from unittest.mock import patch
from scanner.collectors import search_central_reference_web
from scanner.quality_audit import audit_source_outcomes

class ContextualSearchTests(unittest.TestCase):
    def test_law_and_resolution_shared_number_not_confused(self):
        with patch("ddgs.DDGS") as provider:
            provider.return_value.text.return_value=[
                  {"title":"Nghị quyết số 60/2026/QH16","href":"https://vanban.chinhphu.vn/?docid=1"},
                  {"title":"Luật Đấu thầu số 60/2026/QH16","href":"https://vanban.chinhphu.vn/?docid=2"}]
            rows,error=search_central_reference_web("60/2026/QH16",["vanban.chinhphu.vn"],context_title="Luật Đấu thầu",expected_type="Luật")
        self.assertFalse(error)
        self.assertEqual([r["link"] for r in rows],["https://vanban.chinhphu.vn/?docid=2"])
        self.assertIn('"Luật"',provider.return_value.text.call_args.args[0])
    def test_method_metrics_are_separate_from_delivery(self):
        a=audit_source_outcomes([{"source":{"url":"a"},"result":{"items":[],"primary_access_ok":True,"retrieval_method":"direct","duration":2,"sitemap_metrics":{"attempted":1,"leads":5,"errors":0}}}])
        self.assertEqual(a["methods"]["direct"]["reachable"],1)
        self.assertEqual(a["sitemap"]["leads"],5)
        self.assertEqual(a["methods"]["direct"]["items"],0)
