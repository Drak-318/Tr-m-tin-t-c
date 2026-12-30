"""Actual false draft rows at 30 December 2026."""
import unittest
from scanner.normalizer import is_draft_feedback_report,is_legal_news_article,has_verified_original_attachment,classify_and_score
from scanner.fast_lane import prepare_fast_document
MOJ="https://moj.gov.vn/portal/tin-tuc/chi-tiet/huong-dan-luat-van-ban-quy-pham-phap-luat-phai-linh-hoat-ro-trach-nhiem-bao-am-chat-luong-tquv2wbbb7.html"
TITLE="V/v giao góp ý dự thảo Kế hoạch triển khai thực hiện Đề án “Phát triển du lịch y tế giai đoạn 2026 - 2030”"
class DraftEditorialBoundary(unittest.TestCase):
    def test_moj_news_not_document_or_draft_listing(self):
        self.assertTrue(is_legal_news_article(MOJ))
        self.assertFalse(is_legal_news_article("https://moj.gov.vn/portal/tin-tuc/chuyen-muc/van-ban-chinh-sach-moi.html"))
        self.assertFalse(is_legal_news_article("https://moj.gov.vn/portal/van-ban/chi-tiet/du-thao.html"))
        item={"link":MOJ,"title":"Hướng dẫn Luật Văn bản quy phạm pháp luật phải linh hoạt, rõ trách nhiệm, bảo đảm chất lượng","doc_type":"Dự thảo"}
        self.assertFalse(has_verified_original_attachment(item))
        self.assertIsNone(prepare_fast_document({"group":"Văn Bản TW","name":"Bộ Tư pháp"},item,{"items":{}}))
    def test_internal_assignment_not_draft(self):
        self.assertTrue(is_draft_feedback_report(TITLE))
        self.assertTrue(is_draft_feedback_report("Công văn 14025/UBND-VX1 "+TITLE))
        self.assertTrue(is_draft_feedback_report("Về việc giao góp ý dự thảo Nghị định quy định chi tiết"))
        self.assertEqual(classify_and_score(TITLE,"UBND tỉnh Hà Tĩnh","Dự thảo","","Địa phương",issue_date="2026-12-29"),(False,95))
    def test_real_drafts_and_public_invitation_preserved(self):
        for title in ("Dự thảo Kế hoạch triển khai thực hiện Đề án phát triển du lịch y tế",
                      "Lấy ý kiến góp ý dự thảo Nghị định quy định chi tiết một số điều",
                      "V/v đề nghị góp ý dự thảo Kế hoạch","V/v giao triển khai Kế hoạch","Góp ý dự thảo văn bản"):
            self.assertFalse(is_draft_feedback_report(title),title)
