import unittest
from datetime import datetime
from html import escape
from scanner.normalizer import (
    verified_issued_central_document, is_draft_title, classify_document,
    resolve_document_agency, classify_for_delivery, parse_date, is_too_old,
)
from scanner.collectors import parse_html_items, _select_listing
from scanner.config import config_for_source, load_source_config
from scanner.document_header import parse_header
from scanner.deduplication import document_identity

NUMBER="429/NQ-CP"
TITLE=("Về hồ sơ Tờ trình của Chính phủ trình Ủy ban Thường vụ Quốc hội cho ý kiến đối với các nội dung liên quan đến "
       "văn bản không do Chính phủ trình trong dự thảo Nghị quyết về quản lý cán bộ, công chức, viên chức theo vị trí việc làm")
CATALOG="https://chinhphu.vn/?pageid=27160&docid=220880"
PDF="https://datafiles.chinhphu.vn/cpp/files/vbpq/2026/12/429_nq-cp_26122026-signed.signed.pdf"
HEADER="""CHÍNH PHỦ                  CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM
                         Độc lập - Tự do - Hạnh phúc
Số: 429/NQ-CP                    Hà Nội, ngày 26 tháng 12 năm 2026
NGHỊ QUYẾT
Về hồ sơ Tờ trình của Chính phủ trình Ủy ban Thường vụ Quốc hội
cho ý kiến đối với các nội dung liên quan đến văn bản không do
Chính phủ trình trong dự thảo Nghị quyết về quản lý cán bộ,
công chức, viên chức theo vị trí việc làm
_______________
CHÍNH PHỦ
Căn cứ Luật Tổ chức Chính phủ ngày 18 tháng 02 năm 2025;"""

def listing_row():
    return {"title":TITLE,"doc_number":NUMBER,"doc_type":"Nghị quyết",
            "issue_date":"2026-12-26","link":CATALOG,
            "government_catalogue_origin":True,"structured_number_evidence":True,
            "structured_issue_date_evidence":True}

