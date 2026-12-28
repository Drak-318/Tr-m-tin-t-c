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


    def test_precheckout_guards_skip_clone_and_recheck_after_checkout(self):
        import re
        targets={"auto_scan.yml":2,"priority_backup.yml":1,"recovery_scan_once.yml":1,
                 "pdf_worker.yml":1,"drain_delivery.yml":1,"source_audit.yml":1,"gemini_pdf_audit.yml":1}
        scripts=[]
        for filename,count in targets.items():
            text=(ROOT/".github/workflows"/filename).read_text()
            collection=text.split("  publish:",1)[0]
            blocks=re.findall(r"      - name: Check Vietnam scan window before checkout\n(.*?)      - name: Check Vietnam scan window before setup\n(.*?)(?=      - |\Z)",collection,re.S)
            self.assertEqual(len(blocks),count,filename)
            for checkout,setup in blocks:
                self.assertIn("id: precheckout_window",checkout)
                self.assertIn("uses: actions/checkout@v4\n        if: ${{ steps.precheckout_window.outputs.allowed == 'true' }}",checkout)
                self.assertIn("id: window\n        if: ${{ steps.precheckout_window.outputs.allowed == 'true' }}",setup)
                self.assertIn("python3 -m scripts.scan_window",setup)
                body=checkout.split("python3 - <<'PY'\n",1)[1].split("\n          PY",1)[0]
                scripts.append("\n".join(line[10:] for line in body.splitlines()))
            if filename in {"pdf_worker.yml","source_audit.yml"}:
                self.assertNotIn("precheckout_window",text.split("  publish:",1)[1])
        self.assertEqual(len(scripts),8)
        self.assertEqual(len(set(scripts)),1,"Precheckout rule must not drift between workflows")
        # Run the actual embedded Python with a frozen clock and output file;
        # require parity with the post-checkout canonical module, including
        # the Vietnam New Year rollover and late scheduling.
        import contextlib,io,os,tempfile
        from unittest.mock import patch
        for stamp in ("2026-12-31T22:59:59+00:00","2026-12-31T23:00:00+00:00",
                      "2026-12-31T16:59:59+00:00","2026-12-31T17:00:00+00:00",
                      "2027-01-01T00:00:00+07:00","2027-01-01T05:59:59+07:00",
                      "2027-01-01T06:00:00+07:00","2027-01-01T23:59:59+07:00",
                      "2027-01-02T00:00:00+07:00"):
            value=datetime.fromisoformat(stamp)
            class FrozenDatetime(datetime):
                @classmethod
                def now(cls,tz=None):
                    return value.astimezone(tz) if tz else value.replace(tzinfo=None)
            with tempfile.TemporaryDirectory() as tmp:
                output=Path(tmp)/"output"
                with patch("datetime.datetime",FrozenDatetime),patch.dict(os.environ,{"GITHUB_OUTPUT":str(output)}),contextlib.redirect_stdout(io.StringIO()):
                    exec(compile(scripts[0],"<precheckout>","exec"),{})
                self.assertEqual(output.read_text(),f"allowed={str(allowed(value)).lower()}\n",stamp)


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

    def test_pdf_verifier_skips_late_start_but_preserves_admitted_receipts(self):
        text = (ROOT / ".github/workflows/pdf_worker.yml").read_text()
        verify, publish = text.split("  publish:", 1)
        self.assertIn("id: window", verify)
        self.assertIn("id: scanner_window", verify)
        self.assertLess(verify.index("id: scanner_window"), verify.index("name: Verify pending public PDFs"))
        self.assertIn("steps.scanner_window.outputs.allowed == 'true'", verify.split("name: Verify pending public PDFs", 1)[1].split("uses: actions/upload-artifact", 1)[0])
        upload = verify.split("uses: actions/upload-artifact", 1)[1]
        self.assertIn("id: upload", upload)
        self.assertIn("steps.scanner_window.outputs.allowed == 'true'", upload)
        self.assertIn("artifact_id: ${{ steps.upload.outputs.artifact-id }}", verify)
        self.assertIn("needs.verify.outputs.artifact_id != ''", publish)
        self.assertNotIn("scan_window", publish)
        receipt=publish.split("name: Persist delivery receipts",1)[1].split("\n      - ",1)[0]
        self.assertIn("always() && steps.publish_checkpoints.outcome == 'success'",receipt)
        self.assertIn("steps.deliver.outcome != 'skipped'",receipt)
        self.assertNotIn("scan_window",receipt)

    def test_watchdog_skips_only_cooldown_outside_window(self):
        text=(ROOT/".github/workflows/watchdog.yml").read_text()
        check=text.split("- name: Check Vietnam scan window before cooldown",1)[1]
        check,wait=check.split("- name: Wait five minutes after a scan completes",1)
        wait,controller=wait.split("- name: Check scan health and dispatch a catch-up run when needed",1)
        self.assertIn("id: cooldown_window",check)
        self.assertIn("python3 -m scripts.scan_window",check)
        self.assertIn("steps.cooldown_window.outputs.allowed == 'true'",wait)
        self.assertIn("github.event_name == 'workflow_run'",wait)
        self.assertIn("inputs.after_scan",wait)
        self.assertIn("sleep 300",wait)
        # Keep the actual watchdog active (including stale-writer recovery)
        # outside the window; only its redundant sleep is suppressed.
        self.assertNotIn("if:",controller)
        self.assertIn("await runScheduler",controller)

    def test_pdf_completion_wakes_existing_source_watchdog(self):
        text = (ROOT / ".github/workflows/watchdog.yml").read_text()
        trigger = text.split("  workflow_run:", 1)[1].split("  schedule:", 1)[0]
        pdf = (ROOT / ".github/workflows/pdf_worker.yml").read_text().splitlines()[0].split("name: ", 1)[1]
        self.assertIn('"' + pdf + '"', trigger)
        self.assertIn("branches: [main]", trigger)
        self.assertIn("types: [completed]", trigger)
        self.assertIn("sleep 300", text)
        self.assertIn("group: tram-tin-tuc-scheduler-controller", text)

    def test_dispatched_pdf_recovery_explicitly_wakes_watchdog_after_publisher(self):
        text = (ROOT / ".github/workflows/pdf_worker.yml").read_text()
        notify = text.split("  notify-watchdog:", 1)[1]
        self.assertIn("needs: [verify, publish]", notify)
        self.assertIn("always() && !cancelled() && github.event_name == 'workflow_dispatch'", notify)
        self.assertIn("actions: write", notify)
        self.assertIn("hour < 6", notify)
        self.assertIn('workflow_id: "watchdog.yml", ref: "main"', notify)
        self.assertIn('inputs: {after_scan: "true"}', notify)
        self.assertNotIn("auto_scan.yml", notify)
