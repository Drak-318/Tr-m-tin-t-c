import unittest
from scanner.scan_budget import collect_with_budget, prioritize_deferred_sources
from scanner.quality_audit import audit_source_outcomes


class ScanBudgetTests(unittest.TestCase):
    def test_partial_scan_keeps_completed_results_and_rotates_remaining(self):
        sources=[{"url":str(i)} for i in range(5)]
        results=[]
        now=[0]
        def scan(source):
            now[0]=10
            return {"items":[source]}
        done,remaining=collect_with_budget(sources,scan,lambda i,s,r:results.append((i,s,r)),1,5,clock=lambda:now[0])
        self.assertEqual(done,sources[:1])
        self.assertEqual(remaining,sources[1:])
        self.assertEqual(len(results),1)
        self.assertEqual(prioritize_deferred_sources(sources,[r["url"] for r in remaining]),sources[1:]+sources[:1])
    def test_budget_deferrals_not_counted_as_network_failure(self):
        audit=audit_source_outcomes([],deferred_sources=[{"url":"https://example.gov.vn","defer_reason":"collection_budget"}])
        self.assertEqual(audit["counts"]["deferred_budget"],1)
        self.assertEqual(audit["counts"]["failed"],0)
        self.assertTrue(audit["counts"]["reconciled"])

    def test_core_sources_precede_deferred_but_do_not_restore_backoff_sources(self):
        sources=[{"url":"deferred"},{"url":"regular"},{"url":"fresh-feed"},{"url":"catalog"}]
        result=prioritize_deferred_sources(sources,["deferred"],["fresh-feed","catalog","backoff"])
        self.assertEqual([r["url"] for r in result],["fresh-feed","catalog","deferred","regular"])
