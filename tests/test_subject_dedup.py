import unittest
from scanner.subject_dedup import SubjectIndex, subject_text, proven_detail_parent_matches

class SubjectDedupTests(unittest.TestCase):
    def setUp(self):
        self.row={"doc_number":"99/2026/TT-BGDĐT","doc_type":"Thông tư","agency":"Bộ Giáo dục và Đào tạo","title":"Thông tư 99/2026/TT-BGDĐT quy định chế độ làm việc đối với giáo viên tại cơ sở giáo dục phổ thông","document_date":"2026-11-30","date_basis":"issue_date","link":"https://example.gov.vn/a"}
        self.index=SubjectIndex([self.row])
    def candidate(self,**changes):
        return {**self.row,"link":"https://example.gov.vn/b",**changes}
    def test_own_number_alias_and_formatting_confirm(self):
        row=self.candidate(doc_number="99/2026/TT-BGDDT",title="Thông tư 99/2026/TT-BGDDT: Quy định chế độ làm việc đối với giáo viên tại cơ sở giáo dục phổ thông")
        self.assertEqual(self.index.match(row)["status"],"confirmed")
    def test_missing_number_is_suspected_not_deleted(self):
        row=self.candidate(doc_number="",title="Quy định chế độ làm việc đối với giáo viên tại cơ sở giáo dục phổ thông")
        self.assertEqual(self.index.match(row)["status"],"suspected")
    def test_other_number_or_issuer_is_not_duplicate(self):
        self.assertIsNone(self.index.match(self.candidate(doc_number="100/2026/TT-BGDĐT")))
        self.assertIsNone(self.index.match(self.candidate(agency="Bộ Nội vụ")))
    def test_other_issue_date_or_draft_not_duplicate(self):
        self.assertIsNone(self.index.match(self.candidate(document_date="2026-11-29")))
        self.assertIsNone(self.index.match(self.candidate(doc_type="Dự thảo")))
    def test_posted_only_date_is_not_confirmation(self):
        self.assertEqual(self.index.match(self.candidate(date_basis="source_posted_date"))["status"],"suspected")
    def test_different_provinces_not_matched(self):
        a={**self.row,"doc_number":"","doc_type":"Quyết định","agency":"UBND tỉnh Đồng Nai","title":"Quy định chế độ làm việc đối với giáo viên tại cơ sở giáo dục phổ thông"}
        b={**a,"link":"https://example.gov.vn/b","agency":"UBND tỉnh Lâm Đồng"}
        self.assertIsNone(SubjectIndex([a]).match(b))
    def test_editorial_and_short_generic_title_are_not_anchors(self):
        self.assertIsNone(SubjectIndex([self.candidate(link="https://thuvienphapluat.vn/chinh-sach-phap-luat-moi/vn/123")]).match(self.row))
        self.assertIsNone(SubjectIndex([self.candidate(title="Thông báo")]).match(self.row))


class DetailWrapperTests(unittest.TestCase):
    def setUp(self):
        self.url="https://vpubnd.daklak.gov.vn/Documents/Detail/13096"
        self.pdf="https://vpubnd.daklak.gov.vn/CMS/Content/VanBan/2026/12.2026/4084_QĐ_UBND.pdf"
        self.subject="Về việc giao nhiệm vụ hỗ trợ miễn phí đào tạo về quản trị (bao gồm quản trị kế toán, thuế, nhân sự) cho hộ kinh doanh, cá nhân kinh doanh trên địa bàn tỉnh Đắk Lắk năm 2026"
        self.parent={"link":self.url,"source_url":self.url,"doc_type":"Quyết định","doc_number":"","agency":"Văn phòng UBND tỉnh Đắk Lắk","title":"Quyết định "+self.subject,"date_basis":"source_posted_date"}
        self.child={"link":self.pdf,"source_url":self.pdf,"attachment_url":self.pdf,"attachment_kind":"pdf",
                    "discovery_article_url":self.url,"doc_type":"Quyết định","doc_number":"4084/QĐ-UBND",
                    "agency":"ỦY BAN NHÂN DÂN TỈNH ĐẮK LẮK","title":self.subject+" ỦY BAN NHÂN DÂN TỈNH ĐẮK LẮK",
                    "date_source":"document_first_page","date_basis":"issue_date_attachment","document_date":"2026-12-24"}

    def test_verified_child_preferred_regardless_of_batch_order(self):
        self.assertEqual(set(proven_detail_parent_matches([self.parent,self.child])),{0})
        self.assertEqual(set(proven_detail_parent_matches([self.child,self.parent])),{1})
        self.assertEqual(set(proven_detail_parent_matches([self.parent],[self.child])),{0})
        self.assertEqual(proven_detail_parent_matches([self.child],[self.parent]),{})

    def test_no_suppression_without_exact_page_file_and_header(self):
        for changes in ({"discovery_article_url":self.url+"1"},{"date_source":"catalogue"},
                        {"attachment_url":"https://other.gov.vn/CMS/Content/VanBan/a.pdf"},
                        {"document_date":""},{"date_basis":"source_posted_date"},
                        {"agency":"UBND tỉnh Đồng Nai"}):
            with self.subTest(changes=changes):
                self.assertEqual(proven_detail_parent_matches([self.parent,{**self.child,**changes}]),{})

    def test_numbered_or_different_parent_not_suppressed(self):
        for changes in ({"doc_number":"4085/QĐ-UBND"},{"structured_number_evidence":True},
                        {"title":self.parent["title"]+" bổ sung chính sách"},
                        {"date_basis":"issue_date","document_date":"2026-12-23"},
                        {"agency":"Văn phòng UBND tỉnh khác"},{"link":self.url+"1"}):
            with self.subTest(changes=changes):
                self.assertEqual(proven_detail_parent_matches([{**self.parent,**changes},self.child]),{})

    def test_multiple_originals_ambiguous(self):
        other={**self.child,"attachment_url":self.pdf.replace("4084","4085"),"doc_number":"4085/QĐ-UBND"}
        self.assertEqual(proven_detail_parent_matches([self.parent,self.child,other]),{})
        self.assertEqual(set(proven_detail_parent_matches([self.parent,self.child],[self.child])),{0})


