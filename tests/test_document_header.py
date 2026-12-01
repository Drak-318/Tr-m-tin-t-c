import unittest
from unittest.mock import patch
from bs4 import BeautifulSoup
from scanner.document_header import parse_header, extract_header_bytes
from scanner.collectors import linked_document_references

class DocumentHeaderTests(unittest.TestCase):
    def test_ministry_circular_uses_header_not_citation(self):
        text="""BỘ Y TẾ
CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM
Độc lập - Tự do - Hạnh phúc
Số: 59 /2026/TT-BYT
Hà Nội, ngày 30 tháng 11 năm 2026
THÔNG TƯ
Quy định về chế độ báo cáo và mẫu biểu báo cáo về an toàn thực phẩm
thuộc phạm vi quản lý của ngành y tế
Căn cứ Luật số 55/2010/QH12;
Điều 1."""
        r=parse_header(text)
        self.assertEqual(r["doc_number"],"59/2026/TT-BYT")
        self.assertEqual(r["issue_date"],"2026-11-30")
        self.assertEqual(r["agency"],"Bộ Y tế")
        self.assertEqual(r["doc_type"],"Thông tư")
        self.assertIn("an toàn thực phẩm",r["title"])

    def test_letter_without_type_heading(self):
        text="""BỘ NỘI VỤ
CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM
Số: 13451/BNV-CCVC
Hà Nội, ngày 20 tháng 11 năm 2026
V/v tạm dừng tuyển dụng, điều chuyển cán bộ, công chức
Kính gửi: Các bộ, cơ quan ngang bộ"""
        r=parse_header(text)
        self.assertEqual(r["doc_number"],"13451/BNV-CCVC")
        self.assertEqual(r["doc_type"],"Công văn")
        self.assertEqual(r["issue_date"],"2026-11-20")
        self.assertEqual(r["agency"],"Bộ Nội vụ")

    def test_ocr_spelling_variant_and_legal_citation(self):
        text="""CHÍNH PHỦ
CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM
Số: 123/2026/ND-CP
Hà Nội, ngày 29 tháng 11 năm 2026
NGHỊ ĐỊNH
Quy định về công tác văn thư
Căn cứ Luật số 30/2025/QH15"""
        r=parse_header(text)
        self.assertEqual(r["doc_number"],"123/2026/NĐ-CP")
        self.assertEqual(r["issue_date"],"2026-11-29")

    def test_reject_article_and_invalid_date(self):
        self.assertEqual(parse_header("Tin mới: Thông tư số 59/2026/TT-BYT ngày 30 tháng 11 năm 2026"),{})
        self.assertEqual(parse_header("CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM\nSố: 59/2026/TT-BYT\nngày 31 tháng 11 năm 2026"),{})

    def test_ocr_fallback_invoked_only_for_scan(self):
        text="BỘ Y TẾ\nCỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM\nSố: 59/2026/TT-BYT\nngày 30 tháng 11 năm 2026\nTHÔNG TƯ\nQuy định về báo cáo"
        with patch("scanner.document_header._ocr",return_value=text) as ocr:
            self.assertEqual(extract_header_bytes(b"scan","png")["doc_number"],"59/2026/TT-BYT")
            ocr.assert_called_once()
    def test_link_in_local_article(self):
        soup=BeautifulSoup('<p>Xem chi tiết <a href="https://vanban.chinhphu.vn/?pageid=27160&amp;docid=1">Nghị định số 424/2026/NĐ-CP tại đây</a>.</p><p><a href="https://invalid.example/a">Nghị định 425/2026/NĐ-CP</a></p>',"html.parser")
        refs=linked_document_references(soup,"https://ninhbinh.gov.vn/news",["chinhphu.vn"])
        self.assertEqual(len(refs),1)
        self.assertEqual(refs[0]["doc_number"],"424/2026/NĐ-CP")

if __name__=="__main__":
    unittest.main()
