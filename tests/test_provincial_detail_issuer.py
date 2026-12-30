import unittest
from unittest.mock import Mock,patch
from bs4 import BeautifulSoup
from scanner.provincial_detail_issuer import detail_key,dongthap_record,phutho_lead,phutho_record
from scanner.collectors import enrich_items_from_detail
from scanner.normalizer import resolve_document_agency, classify_document, classify_for_delivery, is_personal_or_one_off_document
from scanner.provincial_detail_issuer import issuer_pending
from scanner.review_evidence import verify_review_evidence

PT="https://phutho.dcs.vn/ContentDetail/FileInforView?FileInforId=1b8ac636-e627-4174-aae9-584244afbf9f"
DT="https://www.dongthap.gov.vn/web/cong-thong-tin-dtp/chi-tiet?id=13397769"
TITLE="Quyết định số 4472/QĐ-UBND ngày 28/12/2026 của UBND tỉnh ban hành Chương trình tiết kiệm, chống lãng phí năm 2027 của tỉnh Phú Thọ"
PATH="/AllUpload/FCKUploads/0f5b119c-00f9-4acc-9790-902aaa07daf0/QD4472.pdf"
PT_HTML=f'''<div class="card"><div class="card-header"><h6 class="card-title">{TITLE}</h6></div>
<div class="card-body"><script>$("#viewer").kendoPDFViewer({{pdfjsProcessing: {{file: "{PATH}"}}}})</script></div></div>
<div class="card"><div class="card-header"><h6 class="card-title">Lọc văn bản</h6></div></div>'''
HEADER={"header_evidence":True,"doc_number":"4472/QĐ-UBND","doc_type":"Quyết định","issue_date":"2026-12-28","agency":"ỦY BAN NHÂN DÂN TỈNH PHÚ THỌ"}
FIELDS={"Số văn bản":"4210/QĐ-UBND","Ngày ban hành":"30-12-2026","Trích yếu":"Về việc đấu giá cho thuê quyền sử dụng đất để lựa chọn nhà đầu tư",
        "Cơ quan ban hành":"Ủy ban nhân dân tỉnh Đồng Tháp","Phân loại":"Quyết định"}
def table(fields):
    return '<table id="tblDatatable">'+''.join(f'<tr><td class="column-title">{k}</td><td class="column-content">{v}</td></tr>' for k,v in fields.items())+'</table><table><tr><td>9999/QĐ-UBND</td></tr></table>'
def soup(html):return BeautifulSoup(html,"html.parser")


