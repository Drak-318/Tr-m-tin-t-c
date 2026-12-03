import unittest
from unittest.mock import Mock, patch
from scanner.review_evidence import verify_review_evidence
from scanner.collectors import extract_detail_date, is_original_central_document_result


class ReviewEvidenceTests(unittest.TestCase):
    def test_only_update_date_does_not_establish_issuance_or_publication(self):
        for html in (
            '<meta property="article:modified_time" content="2026-11-28T10:00:00+07:00">',
            '<p>Cập nhật ngày 28/11/2026</p>',
            '<time itemprop="dateModified" datetime="2026-11-28">28/11/2026</time>',
        ):
            self.assertEqual(extract_detail_date(html)["date"],"")

    def test_conflicting_issue_dates_remain_pending(self):
        html="<p>Ngày ban hành: 10/11/2026</p><p>Ngày ban hành: 15/11/2026</p>"
        self.assertEqual(extract_detail_date(html)["basis"],"unknown")

    def test_editorial_title_is_not_original_search_result(self):
        self.assertFalse(is_original_central_document_result("Thông tư 100/2026/TT-BGDĐT","https://thuvienphapluat.vn/chinh-sach-phap-luat/thong-tu-100","100/2026/TT-BGDĐT"))

    def test_attachment_header_with_matching_number_overrides_posted_date(self):
        page="https://example.gov.vn/doc/12"
        file="https://example.gov.vn/12.pdf"
        row={"link":page,"doc_number":"12/2026/TT-BYT","pdf_url":file}
        response=Mock(url=page,text='<meta property="article:published_time" content="2026-11-29">')
        with patch("scanner.review_evidence.make_session",return_value=Mock()), patch("scanner.review_evidence.fetch_response",return_value=response), patch("scanner.review_evidence.verify_document_attachment",return_value=(file,"pdf","")), patch("scanner.review_evidence.fetch_document_header",return_value={"header_evidence":True,"doc_number":"12/2026/TT-BYT","issue_date":"2026-11-20","doc_type":"Thông tư"}):
            result=verify_review_evidence(row)
        self.assertEqual(result["date"],"2026-11-20")
        self.assertEqual(result["basis"],"issue_date_attachment")
        self.assertEqual(result["attachment_url"],file)

    def test_editorial_with_wrong_pdf_remains_pending(self):
        page="https://thuvienphapluat.vn/chinh-sach-phap-luat/thong-tu-100"
        file="https://thuvienphapluat.vn/other.pdf"
        row={"link":page,"doc_number":"100/2026/TT-BGDĐT","pdf_url":file}
        response=Mock(url=page,text='<meta property="article:published_time" content="2026-11-29">')
        with patch("scanner.review_evidence.make_session",return_value=Mock()), patch("scanner.review_evidence.fetch_response",return_value=response), patch("scanner.review_evidence.verify_document_attachment",return_value=(file,"pdf","")), patch("scanner.review_evidence.fetch_document_header",return_value={"header_evidence":True,"doc_number":"99/2026/TT-BGDĐT","issue_date":"2026-11-20"}):
            result=verify_review_evidence(row)
        self.assertEqual(result["date"],"")
        self.assertTrue(result["attachment_pending"])
        self.assertNotIn("attachment_url",result)

    def test_browser_title_from_exact_labelled_detail(self):
        page="https://chinhphu.vn/?pageid=27160&docid=220457"
        row={"link":page,"doc_number":"432/2026/NĐ-CP","title":"432/2026/NĐ-CP","worker_origin":"Browser B"}
        html="<table><tr><th>Số ký hiệu</th><td>432/2026/NĐ-CP</td></tr><tr><th>Trích yếu</th><td>Quy định thử nghiệm nghiệp vụ</td></tr><tr><th>Ngày ban hành</th><td>20/11/2026</td></tr></table>"
        with patch("scanner.review_evidence.make_session",return_value=Mock()), patch("scanner.review_evidence.fetch_response",return_value=Mock(url=page,text=html)):
            result=verify_review_evidence(row,check_attachments=False)
            self.assertEqual(result["title"],"Nghị định 432/2026/NĐ-CP Quy định thử nghiệm nghiệp vụ")
        with patch("scanner.review_evidence.make_session",return_value=Mock()), patch("scanner.review_evidence.fetch_response",return_value=Mock(url=page,text=html.replace("432/2026","431/2026"))):
            result=verify_review_evidence(row,check_attachments=False)
            self.assertNotIn("title",result)

    def test_deferred_attachment_is_not_downloaded(self):
        page="https://example.gov.vn/doc/12"
        row={"link":page,"doc_number":"12/2026/TT-BYT","pdf_url":"https://example.gov.vn/12.pdf"}
        response=Mock(url=page,text="<p>Ngày ban hành: 20/11/2026</p>")
        with patch("scanner.review_evidence.make_session",return_value=Mock()), patch("scanner.review_evidence.fetch_response",return_value=response), patch("scanner.review_evidence.verify_document_attachment") as verify:
            result=verify_review_evidence(row,check_attachments=False)
        verify.assert_not_called()
        self.assertEqual(result["date"],"2026-11-20")
