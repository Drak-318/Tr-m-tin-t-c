import unittest
from datetime import datetime, timezone
from scanner.pdf_completion import triage_pdf_backlog

class PDFBacklogTriageTests(unittest.TestCase):
    def test_old_proof_is_retained_as_terminal_not_delivered(self):
        ref="06/2026/TT-BGDĐT"
        row={"status":"manual_review","doc_number":ref,"title":ref,
             "proof":{"date":"2026-02-15","doc_number":ref,"date_source":"document_first_page",
                      "attachment_kind":"pdf","attachment_url":"https://datafiles.chinhphu.vn/cpp/files/vbpq/2026/3/06-bgddt.pdf"}}
        q={"items":{ref:row}}
        result=triage_pdf_backlog(q,datetime(2026,12,8,tzinfo=timezone.utc))
        self.assertEqual(result["excluded_old"],1)
        self.assertEqual(row["status"],"excluded_old")
        self.assertIn("proof",row)

    def test_old_mismatched_reference_is_not_closed(self):
        ref="06/2022/NĐ-CP"
        row={"status":"manual_review","doc_number":ref,"title":"396/2026/NĐ-CP 26/10/2026",
             "proof":{"date":"2022-01-07","doc_number":ref,"date_source":"document_first_page",
                      "attachment_kind":"pdf","attachment_url":"https://datafiles.chinhphu.vn/cpp/files/vbpq/2022/01/06-nd.signed.pdf"}}
        q={"items":{ref:row}}
        result=triage_pdf_backlog(q,datetime(2026,12,8,tzinfo=timezone.utc))
        self.assertEqual(result["number_conflict"],1)
        self.assertEqual(row["status"],"manual_review")
        self.assertIn("396/2026/NĐ-CP",q["items"])
