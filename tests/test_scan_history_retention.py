import json
import unittest

from scanner.collectors import extract_detail_date
from scanner.document_header import _normalize_ocr_header, parse_header
from scanner.persistent_memory import trim_scan_history
from scanner.state_merge import merge_scan_history


class ScanHistoryRetentionTests(unittest.TestCase):
    def test_merge_keeps_latest_hundred_reports(self):
        rows = [{"finished_at": f"{index:03d}"} for index in range(120)]
        self.assertEqual(merge_scan_history(rows[:85], rows[70:]), rows[-100:])

    def test_byte_budget_counts_multibyte_text_and_json_indentation(self):
        latest = {"title": "Chữ ký", "nested": ["thông tư"]}
        max_bytes = len((json.dumps([latest], ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
        rows = [{"title": "older"}, latest]
        self.assertEqual(trim_scan_history(rows, max_bytes=max_bytes), [latest])

    def test_catalogue_issue_date_label_with_explanatory_tooltip(self):
        html = """<table><tr>
          <td>Ngày ban hành: <span>Ngày văn bản được ký ban hành.</span></td>
          <td>30/11/2026</td><td>Ngày hết hiệu lực:</td><td>01/01/2027</td>
        </tr></table>"""
        result = extract_detail_date(html)
        self.assertEqual((result["date"], result["basis"]), ("2026-11-30", "issue_date_detail"))

    def test_public_scan_header_repairs_ocr_in_explicit_fields(self):
        text = ("CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM\n"
                "Độc lập - Tự do - Hạnh phúc\n"
                "$6106_ /2026/TT-BGDĐT Hà Nội, ngay30tháng I1 năm 2026\n"
                "- THÔNG TƯ\nQuy định đánh giá học viên\nCăn cứ Luật Giáo dục")
        result = parse_header(_normalize_ocr_header(text))
        self.assertEqual(result["doc_number"], "106/2026/TT-BGDĐT")
        self.assertEqual(result["issue_date"], "2026-11-30")
        self.assertEqual(result["title"], "Quy định đánh giá học viên")
