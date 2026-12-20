from unittest import TestCase
from unittest.mock import patch
from scanner.browser_collector import public_links
from scanner.date_verifier import extract_issue_date
from scanner.document_header import enhance_header
from scripts import mcp_server as mcp


class RecoveryTests(TestCase):
    def test_links(self):
        html=public_links({"items":[{"title":"<b>Văn bản","file":"/a.pdf"},
                                    {"file":"https://elsewhere.org/b.pdf"},{"file":"/private.pdf?token=bad"}]},
                          "https://ninhbinh.gov.vn/api")
        self.assertIn("https://ninhbinh.gov.vn/a.pdf",html)
        self.assertNotIn("<b>",html)
        self.assertEqual(html.count("href="),1)

    def test_date(self):
        self.assertEqual(extract_issue_date("Quyết định ngày 2 tháng 12 năm 2026").day,2)
        for prefix in ("Đăng","Có hiệu lực từ","Căn cứ Quyết định"):
            self.assertIsNone(extract_issue_date(prefix+" ngày 2 tháng 12 năm 2026"))

    def test_image(self):
        import cv2, numpy as np
        png=cv2.imencode(".png",np.full((80,120),178,dtype=np.uint8))[1].tobytes()
        self.assertTrue(enhance_header(png).startswith(b"\x89PNG"))

    def test_local(self):
        rows={a:dict(agency=a,title="Quyết định",doc_number="1/QĐ-UBND")
              for a in ("Bắc Ninh","Lâm Đồng")}
        with patch.object(mcp,"read",return_value={"documents":rows}):
            self.assertEqual(len(mcp.trace_document("1/QĐ-UBND")["matches"]),2)
            self.assertEqual(len(mcp.duplicate_candidates("Quyết định","Bắc Ninh","1/QĐ-UBND")["candidates"]),1)
