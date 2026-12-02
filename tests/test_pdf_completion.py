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

    def test_tvpl_reported_slug_is_discovery_only(self):
        from scanner.pdf_completion import lead_reference
        url="https://thuvienphapluat.vn/phap-luat/ho-tro-phap-luat/thong-tu-612026tt-byt-huong-dan-ve-dinh-muc-so-luong-nguoi-lam-viec-tai-tram-y-te-xa-phuong-dac-khu-305173.html"
        ref=lead_reference("Hướng dẫn định mức số lượng người làm việc tại Trạm Y tế",url)
        self.assertEqual(ref,"61/2026/TT-BYT")
        queue={"items":{}}
        schedule(queue,{"doc_number":ref,"link":url,"operator_reported":True})
        self.assertEqual(queue["items"][ref]["status"],"pending")
        self.assertIsNone(completion_document(queue["items"][ref],now=self.now))

    def test_unnumbered_subject_does_not_create_confirmed_number(self):
        from scanner.pdf_completion import schedule_subject, reverse_subject_key
        title="Nghị định Quy định chi tiết một số điều và biện pháp để tổ chức, hướng dẫn thi hành Luật Tín ngưỡng, tôn giáo"
        queue={"items":{}}
        self.assertTrue(schedule_subject(queue,{"title":title,"doc_type":"Nghị định","link":"https://bdttg.gov.vn/nghi-dinh.htm"}))
        self.assertEqual(queue["items"],{})
        self.assertEqual(len(queue["subjects"]),1)
        self.assertEqual(reverse_subject_key(title,"Nghị định"),
          reverse_subject_key("Nghị định 414/2026/NĐ-CP Quy định chi tiết một số điều và biện pháp để tổ chức, hướng dẫn thi hành Luật Tín ngưỡng, tôn giáo ngày 17/11/2026","Nghị định","414/2026/NĐ-CP"))

    def test_verified_pdf_in_memory_finishes_pending_discovery(self):
        queue={"items":{}}
        schedule(queue,self.news)
        seed_existing(queue,[self.pdf],now=self.now)
        self.assertEqual(queue["items"][self.news["doc_number"]]["status"],"delivered")
