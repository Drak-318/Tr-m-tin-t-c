import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch
from scripts.drain_delivery import drain_urgent
from scanner.pdf_completion import eligible_ready_delivery

class UrgentPdfDeliveryTests(unittest.TestCase):
    def test_ready_pdfs_drain_without_fresh_package_or_network_search(self):
        q={"items":{str(i):{"status":"ready"} for i in range(6)}}
        with patch("scripts.drain_delivery.check_receiver_version",return_value={"version":"15.17","pdf_backlog_snapshot":1}) as health, \
             patch("scripts.drain_delivery.process_queue",return_value={"delivery_attempted":4,"delivered":4}) as process, \
             patch("scanner.export_lane.drain_fresh") as fresh, \
             patch("scanner.pdf_backlog_report.publish_snapshot",return_value=True) as snapshot, \
             patch("scripts.drain_delivery.flush_document_trace"):
            drain_urgent({},[],q)
            health.assert_called_once_with(timeout=10)
            fresh.assert_not_called()
            self.assertEqual(process.call_args.kwargs["limit"],0)
            self.assertEqual(process.call_args.kwargs["delivery_limit"],4)
            snapshot.assert_called_once_with(q,{"version":"15.17","pdf_backlog_snapshot":1},timeout=12)

    def test_unacknowledged_fresh_batch_still_has_priority(self):
        fresh={"package_id":"fast-1","new_docs":[{"identity":"id","link":"https://example.gov.vn/doc"}]}
        q={"items":{"a":{"status":"ready"}}}
        with patch("scripts.drain_delivery.check_receiver_version",return_value={"version":"15.17"}), \
             patch("scanner.export_lane.drain_fresh",return_value={"failed":1}), \
             patch("scripts.drain_delivery.load_sheets_export_queue",return_value=[fresh]), \
             patch("scripts.drain_delivery.process_queue") as process, \
             patch("scripts.drain_delivery.flush_document_trace"):
            drain_urgent({},[fresh],q)
            process.assert_not_called()

    def test_fresh_acknowledgement_then_smaller_ready_batch(self):
        fresh={"package_id":"fast-1","new_docs":[{"identity":"id","link":"https://example.gov.vn/doc"}]}
        q={"items":{str(i):{"status":"ready"} for i in range(6)}}
        with patch("scripts.drain_delivery.check_receiver_version",return_value={"version":"15.17"}), \
             patch("scanner.export_lane.drain_fresh",return_value={"confirmed":1}), \
             patch("scripts.drain_delivery.load_sheets_export_queue",return_value=[]), \
             patch("scripts.drain_delivery.process_queue",return_value={"delivery_attempted":0}) as process, \
             patch("scripts.drain_delivery.flush_document_trace"):
            drain_urgent({},[fresh],q)
            self.assertEqual(process.call_args.kwargs["delivery_limit"],2)

    def test_conflict_remains_blocked_even_after_cooldown_without_new_repair(self):
        now=datetime(2026,12,24,tzinfo=timezone.utc)
        q={"items":{"a":{"status":"ready","delivery_error":"URL_CONFLICT","retry_after":(now-timedelta(hours=1)).isoformat(),
                          "proof":{"attachment_url":"https://datafiles.chinhphu.vn/a.pdf"}}}}
        self.assertEqual(eligible_ready_delivery(q,now,{}),[])
        self.assertEqual(len(eligible_ready_delivery(q,now,{"a":{"revision":"repair1","url":"https://datafiles.chinhphu.vn/a.pdf"}})),1)
        q["items"]["a"]["operator_repair_revision"]="repair1"
        self.assertEqual(eligible_ready_delivery(q,now,{"a":{"revision":"repair1","url":"https://datafiles.chinhphu.vn/a.pdf"}}),[])
        with patch("scripts.drain_delivery.check_receiver_version") as health, \
             patch("scanner.pdf_completion.repair_receipts",return_value={}):
            drain_urgent({},[],q)
            health.assert_not_called()

if __name__=="__main__": unittest.main()
