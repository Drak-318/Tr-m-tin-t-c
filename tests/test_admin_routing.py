import unittest
from scanner.admin_routing import source_route, assign_sources
from scanner.normalizer import is_draft_feedback_report, is_local_central_rollout, classify_and_score
from scanner.collectors import is_original_central_document_result
from scanner.persistent_memory import RunSeenIndex

class AdministrativeRoutingTests(unittest.TestCase):
    def test_ministries_and_special_authorities(self):
        self.assertEqual(source_route({"name":"Bộ Y tế","url":"https://moh.gov.vn/"}),"Bộ và cơ quan ngang bộ")
        self.assertEqual(source_route({"name":"Bộ Giáo dục","url":"https://moet.gov.vn/"}),"Bộ và cơ quan ngang bộ")
        self.assertIn("Ngân hàng Nhà nước",source_route({"name":"Ngân hàng Nhà nước","url":"https://sbv.gov.vn/"}))
        self.assertIn("Tư pháp/",source_route({"name":"Tòa án","url":"https://toaan.gov.vn/"}))
        self.assertIn("Cơ quan Đảng/",source_route({"name":"Đảng bộ tỉnh Quảng Ngãi","url":"https://quangngai.dcs.vn/"}))

    def test_province_and_commune_are_independent_of_old_group(self):
        self.assertEqual(source_route({"name":"Sở Y tế Lâm Đồng","url":"https://syt.lamdong.gov.vn/"}),"Địa phương/Lâm Đồng/Cơ quan chuyên môn")
        self.assertEqual(source_route({"name":"Xã Xuân Hồng","url":"https://xuanhong.ninhbinh.gov.vn/","group":"Văn Bản TW"}),"Địa phương/Ninh Bình/Cấp xã")
        self.assertEqual(source_route({"name":"HĐND Bắc Ninh","url":"https://hdnd.bacninh.gov.vn/"}),"Địa phương/Bắc Ninh/HĐND")

    def test_dispatch_retains_each_source(self):
        sources=[{"name":"Bộ Y tế","url":"https://moh.gov.vn/"+str(i)} for i in range(4)]
        sources.append({"name":"Xã Xuân Hồng","url":"https://xuanhong.ninhbinh.gov.vn/"})
        result=list(assign_sources(sources))
        self.assertCountEqual([x["url"] for x in result],[x["url"] for x in sources])
        self.assertEqual(result[1]["owner_group"],"Địa phương/Ninh Bình/Cấp xã")

    def test_feedback_reports_are_not_drafts_to_publish(self):
        title="Bản tổng hợp ý kiến, tiếp thu, giải trình ý kiến góp ý dự thảo Thông tư"
        self.assertTrue(is_draft_feedback_report(title))
        self.assertFalse(is_draft_feedback_report("Dự thảo Thông tư quy định chế độ báo cáo"))
        self.assertFalse(classify_and_score(title,"Bộ Xây dựng","Dự thảo","","Văn Bản TW")[0])

    def test_local_rollout_and_original_are_different(self):
        title="V/v triển khai thực hiện Thông tư số 80/2026/TT-BXD"
        self.assertTrue(is_local_central_rollout(title,"Thông tư","80/2026/TT-BXD"))
        self.assertFalse(is_original_central_document_result(title,"https://example.gov.vn/a","80/2026/TT-BXD"))
        self.assertFalse(is_original_central_document_result("Thông tư 81/2026/TT-BXD sửa đổi Thông tư 80/2026/TT-BXD","https://example.gov.vn/b","80/2026/TT-BXD"))
        self.assertTrue(is_original_central_document_result("Thông tư 80/2026/TT-BXD quy định chế độ báo cáo","https://example.gov.vn/c","80/2026/TT-BXD"))
        state={"documents":{"legacy":{"agency":"Xã Xuân Hồng","title":title,"doc_number":"80/2026/TT-BXD"}},"urls":{"https://xuanhong.ninhbinh.gov.vn/a":"legacy"}}
        index=RunSeenIndex(state)
        self.assertFalse(index.contains("legacy","https://moc.gov.vn/a"))
        self.assertTrue(index.contains("other","https://xuanhong.ninhbinh.gov.vn/a"))
        self.assertIn("legacy",state["documents"])

if __name__=="__main__":
    unittest.main()
