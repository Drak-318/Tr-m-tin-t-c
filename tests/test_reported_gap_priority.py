import unittest
from scanner.gap_scheduler import select_gap_candidates


class ReportedGapPriorityTests(unittest.TestCase):
    def test_explicit_references_have_first_claim_on_budget(self):
        candidates = [(1, -1, 0, "TT-BGDĐT", n, "observed") for n in (99, 100)]
        candidates += [(0, 0, 1, "NĐ-CP", 430, "frontier")]
        candidates += [(1, 0, 1, "TT-BYT", 60, "frontier")]
        selected = select_gap_candidates(candidates, limit=2)
        self.assertEqual({row[1] for row in selected}, {99, 100})
