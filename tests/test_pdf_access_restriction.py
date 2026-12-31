"""Public access denial is not missing original evidence, and is never bypassed."""
from datetime import datetime, timezone
from unittest import TestCase
from unittest.mock import Mock, patch

from scanner.collectors import SourceFetchError
from scanner.pdf_completion import find_pdf, retry_minutes
from scanner.review_evidence import verify_review_evidence

REF="65/2026/TT-NHNN"
PAGE="https://sbv.gov.vn/vi/w/th%C3%B4ng-t%C6%B0-s%E1%BB%91-65/2026/tt-nhnn-ng%C3%A0y-29/12/2026-c%E1%BB%A7a-ng%C3%A2n-h%C3%A0ng-nh%C3%A0-n%C6%B0%E1%BB%9Bc-vi%E1%BB%87t-nam-quy-%C4%91%E1%BB%8Bnh-v%E1%BB%81-h%E1%BB%87-th%E1%BB%91ng-ki%E1%BB%83m-so%C3%A1t-n%E1%BB%99i-b%E1%BB%99-c"
FILE="https://sbv.gov.vn/documents/20117/0/TT_65_3d02.pdf/feaf50ad-6634-6ab1-5461-99036ab7dd61?t=1798679657261"
HTML=f'<div class="journal-content-article"><h1 class="title-page detail">Thông tư số {REF} quy định về hệ thống kiểm soát nội bộ của tổ chức tín dụng phi ngân hàng</h1><div>30/12/2026</div><div class="article-content"><a href="{FILE}">Thông tư số {REF}</a></div></div>'

class PDFAccessRestrictionTests(TestCase):
    def test_actual_sbv_article_shape_denied_attachment_preserves_error(self):
        row={"link":PAGE,"doc_number":REF}
        with patch("scanner.review_evidence.make_session",return_value=Mock()), \
             patch("scanner.review_evidence.fetch_response",return_value=Mock(url=PAGE,text=HTML)), \
             patch("scanner.review_evidence.verify_document_attachment",return_value=("","","ATTACHMENT_HTTP_403")) as fetch, \
             patch("scanner.review_evidence.fetch_document_header") as header:
            r=verify_review_evidence(row,allowed_domains=["sbv.gov.vn"])
            self.assertEqual(r["attachment_error"],"ATTACHMENT_HTTP_403")
            self.assertTrue(r["access_restricted"])
            self.assertEqual(r["date"],"")
            self.assertNotIn("attachment_url",r)
            fetch.assert_called_once()
            self.assertEqual(fetch.call_args.args[1],FILE)
            header.assert_not_called()

    def test_denied_page_does_not_follow_previously_supplied_attachment(self):
        row={"link":"https://luatvietnam.vn/blocked-d1.html","doc_number":REF,"pdf_url":"https://luatvietnam.vn/alternate.pdf"}
        for status in (401,403,407,429,451):
            kind="RATE_LIMIT" if status==429 else "ACCESS_RESTRICTED"
            with patch("scanner.review_evidence.make_session",return_value=Mock()), \
                 patch("scanner.review_evidence.fetch_response",side_effect=SourceFetchError(kind,"restricted",http_status=status)), \
                 patch("scanner.review_evidence.verify_document_attachment") as fetch:
                r=verify_review_evidence(row,allowed_domains=["luatvietnam.vn"])
                self.assertEqual(r["error"],f"ATTACHMENT_HTTP_{status}")
                self.assertTrue(r["access_restricted"])
                fetch.assert_not_called()

    def test_second_download_stops_when_header_read_restricted(self):
        row={"link":PAGE,"doc_number":REF}
        html=HTML+'<a href="https://sbv.gov.vn/second.pdf">Tải về</a>'
        def header(session,url,kind,domains,settings):
            settings["_header_error"]="ATTACHMENT_HTTP_429"
            return {}
        with patch("scanner.review_evidence.make_session",return_value=Mock()), \
             patch("scanner.review_evidence.fetch_response",return_value=Mock(url=PAGE,text=html)), \
             patch("scanner.review_evidence.verify_document_attachment",return_value=(FILE,"pdf","")) as fetch, \
             patch("scanner.review_evidence.fetch_document_header",side_effect=header) as read:
            r=verify_review_evidence(row,allowed_domains=["sbv.gov.vn"])
            self.assertEqual(r["attachment_error"],"ATTACHMENT_HTTP_429")
            fetch.assert_called_once()
            read.assert_called_once()

    def test_no_additional_search_or_alternate_after_known_access_denial(self):
        row={"doc_number":REF,"status":"pending","sources":[PAGE,"https://sbv.gov.vn/second.pdf"]}
        with patch("scanner.pdf_completion.pdf_candidate_hints",return_value={}), \
             patch("scanner.review_evidence.verify_review_evidence",return_value={"basis":"fetch_error","error":"ATTACHMENT_HTTP_451","access_restricted":True}) as verify, \
             patch("scanner.collectors.search_central_reference_web") as search:
            self.assertEqual(find_pdf(row),{})
            verify.assert_called_once()
            search.assert_not_called()
            self.assertEqual(row["lookup_status"],"source_error")
            self.assertEqual(row["last_attachment_error"],"ATTACHMENT_HTTP_451")

    def test_denied_first_search_hit_stops_second_and_cooldown_is_conservative(self):
        row={"doc_number":REF,"status":"pending","sources":[]}
        with patch("scanner.pdf_completion.pdf_candidate_hints",return_value={}), \
             patch("scanner.collectors.search_central_reference_web",return_value=([{"link":PAGE},{"link":"https://sbv.gov.vn/second.pdf"}],"")), \
             patch("scanner.review_evidence.verify_review_evidence",return_value={"basis":"unknown","access_restricted":True}) as verify:
            self.assertEqual(find_pdf(row),{})
            verify.assert_called_once()
        self.assertEqual(row["last_attachment_error"],"ATTACHMENT_ACCESS_RESTRICTED")
        self.assertEqual(row["lookup_status"],"source_error")
        now=datetime.now(timezone.utc)
        for attempts,minutes in ((1,120),(10,360),(30,1440)):
            self.assertEqual(retry_minutes({"status":"pending","attempts":attempts,"last_attachment_error":"ATTACHMENT_HTTP_403"},now),minutes)
