import unittest
from scanner.quality_audit import audit_source_outcomes, primary_source_failed


class CoverageAccountingTests(unittest.TestCase):
    def test_attachment_errors_do_not_mean_primary_unreachable(self):
        result = {"primary_access_ok": True, "items": [{"title": "Thông tư"}],
                  "error": "ATTACHMENT_HTTP_403: tệp chưa xác minh",
                  "attachment_missing_count": 4}
        audit = audit_source_outcomes([{"source": {"name": "catalog"}, "result": result}])
        self.assertFalse(primary_source_failed(result))
        self.assertEqual(audit["counts"]["failed"], 0)
        self.assertEqual(audit["counts"]["coverage_warnings"], 1)
        self.assertEqual(audit["counts"]["attachments_pending"], 4)
        self.assertTrue(audit["counts"]["reconciled"])

    def test_fallback_does_not_hide_primary_failure(self):
        result = {"primary_access_ok": False, "items": [{"title": "Thông tư"}],
                  "fallback_used": True, "error": "TIMEOUT"}
        self.assertTrue(primary_source_failed(result))

    def test_accessible_zero_requires_coverage_review(self):
        audit = audit_source_outcomes([{"source": {}, "result": {"primary_access_ok": True, "items": []}}])
        self.assertEqual(audit["counts"]["accessible_no_items"], 1)
        self.assertEqual(audit["counts"]["coverage_warnings"], 1)
        self.assertEqual(audit["counts"]["failed"], 0)
