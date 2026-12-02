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

    def test_full_only_does_not_revisit_priority_and_failure_does_not_block_remaining(self):
        workflow=self.read(".github/workflows/auto_scan.yml")
        remaining,priority=workflow.split("  priority-scan:",1)
        condition=next(line for line in remaining.splitlines() if line.strip().startswith("if:"))
        self.assertIn("!cancelled()",condition)
        self.assertIn("inputs.profile == 'full_only'",condition)
        self.assertNotIn("needs.priority-scan.result == 'success'",condition)
        priority_condition=next(line for line in priority.splitlines() if line.strip().startswith("if:"))
        self.assertNotIn("full_only",priority_condition)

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

    def test_explicit_watchdog_dispatch_after_scan_keeps_cooldown(self):
        auto_scan = self.read(".github/workflows/auto_scan.yml")
        watchdog = self.read(".github/workflows/watchdog.yml")
        notify = auto_scan.split("  notify-watchdog:", 1)[1]
        self.assertIn("needs: [priority-scan, scan]", notify)
        self.assertIn("!cancelled()", notify)
        self.assertIn("actions: write", notify)
        self.assertIn('workflow_id: "watchdog.yml", ref: "main"', notify)
        self.assertIn('inputs: {after_scan: "true"}', notify)
        self.assertIn("if (hour < 6)", notify)
        self.assertIn("inputs.after_scan", watchdog)
        self.assertIn("run: sleep 300", watchdog)
        self.assertIn("cancel-in-progress: false", watchdog)


if __name__ == "__main__":
    unittest.main()
