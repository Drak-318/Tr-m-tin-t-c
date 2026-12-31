from datetime import datetime, timedelta, timezone
import unittest
from unittest.mock import MagicMock, Mock, patch

from scanner.review_evidence import verify_review_evidence
from scanner.pdf_completion import find_pdf, retry_minutes, select_due

REF="999/2026/TT-NHNN"
PAGE="https://vanban.chinhphu.vn/?pageid=27160&docid=220999"
FILE="https://datafiles.chinhphu.vn/cpp/files/vbpq/2026/12/999-nhnn.pdf"
ALTERNATE="https://datafiles.chinhphu.vn/cpp/files/vbpq/2026/12/999-nhnn-alt.pdf"
DAY="2026-12-29"
LEAD={"catalog_url":PAGE,"url":FILE,"date":DAY,"doc_number":REF}
HTML=f"<table><tr><td>Số ký hiệu</td><td>{REF}</td></tr><tr><td>Ngày ban hành</td><td>29-12-2026</td></tr></table>"

class PdfHeaderTransportErrors(unittest.TestCase):
    def test_full_header_denial_is_not_header_parse_failure(self):
        for raw,expected in (("ATTACHMENT_HEADER_HTTP_403","ATTACHMENT_HTTP_403"),
                             ("ATTACHMENT_HEADER_HTTP_429","ATTACHMENT_HTTP_429"),
                             ("ATTACHMENT_HEADER_HTTP_451","ATTACHMENT_HTTP_451"),
                             ("ATTACHMENT_HEADER_HTTP_503","ATTACHMENT_HTTP_503"),
                             ("ATTACHMENT_HEADER_ReadTimeout","ATTACHMENT_HEADER_ReadTimeout"),
                             ("ATTACHMENT_HEADER_SIZE_LIMIT","ATTACHMENT_HEADER_SIZE_LIMIT")):
            def header(session,url,kind,domains,config):
                config["_header_error"]=raw
                return {}
            with self.subTest(raw=raw),patch("scanner.review_evidence.make_session",return_value=MagicMock()), \
                 patch("scanner.review_evidence.fetch_response",return_value=Mock(url=PAGE,text=HTML)), \
                 patch("scanner.review_evidence.attachment_candidates",return_value=[{"url":FILE}]), \
                 patch("scanner.review_evidence.verify_document_attachment",return_value=(FILE,"pdf","")), \
                 patch("scanner.review_evidence.fetch_document_header",side_effect=header):
                row={"link":PAGE,"doc_number":REF,"official_catalog_pdf":True,"require_original_header":True}
                evidence=verify_review_evidence(row)
                self.assertFalse(evidence["date"])
                self.assertNotIn("attachment_url",evidence)
                self.assertEqual(evidence["attachment_error"],expected)
                self.assertEqual(evidence["catalogue_pdf_leads"],[LEAD])
                self.assertEqual(evidence["catalogue_checked_pdf_urls"],[FILE])
                deep=verify_review_evidence({"link":FILE,"doc_number":REF,"deep_file":True})
                self.assertEqual(deep["error"],expected)
                if raw.endswith(("403","429","451")):
                    self.assertTrue(evidence["access_restricted"])
                    self.assertTrue(deep["access_restricted"])
                    self.assertEqual(deep["attachment_error"],expected)

    def test_header_stage_restriction_stops_other_candidates_and_cooldown(self):
        now=datetime(2026,12,31,10,tzinfo=timezone.utc)
        for raw in ("ATTACHMENT_HEADER_HTTP_403","ATTACHMENT_HEADER_HTTP_429"):
            row={"doc_number":REF,"status":"pending","attempts":12,"sources":[FILE,ALTERNATE,PAGE],"catalogue_pdf_leads":[LEAD]}
            with patch("scanner.pdf_completion.pdf_candidate_hints",return_value={}), \
                 patch("scanner.review_evidence.verify_review_evidence",return_value={"basis":"unknown","error":raw}) as verify, \
                 patch("scanner.collectors.search_central_reference_web") as search:
                self.assertEqual(find_pdf(row),{})
                self.assertEqual(verify.call_count,1)
                search.assert_not_called()
                self.assertEqual(row["last_attachment_error"],raw.replace("HEADER_",""))
                self.assertEqual(retry_minutes(row,now),360)
            # A legacy header-stage restriction also suppresses acceleration
            # by a new ordinary hint. Local first-page audits are unaffected.
            row["last_attachment_error"]=raw
            row["retry_after"]=(now+timedelta(hours=6)).isoformat()
            with patch("scanner.pdf_completion.pdf_candidate_hints",return_value={REF:{"url":ALTERNATE}}):
                self.assertEqual(select_due({"items":{REF:row}},3,now,include_ready=False),[])
                self.assertEqual(retry_minutes(row,now),360)

    def test_direct_failure_does_not_reopen_exact_catalogue_same_batch(self):
        row={"doc_number":REF,"status":"pending","attempts":1,"sources":[FILE,PAGE],
             "catalogue_pdf_leads":[LEAD],"candidate_checks":{PAGE:1,FILE:1}}
        with patch("scanner.pdf_completion.pdf_candidate_hints",return_value={}), \
             patch("scanner.review_evidence.verify_review_evidence",return_value={"basis":"unknown","error":"ATTACHMENT_HEADER_HTTP_503"}) as verify, \
             patch("scanner.collectors.search_central_reference_web",return_value=([{"link":PAGE}], "")):
            self.assertEqual(find_pdf(row),{})
            self.assertEqual([c.args[0]["link"] for c in verify.call_args_list],[FILE])
            self.assertIn(PAGE,row["sources"])
            self.assertEqual(row["last_attachment_error"],"ATTACHMENT_HTTP_503")
            self.assertEqual(row["candidate_checks"][PAGE],1)
