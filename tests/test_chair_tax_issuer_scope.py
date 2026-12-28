import unittest
from datetime import datetime
from zoneinfo import ZoneInfo
from scanner.normalizer import (
    catalogue_local_issuer,tax_dispatch_catalogue_issuer,resolve_document_agency,
    classify_for_delivery,issuer_from_document_number,
)
from scanner.deduplication import document_identity
from scanner.subject_dedup import agency_key
from scanner.persistent_memory import RunSeenIndex
from scanner.collectors import catalog_document_number,parse_html_items
from scanner.classification import classify_document

LABEL="LuatVietnam - Văn bản mới - Văn bản luật Việt Nam"
CHAIRS=(
 ("224/2026/QĐ-CTUBND","Cà Mau","Quyết định 224/2026/QĐ-CTUBND của Chủ tịch Ủy ban nhân dân tỉnh Cà Mau quy định thẩm quyền bổ nhiệm và nguyên tắc xác định nguồn nhân sự tại chỗ, nguồn nhân sự từ nơi khác trong việc bổ nhiệm công chức, viên chức lãnh đạo, quản lý trên địa bàn tỉnh Cà Mau","https://luatvietnam.vn/can-bo/quyet-dinh-224-2026-qd-ctubnd-ca-mau-tham-quyen-bo-nhiem-va-xac-dinh-nguon-nhan-su-462407-d2.html"),
 ("138/2026/QĐ-CTUBND","An Giang","Quyết định 138/2026/QĐ-CTUBND của Chủ tịch Ủy ban nhân dân tỉnh An Giang phân cấp thẩm quyền khai thác, xử lý tài sản kết cấu hạ tầng thủy lợi","https://luatvietnam.vn/nong-nghiep/quyet-dinh-138-2026-qd-ctubnd-an-giang-phan-cap-tham-quyen-khai-thac-xu-ly-tai-san-ha-tang-thuy-loi-456657-d2.html"),
)
TAX=(
 ("44/CĐ-CT","Công điện 44/CĐ-CT của Cục Thuế triển khai chính sách thuế giá trị gia tăng từ ngày 01/01/2027","https://luatvietnam.vn/thue/cong-dien-44-cd-ct-2026-cua-cuc-thue-trien-khai-chinh-sach-thue-gia-tri-gia-tang-tu-01-01-2027-462399-d6.html","2026-12-25"),
 ("36/CĐ-CT","Công điện 36/CĐ-CT của Cục Thuế triển khai Nghị quyết 63/2026/QH16 ngày 21/11/2026 của Quốc hội về chính sách đặc thù xử lý nợ lệ phí môn bài và tiền chậm nộp để tháo gỡ khó khăn cho người nộp thuế","https://luatvietnam.vn/thue/cong-dien-36-cd-ct-2026-cua-cuc-thue-trien-khai-nghi-quyet-63-2026-qh16-ve-xu-ly-no-le-phi-mon-bai-457539-d6.html","2026-11-23"),
)

def ev(num,url,**extra):
    return {"doc_number":num,"link":url,"catalog_number_evidence":True,**extra}

