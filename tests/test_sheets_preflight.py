import unittest
from unittest.mock import Mock, patch

from scanner import sheets


class SheetsReceiverPreflightTests(unittest.TestCase):
    @patch("scanner.sheets.requests.get")
    def test_accepts_deployed_receiver_version_at_or_above_minimum(self, get):
        response = Mock()
        response.raise_for_status.return_value = None
        response.json.return_value = {"status": "ok", "version": "15.3"}
        get.return_value = response

        with patch("scanner.sheets.WEB_APP_URL", "https://script.example/exec"):
            result = sheets.check_receiver_version()

        self.assertEqual(result["version"], "15.3")
        get.assert_called_once()

    @patch("scanner.sheets.requests.get")
    def test_rejects_old_receiver_before_any_data_delivery(self, get):
        response = Mock()
        response.raise_for_status.return_value = None
        response.json.return_value = {"status": "ok", "version": "15.1"}
        get.return_value = response

        with patch("scanner.sheets.WEB_APP_URL", "https://script.example/exec"):
            with self.assertRaisesRegex(RuntimeError, "cần triển khai tối thiểu 15.3"):
                sheets.check_receiver_version()

    @patch("scanner.sheets._post")
    @patch("scanner.sheets.check_receiver_version")
    def test_batch_delivery_checks_receiver_and_updates_review_rows(self, check, post):
        post.return_value = {"status": "saved", "added": 0, "sent_to_date_review": 0, "review_updated": 1}
        updates = [{"link":"https://example.gov.vn/doc/1","status":"verified_included","verified_date":"2026-11-16"}]
        result = sheets.save_results_in_batches([], [], batch_size=10, review_updates=updates)
        check.assert_called_once()
        post.assert_called_once()
        self.assertEqual(post.call_args.args[0]["review_updates"], updates)
        self.assertEqual(result["review_updated"], 1)

    @patch("scanner.sheets._post")
    @patch("scanner.sheets.check_receiver_version")
    def test_delivery_requires_explicit_consistent_batch_counts(self, check, post):
        for response in [
            {"status":"saved"},
            {"status":"saved","added":1,"skipped_duplicates":1},
            {"status":"saved","added":-1,"skipped_duplicates":2},
        ]:
            post.return_value=response
            with self.assertRaisesRegex(RuntimeError,"xác nhận"):
                sheets.save_results_in_batches([{"title":"Doc"}],[])
        post.return_value={"status":"saved","added":0,"skipped_duplicates":1}
        self.assertEqual(sheets.save_results_in_batches([{"title":"Doc"}],[])["added"],0)

    @patch("scanner.sheets._post")
    @patch("scanner.sheets.check_receiver_version")
    def test_old_receiver_blocks_post_and_preserves_export_queue(self, check, post):
        check.side_effect = RuntimeError("Apps Script version too old")
        with self.assertRaisesRegex(RuntimeError, "too old"):
            sheets.save_results_in_batches([{"title": "Doc"}], [], batch_size=10)
        post.assert_not_called()


if __name__ == "__main__":
    unittest.main()

class ReceiverReuseTests(unittest.TestCase):
    @patch("scanner.sheets._post")
    @patch("scanner.sheets.check_receiver_version")
    def test_explicit_current_run_receiver_avoids_repeat_get(self,check,post):
        post.return_value={"status":"saved","added":1,"skipped_duplicates":0}
        r=sheets.save_results_in_batches([{"title":"Test"}],[],receiver={"version":"15.15"})
        self.assertEqual(r["added"],1)
        check.assert_not_called()
