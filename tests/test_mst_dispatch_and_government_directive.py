import unittest
from unittest.mock import patch,MagicMock
from bs4 import BeautifulSoup
from scanner.mst_consolidated import candidate, verified_record, unverified_reference, review_lead, AGENCY
from scanner.collectors import government_number_only_subject, enrich_items_from_detail, parse_html_items
from scanner.normalizer import government_resolution_catalogue_status, resolve_document_agency
from scanner.fast_lane import prepare_fast_document
from scanner.review_evidence import verify_review_evidence
from datetime import date

PAGE="https://mst.gov.vn/van-ban-phap-luat/35613.htm"
PDF="https://mic.mediacdn.vn/document/2026/12/31/2-cvbkhcnthuc-day-su-dung-dv-dtdmdnhhf2--signed-17986886585791511548012.pdf"
SHORT="10646/BKHCN-CNCPS"
FULL="10646/BKHCN-CĐSQG"
SUBJECT="V/v thúc đẩy sử dụng dịch vụ điện toán đám mây"
HTML=f'<h1><span class="title-page-link">Công văn điều hành số {SHORT} của Bộ Khoa học và Công nghệ: <p>{SUBJECT}</p></span></h1><a class="doc-download" href="{PDF}">Tải bản gốc</a>'
ROW={"title":"Xem chi tiết văn bản "+SHORT,"link":PAGE,"doc_number":SHORT,"doc_type":"Công văn"}
HEADER={"doc_number":FULL,"issue_date":"2026-12-28","doc_type":"Công văn","agency":AGENCY,"title":SUBJECT,"issuer_masthead_parser":2,"issuer_masthead_evidence":True,"header_evidence":True}
GOV="https://chinhphu.vn/?pageid=27160&docid=220972"
CT="44/CT-TTG"
CT_SUBJECT="Về các nhiệm vụ, giải pháp trọng tâm, cấp bách trong công tác bảo đảm an toàn thực phẩm và quản lý các chất độc hại"
CT_HTML=f'<table><tr><td>Số ký hiệu</td><td>44/CT-TTg</td></tr><tr><td>Ngày ban hành</td><td>30-12-2026</td></tr><tr><td>Cơ quan ban hành</td><td>Thủ tướng Chính phủ</td></tr><tr><td>Trích yếu</td><td>{CT_SUBJECT}</td></tr></table>'

class MstDispatchTests(unittest.TestCase):
    def test_real_catalogue_suffix_has_no_authority_over_exact_original(self):
        lead=candidate(BeautifulSoup(HTML,"html.parser"),PAGE,SHORT)
        self.assertEqual(lead["url"],PDF)
        verified=verified_record(ROW,SHORT,lead,HEADER,PAGE)
        self.assertEqual(verified["doc_number"],FULL)
        self.assertTrue(verified["mst_dispatch_verified"])
        self.assertEqual(verified["catalogue_number"],SHORT)
        self.assertFalse(unverified_reference(verified))
        self.assertTrue(unverified_reference(ROW))
        self.assertIsNone(prepare_fast_document({"group":"Văn Bản TW"},
            {**ROW,"issue_date":"2026-12-28","structured_number_evidence":True,"structured_issue_date_evidence":True}, {}, today=date(2026,12,31)))
        for diff in ({"doc_number":"10647/BKHCN-CĐSQG"},{"doc_number":"10646/BTC-CĐSQG"},
                     {"title":"Đề nghị khác hoàn toàn"},{"agency":"Bộ Tài chính"},{"issuer_masthead_evidence":False}):
            self.assertFalse(verified_record(ROW,SHORT,lead,{**HEADER,**diff},PAGE))
        self.assertFalse(verified_record({**ROW,"issue_date":"2026-12-27","structured_issue_date_evidence":True},SHORT,lead,HEADER,PAGE))
        self.assertFalse(candidate(BeautifulSoup(HTML.replace("10646/","10647/"),"html.parser"),PAGE,SHORT))
        self.assertFalse(unverified_reference({**ROW,"link":"https://example.org/35613.htm"}))

    def test_review_and_enrichment_require_same_original(self):
        response=MagicMock(url=PAGE,text=HTML,headers={"Content-Type":"text/html"})
        with patch("scanner.collectors.fetch_response",return_value=response),patch("scanner.document_header.fetch_document_header",return_value=HEADER):
            rows=enrich_items_from_detail(MagicMock(),[dict(ROW)],PAGE,{"detail_metadata_enrichment":True,"allowed_final_domains":["mst.gov.vn"]})
        self.assertEqual(rows[0]["doc_number"],FULL)
        with patch("scanner.review_evidence.fetch_response",return_value=response),patch("scanner.document_header.fetch_document_header",return_value=HEADER):
            proof=verify_review_evidence(review_lead(ROW,{}))
        self.assertEqual(proof["doc_number"],FULL)
        self.assertEqual(proof["date"],"2026-12-28")

