import unittest
from datetime import datetime
from zoneinfo import ZoneInfo

from scanner.normalizer import resolve_document_agency, classify_for_delivery, scoped_department_issuer

CASES=(
    ("Quyết định 2825/QĐ-SXD của Sở Xây dựng thành phố Hải Phòng về việc công bố đơn giá nhân công xây dựng trên địa bàn thành phố Hải Phòng",
     "2825/QĐ-SXD","Quyết định","Sở Xây dựng thành phố Hải Phòng","LuatVietnam - Văn bản mới",
     "https://luatvietnam.vn/xay-dung/quyet-dinh-2825-qd-sxd-hai-phong-2026-cong-bo-don-gia-nhan-cong-xay-dung-462575-d2.html"),
    ("Công văn số 8808/SYT-NVD ngày 29/12/2026 của Sở Y tế tỉnh Hưng Yên về việc đình chỉ lưu hành và thu hồi sản phẩm mỹ phẩm",
     "8808/SYT-NVD","Công văn","Sở Y tế tỉnh Hưng Yên","Thanh Khê - Chính sách pháp luật về trợ giúp pháp lý",
     "https://thankhe.hungyen.gov.vn/cong-van-so-8808syt-nvd-ngay-29122026-cua-so-y-te-tinh-hung-yen-ve-viec-dinh-chi-luu-hanh-va-thu-hoi-c21404.html"),
)

class DepartmentIssuerScope(unittest.TestCase):
    def test_actual_sheet_titles_and_public_routes(self):
        today=datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).date().isoformat()
        for title,num,kind,agency,label,url in CASES:
            with self.subTest(number=num):
                row={"link":url,"doc_number":num,"catalog_number_evidence":True}
                self.assertEqual(resolve_document_agency(title,num,kind,label,evidence=row),
                                 (agency,"explicit_title_issuer"))
                self.assertTrue(classify_for_delivery(title,agency,kind,num,"Văn Bản TW",issue_date=today,evidence=row)[0])
                for flag in ("header_evidence","structured_agency_evidence"):
                    self.assertEqual(resolve_document_agency(title,num,kind,"Cơ quan đã xác minh",
                        evidence={**row,flag:True,"structured_number_evidence":True})[0],"Cơ quan đã xác minh")
                for extra in ({"detail_identity_conflict":True},{"doc_number":"1/QĐ-SXD"},
                              {"link":url+"?ref=1"},{"link":url.replace("https://","http://")},
                              {"link":url.replace("https://","https://user@")},
                              {"link":url.replace("luatvietnam.vn","example.org").replace("thankhe.hungyen.gov.vn","example.org")}):
                    self.assertFalse(scoped_department_issuer(title,num,kind,{**row,**extra}))
                for altered in ("Tin về "+title,"Dự thảo "+title,title.replace("của Sở","liên quan Sở")):
                    self.assertFalse(scoped_department_issuer(altered,num,kind,row))
        title,num,kind,agency,label,url=CASES[0]
        row={"link":url,"doc_number":num,"catalog_number_evidence":True}
        self.assertFalse(scoped_department_issuer(title,num,kind,{**row,"catalog_number_evidence":False}))
        self.assertFalse(scoped_department_issuer(title,num,kind,{**row,"link":url.replace("hai-phong","ha-noi")}))
        self.assertFalse(scoped_department_issuer(title,num,kind,{**row,"issue_date":"2025-12-29"}))
        title,num,kind,agency,label,url=CASES[1]
        row={"link":url,"doc_number":num}
        self.assertFalse(scoped_department_issuer(title,num,kind,{**row,"link":url.replace("29122026","28122026")}))
        self.assertFalse(scoped_department_issuer(title.replace("Hưng Yên","Hải Phòng"),num,kind,row))
        self.assertFalse(scoped_department_issuer(title,num,kind,{**row,"link":url.replace("8808","8809")}))
