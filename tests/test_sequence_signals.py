import unittest
from datetime import date
from scanner.sequence_signals import build_sequence_index, sequence_key, review_hint, review_order
from scanner.normalizer import is_legal_news_article


class SequenceSignalTests(unittest.TestCase):
    def setUp(self):
        self.rows=[
            {"doc_number":"429/2026/NĐ-CP","doc_type":"Nghị định","date_basis":"issue_date","document_date":"2026-11-29"},
            {"doc_number":"432/2026/NĐ-CP","doc_type":"Nghị định","date_basis":"issue_date","document_date":"2026-11-30"},
            {"doc_number":"99/2026/TT-BGDDT","doc_type":"Thông tư","date_basis":"issue_date","document_date":"2026-11-30"},
            {"doc_number":"168/2026/TT-BTC","doc_type":"Thông tư","date_basis":"issue_date","document_date":"2026-11-30"},
            {"doc_number":"999/2026/NĐ-CP","doc_type":"Nghị định","date_basis":"source_posted_date","document_date":"2026-11-30"},
            {"doc_number":"120/2026/TT-BGDĐT","doc_type":"Dự thảo","date_basis":"issue_date","document_date":"2026-11-30"},
        ]
        self.idx=build_sequence_index(self.rows,"2026",today=date(2026,12,2))

    def test_separate_issuer_series_and_alias(self):
        self.assertEqual(sequence_key("99/2026/TT-BGDDT","2026"),("TT-BGDĐT",99))
        self.assertEqual(review_hint({"doc_number":"100/2026/TT-BGDĐT"},self.idx,"2026")["anchor_number"],99)
        self.assertEqual(review_hint({"doc_number":"100/2026/TT-BTC"},self.idx,"2026")["anchor_number"],168)

    def test_new_and_missing_are_hints_only(self):
        gap=review_hint({"doc_number":"430/2026/NĐ-CP"},self.idx,"2026")
        self.assertEqual(gap["kind"],"near_gap")
        self.assertEqual(gap["lower_neighbor"]["number"],429)
        self.assertEqual(gap["upper_neighbor"]["number"],432)
        self.assertEqual(review_hint({"doc_number":"433/2026/NĐ-CP"},self.idx,"2026")["kind"],"frontier")
        self.assertNotIn("document_date",gap)
        self.assertNotIn("date",gap)

    def test_posted_dates_drafts_and_unrelated_years_are_not_anchors(self):
        self.assertEqual(max(self.idx["NĐ-CP"]),432)
        self.assertEqual(max(self.idx["TT-BGDĐT"]),99)
        self.assertEqual(review_hint({"doc_number":"433/2025/NĐ-CP"},self.idx,"2026")["priority"],0)
        self.assertEqual(review_hint({"doc_number":"432/2026/QĐ-TTG"},self.idx,"2026")["priority"],0)
        self.assertEqual(review_hint({"doc_number":""},self.idx,"2026")["priority"],0)

    def test_older_number_is_not_rejected_or_starved(self):
        old={"doc_number":"20/2026/NĐ-CP","link":"old","first_seen":"2026-01-01"}
        fresh=[{"doc_number":str(433+i)+"/2026/NĐ-CP","link":str(i),"first_seen":"2026-12-02"} for i in range(8)]
        self.assertEqual(review_hint(old,self.idx,"2026")["kind"],"older_sequence")
        selected=review_order([old]+fresh,self.idx,"2026",5)
        self.assertIn(old,selected)
        self.assertEqual(len(selected),5)

    def test_observed_tvpl_editorial_path(self):
        self.assertTrue(is_legal_news_article("https://thuvienphapluat.vn/chinh-sach-phap-luat-moi/vn/ho-tro-phap-luat/chinh-sach-moi/125760/thong-tu-100"))

    def test_conflicting_dates_cannot_anchor(self):
        rows=self.rows+[dict(self.rows[1],document_date="2026-11-28")]
        self.assertNotIn(432,build_sequence_index(rows,"2026",today=date(2026,12,2))["NĐ-CP"])