class GovernmentDirectiveTests(unittest.TestCase):
    def test_exact_own_label_and_date_resolve_issuer_not_upload_portal(self):
        row=government_number_only_subject(BeautifulSoup(CT_HTML,"html.parser"),GOV,GOV,CT)
        self.assertEqual(row["agency"],"Thủ tướng Chính phủ")
        row["link"]=GOV
        self.assertEqual(government_resolution_catalogue_status(CT_SUBJECT,CT,"Chỉ thị",row),"verified")
        self.assertEqual(resolve_document_agency(CT_SUBJECT,CT,"Chỉ thị","","Hệ thống Văn bản Chính phủ",row),("Thủ tướng Chính phủ","document_number"))
        for diff in ({"government_catalogue_detail_evidence":False},{"structured_issue_date_evidence":False},
                     {"agency":"Văn phòng Chính phủ"},{"detail_identity_conflict":True}):
            self.assertEqual(government_resolution_catalogue_status(CT_SUBJECT,CT,"Chỉ thị",{**row,**diff}),"pending")
        self.assertFalse(government_number_only_subject(BeautifulSoup(CT_HTML.replace("Thủ tướng Chính phủ","Văn phòng Chính phủ"),"html.parser"),GOV,GOV,CT))
        self.assertFalse(government_number_only_subject(BeautifulSoup(CT_HTML,"html.parser"),GOV,GOV,CT,"29/12/2026"))
        listing='<table class="search-result"><tr><td><span class="code">44/CT-TTg</span></td><td><span class="issued-date">30/12/2026</span></td><td><a href="'+GOV+'">'+CT_SUBJECT+'</a></td></tr></table>'
        from scanner.config import config_for_source,load_source_config
        url="https://chinhphu.vn/he-thong-van-ban"
        items,_=parse_html_items(listing,url,config_for_source({"url":url},load_source_config()))
        self.assertEqual(len(items),1)
        self.assertTrue(items[0]["government_catalogue_origin"])
        self.assertEqual(government_resolution_catalogue_status(CT_SUBJECT,CT,"Chỉ thị",items[0]),"verified")
        self.assertEqual(resolve_document_agency(CT_SUBJECT,CT,"Chỉ thị","","Hệ thống Văn bản Chính phủ",items[0])[0],"Thủ tướng Chính phủ")

    def test_review_uses_same_label_without_taking_upload_date_for_issue(self):
        response=MagicMock(url=GOV,text=CT_HTML)
        with patch("scanner.review_evidence.fetch_response",return_value=response):
            result=verify_review_evidence({"link":GOV,"doc_number":CT,"doc_type":"Chỉ thị","title":CT_SUBJECT},check_attachments=False)
        self.assertEqual(result["date"],"2026-12-30")
        self.assertEqual(result["agency"],"Thủ tướng Chính phủ")
        self.assertTrue(result["government_catalogue_detail_evidence"])
        self.assertNotIn("header_evidence",result)
