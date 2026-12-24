import unittest
from datetime import datetime, timezone
from unittest.mock import Mock, patch

from scanner.pdf_completion import find_pdf, retry_minutes, runtime_catalogue_leads, validated_catalogue_lead
from scanner.review_evidence import verify_review_evidence

REF="999/2026/TT-BTC"
PAGE="https://vanban.chinhphu.vn/?pageid=27160&docid=220999"
FILE="https://datafiles.chinhphu.vn/cpp/files/vbpq/2026/12/999-btc.pdf"
DATE="2026-12-01"
LEAD={"doc_number":REF,"url":FILE,"catalog_url":PAGE,"date":DATE}

class RuntimeCatalogueLeadTests(unittest.TestCase):
    def test_exact_page_failure_retains_only_public_labelled_pdf_candidates(self):
        html=f"<table><tr><td>Số ký hiệu</td><td>{REF}</td></tr><tr><td>Ngày ban hành</td><td>01-12-2026</td></tr></table>"
        row={"link":PAGE,"doc_number":REF,"official_catalog_pdf":True,"require_original_header":True}
        candidates=[{"url":FILE},{"url":"https://evil.example/999.pdf"},
                    {"url":"https://datafiles.chinhphu.vn/file.pdf?token=secret"},
                    {"url":"https://datafiles.chinhphu.vn/file.doc"}]
        with patch("scanner.review_evidence.make_session",return_value=Mock()), \
             patch("scanner.review_evidence.fetch_response",return_value=Mock(url=PAGE,text=html)) as fetch, \
             patch("scanner.review_evidence.attachment_candidates",return_value=candidates), \
             patch("scanner.review_evidence.verify_document_attachment",return_value=("","","ATTACHMENT_HTTP_429")):
            result=verify_review_evidence(row)
            self.assertEqual(result["catalogue_pdf_leads"],[LEAD])
            self.assertEqual(result["catalogue_checked_pdf_urls"],[FILE])
            self.assertEqual(result["date"],"")
            self.assertNotIn("attachment_url",result)
            fetch.return_value=Mock(url=PAGE,text=html.replace(REF,"998/2026/TT-BTC"))
            self.assertNotIn("catalogue_pdf_leads",verify_review_evidence(row))
            fetch.return_value=Mock(url=PAGE.replace("220999","220998"),text=html)
            self.assertNotIn("catalogue_pdf_leads",verify_review_evidence(row))

    def test_persisted_direct_lead_avoids_duplicate_attempt_and_search(self):
        row={"doc_number":REF,"status":"pending","sources":[PAGE],"attempts":70}
        failure={"basis":"unknown","attachment_error":"ATTACHMENT_HTTP_429",
                 "catalogue_pdf_leads":[LEAD],"catalogue_checked_pdf_urls":[FILE]}
        with patch("scanner.pdf_completion.pdf_candidate_hints",return_value={}), \
             patch("scanner.review_evidence.verify_review_evidence",return_value=failure) as verify, \
             patch("scanner.collectors.search_central_reference_web") as search:
            self.assertEqual(find_pdf(row),{})
            self.assertEqual(verify.call_count,1)
            search.assert_not_called()
            self.assertEqual(runtime_catalogue_leads(row),[LEAD])
            self.assertIn(FILE,row["sources"])
            self.assertEqual(row["candidate_checks"][FILE],1)
            self.assertEqual(row["status"],"pending")
            self.assertNotIn("proof",row)
            self.assertEqual(retry_minutes(row,datetime.now(timezone.utc)),1440)
            # On a later eligible retry, use the known direct link and exact
            # header, not the already visited catalogue or metasearch.
            verify.reset_mock()
            verify.return_value={"attachment_kind":"pdf","attachment_url":FILE,"date_source":"document_first_page",
                                 "doc_number":REF,"date":DATE,"agency":"Bộ Tài chính"}
            result=find_pdf(row)
            self.assertEqual(result["catalog_url"],PAGE)
            self.assertEqual(verify.call_args.args[0]["link"],FILE)
            search.assert_not_called()

    def test_wrong_date_agency_or_redirect_does_not_become_proof(self):
        proof={"attachment_kind":"pdf","attachment_url":FILE,"date_source":"document_first_page",
               "doc_number":REF,"date":DATE,"agency":"Bộ Tài chính"}
        for change in ({"date":"2026-12-02"},{"agency":"Bộ Y tế"},{"agency":""},
                       {"attachment_url":"https://datafiles.chinhphu.vn/other.pdf"}):
            row={"doc_number":REF,"status":"pending","sources":[FILE],"catalogue_pdf_leads":[LEAD]}
            with patch("scanner.pdf_completion.pdf_candidate_hints",return_value={}), \
                 patch("scanner.review_evidence.verify_review_evidence",return_value={**proof,**change}), \
                 patch("scanner.collectors.search_central_reference_web",return_value=([],"")):
                self.assertEqual(find_pdf(row),{})
                self.assertEqual(row["last_attachment_error"],"ATTACHMENT_CATALOG_DATE_MISMATCH")

    def test_direct_lead_validation_and_untried_candidate_retry_budget(self):
        for change in ({"doc_number":"998/2026/TT-BTC"},{"catalog_url":"https://example.com/?pageid=27160&docid=220999"},
                       {"url":"https://datafiles.chinhphu.vn/file.pdf?signature=x"},{"date":"not-a-date"}):
            self.assertEqual(validated_catalogue_lead(REF,{**LEAD,**change}),{})
        row={"doc_number":REF,"status":"pending","attempts":70,"last_error":"SourceLookupError",
             "catalogue_pdf_leads":[LEAD]}
        self.assertEqual(retry_minutes(row,datetime.now(timezone.utc)),30)
        row["last_attachment_error"]="ATTACHMENT_HTTP_429"
        self.assertEqual(retry_minutes(row,datetime.now(timezone.utc)),1440)

if __name__=="__main__": unittest.main()
