import unittest
from scanner.session_watch import law_scope,session_catalog,law_candidate,law_search_url,numbered_law_targets,known_law_candidates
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
        self.assertEqual(len(numbered),20)
        self.assertEqual(len({x["expected_number"] for x in numbered}),20)
        self.assertEqual(sum(x["number_source"]=="operator_supplied" for x in numbered),9)
        hints=known_law_candidates(entries,2026)
        self.assertGreaterEqual(len(hints),23)
        self.assertTrue(any(x['link'].startswith('https://media.bcy.gov.vn/') for x in hints))
        self.assertEqual(law_scope('Luật Đầu tư sửa đổi','24/2026/QH16','Luật'),'outside')
        self.assertTrue(any(x["doc_number"]=="56/2026/QH16" for x in hints))
        self.assertTrue(all(x["published_date"] is None and not x.get("issue_date") for x in hints))
        self.assertTrue(all(x.get("session_vote_date") for x in entries))
        self.assertTrue(any(x["doc_number"]=="47/2026/QH16" and x["link"].endswith(".pdf") for x in hints))
        now=datetime(2026,12,4,4,0,tzinfo=timezone.utc)
        covered={x["id"] for i in range(len(numbered)) for x in numbered_law_targets(entries,now+timedelta(minutes=5*i))}
        self.assertEqual(covered,{x["id"] for x in numbered})
        self.assertTrue({10,12}.issubset({x["id"] for x in numbered_law_targets(entries,now,limit=5)}))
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

    def test_public_index_fallback_requires_own_title_and_number(self):
        from scanner.session_watch import search_session_law_web
        from unittest.mock import patch
        row={"id":1,"title":"Bộ luật Hình sự","query_title":"Bộ luật Hình sự","expected_number":"36/2026/QH16"}
        with patch("ddgs.DDGS") as ddgs:
            ddgs.return_value.text.return_value=[
                {"title":"Nghị quyết 54/2026/QH16 về thi hành Bộ luật Hình sự số 36/2026/QH16","href":"https://chinhphu.vn/?docid=111"},
                {"title":"Bộ luật Hình sự số 36/2026/QH16","href":"https://thuvienphapluat.vn/van-ban/Trach-nhiem-hinh-su/bo-luat-36.aspx"},
                {"title":"Bộ luật Hình sự số 36/2026/QH16","href":"https://example.com/van-ban/bo-luat"}
            ]
            hits,error=search_session_law_web([row],2026)
        self.assertEqual(error,"")
        self.assertEqual(len(hits),1)
        self.assertEqual(hits[0]["doc_number"],"36/2026/QH16")
        self.assertIsNone(hits[0]["published_date"])

    def test_next_year_law_not_blocked_by_2026_catalog(self):
        now=datetime(2027,1,2)
        self.assertEqual(law_scope("Luật Ví dụ số 1/2027/QH16","1/2027/QH16","Luật",now=now),"allowed")
        self.assertEqual(law_scope("Luật Ví dụ","1/2027/QH16","Luật",now=now),"unresolved")
