import unittest
from unittest.mock import patch,MagicMock
from bs4 import BeautifulSoup
from scanner.official_subject_original import *
from scanner.collectors import enrich_items_from_detail
from scanner.review_evidence import verify_review_evidence
from scanner.persistent_memory import RunSeenIndex
from scanner.normalizer import classify_for_delivery
from scanner.fast_lane import prepare_fast_document
from datetime import date

MOIT_HTML=f'''<div class="legal-document-detailLayout-default"><div class="table-responsive"><table><tr><td class="td-title">Tiêu đề văn bản</td><td>Thông tư {MOIT_SUBJECT}</td></tr>
<tr><td class="td-title">Số hiệu</td><td>Số: 92/2026/TT/BCT</td><td class="td-title">Cơ quan ban hành</td><td>Bộ Công Thương</td></tr>
<tr><td class="td-title">Ngày ban hành</td><td>30/12/2026</td><td class="td-title">Loại tài liệu</td><td>Thông tư</td></tr></table></div><div class="detail-content"><iframe src="{MOIT_PDF}#zoom=100"></iframe></div></div>'''
DN_HTML=f'''<h1 class="title">Quyết định {DN_SUBJECT[:1].lower()+DN_SUBJECT[1:]}</h1><div id="news-bodyhtml"><p>Ngày 30/12/2026, Ủy ban nhân dân thành phố Đồng Nai ban hành Quyết định số 150/2026/QĐ-UBND {DN_SUBJECT.lower()} (<strong>Đính kèm:</strong> <a href="/uploads/binhphuoc/news/2026_12/150_qdqppl_qppl_2026.pdf">Quyết định số 150/2026/QĐ-UBND</a>)</p></div>'''

class OfficialSubjectTests(unittest.TestCase):
    def test_moit_slash_catalogue_requires_full_main_original(self):
        lead=candidate(BeautifulSoup(MOIT_HTML,"html.parser"),MOIT_PAGE)
        self.assertEqual(lead["doc_number"],"92/2026/TT-BCT")
        self.assertEqual(lead["url"],MOIT_PDF)
        row={"title":"Thông tư "+MOIT_SUBJECT,"link":MOIT_PAGE}
        self.assertTrue(pending(row))
        proof=verified_record(row,lead,reviewed_bytes(MOIT_SHA),MOIT_PAGE)
        self.assertFalse(pending(proof))
        self.assertEqual(proof["doc_number"],"92/2026/TT-BCT")
        self.assertEqual(proof["source_url"],MOIT_PAGE)
        self.assertFalse(verified_record(row,lead,{**reviewed_bytes(MOIT_SHA),"doc_number":"93/2026/TT-BCT"},MOIT_PAGE))
        self.assertFalse(candidate(BeautifulSoup(MOIT_HTML.replace("moit.gov.vn/upload","example.org/upload"),"html.parser"),MOIT_PAGE))
        self.assertFalse(candidate(BeautifulSoup(MOIT_HTML.replace("Bộ Công Thương","Bộ Tài chính"),"html.parser"),MOIT_PAGE))
        self.assertFalse(reviewed_bytes("f"*64))

    def test_dongnai_own_statement_and_original_city_authority(self):
        lead=candidate(BeautifulSoup(DN_HTML,"html.parser"),DN_PAGE)
        self.assertEqual(lead["doc_number"],"150/2026/QĐ-UBND")
        self.assertEqual(lead["agency"],"UBND thành phố Đồng Nai")
        self.assertEqual(lead["url"],DN_PDF)
        row={"title":"Quyết định "+DN_SUBJECT,"link":DN_PAGE}
        proof=verified_record(row,lead,reviewed_bytes(DN_SHA),DN_PAGE)
        self.assertFalse(pending(proof))
        self.assertFalse(verified_record(row,lead,{**reviewed_bytes(DN_SHA),"agency":"UBND tỉnh Vĩnh Long"},DN_PAGE))
        self.assertFalse(verified_record(row,lead,{**reviewed_bytes(DN_SHA),"issue_date":"2026-12-31"},DN_PAGE))
        self.assertFalse(candidate(BeautifulSoup(DN_HTML.replace("Quyết định số 150/2026/QĐ-UBND</a>","Quyết định số 151/2026/QĐ-UBND</a>"),"html.parser"),DN_PAGE))

    def test_no_blank_number_delivery_before_original(self):
        for doc,html,sha,kind in ((MOIT_PAGE,MOIT_HTML,MOIT_SHA,"Thông tư"),(DN_PAGE,DN_HTML,DN_SHA,"Quyết định")):
            row={"link":doc,"title":kind+" "+(MOIT_SUBJECT if kind=="Thông tư" else DN_SUBJECT),"doc_type":kind,"issue_date":"2026-12-30"}
            self.assertIsNone(prepare_fast_document({"group":"Văn Bản TW"},row,{},today=date(2026,12,31)))
            self.assertFalse(classify_for_delivery(row["title"],"Bộ Công Thương",kind,"","Văn Bản TW",issue_date=row["issue_date"],evidence=row)[0])
            lead=review_lead(row,{})
            self.assertTrue(lead["require_original_header"])
            response=MagicMock(url=doc,text=html,headers={"Content-Type":"text/html"})
            with patch("scanner.review_evidence.fetch_response",return_value=response),patch("scanner.document_header.fetch_document_header",return_value=reviewed_bytes(sha)):
                result=verify_review_evidence(lead)
            self.assertTrue(result["header_evidence"])
            self.assertEqual(result["doc_number"],reviewed_bytes(sha)["doc_number"])
            with patch("scanner.collectors.fetch_response",return_value=response),patch("scanner.document_header.fetch_document_header",return_value=reviewed_bytes(sha)):
                result=enrich_items_from_detail(MagicMock(),[row],doc,{"detail_metadata_enrichment":True,"allowed_final_domains":[urlsplit(doc).netloc]})
            self.assertEqual(result[0]["doc_number"],reviewed_bytes(sha)["doc_number"])
            self.assertFalse(pending(result[0]))

    def test_existing_dongnai_numberless_receipt_only_exact_alias(self):
        old={"doc_number":"","link":DN_PAGE,"title":"Quyết định "+DN_SUBJECT[:1].lower()+DN_SUBJECT[1:],
             "agency":"UBND tỉnh Đồng Nai - Chỉ đạo điều hành","document_date":"2026-12-31",
             "fingerprint":"b673cebb7bcb9d6cd300da7a0bd77a1e1273cb5e4307e3e27643936e49e474c6",
             "sheets_receipt":["","UBND tỉnh Đồng Nai - Chỉ đạo điều hành",DN_PAGE]}
        key="url:"+DN_PAGE
        identity=document_identity("150/2026/QĐ-UBND",DN_SUBJECT,"UBND thành phố Đồng Nai",DN_PAGE,"2026")
        index=RunSeenIndex({"documents":{key:old}})
        self.assertTrue(index.contains(identity,"https://example.org/150.pdf"))
        self.assertFalse(index.contains(document_identity("150/2026/QĐ-UBND",DN_SUBJECT,"UBND tỉnh Vĩnh Long",DN_PAGE,"2026"),""))
        for changed in ({"fingerprint":"0"*64},{"sheets_receipt":[]},{"document_date":"2026-12-30"},{"title":"Quyết định khác"}):
            self.assertFalse(RunSeenIndex({"documents":{key:{**old,**changed}}}).contains(identity,""))
