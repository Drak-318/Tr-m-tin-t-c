import unittest
from scanner.collectors import parse_html_items

URL="https://ththanhxuantrung.hanoi.edu.vn/van-ban/vbplus/21721/0/0/0"
HTML="""<table><tr><th>Số ký hiệu · trích yếu · ngày đăng · cơ quan</th><th>Tệp đính kèm</th></tr>
<tr><td class="qi-vb-trich"><span class="qi-vb-so">18-HD/BTCTW</span>
<a class="qi-vb-ten" href="/van-ban/huong-dan/vbct/26654/176835">HƯỚNG DẪN nghiệp vụ công tác đảng viên</a>
<span class="qi-vb-ngay" title="Ngày đăng">28/12/2026</span></td>
<td class="qi-vb-tep"><a href="/file.pdf">Tải về</a></td></tr></table>"""


class SchoolTable(unittest.TestCase):
    def test_internal_monthly_school_plan_does_not_block_hosted_law(self):
        from scanner.school_law import internal_school_plan
        from scanner.normalizer import classify_for_delivery
        source="https://thcsnguyenhuetanphu.hcm.edu.vn/ke-hoach-bao-cao-nha-truong/ke-hoach-cong-tac-thang-122026-nam-hoc-2026-2027/vbct/104518/779780"
        title="Kế hoạch công tác tháng 12/2026 - Năm học: 2026-2027"
        number="686/KH-NH"
        ev={"source_url":source}
        self.assertTrue(internal_school_plan(title,number,"Kế hoạch",ev))
        self.assertEqual(classify_for_delivery(title,"THCS Nguyễn Huệ - Văn bản","Kế hoạch",number,"Địa phương",evidence=ev),(False,98))
        self.assertTrue(internal_school_plan(title.replace("12/2026","01, 02/2027"),number,"Kế hoạch",{"discovery_article_url":source}))
        self.assertFalse(internal_school_plan(title,number,"Kế hoạch",{"source_url":source.replace("thcsnguyenhuetanphu.hcm.edu.vn","example.edu.vn")}))
        self.assertFalse(internal_school_plan(title,"351/KH-UBND","Kế hoạch",ev))
        self.assertFalse(internal_school_plan("Thông tư 123/2026/TT-BGDĐT quy định về tuyển sinh","123/2026/TT-BGDĐT","Thông tư",ev))

    def test_school_own_plan_category_not_title_specific(self):
        from scanner.school_law import internal_school_plan
        from scanner.normalizer import classify_for_delivery
        title="Kế hoạch tổ chức Hội thi thể dục thể thao cấp trường, năm học 2026-2027"
        source="https://thcsnguyenhuetanphu.hcm.edu.vn/ke-hoach-bao-cao-nha-truong/ke-hoach-to-chuc-hoi-thi-the-duc-the-thao-cap-truong-nam-hoc-2026-2027/vbct/104518/780175"
        ev={"discovery_article_url":source}
        self.assertTrue(internal_school_plan(title,"717/KH-NH","Kế hoạch",ev))
        self.assertEqual(classify_for_delivery(title,"THCS Nguyễn Huệ","Kế hoạch","717/KH-NH","Địa phương",evidence=ev),(False,98))
        for other in (source.replace("/104518/","/25233/"),source.replace("thcsnguyenhuetanphu.hcm.edu.vn","ththanhxuantrung.hanoi.edu.vn"),source.replace("/ke-hoach-bao-cao-nha-truong/","/van-ban/")):
            self.assertFalse(internal_school_plan(title,"717/KH-NH","Kế hoạch",{"source_url":other}))
        self.assertFalse(internal_school_plan(title,"717/KH-UBND","Kế hoạch",ev))

    def test_number_from_cell_not_a_citation(self):
        rows,_ = parse_html_items(HTML,URL,{})
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]["doc_number"],"18-HD/BTCTW")
        self.assertTrue(rows[0]["require_original_header"])
        self.assertIsNone(rows[0].get("issue_date"))
        self.assertIsNone(rows[0]["published_date"])
        self.assertEqual(rows[0]["source_published_date"],"2026-12-28")

    def test_foreign_link_cannot_inherit_structured_proof(self):
        rows,_ = parse_html_items(HTML.replace('href="/van-ban','href="https://other.edu.vn/van-ban'),URL,{})
        self.assertFalse(any(x.get("structured_number_evidence") for x in rows))

    def test_school_detail_own_slash_label_not_cited_circular(self):
        from bs4 import BeautifulSoup
        from scanner.collectors import extract_detail_identity, extract_detail_date
        html="""<h1>Triển khai thực hiện Thông tư số 81/2026/TT-BGDĐT ban hành Điều lệ Ban đại diện cha mẹ học sinh</h1>
        <dl><dt>Số / Ký hiệu</dt><dd>6012/SGDĐT-KTCN</dd>
        <dt>Ngày ban hành</dt><dd>23/10/2026</dd>
        <dt>Ngày đăng</dt><dd>31/12/2026</dd></dl>"""
        self.assertEqual(extract_detail_identity(BeautifulSoup(html,"html.parser"))["number"],"6012/SGDĐT-KTCN")
        self.assertEqual(extract_detail_date(html)["date"],"2026-10-23")
        conflicting=html.replace("</dl>","<dt>Số hiệu</dt><dd>81/2026/TT-BGDĐT</dd></dl>")
        self.assertTrue(extract_detail_identity(BeautifulSoup(conflicting,"html.parser"))["conflict"])
        self.assertFalse(extract_detail_identity(BeautifulSoup("<p>Thông tư số 81/2026/TT-BGDĐT</p>","html.parser"))["number"])
