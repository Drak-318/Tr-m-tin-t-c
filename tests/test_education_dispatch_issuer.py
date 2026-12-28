"""Catalogue and own-masthead evidence for provincial education dispatches."""
import unittest
from unittest.mock import patch
from scanner.normalizer import education_dispatch_catalogue_issuer,resolve_document_agency
from scanner.deduplication import document_identity
from scanner.persistent_memory import RunSeenIndex
from scanner.document_header import parse_header,cached_header_bytes,needs_exact_review_refresh,needs_header_subject_refresh

ROWS=(
 ("14084/SGDĐT-QLCL","Công văn 14084/SGDĐT-QLCL của Sở Giáo dục và Đào tạo Thành phố Hồ Chí Minh về phương án tổ chức và môn thi thứ ba của Kỳ thi tuyển sinh vào lớp 10 năm học 2027-2028",
 "https://luatvietnam.vn/giao-duc/cong-van-14084-sgddt-qlcl-tp-hcm-2026-to-chuc-va-mon-thi-thu-ba-ky-thi-tuyen-sinh-lop-10-462434-d2.html",
 "Sở Giáo dục và Đào tạo thành phố Hồ Chí Minh","2026-12-28",
 "https://cdn.thuvienphapluat.vn/uploads/tvpldatanew/phap-luat/dinhthimailinh/2026-12-28/mon-thi-thu-3-tphcm.pdf","4cac69edea13d91e129e6dd6de5ded5d03bcd684860b3b53e35dc8679e55dd99"),
 ("5073/SGDĐT-QLCL","Công văn 5073/SGDĐT-QLCL Hưng Yên thông báo môn thi thứ ba Kỳ thi tuyển sinh lớp 10",
 "https://luatvietnam.vn/giao-duc/cong-van-5073-sgddt-qlcl-hung-yen-thong-bao-mon-thi-thu-ba-ky-thi-tuyen-sinh-lop-10-462235-d2.html",
 "Sở Giáo dục và Đào tạo tỉnh Hưng Yên","2026-12-24",
 "https://cdn.thuvienphapluat.vn/uploads/tvpldatanew/phap-luat/tramydangtran/2026-12-24/CV-5073.pdf","f6030b1d5b0666d3399f115d44eec99a5ac2d44d6d3f6352916f0d15cd07d374"),
)
LABEL="LuatVietnam - Văn bản mới"
HCM_HEADER="""ỦY BAN NHÂN DÂN CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM
THÀNH PHỐ HỒ CHÍ MINH Độc lập - Tự do - Hạnh phúc
SỞ GIÁO DỤC VÀ ĐÀO TẠO
Số: 14084/SGDĐT-QLCL Thành phố Hồ Chí Minh, ngày 28 tháng 12 năm 2026
V/v phương án tổ chức và môn thi thứ ba của Kỳ thi tuyển sinh vào lớp 10 năm học 2027 - 2028
Kính gửi: Các trường trung học phổ thông"""
HY_HEADER="""UBND TỈNH HƯNG YÊN CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM
SỞ GIÁO DỤC VÀ ĐÀO TẠO Độc lập - Tự do - Hạnh phúc
Số: 5073/SGDĐT-QLCL Hưng Yên, ngày 24 tháng 12 năm 2026
V/v thông báo môn thi thứ ba trong Kỳ thi tuyển sinh vào lớp 10 THPT năm học 2027-2028
Kính gửi: Các trường trung học phổ thông"""

