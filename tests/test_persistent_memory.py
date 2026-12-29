import json
import tempfile
import unittest
from datetime import datetime, timezone, timedelta
from pathlib import Path
from unittest.mock import patch

from scanner import persistent_memory as memory


class PersistentMemoryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.state = self.root / "seen_documents.json"
        self.history = self.root / "scan_history.json"
        self.review = self.root / "review_queue.json"
        self.export = self.root / "sheets_export_queue.json"
        self.source_retry = self.root / "source_retry_queue.json"
        self.sequence_audit = self.root / "sequence_audit_state.json"
        self.patches = [
            patch.object(memory, "STATE_PATH", self.state),
            patch.object(memory, "HISTORY_PATH", self.history),
            patch.object(memory, "REVIEW_QUEUE_PATH", self.review),
            patch.object(memory, "EXPORT_QUEUE_PATH", self.export),
            patch.object(memory, "SOURCE_RETRY_QUEUE_PATH", self.source_retry),
            patch.object(memory, "SEQUENCE_AUDIT_PATH", self.sequence_audit),
        ]
        for item in self.patches:
            item.start()

    def tearDown(self):
        for item in reversed(self.patches):
            item.stop()
        self.temp.cleanup()

    def test_batch_source_retry_matches_ordered_single_writes_with_one_io(self):
        now=datetime(2026,12,30,0,0,tzinfo=timezone.utc)
        prior={"version":1,"items":{},"opaque_metadata":{"preserve":True}}
        for i in range(205):
            url=f"https://example.gov.vn/old/{i}"
            prior["items"][url]={"url":url,"status":"recovered",
                "recovered_at":(now-timedelta(minutes=i+10)).isoformat()}
        url="https://example.gov.vn/list"
        prior["items"][url]={"url":url,"status":"retry_pending","attempts":4,
            "first_failed_at":"2026-12-27T00:00:00+00:00","worker_a":{"keep":1}}
        outcomes=[]
        for i in range(234):
            source={"url":f"https://example.gov.vn/doc/{i}","name":str(i)}
            result={"primary_access_ok":i%2==0,"items":[],"error":"TIMEOUT"}
            outcomes.append((source,result))
        outcomes.extend([
            ({"url":url},{"primary_access_ok":False,"fallback_used":True,"items":[{"title":"lead"}],"error":"CONNECTION"}),
            ({"url":url},{"primary_access_ok":True,"items":[]}),
            ({"url":url},{"primary_access_ok":False,"items":[],"error":"TIMEOUT"}),
            ({"url":"https://example.gov.vn/old/0"},{"primary_access_ok":True,"items":[]}),
        ])
        memory._write_json(self.source_retry,prior)
        for source,result in outcomes:
            expected_count=memory.record_source_scan_result(source,result,observed_at=now)
        expected=self.source_retry.read_bytes()
        memory._write_json(self.source_retry,prior)
        with patch.object(memory,"_read_json",wraps=memory._read_json) as read, \
             patch.object(memory,"_write_json",wraps=memory._write_json) as write:
            actual_count=memory.record_source_scan_results(outcomes,observed_at=now)
            self.assertEqual(read.call_count,1)
            self.assertEqual(write.call_count,1)
        self.assertEqual(actual_count,expected_count)
        self.assertEqual(self.source_retry.read_bytes(),expected)
        queue=json.loads(expected)
        self.assertEqual(queue["opaque_metadata"],{"preserve":True})
        self.assertEqual(queue["items"][url]["attempts"],1)
        self.assertEqual(queue["items"][url]["worker_a"],{"keep":1})
        self.assertLessEqual(sum(r.get("status")=="recovered" for r in queue["items"].values()),200)

    def test_batch_source_retry_no_partial_write_or_empty_write(self):
        memory._write_json(self.source_retry,{"version":1,"items":{}})
        baseline=self.source_retry.read_bytes()
        with patch.object(memory,"_write_json",wraps=memory._write_json) as write:
            self.assertEqual(memory.record_source_scan_results([]),0)
            with self.assertRaises(TypeError):
                memory.record_source_scan_results([
                    ({"url":"https://example.gov.vn/one"},{"primary_access_ok":False,"items":[]}),
                    ({"url":"https://example.gov.vn/two"},{"primary_access_ok":False,"items":None}),
                ])
            self.assertEqual(write.call_count,0)
        self.assertEqual(self.source_retry.read_bytes(),baseline)

    def test_received_audited_catalogue_alias_requires_exact_pdf_receipt(self):
        from scanner.pdf_completion import pdf_candidate_hints
        from scanner.deduplication import document_identity,document_url_key
        import copy
        ref="67/2026/TT-BYT"
        hints=pdf_candidate_hints()
        hint=hints[ref]; audit=hint["first_page_audit"]
        link=hint["url"]; url=hint["catalog_url"]; agency=audit["agency"]
        key=document_identity(ref,audit["title"],agency,link,"2026")
        row={"doc_number":ref,"agency":agency,"doc_type":"Thông tư","title":audit["title"],
             "link":link,"attachment_url":link,"date_source":"document_first_page",
             "document_date":audit["date"],"sheets_receipt":[ref,agency,link]}
        state={"documents":{key:row},"urls":{link:key}}
        with patch("scanner.pdf_completion.pdf_candidate_hints",return_value=hints):
            aliases=memory._received_audited_government_catalogue_urls(state,datetime(2027,1,15,tzinfo=timezone.utc))
            self.assertIn(document_url_key(url),aliases)
            index=memory.RunSeenIndex(state)
            self.assertTrue(index.contains("", "https://chinhphu.vn/?docid=220921&pageid=27160"))
            self.assertTrue(index.matches_received_audited_catalogue(url))
            self.assertFalse(index.contains("",url.replace("220921","220922")))
            self.assertEqual(list(state["urls"]),[link])
        for bad in ({"sheets_receipt":[]},{"document_date":"2026-12-27"},{"agency":"Bộ Tư pháp"},
                    {"date_source":"source_posted_date"},{"attachment_url":link+"?other=1"},{"doc_number":"68/2026/TT-BYT"}):
            with patch("scanner.pdf_completion.pdf_candidate_hints",return_value=hints):
                self.assertFalse(memory.RunSeenIndex({"documents":{key:{**row,**bad}}}).matches_received_audited_catalogue(url))
        for mode in ("bare","ambiguous","wrong_hash","triage_only","future"):
            changed=copy.deepcopy(hints)
            if mode=="bare": changed[ref].pop("first_page_audit")
            elif mode=="ambiguous": changed["999/2026/TT-BYT"]={**hint}
            elif mode=="wrong_hash": changed[ref]["sha256"]="wrong"
            elif mode=="triage_only": changed[ref]["triage_only"]=True
            else: changed[ref]["checked_at"]="2035-01-01"
            with patch("scanner.pdf_completion.pdf_candidate_hints",return_value=changed):
                self.assertFalse(memory.RunSeenIndex(state).matches_received_audited_catalogue(url))

    def test_audited_party_806_legacy_alias_preserves_exact_url_key(self):
        from scanner.deduplication import document_identity
        row={"agency":"LuatVietnam - Văn bản mới - Văn bản của Đảng","category":"Văn bản Đảng","doc_number":"Đang cập nhật","first_seen":"2026-11-28T05:43:23+00:00","last_seen":"2026-11-28T05:43:23+00:00","link":"https://luatvietnam.vn/hanh-chinh/quyet-dinh-806-qd-btctw-2026-sua-doi-thu-tuc-hanh-chinh-cua-dang-thuoc-quan-ly-cua-ban-to-chuc-trung-uong-456122-d11.html","title":"Quyết định 806-QĐ/BTCTW của Ban Tổ chức Ban Chấp hành Trung ương về việc sửa đổi thủ tục hành chính của Đảng thuộc phạm vi chức năng quản lý của Ban Tổ chức Trung ương"}
        old_key="url:"+row["link"]
        new_url="https://www.sav.gov.vn/vi/van-ban/2fa297c3-27bf-4ba5-d862-08df44792807"
        key=document_identity("806-QĐ/BTCTW",row["title"],"Ban Tổ chức Trung ương",new_url,"2026")
        state={"documents":{old_key:row},"urls":{row["link"]:old_key}}
        self.assertTrue(memory.RunSeenIndex(state).contains(key,new_url))
        self.assertEqual(list(state["documents"]),[old_key])
        self.assertEqual(row["doc_number"],"Đang cập nhật")
        for change in ({"title":"Một văn bản viện dẫn 806-QĐ/BTCTW"},{"link":"https://example.gov.vn/old"},
                       {"doc_number":"807-QĐ/BTCTW"},{"agency":"Bộ Nội vụ"},{"first_seen":"2026-11-29T05:43:23+00:00"}):
            self.assertFalse(memory.RunSeenIndex({"documents":{old_key:{**row,**change}}}).contains(key,new_url))
        other=document_identity("807-QĐ/BTCTW",row["title"],"Ban Tổ chức Trung ương",new_url,"2026")
        self.assertFalse(memory.RunSeenIndex(state).contains(other,new_url))

    def test_source_audit_preserves_observed_time_instead_of_batch_completion(self):
        source={"url":"https://example.gov.vn/van-ban","name":"Fixture"}
        observed=datetime(2026,12,25,10,0,tzinfo=timezone.utc)
        memory.record_source_scan_result(source,{"primary_access_ok":False,"error":"TIMEOUT"},observed_at=observed)
        self.assertEqual(memory.load_source_retry_queue()[source["url"]]["last_failed_at"],observed.isoformat(timespec="seconds"))
        later=observed+timedelta(minutes=5)
        memory.record_source_scan_result(source,{"primary_access_ok":True},observed_at=later)
        row=memory.load_source_retry_queue()[source["url"]]
        self.assertEqual(row["recovered_at"],later.isoformat(timespec="seconds"))
        self.assertEqual(row["status"],"recovered")

    def test_sequence_audit_persists_no_result_and_retry_after(self):
        row=memory.record_sequence_audit_result("414/2026/NĐ-CP","no_result",retry_days=7,
                                                detail="Chưa thấy nguồn chính thức")
        loaded=memory.load_sequence_audit_state()
        self.assertEqual(loaded["references"]["414/2026/NĐ-CP"]["status"],"no_result")
        self.assertEqual(loaded["references"]["414/2026/NĐ-CP"]["attempts"],1)
        self.assertTrue(row["retry_after"])

    def test_sequence_audit_increments_attempts_without_losing_status(self):
        memory.record_sequence_audit_result("414/2026/NĐ-CP","error",retry_days=1)
        row=memory.record_sequence_audit_result("414/2026/NĐ-CP","found",retry_days=30)
        self.assertEqual(row["status"],"found")
        self.assertEqual(row["attempts"],2)

    def test_state_is_valid_json_after_write(self):
        state = memory.load_state()
        state["documents"]["id-1"] = {"title": "Văn bản thử nghiệm"}
        memory._write_json(memory.STATE_PATH, state)
        loaded = json.loads(self.state.read_text(encoding="utf-8"))
        self.assertIn("id-1", loaded["documents"])

    def test_review_queue_keeps_one_record_per_canonical_url(self):
        count = memory.enqueue_review_documents([
            {"link": "https://example.gov.vn/a?utm_source=x", "title": "Văn bản A"},
            {"link": "https://example.gov.vn/a", "title": "Văn bản A cập nhật"},
        ])
        queue = memory.load_review_queue()
        self.assertEqual(count, 1)
        self.assertEqual(len(queue), 1)
        self.assertEqual(next(iter(queue.values()))["title"], "Văn bản A cập nhật")

    def test_review_verification_status_is_not_reset_by_next_scan(self):
        memory.enqueue_review_documents([{"link":"https://example.gov.vn/a","title":"Văn bản A"}])
        memory.update_review_document("https://example.gov.vn/a",{
            "verification_status":"date_found","status":"verified_included","document_date":"2026-11-10"
        })
        memory.enqueue_review_documents([{"link":"https://example.gov.vn/a","title":"Văn bản A"}])
        row=memory.load_review_queue()["https://example.gov.vn/a"]
        self.assertEqual(row["status"],"verified_included")
        self.assertEqual(row["verification_status"],"date_found")

    def test_verified_date_evidence_is_not_overwritten_by_undated_rescan(self):
        link="https://example.gov.vn/a"
        memory.enqueue_review_documents([{"link":link,"title":"Kết luận số 123-KL/TW","date_basis":"unknown"}])
        memory.update_review_document(link,{
            "verification_status":"date_found","status":"verified_included",
            "verified_date":"2026-11-13","date_basis":"issue_date_detail",
            "date_evidence":"Ngày ban hành: 13/11/2026"
        })
        memory.enqueue_review_documents([{"link":link,"title":"Kết luận số 123-KL/TW","date_basis":"unknown"}])
        row=memory.load_review_queue()[link]
        self.assertEqual(row["status"],"verified_included")
        self.assertEqual(row["verified_date"],"2026-11-13")
        self.assertEqual(row["date_basis"],"issue_date_detail")
        self.assertEqual(row["date_evidence"],"Ngày ban hành: 13/11/2026")

    def test_browser_hint_does_not_overwrite_verified_review(self):
        link="https://example.gov.vn/a"
        memory.enqueue_review_documents([{"link":link,"title":"Thông tư 101/2026/TT-BGDĐT sửa đổi chương trình giáo dục","doc_number":"101/2026/TT-BGDĐT","verified_date":"2026-11-26","date_basis":"issue_date_attachment","date_source":"document_first_page"}])
        memory.enqueue_review_documents([{"link":link,"title":"101/2026/TT-BGD","doc_number":"101/2026/TT-BGD","worker_origin":"Browser B","worker_inbox_id":"B-example","date_basis":"unknown"}])
        row=memory.load_review_queue()[link]
        self.assertEqual(row["doc_number"],"101/2026/TT-BGDĐT")
        self.assertIn("sửa đổi chương trình",row["title"])
        self.assertEqual(row["date_basis"],"issue_date_attachment")
        self.assertEqual(row["worker_inbox_id"],"B-example")

    def test_review_queue_prioritizes_flagged_official_documents(self):
        normal="https://example.gov.vn/normal"
        urgent="https://xaydungchinhsach.chinhphu.vn/urgent"
        memory.enqueue_review_documents([
            {"link":normal,"title":"Văn bản thông thường","doc_number":"1/2026/NĐ-CP"},
            {"link":urgent,"title":"Văn bản chính thức cần xác minh","doc_number":"414/2026/NĐ-CP",
             "verification_priority":100},
        ])
        selected=memory.pending_review_documents(limit=1)
        self.assertEqual(selected[0]["link"],urgent)

    def test_pending_review_documents_limits_retries(self):
        memory.enqueue_review_documents([
            {"link":"https://example.gov.vn/a","title":"A"},
            {"link":"https://example.gov.vn/b","title":"B"},
        ])
        memory.update_review_document("https://example.gov.vn/b",{
            "status":"manual_review","attempts":3
        })
        self.assertEqual([r["link"] for r in memory.pending_review_documents(limit=10,max_attempts=3)],
                         ["https://example.gov.vn/a"])

    def test_delivery_receipt_marks_original_review_url_before_queue_clear(self):
        page="https://example.gov.vn/doc/1"
        attachment="https://example.gov.vn/file/1.pdf"
        memory.enqueue_review_documents([{"link":page,"title":"Thông tư 1/2026/TT-BYT"}])
        doc={"identity":"test-1","link":attachment,"source_url":page,
             "title":"Thông tư 1/2026/TT-BYT","doc_number":"1/2026/TT-BYT",
             "agency":"Bộ Y tế","category":"Văn bản quy phạm pháp luật",
             "date_basis":"issue_date_detail"}
        memory.enqueue_sheets_export({"new_docs":[doc]})
        payloads=memory.load_sheets_export_queue()
        with patch.object(memory,"update_review_document",side_effect=RuntimeError("review write failed")):
            with self.assertRaises(RuntimeError):
                memory.acknowledge_sheets_exports(memory.load_state(),payloads)
        self.assertEqual(len(memory.load_sheets_export_queue()),1)
        memory.acknowledge_sheets_exports(memory.load_state(),payloads)
        self.assertTrue(memory.load_review_queue()[page]["exported_to_sheets"])
        self.assertEqual(memory.load_sheets_export_queue(),[])
        self.assertTrue(memory.RunSeenIndex(memory.load_state()).contains("test-1",page))

    def test_filtered_review_status_survives_rediscovery(self):
        page="https://example.gov.vn/doc/2"
        memory.enqueue_review_documents([{"link":page,"title":"Bài tin"}])
        memory.update_review_document(page,{"status":"excluded_by_filter","verification_status":"excluded_by_filter"})
        memory.enqueue_review_documents([{"link":page,"title":"Bài tin"}])
        self.assertEqual(memory.load_review_queue()[page]["status"],"excluded_by_filter")

    def test_export_queue_survives_until_explicit_clear(self):
        memory.enqueue_sheets_export({"new_docs": [{"link": "https://example.gov.vn/a"}]})
        self.assertEqual(len(memory.load_sheets_export_queue()), 1)
        memory.clear_sheets_export_queue()
        self.assertEqual(memory.load_sheets_export_queue(), [])



    def test_failed_source_is_queued_and_marked_recovered_after_success(self):
        source = {"name":"Cổng A","url":"https://example.gov.vn/list","group":"Văn Bản TW"}
        pending = memory.record_source_scan_result(source, {
            "error":"HTTP 503","status":"Lỗi: HTTP","http_status":503,"items":[{"title":"Nghị định 1/2026/NĐ-CP"}]
        })
        self.assertEqual(pending, 1)
        rows = memory.pending_source_retries()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["last_items_collected"], 1)
        pending = memory.record_source_scan_result(source, {
            "error":"","status":"Hoạt động","http_status":200,"items":[]
        })
        self.assertEqual(pending, 0)
        self.assertEqual(memory.pending_source_retries(), [])
        self.assertEqual(memory.load_source_retry_queue()["https://example.gov.vn/list"]["status"], "recovered")
        # A new failure after recovery starts a fresh backoff streak.
        memory.record_source_scan_result(source, {
            "error":"HTTP 403","status":"Lỗi: HTTP","http_status":403,"items":[]
        })
        row = memory.load_source_retry_queue()["https://example.gov.vn/list"]
        self.assertEqual(row["attempts"], 1)


    def test_run_seen_index_blocks_same_identity_from_second_source(self):
        index = memory.RunSeenIndex()
        identity = "number:123/2026/TT-BTC|issuer:TT-BTC|locality:"
        index.add(identity, "https://a.gov.vn/doc/123")
        self.assertTrue(index.contains(identity, "https://b.gov.vn/doc/123"))
        self.assertTrue(index.contains("", "https://a.gov.vn/doc/123"))
        self.assertFalse(index.contains("number:456/2026/TT-BTC", "https://c.gov.vn/doc/456"))

    def test_document_url_aliases_and_pdf_are_deduplicated(self):
        index=memory.RunSeenIndex()
        original="https://chinhphu.vn/?pageid=27160&docid=220421&classid=1"
        alternate="https://vanban.chinhphu.vn/?docid=220421&pageid=27160&orggroupid=2"
        pdf="https://cdn.example.gov.vn/414.pdf"
        index.add("first",original,pdf)
        self.assertTrue(index.contains("different",alternate))
        self.assertTrue(index.contains("different",pdf))
        self.assertFalse(index.contains("different","https://vanban.chinhphu.vn/?pageid=27160&docid=220422"))

    def test_government_alias_rejects_ambiguous_query_and_non_detail_path(self):
        from scanner.deduplication import document_url_key
        good="https://chinhphu.vn/?pageid=27160&docid=220421"
        for ambiguous in (
            "https://chinhphu.vn/?pageid=27160&docid=220422&docid=220421",
            "https://chinhphu.vn/other?pageid=27160&docid=220421",
            "https://chinhphu.vn:8080/?pageid=27160&docid=220421",
        ):
            self.assertNotEqual(document_url_key(good),document_url_key(ambiguous))

    def test_run_seen_index_uses_canonical_urls(self):
        index = memory.RunSeenIndex()
        index.add("id-1", "https://example.gov.vn/doc?utm_source=one")
        self.assertTrue(index.contains("different-id", "https://example.gov.vn/doc?utm_source=two"))


    def test_source_retry_backoff_defers_until_due_then_retries(self):
        now = datetime(2026, 11, 28, 12, 0, tzinfo=timezone.utc)
        recent_url = "https://recent.gov.vn/list"
        overdue_url = "https://overdue.gov.vn/list"
        memory._write_json(memory.SOURCE_RETRY_QUEUE_PATH, {
            "version": 1,
            "items": {
                recent_url: {
                    "status": "retry_pending", "attempts": 3,
                    "last_failed_at": (now - timedelta(minutes=20)).isoformat()
                },
                overdue_url: {
                    "status": "retry_pending", "attempts": 3,
                    "last_failed_at": (now - timedelta(minutes=40)).isoformat()
                }
            }
        })
        sources = [
            {"name": "Recent", "url": recent_url},
            {"name": "Overdue", "url": overdue_url},
            {"name": "New", "url": "https://new.gov.vn/list"},
        ]

        due, deferred = memory.filter_sources_due_for_retry(sources, now=now)

        self.assertEqual([row["name"] for row in due], ["Overdue", "New"])
        self.assertEqual([row["name"] for row in deferred], ["Recent"])
        self.assertEqual(deferred[0]["retry_delay_minutes"], 30)

    def test_sustained_noncore_404_daily_probe_preserves_other_sources(self):
        now=datetime(2026,12,29,16,0,tzinfo=timezone.utc)
        base={"status":"retry_pending","attempts":10,"http_status":404,"last_error":"HTTP: Website trả HTTP 404",
              "first_failed_at":(now-timedelta(hours=52)).isoformat(),
              "last_failed_at":(now-timedelta(hours=8)).isoformat(),
              "primary_access_ok":False,"fallback_used":False,"last_items_collected":0}
        cases={
            "stale":base,
            "core":base,
            "few":{**base,"attempts":5},
            "short":{**base,"first_failed_at":(now-timedelta(hours=10)).isoformat()},
            "fallback":{**base,"fallback_used":True},
            "items":{**base,"last_items_collected":2},
            "unknown":{**base,"first_failed_at":"bad"},
            "healthy":{**base,"status":"recovered"},
            "503":{**base,"http_status":503,"last_error":"HTTP: Website trả HTTP 503"}
        }
        sources=[{"name":name,"url":"https://example.gov.vn/"+name} for name in cases]
        memory._write_json(memory.SOURCE_RETRY_QUEUE_PATH,{"version":1,"items":{row["url"]:cases[row["name"]] for row in sources}})
        core=["https://example.gov.vn/core"]
        due,deferred=memory.filter_sources_due_for_retry(sources,now=now,priority_retry_urls=core)
        self.assertEqual([row["name"] for row in deferred],["stale"])
        self.assertEqual(deferred[0]["retry_delay_minutes"],1440)
        self.assertEqual({row["name"] for row in due},set(cases)-{"stale"})
        due,deferred=memory.filter_sources_due_for_retry(sources,now=now+timedelta(hours=16),priority_retry_urls=core)
        self.assertEqual(len(due),len(sources))
        self.assertEqual(deferred,[])
        # A scan deferral does not set status recovered or delete the retry record.
        self.assertEqual(memory.load_source_retry_queue()["https://example.gov.vn/stale"]["status"],"retry_pending")


    def test_http_403_uses_24_hour_cooldown(self):
        now = datetime(2026, 11, 29, 12, 0, tzinfo=timezone.utc)
        url = "https://blocked.gov.vn/list"
        memory._write_json(memory.SOURCE_RETRY_QUEUE_PATH, {
            "version": 1,
            "items": {url: {
                "status": "retry_pending", "attempts": 1100, "http_status": 403,
                "last_error": "HTTP: Website trả HTTP 403",
                "last_failed_at": (now - timedelta(hours=12)).isoformat()
            }}
        })
        due, deferred = memory.filter_sources_due_for_retry(
            [{"name": "Blocked", "url": url}], now=now
        )
        self.assertEqual(due, [])
        self.assertEqual(deferred[0]["retry_delay_minutes"], 1440)

    def test_ssl_failure_uses_12_hour_cooldown(self):
        now = datetime(2026, 11, 29, 12, 0, tzinfo=timezone.utc)
        url = "https://ssl.gov.vn/list"
        memory._write_json(memory.SOURCE_RETRY_QUEUE_PATH, {
            "version": 1,
            "items": {url: {
                "status": "retry_pending", "attempts": 20,
                "last_error": "SSL: certificate verify failed",
                "last_failed_at": (now - timedelta(hours=6)).isoformat()
            }}
        })
        due, deferred = memory.filter_sources_due_for_retry(
            [{"name": "SSL", "url": url}], now=now
        )
        self.assertEqual(due, [])
        self.assertEqual(deferred[0]["retry_delay_minutes"], 720)

    def test_legacy_wrapped_read_timeout_uses_timeout_backoff(self):
        now = datetime(2026, 11, 29, 12, 0, tzinfo=timezone.utc)
        url = "https://timeout.gov.vn/list"
        memory._write_json(memory.SOURCE_RETRY_QUEUE_PATH, {
            "version": 1,
            "items": {url: {
                "status": "retry_pending", "attempts": 20,
                "last_error": "CONNECTION: ReadTimeoutError from urllib3",
                "last_failed_at": (now - timedelta(hours=2)).isoformat(),
                "browser_attempted": True,
                "browser_status": "error:TimeoutError",
                "primary_access_ok": False,
            }}
        })
        due, deferred = memory.filter_sources_due_for_retry(
            [{"name": "Timeout", "url": url}], now=now
        )
        self.assertEqual(due, [])
        self.assertEqual(deferred[0]["retry_delay_minutes"], 180)
        self.assertIn("ReadTimeoutError", deferred[0]["last_error"])
        self.assertTrue(deferred[0]["browser_attempted"])
        self.assertFalse(deferred[0]["primary_access_ok"])

    def test_core_transient_timeouts_retry_early_without_relaxing_other_cooldowns(self):
        now = datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc)
        cases = [
            ("fresh", 1, "TIMEOUT: read timed out", None, 15),
            ("second", 2, "TIMEOUT: read timed out", None, 30),
            ("third", 3, "TIMEOUT: read timed out", None, 60),
            ("fourth", 4, "TIMEOUT: read timed out", None, 120),
            ("persistent", 10, "TIMEOUT: read timed out", None, 180),
            ("ordinary", 1, "TIMEOUT: read timed out", None, 180),
            ("wrapped", 1, "CONNECTION: reset; CHROMIUM: TimeoutError", None, 180),
            ("connection", 1, "CONNECTION: reset", None, 360),
            ("blocked", 1, "TIMEOUT: read timed out; HTTP 403", 403, 1440),
            ("proxy", 1, "TIMEOUT: read timed out", 407, 1440),
            ("limited", 1, "TIMEOUT: read timed out; HTTP 429", 429, 360),
            ("ssl", 1, "SSL: certificate verify failed", None, 720),
        ]
        sources = [{"name": name, "url": "https://example.gov.vn/" + name}
                   for name, *_ in cases]
        core_urls = [row["url"] for row in sources if row["name"] != "ordinary"]
        memory._write_json(memory.SOURCE_RETRY_QUEUE_PATH, {
            "version": 1,
            "items": {
                row["url"]: {"status": "retry_pending", "attempts": attempts,
                             "last_error": error, "http_status": status,
                             "last_failed_at": now.isoformat()}
                for row, (_, attempts, error, status, _) in zip(sources, cases)
            },
        })
        due, deferred = memory.filter_sources_due_for_retry(
            sources, now=now + timedelta(minutes=14), priority_retry_urls=core_urls
        )
        self.assertEqual(due, [])
        self.assertEqual({row["name"]: row["retry_delay_minutes"] for row in deferred},
                         {name: delay for name, _, _, _, delay in cases})
        due, deferred = memory.filter_sources_due_for_retry(
            sources, now=now + timedelta(minutes=15), priority_retry_urls=core_urls
        )
        self.assertEqual([row["name"] for row in due], ["fresh"])
        self.assertEqual(len(deferred), len(cases) - 1)

    def test_invalid_retry_timestamp_does_not_block_source_forever(self):
        url = "https://legacy.gov.vn/list"
        memory._write_json(memory.SOURCE_RETRY_QUEUE_PATH, {
            "version": 1,
            "items": {url: {"status": "retry_pending", "attempts": 100, "last_failed_at": "bad-date"}}
        })
        due, deferred = memory.filter_sources_due_for_retry(
            [{"name": "Legacy", "url": url}],
            now=datetime(2026, 11, 28, 12, 0, tzinfo=timezone.utc)
        )
        self.assertEqual(len(due), 1)
        self.assertEqual(deferred, [])


if __name__ == "__main__":
    unittest.main()
