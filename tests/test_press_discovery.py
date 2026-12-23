import unittest
from bs4 import BeautifulSoup
from scanner.deep_document_discovery import discover_candidates,is_article
from scanner.document_header import parse_header
from scanner.collectors import parse_html_items
from scripts.gemini_pdf_audit import public_pdf
PAGE="https://daibieunhandan.vn/thi-vao-truong-chuyen-10448862.html"
PDF="https://dbnd.1cdn.vn/2026/12/23/9397-bgddt_gdpt-vv-gop-y-dt-thong-tu-chuyen.pdf"
class PressTests(unittest.TestCase):
    def test_hidden_dispatch(self):
        soup=BeautifulSoup(f'<article><p>Thông tư 05/2023/TT-BGDĐT</p><p>Mời bạn đọc xem chi tiết <a href="{PDF}">TẠI ĐÂY</a></p></article>',"html.parser")
        row,=discover_candidates(soup,PAGE,["dbnd.1cdn.vn"])
        self.assertFalse(row["draft_candidate"])
        self.assertEqual(row["number"],"9397/BGDĐT-GDPT")
        self.assertEqual(row["url"],PDF)
        self.assertTrue(public_pdf(PDF))
        self.assertFalse(public_pdf(PDF.replace("dbnd.","other.")))
    def test_no_keyword(self):
        rows=parse_html_items(f'<a href="{PAGE}">Thi vào trường chuyên</a>',"https://daibieunhandan.vn/",{"scan_body_files":True,"allowed_final_domains":["daibieunhandan.vn"]})
        self.assertEqual(rows[0]["link"],PAGE)
    def test_cited_number(self):
        header=parse_header("BỘ GIÁO DỤC VÀ ĐÀO TẠO\nCỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM\nSố: 9397/BGDĐT-GDPT\nHà Nội, ngày 22 tháng 12 năm 2026\nV/v xin ý kiến góp ý lần 4\nThông tư số 05/2023/TT-BGDĐT")
        self.assertEqual(header.get("doc_number"),"9397/BGDĐT-GDPT")
