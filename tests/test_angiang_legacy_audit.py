import copy
import unittest
from unittest.mock import Mock, patch

from bs4 import BeautifulSoup
from scanner.angiang_detail import (record, catalogue_status, verified_file, audited_legacy_alias,
    observed_legacy_audits, observed_legacy_alias, audited_date_conflict_row,
    NQ91_NODE, NQ91_PDF, NQ91_REF, NQ91_TITLE, NQ91_BAD_DATE, NQ91_ISSUE_DATE)
from scanner.deduplication import document_identity, document_url_key
from scanner.normalizer import make_fingerprint
from scanner.persistent_memory import RunSeenIndex
from scanner.delivery_reconciliation import replay_block_reason
from scanner.deep_document_discovery import inspect_candidates
from scanner.review_evidence import verify_review_evidence

AGENCY="HĐND tỉnh An Giang"
HD91="https://vpddbqh-hdnd.angiang.gov.vn/trang/VanBan/chitietvb.aspx?loaivb=V%C4%83n+b%E1%BA%A3n+Quy+ph%E1%BA%A1m+ph%C3%A1p+lu%E1%BA%ADt&itemID=484"
HD91_PDF="https://vpddbqh-hdnd.angiang.gov.vn/Lists/QuanLyVanBan/Attachments/484/NQ CHI SU NGHIEP MOI TRUONG (1089).signed.signed.signed.signed.pdf"
APPENDIX="https://snnmt.angiang.gov.vn/sites/default/files/2026/12/van-ban/phu-luc-nq-chi-su-nghiep-moi-truong-1089.docx"
HEADER={"header_evidence":True,"doc_number":NQ91_REF,"doc_type":"Nghị quyết","agency":"HỘI ĐỒNG NHÂN DÂN TỈNH AN GIANG","issue_date":NQ91_ISSUE_DATE,"title":NQ91_TITLE}

def drupal91(day="30/10/2026",stamp=NQ91_BAD_DATE,file=NQ91_PDF):
    fields=[("field-trich-yeu","Số ký hiệu",NQ91_REF),("field-ngay-ban-hanh","Ngày ban hành",f'<time datetime="{stamp}T12:00:00Z">{day}</time>'),
            ("field-loai-van-ban","Loại văn bản","Nghị quyết"),("field-co-quan-ban-hanh","Cơ quan ban hành",AGENCY)]
    return '<h1 class="post-title">Quy định mức chi sự nghiệp bảo vệ môi trường trên địa bàn tỉnh An Giang.</h1><div class="node__content">'+ "".join(
        f'<div class="field--name-{n}"><div class="field__label">{label}</div><div class="field__item">{value}</div></div>'
        for n,label,value in fields)+f'<div class="field--name-field-van-ban"><div class="field__label">Tập tin</div><div class="field__items"><div class="field__item"><a href="{file}">Tải</a></div><div class="field__item"><a href="{APPENDIX}">Phụ lục</a></div></div></div></div>'

def sharepoint91(date="08/12/2026"):
    fields=[("Số hiệu",NQ91_REF),("Trích yếu nội dung","Nghị quyết quy định mức chi sự nghiệp bảo vệ môi trường trên địa bàn tỉnh An Giang"),
            ("Ngày ban hành",date),("Hình thức văn bản","Nghị quyết"),("Cơ quan ban hành","Hội đồng nhân dân"),
            ("Download",f'<a href="{HD91_PDF}">Tải bản chính</a>')]
    return '<table class="duthao_grid">'+''.join(f'<tr><td>{k}</td><td>{v}</td></tr>' for k,v in fields)+'</table>'

def actual_row(e):
    return {"link":e["link"],"doc_number":e["doc_number"],"agency":e["agency"],"title":e["title"],
            "doc_type":e["stored_doc_type"],"document_date":e["stored_document_date"],
            "date_basis":e["stored_date_basis"],"fingerprint":e["stored_fingerprint"]}

