import unittest
from datetime import datetime
from zoneinfo import ZoneInfo

from scanner.normalizer import (
    catalogue_local_issuer, resolve_document_agency, verified_local_policy_plan,
    classify_for_delivery, is_local_central_rollout,
)
from scanner.deduplication import document_identity

LABEL="LuatVietnam - Văn bản mới - Tra cứu văn bản"
SAMPLES=(
    ("Kế hoạch 5388/KH-UBND Cao Bằng triển khai Nghị quyết 303/NQ-CP phát triển nhà ở xã hội 2026-2030",
     "5388/KH-UBND","Kế hoạch","UBND tỉnh Cao Bằng",
     "https://luatvietnam.vn/dat-dai/ke-hoach-5388-kh-ubnd-cao-bang-trien-khai-nghi-quyet-303-nq-cp-phat-trien-nha-o-xa-hoi-2026-2030-462402-d2.html"),
    ("Quyết định 5728/QĐ-UBND Nghệ An 2026 duyệt quy trình nội bộ, điện tử thủ tục hành chính hàng hải, đường thủy",
     "5728/QĐ-UBND","Quyết định","UBND tỉnh Nghệ An",
     "https://luatvietnam.vn/hanh-chinh/quyet-dinh-5728-qd-ubnd-nghe-an-2026-duyet-quy-trinh-noi-bo-dien-tu-thu-tuc-hanh-chinh-hang-hai-duong-thuy-462403-d2.html"),
    ("Quyết định 87/2026/QĐ-UBND Cao Bằng bãi bỏ một số Quyết định UBND tỉnh",
     "87/2026/QĐ-UBND","Quyết định","UBND tỉnh Cao Bằng",
     "https://luatvietnam.vn/hanh-chinh/quyet-dinh-87-2026-qd-ubnd-cao-bang-bai-bo-mot-so-quyet-dinh-ubnd-tinh-462401-d2.html"),
)

def evidence(num,url,**extra):
    return {"doc_number":num,"link":url,"catalog_number_evidence":True,**extra}

