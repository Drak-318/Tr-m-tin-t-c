import unittest
from pathlib import Path


class GitHubControllerContractTests(unittest.TestCase):
    def test_watchdog_and_full_scan_have_schedule_safety_net(self):
        workflow = Path(".github/workflows/auto_scan.yml").read_text(encoding="utf-8")
        watchdog = Path(".github/workflows/watchdog.yml").read_text(encoding="utf-8")
        # A direct five-minute cron is the independent fallback if GitHub
        # drops a watchdog schedule or workflow_run chain.
        self.assertIn('cron: "*/5 0-16,23 * * *"', workflow)
        self.assertIn("direct five-minute priority cron", workflow)
        self.assertIn('cron: "7,37 0-16,23 * * *"', workflow)
        self.assertIn("github.event.schedule == '7,37 0-16,23 * * *'", workflow)
        self.assertIn("github.event_name == 'schedule'", workflow)
        self.assertIn("group: tram-tin-tuc-auto-scan", workflow)
        self.assertIn("cancel-in-progress: false", workflow)
        self.assertIn("inputs.profile == 'full_only'", workflow)
        self.assertEqual(watchdog.count("cron:"), 2)
        self.assertIn('cron: "3,13,23,33,43,53 23 * * *"', watchdog)
        self.assertIn('cron: "*/5 * * * *"', watchdog)
        self.assertNotIn('cron: "2-59/5 * * * *"', watchdog)
        self.assertIn("workflow_dispatch:", watchdog)
        self.assertIn("workflow_run:", watchdog)
        self.assertIn('"Tram Tin Tuc - One-time Recovery Scan"', watchdog)
        self.assertIn("run: sleep 300", watchdog)
        self.assertIn('workflow_dispatch:', workflow)
        scheduler = Path("scripts/github_scheduler.js").read_text(encoding="utf-8")
        self.assertIn("createWorkflowDispatch", scheduler)
        self.assertIn('inputs: { profile: dispatchedProfile }', scheduler)
        self.assertIn('dispatchedProfile = "full";', scheduler)
        self.assertIn('priority_only', workflow)
        self.assertIn('full_only', workflow)

    def test_cooldown_is_measured_from_job_completion(self):
        workflow = Path(".github/workflows/auto_scan.yml").read_text(encoding="utf-8")
        scheduler = Path("scripts/github_scheduler.js").read_text(encoding="utf-8")
        self.assertIn("job.completed_at", scheduler)
        self.assertIn("priorityAge >= 5", scheduler)
        self.assertIn("fullAge >= 30", scheduler)
        self.assertIn("fullAge >= 5", scheduler)
        self.assertIn("globalCooldownAge < 5", scheduler)
        self.assertIn("latestAnyCompleted", scheduler)

    def test_failed_full_scan_retry_precedes_priority_dispatch(self):
        scheduler = Path("scripts/github_scheduler.js").read_text(encoding="utf-8")
        retry_branch = scheduler.index("} else if (fullRetryDue) {")
        priority_branch = scheduler.index("} else if (priorityDue) {")
        self.assertLess(retry_branch, priority_branch)

    def test_controller_prevents_duplicate_and_recovers_stale_runs(self):
        workflow = Path(".github/workflows/watchdog.yml").read_text(encoding="utf-8")
        scheduler = Path("scripts/github_scheduler.js").read_text(encoding="utf-8")
        self.assertIn('["queued", "pending", "in_progress"]', scheduler)
        self.assertIn("no duplicate dispatch", scheduler)
        self.assertIn("cancelWorkflowRun", scheduler)
        self.assertIn("OUTSIDE_SCAN_WINDOW", scheduler)
        self.assertIn("06:00–24:00", scheduler)

    def test_priority_and_full_scans_share_one_concurrency_lock(self):
        workflow = Path(".github/workflows/auto_scan.yml").read_text(encoding="utf-8")
        self.assertEqual(workflow.count("group: tram-tin-tuc-scan"), 2)
        self.assertEqual(workflow.count("cancel-in-progress: false"), 3)

    def test_all_scan_workflows_install_and_cache_chromium_for_browser_fallback(self):
        for path in (
            ".github/workflows/auto_scan.yml",
            ".github/workflows/priority_backup.yml",
            ".github/workflows/recovery_scan_once.yml",
        ):
            workflow = Path(path).read_text(encoding="utf-8")
            self.assertIn("actions/cache@v4", workflow, path)
            self.assertIn("python -m playwright install-deps chromium", workflow, path)
            self.assertIn("python -m playwright install chromium", workflow, path)
            self.assertNotIn("cache-hit != 'true'", workflow, path)

    def test_quality_warnings_are_defined_before_pipeline_ledger_uses_them(self):
        source = Path("quet_vb.py").read_text(encoding="utf-8")
        definition = source.index("quality_warnings=build_quality_warnings")
        first_use = source.index('details={"quality_warnings":quality_warnings')
        self.assertLess(definition, first_use)

    def test_apps_script_has_no_scheduler_or_github_credentials(self):
        code = Path("apps_script/Code.gs").read_text(encoding="utf-8")
        self.assertNotIn("GITHUB_PAT", code)
        self.assertNotIn("createWorkflowDispatch", code)
        self.assertNotIn("guiLenhQuetGitHub_", code)
        self.assertNotIn("ScriptApp.newTrigger", code)
        self.assertIn("xoaTriggerDieuPhoiCu_", code)
        self.assertIn("function quetNhanhTrungUongTuSheet()", code)
        self.assertIn('version: "15.16"', code)
        self.assertIn('data.action === "worker_coverage"', code)
        self.assertIn("SpreadsheetApp.openById(CONFIG.SPREADSHEET_ID)", code)
        self.assertNotIn("SpreadsheetApp.getActiveSpreadsheet()", code)

    def test_python_source_registry_and_memory_are_github_owned(self):
        code = Path("quet_vb.py").read_text(encoding="utf-8")
        self.assertIn("load_sources_from_csv()", code)
        self.assertNotIn("get_sources_and_memory", code)
        self.assertNotIn("fetch_source_via_apps_script", code)
        sheets = Path("scanner/sheets.py").read_text(encoding="utf-8")
        self.assertNotIn("def get_sources_and_memory", sheets)
        self.assertNotIn("def fetch_source_via_apps_script", sheets)

    def test_controller_checks_thirty_recent_runs_for_long_running_jobs(self):
        workflow = Path(".github/workflows/auto_scan.yml").read_text(encoding="utf-8")
        scheduler = Path("scripts/github_scheduler.js").read_text(encoding="utf-8")
        self.assertIn('.slice(0, 45)', scheduler)
        self.assertIn('["auto_scan.yml", "priority_backup.yml", "recovery_scan_once.yml"]', scheduler)
        self.assertIn("timeout-minutes: 40", workflow)

    def test_apps_script_is_only_a_result_receiver(self):
        code = Path("apps_script/Code.gs").read_text(encoding="utf-8")
        self.assertIn('data.action === "save_results"', code)
        self.assertNotIn('data.action === "get_sources"', code)
        self.assertNotIn('data.action === "fetch_source"', code)
        self.assertNotIn("function getSources_(", code)
        self.assertNotIn("function fetchSource_(", code)

    def test_apps_script_requires_api_token_and_matches_source_status_by_url(self):
        code = Path("apps_script/Code.gs").read_text(encoding="utf-8")
        self.assertIn("if (!expectedToken)", code)
        self.assertIn('String(data.token || "") !== expectedToken', code)
        self.assertIn("rowByUrl.get(key)", code)
        self.assertIn('st.url || ""', code)

    def test_sheets_write_has_retry_repair_logic(self):
        code = Path("apps_script/Code.gs").read_text(encoding="utf-8")
        self.assertIn("Repair-safe two-table write", code)
        self.assertIn("repaired_memory_only", code)
        self.assertIn("repaired_result_only", code)
        for helper in ("ensureMemorySheet_", "backfillLegacyMemory_", "legacyDocumentIdentity_", "formatBatchRows_"):
            self.assertIn("function " + helper, code)


if __name__ == "__main__":
    unittest.main()
