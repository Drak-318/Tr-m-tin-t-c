import json
import unittest
from unittest.mock import Mock,patch
from bs4 import BeautifulSoup
from scanner.angiang_detail import (record,catalogue_status,contradicts,verified_file,audited_legacy_alias)
from scanner.collectors import enrich_items_from_detail
from scanner.review_evidence import verify_review_evidence
from scanner.persistent_memory import RunSeenIndex
from scanner.normalizer import classify_for_delivery,make_fingerprint
from scanner.deduplication import document_url_key,document_identity
from scanner.delivery_reconciliation import replay_block_reason
from scanner.deep_document_discovery import inspect_candidates

BASE="https://snnmt.angiang.gov.vn/node/"
SUBJECT="Sửa đổi, bổ sung Bảng giá đất lần đầu tỉnh An Giang áp dụng từ ngày 01 tháng 01 năm 2026 ban hành kèm theo Nghị quyết số 16/2025/NQ-HĐND ngày 30 tháng 12 năm 2025 được sửa đổi, bổ sung tại Nghị quyết số 01/2026/NQ-HĐND ngày 14 tháng 3 năm 2026 của Hội đồn"
AGENCY="HĐND tỉnh An Giang"
OLD_AGENCY="Sở Tư pháp An Giang - Sở Nông nghiệp và Môi trường - Văn bản quy phạm pháp luật"
DAY="2026-10-30"
P74=BASE+"6059";P81=BASE+"6013"
RAR="https://snnmt.angiang.gov.vn/sites/default/files/2026/12/van-ban/742026nqhdnd.rar"
PDF81="https://snnmt.angiang.gov.vn/sites/default/files/2026/12/van-ban/81-2026-nq-ho-tro-dong-bao-hiem-xa-hoi-tu-nguyen.pdf"
TITLE81="Nghị quyết số 81/2026/NQ-HĐND Quy định hỗ trợ tiền đóng bảo hiểm xã hội cho người tham gia bảo hiểm xã hội tự nguyện trên địa bàn tỉnh An Giang"
HD81="https://vpddbqh-hdnd.angiang.gov.vn/trang/VanBan/chitietvb.aspx?loaivb=V%C4%83n+b%E1%BA%A3n+Quy+ph%E1%BA%A1m+ph%C3%A1p+lu%E1%BA%ADt&itemID=471"
HD81_ALIAS=HD81+"&lname=QuanLyVanBan"
HD81_PDF="https://vpddbqh-hdnd.angiang.gov.vn/Lists/QuanLyVanBan/Attachments/471/7) Hỗ trợ đóng bảo hiểm xã hội tự nguyện.signed.signed.signed.signed.pdf"

def node_html(number="74/2026/NQ-HĐND",title=SUBJECT,file=RAR,date="30/10/2026",agency=AGENCY,kind="Nghị quyết"):
    fields=[("field-trich-yeu","Số ký hiệu",number),("field-ngay-ban-hanh","Ngày ban hành",f'<time datetime="2026-10-30T12:00:00Z">{date}</time>'),
        ("field-loai-van-ban","Loại văn bản",kind),("field-co-quan-ban-hanh","Cơ quan ban hành",agency)]
    return f'<h1 class="post-title">{title}</h1><div class="node__content">'+ "".join(
        f'<div class="field--name-{name}"><div class="field__label">{label}</div><div class="field__item">{value}</div></div>'
        for name,label,value in fields)+f'<div class="field--name-field-van-ban"><div class="field__label">Tập tin</div><div class="field__items"><div class="field__item"><a href="{file}">Tải</a></div></div></div></div>'

def hd81_html():
    fields=[("Số hiệu","81/2026/NQ-HĐND"),("Trích yếu nội dung","Nghị quyết Quy định hỗ trợ tiền đóng bảo hiểm xã hội cho người tham gia bảo hiểm xã hội tự nguyện trên địa bàn tỉnh An Giang"),
            ("Ngày ban hành","30/10/2026"),("Hình thức văn bản","Nghị quyết"),("Cơ quan ban hành","Hội đồng nhân dân"),
            ("Download",f'<a href="{HD81_PDF}">Tải</a>')]
    return '<table class="duthao_grid">'+''.join(f'<tr><td>{k}</td><td>{v}</td></tr>' for k,v in fields)+'</table>'

