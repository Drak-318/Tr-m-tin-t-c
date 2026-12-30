"""Actual 29 December 2026 government catalogue/received-row regressions."""
import copy
import unittest
from bs4 import BeautifulSoup
from unittest.mock import Mock,patch
from scanner.normalizer import government_resolution_catalogue_status,government_number_only_title
from scanner.collectors import government_number_only_subject,enrich_items_from_detail
from scanner.review_evidence import verify_review_evidence
from scanner.config import config_for_source,load_source_config
from scanner.persistent_memory import RunSeenIndex
from scanner.deduplication import document_identity
ROOT="https://chinhphu.vn/?pageid=41852&mode=0"
AN="https://chinhphu.vn/?pageid=27160&docid=220963"
LC="https://chinhphu.vn/?pageid=27160&docid=220962"
CAT="https://chinhphu.vn/?pageid=27160&docid=220961&classid=2629"
PDF="https://datafiles.chinhphu.vn/cpp/files/vbpq/2026/12/10-vbhn-ubnd-thanh-hoa.signed.pdf"
A="181/2026/QĐ-UBND"; L="118/2026/QĐ-UBND"; V="10/2026/VBHN-QĐ-UBND"
AT="Ban hành Quy định về quản lý hoạt động đo đạc và bản đồ trên địa bàn tỉnh An Giang"
LT="Ban hành quy định định mức kinh tế - kỹ thuật thống kê, kiểm kê đất đai và lập bản đồ hiện trạng sử dụng đất trên địa bàn tỉnh Lào Cai"
VT="Ban hành Quy định phân công, phân cấp thực hiện các nhiệm vụ quản lý nhà nước về giá, thẩm định giá thuộc phạm vi quản lý của tỉnh Thanh Hóa"
OLD="Hệ thống Văn bản Chính phủ - Luật - Pháp lệnh - Tất cả văn bản"
OLDV="Hệ thống văn bản Chính phủ - Bộ, cơ quan ngang Bộ"
DAY="2026-12-29"
def html(ref,agency,title,day="29-12-2026"):
    return f'''<table><tr><td>Số ký hiệu</td><td>{ref}</td></tr>
<tr><td>Ngày ban hành</td><td>{day}</td></tr><tr><td>Cơ quan ban hành</td><td>{agency}</td></tr>
<tr><td>Trích yếu</td><td>{title}</td></tr></table>'''
def status(row):
    return government_resolution_catalogue_status(row["title"],row["doc_number"],row["doc_type"],row,row.get("issue_date"))
def item(url,number,title,kind="Quyết định"):
    return {"link":url,"doc_number":number,"title":title,"doc_type":kind,"agency":OLD,
            "issue_date":DAY,"structured_number_evidence":True,"structured_issue_date_evidence":True}
def receipt(url,number,title,agency,kind):
    return {"link":url,"doc_number":number,"title":title,"agency":agency,"doc_type":kind,"document_date":DAY,
            "sheets_receipt":[number,agency,url]}

