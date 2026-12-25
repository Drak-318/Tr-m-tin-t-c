import unittest
from bs4 import BeautifulSoup
from scanner.collectors import mst_catalogue_row, parse_html_items
from scanner.deduplication import document_identity
from scanner.persistent_memory import RunSeenIndex


URL="https://mst.gov.vn/van-ban-phap-luat.htm"
LINK="https://mst.gov.vn/van-ban-phap-luat/35601.htm"
AGENCY="Bộ Khoa học và Công nghệ"
ROW="""<tr class="row">
<td class="sh">77/2026/TT-BKHCN</td><td class="cq">Bộ Khoa học và Công nghệ</td>
<td class="ht">Thông tư</td><td class="lv"></td>
<td class="nd"><p>Thông tư sửa đổi, bổ sung một số điều của Thông tư số 47/2025/TT-BKHCN ngày 24/12/2025</p>
<a href="/van-ban-phap-luat/35603.htm" class="view-more" aria-label="Xem chi tiết văn bản 77/2026/TT-BKHCN">Xem chi tiết</a>
</td><td class="nbh">23/12/2026</td></tr>"""


class MstCatalogueTests(unittest.TestCase):
    def test_separate_cells_own_serial_date_and_subject(self):
        items,_=parse_html_items("<table>"+ROW+"</table>",URL,{})
        self.assertEqual(len(items),1)
        item=items[0]
        self.assertEqual(item["doc_number"],"77/2026/TT-BKHCN")
        self.assertEqual(item["issue_date"],"2026-12-23")
        self.assertEqual(item["agency"],AGENCY)
        self.assertIsNone(item["published_date"])
        self.assertTrue(item["structured_number_evidence"])
        self.assertIn("sửa đổi, bổ sung",item["title"])
        self.assertIn("47/2025/TT-BKHCN",item["title"])
        self.assertTrue(item["title"].startswith("Thông tư 77/2026/TT-BKHCN "))

    def test_reject_mismatched_label_or_redirected_route(self):
        for html,url in ((ROW.replace('aria-label="Xem chi tiết văn bản 77','aria-label="Xem chi tiết văn bản 76'),URL),
                         (ROW.replace('href="/van-ban-phap-luat/35603.htm"','href="https://example.com/van-ban-phap-luat/35603.htm"'),URL),
                         (ROW,URL.replace("mst.gov.vn","example.com")),
                         (ROW.replace("23/12/2026","31/02/2026"),URL)):
            self.assertEqual(mst_catalogue_row(BeautifulSoup(html,"html.parser").tr,url),{})

    def test_exact_received_legacy_alias_not_global_number_equivalence(self):
        old={"doc_number":"41/VBHN-BKHCN","agency":AGENCY,"link":LINK,
             "document_date":"2026-12-24","title":"Xem chi tiết văn bản 41/VBHN-BKHCN",
             "sheets_receipt":["41/VBHN-BKHCN",AGENCY,LINK]}
        canonical=document_identity("41/2026/VBHN-TT-BKHCN","Văn bản hợp nhất",AGENCY,"https://example.com/pdf")
        index=RunSeenIndex({"documents":{"legacy":old}})
        self.assertTrue(index.contains(canonical,"https://example.com/pdf"))
        self.assertFalse(index.contains(document_identity("41/2025/VBHN-TT-BKHCN","Văn bản hợp nhất",AGENCY,""),""))
        for changed in ({"document_date":"2025-12-24"},{"sheets_receipt":[]},{"link":LINK.replace("35601","35600")}):
            self.assertFalse(RunSeenIndex({"documents":{"legacy":dict(old,**changed)}}).contains(canonical,""))
