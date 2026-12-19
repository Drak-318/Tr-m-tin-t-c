import unittest
from datetime import datetime
from zoneinfo import ZoneInfo
from scanner.deduplication import delivery_match_urls, document_identity
from scanner.persistent_memory import RunSeenIndex
from scanner.normalizer import classify_for_delivery
from scanner.fast_lane import prepare_fast_document
from scanner.pdf_completion import document_delivery_link


class DeliverySpeedTests(unittest.TestCase):
    def test_distinct_signed_files_on_one_article_are_not_duplicates(self):
        page="https://ninhbinh.gov.vn/thong-tin-chi-dao-dieu-hanh/a"
        one="https://ninhbinh.gov.vn/a.pdf"
        two="https://ninhbinh.gov.vn/b.pdf"
        index=RunSeenIndex()
        index.add("number:one",page,one)
        self.assertFalse(index.contains("number:two",*delivery_match_urls(page,two,True)))
        self.assertTrue(index.contains("number:one",*delivery_match_urls(page,one,True)))
        self.assertTrue(index.contains("number:two",*delivery_match_urls(page,two,False)))

    def test_verified_catalog_fast_delivery_before_pdf(self):
        now=datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).date()
        number=f"80/{now.year}/TT-BYT"
        page="https://vanban.chinhphu.vn/?pageid=27160&docid=220123"
        row={"title":f"Thông tư {number} quy định hướng dẫn chuyên môn", "doc_number":number,
             "doc_type":"Thông tư","agency":"Bộ Y tế","link":page,"issue_date":now.isoformat(),
             "structured_issue_date_evidence":True,"structured_number_evidence":True}
        doc=prepare_fast_document({"name":"Cổng Chính phủ","group":"Văn Bản TW"},row,{"items":{}},today=now)
        self.assertIsNotNone(doc)
        self.assertEqual(doc["link"],page)
        self.assertIn("hậu kiểm",doc["attachment_status"])
        self.assertFalse(doc["attachment_url"])
        row["structured_issue_date_evidence"]=False
        self.assertIsNone(prepare_fast_document({"name":"Cổng Chính phủ","group":"Văn Bản TW"},row,{"items":{}},today=now))

    def test_verified_ministry_detail_allowed_but_news_not(self):
        row={"link":"https://moh.gov.vn/?pageid=52444&p_steering=681235","doc_number":"80/2026/TT-BYT",
             "issue_date":"2026-12-18","structured_issue_date_evidence":True,"structured_number_evidence":True}
        self.assertTrue(document_delivery_link(row))
        self.assertFalse(document_delivery_link({**row,"structured_issue_date_evidence":False}))
        self.assertFalse(document_delivery_link({**row,"link":"https://moh.gov.vn/tin-noi-bat/abc"}))

    def test_local_verified_policy_survives_missing_keyword(self):
        today=datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).date()
        num=f"18/{today.year}/QĐ-UBND"
        args=(f"Quyết định {num} về việc ban hành quy chế phối hợp liên ngành","UBND tỉnh An Giang","Quyết định",num,"Địa phương")
        evidence={"structured_issue_date_evidence":True,"structured_number_evidence":True}
        self.assertTrue(classify_for_delivery(*args,issue_date=today.isoformat(),evidence=evidence)[0])
        self.assertFalse(classify_for_delivery(*args,issue_date=today.isoformat())[0])
        self.assertFalse(classify_for_delivery(*args,issue_date="2000-01-01",evidence=evidence)[0])
