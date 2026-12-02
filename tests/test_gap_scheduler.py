import unittest
from scanner.gap_scheduler import select_gap_candidates

class GapSchedulerTests(unittest.TestCase):
    def test_observed_health_candidates_are_not_starved(self):
        rows=[(0,0,i,"NĐ-CP",400+i,"frontier") for i in range(1,13)]
        rows += [(1,0,i,"TT-BTC",90+i,"frontier") for i in range(1,13)]
        rows += [(1,-1,0,"TT-BYT",58,"observed"),(1,-1,0,"TT-BYT",59,"observed")]
        rows += [(1,-1,0,"QH16",30,"observed")]
        selected=select_gap_candidates(rows,limit=6)
        self.assertIn((0,58,"TT-BYT","observed"),selected)
        self.assertIn((0,59,"TT-BYT","observed"),selected)
        self.assertIn((0,30,"QH16","observed"),selected)
        self.assertEqual(len(selected),6)

    def test_per_series_and_total_limits(self):
        rows=[(0,0,i,"NĐ-CP",400+i,"frontier") for i in range(1,20)]
        self.assertEqual(len(select_gap_candidates(rows)),6)
        self.assertEqual(select_gap_candidates([]),[])

    def test_reported_circular_retries_recent_negative_search(self):
        from datetime import datetime, timezone, timedelta
        from scanner.gap_scheduler import gap_retry_due
        now=datetime(2026,12,2,1,20,tzinfo=timezone.utc)
        previous={"status":"no_result","last_checked_at":(now-timedelta(hours=2)).isoformat(),"retry_after":(now+timedelta(hours=22)).isoformat()}
        self.assertTrue(gap_retry_due(previous,"observed",0,now))
        self.assertTrue(gap_retry_due(previous,"frontier",1,now))
        self.assertFalse(gap_retry_due(previous,"frontier",5,now))
        self.assertFalse(gap_retry_due(previous,"interior",1,now))
        self.assertFalse(gap_retry_due({**previous,"status":"error"},"observed",0,now))
        self.assertFalse(gap_retry_due({**previous,"status":"found"},"observed",0,now))
        self.assertFalse(gap_retry_due({**previous,"last_checked_at":(now-timedelta(minutes=5)).isoformat()},"observed",0,now))

if __name__=="__main__":
    unittest.main()