class ChairTaxIssuerScopeTests(unittest.TestCase):
    def test_actual_chair_title_and_slug(self):
        for num,province,title,url in CHAIRS:
            agency="Chủ tịch UBND tỉnh "+province
            self.assertEqual(resolve_document_agency(title,num,"Quyết định",LABEL,evidence=ev(num,url)),(agency,"catalogue_title_slug"))
            self.assertEqual(agency_key(agency),"chủ tịch ủy ban nhân dân tỉnh "+province.casefold())
            self.assertEqual(classify_document(title,LABEL,"Quyết định",num,url),"Văn bản địa phương")
        n="116/2026/QĐ-CTUBND"
        t="Quyết định 116/2026/QĐ-CTUBND Cần Thơ phân cấp thẩm quyền xác lập quyền sở hữu toàn dân"
        u="https://luatvietnam.vn/tai-chinh/quyet-dinh-116-2026-qd-ctubnd-can-tho-phan-cap-tham-quyen-xac-lap-quyen-so-huu-toan-dan-461916-d2.html"
        self.assertEqual(catalogue_local_issuer(t,n,"Quyết định",ev(n,u)),"Chủ tịch UBND thành phố Cần Thơ")

    def test_chair_identity_never_globally_collapses_provinces_or_collective(self):
        n,t,u=CHAIRS[1][0],CHAIRS[1][2],CHAIRS[1][3]
        a=document_identity(n,t,"Chủ tịch UBND tỉnh An Giang",u)
        b=document_identity(n,t,"Chủ tịch UBND tỉnh Lâm Đồng",u.replace("an-giang","lam-dong"))
        self.assertNotEqual(a,b)
        self.assertIn("|locality:an giang|authority:chủ tịch ubnd",a)
        self.assertEqual(a,document_identity(n,t,"Chủ tịch Ủy ban nhân dân tỉnh An Giang",u))
        for unknown in (LABEL,"UBND tỉnh An Giang","Chủ tịch UBND tỉnh An Giang - Văn bản mới",""):
            self.assertEqual(document_identity(n,t,unknown,u),"url:"+u)
        self.assertNotEqual(a,document_identity(n.replace("CTUBND","UBND"),t,"UBND tỉnh An Giang",u))
        self.assertEqual(document_identity("2724/QĐ-CTUBND",t,"Chủ tịch UBND tỉnh An Giang",u),"url:"+u)
        self.assertNotEqual(document_identity("2724/QĐ-CTUBND",t,"Chủ tịch UBND tỉnh An Giang",u,"2026"),document_identity("2724/QĐ-CTUBND",t,"Chủ tịch UBND tỉnh An Giang",u,"2027"))

    def test_reject_incidental_wrong_or_ambiguous_chair(self):
        n,province,t,u=CHAIRS[0]
        for title in (t.replace("Chủ tịch ",""),t.replace("Cà Mau","An Giang",1),"Dự thảo "+t,
                      "Quyết định 224/2026/QĐ-CTUBND ban hành quy định của Chủ tịch UBND tỉnh Cà Mau"):
            self.assertEqual(catalogue_local_issuer(title,n,"Quyết định",ev(n,u)),"")
        self.assertEqual(catalogue_local_issuer(t,n,"Quyết định",ev(n,u.replace("ca-mau","an-giang"))),"")
        self.assertEqual(catalogue_local_issuer(t,n,"Quyết định",ev(n,u,catalog_number_evidence=False)),"")
        self.assertEqual(resolve_document_agency(t,n,"Quyết định","Chủ tịch UBND tỉnh An Giang",
                                                 evidence=ev(n,u,header_evidence=True))[0],"Chủ tịch UBND tỉnh An Giang")
        self.assertEqual(agency_key("Chủ tịch UBND tỉnh Cà Mau - Văn bản mới"),"")
        self.assertEqual(agency_key("UBND tỉnh Cà Mau"),"ủy ban nhân dân tỉnh cà mau")

    def test_catalogued_tax_dispatch_d6_only_when_explicit_national_body(self):
        for n,t,u,date in TAX:
            evidence=ev(n,u,issue_date=date)
            self.assertEqual(tax_dispatch_catalogue_issuer(t,n,"Công điện",evidence),"Cục Thuế")
            self.assertEqual(resolve_document_agency(t,n,"Công điện",LABEL,evidence=evidence),("Cục Thuế","catalogue_title_slug"))
            self.assertEqual(catalog_document_number(t,u,{"public_document_catalog":"luatvietnam"}),n)
            html=f'<main><div><a href="{u}">{t}</a><p>Ban hành: {date[8:10]}/{date[5:7]}/{date[:4]}</p></div></main>'
            rows,_=parse_html_items(html,"https://luatvietnam.vn/van-ban-moi.html",{"public_document_catalog":"luatvietnam"})
            self.assertEqual(len(rows),1)
            self.assertTrue(rows[0]["catalog_number_evidence"])
            self.assertEqual(rows[0]["issue_date"],date)
        n,t,u,date=TAX[0]
        for title,link in [(t.replace("Cục Thuế","Cục Thuế tỉnh Hà Nội"),u),(t.replace("của Cục Thuế","về công tác của Cục Thuế"),u),
                           (t,u.replace("cua-cuc-thue","cua-thu-tuong")),(t,u.replace("-d6.html","-article.html")),
                           (t,u.replace("/thue/","/news/")),(t,u.replace("luatvietnam.vn","example.invalid"))]:
            self.assertEqual(tax_dispatch_catalogue_issuer(title,n,"Công điện",ev(n,link,issue_date=date)),"")
            self.assertEqual(catalog_document_number(title,link,{"public_document_catalog":"luatvietnam"}),"")
        self.assertEqual(tax_dispatch_catalogue_issuer(t,n,"Công điện",ev(n,u,issue_date="2025-12-25")),"")
        self.assertEqual(tax_dispatch_catalogue_issuer(t.replace(" của Cục Thuế"," 2026 của Cục Thuế"),n,"Công điện",ev(n,u,issue_date=date)),"Cục Thuế")
        self.assertEqual(tax_dispatch_catalogue_issuer(t.replace(" của Cục Thuế"," 2027 của Cục Thuế"),n,"Công điện",ev(n,u,issue_date=date)),"")
        self.assertEqual(issuer_from_document_number(n),"")
        self.assertEqual(agency_key("Cục Thuế"),"cục thuế")
        self.assertEqual(agency_key("Cục Thuế tỉnh Hà Nội"),"")

    def test_tax_identity_annual_and_unknown_authority_url(self):
        n,t,u,_=TAX[0]
        a=document_identity(n,t,"Cục Thuế",u,"2026")
        self.assertIn("|authority:cục thuế|year:2026",a)
        self.assertNotEqual(a,document_identity(n,t,"Cục Thuế",u,"2027"))
        for agency,year in [(LABEL,"2026"),("Cục Thuế tỉnh Hà Nội","2026"),("Cục Thuế","")]:
            self.assertEqual(document_identity(n,t,agency,u,year),"url:"+u)

    def test_read_time_alias_requires_exact_ack_and_does_not_rewrite_old_keys(self):
        n,p,t,u=CHAIRS[0]
        old="number:"+n+"|issuer:QĐ-CTUBND|locality:|authority:"
        row={"doc_number":n,"doc_type":"Quyết định","title":t,"link":u,"agency":LABEL}
        state={"documents":{old:row},"urls":{u:old}}
        identity=document_identity(n,t,"Chủ tịch UBND tỉnh Cà Mau",u)
        self.assertFalse(RunSeenIndex(state).contains(identity,"https://example.gov.vn/different"))
        row["sheets_receipt"]=[n,LABEL,u]
        index=RunSeenIndex(state)
        self.assertTrue(index.contains(identity,"https://example.gov.vn/different"))
        other=document_identity(n,t,"Chủ tịch UBND tỉnh An Giang",u)
        self.assertFalse(index.contains(other,"https://example.gov.vn/other"))
        self.assertEqual(list(state["documents"]),[old])
        n,t,u,day=TAX[0]
        row2={"doc_number":n,"doc_type":"Công điện","title":t,"link":u,"agency":LABEL,"document_date":day,"date_basis":"issue_date","sheets_receipt":[n,LABEL,u]}
        state2={"documents":{"old-tax":row2},"urls":{u:"old-tax"}}
        a=document_identity(n,t,"Cục Thuế",u,"2026")
        self.assertTrue(RunSeenIndex(state2).contains(a,"https://example.gov.vn/other"))
        self.assertFalse(RunSeenIndex(state2).contains(document_identity(n,t,"Cục Thuế",u,"2027"),"https://example.gov.vn/other"))
        row2["date_basis"]="source_posted_date"
        self.assertFalse(RunSeenIndex(state2).contains(a,"https://example.gov.vn/other"))

    def test_keep_verified_normative_chair_policy_personal_gate_unchanged(self):
        year=datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).year
        today=datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).date().isoformat()
        n=CHAIRS[0][0].replace("2026",str(year))
        t=CHAIRS[0][2].replace("2026",str(year))
        u=CHAIRS[0][3].replace("224-2026","224-"+str(year))
        agency="Chủ tịch UBND tỉnh Cà Mau"
        self.assertTrue(classify_for_delivery(t,agency,"Quyết định",n,"Văn Bản TW",issue_date=today,evidence=ev(n,u,issue_date=today))[0])
        personal="Quyết định "+n+" về việc nâng bậc lương cho ông Nguyễn Văn An"
        self.assertFalse(classify_for_delivery(personal,agency,"Quyết định",n,"Văn Bản TW",issue_date=today,evidence=ev(n,u,issue_date=today))[0])
