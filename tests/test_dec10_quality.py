import unittest
from scanner.normalizer import is_personal_or_one_off_document, classify_and_score, resolve_document_agency
from scanner.subject_dedup import SubjectIndex

class QualityTests(unittest.TestCase):
    def test_screenshot_examples(self):
        for title,kind in [
            ("THÔNG BÁO KẾT QUẢ ĐĂNG KÝ ĐẤT ĐAI**","Thông báo"),
            ("Quyết định cho Công ty TNHH Đầu tư Phước Bình thuê đất để thực hiện dự án","Quyết định"),
            ("Thông báo về việc cho thuê nhà đối với 02 cơ sở nhà, đất là trụ sở Hải quan","Thông báo"),
            ("V/v bổ nhiệm lại ông Chung Khánh Bằng, Phó Hiệu trưởng","Nghị quyết"),
        ]:
            with self.subTest(title=title):
                self.assertTrue(is_personal_or_one_off_document(title,kind))
    def test_general_policy_preserved(self):
        for title in ["Quy định trình tự đăng ký đất đai", "Quy định tiêu chí cho thuê đất đối với doanh nghiệp", "Quy định giá dịch vụ khám bệnh chữa bệnh"]:
            self.assertTrue(classify_and_score(title,"UBND tỉnh Đồng Nai","Quyết định","12/2026/QĐ-UBND","Địa phương")[0])
    def test_explicit_issuer(self):
        title="Quyết định 12/2026/QĐ-UBND của Ủy ban nhân dân tỉnh Đồng Nai quy định về học phí"
        self.assertEqual(resolve_document_agency(title,"12/2026/QĐ-UBND","Quyết định","","LuatVietnam")[0],"UBND tỉnh Đồng Nai")
    def test_same_year_number_title_and_issuer(self):
        a=dict(title="Quyết định 12/2026/QĐ-UBND quy định về mức thu học phí đối với cơ sở giáo dục công lập",doc_type="Quyết định",doc_number="12/2026/QĐ-UBND",agency="UBND tỉnh Đồng Nai",link="https://a.gov.vn/a")
        b=dict(a,agency="Ủy ban nhân dân tỉnh Đồng Nai",link="https://b.gov.vn/b")
        self.assertEqual(SubjectIndex([a]).match(b)["status"],"confirmed")
        self.assertIsNone(SubjectIndex([a]).match(dict(b,agency="UBND tỉnh Lâm Đồng")))
        self.assertIsNone(SubjectIndex([a]).match(dict(b,doc_number="13/2026/QĐ-UBND")))
