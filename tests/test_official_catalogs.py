import unittest
from scanner.official_catalogs import parse_official_catalog
from scanner.session_watch import law_candidate,known_law_candidates,session_catalog

class OfficialCatalogTests(unittest.TestCase):
    def test_bhxh_own_number_and_issue_date(self):
        url="https://baohiemxahoi.gov.vn/vanban/pages/default.aspx?DanhMucBanHanh=3"
        html='<div><a href="/vanban/Pages/default.aspx?ItemID=5037">666/QĐ-BHXH</a><p>Trích yếu: Sửa đổi Quyết định 10/QĐ-BHXH</p><p>Ngày ban hành: 06/08/2026</p><p>Ngày có hiệu lực: 10/08/2026</p><a href="/vanban/Pages/default.aspx?ItemID=5037">Hiển thị chi tiết</a></div>'
        rows,_=parse_official_catalog(html,url,"bhxh_catalog")
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]["doc_number"],"666/QĐ-BHXH")
        self.assertEqual(rows[0]["issue_date"],"2026-08-06")
        self.assertIn("Sửa đổi",rows[0]["title"])
    def test_vbpl_legacy_no_neighbour_date(self):
        url="https://vbpl.moj.gov.vn/tw/Pages/home.aspx"
        html='<div><div><a href="/TW/Pages/vbpq-toanvan.aspx?ItemID=1">Thông tư 25/2026/TT-NHNN</a></div><div><a href="/TW/Pages/vbpq-toanvan.aspx?ItemID=2">Thông tư 26/2026/TT-NHNN</a><span>Ban hành: 22/06/2026</span></div></div>'
        rows,_=parse_official_catalog(html,url,"vbpl_legacy")
        self.assertEqual(len(rows),2)
        self.assertNotIn("issue_date",rows[0])
        self.assertEqual(rows[1]["issue_date"],"2026-06-22")
    def test_no_fake_detail_or_external_url(self):
        rows,_=parse_official_catalog('<a href="https://example.com/vanban/Pages/default.aspx?ItemID=1">666/QĐ-BHXH</a><a href="?DanhMucBanHanh=3">666/QĐ-BHXH</a>',"https://baohiemxahoi.gov.vn/vanban/pages/default.aspx","bhxh_catalog")
        self.assertEqual(rows,[])
    def test_new_law_hints_remain_candidates(self):
        catalog=session_catalog()
        for id in (25,36,37):
            entry=next(x for x in catalog["entries"] if x["id"]==id)
            rows=known_law_candidates([entry],catalog["year"])
            self.assertTrue(rows)
            self.assertIsNone(rows[0]["published_date"])
