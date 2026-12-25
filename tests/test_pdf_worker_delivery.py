import unittest
from unittest.mock import patch
from scripts.pdf_worker import deliver_ready, refresh_backlog_snapshot

class DirectDelivery(unittest.TestCase):
    def test_conflicts_do_not_start_receiver(self):
        q={"items":{"ref":{"status":"ready","delivery_error":"PDF_CONFLICT"}}}
        with patch("scripts.pdf_worker.process_queue") as process,patch("scanner.pdf_completion.repair_receipts",return_value={}):
            deliver_ready(q)
            process.assert_not_called()

    def test_audited_subjects_reconciled_without_ready_delivery(self):
        from scanner.pdf_completion import audited_subject_catalogues
        a=audited_subject_catalogues()["gov:220728"]
        q={"items":{},"subjects":{"old":{"title":a["queued_title"],"doc_type":a["queued_type"],
            "link":a["catalog_url"],"status":"pending"}}}
        with patch("scripts.pdf_worker.process_queue") as process,patch("scripts.pdf_worker.save_queue") as save,patch("scanner.persistent_memory.load_state",return_value={}),patch("scanner.pdf_completion.repair_receipts",return_value={}):
            deliver_ready(q)
            process.assert_not_called()
            save.assert_called_once_with(q)
            self.assertEqual(q["subjects"]["old"]["status"],"resolved_non_pdf_lane")

    def test_send_ready_without_network_search(self):
        q={"items":{"a":{"status":"ready"},"b":{"status":"pending"},"c":{"status":"ready","delivery_error":"PDF_CONFLICT"}}}
        with patch("scripts.pdf_worker.process_queue",return_value={"delivered":1}) as process,patch("scanner.persistent_memory.load_state",return_value={}),patch("scanner.document_trace.flush_document_trace"),patch("scanner.pdf_completion.repair_receipts",return_value={}):
            deliver_ready(q)
            self.assertEqual(process.call_args.kwargs["limit"],0)
            self.assertEqual(process.call_args.kwargs["delivery_limit"],1)

    def test_snapshot_refreshes_without_ready_delivery(self):
        q={"items":{"a":{"status":"pending"},"old":{"status":"excluded_old"}}}
        with patch("scanner.sheets.check_receiver_version",return_value={"version":"15.17","pdf_backlog_snapshot":1}) as health,patch("scanner.pdf_backlog_report.publish_snapshot",return_value=True) as publish:
            self.assertTrue(refresh_backlog_snapshot(q))
            health.assert_called_once_with("15.5",timeout=10)
            publish.assert_called_once_with(q,{"version":"15.17","pdf_backlog_snapshot":1})

    def test_snapshot_reuses_health_and_does_not_undo_delivered_receipts(self):
        q={"items":{"a":{"status":"delivered","receipt_status":"pdf_already_present"}}}
        with patch("scanner.sheets.check_receiver_version") as health,patch("scanner.pdf_backlog_report.publish_snapshot",side_effect=RuntimeError("unconfirmed")):
            self.assertFalse(refresh_backlog_snapshot(q,{"pdf_backlog_snapshot":1}))
            health.assert_not_called()
            self.assertEqual(q["items"]["a"]["status"],"delivered")

    def test_delivery_six_within_existing_deadline_and_no_parallel_sheets(self):
        q={"items":{str(i):{"status":"ready"} for i in range(7)}}
        with patch("scripts.pdf_worker.process_queue",return_value={"delivered":6}) as process,patch("scanner.persistent_memory.load_state",return_value={}),patch("scanner.document_trace.flush_document_trace"),patch("scanner.pdf_completion.repair_receipts",return_value={}):
            self.assertEqual(deliver_ready(q),{"delivered":6})
            self.assertEqual(process.call_args.kwargs["delivery_limit"],6)
            self.assertEqual(process.call_args.kwargs["limit"],0)
