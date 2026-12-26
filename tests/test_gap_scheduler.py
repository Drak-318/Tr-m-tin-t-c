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

    def test_secondary_transport_failure_never_records_negative(self):
        from scanner.gap_scheduler import SecondarySearchGate,gap_search_outcome,SECONDARY_DEFERRED
        gate=SecondarySearchGate()
        calls=[]
        # Actual 26 Dec ordinary full: 13 no-match references, nine
        # secondary timeouts, persisted as no_result before this fix.
        errors=[True,False,True,True,False,True,False,False,True,True,True,True,True]
        results=[]
        for index,failed in enumerate(errors):
            def lookup(i=index,bad=failed):
                calls.append(i)
                return [],"TimeoutException: operation timed out" if bad else ""
            matches,error=gate.search(lookup)
            results.append(gap_search_outcome(matches,"",error))
        self.assertEqual(len(calls),4)
        self.assertEqual(results[:4],["error","no_result","error","error"])
        self.assertEqual(results[4:],["deferred"]*9)
        self.assertEqual(gate.metrics(),{"calls":4,"errors":3,"deferred":9,"circuit_open":True})
        self.assertEqual(gap_search_outcome([{"link":"official"}],"",SECONDARY_DEFERRED),"found")
        self.assertEqual(gap_search_outcome([],"RSS timeout",SECONDARY_DEFERRED),"error")

    def test_secondary_restriction_does_not_try_again_or_reset_primary_policy(self):
        from scanner.gap_scheduler import SecondarySearchGate,SECONDARY_DEFERRED
        for error in ("DDGS_NOT_INSTALLED","HTTP 429","403 Client Error","HTTP status: 407"):
            gate=SecondarySearchGate()
            self.assertEqual(gate.search(lambda:([],error)),([],error))
            self.assertEqual(gate.search(lambda:self.fail("blocked provider was retried")),([],SECONDARY_DEFERRED))
        gate=SecondarySearchGate()
        self.assertEqual(gate.search(lambda:self.fail("budget exceeded"),allowed=False),([],SECONDARY_DEFERRED))
        self.assertEqual(gate.metrics()["calls"],0)
        self.assertEqual(gate.search(lambda:([{"ok":True}],"")),([{"ok":True}],""))

    def test_deferred_secondary_has_hour_cooldown_not_fifteen_minutes(self):
        from datetime import datetime,timezone,timedelta
        from scanner.gap_scheduler import gap_retry_due
        from scanner.persistent_memory import record_sequence_audit_result
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        with TemporaryDirectory() as directory,patch("scanner.persistent_memory.SEQUENCE_AUDIT_PATH",Path(directory)/"audit.json"):
            row=record_sequence_audit_result("1/2026/TT-BTC","deferred",retry_minutes=60)
            checked=datetime.fromisoformat(row["last_checked_at"])
            self.assertFalse(gap_retry_due(row,"observed",0,checked+timedelta(minutes=59)))
            self.assertTrue(gap_retry_due(row,"observed",0,checked+timedelta(minutes=60)))
            error=record_sequence_audit_result("2/2026/TT-BTC","error",retry_days=1,retry_minutes=60)
            self.assertEqual(datetime.fromisoformat(error["retry_after"])-datetime.fromisoformat(error["last_checked_at"]),timedelta(days=1))
            self.assertFalse(gap_retry_due(error,"frontier",1,checked+timedelta(minutes=60)))

if __name__=="__main__":
    unittest.main()
