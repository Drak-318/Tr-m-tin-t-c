import unittest
from scanner.session_watch import law_scope,session_catalog
from scanner.normalizer import extract_doc_info,clean_title,is_too_old
from datetime import datetime

class SessionLawScopeTests(unittest.TestCase):
    def test_catalog_and_short_titles(self):
        self.assertEqual(len(session_catalog()["entries"]),38)
        self.assertEqual(law_scope("Toàn văn Luật Luật sư 2026","30/2026/QH16","Luật"),"allowed")
        self.assertEqual(law_scope("Luật Ban hành văn bản quy phạm pháp luật","32/2026/QH16","Luật"),"allowed")
        self.assertEqual(law_scope("Luật Bảo vệ môi trường","72/2020/QH14","Luật"),"outside")
        self.assertEqual(law_scope("47/2026/QH16","47/2026/QH16","Luật"),"unresolved")
        self.assertEqual(law_scope("Nghị quyết 47/2026/QH16","47/2026/QH16","Nghị quyết"),"not_law")
        self.assertEqual(law_scope("Luật Doanh nghiệp","99/2026/QH16","Luật"),"unresolved")
    def test_normalization_and_calendar_boundary(self):
        self.assertEqual(extract_doc_info("Bộ luật Hình sự"),("Luật",None))
        self.assertEqual(clean_title("Th&#xF4;ng t&#x1B0;"),"Thông tư")
        self.assertFalse(is_too_old("Thông tư","5/2025/TT-BYT",60,None,now=datetime(2026,1,4),issue_date="2025-12-25"))
