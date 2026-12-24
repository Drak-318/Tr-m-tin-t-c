from datetime import date
import unittest

from scanner.fast_lane import historical_coverage_audit


class HistoricalCoverageAuditTests(unittest.TestCase):
    def test_actual_catalogue_dates_qualify_without_deleting_raw_gap(self):
        gaps=["142/2026/NĐ-CP","253/2026/NĐ-CP","266/2026/NĐ-CP","19/2025/QĐ-TTG","36/2025/QĐ-TTG",
              "5922/BYT-VPB","5934/BTP-VP","8797/BNV-CQĐP"]
        rows=historical_coverage_audit(gaps,{},date(2026,12,25))
        self.assertEqual({r["number"] for r in rows},set(gaps[:5]))
        self.assertEqual(len(gaps),8)

    def test_recent_or_conflicting_date_not_excluded(self):
        n="142/2026/NĐ-CP"
        self.assertEqual(historical_coverage_audit([n],{n:{date(2026,12,1)}},date(2026,12,25)),[])
        self.assertEqual(historical_coverage_audit([n],{},date(2026,5,15)),[])
        self.assertEqual(len(historical_coverage_audit([n],{n:{date(2026,4,30)}},date(2026,12,25))),1)

    def test_unqualified_or_unofficial_audit_cannot_resolve(self):
        n="142/2026/NĐ-CP"
        registry={n:{"agency":"Chính phủ","date":"2026-04-30","catalogue":"https://example.invalid/?pageid=27160&docid=218029"}}
        self.assertEqual(historical_coverage_audit([n],{},date(2026,12,25),registry),[])
