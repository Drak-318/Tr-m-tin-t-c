import unittest
from scanner.normalizer import is_legal_news_article, has_verified_original_attachment


class LegalNewsOutputTests(unittest.TestCase):
    def test_observed_editorial_url_is_not_an_original_record(self):
        self.assertTrue(is_legal_news_article("https://luatvietnam.vn/tin-van-ban-moi/khach-san-nghi-duong-tu-4-sao-co-the-duoc-giam-toi-da-30-tien-thue-dat-trong-5-nam-186-116490-article.html"))
        self.assertTrue(is_legal_news_article("https://thuvienphapluat.vn/chinh-sach-phap-luat/tin-tuc/123"))
        self.assertTrue(is_legal_news_article("https://baochinhphu.vn/chuong-trinh-102261223174331392.htm"))
        self.assertFalse(is_legal_news_article("https://chinhphu.vn/?pageid=27160&docid=220724"))
        self.assertFalse(is_legal_news_article("https://luatvietnam.vn/giao-duc/thong-tu-100-2026-458619-d1.html"))
        self.assertFalse(is_legal_news_article("https://luatvietnam.vn/cong-nghiep/du-thao-457423-d10.html"))
        self.assertFalse(is_legal_news_article("https://thuvienphapluat.vn/van-ban/Giao-duc/Thong-tu-100.aspx"))
    def test_attachment_url_alone_is_insufficient(self):
        row={"attachment_url":"https://example.gov.vn/document.pdf","doc_number":"100/2026/TT-BGDĐT"}
        self.assertFalse(has_verified_original_attachment(row))
        self.assertTrue(has_verified_original_attachment({**row,"date_source":"document_first_page"}))
        self.assertFalse(has_verified_original_attachment({**row,"date_source":"document_first_page","doc_number":""}))
