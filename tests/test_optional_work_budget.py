import unittest
from unittest.mock import Mock, patch
from scanner.collectors import enrich_items_from_detail, optional_budget_exhausted


class OptionalBudgetTests(unittest.TestCase):
    def test_budget_preserves_listing_candidates(self):
        items=[{"title":"Thông tư 99/2026/TT-BGDĐT","link":"https://example.gov.vn/99"}]
        cfg={"detail_metadata_enrichment":True,"_optional_deadline":1}
        with patch("scanner.collectors.time.monotonic",return_value=2), patch("scanner.collectors.fetch_response") as fetch:
            result=enrich_items_from_detail(Mock(),items,"https://example.gov.vn",cfg)
        self.assertEqual(result,items)
        fetch.assert_not_called()
        self.assertTrue(cfg["_optional_budget_exhausted"])

    def test_unconfigured_budget_does_not_limit_work(self):
        self.assertFalse(optional_budget_exhausted({}))

    def test_slow_school_catalogue_and_pagination_share_optional_budget(self):
        from scanner.config import config_for_source, load_source_config
        root="https://kiemtra-phapche.hcm.edu.vn/van-ban/vbplus/41014/0/0/0"
        data=load_source_config()
        for u in (root,root+"?trang=16",root+"?trang=17",root+"?trang=2"):
            cfg=config_for_source({"url":u},data)
            self.assertEqual(cfg["optional_work_budget_seconds"],55)
            self.assertTrue(cfg["follow_pagination"])
        self.assertNotIn("optional_work_budget_seconds",config_for_source({"url":root.replace("41014","41015")},data))
        custom={"defaults":{},"sources":{root:{"optional_work_budget_seconds":80}}}
        self.assertEqual(config_for_source({"url":root},custom)["optional_work_budget_seconds"],80)