class DongNaiOfficialWrapperTests(unittest.TestCase):
    def setUp(self):
        self.url="https://dongnai.gov.vn/vi/news/Tin-chi-dao-dieu-hanh/quyet-dinh-ve-viec-cong-bo-thu-tuc-hanh-chinh-moi-ban-hanh-thu-tuc-hanh-chinh-duoc-bai-bo-linh-vuc-giao-duc-va-dao-tao-thuoc-he-thong-giao-duc-quoc-dan-thuoc-pham-vi-chuc-nang-quan-ly-cua-nganh-giao-duc-va-dao-tao-thanh-pho-dong-nai-65524.html"
        self.pdf="https://dongnai.gov.vn/uploads/binhphuoc/news/2026_12/trinh_ky_cong_bo_tthc_theo_q_3642_bgdt.pdf"
        self.subject="Về việc công bố thủ tục hành chính mới ban hành; thủ tục hành chính được bãi bỏ lĩnh vực giáo dục và đào tạo thuộc hệ thống giáo dục quốc dân thuộc phạm vi, chức năng quản lý của ngành Giáo dục và Đào tạo thành phố Đồng Nai"
        self.parent={"link":self.url,"source_url":self.url,"doc_type":"Quyết định","doc_number":"",
            "agency":"UBND tỉnh Đồng Nai - Chỉ đạo điều hành","title":"Quyết định "+self.subject,
            "document_date":"2026-12-27","date_basis":"source_posted_date"}
        self.child={"link":self.pdf,"source_url":self.pdf,"attachment_url":self.pdf,"attachment_kind":"pdf",
            "discovery_article_url":self.url,"doc_type":"Quyết định","doc_number":"5037/QĐ-UBND",
            "agency":"ỦY BAN NHÂN DÂN THÀNH PHỐ ĐỒNG NAI",
            "title":self.subject+" CHỦ TỊCH ỦY BAN NHÂN DÂN THÀNH PHỐ ĐỒNG NAI",
            "date_source":"document_first_page","date_basis":"issue_date","document_date":"2026-12-26"}

    def test_actual_verified_pdf_preferred_over_posting_date_wrapper(self):
        result=proven_detail_parent_matches([self.parent],[self.child])
        self.assertEqual(result,{0:{"matched_url":self.pdf,"matched_number":"5037/QĐ-UBND",
                                    "status":"verified_detail_wrapper"}})
        self.assertEqual(set(proven_detail_parent_matches([self.child,self.parent])),{1})
        self.assertEqual(proven_detail_parent_matches([self.child],[self.parent]),{})
        self.assertEqual(set(proven_detail_parent_matches([self.parent,self.child],[self.child])),{0})

    def test_different_parent_and_wrong_source_or_number_left_untouched(self):
        for changes in ({"doc_number":"5038/QĐ-UBND"},{"structured_number_evidence":True},
                        {"catalog_number_evidence":True},{"agency":"UBND tỉnh Đồng Nai"},
                        {"title":self.parent["title"]+" bổ sung quy định khác"},
                        {"date_basis":"issue_date","document_date":"2026-12-25"},
                        {"link":self.url+"?id=1"},
                        {"source_url":self.url.replace("65524","65525")}):
            with self.subTest(changes=changes):
                self.assertEqual(proven_detail_parent_matches([{**self.parent,**changes}],[self.child]),{})

    def test_unverified_or_off_route_child_not_a_duplicate_anchor(self):
        for changes in ({"discovery_article_url":self.url.replace("65524","65525")},
                        {"date_source":"catalogue"},{"date_basis":"source_posted_date"},
                        {"doc_number":"3642/QĐ-BGDĐT"},{"agency":"Bộ Giáo dục và Đào tạo"},
                        {"attachment_url":self.pdf.replace("dongnai.gov.vn","other.gov.vn")},
                        {"attachment_url":self.pdf+"?id=2"},{"link":self.url}):
            with self.subTest(changes=changes):
                self.assertEqual(proven_detail_parent_matches([self.parent],[{**self.child,**changes}]),{})

    def test_multiple_verified_originals_or_conflicting_same_pdf_never_hide_parent(self):
        another="https://other.gov.vn/original.pdf"
        other={**self.child,"attachment_url":another,"link":another,"doc_number":"5038/QĐ-UBND"}
        self.assertEqual(proven_detail_parent_matches([self.parent],[self.child,other]),{})
        self.assertEqual(proven_detail_parent_matches([self.parent],[self.child,{**self.child,"doc_number":"5038/QĐ-UBND"}]),{})
