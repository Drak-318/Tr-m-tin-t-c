"""Actual execution time, rather than delayed cron time, controls admission."""
from datetime import datetime
from pathlib import Path
import unittest

from scripts.scan_window import allowed

ROOT = Path(__file__).resolve().parents[1]


class ScanWindowTests(unittest.TestCase):
    def test_boundaries_and_delayed_cron(self):
        for stamp, expected in [
            ("2026-12-24T22:59:59+00:00", False),
            ("2026-12-24T23:00:00+00:00", True),
            ("2026-12-24T16:59:59+00:00", True),
            ("2026-12-24T17:00:00+00:00", False),
            ("2026-12-24T17:40:28+00:00", False),
            ("2026-12-25T05:59:00+07:00", False),
            ("2026-12-25T06:00:00+07:00", True),
        ]:
            self.assertEqual(allowed(datetime.fromisoformat(stamp)), expected, stamp)
        with self.assertRaises(ValueError):
            allowed(datetime.fromisoformat("2026-12-25T06:00:00"))

    def test_collection_guards_are_after_setup_and_before_external_work(self):
        targets = {
            "auto_scan.yml": ["Run non-priority source scanner", "Run priority-source scanner"],
            "priority_backup.yml": ["Run priority sources only"],
            "recovery_scan_once.yml": ["Run full live scan and send results to Google Sheets"],
            "gemini_pdf_audit.yml": ["Audit up to three public PDF headers"],
        }
        for file, names in targets.items():
            text = (ROOT / ".github/workflows" / file).read_text()
            self.assertEqual(text.count("id: window"), len(names), file)
            self.assertEqual(text.count("id: scanner_window"), len(names), file)
            for name in names:
                before, after = text.split("- name: " + name, 1)
                self.assertIn("id: scanner_window", before)
                self.assertIn("steps.scanner_window.outputs.allowed == 'true'", after.split("\n      - ", 1)[0])
            if file != "gemini_pdf_audit.yml":
                # Never suppress persistence just because admitted work
                # finishes after the cutoff.
                self.assertEqual(text.count("always() && steps.window.outputs.allowed == 'true'"), len(names) + (1 if file == "recovery_scan_once.yml" else 0))
            if file in ("auto_scan.yml", "priority_backup.yml"):
                self.assertEqual(text.count("id: collection_window"), len(names))
