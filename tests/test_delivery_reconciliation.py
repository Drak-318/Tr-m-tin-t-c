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

    def test_receiver_trims_trailing_slash_but_keeps_original_key(self):
        doc={"identity":"url:https://example.gov.vn/a/","link":"https://example.gov.vn/a/?page=2"}
        receipt={**doc,"link":"https://example.gov.vn/a?page=2","status":"visible"}
        with patch("scanner.delivery_reconciliation._post",return_value={"status":"delivery_audit","results":[receipt]}):
            self.assertEqual(audit([doc]),{(doc["identity"],doc["link"]):"visible"})

    def test_thanh_hoa_receiver_alias_keeps_original_requested_url(self):
        doc={"identity":"a","link":"https://dbndthanhhoa.gov.vn/portal/home/van-ban/details.aspx?v=2292"}
        receipt={**doc,"link":doc["link"].replace("/home/","/Home/"),"status":"visible"}
        with patch("scanner.delivery_reconciliation._post",return_value={"status":"delivery_audit","results":[receipt]}):
            self.assertEqual(audit([doc]),{("a",doc["link"]):"visible"})
        receipt["link"]=receipt["link"].replace("2292","2293")
        with patch("scanner.delivery_reconciliation._post",return_value={"status":"delivery_audit","results":[receipt]}):
            with self.assertRaises(RuntimeError): audit([doc])

    def test_different_path_still_rejected(self):
        doc={"identity":"a","link":"https://example.gov.vn/a/"}
        receipt={**doc,"link":"https://example.gov.vn/b","status":"visible"}
        with patch("scanner.delivery_reconciliation._post",return_value={"status":"delivery_audit","results":[receipt]}):
            with self.assertRaises(RuntimeError):audit([doc])
