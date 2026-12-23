import unittest
from scanner.pdf_completion import select_ready_delivery

class DeliveryOrder(unittest.TestCase):
    def test_ready_before_unresolved_conflict(self):
        q={"items":{"a":{"status":"ready","delivery_error":"PDF_CONFLICT"},
                    "b":{"status":"ready","delivery_attempts":3},
                    "c":{"status":"pending"}}}
        self.assertEqual([n for n,_ in select_ready_delivery(q,receipts={})],["b","a"])
