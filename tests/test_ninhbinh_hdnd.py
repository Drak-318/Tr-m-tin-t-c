import json
import unittest
from pathlib import Path
from scanner.collectors import parse_html_items
from scanner.ninhbinh_hdnd import verified_ninhbinh_header

URL="https://hdnd.ninhbinh.gov.vn/van-ban-tai-lieu/Ngh%E1%BB%8B%20quy%E1%BA%BFt%20k%E1%BB%B3%20h%E1%BB%8Dp%20th%E1%BB%A9%20b%E1%BA%A3y%20H%C4%90ND%20t%E1%BB%89nh"
CONFIG=json.loads((Path(__file__).resolve().parents[1]/"source_config.json").read_text(encoding="utf-8"))["sources"][URL]
TITLE="Nghị quyết số 47/2026/NQ-HĐND Quy định chế độ ưu đãi miễn tiền thuê đất đối với dự án sử dụng đất đầu tư hoạt động trong lĩnh vực xã hội hóa, mục tiêu phi lợi nhuận trên địa bàn tỉnh Ninh Bình"
FILE="https://file-hdnd.ninhbinh.gov.vn/cttpostdocument/1796885881861_nq_47.2026.pdf"
LIST='<table><thead><tr><th>Số ký hiệu</th><th>Ngày ban hành</th><th>Trích yếu</th><th>Tải về</th></tr></thead><tbody><tr><td>Nghị quyết số 47/2026/NQ-HĐND </td><td>3/12/2026</td><td><div><p>'+TITLE+'</p></div></td><td><a download="" href="'+FILE+'"><span aria-label="download"></span></a></td></tr></tbody></table>'
class NinhBinhHDNDTests(unittest.TestCase):
    def test_actual_public_table_is_discovery_only(self):
        rows,_=parse_html_items(LIST,URL,CONFIG)
        self.assertEqual(len(rows),1)
        row=rows[0]
        self.assertEqual(row["doc_number"],"47/2026/NQ-HĐND")
        self.assertEqual(row["issue_date"],"3/12/2026")
        self.assertEqual(row["link"],FILE)
        self.assertEqual(row["attachment_candidates"][0]["url"],FILE)
        self.assertFalse(row.get("pdf_url"))
        self.assertFalse(row.get("header_evidence"))
    def test_reject_unrelated_rows_and_wrong_file_host(self):
        for bad in (LIST.replace("file-hdnd.ninhbinh.gov.vn","other.gov.vn"),LIST.replace("Nghị quyết số 47/2026/NQ-HĐND </td>","Nghị quyết số 48/2026/NQ-HĐND </td>"),LIST.replace("3/12/2026","31/13/2026"),LIST.replace("Ngày ban hành","Ngày cập nhật"),LIST.replace(TITLE,"Dự thảo "+TITLE),LIST.replace("cttpostdocument/","private/"),LIST.replace(FILE,FILE+"?x=1")):
            self.assertEqual(parse_html_items(bad,URL,CONFIG)[0],[])
        self.assertEqual(parse_html_items(LIST,"https://example.gov.vn",CONFIG)[0],[])
    def test_exact_actual_header_required(self):
        row=parse_html_items(LIST,URL,CONFIG)[0][0]
        h={"doc_number":"47/2026/NQ-HĐND","issue_date":"2026-12-03","agency":"Hội đồng nhân dân tỉnh Ninh Bình","header_evidence":True}
        self.assertTrue(verified_ninhbinh_header(row,h,FILE))
        # Actual 47 PDF shows 04/12, while the catalogue states 03/12.
        self.assertTrue(verified_ninhbinh_header(row,{**h,"issue_date":"2026-12-04"},FILE))
        for bad in ({},{**h,"header_evidence":False},{**h,"doc_number":"48/2026/NQ-HĐND"},{**h,"issue_date":"2026-12-10"},{**h,"agency":"HĐND tỉnh Bắc Ninh"}):
            self.assertFalse(verified_ninhbinh_header(row,bad,FILE))
        self.assertFalse(verified_ninhbinh_header(row,h,FILE.replace("file-hdnd.ninhbinh.gov.vn","other.gov.vn")))

    def test_exact_existing_legacy_row_not_duplicated(self):
        from scanner.persistent_memory import RunSeenIndex
        from scanner.deduplication import document_identity
        link="https://ninhbinh.gov.vn/thong-tin-chi-dao-dieu-hanh/trien-khai-chinh-sach-moi-khuyen-khich-can-bo-cong-chuc-vien-chuc-tinh-ninh-binh-nang-cao-trinh--609543"
        ref="53/2026/NQ-HĐND"
        title="Triển khai chính sách mới khuyến khích cán bộ, công chức, viên chức tỉnh Ninh Bình nâng cao trình độ sau đại học"
        row={"title":title,"doc_number":ref,"link":link,"agency":"Cổng TTĐT Ninh Bình - Thông tin chỉ đạo điều hành"}
        state={"documents":{"url:"+link:row},"urls":{link:"url:"+link}}
        own=document_identity(ref,title,"HĐND tỉnh Ninh Bình",FILE)
        other=document_identity(ref,title,"HĐND tỉnh Bắc Ninh",FILE)
        self.assertTrue(RunSeenIndex(state).contains(own,FILE))
        self.assertFalse(RunSeenIndex(state).contains(other,FILE))
        self.assertFalse(RunSeenIndex({"documents":{"url:"+link:{**row,"title":"Unrelated"}}}).contains(own,FILE))
        self.assertEqual(list(state["documents"]),["url:"+link])
