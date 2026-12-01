"""Regression checks for the scan scheduling safety contract."""
from pathlib import Path
import re
import unittest


ROOT = Path(__file__).resolve().parents[1]


class WorkflowSafetyTests(unittest.TestCase):
    def read(self, relative):
        return (ROOT / relative).read_text(encoding="utf-8")

    def test_watchdog_owns_five_minute_priority_cadence(self):
        watchdog = self.read(".github/workflows/watchdog.yml")
        auto_scan = self.read(".github/workflows/auto_scan.yml")
        self.assertRegex(watchdog, r'cron:\s*"\*/5 \* \* \* \*"')
        # An independent five-minute cron is essential: GitHub's GITHUB_TOKEN
        # dispatch does not guarantee the next workflow_run chain, and the
        # watchdog's own scheduled tick can be delayed/missed.
        self.assertRegex(auto_scan, r'cron:\s*"\*/5 0-16,23 \* \* \*"')
        self.assertRegex(watchdog, r'cron:\s*"\*/5 \* \* \* \*"')
        # The non-priority job must still be gated to the separate full cron
        # or an explicit full/full_only dispatch, never every five minutes.
        self.assertIn("github.event.schedule == '7,37 0-16,23 * * *'", auto_scan)

    def test_primary_and_backup_share_the_same_scanner_lock(self):
        auto_scan = self.read(".github/workflows/auto_scan.yml")
        backup = self.read(".github/workflows/priority_backup.yml")
        expected = 'group: tram-tin-tuc-scan'
        self.assertIn(expected, auto_scan)
        self.assertIn(expected, backup)

    def test_backup_remains_a_ten_minute_safety_net(self):
        backup = self.read(".github/workflows/priority_backup.yml")
        self.assertRegex(backup, r'cron:\s*"\*/10 0-16,23 \* \* \*"')
        self.assertIn("SCAN_PROFILE: priority", backup)

    def test_full_scan_schedule_is_separate_from_priority_cadence(self):
        auto_scan = self.read(".github/workflows/auto_scan.yml")
        self.assertRegex(auto_scan, r'cron:\s*"7,37 0-16,23 \* \* \*"')
        self.assertIn("SCAN_PROFILE: remaining", auto_scan)
        self.assertIn("SCAN_PROFILE: priority", auto_scan)


if __name__ == "__main__":
    unittest.main()
