import tempfile
import unittest
from datetime import datetime, timezone, timedelta
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo

from scanner import persistent_memory as memory
from scanner.dispatch_lane import dispatch_review_lead, opaque_pdf_review_lead
from scanner.fast_lane import FastDelivery, prepare_fast_document
from scanner.pdf_completion import pdf_lane_view


SOURCE={"name":"Bộ Nội vụ","group":"Văn Bản TW","url":"https://moha.gov.vn/van-ban"}
URL="https://moha.gov.vn/van-ban/14443"
PDF="https://moha.gov.vn/files/vanban.pdf"
NUMBER="14443/BNV-CTL&BHXH"
TITLE="Công văn "+NUMBER+" về chế độ phụ cấp công vụ đối với viên chức cấp xã"


def sample():
    return {"title":TITLE,"doc_number":NUMBER,"doc_type":"Công văn","agency":"Bộ Nội vụ",
            "link":PDF,"source_url":URL,"attachment_url":PDF,"attachment_kind":"pdf",
            "header_evidence":True,"date_source":"document_first_page",
            "issue_date":datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).date().isoformat()}


class DispatchFastLaneTests(unittest.TestCase):
    def test_exact_dispatch_held_for_original(self):
        row=dispatch_review_lead({"title":TITLE,"link":URL},SOURCE)
        self.assertEqual(row["doc_number"],NUMBER)
        self.assertTrue(row["require_original_header"])
        self.assertIsNone(dispatch_review_lead({"title":"Triển khai "+TITLE,"link":URL},SOURCE))
        self.assertIsNone(dispatch_review_lead({"title":TITLE,"link":URL},{"name":"UBND tỉnh A","group":"Địa phương"}))

    def test_opaque_file_is_not_delivered_as_inferred_number(self):
        row=opaque_pdf_review_lead({"title":"Tải về","_direct_attachment_lead":True},PDF,SOURCE)
        self.assertTrue(row["deep_file"])
        self.assertEqual(row["doc_number"],"")
        self.assertIsNone(opaque_pdf_review_lead({"title":"Tải về"},PDF,SOURCE))

    def test_fast_path_requires_trustworthy_date(self):
        item=sample()
        doc=prepare_fast_document(SOURCE,item,{"items":{}})
        self.assertIsNotNone(doc)
        self.assertEqual(doc["doc_number"],NUMBER)
        self.assertEqual(doc["link"],PDF)
        for change in ({"date_source":"","header_evidence":False},
                       {"issue_date":"2020-01-01"},
                       {"title":"Dự thảo "+TITLE}):
            self.assertIsNone(prepare_fast_document(SOURCE,{**item,**change},{"items":{}}))
        self.assertIsNone(prepare_fast_document({"name":"UBND tỉnh A","group":"Địa phương"},item,{"items":{}}))

    def test_pdf_lanes_do_not_overlap(self):
        now=datetime.now(timezone.utc)
        queue={"items":{"new":{"origin":"discovery","first_discovered_at":now.isoformat()},
                        "old":{"origin":"discovery","first_discovered_at":(now-timedelta(days=2)).isoformat()},
                        "legacy":{"origin":"memory"}}}
        self.assertEqual(set(pdf_lane_view(queue,"fresh",now)["items"]),{"new"})
        self.assertEqual(set(pdf_lane_view(queue,"backlog",now)["items"]),{"old","legacy"})
        self.assertEqual(len(queue["items"]),3)


class ReceiptTests(unittest.TestCase):
    def test_exact_ack_does_not_remove_older_queue(self):
        doc={"identity":"id","link":PDF,"source_url":URL,"title":TITLE,"doc_number":NUMBER,"agency":"Bộ Nội vụ","category":"Công văn"}
        state={"documents":{},"urls":{}}
        with tempfile.TemporaryDirectory() as directory:
            base=Path(directory)
            with patch.object(memory,"EXPORT_QUEUE_PATH",base/"export.json"),patch.object(memory,"STATE_PATH",base/"state.json"),patch.object(memory,"REVIEW_QUEUE_PATH",base/"review.json"):
                older={"new_docs":[],"source_status":[{"name":"old"}]}
                package={"package_id":"fast-test","new_docs":[doc],"source_status":[],"review_docs":[],"review_updates":[]}
                memory.enqueue_sheets_export(older)
                memory.enqueue_sheets_export(package)
                with self.assertRaises(RuntimeError):
                    memory.acknowledge_sheets_exports(state,[package],package_id="missing")
                self.assertEqual(len(memory.load_sheets_export_queue()),2)
                memory.acknowledge_sheets_exports(state,[package],package_id="fast-test")
                self.assertIn("id",state["documents"])
                self.assertEqual(len(memory.load_sheets_export_queue()),1)
                self.assertEqual(memory.load_sheets_export_queue()[0]["source_status"],older["source_status"])

    def test_successful_fast_receipt_is_counted_only_once(self):
        import time
        state={"documents":{},"urls":{}}
        with patch("scanner.fast_lane.load_sheets_export_queue",return_value=[]),patch("scanner.fast_lane.enqueue_sheets_export") as enqueue,patch("scanner.fast_lane.check_receiver_version",return_value={"version":"15.16"}),patch("scanner.fast_lane.save_results_in_batches",return_value={"added":1}) as send,patch("scanner.fast_lane.acknowledge_sheets_exports") as ack,patch("scanner.fast_lane.record_document_trace"),patch("scanner.fast_lane.flush_document_trace"):
            lane=FastDelivery(state,memory.RunSeenIndex(),memory.RunSeenIndex(),{"items":{}},time.monotonic())
            self.assertEqual(len(lane.offer(SOURCE,{"items":[sample()]})),1)
            self.assertEqual(lane.offer(SOURCE,{"items":[sample()]}),[])
            self.assertEqual(enqueue.call_count,1)
            self.assertEqual(send.call_count,1)
            self.assertEqual(ack.call_count,1)
            self.assertFalse(send.call_args.kwargs["refresh_radar"])
            self.assertTrue(ack.call_args.kwargs["defer_radar"])
            self.assertEqual(lane.stats["added"],1)
            self.assertIsNotNone(lane.stats["first_ack_seconds"])

    def test_failed_receipt_preserves_retry_and_suppresses_duplicate(self):
        import time
        state={"documents":{},"urls":{}}
        with patch("scanner.fast_lane.load_sheets_export_queue",return_value=[]),patch("scanner.fast_lane.enqueue_sheets_export") as enqueue,patch("scanner.fast_lane.check_receiver_version",return_value={"version":"15.16"}),patch("scanner.fast_lane.save_results_in_batches",side_effect=RuntimeError("timeout")) as send,patch("scanner.fast_lane.acknowledge_sheets_exports") as ack,patch("scanner.fast_lane.record_document_trace"):
            seen=memory.RunSeenIndex()
            lane=FastDelivery(state,seen,memory.RunSeenIndex(),{"items":{}},time.monotonic())
            self.assertEqual(lane.offer(SOURCE,{"items":[sample()]}),[])
            self.assertEqual(lane.offer(SOURCE,{"items":[sample()]}),[])
            self.assertEqual(enqueue.call_count,1)
            self.assertEqual(send.call_count,1)
            ack.assert_not_called()
            self.assertEqual(state["documents"],{})
            self.assertEqual(lane.stats["failed_batches"],1)
            self.assertTrue(seen.contains("",PDF))


if __name__=="__main__":
    unittest.main()
