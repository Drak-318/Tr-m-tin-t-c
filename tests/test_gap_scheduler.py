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

if __name__=="__main__":
    unittest.main()
