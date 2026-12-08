import unittest
from unittest.mock import patch
from scanner.delivery_reconciliation import audit, reconcile

class ReadbackTests(unittest.TestCase):
    def test_missing_is_not_acknowledged(self):
        doc={"identity":"url:https://example.gov.vn/a","link":"https://example.gov.vn/a"}
        with patch("scanner.delivery_reconciliation._post",return_value={"status":"delivery_audit","results":[{**doc,"status":"missing"}]}):
            self.assertEqual(list(audit([doc]).values()),["missing"])

    def test_receipt_mismatch_fails(self):
        doc={"identity":"a","link":"https://example.gov.vn/a"}
        with patch("scanner.delivery_reconciliation._post",return_value={"status":"delivery_audit","results":[{"identity":"b","link":doc["link"],"status":"visible"}]}):
            with self.assertRaises(RuntimeError):
                audit([doc])

    def test_legacy_receiver_does_not_guess_missing(self):
        with patch("scanner.delivery_reconciliation.check_receiver_version",return_value={"version":"15.15"}):
            self.assertEqual(reconcile({"documents":{}}),[])
