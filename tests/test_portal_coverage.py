import unittest
from datetime import datetime
from bs4 import BeautifulSoup
from scanner.source_discovery import extract_source_candidates
from scanner.deep_document_discovery import discover_candidates, is_article
from scanner.date_verifier import extract_issue_date
from scanner.deduplication import document_url_key
from scanner.config import config_for_source

class PortalCoverageTests(unittest.TestCase):
    def test_hue_menu_and_policy_sections(self):
        html='<a href="/Van-ban/Nghi-quyet/cid/928">Nghị quyết HĐND</a><a href="/tuyen-truyen">Tuyên truyền phổ biến pháp luật</a>'
        rows=extract_source_candidates(html,"https://hdnd.hue.gov.vn/","HĐND Huế","Địa phương")
        self.assertEqual(len(rows),2)
        self.assertTrue(all(r["group"]=="Địa phương" for r in rows))

    def test_hidden_extensionless_document_link(self):
        soup=BeautifulSoup('<article><p>Toàn văn Nghị quyết số 15/2026/NQ-HĐND, xem <a href="/download/42">tại đây</a>.</p></article>',"html.parser")
        rows=discover_candidates(soup,"https://hdnd.hue.gov.vn/tin-tuc/newsid/12",["hdnd.hue.gov.vn"])
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]["number"],"15/2026/NQ-HĐND")
        self.assertTrue(is_article("https://hdnd.hue.gov.vn/tid/abc/newsid/12"))

    def test_amended_instrument_date_not_own_date(self):
        self.assertIsNone(extract_issue_date("Nghị định sửa đổi Nghị định 12/2020/NĐ-CP ngày 01/01/2020"))
        self.assertEqual(extract_issue_date("Quyết định ban hành ngày 01/11/2026"),datetime(2026,11,1))

    def test_query_order_only_not_document_id(self):
        a="https://hdnd.hue.gov.vn/van-ban?id=12&cid=928"
        b="https://hdnd.hue.gov.vn/van-ban?cid=928&id=12"
        c="https://hdnd.hue.gov.vn/van-ban?cid=928&id=13"
        self.assertEqual(document_url_key(a),document_url_key(b))
        self.assertNotEqual(document_url_key(a),document_url_key(c))

    def test_discovered_hue_descendant_inherits_settings(self):
        cfg=config_for_source({"url":"https://hdnd.hue.gov.vn/van-ban/new"},{"defaults":{},"sources":{}})
        self.assertTrue(cfg["browser_fallback"])
        self.assertTrue(cfg["deep_document_discovery"])

    def test_unnumbered_full_text_link_is_only_a_lead(self):
        soup=BeautifulSoup('<article><p>Tải về văn bản đính kèm <a href="/download/42">tại đây</a>.</p><p><a href="/contact">tại đây</a></p></article>',"html.parser")
        rows=discover_candidates(soup,"https://hdnd.hue.gov.vn/tin-tuc/newsid/12",["hdnd.hue.gov.vn"])
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]["number"],"")
