import unittest
from scanner.subject_dedup import SubjectIndex, subject_text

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