class ProvincialDetailIssuerTests(unittest.TestCase):
    def test_dongthap_fields_not_related_table(self):
        row=dongthap_record(soup(table(FIELDS)),DT)
        self.assertEqual((row["doc_number"],row["agency"],row["issue_date"]),("4210/QĐ-UBND","UBND tỉnh Đồng Tháp","2026-12-30"))
        self.assertTrue(row["structured_agency_evidence"])
        self.assertFalse(row.get("header_evidence",False))
        self.assertIsNone(dongthap_record(soup(table({**FIELDS,"Cơ quan ban hành":"Ủy ban nhân dân tỉnh"})),DT))
        self.assertIsNone(dongthap_record(soup(table({**FIELDS,"Số văn bản":"4210/QĐ-UBND 12"})),DT))
        self.assertIsNone(dongthap_record(soup(table(FIELDS)+table(FIELDS)),DT))
    def test_phutho_only_verified_own_pdf(self):
        lead=phutho_lead(soup(PT_HTML),PT)
        self.assertEqual(lead["url"],"https://phutho.dcs.vn"+PATH)
        self.assertEqual(phutho_record(lead,HEADER)["agency"],"UBND tỉnh Phú Thọ")
        for change in ({"issue_date":"2026-12-29"},{"doc_number":"4269/QĐ-UBND"},{"agency":"UBND tỉnh Bắc Ninh"},{"header_evidence":False}):
            self.assertIsNone(phutho_record(lead,{**HEADER,**change}))
        self.assertIsNone(phutho_lead(soup(PT_HTML.replace(PATH,"https://other.example/QD4472.pdf")),PT))
        self.assertIsNone(phutho_lead(soup(PT_HTML.replace("pdfjsProcessing:","notAPdf:")),PT))
        self.assertIsNone(phutho_lead(soup(PT_HTML.replace("của UBND tỉnh","căn cứ UBND tỉnh")),PT))
    def test_route_scope(self):
        self.assertFalse(detail_key(PT+"&extra=1"))
        self.assertFalse(detail_key(DT.replace("www.dongthap.gov.vn","fake.dongthap.gov.vn")))
        self.assertFalse(detail_key(DT.replace("https:","http:")))
    def test_enrichment_forces_known_number_date_and_keeps_source_url(self):
        for url,html,title,number,date,agency in ((PT,PT_HTML,TITLE,"4472/QĐ-UBND","2026-12-28","UBND tỉnh Phú Thọ"),
                (DT,table(FIELDS),"Quyết định số 4210/QĐ-UBND về việc đấu giá","4210/QĐ-UBND","2026-12-30","UBND tỉnh Đồng Tháp")):
            item={"link":url,"title":title,"doc_number":number,"doc_type":"Quyết định","issue_date":date,
                  "structured_number_evidence":True,"structured_issue_date_evidence":True,"agency":"Cổng thông tin"}
            response=Mock(url=url,text=html,headers={"Content-Type":"text/html"})
            with patch("scanner.collectors.fetch_response",return_value=response) as fetch,patch("scanner.collectors.fetch_document_header",return_value=HEADER) as hdr:
                result=enrich_items_from_detail(Mock(),[item],url,{"detail_metadata_enrichment":True,"discover_structured_document_first":True})[0]
            self.assertEqual(fetch.call_count,1)
            self.assertEqual(hdr.call_count,int(url==PT))
            self.assertEqual(result["agency"],agency)
            self.assertEqual(result["link"],url)
            self.assertEqual(resolve_document_agency(result["title"],number,"Quyết định",result["agency"],"Cổng thông tin",result)[0],agency)
    def test_wrong_detail_redirect_or_date_never_overwrites(self):
        for final,date in ((DT.replace("13397769","13397768"),"2026-12-30"),(DT,"2026-12-29")):
            item={"link":DT,"title":"Quyết định số 4210/QĐ-UBND","doc_number":"4210/QĐ-UBND","issue_date":date,"agency":"Cổng thông tin"}
            with patch("scanner.collectors.fetch_response",return_value=Mock(url=final,text=table(FIELDS),headers={"Content-Type":"text/html"})):
                result=enrich_items_from_detail(Mock(),[item],DT,{"detail_metadata_enrichment":True})[0]
            self.assertEqual(result["agency"],"Cổng thông tin")
            self.assertTrue(result["detail_identity_conflict"])

    def test_unverified_issuer_kept_out_of_delivery(self):
        item={"link":PT,"doc_number":"4472/QĐ-UBND","title":TITLE,"issue_date":"2026-12-28","agency":"Đảng bộ Phú Thọ"}
        self.assertTrue(issuer_pending(item["doc_number"],item))
        self.assertEqual(classify_for_delivery(TITLE,item["agency"],"Quyết định",item["doc_number"],"Văn bản Đảng",issue_date=item["issue_date"],evidence=item),(False,95))
        verified={**item,**phutho_record(phutho_lead(soup(PT_HTML),PT),HEADER)}
        self.assertFalse(issuer_pending(item["doc_number"],verified))
        self.assertEqual(classify_document(TITLE,verified["agency"],"Quyết định",item["doc_number"],PT,evidence=verified),"Văn bản địa phương")
    def test_review_uses_same_scoped_proof(self):
        for url,html,number,date,agency in ((PT,PT_HTML,"4472/QĐ-UBND","2026-12-28","UBND tỉnh Phú Thọ"),(DT,table(FIELDS),"4210/QĐ-UBND","2026-12-30","UBND tỉnh Đồng Tháp")):
            row={"link":url,"doc_number":number,"doc_type":"Quyết định"}
            with patch("scanner.review_evidence.fetch_response",return_value=Mock(url=url,text=html)),patch("scanner.review_evidence.fetch_document_header",return_value=HEADER):
                result=verify_review_evidence(row)
            self.assertEqual((result["date"],result["agency"]),(date,agency))
            self.assertFalse(issuer_pending(number,{**row,**result}))
    def test_complaint_case_not_general_procedure(self):
        self.assertTrue(is_personal_or_one_off_document("Quyết định về việc đình chỉ giải quyết khiếu nại (vụ việc Nguyễn Văn An)","Quyết định","4184/QĐ-UBND"))
        self.assertFalse(is_personal_or_one_off_document("Quyết định về quy trình đình chỉ giải quyết khiếu nại","Quyết định","4184/QĐ-UBND"))
        self.assertFalse(is_personal_or_one_off_document("Quyết định về việc đình chỉ giải quyết khiếu nại (vụ việc đất đai)","Quyết định","4184/QĐ-UBND"))
