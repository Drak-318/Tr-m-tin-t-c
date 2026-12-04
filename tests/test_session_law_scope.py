import unittest
from scanner.session_watch import law_scope,session_catalog,law_candidate,law_search_url,numbered_law_targets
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

    def test_operator_numbers_are_not_verified_originals(self):
        from urllib.parse import parse_qs,urlsplit
        from datetime import timezone,timedelta
        entries=session_catalog()["entries"]
        numbered=[x for x in entries if x.get("expected_number")]
        self.assertEqual(len(numbered),9)
        self.assertEqual(len({x["expected_number"] for x in numbered}),9)
        self.assertTrue(all(x["status"]=="number_supplied_pending_original" for x in numbered))
        now=datetime(2026,12,4,4,0,tzinfo=timezone.utc)
        covered={x["id"] for i in range(9) for x in numbered_law_targets(entries,now+timedelta(minutes=5*i))}
        self.assertEqual(covered,{x["id"] for x in numbered})
        row=next(x for x in entries if x["id"]==2)
        ref="50/2026/QH16"
        url="https://vanban.chinhphu.vn/?docid=999"
        self.assertIn(ref,parse_qs(urlsplit(law_search_url([row])).query)["q"][0])
        self.assertTrue(law_candidate({"title":"Bộ luật Tố tụng hình sự số "+ref,"link":url},[row],2026))
        self.assertFalse(law_candidate({"title":"Nghị quyết 60/2026/QH16 về thi hành Bộ luật Tố tụng hình sự số "+ref,"link":url,"doc_number":ref},[row],2026))
        self.assertFalse(law_candidate({"title":"Bộ luật Tố tụng hình sự số 51/2026/QH16","link":url,"doc_number":ref},[row],2026))
        self.assertEqual(law_scope("Luật Đất đai","56/2026/QH16","Luật"),"unresolved")
        self.assertEqual(law_scope("Luật Đất đai","47/2026/QH16","Luật"),"allowed")
        self.assertEqual(law_scope("Luật Nhà ở","57/2026/QH16","Luật"),"unresolved")
