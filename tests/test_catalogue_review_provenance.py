"""Real consolidated-law list and local catalogue review lost-provenance cases."""
import unittest
from unittest.mock import Mock,patch
from bs4 import BeautifulSoup
from scanner.collectors import parse_html_items,government_number_only_subject
from scanner.config import config_for_source,load_source_config
from scanner.normalizer import (government_number_only_title,government_resolution_catalogue_status,
    resolve_document_agency)
from scanner.review_evidence import verify_review_evidence

ROOT="https://chinhphu.vn/he-thong-van-ban?classid=2629&mode=1"
PAGE="https://chinhphu.vn/?pageid=27160&docid=220956&classid=2629"
NUMBER="234/2026/VBHN-LQ-VPQH"
PDF="https://datafiles.chinhphu.vn/cpp/files/vbpq/2026/12/234-vbhn-vpqh.signed.pdf"
TITLE=NUMBER+" 23/12/2026"
SUBJECT="Luật Thư viện"
HTML=f"""<table><tr><td>Số ký hiệu</td><td>{NUMBER}</td></tr>
<tr><td>Ngày ban hành</td><td>23-12-2026</td></tr><tr><td>Cơ quan ban hành</td><td>Văn phòng Quốc hội</td></tr>
<tr><td>Trích yếu</td><td>{SUBJECT}</td></tr></table>"""
LIST=f"""<table class="search-result"><tr><td><a href="{PAGE}"><span class="code">{NUMBER}</span><span>23/12/2026</span></a></td>
<td><span class="issued-date">23/12/2026</span></td><td><a href="{PAGE}"><span>{SUBJECT}</span></a>
<div class="bl-doc-files"><a download href="{PDF}">Tài liệu đính kèm</a></div></td></tr></table>"""
CASES=[
("34/CT-UBND","Chỉ thị","UBND tỉnh Nghệ An",
 "Chỉ thị 34/CT-UBND Nghệ An tổ chức phong trào Tết trồng cây và quản lý bảo vệ rừng 2027",
 "https://luatvietnam.vn/nong-nghiep/chi-thi-34-ct-ubnd-nghe-an-to-chuc-phong-trao-tet-trong-cay-va-quan-ly-bao-ve-rung-2027-462736-d2.html"),
("8869/QĐ-UBND","Quyết định","UBND thành phố Hồ Chí Minh",
 "Quyết định 8869/QĐ-UBND TP.HCM 2026 phê duyệt khu vực không đấu giá khai thác khoáng sản",
 "https://luatvietnam.vn/tai-nguyen/quyet-dinh-8869-qd-ubnd-tp-hcm-2026-phe-duyet-khu-vuc-khong-dau-gia-khai-thac-khoang-san-462719-d2.html")]

def review(row,html,final=None):
    with patch("scanner.review_evidence.make_session",return_value=Mock()),patch(
        "scanner.review_evidence.fetch_response",return_value=Mock(url=final or row["link"],text=html)):
        return verify_review_evidence(row,check_attachments=False)

