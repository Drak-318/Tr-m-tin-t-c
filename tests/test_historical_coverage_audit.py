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

    def test_morning_audit_exact_old_references_only(self):
        refs=["08/2026/TT-BGDĐT","09/2026/TT-BGDĐT","10/2026/TT-BGDĐT","14/2026/TT-BCT","259/2026/NĐ-CP","32/2026/TT-BNNMT","349/2026/NĐ-CP","37/2026/NĐ-CP"]
        gaps=refs+["1685/QĐ-TTG","336/QĐ-TTG"]
        rows=historical_coverage_audit(gaps,{},date(2026,12,25))
        self.assertEqual({r["number"] for r in rows},set(refs))
        self.assertEqual(len(gaps),10)

    def test_april_education_circular_remains_historical_only(self):
        n="30/2026/TT-BGDĐT"
        self.assertEqual(historical_coverage_audit([n],{},date(2026,12,30))[0]["date"],"2026-04-14")
        self.assertEqual(historical_coverage_audit([n],{n:{date(2026,12,29)}},date(2026,12,30)),[])

    def test_circular_requires_exact_canonical_issuer(self):
        n="14/2026/TT-BCT"
        registry={n:{"agency":"Bộ Giáo dục và Đào tạo","date":"2026-03-25","catalogue":"https://vanban.chinhphu.vn/?pageid=27160&docid=217885"}}
        self.assertEqual(historical_coverage_audit([n],{},date(2026,12,25),registry),[])

    def test_december_30_catalogue_checks_classify_two_old_gaps_only(self):
        gaps=["209/2026/NĐ-CP","11/2026/TT-BXD","05/2026/TT-BCA","4031/QĐ-BYT"]
        rows=historical_coverage_audit(gaps,{},date(2026,12,30))
        self.assertEqual({row["number"]:row["date"] for row in rows},
                         {"209/2026/NĐ-CP":"2026-06-15","11/2026/TT-BXD":"2026-03-31"})
        self.assertEqual(len(gaps),4)
        self.assertEqual(historical_coverage_audit(gaps,{"209/2026/NĐ-CP":{date(2026,12,30)}},date(2026,12,30))[0]["number"],"11/2026/TT-BXD")
        wrong={"11/2026/TT-BXD":{"agency":"Bộ Công Thương","date":"2026-03-31",
             "catalogue":"https://vanban.chinhphu.vn/?pageid=27160&docid=217841"}}
        self.assertEqual(historical_coverage_audit(["11/2026/TT-BXD"],{},date(2026,12,30),wrong),[])


    def test_december_31_official_law_decree_dates_but_not_bare_decision(self):
        gaps=["398/2026/NĐ-CP","91/2025/QH15","1685/QĐ-TTG","5922/BYT-VPB"]
        rows=historical_coverage_audit(gaps,{},date(2026,12,31))
        self.assertEqual({r["number"]:r["date"] for r in rows},
                         {"398/2026/NĐ-CP":"2026-10-29","91/2025/QH15":"2025-06-26"})
        self.assertEqual(historical_coverage_audit([gaps[0]],{},date(2026,11,1)),[])
        self.assertEqual(historical_coverage_audit([gaps[1]],{gaps[1]:{date(2026,12,30)}},date(2026,12,31)),[])

    def test_verified_additional_decree_and_year_qualified_decision(self):
        refs=["207/2026/NĐ-CP","45/2013/QĐ-TTG","336/QĐ-TTG","1685/QĐ-TTG"]
        rows=historical_coverage_audit(refs,{},date(2026,12,31))
        self.assertEqual({r["number"]:r["date"] for r in rows},
                         {"207/2026/NĐ-CP":"2026-06-15","45/2013/QĐ-TTG":"2013-07-25"})
        self.assertEqual(historical_coverage_audit([refs[0]],{refs[0]:{date(2026,12,30)}},date(2026,12,31)),[])

    def test_finance_catalogue_exact_year_and_date(self):
        ref="90/2026/TT-BTC"
        rows=historical_coverage_audit([ref],{},date(2026,12,31))
        self.assertEqual(rows[0]["date"],"2026-06-30")
        self.assertEqual(historical_coverage_audit([ref],{ref:{date(2026,12,30)}},date(2026,12,31)),[])

    def test_science_circular_exact_date_only(self):
        n="16/2026/TT-BKHCN"
        self.assertEqual(historical_coverage_audit([n],{},date(2026,12,31))[0]["date"],"2026-04-09")
        self.assertFalse(historical_coverage_audit([n],{n:{date(2026,12,30)}},date(2026,12,31)))
