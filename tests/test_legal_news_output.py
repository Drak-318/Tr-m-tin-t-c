import unittest
from scanner.normalizer import is_legal_news_article, has_verified_original_attachment


class LegalNewsOutputTests(unittest.TestCase):
    def test_kim_hai_advice_article_not_a_resolution(self):
        from scanner.normalizer import classify_for_delivery
        page="https://luatkimhai.com/cam-nang/nghi-quyet-51-2026-tam-ngung-tam-hoan-xuat-canh-no-thue"
        title="Nghị quyết 51/2026: tạm ngưng hoãn xuất cảnh vì nợ thuế đến 2028"
        self.assertTrue(is_legal_news_article(page))
        self.assertTrue(is_legal_news_article(page.replace(".com/cam-nang/",".com/en/cam-nang/")))
        self.assertFalse(is_legal_news_article("https://luatkimhai.com/van-ban/nghi-quyet-51-2026"))
        self.assertFalse(is_legal_news_article("https://luatkimhai.com/cam-nang"))
        self.assertFalse(is_legal_news_article(page.replace("luatkimhai.com","another.example")))
        row={"source_url":page,"published_date":"2027-01-01"}
        self.assertEqual(classify_for_delivery(title,"Luật Kim Hải","Nghị quyết","","Văn Bản TW",evidence=row),(False,95))
        ref="51/2026/NQ-CP"
        self.assertEqual(classify_for_delivery(title,"Chính phủ","Nghị quyết",ref,"Văn Bản TW",evidence={**row,"doc_number":ref}),(False,95))
        verified={**row,"doc_number":ref,"attachment_url":"https://datafiles.chinhphu.vn/cpp/files/vbpq/2026/12/51_2026_nq-cp_25122026-signed.signed.pdf","date_source":"document_first_page","issue_date":"2026-12-25"}
        self.assertTrue(has_verified_original_attachment(verified))
        self.assertTrue(classify_for_delivery("Nghị quyết 51/2026/NQ-CP về chính sách quản lý thuế","Chính phủ","Nghị quyết",ref,"Văn Bản TW",issue_date="2026-12-25",evidence=verified)[0])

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
