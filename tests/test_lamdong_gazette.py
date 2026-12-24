import json
import unittest
from pathlib import Path
from bs4 import BeautifulSoup
from scanner.collectors import parse_html_items, find_next_page
from scanner.document_header import parse_header
from scanner.deduplication import document_identity
from scanner.persistent_memory import RunSeenIndex

URL="https://congbao.lamdong.gov.vn/"
CONFIG=json.loads((Path(__file__).resolve().parents[1]/"source_config.json").read_text(encoding="utf-8"))["sources"][URL]
TITLE="Nghị quyết số 84/2026/NQ-HĐND Quy định nội dung, mức chi thực hiện các cuộc điều tra thống kê do ngân sách địa phương bảo đảm trên địa bàn tỉnh Lâm Đồng"
LIST="""<table><tr><td class="t2">08/12/2026</td><td class="t3"><a href="/?pageid=56212&amp;p_Gazette=5063">"""+TITLE+"""</a></td><td class="t5"><a href="https://storage-vnportal.vnpt.vn/gov-ldg/7074/File văn bản/1. 84 2026 NQ-HĐND.signed.pdf" download><span class="download"></span></a></td><td class="t6">1</td></tr></table>"""
HEADER="""Ký bởi: TRUNG TÂM THÔNG TIN VÀ HỘI
NGHỊ TỈNH LÂM ĐỒNG
Email: ttth@lamdong.gov.vn
Ngày ký: 23-12-2026 09:32:21 +07:00
CÔNG BÁO LÂM ĐỒNG/Số 167 + 168/Ngày 23/12/2026 1
HỘI ĐỒNG NHÂN DÂN CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM
TỈNH LÂM ĐỒNG Độc lập - Tự do - Hạnh phúc
Số: 84/2026/NQ-HĐND Lâm Đồng, ngày 08 tháng 12 năm 2026
NGHỊ QUYẾT
Quy định nội dung, mức chi thực hiện các cuộc điều tra thống kê do ngân
sách địa phương bảo đảm trên địa bàn tỉnh Lâm Đồng
Căn cứ Luật Tổ chức chính quyền địa phương số 72/2025/QH15;"""

class LamDongGazetteTests(unittest.TestCase):
    def test_actual_catalogue_row_and_signed_file_lead(self):
        rows,_=parse_html_items(LIST,URL,CONFIG)
        self.assertEqual(len(rows),1)
        row=rows[0]
        self.assertEqual(row["doc_number"],"84/2026/NQ-HĐND")
        self.assertEqual(row["issue_date"],"08/12/2026")
        self.assertEqual(row["link"],URL+"?pageid=56212&p_Gazette=5063")
        self.assertEqual(len(row["attachment_candidates"]),1)
        self.assertTrue(row["attachment_candidates"][0]["url"].endswith(".signed.pdf"))
        self.assertFalse(row.get("header_evidence"))
        self.assertFalse(row.get("pdf_url"))
        self.assertEqual(parse_html_items(LIST.replace("gov-ldg","gov-other"),URL,CONFIG)[0][0]["attachment_candidates"],[])
        self.assertEqual(parse_html_items(LIST.replace("Nghị quyết số","Báo cáo về Nghị quyết số"),URL,CONFIG)[0],[])

    def test_actual_gazette_header_not_publication_or_stamp_date(self):
        h=parse_header(HEADER)
        self.assertEqual(h["doc_number"],"84/2026/NQ-HĐND")
        self.assertEqual(h["issue_date"],"2026-12-08")
        self.assertEqual(h["agency"].casefold(),"hội đồng nhân dân tỉnh lâm đồng")
        self.assertTrue(h["header_evidence"])

    def test_bounded_actual_issue_links(self):
        soup=BeautifulSoup('<a href="/?pageid=56211&num=713">Số 167+168</a><a href="/?pageid=56211&num=712">Số 165+166</a><a href="/?pageid=56211&num=711">Số 163+164</a><a href="https://other.gov.vn/?pageid=56211&num=710">Số 161+162</a>',"html.parser")
        self.assertEqual(find_next_page(soup,URL,CONFIG),URL+"?pageid=56211&num=712")
        self.assertEqual(find_next_page(soup,URL+"?pageid=56211&num=712",CONFIG),URL+"?pageid=56211&num=711")
        self.assertIsNone(find_next_page(soup,URL+"?pageid=56211&num=711",CONFIG))

    def test_existing_exact_number_title_and_slug_alias_read_only(self):
        link="https://luatvietnam.vn/giao-duc/nghi-quyet-96-2026-nq-hdnd-lam-dong-quy-dinh-noi-dung-muc-chi-de-an-xay-dung-xa-hoi-hoc-tap-2027-2030-460447-d2.html"
        number="96/2026/NQ-HĐND"
        title="Nghị quyết 96/2026/NQ-HĐND Lâm Đồng quy định nội dung, mức chi Đề án Xây dựng xã hội học tập 2027-2030"
        row={"doc_number":number,"title":title,"link":link,"agency":"LuatVietnam - Văn bản mới - Văn bản của Đảng - Danh mục tra cứu"}
        state={"documents":{"url:"+link:row},"urls":{link:"url:"+link}}
        index=RunSeenIndex(state)
        own=document_identity(number,title,"HĐND tỉnh Lâm Đồng","https://example.gov.vn/doc")
        other=document_identity(number,title,"HĐND tỉnh Nghệ An","https://example.gov.vn/doc")
        self.assertTrue(index.contains(own,"https://example.gov.vn/doc"))
        self.assertFalse(index.contains(other,"https://example.gov.vn/doc"))
        self.assertEqual(list(state["documents"]),["url:"+link])
        self.assertFalse(RunSeenIndex({"documents":{"url:"+link:{**row,"title":title.replace("Lâm Đồng","Nghệ An")}}}).contains(own,"https://example.gov.vn/doc"))
