"""Regression for three unconfigured Government catalogue routes."""
import unittest
from scanner.config import config_for_source, load_source_config
from scanner.collectors import parse_html_items, _select_listing
from scanner.normalizer import resolve_document_agency, parse_date

ROUTES = (
    "https://chinhphu.vn/?pageid=41852&mode=0",
    "https://chinhphu.vn/he-thong-van-ban?classid=0&mode=1&maxresults=50",
    "https://chinhphu.vn/he-thong-van-ban?classid=1&mode=1",
)
# Minimal reconstruction of the public catalogue's nested layout; menu cells
# must never replace the first genuine row's own number and issuance date.
HTML = """<table><tr><td>Trang chủ</td><td>Cơ quan ban hành: Chọn bộ</td><td>
<table class="table search-result"><tr><th>Số ký hiệu</th><th>Ngày ban hành</th><th>Trích yếu</th></tr>
<tr><td><a href="/?pageid=27160&amp;docid=220896"><span class="code">82/2026/TT-BCT</span><span class="issue-v2">26/12/2026</span></a></td>
<td><span class="issued-date">26/12/2026</span></td><td><a href="/?pageid=27160&amp;docid=220896"><span class="substract">Bãi bỏ một số văn bản quy phạm pháp luật thuộc lĩnh vực tổ chức cán bộ</span></a></td></tr>
<tr><td><a href="/?pageid=27160&amp;docid=220886"><span class="code">66/2026/TT-BYT</span><span class="issue-v2">25/12/2026</span></a></td>
<td><span class="issued-date">25/12/2026</span></td><td><a href="/?pageid=27160&amp;docid=220886"><span class="substract">Sửa đổi, bổ sung một số điều của Thông tư số 32/2025/TT-BYT ngày 01 tháng 7 năm 2025 của Bộ trưởng Bộ Y tế</span></a>
<div class="bl-doc-files"><a href="https://datafiles.chinhphu.vn/cpp/files/vbpq/2026/12/66-byt.signed.pdf" download>Tài liệu đính kèm</a>
<a href="https://datafiles.chinhphu.vn/cpp/files/vbpq/2026/12/2.2.phuluci.signed.pdf" download>Tài liệu đính kèm</a></div></td></tr>
</table></td></tr></table>"""

class GovernmentCatalogueRouteTests(unittest.TestCase):
    def test_live_route_shapes_preserve_own_fields_and_original_candidates(self):
        for url in ROUTES:
            with self.subTest(url=url):
                config=config_for_source({"url":url},load_source_config())
                self.assertTrue(config.get("discover_structured_document_first"))
                self.assertTrue(config.get("require_document_attachment"))
                self.assertFalse(config.get("strict_attachment_identity",False))  # existing independent PDF lane verifies originals
                items,_=parse_html_items(HTML,url,config)
                rows={r.get("doc_number"):r for r in _select_listing(items,len(items),config,prioritize=False) if "docid=" in r["link"]}
                self.assertEqual(set(rows),{"82/2026/TT-BCT","66/2026/TT-BYT"})
                for number,agency,date in [
                    ("82/2026/TT-BCT","Bộ Công Thương","2026-12-26"),
                    ("66/2026/TT-BYT","Bộ Y tế","2026-12-25"),
                ]:
                    row=rows[number]
                    self.assertTrue(row["structured_number_evidence"])
                    self.assertTrue(row["structured_issue_date_evidence"])
                    self.assertEqual(parse_date(row["issue_date"]).date().isoformat(),date)
                    self.assertIsNone(row.get("published_date"))
                    self.assertEqual(resolve_document_agency(row["title"],number,row["doc_type"],row.get("agency"),"Hệ thống Văn bản Chính phủ",row),(agency,"document_number"))
                candidates=rows["66/2026/TT-BYT"]["attachment_candidates"]
                self.assertEqual(len(candidates),2)
                self.assertFalse(rows["66/2026/TT-BYT"].get("header_evidence"))
                self.assertIn("32/2025/TT-BYT",rows["66/2026/TT-BYT"]["title"])

    def test_other_portal_routes_not_changed(self):
        config=config_for_source({"url":"https://chinhphu.vn/chinh-phu"},load_source_config())
        self.assertNotEqual(config.get("item_selector"),"table.search-result > tr, table.search-result > tbody > tr")

if __name__=="__main__":
    unittest.main()
