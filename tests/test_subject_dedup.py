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