def soup(html):
    return BeautifulSoup(html,"html.parser")

def old_74():
    return {"link":P74,"source_url":P74,"title":SUBJECT,"doc_type":"Nghị quyết","doc_number":"16/2025/NQ-HĐND",
            "agency":OLD_AGENCY,"fingerprint":make_fingerprint("16/2025/NQ-HĐND",SUBJECT),"document_date":DAY,
            "date_basis":"source_posted_date","sheets_receipt":["16/2025/NQ-HĐND",OLD_AGENCY,P74]}

class AnGiangOwnDetailTests(unittest.TestCase):
    def test_exact_labelled_own_number_not_subject_citation_and_rar_is_not_pdf(self):
        r=record(soup(node_html()),P74)
        self.assertEqual((r["doc_number"],r["agency"],r["issue_date"]),("74/2026/NQ-HĐND",AGENCY,DAY))
        self.assertTrue(r["title"].startswith("Nghị quyết 74/2026/NQ-HĐND "))
        self.assertIn("16/2025/NQ-HĐND",r["title"])
        self.assertEqual([(c["url"],c["number"]) for c in r["attachment_candidates"]],[(RAR,"")])
        self.assertEqual(catalogue_status(r["title"],r["doc_number"],r["doc_type"],{**r,"link":P74}),"verified")
        self.assertEqual(catalogue_status(SUBJECT,"16/2025/NQ-HĐND","Nghị quyết",old_74()),"pending")
        self.assertEqual(classify_for_delivery(SUBJECT,OLD_AGENCY,"Nghị quyết","16/2025/NQ-HĐND","Địa phương",DAY,evidence=old_74()),(False,95))

    def test_wrong_route_type_agency_and_metadata_conflict(self):
        for html in (node_html(agency="Sở Nông nghiệp và Môi trường"),node_html(kind="Quyết định"),
                     node_html(date="31/10/2026"),node_html(title="Nghị quyết số 16/2025/NQ-HĐND "+SUBJECT)):
            self.assertIsNone(record(soup(html),P74))
        for page in (P74+"?a=1",P74.replace("https:","http:"),P74.replace("snnmt.angiang.gov.vn","user@snnmt.angiang.gov.vn")):
            self.assertIsNone(record(soup(node_html()),page))
        r=record(soup(node_html()),P74)
        self.assertFalse(contradicts(old_74(),r))
        self.assertTrue(contradicts({**old_74(),"structured_number_evidence":True},r))
        self.assertTrue(contradicts({**old_74(),"title":"Nghị quyết 16/2025/NQ-HĐND "+SUBJECT},r))

    def test_actual_review_and_enrichment_override_unstructured_cited_number(self):
        config={"detail_metadata_enrichment":True,"max_detail_enrichment":1}
        item={**old_74()}
        with patch("scanner.collectors.fetch_response",return_value=Mock(url=P74,text=node_html(),headers={"Content-Type":"text/html"})):
            out=enrich_items_from_detail(Mock(),[item],P74,config)[0]
        self.assertEqual(out["doc_number"],"74/2026/NQ-HĐND")
        self.assertEqual(out["agency"],AGENCY)
        self.assertEqual(config["_deep_review"][0]["error"],"DEEP_ARCHIVE_REVIEW_REQUIRED")
        with patch("scanner.review_evidence.make_session",return_value=Mock()),patch(
            "scanner.review_evidence.fetch_response",return_value=Mock(url=P74,text=node_html())):
            result=verify_review_evidence(old_74(),check_attachments=False)
            self.assertEqual(result["doc_number"],"74/2026/NQ-HĐND")
            self.assertEqual(result["date"],DAY)
            self.assertTrue(result["angiang_catalogue"])
            self.assertFalse(verify_review_evidence({**old_74(),"header_evidence":True},check_attachments=False).get("date"))

    def test_primary_pdf_header_must_match_exact_locality_date_and_number(self):
        r=record(soup(node_html(number="81 /2026/NQ-HĐND",title=TITLE81,file=PDF81)),P81)
        c=r["attachment_candidates"][0]
        proof={"header_evidence":True,"doc_number":"81/2026/NQ-HĐND","doc_type":"Nghị quyết",
               "agency":"HỘI ĐỒNG NHÂN DÂN TỈNH AN GIANG","issue_date":DAY}
        self.assertTrue(verified_file(c,proof,PDF81,"pdf"))
        for ch in ({"agency":"HĐND tỉnh Lâm Đồng"},{"issue_date":"2026-10-29"},{"doc_number":"74/2026/NQ-HĐND"}):
            self.assertFalse(verified_file(c,{**proof,**ch},PDF81,"pdf"))
        with patch("scanner.deep_document_discovery.verify_document_attachment",return_value=(PDF81,"pdf","")),patch(
             "scanner.deep_document_discovery.fetch_document_header",return_value={**proof,"agency":"HĐND tỉnh Lâm Đồng"}):
            rows,pending,_=inspect_candidates(Mock(),[c],P81,["snnmt.angiang.gov.vn"],{},lambda:False)
        self.assertEqual(rows,[])
        self.assertEqual(pending[0]["error"],"ANGIANG_OWN_HEADER_MISMATCH")
        self.assertEqual(pending[0]["catalogue_agency"],AGENCY)

    def test_audited_sharepoint_alias_exact_province_and_link(self):
        for url in (HD81,HD81_ALIAS):
            r=record(soup(hd81_html()),url)
            self.assertEqual((r["doc_number"],r["agency"],r["issue_date"]),("81/2026/NQ-HĐND",AGENCY,DAY))
            self.assertEqual(r["attachment_candidates"][0]["url"],HD81_PDF)
        self.assertEqual(document_url_key(HD81),document_url_key(HD81_ALIAS))
        for url in (HD81_ALIAS+"&x=1",HD81_ALIAS.replace("471","472"),HD81.replace("vpddbqh-hdnd","stc")):
            self.assertNotEqual(document_url_key(HD81),document_url_key(url))
            self.assertIsNone(record(soup(hd81_html()),url))
        self.assertIsNone(record(soup(hd81_html().replace("81/2026/NQ-HĐND","82/2026/NQ-HĐND")),HD81))

    def test_exact_received_bad_row_comparison_prevents_duplicate_without_repair(self):
        row=old_74()
        self.assertEqual(row["fingerprint"],"216de14faabcab3b0e27fbb9b86bafa0d4f40370838671b708742e2ac37f6ae5")
        correct=document_identity("74/2026/NQ-HĐND",SUBJECT,AGENCY,P74,"2026")
        self.assertEqual(audited_legacy_alias(row),correct)
        state={"documents":{"url:"+P74:row},"urls":{P74:"url:"+P74}}
        index=RunSeenIndex(state)
        self.assertTrue(index.contains(correct,"https://angiang.gov.vn/known-document.pdf"))
        self.assertTrue(index.contains(document_identity("74/2026/NQ-HĐND",SUBJECT,"HỘI ĐỒNG NHÂN DÂN TỈNH AN GIANG",P74,"2026"),"https://angiang.gov.vn/known-document.pdf"))
        self.assertFalse(index.contains(document_identity("74/2026/NQ-HĐND",SUBJECT,"HĐND tỉnh Lâm Đồng","other","2026"),"other"))
        self.assertEqual(replay_block_reason(row,set()),"audited_angiang_legacy_metadata")
        self.assertEqual(row["doc_number"],"16/2025/NQ-HĐND")
        for ch in ({"sheets_receipt":None},{"title":SUBJECT+" khác"},{"fingerprint":"wrong"},{"document_date":"2026-10-29"}):
            self.assertEqual(audited_legacy_alias({**row,**ch}),"")
