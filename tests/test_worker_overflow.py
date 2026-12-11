import unittest
from datetime import datetime,timezone
from scanner.worker_exchange import overflow_jobs
class OverflowTests(unittest.TestCase):
    def test_only_recent_registered_nonrestricted_and_bounded(self):
        now=datetime(2026,12,11,4,tzinfo=timezone.utc)
        urls=[f"https://moet.gov.vn/van-ban/{i}" for i in range(10)]
        history=[{"finished_at":"2026-12-11 01:00:00 UTC","budget_deferred_urls":[urls[9]]},
                 {"finished_at":"2026-12-11 03:50:00 UTC","budget_deferred_urls":urls[:9]+["https://evil.invalid/a"]}]
        jobs=overflow_jobs({u:{} for u in urls},{urls[0],urls[1]},history,now=now)
        self.assertEqual(len(jobs),5)
        self.assertEqual([j["url"] for j in jobs],urls[2:7])
        self.assertNotIn(urls[9],[j["url"] for j in jobs])
