import unittest
from datetime import datetime, timezone
from unittest.mock import patch

from scanner.pdf_completion import find_pdf, select_due, pdf_candidate_hints, completion_document

class PdfCandidateHintTests(unittest.TestCase):
    def setUp(self):
        self.ref = "107/2026/TT-BGDĐT"
        self.url = "https://moet.gov.vn/upload/107.pdf"
        self.now = datetime(2026,12,23,tzinfo=timezone.utc)
        self.hints = {self.ref: {"url": self.url}}
        self.row = {"doc_number": self.ref, "status": "pending", "attempts": 51,
                    "sources": ["https://moet.gov.vn/van-ban/example.html"],
                    "retry_after": "2026-12-24T00:00:00+00:00"}

    def test_new_hint_can_wake_once_without_defeating_cooldown(self):
        with patch("scanner.pdf_completion.pdf_candidate_hints", return_value=self.hints):
            q={"items": {self.ref: self.row}}
            self.assertEqual(len(select_due(q, 1, self.now)), 1)
            self.row["candidate_checks"]={self.url: 1}
            self.assertEqual(select_due(q, 1, self.now), [])
            self.row.pop("candidate_checks")
            self.row["status"]="delivered"
            self.assertEqual(select_due(q, 1, self.now), [])

    def test_direct_original_hint_uses_bounded_large_file_header_path(self):
        proof={"doc_number": self.ref, "attachment_kind":"pdf",
               "date_source":"document_first_page", "attachment_url":self.url, "date":"2026-12-04"}
        with patch("scanner.pdf_completion.pdf_candidate_hints", return_value=self.hints), \
             patch("scanner.review_evidence.verify_review_evidence",return_value=proof) as verify, \
             patch("scanner.collectors.search_central_reference_web") as search:
            self.assertEqual(find_pdf(self.row),proof)
            verify.assert_called_once()
            self.assertTrue(verify.call_args.args[0]["deep_file"])
            search.assert_not_called()
            self.assertIn(self.url,self.row["sources"])
            self.assertEqual(self.row["status"],"pending")  # lookup result is not a receipt

    def test_wrong_number_does_not_become_proof(self):
        proof={"doc_number":"108/2026/TT-BGDĐT", "attachment_kind":"pdf",
               "date_source":"document_first_page","attachment_url":self.url,"date":"2026-12-04"}
        with patch("scanner.pdf_completion.pdf_candidate_hints",return_value=self.hints), \
             patch("scanner.review_evidence.verify_review_evidence",return_value=proof), \
             patch("scanner.collectors.search_central_reference_web",return_value=([], "")):
            self.assertEqual(find_pdf(self.row),{})
            self.assertEqual(self.row["candidate_checks"][self.url],1)

    def test_government_original_410_uses_byte_identical_existing_pdf(self):
        ref="410/2026/NĐ-CP"
        source=pdf_candidate_hints()[ref]["url"]
        row={"doc_number":ref,"proof":{"doc_number":ref,"attachment_url":source,
             "attachment_kind":"pdf","date_source":"document_first_page","date":"2026-11-12"}}
        self.assertIn("bvhttdl.gov.vn/uploads/pdf/",completion_document(row,self.now)["link"])

    def test_exact_mst_cdn_original_requires_matching_ministry_catalogue(self):
        from scanner.pdf_completion import audited_pdf_proof, public_url
        ref="78/2026/TT-BKHCN"
        h=pdf_candidate_hints()[ref]
        row={"doc_number":ref,"status":"pending"}
        now=datetime(2026,12,25,tzinfo=timezone.utc)
        self.assertEqual(audited_pdf_proof(ref,row,{ref:h},now)["attachment_url"],h["url"])
        for change in ({"url":h["url"].replace("tt782026","tt792026")},
                       {"url":h["url"].replace("tt782026","phuluc-tt78")},
                       {"catalog_url":"https://other.gov.vn/van-ban-phap-luat/35602.htm"},
                       {"url":h["url"]+"?token=secret"},
                       {"url":h["url"].replace("mic.mediacdn.vn","other.mediacdn.vn")}):
            self.assertEqual(audited_pdf_proof(ref,row,{ref:{**h,**change}},now),{})
        self.assertEqual(public_url(h["url"].replace("/document/","/unrelated/")),"")
        self.assertEqual(row["status"],"pending")

if __name__=="__main__": unittest.main()