class CatalogueReviewProvenance(unittest.TestCase):
    def test_actual_list_uses_subject_and_consolidator(self):
        cfg=config_for_source({"url":ROOT},load_source_config())
        rows,_=parse_html_items(LIST,ROOT,cfg)
        self.assertEqual(len(rows),1)
        row=rows[0]
        self.assertEqual(row["title"],SUBJECT)
        self.assertEqual(row["doc_type"],"Văn bản hợp nhất")
        self.assertTrue(row["structured_number_evidence"])
        self.assertTrue(row["structured_issue_date_evidence"])
        self.assertEqual(row["attachment_candidates"][0]["url"],PDF)
        self.assertEqual(resolve_document_agency(SUBJECT,NUMBER,"Văn bản hợp nhất","Nguồn",evidence=row)[0],"Văn phòng Quốc hội")
        self.assertFalse(config_for_source({"url":ROOT+"&unverified=1"},load_source_config()).get("discover_structured_document_first"))

    def test_opaque_dated_consolidated_number_requires_detail(self):
        row={"title":TITLE,"doc_number":NUMBER,"doc_type":"Văn bản hợp nhất","link":PAGE}
        self.assertTrue(government_number_only_title(TITLE,NUMBER,PAGE))
        self.assertTrue(government_number_only_title(NUMBER,NUMBER,PAGE))
        self.assertFalse(government_number_only_title(TITLE+" "+SUBJECT,NUMBER,PAGE))
        self.assertEqual(government_resolution_catalogue_status(TITLE,NUMBER,row["doc_type"],row),"pending")
        result=review(row,HTML)
        self.assertEqual(result["title"],SUBJECT)
        self.assertEqual(result["agency"],"Văn phòng Quốc hội")
        self.assertEqual(result["date"],"2026-12-23")
        self.assertTrue(result["structured_agency_evidence"])
        for raw,final in [(HTML.replace(NUMBER,"235/2026/VBHN-LQ-VPQH"),PAGE),
                          (HTML.replace("Văn phòng Quốc hội","Quốc hội"),PAGE),
                          (HTML.replace("23-12-2026","23-12-2025"),PAGE),
                          (HTML,PAGE.replace("220956","220957"))]:
            self.assertEqual(government_number_only_subject(BeautifulSoup(raw,"html.parser"),PAGE,final,NUMBER),{})

    def test_recover_only_exact_local_title_slug_and_own_labelled_date(self):
        for n,k,a,t,u in CASES:
            row={"title":t,"doc_number":n,"doc_type":k,"link":u,"agency":"LuatVietnam - Văn bản mới - Tìm nâng cao"}
            raw="<div>Ngày ban hành: 29/12/2026</div>"
            result=review(row,raw)
            self.assertTrue(result["catalog_number_evidence"])
            self.assertEqual(result["agency"],a)
            self.assertFalse(result.get("header_evidence"))
            self.assertFalse(result.get("structured_agency_evidence"))
            self.assertEqual(resolve_document_agency(t,n,k,row["agency"],evidence={**row,**result})[0],a)
            for bad,final in [(raw.replace("Ngày ban hành","Ngày cập nhật"),u),
                              (raw,u.replace("-d2.html","-d1.html")),
                              (raw,u.replace("luatvietnam.vn","other.example")),
                              (raw+"<table><tr><td>Cơ quan ban hành</td><td>UBND tỉnh Cao Bằng</td></tr></table>",u),
                              (raw+"<table><tr><td>Số ký hiệu</td><td>999/QĐ-UBND</td></tr></table>",u)]:
                failure=review(row,bad,final)
                self.assertFalse(failure.get("catalog_number_evidence"))
            wrong={**row,"title":t.replace("Nghệ An","Cao Bằng").replace("TP.HCM","Hà Nội")}
            self.assertFalse(review(wrong,raw).get("catalog_number_evidence"))

    def test_local_consolidation_requires_explicit_province_and_preserves_distinct_identity(self):
        from scanner.deduplication import document_identity
        from scanner.collectors import enrich_items_from_detail
        cases=[
            ("220867","03/2026/VBHN-QĐ-UBND","UBND Tỉnh Quảng Ngãi","25/12/2026","UBND tỉnh Quảng Ngãi"),
            ("220866","01/2026/VBHN-NQ-HĐND","HĐND Tỉnh Nghệ An","24/12/2026","HĐND tỉnh Nghệ An"),
            ("220865","01/2026/VBHN-QĐ-UBND","UBND TP Cần Thơ","24/12/2026","UBND thành phố Cần Thơ")]
        for docid,ref,agency,day,canonical in cases:
            page=PAGE.replace("220956",docid)
            raw=HTML.replace(NUMBER,ref).replace("23-12-2026",day).replace("Văn phòng Quốc hội",agency).replace(SUBJECT,"Quy định chính sách địa phương")
            row={"title":"Quy định chính sách địa phương","doc_number":ref,"doc_type":"Văn bản hợp nhất","link":page,
                 "issue_date":day,"structured_number_evidence":True,"structured_issue_date_evidence":True}
            self.assertEqual(government_resolution_catalogue_status(row["title"],ref,row["doc_type"],row),"pending")
            cfg=config_for_source({"url":ROOT},load_source_config())
            with patch("scanner.collectors.fetch_response",return_value=Mock(url=page,text=raw,headers={"Content-Type":"text/html"})):
                enrich_items_from_detail(Mock(),[row],ROOT,cfg)
            self.assertEqual(row["agency"],canonical)
            self.assertTrue(row["government_catalogue_detail_evidence"])
            self.assertEqual(government_resolution_catalogue_status(row["title"],ref,row["doc_type"],row),"")
            proof=review({"title":row["title"],"doc_number":ref,"doc_type":row["doc_type"],"link":page},raw)
            self.assertEqual(proof["agency"],canonical)
            self.assertTrue(proof["government_catalogue_detail_evidence"])
            self.assertFalse(government_number_only_subject(BeautifulSoup(raw.replace(agency,"UBND tỉnh/thành phố"),"html.parser"),page,page,ref))
        ref="01/2026/VBHN-QĐ-UBND"
        self.assertNotEqual(document_identity(ref,"Quy định","UBND thành phố Cần Thơ",PAGE),
                            document_identity(ref,"Quy định","UBND tỉnh Quảng Ngãi",PAGE))