class AnGiangLegacyAuditTests(unittest.TestCase):
    def test_exact_ten_rows_prevent_official_duplication_even_before_new_receipt(self):
        audit=observed_legacy_audits()
        self.assertEqual(len(audit["legacy_rows"]),10)
        self.assertEqual(len(audit["proofs"]),8)
        for e in audit["legacy_rows"].values():
            row=actual_row(e)
            key=e["legacy_key"]
            state={"documents":{key:row},"urls":{row["link"]:key}}
            before=copy.deepcopy(state)
            canonical=e["canonical_identity"]
            with self.subTest(link=e["link"]):
                self.assertEqual(audited_legacy_alias(row,key),canonical)
                i=RunSeenIndex(state)
                self.assertTrue(i.contains(canonical,"https://angiang.gov.vn/new-original.pdf"))
                proof=audit["proofs"][e["doc_number"]]
                full="Ủy ban nhân dân tỉnh An Giang" if e["doc_number"].endswith("QĐ-UBND") else "Hội đồng nhân dân tỉnh An Giang"
                self.assertTrue(i.contains(document_identity(e["doc_number"],e["title"],full,proof["original_pdf_url"]),"https://example.gov.vn/another"))
                other=proof["agency"].replace("An Giang","Lâm Đồng")
                self.assertFalse(i.contains(document_identity(e["doc_number"],e["title"],other,"other"),"other"))
                self.assertEqual(replay_block_reason({"identity":key,**row},set()),"audited_angiang_legacy_metadata")
                self.assertEqual(state,before)
                self.assertIsNone(row.get("sheets_receipt"))
    def test_exact_old_key_and_metadata_guard(self):
        e=next(iter(observed_legacy_audits()["legacy_rows"].values()))
        row=actual_row(e);key=e["legacy_key"]
        for change in ({"title":e["title"]+" khác"},{"link":e["link"]+"?x=1"},{"agency":"LuatVietnam - Lâm Đồng"},
                       {"doc_number":"42/2026/QĐ-UBND"},{"fingerprint":"0"*64},{"document_date":"2026-11-01"},
                       {"sheets_receipt":[e["doc_number"],"UBND tỉnh Lâm Đồng",e["link"]]}):
            with self.subTest(change=change):
                self.assertFalse(observed_legacy_alias({**row,**change},key))
        self.assertFalse(observed_legacy_alias(row,key+"-other"))
        self.assertFalse(observed_legacy_alias(row,None))
        with patch("scanner.angiang_detail.observed_legacy_audits",return_value={"legacy_rows":{e["link"]:{"legacy_key":key}}}):
            self.assertFalse(observed_legacy_alias(row,key))
    def test_nq91_wrong_catalogue_is_not_delivered_without_header(self):
        r=record(BeautifulSoup(drupal91(),"html.parser"),NQ91_NODE)
        self.assertTrue(r["angiang_catalogue_date_conflict"])
        self.assertEqual(r["catalogue_reported_date"],NQ91_BAD_DATE)
        self.assertFalse(r["issue_date"])
        self.assertFalse(r["structured_issue_date_evidence"])
        self.assertEqual(catalogue_status(r["title"],r["doc_number"],r["doc_type"],{**r,"link":NQ91_NODE}),"pending")
        primary=[c for c in r["attachment_candidates"] if c.get("angiang_catalogue")]
        self.assertEqual(len(primary),1)
        c=primary[0]
        self.assertTrue(verified_file(c,HEADER,NQ91_PDF,"pdf"))
        for change in ({"issue_date":NQ91_BAD_DATE},{"doc_number":"81/2026/NQ-HĐND"},{"agency":"HĐND tỉnh Lâm Đồng"}):
            self.assertFalse(verified_file(c,{**HEADER,**change},NQ91_PDF,"pdf"))
        self.assertFalse(verified_file(c,HEADER,APPENDIX,"docx"))
        self.assertFalse(verified_file({**c,"article_url":"https://snnmt.angiang.gov.vn/node/6064"},HEADER,NQ91_PDF,"pdf"))
        self.assertIsNone(record(BeautifulSoup(drupal91(file=NQ91_PDF.replace("1089","1088")),"html.parser"),NQ91_NODE))
        corrected=record(BeautifulSoup(drupal91("08/12/2026",NQ91_ISSUE_DATE),"html.parser"),NQ91_NODE)
        self.assertEqual(corrected["issue_date"],NQ91_ISSUE_DATE)
        self.assertEqual(catalogue_status(corrected["title"],NQ91_REF,"Nghị quyết",{**corrected,"link":NQ91_NODE}),"verified")
    def test_nq91_review_requires_exact_pdf_and_returns_printed_date(self):
        row={"link":NQ91_NODE,"doc_number":NQ91_REF,"title":NQ91_TITLE,"doc_type":"Nghị quyết","agency":AGENCY}
        with patch("scanner.review_evidence.make_session",return_value=Mock()),patch(
            "scanner.review_evidence.fetch_response",return_value=Mock(url=NQ91_NODE,text=drupal91())):
            pending=verify_review_evidence(row,check_attachments=False)
            self.assertFalse(pending["date"])
            self.assertTrue(pending["attachment_pending"])
            with patch("scanner.review_evidence.verify_document_attachment",return_value=(NQ91_PDF,"pdf","")),patch(
                "scanner.review_evidence.fetch_document_header",return_value=HEADER):
                proof=verify_review_evidence(row,check_attachments=True)
        self.assertEqual(proof["date"],NQ91_ISSUE_DATE)
        self.assertEqual(proof["date_source"],"document_first_page")
        self.assertTrue(proof["structured_issue_date_evidence"])
        c=[c for c in record(BeautifulSoup(drupal91(),"html.parser"),NQ91_NODE)["attachment_candidates"] if c.get("angiang_catalogue")][0]
        with patch("scanner.deep_document_discovery.verify_document_attachment",return_value=(NQ91_PDF,"pdf","")),patch(
            "scanner.deep_document_discovery.fetch_document_header",return_value=HEADER):
            results,_,_=inspect_candidates(Mock(),[c],NQ91_NODE,["snnmt.angiang.gov.vn"],{},lambda:False)
        self.assertEqual(results[0]["issue_date"],NQ91_ISSUE_DATE)
    def test_sharepoint_exact_counterpart_and_query_alias(self):
        for url in (HD91,HD91+"&lname=QuanLyVanBan"):
            r=record(BeautifulSoup(sharepoint91(),"html.parser"),url)
            self.assertEqual((r["doc_number"],r["issue_date"],r["agency"]),(NQ91_REF,NQ91_ISSUE_DATE,AGENCY))
            self.assertTrue(verified_file(r["attachment_candidates"][0],HEADER,HD91_PDF,"pdf"))
        self.assertEqual(document_url_key(HD91),document_url_key(HD91+"&lname=QuanLyVanBan"))
        self.assertIsNone(record(BeautifulSoup(sharepoint91("30/10/2026"),"html.parser"),HD91))
        self.assertIsNone(record(BeautifulSoup(sharepoint91(),"html.parser"),HD91+"&x=1"))
    def test_hold_exact_bad_date_replay_without_mutating_canonical_row(self):
        row={"link":NQ91_NODE,"doc_number":NQ91_REF,"agency":AGENCY,"title":NQ91_TITLE,
             "doc_type":"Nghị quyết","document_date":NQ91_BAD_DATE,
             "fingerprint":make_fingerprint(NQ91_REF,NQ91_TITLE),"sheets_receipt":[NQ91_REF,AGENCY,NQ91_NODE]}
        self.assertTrue(audited_date_conflict_row(row))
        self.assertEqual(replay_block_reason(row,set()),"audited_angiang_legacy_date_conflict")
        self.assertFalse(audited_date_conflict_row({**row,"document_date":NQ91_ISSUE_DATE}))
        self.assertFalse(audited_date_conflict_row({**row,"link":NQ91_NODE+"?x=1"}))
        self.assertEqual(row["document_date"],NQ91_BAD_DATE)
