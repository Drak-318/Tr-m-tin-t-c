import unittest
from unittest.mock import patch
from scripts.pdf_worker import deliver_ready

class DirectDelivery(unittest.TestCase):
    def test_conflicts_do_not_start_receiver(self):
        q={"items":{"ref":{"status":"ready","delivery_error":"PDF_CONFLICT"}}}
        with patch("scripts.pdf_worker.process_queue") as process,patch("scanner.pdf_completion.repair_receipts",return_value={}):
            deliver_ready(q)
            process.assert_not_called()

    def test_send_ready_without_network_search(self):
        q={"items":{"a":{"status":"ready"},"b":{"status":"pending"},"c":{"status":"ready","delivery_error":"PDF_CONFLICT"}}}
        with patch("scripts.pdf_worker.process_queue",return_value={"delivered":1}) as process,patch("scanner.persistent_memory.load_state",return_value={}),patch("scanner.document_trace.flush_document_trace"),patch("scanner.pdf_completion.repair_receipts",return_value={}):
            deliver_ready(q)
            self.assertEqual(process.call_args.kwargs["limit"],0)
            self.assertEqual(process.call_args.kwargs["delivery_limit"],1)