class GovernmentLocalDeliveryGuard(unittest.TestCase):
    def test_unverified_government_local_row_never_exports(self):
        row=item(AN,A,AT)
        self.assertEqual(status(row),"pending")
        for setup in ({"agency":"UBND tỉnh An Giang","structured_agency_evidence":True},
                      {"agency":"UBND tỉnh An Giang","government_catalogue_detail_evidence":True},
                      {"agency":"UBND tỉnh An Giang","structured_agency_evidence":True,"government_catalogue_detail_evidence":True,"issue_date":"2025-12-29"},
                      {"agency":"UBND tỉnh An Giang","structured_agency_evidence":True,"government_catalogue_detail_evidence":True,"detail_identity_conflict":True}):
            self.assertEqual(status({**row,**setup}),"pending")
        verified={**row,"agency":"UBND tỉnh An Giang","structured_agency_evidence":True,"government_catalogue_detail_evidence":True}
        self.assertEqual(status(verified),"")
        self.assertEqual(status({**row,"link":"https://example.vn/detail"}),"")
    def test_discovered_actual_catalogue_route_uses_bounded_detail_and_own_subject(self):
        cfg=config_for_source({"url":ROOT},load_source_config())
        self.assertEqual(cfg["verify_local_government_issuer"],12)
        for page,n,t,a in [(AN,A,AT,"UBND Tỉnh An Giang"),(LC,L,LT,"UBND Tỉnh Lào Cai")]:
            row=item(page,n,t)
            with patch("scanner.collectors.fetch_response",return_value=Mock(url=page,text=html(n,a,t),headers={"Content-Type":"text/html"})) as fetch:
                enrich_items_from_detail(Mock(),[row],ROOT,cfg)
            self.assertEqual(fetch.call_count,1)
            self.assertEqual(row["agency"],a)
            self.assertEqual(status(row),"")
            self.assertTrue(row["government_catalogue_detail_evidence"])
    def test_invalid_detail_must_not_publish(self):
        for body,final in [(html(A,"HĐND Tỉnh An Giang",AT),AN),(html(L,"UBND Tỉnh An Giang",AT),AN),
                           (html(A,"UBND Tỉnh An Giang",AT,day="29-12-2025"),AN),
                           (html(A,"UBND Tỉnh An Giang",AT),LC)]:
            self.assertFalse(government_number_only_subject(BeautifulSoup(body,"html.parser"),AN,final,A,DAY))
    def test_generic_direct_vbhn_held_and_catalogue_subject_proven(self):
        row=item(PDF,V,"Văn bản hợp nhất","Văn bản hợp nhất")
        self.assertTrue(government_number_only_title(row["title"],V,PDF))
        self.assertEqual(status({**row,"header_evidence":True,"date_source":"document_first_page"}),"pending")
        self.assertEqual(status({**row,"title":VT,"header_evidence":True,"date_source":"document_first_page"}),"pending")
        exact=government_number_only_subject(BeautifulSoup(html(V,"UBND Tỉnh Thanh Hóa",VT),"html.parser"),CAT,CAT,V)
        self.assertEqual(exact["agency"],"UBND tỉnh Thanh Hóa")
        self.assertEqual(status({**exact,"link":CAT}),"")
    def test_review_preserves_exact_catalogue_metadata(self):
        for page,n,t,a in [(AN,A,AT,"UBND Tỉnh An Giang"),(LC,L,LT,"UBND Tỉnh Lào Cai"),(CAT,V,VT,"UBND Tỉnh Thanh Hóa")]:
            row=item(page,n,t,"Văn bản hợp nhất" if n==V else "Quyết định")
            with patch("scanner.review_evidence.fetch_response",return_value=Mock(url=page,text=html(n,a,t))),patch("scanner.review_evidence.verify_document_attachment") as attachment:
                evidence=verify_review_evidence(row)
            self.assertEqual(evidence["date"],DAY)
            self.assertTrue(evidence["government_catalogue_detail_evidence"])
            self.assertFalse(attachment.called)
            self.assertEqual(status({**row,**evidence}),"")
    def test_exact_received_history_aliases_no_mutation_or_cross_province(self):
        rows=[receipt(AN,A,AT,OLD,"Quyết định"),receipt(LC,L,LT,OLD,"Quyết định"),receipt(PDF,V,"Văn bản hợp nhất",OLDV,"Văn bản hợp nhất")]
        state={"documents":{str(i):r for i,r in enumerate(rows)}}
        original=copy.deepcopy(state)
        seen=RunSeenIndex(state)
        for n,agency in ((A,"UBND tỉnh An Giang"),(L,"UBND tỉnh Lào Cai"),(V,"UBND tỉnh Thanh Hóa")):
            self.assertTrue(seen.contains(document_identity(n,"Trích yếu",agency,"https://other.invalid"),"https://other.invalid"))
        self.assertFalse(seen.contains(document_identity(A,"Trích yếu","UBND tỉnh Lào Cai","https://other.invalid"),"https://other.invalid"))
        self.assertEqual(state,original)
        for change in ({'document_date':'2026-12-28'},{'title':'Tiêu đề khác'},{'sheets_receipt':[]},{'link':LC}):
            bad=RunSeenIndex({"documents":{"legacy":{**rows[0],**change}}})
            self.assertFalse(bad.contains(document_identity(A,AT,"UBND tỉnh An Giang","https://other.invalid"),"https://other.invalid"))