class EducationIssuerTests(unittest.TestCase):
    def test_two_catalogued_title_slug_shapes_and_negative_citations(self):
        for n,t,u,agency,date,_,_ in ROWS:
            ev={"doc_number":n,"link":u,"catalog_number_evidence":True,"issue_date":date}
            self.assertEqual(resolve_document_agency(t,n,"Công văn",LABEL,evidence=ev),(agency,"catalogue_title_slug"))
            for changed in ({"detail_identity_conflict":True},{"catalog_number_evidence":False},
                            {"link":u.replace("luatvietnam.vn","example.invalid")},{"link":u.replace("-d2.html","-article.html")},
                            {"doc_number":"1/SGDĐT-QLCL"}):
                self.assertEqual(education_dispatch_catalogue_issuer(t,n,"Công văn",{**ev,**changed}),"")
            self.assertEqual(education_dispatch_catalogue_issuer("Triển khai "+t,n,"Công văn",ev),"")
            self.assertEqual(education_dispatch_catalogue_issuer(t,n,"Công văn",{**ev,"link":u.replace("tp-hcm","hung-yen") if "tp-hcm" in u else u.replace("hung-yen","tp-hcm")}),"")
            self.assertEqual(resolve_document_agency(t,n,"Công văn","Sở Giáo dục và Đào tạo tỉnh Bắc Ninh",evidence={**ev,"header_evidence":True})[0],"Sở Giáo dục và Đào tạo tỉnh Bắc Ninh")

    def test_exact_received_alias_year_scope_preserves_old_key(self):
        for n,t,u,agency,day,original,_ in ROWS:
            old="url:"+u
            row={"doc_number":n,"doc_type":"Công văn","title":t,"agency":LABEL,"link":u,
                 "document_date":day,"date_basis":"issue_date","sheets_receipt":[n,LABEL,u]}
            state={"documents":{old:row},"urls":{u:old}}
            own=document_identity(n,t,agency,original,"2026")
            self.assertTrue(RunSeenIndex(state).contains(own,original))
            self.assertFalse(RunSeenIndex(state).contains(document_identity(n,t,agency,original,"2027"),original))
            self.assertFalse(RunSeenIndex(state).contains(document_identity(n,t,"Sở Giáo dục và Đào tạo tỉnh Bắc Ninh",original,"2026"),original))
            for override in ({"sheets_receipt":None},{"date_basis":"source_posted_date"},{"document_date":"2025-12-28"}):
                self.assertFalse(RunSeenIndex({"documents":{old:{**row,**override}}}).contains(own,original))
            self.assertEqual(list(state["documents"]),[old])
            self.assertEqual(row["agency"],LABEL)

    def test_printed_adjacent_masthead_not_cited_authority(self):
        for text,(n,t,u,agency,day,_,_) in zip((HCM_HEADER,HY_HEADER),ROWS):
            result=parse_header(text)
            self.assertEqual(result["doc_number"],n)
            self.assertEqual(result["agency"],agency)
            self.assertEqual(result["issue_date"],day)
            self.assertFalse(needs_header_subject_refresh(result))
            self.assertTrue(needs_header_subject_refresh({"doc_number":n,"header_evidence":True}))
        without=HY_HEADER.replace("SỞ GIÁO DỤC VÀ ĐÀO TẠO Độc lập","Độc lập").replace("V/v thông báo","V/v thông báo\nSỞ GIÁO DỤC VÀ ĐÀO TẠO")
        self.assertNotIn("agency",parse_header(without))
        conflict=HY_HEADER.replace("Số: 5073","UBND TỈNH BẮC NINH\nSỞ GIÁO DỤC VÀ ĐÀO TẠO\nSố: 5073")
        self.assertNotIn("agency",parse_header(conflict))

    def test_reviewed_scan_hash_and_refetch_scope(self):
        for n,t,u,agency,day,original,digest in ROWS:
            with patch("scanner.document_header.hashlib.sha256") as sha:
                sha.return_value.hexdigest.return_value=digest
                result=cached_header_bytes(b"%PDF-fixture","pdf",False)
            self.assertEqual((result["doc_number"],result["agency"],result["issue_date"],result["verification_method"]),(n,agency,day,"reviewed_scan_sha256"))
            self.assertTrue(needs_exact_review_refresh(original,{"doc_number":n},digest))
            self.assertFalse(needs_exact_review_refresh(original,result,digest))
            self.assertFalse(needs_exact_review_refresh(original,{"doc_number":n},"different-bytes"))
            self.assertFalse(needs_exact_review_refresh(original+"?other",{"doc_number":n},digest))

if __name__=="__main__":
    unittest.main()