class CatalogueIssuerScope(unittest.TestCase):
    def test_three_actual_short_titles_and_exact_urls(self):
        for title,num,kind,agency,url in SAMPLES:
            with self.subTest(num=num):
                self.assertEqual(resolve_document_agency(title,num,kind,LABEL,evidence=evidence(num,url)),
                                 (agency,"catalogue_title_slug"))
                self.assertEqual(catalogue_local_issuer(title,num,kind,evidence(num,url)),agency)

    def test_no_cross_province_identity_or_incidental_place(self):
        title,num,kind,agency,url=SAMPLES[2]
        other=title.replace("Cao Bằng","Lâm Đồng")
        other_url=url.replace("cao-bang","lam-dong").replace("462401","462499")
        a=resolve_document_agency(title,num,kind,LABEL,evidence=evidence(num,url))[0]
        b=resolve_document_agency(other,num,kind,LABEL,evidence=evidence(num,other_url))[0]
        self.assertNotEqual(document_identity(num,title,a,url),document_identity(num,other,b,other_url))
        self.assertEqual(resolve_document_agency(other,num,kind,LABEL,evidence=evidence(num,url))[0],LABEL)
        for subject in ("Quyết định 87/2026/QĐ-UBND bãi bỏ một số quyết định của UBND tỉnh Cao Bằng",
                        "Quyết định 87/2026/QĐ-UBND sửa đổi Quyết định 22/2026/QĐ-UBND Cao Bằng",
                        "Tin mới về "+title, "Dự thảo "+title):
            self.assertEqual(catalogue_local_issuer(subject,num,kind,evidence(num,url)),"")
            self.assertEqual(resolve_document_agency(subject,num,kind,LABEL,evidence=evidence(num,url))[0],LABEL)

    def test_reject_route_wrong_number_unproven_and_conflicts(self):
        title,num,kind,agency,url=SAMPLES[2]
        for ref in [url.replace("luatvietnam.vn","other.example"),url.replace("-d2.html","-article.html"),
                    url.replace("https://","http://"),url+"?x=1",
                    url.replace("87-2026","88-2026"),url.replace("cao-bang","lam-dong"),
                    url.replace("luatvietnam.vn","user@luatvietnam.vn")]:
            self.assertEqual(catalogue_local_issuer(title,num,kind,evidence(num,ref)),"")
        for extra in [{"doc_number":"88/2026/QĐ-UBND"},{"catalog_number_evidence":False},{"detail_identity_conflict":True}]:
            row={**evidence(num,url),**extra}
            self.assertEqual(catalogue_local_issuer(title,num,kind,row),"")
        for flag in ("header_evidence","structured_agency_evidence"):
            self.assertEqual(resolve_document_agency(title,num,kind,"UBND tỉnh Lâm Đồng",
                evidence=evidence(num,url,**{flag:True},structured_number_evidence=True))[0],"UBND tỉnh Lâm Đồng")
        self.assertEqual(resolve_document_agency(title,num,kind,"UBND tỉnh Lâm Đồng",evidence=evidence(num,url))[0],"UBND tỉnh Lâm Đồng")

    def test_scoped_public_social_housing_plan_retained_not_generic_notice(self):
        title,num,kind,agency,url=SAMPLES[0]
        today=datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).date().isoformat()
        row=evidence(num,url,issue_date=today)
        self.assertTrue(is_local_central_rollout(title,kind,num))
        actual=resolve_document_agency(title,num,kind,LABEL,evidence=row)[0]
        self.assertEqual(actual,agency)
        self.assertTrue(verified_local_policy_plan(title,kind,num,actual,row))
        self.assertTrue(classify_for_delivery(title,actual,kind,num,"Địa phương",issue_date=today,evidence=row)[0])
        self.assertFalse(verified_local_policy_plan(title,kind,num,actual,{**row,"issue_date":""}))
        self.assertFalse(verified_local_policy_plan(title,kind,num,actual,{**row,"catalog_number_evidence":False}))
        generic=title.replace("phát triển nhà ở xã hội","phổ biến nội dung")
        self.assertFalse(verified_local_policy_plan(generic,kind,num,actual,row))
        self.assertEqual(catalogue_local_issuer(generic,num,kind,row),"")

    def test_explicit_hcm_plan_issuer_applies_local_rollout_filter(self):
        # Exact actual new Sheet row on 29 Dec: the aggregator label had
        # allowed a local implementation plan to take the central lane.
        title=("Kế hoạch 736/KH-UBND của Ủy ban nhân dân Thành phố Hồ Chí Minh "
               "triển khai thực hiện Đề án phát triển cây xanh trên địa bàn Thành phố Hồ Chí Minh năm 2027")
        num="736/KH-UBND"
        url="https://luatvietnam.vn/xay-dung/ke-hoach-736-kh-ubnd-tp-ho-chi-minh-2026-phat-trien-cay-xanh-tren-dia-ban-462552-d2.html"
        today=datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).date().isoformat()
        row=evidence(num,url,issue_date=today)
        self.assertEqual(catalogue_local_issuer(title,num,"Kế hoạch",row),
                         "UBND thành phố Hồ Chí Minh")
        actual=resolve_document_agency(title,num,"Kế hoạch",LABEL,evidence=row)[0]
        self.assertEqual(actual,"UBND thành phố Hồ Chí Minh")
        self.assertFalse(verified_local_policy_plan(title,"Kế hoạch",num,actual,row))
        self.assertEqual(classify_for_delivery(title,actual,"Kế hoạch",num,"Văn Bản TW",issue_date=today,evidence=row),(False,96))
        for bad in (title.replace("của Ủy ban nhân dân Thành phố Hồ Chí Minh ",""),
                    title.replace("của Ủy ban nhân dân Thành phố Hồ Chí Minh","của Ủy ban nhân dân tỉnh Cao Bằng"),
                    "Tin về "+title, "Dự thảo "+title):
            self.assertEqual(catalogue_local_issuer(bad,num,"Kế hoạch",row),"")
        for bad in ({"link":url.replace("tp-ho-chi-minh","cao-bang")},
                    {"catalog_number_evidence":False},{"detail_identity_conflict":True}):
            self.assertEqual(catalogue_local_issuer(title,num,"Kế hoạch",{**row,**bad}),"")

    def test_government_catalogue_2588_without_number_in_subject(self):
        title="Ban hành Kế hoạch triển khai thi hành Luật sửa đổi, bổ sung một số điều của Luật Điện lực"
        num="2588/QĐ-TTG"
        row={"doc_number":num,"issue_date":"2026-12-24","structured_issue_date_evidence":True,
             "structured_number_evidence":True,"link":"https://chinhphu.vn/?pageid=27160&docid=220877"}
        self.assertEqual(resolve_document_agency(title,num,"Quyết định","","Hệ thống Văn bản Chính phủ",row),
                         ("Thủ tướng Chính phủ","document_number"))
        for bad in [{"link":"https://chinhphu.vn/news/220877"},{"link":"https://chinhphu.vn/?pageid=27160&docid=1&docid=2"},
                    {"link":"https://example.vn/?pageid=27160&docid=220877"},{"structured_number_evidence":False},
                    {"structured_issue_date_evidence":False},{"issue_date":""},{"doc_number":"2589/QĐ-TTG"},
                    {"detail_identity_conflict":True}]:
            self.assertEqual(resolve_document_agency(title,num,"Quyết định","","Nguồn",{**row,**bad})[0],"Nguồn")

    def test_corrected_province_keeps_relevant_transport_and_own_normative_repeal(self):
        today=datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).date().isoformat()
        title,num,kind,agency,url=SAMPLES[1]
        self.assertTrue(classify_for_delivery(title,agency,kind,num,"Địa phương",issue_date=today,evidence=evidence(num,url,issue_date=today))[0])
        title,num,kind,agency,url=SAMPLES[2]
        # Keep the test year aligned with the scanner's live 60-day window.
        year=today[:4]
        title=title.replace("2026",year)
        num=num.replace("2026",year)
        url=url.replace("87-2026","87-"+year)
        row=evidence(num,url,issue_date=today)
        self.assertEqual(classify_for_delivery(title,agency,kind,num,"Địa phương",issue_date=today,evidence=row),(True,40))
        self.assertEqual(classify_for_delivery(title,agency,kind,num,"Địa phương",issue_date=today,evidence={**row,"catalog_number_evidence":False}),(False,97))
        self.assertEqual(classify_for_delivery(title,agency,kind,num,"Địa phương",issue_date=today,evidence={**row,"issue_date":"2020-01-01"}),(False,97))
