"""Actual 2609 appointment and 36 circular: require the own subject."""
import unittest
from datetime import date
from unittest.mock import Mock,patch
from bs4 import BeautifulSoup
from scanner.collectors import government_number_only_subject,enrich_items_from_detail
from scanner.normalizer import (government_number_only_title, government_resolution_catalogue_status,
    classify_for_delivery,is_personal_or_one_off_document)
from scanner.review_evidence import verify_review_evidence
from scanner.fast_lane import prepare_fast_document

PAGE="https://vanban.chinhphu.vn/?pageid=27160&docid=220913"
NUMBER="2609/QĐ-TTG"
TITLE="2609 /QĐ-TTg"
SUBJECT="Về việc bổ nhiệm đồng chí Đào Xuân Cơ, Thứ trưởng Bộ Y tế kiêm giữ chức Ủy viên Hội đồng quản lý bảo hiểm xã hội"
CIRC="https://vanban.chinhphu.vn/?pageid=27160&docid=220947"
PDF="https://datafiles.chinhphu.vn/cpp/files/vbpq/2026/12/36-bnv.signed.pdf"
CREF="36/2026/TT-BNV"
CSUB="Ban hành các quy trình kiểm định kỹ thuật an toàn lao động đối với Nồi hơi và thiết bị chịu áp lực thuộc trách nhiệm quản lý nhà nước của Bộ Nội vụ"
def html(ref,agency,day,subject):
    return f"""<table><tr><td>Số ký hiệu</td><td>{ref}</td></tr>
    <tr><td>Ngày ban hành</td><td>{day}</td></tr><tr><td>Cơ quan ban hành</td><td>{agency}</td></tr>
    <tr><td>Trích yếu</td><td>{subject}</td></tr></table>"""
H=html(NUMBER,"Thủ tướng Chính phủ","28-12-2026",SUBJECT)
C=html(CREF,"Bộ Nội vụ","29-12-2026",CSUB)

