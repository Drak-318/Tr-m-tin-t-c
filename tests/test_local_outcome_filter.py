import unittest
from scanner.normalizer import is_personal_or_one_off_document as exclude


class LocalOutcomes(unittest.TestCase):
    def test_outcomes_and_cited_meeting(self):
        for title in (
            "QĐ 298/QĐ-SLA Về việc chấm dứt hiệu lực của Quyết định khoanh tiền thuế nợ đối với Công ty A",
            "TB 3169/Tb-TCS1 Về việc người nộp thuế chuyển cơ quan thuế quản lý Công ty A",
            "Quyết định công nhận danh hiệu Lao động tiên tiến, năm học 2025 - 2026",
            "Họp về kết quả triển khai thực hiện chính sách theo Nghị quyết số 30/2025/NQ-HĐND",
            "Kế hoạch tổ chức sinh hoạt chuyên đề quý IV"):
            self.assertTrue(exclude(title),title)

    def test_keep_general_policy_and_procurement(self):
        for title in (
            "Quy định về chấm dứt hiệu lực của quyết định khoanh tiền thuế nợ đối với hộ kinh doanh",
            "QĐ 1622/QĐ-CT Điều chỉnh địa bàn quản lý của Thuế cơ sở 2 và Thuế cơ sở 5 tỉnh Sơn La",
            "Thông báo về việc điều chỉnh lệ phí thi IELTS",
            "Quyết định phê duyệt kết quả chỉ định gói thầu cung cấp dịch vụ",
            "Quyết định công nhận danh hiệu Lao động tiên tiến theo tiêu chí mới"):
            self.assertFalse(exclude(title),title)
