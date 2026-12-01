import unittest
from unittest.mock import Mock, patch
from scanner.collectors import parse_html_items, scan_source


class DiscoveryFirstTests(unittest.TestCase):
    def test_luatvietnam_card_dates_and_excludes_news(self):
        html = """<main><div><h3><a href="/y-te/thong-tu-12-123-d1.html">Thông tư 12/2026/TT-BYT hướng dẫn thực hiện</a></h3>
        <p>Ban hành: 25/11/2026</p><p>Cập nhật: 30/11/2026</p></div>
        <div><h3><a href="/y-te/thong-tu-13-124-d1.html">Thông tư 13/2026/TT-BYT hướng dẫn bổ sung</a></h3></div>
        <a href="/tin-phap-luat/12.html">Thông tư 12/2026/TT-BYT hướng dẫn thực hiện</a></main>"""
        items, _ = parse_html_items(html, "https://luatvietnam.vn/van-ban-moi.html", {"public_document_catalog":"luatvietnam"})
        self.assertEqual(len(items), 2)
        self.assertEqual(items[0]["issue_date"], "2026-11-25")
        self.assertFalse(items[1].get("issue_date"))
        self.assertIsNone(items[0]["published_date"])

    def test_tvpl_retains_public_record_without_file_download(self):
        cfg = {"public_document_catalog":"tvpl","require_document_attachment":True,
               "mode":"html","allowed_final_domains":["thuvienphapluat.vn"],
               "attachment_allowed_domains":["thuvienphapluat.vn"],"max_pages":1}
        html = '<div><h2><a href="/van-ban/Y-te/Thong-tu-12-2026-123.aspx">Thông tư 12/2026/TT-BYT hướng dẫn thực hiện</a></h2><p>Ban hành: 25/11/2026</p></div>'
        response = Mock(url="https://thuvienphapluat.vn/van-ban-moi/Thong-tu",status_code=200,headers={"Content-Type":"text/html"},text=html)
        with patch("scanner.collectors.fetch_response",return_value=response), patch("scanner.collectors.verify_document_attachment") as verify:
            result = scan_source({"url":response.url,"name":"TVPL"},cfg)
        verify.assert_not_called()
        self.assertEqual(len(result["items"]),1)
        self.assertEqual(result["items"][0]["issue_date"],"2026-11-25")
        self.assertTrue(result["items"][0]["attachment_status"])
        self.assertEqual(result["attachment_missing_count"],1)