class IssuedDocumentDraftSubjectTests(unittest.TestCase):
    def test_actual_resolution_own_catalogue_fields_and_header(self):
        # Independently downloaded actual original: 2 pages, 280124 bytes,
        # SHA256 a2b796b8dd03da125b5a62b7a9fba8b6751b5cb9330000c8d66658a18b2bac59.
        # The 28 Dec publication overlay is NOT the 26 Dec issue date.
        root="https://chinhphu.vn/he-thong-van-ban"
        cfg=config_for_source({"url":root},load_source_config())
        html=f'''<table class="table search-result"><tr><th>Số ký hiệu</th><th>Ngày ban hành</th><th>Trích yếu</th></tr>
         <tr><td><a href="/?pageid=27160&amp;docid=220880"><span class="code">{NUMBER}</span></a></td>
         <td><span class="issued-date">26/12/2026</span></td><td><a href="/?pageid=27160&amp;docid=220880"><span class="substract">{escape(TITLE)}</span></a>
         <div class="bl-doc-files"><a href="{PDF}" download>Tài liệu đính kèm</a></div></td></tr></table>'''
        items,_=parse_html_items(html,root,cfg)
        row=next(r for r in _select_listing(items,len(items),cfg,prioritize=False) if "docid=220880" in r["link"])
        self.assertTrue(row["government_catalogue_origin"])
        self.assertTrue(verified_issued_central_document(row["title"],row))
        self.assertTrue(is_draft_title(TITLE))  # unproved title remains conservative
        self.assertFalse(is_draft_title(row["title"],row,NUMBER,"Nghị quyết"))
        issuer,_=resolve_document_agency(row["title"],NUMBER,"Nghị quyết",row.get("agency"),"Hệ thống Văn bản Chính phủ",row)
        self.assertEqual(issuer,"Chính phủ")
        self.assertEqual(classify_document(row["title"],issuer,"Nghị quyết",NUMBER,row["link"],evidence=row),"Văn bản quy phạm pháp luật")
        self.assertTrue(classify_for_delivery(row["title"],issuer,"Nghị quyết",NUMBER,"Văn Bản TW",issue_date=datetime.now().date().isoformat(),evidence=row)[0])
        header=parse_header(HEADER)
        self.assertEqual(header["doc_number"],NUMBER)
        self.assertEqual(header["issue_date"],"2026-12-26")
        self.assertEqual(header["agency"],"Chính phủ")
        h={**header,"title":header["title"],"link":PDF,"attachment_url":PDF,
           "attachment_kind":"pdf","date_source":"document_first_page"}
        self.assertTrue(verified_issued_central_document(h["title"],h))
        self.assertFalse(is_draft_title(h["title"],h,NUMBER,"Nghị quyết"))
        self.assertEqual(classify_document(h["title"],"Chính phủ","Nghị quyết",NUMBER,PDF,evidence=h),"Văn bản quy phạm pháp luật")
        self.assertEqual(document_identity(NUMBER,row["title"],issuer,CATALOG),document_identity(NUMBER,h["title"],issuer,PDF))
        for bad in ({"attachment_url":PDF.replace("datafiles.chinhphu.vn","example.org")},{"header_evidence":False},
                    {"agency":"Bộ Nội vụ"},{"verified_date":"2026-12-28"},{"date_source":"source_posted_date_detail"}):
            self.assertFalse(verified_issued_central_document(h["title"],{**h,**bad}))

    def test_fail_closed_for_real_drafts_and_conflicting_metadata(self):
        row=listing_row()
        for other in ("Dự thảo "+TITLE,"Lấy ý kiến "+TITLE,
                      "Về việc lấy ý kiến "+TITLE,
                      "Nghị quyết 428/NQ-CP của Chính phủ: "+TITLE,
                      "Nghị quyết 429/NQ-CP của Chính phủ: Dự thảo "+TITLE):
            self.assertTrue(is_draft_title(other,{**row,"title":other},NUMBER,"Nghị quyết"))
        for extra in ({"link":"https://example.org/?pageid=27160&docid=220880"},
                      {"link":CATALOG+"&docid=2"},{"structured_number_evidence":False},
                      {"structured_issue_date_evidence":False},{"government_catalogue_origin":False},
                      {"detail_identity_conflict":True},{"date_conflict":True},{"doc_type":"Dự thảo"},
                      {"structured_agency_evidence":True,"agency":"Bộ Nội vụ"},
                      {"issue_date":""},{"verified_date":"2026-12-27"}):
            self.assertTrue(is_draft_title(TITLE,{**row,**extra}),extra)
        self.assertTrue(is_draft_title(TITLE,row,"428/NQ-CP","Nghị quyết"))
        self.assertTrue(is_draft_title(TITLE,row,NUMBER,"Công văn"))
        # A labelled issued year and date must agree; stale issue dates must
        # not be retained just because an article was republished today.
        old={**row,"issue_date":"2026-10-01"}
        self.assertTrue(is_too_old(TITLE,NUMBER,60,"2026-12-29",now=datetime(2026,12,29),issue_date="2026-10-01",evidence=old))
        mismatch={**row,"doc_number":"429/2025/NQ-CP"}
        self.assertFalse(verified_issued_central_document(TITLE,mismatch))

    def test_same_rule_applies_to_issued_decisions_not_just_one_title(self):
        title="Phê duyệt Đề án triển khai công cụ lấy ý kiến người dân"
        row={**listing_row(),"title":title,"doc_type":"Quyết định","doc_number":"2616/QĐ-TTG"}
        self.assertTrue(is_draft_title(title))
        self.assertFalse(is_draft_title(title,row))
        self.assertEqual(classify_document(title,"Thủ tướng Chính phủ","Quyết định","2616/QĐ-TTG",CATALOG,evidence=row),"Văn bản khác")
        self.assertTrue(is_draft_title(title,{**row,"government_catalogue_origin":False}))
