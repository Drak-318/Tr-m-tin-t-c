import unittest
from unittest.mock import patch, MagicMock
from bs4 import BeautifulSoup
from scanner.mst_consolidated import candidate, verified_record, review_lead, short_reference, AGENCY
from scanner.collectors import enrich_items_from_detail
from scanner.review_evidence import verify_review_evidence

PAGE="https://mst.gov.vn/van-ban-phap-luat/35609.htm"
PDF="https://mic.mediacdn.vn/document/2026/12/31/vbhn-tt28-2013-1798687616677264021490.pdf"
SHORT="42/VBHN-BKHCN"
SUBJECT="Quy định kiểm tra nhà nước về đo lường"
HTML=f'<h1><span class="title-page-link">Văn bản hợp nhất số {SHORT} của Bộ Khoa học và Công nghệ: <p>{SUBJECT}</p></span></h1><a class="doc-download" href="{PDF}">VBHN TT28 2013.pdf</a>'
ROW={"title":"Xem chi tiết văn bản "+SHORT,"link":PAGE,"doc_number":SHORT}
HEADER={"doc_number":"42/2026/VBHN-TT-BKHCN","issue_date":"2026-12-30","doc_type":"Văn bản hợp nhất","agency":AGENCY,"title":SUBJECT,"issuer_masthead_parser":2,"header_evidence":True}

class MstConsolidatedOriginalTests(unittest.TestCase):
    def test_exact_original_not_label_or_filename(self):
        lead=candidate(BeautifulSoup(HTML,"html.parser"),PAGE,SHORT)
        self.assertEqual(lead["url"],PDF)
        item=verified_record(ROW,SHORT,lead,HEADER,PAGE)
        self.assertEqual(item["doc_number"],HEADER["doc_number"])
        self.assertEqual(item["date_source"],"document_first_page")
        self.assertEqual(item["link"],PDF)
        self.assertEqual(item["source_url"],PAGE)
        self.assertFalse(short_reference(item))
        for changed in ({"doc_number":"43/2026/VBHN-TT-BKHCN"},{"doc_number":"42/2025/VBHN-TT-BKHCN"},{"issue_date":"2025-12-30"},{"agency":"Bộ Tài chính"},{"title":"Văn bản hợp nhất khác"},{"header_evidence":False},{"issuer_masthead_parser":1}):
            self.assertFalse(verified_record(ROW,SHORT,lead,{**HEADER,**changed},PAGE))
        self.assertFalse(verified_record({**ROW,"issue_date":"2026-12-29","structured_issue_date_evidence":True},SHORT,lead,HEADER,PAGE))
        self.assertFalse(verified_record({**ROW,"agency":"Bộ Tài chính","structured_agency_evidence":True},SHORT,lead,HEADER,PAGE))

    def test_wrong_url_multiple_downloads_or_heading_conflict(self):
        for html,page in ((HTML.replace("42/VBHN","43/VBHN"),PAGE),(HTML.replace("mic.mediacdn.vn","example.org"),PAGE),(HTML+f'<a class="doc-download" href="{PDF}">dup</a>',PAGE),(HTML,PAGE.replace("mst.gov.vn","example.org"))):
            self.assertFalse(candidate(BeautifulSoup(html,"html.parser"),page,SHORT))
        self.assertIsNone(review_lead({**ROW,"link":"https://example.org/35609.htm"},{}))

    def test_enrichment_forces_original_even_structured_listing_and_defers_without_header(self):
        response=MagicMock(url=PAGE,text=HTML,headers={"Content-Type":"text/html"})
        c={"detail_metadata_enrichment":True,"allowed_final_domains":["mst.gov.vn"]}
        for header in (HEADER,{}):
            with patch("scanner.collectors.fetch_response",return_value=response),patch("scanner.document_header.fetch_document_header",return_value=header):
                rows=enrich_items_from_detail(MagicMock(),[dict(ROW,issue_date="2026-12-30",structured_issue_date_evidence=True,structured_number_evidence=True)],PAGE,c)
            self.assertEqual(len(rows),1)
            if header:
                self.assertEqual(rows[0]["doc_number"],HEADER["doc_number"])
                self.assertIsNone(review_lead(rows[0],{}))
            else:
                self.assertEqual(rows[0]["doc_number"],SHORT)
                lead=review_lead(rows[0],{})
                self.assertTrue(lead["require_original_header"])
                self.assertTrue(lead["review_lead"])
                self.assertNotIn("header_evidence",lead)

    def test_durable_review_uses_same_canonical_proof(self):
        response=MagicMock(url=PAGE,text=HTML)
        with patch("scanner.review_evidence.fetch_response",return_value=response),patch("scanner.document_header.fetch_document_header",return_value=HEADER):
            result=verify_review_evidence(review_lead(ROW,{}))
        self.assertEqual(result["doc_number"],HEADER["doc_number"])
        self.assertEqual(result["date"],"2026-12-30")
        self.assertTrue(result["header_evidence"])
        with patch("scanner.review_evidence.fetch_response") as fetch:
            result=verify_review_evidence(review_lead(ROW,{}),check_attachments=False)
        fetch.assert_not_called()
        self.assertNotIn("doc_number",result)

if __name__=="__main__":unittest.main()

class MstDeliveryGuardTests(unittest.TestCase):
    def test_structured_short_number_never_direct_or_fast_delivery(self):
        from datetime import date
        from scanner.fast_lane import prepare_fast_document
        from scanner.normalizer import classify_for_delivery
        row={**ROW,"title":"Văn bản hợp nhất số "+SHORT+" "+SUBJECT,"doc_type":"Văn bản hợp nhất",
             "agency":AGENCY,"issue_date":"2026-12-30","structured_number_evidence":True,"structured_issue_date_evidence":True}
        self.assertIsNone(prepare_fast_document({"group":"Văn Bản TW"},row,{},today=date(2026,12,31)))
        self.assertFalse(classify_for_delivery(row["title"],AGENCY,row["doc_type"],SHORT,"Văn Bản TW",issue_date=row["issue_date"],evidence=row)[0])
