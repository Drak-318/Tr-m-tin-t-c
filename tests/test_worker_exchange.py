import unittest
from unittest.mock import patch
from datetime import datetime
from scanner.worker_exchange import safe_url, worker_host, source_jobs, browser_retry_sources, lead_from_row, manual_feedback, select_browser_reviews
from scanner.normalizer import canonicalize_url

class WorkerExchangeTests(unittest.TestCase):
    def setUp(self):
        self.url="https://moet.gov.vn/van-ban/van-ban-quy-pham-phap-luat"
        self.registry={self.url:{"url":self.url,"name":"Bộ Giáo dục và Đào tạo","group":"Văn Bản TW"}}

    def test_url_policy(self):
        for url in ("http://moet.gov.vn/a","https://user@moet.gov.vn/a","https://moet.gov.vn/a?token=abc","https://moet.gov.vn:8080/a"):
            self.assertFalse(safe_url(url))
        self.assertFalse(worker_host("https://moet.gov.vn.example.com/a"))
        self.assertTrue(worker_host(self.url))

    @patch("scanner.worker_exchange.pending_source_retries")
    def test_fixed_source_not_assigned_and_restrictions_not_retried(self, retries):
        row={"url":self.url,"last_failed_at":"2026-12-03T10:00:00Z","last_error":"timeout"}
        retries.return_value=[row]
        self.assertEqual(source_jobs(self.registry,{self.url}),[])
        self.assertEqual(len(source_jobs(self.registry)),1)
        retries.return_value=[{**row,"http_status":403}]
        self.assertEqual(source_jobs(self.registry),[])
        retries.return_value=[{**row,"http_status":407,"worker_a":{"count":0}}]
        self.assertEqual(source_jobs(self.registry),[])
        self.assertEqual(browser_retry_sources(self.registry),[])

    @patch("scanner.worker_exchange.pending_source_retries")
    def test_browser_prioritizes_public_sources_that_worker_a_could_not_read(self,retries):
        a="https://moet.gov.vn/van-ban/a"
        b="https://moet.gov.vn/van-ban/b"
        c="https://moet.gov.vn/van-ban/c"
        registry={url:{"url":url} for url in (a,b,c)}
        retries.return_value=[
            {"url":a,"last_failed_at":"2026-12-01","last_error":"TIMEOUT"},
            {"url":b,"last_failed_at":"2026-12-03","last_error":"CONNECTION","worker_a":{"count":0}},
            {"url":c,"last_error":"HTTP 403","http_status":403,"worker_a":{"count":0}},
        ]
        self.assertEqual(browser_retry_sources(registry,limit=2),[b,a])

    def test_observed_failure_only_and_explicit_partition(self):
        import json
        from pathlib import Path
        routing=json.loads(Path("apps_script/worker_sources.json").read_text(encoding="utf-8"))
        a,b,h=(set(routing[k]) for k in ("fixed_sources","browser_fixed_sources","hold_sources"))
        self.assertFalse(a & b or a & h or b & h)
        self.assertTrue(set(routing["previous_fixed_sources"]) <= a | b | h)
        self.assertIn(self.url,b)
        with patch("scanner.worker_exchange.pending_source_retries",return_value=[{"url":self.url,"last_error":"TIMEOUT"}]):
            self.assertEqual(browser_retry_sources(self.registry,require_observation=True),[])

    def test_browser_law_without_number_is_review_lead(self):
        url="https://thuvienphapluat.vn/van-ban-moi/Luat"
        registry={url:{"url":url,"name":"TVPL - Luật mới","group":"Văn Bản TW"}}
        row={"source":url,"link":"https://thuvienphapluat.vn/van-ban/Thuong-mai/Luat-sua-doi-1.aspx","title":"Luật sửa đổi Luật Thương mại","worker":"Browser B","id":"B-law"}
        result=lead_from_row(row,registry)
        self.assertIsNotNone(result)
        self.assertEqual(result["doc_type"],"Luật")
        self.assertFalse(result["doc_number"])
        self.assertEqual(result["date_basis"],"unknown")

    def test_manual_public_link_is_unverified_and_requires_registered_host(self):
        row={"worker":"Manual","id":"M-test","title":"Thông tư 101/2026/TT-BGDĐT","link":"https://moet.gov.vn/van-ban/101"}
        lead=lead_from_row(row,self.registry)
        self.assertIsNotNone(lead)
        self.assertEqual(lead["worker_origin"],"Manual")
        self.assertEqual(lead["date_basis"],"unknown")
        self.assertIsNone(lead_from_row({**row,"link":"https://other.gov.vn/van-ban/101"},self.registry))

    def test_moet_circular_title_does_not_inherit_cited_number_or_date(self):
        year=datetime.now().year
        title=f"Thông tư quy định chi tiết một số điều của Nghị định số 88/{year}/NĐ-CP ngày 28 tháng 3 năm {year}"
        row={"source":self.url,"link":self.url+"/thong-tu-moi.html","title":title,"doc_number":f"88/{year}/NĐ-CP","worker":"Browser B"}
        lead=lead_from_row(row,self.registry)
        self.assertIsNotNone(lead)
        self.assertFalse(lead["doc_number"])
        self.assertEqual(lead["date_basis"],"unknown")
        self.assertEqual(lead_from_row({**row,"doc_number":f"111/{year}/TT-BGDĐT"},self.registry)["doc_number"],f"111/{year}/TT-BGDĐT")
        own_title=f"Thông tư 111/{year}/TT-BGDĐT "+title[len("Thông tư "):]
        self.assertEqual(lead_from_row({**row,"title":own_title},self.registry)["doc_number"],f"111/{year}/TT-BGDĐT")
        self.assertFalse(lead_from_row({**row,"title":f"Thông tư quy định chi tiết Thông tư 99/{year}/TT-BGDĐT","doc_number":f"99/{year}/TT-BGDĐT"},self.registry)["doc_number"])

    def test_worker_does_not_trust_dates_or_cross_host(self):
        year=datetime.now().year
        row={"source":self.url,"title":f"Thông tư 101/{year}/TT-BGDĐT sửa đổi chương trình giáo dục phổ thông","doc_number":f"101/{year}/TT-BGDĐT","link":"https://moet.gov.vn/van-ban/101","issue_date":"2026-12-03"}
        result=lead_from_row(row,self.registry)
        self.assertIsNotNone(result)
        self.assertEqual(result["date_basis"],"unknown")
        self.assertNotIn("issue_date",result)
        self.assertIsNone(lead_from_row({**row,"link":"https://example.com/a"},self.registry))

    def test_browser_repairs_observed_lookalike(self):
        year=datetime.now().year
        url="https://chinhphu.vn/he-thong-van-ban"
        registry={url:{"name":"Chính phủ","group":"Văn Bản TW"}}
        row={"source":url,"link":"https://chinhphu.vn/?pageid=27160&docid=220457","title":f"432/{year}/NĐ-CР","doc_number":f"432/{year}/NĐ-C","worker":"Browser B","id":"B-test"}
        result=lead_from_row(row,registry)
        self.assertIsNotNone(result)
        self.assertEqual(result["doc_number"],f"432/{year}/NĐ-CP")
        self.assertEqual(result["worker_inbox_id"],"B-test")
        self.assertEqual(result["date_basis"],"unknown")

    def test_browser_review_capacity_preserves_ordinary_queue(self):
        rows=[{"link":f"https://moet.gov.vn/{n}","worker_origin":"Browser B","attempts":0} for n in range(10)]
        rows += [{"link":f"https://example.gov.vn/{n}","attempts":0} for n in range(10)]
        selected=select_browser_reviews(rows,{},datetime.now().year,5,())
        self.assertEqual(len(selected),5)
        self.assertGreaterEqual(sum(r.get("worker_origin")=="Browser B" for r in selected),2)
        self.assertTrue(any(not r.get("worker_origin") for r in selected))

    def test_session_laws_receive_reserved_review_capacity(self):
        rows=[{"link":f"https://moet.gov.vn/{n}","worker_origin":"Browser B","attempts":0} for n in range(10)]
        rows += [{"link":f"https://example.gov.vn/{n}","attempts":0} for n in range(10)]
        law={"link":"https://thuvienphapluat.vn/van-ban/luat.aspx","title":"Luật Nhà ở 2026","doc_number":"56/2026/QH16","doc_type":"Luật","attempts":0}
        selected=select_browser_reviews(rows+[law],{},2026,8,())
        self.assertEqual(len(selected),8)
        self.assertIn(law,selected)
        self.assertTrue(any(r.get("worker_origin")=="Browser B" for r in selected))
        self.assertTrue(any(r in rows and not r.get("worker_origin") for r in selected))
        self.assertEqual(select_browser_reviews(rows+[law],{},2026,0,()),[])

    def test_retry_stalled_session_law_no_date_only(self):
        from unittest.mock import patch
        from datetime import timezone, timedelta
        from scanner.persistent_memory import pending_review_documents
        old=(datetime.now(timezone.utc)-timedelta(hours=7)).isoformat()
        law={"title":"Luật Nhà ở 2026","doc_number":"56/2026/QH16","doc_type":"Luật","status":"manual_review","verification_status":"manual_review","attempts":3,"last_checked":old}
        with patch("scanner.persistent_memory.load_review_queue",return_value={"https://luatvietnam.vn/law":law,"https://thuvienphapluat.vn/law":{**law,"last_error":"ACCESS_RESTRICTED: HTTP 403"},"https://example.gov.vn/other":{**law,"doc_type":"Nghị quyết"}}):
            rows=pending_review_documents(session_law_retry_hours=6)
            self.assertEqual([r["link"] for r in rows],["https://luatvietnam.vn/law"])
            self.assertEqual(pending_review_documents(),[])

    def test_worker_javascript_syntax_and_basic_parser(self):
        import shutil, subprocess
        node=shutil.which("node")
        if not node:self.skipTest("Node.js unavailable")
        script=r"""const vm=require("vm"),fs=require("fs");const c=vm.createContext({});vm.runInContext(fs.readFileSync("apps_script/WorkerA.gs","utf8"),c);const items=c.parse_(\x27<a href="/van-ban/101">Thông tư 101/2026/TT-BGDĐT sửa đổi chương trình giáo dục</a>\x27,"https://moet.gov.vn/van-ban/");if(items.length!==1||items[0].number!=="101/2026/TT-BGDĐT")throw Error("parser missed central document");if(c.public_("https://moet.gov.vn.evil.example/a"))throw Error("unsafe host");if(c.public_("https://moet.gov.vn/a?token=abc"))throw Error("secret query");"""
        subprocess.run([node,"-e",script.replace("\\x27","\x27")],check=True,capture_output=True,text=True)

    def test_duplicate_requires_existing_delivered_link(self):
        row={"link":"https://moet.gov.vn/a","choice":"Đã có văn bản – trùng","target":"https://moet.gov.vn/b"}
        reviews={row["link"]:{"doc_number":"101/2026/TT-BGDĐT","agency":"Bộ Giáo dục và Đào tạo","title":"Thông tư 101/2026/TT-BGDĐT"}}
        state={"documents":{},"urls":{}}
        with patch("scanner.worker_exchange._write_json") as write:
            self.assertIn("Chưa xác nhận trùng",manual_feedback(row,state,reviews))
            write.assert_not_called()
        self.assertEqual(state["urls"],{})

if __name__=="__main__":
    unittest.main()
