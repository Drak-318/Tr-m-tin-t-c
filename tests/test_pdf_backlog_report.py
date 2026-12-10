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