class GovernmentNumberOnlySubject(unittest.TestCase):
    def test_original_opaque_gov_reference_never_delivers(self):
        row={"title":TITLE,"doc_number":NUMBER,"doc_type":"Quyết định","link":PAGE,
             "issue_date":"2026-12-28","structured_number_evidence":True,
             "structured_issue_date_evidence":True}
        self.assertTrue(government_number_only_title(TITLE,NUMBER,PAGE))
        self.assertTrue(government_number_only_title("Quyết định số 2609 /QĐ-TTg",NUMBER,PAGE))
        self.assertEqual(government_resolution_catalogue_status(TITLE,NUMBER,"Quyết định",row),"pending")
        self.assertEqual(classify_for_delivery(TITLE,"Thủ tướng Chính phủ","Quyết định",NUMBER,"Văn Bản TW",issue_date="2026-12-28",evidence=row),(False,95))
        self.assertIsNone(prepare_fast_document({"name":"Chính phủ","group":"Văn Bản TW"},row,{},today=date(2026,12,30)))
        self.assertFalse(government_number_only_title(SUBJECT,NUMBER,PAGE))
        self.assertFalse(government_number_only_title(TITLE,NUMBER,"https://example.org/?pageid=27160&docid=220913"))
        self.assertTrue(government_number_only_title("36/2026 /TT-BNV",CREF,PDF))

    def test_actual_subject_resolves_but_individual_is_excluded(self):
        result=government_number_only_subject(BeautifulSoup(H,"html.parser"),PAGE,PAGE,NUMBER)
        self.assertEqual(result["title"],SUBJECT)
        self.assertEqual(result["agency"],"Thủ tướng Chính phủ")
        self.assertTrue(is_personal_or_one_off_document(result["title"],result["doc_type"],NUMBER))
        self.assertFalse(classify_for_delivery(result["title"],result["agency"],result["doc_type"],NUMBER,"Văn Bản TW",issue_date=result["issue_date"],evidence={**result,"link":PAGE})[0])
        with patch("scanner.review_evidence.make_session",return_value=Mock()),patch("scanner.review_evidence.fetch_response",return_value=Mock(url=PAGE,text=H)):
            proof=verify_review_evidence({"title":TITLE,"doc_number":NUMBER,"doc_type":"Quyết định","link":PAGE},check_attachments=False)
        self.assertEqual(proof["title"],SUBJECT)
        self.assertEqual(proof["date"],"2026-12-28")

    def test_no_borrowed_subject_or_mismatched_issuer_date(self):
        for raw,final in [(H.replace(NUMBER,"2608/QĐ-TTG"),PAGE),
                          (H.replace("Thủ tướng Chính phủ","Bộ Y tế"),PAGE),
                          (H.replace("Ngày ban hành","Ngày có hiệu lực"),PAGE),
                          (H.replace(SUBJECT,NUMBER),PAGE),
                          (H.replace("</table>","<tr><td>Trích yếu</td><td>Trích yếu khác không khớp</td></tr></table>"),PAGE),
                          (H,PAGE.replace("220913","220914"))]:
            self.assertEqual(government_number_only_subject(BeautifulSoup(raw,"html.parser"),PAGE,final,NUMBER),{})
        self.assertEqual(government_number_only_subject(BeautifulSoup(H,"html.parser"),PAGE,PAGE,NUMBER,"2026-12-29"),{})

    def test_actual_circular_title_and_direct_file_lead(self):
        row={"title":"36/2026 /TT-BNV","doc_number":CREF,"doc_type":"Thông tư","link":PDF}
        self.assertEqual(government_resolution_catalogue_status(row["title"],CREF,"Thông tư",row),"pending")
        x=government_number_only_subject(BeautifulSoup(C,"html.parser"),CIRC,CIRC,CREF)
        self.assertEqual(x["title"],CSUB)
        self.assertEqual(x["issue_date"],"2026-12-29")
        self.assertEqual(x["agency"],"Bộ Nội vụ")
        self.assertTrue(classify_for_delivery(x["title"],x["agency"],x["doc_type"],CREF,"Văn Bản TW",issue_date=x["issue_date"],evidence={**x,"link":CIRC})[0])

    def test_collection_uses_same_exact_subject_before_admission(self):
        row={"title":"Quyết định số 2609 /QĐ-TTg","doc_number":NUMBER,"doc_type":"Quyết định","link":PAGE,
             "issue_date":"28/12/2026","structured_number_evidence":True,"structured_issue_date_evidence":True,
             "attachment_candidates":[{"url":"https://datafiles.chinhphu.vn/cpp/files/vbpq/2026/12/example.pdf"}]}
        config={"detail_metadata_enrichment":True,"require_document_attachment":True,
                "discover_structured_document_first":True,"allowed_final_domains":["vanban.chinhphu.vn"]}
        with patch("scanner.collectors.fetch_response",return_value=Mock(url=PAGE,text=H,headers={"Content-Type":"text/html"})) as fetch:
            enrich_items_from_detail(Mock(),[row],PAGE,config)
            self.assertEqual(fetch.call_count,1)
        self.assertEqual(row["title"],SUBJECT)
        self.assertTrue(row["structured_agency_evidence"])

    def test_pdf_lane_retains_own_date_even_if_catalogue_subject_missing(self):
        row={"title":"36/2026 /TT-BNV","doc_number":CREF,"doc_type":"Thông tư","link":CIRC,
             "official_catalog_pdf":True,"require_original_header":True}
        raw=C.replace("<tr><td>Trích yếu</td><td>"+CSUB+"</td></tr>","")
        header={"header_evidence":True,"doc_number":CREF,"doc_type":"Thông tư",
                "issue_date":"2026-12-29","agency":"Bộ Nội vụ","title":CSUB}
        with patch("scanner.review_evidence.make_session",return_value=Mock()),patch(
            "scanner.review_evidence.fetch_response",return_value=Mock(url=CIRC,text=raw)),patch(
            "scanner.review_evidence.attachment_candidates",return_value=[{"url":PDF}]),patch(
            "scanner.review_evidence.verify_document_attachment",return_value=(PDF,"pdf","")),patch(
            "scanner.review_evidence.fetch_document_header",return_value=header):
            proof=verify_review_evidence(row)
            self.assertEqual(proof["title"],CSUB)
            self.assertEqual(proof["attachment_url"],PDF)
        with patch("scanner.review_evidence.make_session",return_value=Mock()),patch(
            "scanner.review_evidence.fetch_response",return_value=Mock(url=CIRC,text=raw)),patch(
            "scanner.review_evidence.attachment_candidates",return_value=[{"url":PDF}]),patch(
            "scanner.review_evidence.verify_document_attachment",return_value=(PDF,"pdf","")),patch(
            "scanner.review_evidence.fetch_document_header",return_value={**header,"issue_date":"2026-12-28"}):
            proof=verify_review_evidence(row)
            self.assertNotIn("attachment_url",proof)
            self.assertEqual(proof.get("attachment_error"),"ATTACHMENT_CATALOG_DATE_MISMATCH")
