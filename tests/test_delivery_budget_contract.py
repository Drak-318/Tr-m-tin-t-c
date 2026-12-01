import unittest
from pathlib import Path


class DeliveryBudgetContractTests(unittest.TestCase):
    def test_supplemental_lookups_check_budget_before_recording_attempt(self):
        code=Path("quet_vb.py").read_text(encoding="utf-8")
        for stage, loop, attempt in (
            ("gap_lookup", "for _distance,gap_number,suffix,_gap_kind in gap_candidates:", 'gap_audit_stats["queried"]+=1'),
            ("central_reference_lookup", 'for ref in unique_references[:central_reference_stats["limit"]]:', 'central_reference_stats["queried"]+=1'),
        ):
            part=code[code.index(loop):]
            self.assertLess(part.index('supplemental_allowed("'+stage+'"'),part.index(attempt))
        self.assertIn('"supplemental_deferred":sorted(supplemental_deferred)',code)
        self.assertIn('if supplemental_allowed("date_review") else []',code)

    def test_locked_scan_jobs_checkout_latest_main(self):
        workflow=Path(".github/workflows/auto_scan.yml").read_text(encoding="utf-8")
        self.assertEqual(workflow.count("ref: main"),2)
        watchdog=Path(".github/workflows/watchdog.yml").read_text(encoding="utf-8")
        self.assertIn('- ".github/workflows/auto_scan.yml"',watchdog)
