import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from scanner import persistent_memory as memory
from scanner.export_lane import enqueue_scan_exports, drain_fresh, is_fresh_package


class FreshExportTests(unittest.TestCase):
    def test_radar_metadata_timeout_uses_only_existing_budget(self):
        from scanner.export_lane import legacy_request_timeout
        radar={"new_docs":[],"review_docs":[{"link":"review"}],"review_updates":[{"link":"review"}],"refresh_radar":True}
        self.assertEqual(legacy_request_timeout(radar,60),40)
        self.assertEqual(legacy_request_timeout(radar,50),35)
        self.assertEqual(legacy_request_timeout(radar,39),24)
        self.assertEqual(legacy_request_timeout(radar,30),20)
        self.assertEqual(legacy_request_timeout(radar,9.8),9)
        self.assertEqual(legacy_request_timeout(radar,1.9),1)
        for ordinary in ({**radar,"refresh_radar":False},{**radar,"refresh_radar":"true"},{**radar,"new_docs":[self.doc(1)]},{"new_docs":[],"review_docs":[{"link":"other"}]}):
            self.assertEqual(legacy_request_timeout(ordinary,60),20)
            self.assertEqual(legacy_request_timeout(ordinary,7),7)


    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        root = Path(self.dir.name)
        for name, file in (("EXPORT_QUEUE_PATH","exports.json"),("STATE_PATH","seen.json"),("REVIEW_QUEUE_PATH","reviews.json")):
            p = patch.object(memory,name,root/file)
            p.start()
            self.addCleanup(p.stop)
        p = patch("scanner.export_lane.record_document_trace")
        p.start()
        self.addCleanup(p.stop)

    def doc(self, i):
        return {"identity":f"id-{i}","link":f"https://chinhphu.vn/doc/{i}",
                "title":f"Quy định chính sách số {i}", "doc_type":"Thông tư", "doc_number":f"{i}/2026/TT-BTC",
                "agency":"Bộ Tài chính", "category":"Văn bản quy phạm pháp luật"}

    def test_split_keeps_metadata_in_fifo(self):
        enqueue_scan_exports({"new_docs":[self.doc(1),self.doc(2)],"source_status":[{"url":"old"}]},batch_size=1)
        queue=memory.load_sheets_export_queue()
        self.assertEqual(len(queue),3)
        self.assertTrue(is_fresh_package(queue[0]))
        self.assertTrue(is_fresh_package(queue[1]))
        self.assertEqual(queue[2]["source_status"],[{"url":"old"}])
        self.assertEqual(len({x["package_id"] for x in queue[:2]}),2)

    def test_failed_old_package_does_not_block_new_documents(self):
        memory.enqueue_sheets_export({"new_docs":[self.doc(1)],"source_status":[{"url":"old"}]})
        enqueue_scan_exports({"new_docs":[self.doc(2)],"review_updates":[{"link":"review"}]})
        with patch("scanner.export_lane.save_results_in_batches",return_value={"added":1}) as send:
            result=drain_fresh(memory.load_state(),{},deadline=100,clock=lambda:0)
        self.assertEqual(result["confirmed"],1)
        self.assertEqual(send.call_args.args[0],[self.doc(2)])
        queue=memory.load_sheets_export_queue()
        self.assertEqual(len(queue),2)
        self.assertEqual(queue[0]["new_docs"],[self.doc(1)])
        self.assertEqual(queue[1]["review_updates"],[{"link":"review"}])
        self.assertTrue(queue[1]["refresh_radar"])
        self.assertFalse(send.call_args.kwargs["refresh_radar"])
        self.assertIn("id-2",memory.load_state()["documents"])

    def test_failed_fresh_batch_retained_but_next_acked(self):
        enqueue_scan_exports({"new_docs":[self.doc(1),self.doc(2)]},batch_size=1)
        with patch("scanner.export_lane.save_results_in_batches",side_effect=[RuntimeError("network"),{"added":1}]):
            result=drain_fresh(memory.load_state(),{},deadline=100,clock=lambda:0)
        self.assertEqual((result["failed"],result["confirmed"]),(1,1))
        queue=memory.load_sheets_export_queue()
        self.assertEqual(len(queue),2)
        self.assertTrue(queue[-1]["radar_only"])
        self.assertEqual(len(memory.load_state()["documents"]),1)

    def test_urgent_retry_preserves_metadata_and_failed_fast_batch(self):
        memory.enqueue_sheets_export({"package_id":"fast-1","new_docs":[self.doc(1)]})
        memory.enqueue_sheets_export({"package_id":"fast-2","new_docs":[self.doc(2)],"review_updates":[{"link":"review"}]})
        with patch("scanner.export_lane.save_results_in_batches",side_effect=[TimeoutError(),{"added":1}]) as send:
            for expected in (0,1,0):
                stats=drain_fresh(memory.load_state(),{},deadline=100,clock=lambda:0)
                self.assertEqual(stats["confirmed"],expected)
        self.assertEqual(send.call_count,2)
        self.assertEqual([p["package_id"] for p in memory.load_sheets_export_queue()],["fast-2","radar-refresh"])

    def test_expired_budget_sends_nothing(self):
        enqueue_scan_exports({"new_docs":[self.doc(1)]})
        with patch("scanner.export_lane.save_results_in_batches") as send:
            drain_fresh(memory.load_state(),{},deadline=1,clock=lambda:0)
            send.assert_not_called()
        self.assertEqual(len(memory.load_sheets_export_queue()),1)

    def test_lost_first_response_then_visible_retry_is_not_counted_as_new(self):
        # Reproduce 28 Dec: first send wrote seven records but no valid reply.
        # Retry must retain explicit zero added, while reporting 7 exact
        # readbacks and acknowledging the durable queue only after audit.
        documents=[self.doc(i) for i in range(1,8)]
        enqueue_scan_exports({"new_docs":documents})
        confirmed={"status":"saved","added":0,"skipped_duplicates":7}
        readback={"status":"delivery_audit","results":[
            {"identity":doc["identity"],"link":doc["link"],"status":"visible"} for doc in documents]}
        with patch("scanner.sheets._post",side_effect=[RuntimeError("lost response"),confirmed]) as send, \
             patch("scanner.delivery_reconciliation._post",return_value=readback) as audit:
            result=drain_fresh(memory.load_state(),{"delivery_audit":1},deadline=100,clock=lambda:0)
            self.assertEqual(result["failed"],1)
            self.assertEqual(result["acknowledged_docs"],0)
            self.assertEqual(len(memory.load_sheets_export_queue()),1)
            audit.assert_not_called()
            result=drain_fresh(memory.load_state(),{"delivery_audit":1},deadline=100,clock=lambda:0)
        self.assertEqual(result["added"],0)
        self.assertEqual(result["acknowledged_docs"],7)
        self.assertEqual(result["visible_docs"],7)
        self.assertEqual(result["visible_without_added_min"],7)
        self.assertEqual(result["archived_docs"],0)
        self.assertEqual(result["alias_visible_docs"],0)
        self.assertEqual(result["unaudited_docs"],0)
        self.assertEqual(send.call_count,2)
        audit.assert_called_once()
        queue=memory.load_sheets_export_queue()
        self.assertEqual(len(queue),1)
        self.assertTrue(queue[0]["radar_only"])
        self.assertEqual(len(memory.load_state()["documents"]),7)

    def test_standalone_radar_coalesces_into_next_normal_metadata(self):
        from scanner import sheets
        enqueue_scan_exports({"new_docs":[self.doc(1),self.doc(2)]},batch_size=1)
        with patch("scanner.export_lane.save_results_in_batches",return_value={"added":1}) as send:
            self.assertEqual(drain_fresh(memory.load_state(),{},deadline=100,clock=lambda:0)["confirmed"],2)
        self.assertEqual(send.call_count,2)
        self.assertTrue(all(call.kwargs["refresh_radar"] is False for call in send.call_args_list))
        self.assertEqual(len(memory.load_sheets_export_queue()),1)
        self.assertTrue(memory.load_sheets_export_queue()[0]["radar_only"])
        enqueue_scan_exports({"new_docs":[],"source_status":[{"url":"one"}]})
        enqueue_scan_exports({"new_docs":[],"source_status":[{"url":"two"}]})
        queue=memory.load_sheets_export_queue()
        self.assertEqual([p["source_status"][0]["url"] for p in queue],["one","two"])
        self.assertTrue(queue[0]["refresh_radar"])
        self.assertNotIn("refresh_radar",queue[1])
        with patch("scanner.sheets._post",side_effect=RuntimeError("lost metadata response")):
            with self.assertRaises(RuntimeError):
                sheets.save_results_in_batches([],queue[0]["source_status"],receiver={},refresh_radar=True)
        self.assertEqual(memory.load_sheets_export_queue(),queue)
        with patch("scanner.sheets._post",return_value={"status":"saved","added":0}) as post:
            r=sheets.save_results_in_batches([],queue[0]["source_status"],receiver={},refresh_radar=True)
            self.assertTrue(post.call_args.args[0]["refresh_radar"])
        self.assertEqual(r["acknowledged_docs"],0)
        memory.acknowledge_sheets_exports(memory.load_state(),[queue[0]],prefix_count=1)
        self.assertEqual(memory.load_sheets_export_queue(),queue[1:])

    def test_failed_atomic_removal_retains_document_package(self):
        enqueue_scan_exports({"new_docs":[self.doc(1)]})
        before=memory.load_sheets_export_queue()
        original=memory._write_json
        def fail_queue(path,value):
            if path==memory.EXPORT_QUEUE_PATH:
                raise OSError("queue publish failed")
            return original(path,value)
        with patch("scanner.export_lane.save_results_in_batches",return_value={"added":1}), patch.object(memory,"_write_json",side_effect=fail_queue):
            result=drain_fresh(memory.load_state(),{},deadline=100,clock=lambda:0)
        self.assertEqual(result["confirmed"],0)
        self.assertEqual(memory.load_sheets_export_queue(),before)

    def test_standalone_marker_success_does_not_count_as_document(self):
        from scanner import sheets
        enqueue_scan_exports({"new_docs":[self.doc(1)]})
        with patch("scanner.export_lane.save_results_in_batches",return_value={"added":1}):
            drain_fresh(memory.load_state(),{},deadline=100,clock=lambda:0)
        payload=memory.load_sheets_export_queue()[0]
        self.assertTrue(payload["radar_only"])
        with patch("scanner.sheets._post",return_value={"status":"saved","added":0}) as post, patch("scanner.delivery_reconciliation.audit") as audit:
            result=sheets.save_results_in_batches([],[],receiver={"delivery_audit":1},refresh_radar=payload["refresh_radar"])
        self.assertTrue(post.call_args.args[0]["refresh_radar"])
        audit.assert_not_called()
        self.assertEqual(result["acknowledged_docs"],0)
        memory.acknowledge_sheets_exports(memory.load_state(),[payload],prefix_count=1)
        self.assertEqual(memory.load_sheets_export_queue(),[])

    def test_default_and_explicit_batch_refresh(self):
        from scanner import sheets
        docs=[self.doc(1),self.doc(2)]
        for setting,expected in ((None,[False,True]),(False,[False,False]),(True,[False,True])):
            with patch("scanner.sheets._post",return_value={"status":"saved","added":1,"skipped_duplicates":0}) as post:
                result=sheets.save_results_in_batches(docs,[],1,receiver={},refresh_radar=setting)
            self.assertEqual([call.args[0]["refresh_radar"] for call in post.call_args_list],expected)
            self.assertEqual(result["acknowledged_docs"],2)
        with patch("scanner.sheets._post",return_value={"status":"saved","added":0}) as post:
            sheets.save_results_in_batches([],[],receiver={})
        self.assertFalse(post.call_args.args[0]["refresh_radar"])
