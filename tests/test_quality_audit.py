import unittest
from scanner.run_health import build_quality_warnings, validate_run_outcome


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


if __name__ == "__main__":
    unittest.main()
