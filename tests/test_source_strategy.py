import unittest
from unittest.mock import patch,Mock
from scanner.source_strategy import needs_quality_recovery, yield_counts,method_plan
from scanner.collectors import scan_source,_automatic_official_feed_url
from scanner.quality_audit import audit_source_outcomes
class StrategyTests(unittest.TestCase):
    def test_noise_not_coverage(self):
        items=[{"title":"Thông tin liên hệ các cơ quan trên địa bàn","link":"https://a.gov.vn/contact"}]
        self.assertTrue(needs_quality_recovery(items,{"quality_recovery":True}))
        self.assertEqual(yield_counts(items)["document_candidates"],0)
        self.assertFalse(needs_quality_recovery(items,{"quality_recovery":True,"mode":"rss"}))
    def test_api_lead_distinguished(self):
        a=audit_source_outcomes([{"source":{"url":"https://a.gov.vn"},"result":{"items":[],"primary_access_ok":True,"document_leads":[{"doc_number":"168/2026/TT-BTC"}]}}])
        self.assertEqual(a["counts"]["numbered_leads"],1)
        self.assertEqual(a["counts"]["items_collected"],0)
        self.assertFalse(a["sources"][0]["coverage_warning"])
    def test_browser_supplement_preserves_http_items(self):
        source={"name":"X","url":"https://example.gov.vn/list"}
        original={"title":"Tin địa phương hôm nay về hoạt động cơ quan","link":"https://example.gov.vn/a"}
        recovered={"title":"Thông tư 168/2026/TT-BTC quy định đấu thầu","link":"https://example.gov.vn/b"}
        with patch("scanner.collectors._collect_primary",return_value=([original],1,200)),patch("scanner.browser_collector.fetch_rendered_html",return_value=("<html></html>",source["url"])),patch("scanner.collectors.parse_html_items",return_value=([recovered],None)),patch("scanner.collectors._automatic_official_feed_url",return_value=None):
            r=scan_source(source,{"quality_recovery":True,"browser_fallback":True,"max_items":1})
        self.assertEqual({x["link"] for x in r["items"]},{original["link"],recovered["link"]})
    def test_official_feed_extended_without_cross_domain(self):
        self.assertIsNotNone(_automatic_official_feed_url("https://abc.dcs.vn/van-ban"))
        self.assertIsNone(_automatic_official_feed_url("https://example.com/"))
        self.assertEqual(method_plan({"url":"https://muasamcong.mof.gov.vn/vi/legal-documents"},{"parser":"egp_public_catalog"})["primary"],"public_api")
    def test_all_stale_candidates_trigger_recovery_but_unknown_do_not(self):
        old={"title":"Thông tư 12/2020/TT-BTC quy định về thuế","link":"https://a.gov.vn/a","issue_date":"2020-01-01"}
        self.assertTrue(needs_quality_recovery([old],{"quality_recovery":True}))
        self.assertFalse(needs_quality_recovery([{**old,"issue_date":None}],{"quality_recovery":True}))
