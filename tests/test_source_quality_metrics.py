import unittest
from scanner.quality_audit import summarize_source_quality


class SourceQualityTests(unittest.TestCase):
    def test_empty_streak_and_successful_methods(self):
        def row(status, items=0, method="direct"):
            return {"url":"https://example.gov.vn/list","name":"Test","status":status,
                    "item_count":items,"duration_seconds":2,"retrieval_method":method}
        history=[{"source_outcome_audit":{"sources":[row("accessible_with_items",5,"chromium")]}},
                 {"source_outcome_audit":{"sources":[row("accessible_no_items")]}},
                 {"source_outcome_audit":{"sources":[row("accessible_no_items")]}},
                 {"source_outcome_audit":{"sources":[row("deferred_retry")]}}]
        result=summarize_source_quality(history,{"sources":[row("accessible_no_items")]})
        value=result["https://example.gov.vn/list"]
        self.assertEqual(value["attempts"],4)
        self.assertEqual(value["consecutive_empty"],3)
        self.assertEqual(value["reachability_percent"],100)
        self.assertEqual(value["yield_percent"],25)
        self.assertEqual(value["preferred_observed_method"],"chromium")
