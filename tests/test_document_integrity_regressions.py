import unittest
from unittest.mock import patch
from scanner.collectors import catalog_document_number, scan_source
from scanner.normalizer import is_draft_feedback_report


class DocumentIntegrityRegressionTests(unittest.TestCase):
    def test_luatvietnam_d2_is_a_document(self):
        title = "Quyết định 153/2026/QĐ-UBND của Ủy ban nhân dân tỉnh An Giang"
        url = "https://luatvietnam.vn/chinh-sach/quyet-dinh-153-2026-qd-ubnd-458569-d2.html"
        self.assertEqual(catalog_document_number(title,url,{"public_document_catalog":"luatvietnam"}),"153/2026/QĐ-UBND")

    def test_feedback_table_is_not_draft_instrument(self):
        self.assertTrue(is_draft_feedback_report("BẢNG TIẾP THU, GIẢI TRÌNH Ý KIẾN GÓP Ý: Dự thảo Quyết định"))
        self.assertFalse(is_draft_feedback_report("Dự thảo Quyết định ban hành quy định mới"))

    def test_unrelated_pdf_not_accepted_on_strict_news_source(self):
        base = "https://example.gov.vn/news"
        item = {"title":"Thông tư 12/2026/TT-BYT hướng dẫn thực hiện",
                "link":base+"/article", "doc_number":"12/2026/TT-BYT",
                "doc_type":"Thông tư","issue_date":"2026-11-25",
                "attachment_candidates":[{"url":base+"/profile.pdf","number":"","label":"PDF","scan":False}]}
        cfg = {"mode":"html","require_document_attachment":True,"strict_attachment_identity":True,
               "attachment_allowed_domains":["example.gov.vn"],"fallback_feed_urls":[],"max_header_checks":1}
        with patch("scanner.collectors._collect_primary",return_value=([item],1,200)), patch("scanner.collectors.enrich_items_from_detail",return_value=[item]), patch("scanner.collectors.verify_document_attachment",return_value=(base+"/profile.pdf","pdf","")), patch("scanner.collectors.fetch_document_header",return_value={}):
            result = scan_source({"url":base,"name":"News"},cfg)
        self.assertEqual(result["items"],[])
        self.assertIn("ATTACHMENT_IDENTITY_UNVERIFIED",result["error"])
