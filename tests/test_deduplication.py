import unittest
from scanner.deduplication import document_identity


class DeduplicationIdentityTests(unittest.TestCase):
    def test_audited_party_duplicate_urls_only(self):
        from scanner.deduplication import document_url_key
        from scanner.persistent_memory import RunSeenIndex
        slug="chi-thi-so-22-ct-tw-ngay-22-12-2026-cua-bo-chinh-tri-ve-tang-cuong-vai-tro-lanh-dao-cua-dang-doi-voi-hoat-dong-giam-sat-.html"
        a="https://tulieuvankien.dangcongsan.vn/he-thong-van-ban/van-ban-cua-dang/"+slug
        b="https://dangcongsan.vn/van-ban-cua-dang/"+slug
        news="https://tulieuvankien.dangcongsan.vn/chu-chuong-chinh-sach-moi/chi-thi-cua-bo-chinh-tri-ve-tang-cuong-vai-tro-lanh-dao-cua-dang-doi-voi-hoat-dong-giam-sat-cua-quoc-hoi-hoi-dong-nhan-d.html"
        f="https://dangcongsan.vn/upload/2006988/20261225/cttw22_signed_45c6d_c8b39.pdf"
        index=RunSeenIndex({"urls":{a+"?categoryId=102000092":True}})
        for url in (a,b,news,f):
            self.assertEqual(document_url_key(url),a)
            self.assertTrue(index.contains("",url))
        self.assertFalse(index.contains("",b.replace("2026","2023")))
        self.assertFalse(index.contains("",b+"?version=2"))
        self.assertFalse(index.contains("",f.replace("c8b39","other")))


    def test_audited_party_notification_alias_preserves_unseen_pdf_and_other_queries(self):
        from scanner.deduplication import document_url_key
        from scanner.persistent_memory import RunSeenIndex
        a="https://tulieuvankien.dangcongsan.vn/he-thong-van-ban/van-ban-cua-dang/thong-bao-ket-luan-so-10-tb-cqttbcd-ngay-26-12-2026-cua-ban-chi-dao-chuyen-doi-so-trong-cac-co-quan-dang-tai-hoi-nghi-to.html"
        news="https://tulieuvankien.dangcongsan.vn/chu-chuong-chinh-sach-moi/thong-bao-ket-luan-cua-ban-chi-dao-chuyen-doi-so-trong-cac-co-quan-dang-tai-hoi-nghi-tong-ket-cong-tac-nam-2026-va-trien.html"
        original="https://tulieuvankien.dangcongsan.vn/upload/3000006/20261229/A80-BCD57_CQTT2025-TB-0010-2026_dadongdau_9c03b.pdf"
        index=RunSeenIndex({"urls":{a+"?categoryId=102000092":True}})
        for url in (a,a+"?categoryId=102000091",news):
            self.assertEqual(document_url_key(url),a)
            self.assertTrue(index.contains("",url))
        for url in (a+"?categoryId=999",a+"?categoryId=102000092&revision=2",a.replace("2026","2025"),news+"?version=2",original):
            self.assertNotEqual(document_url_key(url),a)
            self.assertFalse(index.contains("",url))

    def test_party_menu_navigation_alias_retains_other_identifiers(self):
        from scanner.deduplication import document_url_key
        from scanner.persistent_memory import RunSeenIndex
        root="https://dangcongsan.vn/van-ban-cua-dang/"
        a=root+"huong-dan-so-27-hd-btgtw-ngay-24-12-2026-cua-ban-tuyen-giao-trung-uong-ky-niem-cac-ngay-le-lon-va-su-kien-lich-su-quan-t.html"
        menu="menuId=6825579653d58aefae04bfb5"
        b=a+"?"+menu
        category=a+"?categoryId=1902447"
        self.assertEqual(document_url_key(a),document_url_key(b))
        self.assertEqual(document_url_key(category),document_url_key(a+"?"+menu+"&categoryId=1902447"))
        self.assertEqual(document_url_key(category),document_url_key(a+"?categoryId=1902447&"+menu))
        index=RunSeenIndex({"urls":{b:"old"}})
        self.assertTrue(index.contains("",a))
        self.assertFalse(index.contains("",category))
        for other in (a+"?menuId=other",b+"&revision=2",b+"&"+menu,
                      a+"?categoryId=999&"+menu,a.replace("2026","2025"),
                      a.replace("dangcongsan.vn","other.gov.vn")+"?"+menu,
                      a.replace("/van-ban-cua-dang/","/tin-tuc/")+"?"+menu):
            self.assertNotEqual(document_url_key(other),document_url_key(a))
        self.assertNotEqual(document_url_key("https://dangcongsan.vn/van-ban-cua-dang?"+menu),
                            document_url_key("https://dangcongsan.vn/van-ban-cua-dang"))

    def test_thanh_hoa_document_detail_case_alias_only(self):
        from scanner.deduplication import document_url_key
        from scanner.persistent_memory import RunSeenIndex
        a="https://dbndthanhhoa.gov.vn/portal/home/van-ban/details.aspx?v=2292"
        b="https://dbndthanhhoa.gov.vn/portal/Home/van-ban/details.aspx?v=2292"
        self.assertEqual(document_url_key(a),b)
        self.assertEqual(document_url_key(b),b)
        self.assertTrue(RunSeenIndex({"urls":{a:"old"}}).contains("",b))
        for other in (b.replace("2292","2293"),b+"&year=2026",b.replace("dbndthanhhoa.gov.vn","other.gov.vn")):
            self.assertNotEqual(document_url_key(other),b)
        self.assertNotEqual(document_url_key("https://other.gov.vn/portal/Home/van-ban/details.aspx?v=2292"),document_url_key("https://other.gov.vn/portal/home/van-ban/details.aspx?v=2292"))

    def test_same_local_number_in_different_provinces_is_not_duplicate(self):
        dong_nai = document_identity("12/2026/QĐ-UBND", "Quyết định về học phí", "UBND tỉnh Đồng Nai", "https://dongnai.gov.vn/a")
        binh_duong = document_identity("12/2026/QĐ-UBND", "Quyết định về học phí", "UBND tỉnh Bình Dương", "https://binhduong.gov.vn/a")
        self.assertNotEqual(dong_nai, binh_duong)

    def test_same_number_same_issuer_and_locality_matches(self):
        first = document_identity("12/2026/QĐ-UBND", "Quyết định về học phí", "UBND tỉnh Đồng Nai", "https://dongnai.gov.vn/a")
        second = document_identity("12/2026/QĐ-UBND", "Quyết định về học phí", "UBND tỉnh Đồng Nai", "https://dongnai.gov.vn/b")
        self.assertEqual(first, second)

    def test_same_locality_and_number_but_different_authorities_do_not_match(self):
        provincial = document_identity(
            "12/2026/QĐ-UBND", "Quyết định về học phí",
            "UBND tỉnh Đồng Nai", "https://dongnai.gov.vn/a"
        )
        department = document_identity(
            "12/2026/QĐ-UBND", "Quyết định về học phí",
            "Sở Tư pháp tỉnh Đồng Nai", "https://stp.dongnai.gov.vn/a"
        )
        self.assertNotEqual(provincial, department)

    def test_ambiguous_locality_uses_source_host_as_safety_boundary(self):
        first = document_identity("12/2026/QĐ-UBND", "Quyết định", "UBND", "https://a.gov.vn/doc")
        second = document_identity("12/2026/QĐ-UBND", "Quyết định", "UBND", "https://b.gov.vn/doc")
        self.assertNotEqual(first, second)

    def test_ambiguous_aggregator_records_do_not_merge(self):
        a=document_identity("12/2026/QĐ-UBND","Quyết định A","LuatVietnam","https://luatvietnam.vn/a")
        b=document_identity("12/2026/QĐ-UBND","Quyết định B","LuatVietnam","https://luatvietnam.vn/b")
        self.assertNotEqual(a,b)

    def test_unknown_year_local_number_does_not_merge(self):
        a=document_identity("12/QĐ-UBND","Quyết định A","UBND tỉnh Lâm Đồng","https://lamdong.gov.vn/a")
        b=document_identity("12/QĐ-UBND","Quyết định B","UBND tỉnh Lâm Đồng","https://lamdong.gov.vn/b")
        self.assertNotEqual(a,b)

    def test_central_ministry_bca_is_not_misidentified_as_local_authority(self):
        first = document_identity(
            "12/2026/TT-BCA", "Thông tư quy định về quản lý",
            "Bộ Công an", "https://mps.gov.vn/van-ban/12"
        )
        second = document_identity(
            "12/2026/TT-BCA", "Thông tư quy định về quản lý",
            "Bộ Công an", "https://vanban.chinhphu.vn/van-ban/12"
        )
        self.assertEqual(first, second)
        self.assertIn("locality:|authority:", first)

    def test_local_department_code_is_still_treated_as_local(self):
        identity = document_identity(
            "123/2026/SYT-TCCB", "Công văn về chế độ viên chức",
            "Sở Y tế tỉnh Lâm Đồng", "https://syt.lamdong.gov.vn/van-ban/123"
        )
        self.assertIn("locality:lâm đồng", identity)
        self.assertIn("authority:sở y tế tỉnh lâm đồng", identity)

    def test_local_number_without_year_uses_verified_issue_year(self):
        a=document_identity("12/QĐ-UBND","Quyết định","UBND tỉnh Lâm Đồng","https://lamdong.gov.vn/a",issue_year="2026")
        b=document_identity("12/QĐ-UBND","Quyết định","UBND tỉnh Lâm Đồng","https://lamdong.gov.vn/b",issue_year="2025")
        self.assertNotEqual(a,b)
        self.assertIn("locality:lâm đồng",a)
        self.assertTrue(a.endswith("|year:2026"))

    def test_unidentified_number_falls_back_to_canonical_url(self):
        first = document_identity("Đang cập nhật", "Thông báo", "Cơ quan", "https://example.gov.vn/a?utm_source=x")
        second = document_identity("Đang cập nhật", "Thông báo", "Cơ quan", "https://example.gov.vn/a")
        self.assertEqual(first, second)


if __name__ == "__main__":
    unittest.main()

class SbvReturnLinks(unittest.TestCase):
    def test_return_page_does_not_define_draft(self):
        from scanner.normalizer import canonicalize_url
        from scanner.deduplication import document_url_key
        base="https://sbv.gov.vn/vi/w/du-thao-26/2013/ttnhnn"
        for key in (canonicalize_url,document_url_key):
            for page in range(2,7):
                self.assertEqual(key(base),key(base+"?redirect=%2Fvi%2Flist%3Fcur%3D"+str(page)))
            self.assertNotEqual(key(base),key(base+"?id=2"))
            self.assertNotEqual(key(base),key(base+"-2"))
            outside="https://example.org/vi/w/view"
            self.assertNotEqual(key(outside),key(outside+"?redirect=%2Fvi%2Flist"))
