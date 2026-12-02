import unittest
from scanner.run_health import build_quality_warnings, validate_run_outcome
from scanner.quality_audit import audit_source_outcomes


class QualityAuditTests(unittest.TestCase):
    def test_quality_warnings_are_built_before_audit_record(self):
        warnings = build_quality_warnings(
            totals={"unknown_date": 489, "failed": 26, "fallback_sources": 0},
            source_count=341, discovered_added=457, discovery_activated=0,
            detail_stats={"checked": 40, "dated": 15},
        )
        self.assertEqual(len(warnings), 4)
        self.assertTrue(any("489" in warning for warning in warnings))
        self.assertTrue(any("26/341" in warning for warning in warnings))

    def test_no_warning_for_clean_quality_totals(self):
        self.assertEqual(build_quality_warnings(
            totals={"unknown_date": 0, "failed": 0, "fallback_sources": 0},
            source_count=10, detail_stats={"checked": 0, "dated": 0},
        ), [])

    def test_detail_recheck_without_new_dates_is_reported(self):
        warnings = build_quality_warnings(
            totals={}, source_count=10, detail_stats={"checked": 12, "dated": 0}
        )
        self.assertTrue(any("12 trang chi tiết" in warning for warning in warnings))

    def test_run_health_still_blocks_unacknowledged_exports(self):
        self.assertTrue(validate_run_outcome(10, 0, 2, True))

    def test_distinguishes_failed_from_accessible_empty_source(self):
        result = audit_source_outcomes([
            {"source": {"name": "A", "url": "https://a.test"},
             "result": {"items": [], "error": "timeout", "http_status": None}},
            {"source": {"name": "B", "url": "https://b.test"},
             "result": {"items": [], "error": "", "http_status": 200}},
        ])
        counts = result["counts"]
        self.assertEqual(counts["failed"], 1)
        self.assertEqual(counts["accessible_no_items"], 1)
        self.assertEqual(counts["accounted_sources"], 2)
        self.assertTrue(counts["reconciled"])

    def test_counts_successful_sources_and_fallback_separately(self):
        result = audit_source_outcomes([
            {"source": {"name": "C", "url": "https://c.test"},
             "result": {"items": [{"title": "Doc"}], "fallback_used": True}},
        ])
        counts = result["counts"]
        self.assertEqual(counts["accessible_with_items"], 1)
        self.assertEqual(counts["fallback_used"], 1)
        self.assertEqual(counts["items_collected"], 1)
        self.assertTrue(counts["reconciled"])

    def test_successful_fallback_does_not_hide_primary_source_failure(self):
        result = audit_source_outcomes([
            {"source": {"name": "Primary", "url": "https://primary.gov.vn/list"},
             "result": {
                 "items": [{"title": "Nghị định 1/2026/NĐ-CP"}],
                 "error": "TIMEOUT: primary page timed out",
                 "fallback_used": True,
                 "primary_access_ok": False,
                 "retrieval_method": "fallback_feed",
             }},
        ])
        row = result["sources"][0]
        self.assertEqual(row["status"], "failed")
        self.assertFalse(row["primary_access_ok"])
        self.assertTrue(row["fallback_used"])
        self.assertEqual(result["counts"]["failed"], 1)
        self.assertEqual(result["counts"]["accessible_with_items"], 0)
        self.assertEqual(result["counts"]["items_collected"], 1)
        self.assertTrue(result["counts"]["reconciled"])

    def test_deferred_sources_are_included_in_source_audit_reconciliation(self):
        result = audit_source_outcomes([], deferred_sources=[
            {
                "name": "Deferred source",
                "url": "https://deferred.gov.vn/list",
                "retry_after": "2026-11-29T15:00:00+00:00",
                "retry_attempts": 4,
                "last_error": "CONNECTION: ReadTimeoutError",
                "http_status": None,
                "last_items_collected": 0,
                "retrieval_method": "none",
                "browser_attempted": True,
                "browser_status": "error:TimeoutError",
                "primary_access_ok": False,
                "fallback_used": False,
            }
        ])
        counts = result["counts"]
        row = result["sources"][0]
        self.assertEqual(counts["total"], 1)
        self.assertEqual(counts["deferred_retry"], 1)
        self.assertEqual(counts["accounted_sources"], 1)
        self.assertTrue(counts["reconciled"])
        self.assertEqual(row["status"], "deferred_retry")
        self.assertIn("ReadTimeoutError", row["error"])
        self.assertEqual(row["retry_attempts"], 4)

    def test_deferred_source_prior_items_are_not_counted_in_current_run(self):
        audit=audit_source_outcomes([],deferred_sources=[{"url":"https://example.gov.vn","last_items_collected":50,"fallback_used":True}])
        self.assertEqual(audit["counts"]["items_collected"],0)
        self.assertEqual(audit["counts"]["fallback_used"],0)
        self.assertEqual(audit["sources"][0]["last_items_collected"],50)
        self.assertTrue(audit["sources"][0]["last_fallback_used"])

    def test_empty_source_audit_does_not_claim_coverage(self):
        result = audit_source_outcomes([])
        self.assertEqual(result["counts"]["total"], 0)
        self.assertTrue(result["counts"]["reconciled"])


if __name__ == "__main__":
    unittest.main()
