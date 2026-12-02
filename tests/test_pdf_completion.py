import unittest
from datetime import datetime, timezone
from unittest.mock import patch
from scanner.pdf_completion import schedule, seed_existing, completion_document, verified_pdf, select_due
from scanner.sheets import complete_pdf

class PdfCompletionTests(unittest.TestCase):
    def setUp(self):
        self.news={"doc_number":"432/2026/NĐ-CP","doc_type":"Nghị định","agency":"Chính phủ","title":"Quy định mới về quỹ dự trữ phát hành tiền","link":"https://baochinhphu.vn/432.htm","document_date":"2026-12-01"}
        self.pdf={**self.news,"attachment_kind":"pdf","attachment_url":"https://datafiles.chinhphu.vn/432.pdf","date_source":"document_first_page","issue_date":"2026-12-01"}
        self.now=datetime(2026,12,2,tzinfo=timezone.utc)
    def test_news_is_not_pdf_and_later_file_upgrades_same_task(self):
        queue={"items":{}}
        self.assertFalse(verified_pdf(self.news))
        self.assertEqual(seed_existing(queue,[self.news],now=self.now),1)
        schedule(queue,self.pdf)
        task=queue["items"][self.news["doc_number"]]
        self.assertEqual(task["status"],"ready")
        self.assertEqual(task["previous_link"],self.news["link"])
        self.assertEqual(completion_document(task,now=self.now)["link"],self.pdf["attachment_url"])
        schedule(queue,self.news)
        self.assertEqual(task["status"],"ready")
    def test_unknown_date_and_non_pdf_do_not_complete(self):
        queue={"items":{}}
        schedule(queue,self.news)
        self.assertIsNone(completion_document(queue["items"][self.news["doc_number"]],now=self.now))
    def test_old_receiver_does_not_post_pdf_upgrade(self):
        with patch("scanner.sheets.check_receiver_version",side_effect=RuntimeError("old receiver")), patch("scanner.sheets._post") as post:
            with self.assertRaises(RuntimeError):
                complete_pdf(self.pdf)
            post.assert_not_called()
    def test_duplicate_ack_is_not_pdf_receipt(self):
        doc={**self.pdf,"link":self.pdf["attachment_url"]}
        with patch("scanner.sheets.check_receiver_version"),patch("scanner.sheets._post",return_value={"status":"saved","skipped_duplicates":1}):
            with self.assertRaises(RuntimeError):
                complete_pdf(doc)
    def test_explicit_pdf_receipt(self):
        doc={**self.pdf,"link":self.pdf["attachment_url"]}
        receipt={"status":"pdf_updated","link":doc["link"],"doc_number":doc["doc_number"]}
        with patch("scanner.sheets.check_receiver_version") as version,patch("scanner.sheets._post",return_value=receipt):
            self.assertEqual(complete_pdf(doc),receipt)
            version.assert_called_once_with("15.5")
