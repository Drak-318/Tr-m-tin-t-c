import unittest
from unittest.mock import patch
from scanner.pdf_backlog_report import report_rows,publish_snapshot,HEADERS
class BacklogReportTests(unittest.TestCase):
    def test_open_records_only_and_safe_url(self):
        q={"items":{"1/2026/NĐ-CP":{"status":"ready","proof":{"date":"2026-12-01","attachment_url":"https://example.gov.vn/a.pdf"},"sources":["https://example.gov.vn/?token=secret"]},"2/2026/NĐ-CP":{"status":"delivered"}},"subjects":{"x":{"status":"pending","title":"Pending subject"}}}
        rows=report_rows(q)
        self.assertEqual(len(rows),2);self.assertEqual(len(rows[0]),len(HEADERS));self.assertEqual(rows[0][10],"");self.assertEqual(rows[0][11],"https://example.gov.vn/a.pdf")
    @patch("scanner.sheets._post")
    def test_old_receiver_not_called(self,post):
        self.assertFalse(publish_snapshot({},{"version":"15.15"}));post.assert_not_called()
    @patch("scanner.sheets._post")
    def test_receipt_required(self,post):
        post.return_value={"status":"pdf_backlog_saved","rows":1}
        with self.assertRaises(RuntimeError):publish_snapshot({},{"pdf_backlog_snapshot":1})

class ReviewedPublicDownloadTests(unittest.TestCase):
    def test_exact_public_download_is_visible_but_never_a_receipt(self):
        from datetime import datetime,timezone
        from scanner.pdf_manual_download import load_manual_download_audits,reviewed_download
        from scanner.pdf_backlog_report import MANUAL_STATUS
        import copy
        now=datetime(2026,12,31,9,tzinfo=timezone.utc)
        audits=load_manual_download_audits()
        self.assertEqual(set(audits),{"87/2026/TT-BCT","89/2026/TT-BCT","90/2026/TT-BCT"})
        for ref,a in audits.items():
            row={"doc_number":ref,"status":"pending","title":"pending","last_error":"SourceLookupError","attempts":4,"sources":[]}
            q={"items":{ref:row}}
            before=copy.deepcopy(q)
            cells=report_rows(q,now)[0]
            self.assertEqual(cells[1],MANUAL_STATUS)
            self.assertEqual(cells[3:5],["Bộ Công Thương","2026-12-30"])
            self.assertIn("SourceLookupError",cells[5])
            self.assertEqual(cells[10],a["download_page"])
            self.assertEqual(cells[11],"")
            self.assertEqual(q,before)
            for v in ({"doc_number":"99/2026/TT-BCT"},{"status":"ready"},{"receipt_status":"pdf_updated"},{"proof":{"attachment_url":"https://example.gov.vn/a.pdf"}}):
                self.assertEqual(reviewed_download(ref,{**row,**v},audits,now),{})
            for v in ({"direct_pdf_url":"https://example.gov.vn/a.pdf"},{"download_page":a["download_page"]+"&token=x"},{"sha256":"not a sha"},{"agency":"Bộ Tài chính"},{"size_bytes":1},{"pages":1}):
                self.assertEqual(reviewed_download(ref,row,{ref:{**a,**v}},now),{})
            self.assertEqual(reviewed_download(ref,row,audits,datetime(2027,1,9,tzinfo=timezone.utc)),{})
            self.assertEqual(reviewed_download(ref,row,audits,datetime(2026,12,30,tzinfo=timezone.utc)),{})
