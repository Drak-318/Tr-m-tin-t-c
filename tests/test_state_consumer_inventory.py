"""Static state dependencies are evidence, not a cutover approval."""
import unittest

from scripts.state_consumer_inventory import build_inventory, direct_refs, verify_critical


class StateConsumerInventoryTests(unittest.TestCase):
    def test_dynamic_literal_and_relative_import_and_workflow_entrypoint(self):
        sources = {
            "scanner/memory.py": 'PATH="data/seen_documents.json"\n',
            "scanner/queue.py": 'from .memory import PATH\nNAME="review_queue"\n',
            "scripts/delivery.py": 'from scanner import queue\n',
            "scripts/github_scheduler.js": 'const file = "../data/scan_history.json";',
            ".github/workflows/worker.yml": 'run: timeout 60 python -m scripts.delivery\n',
            ".github/workflows/watchdog.yml": 'const run = require("./scripts/github_scheduler.js");',
        }
        report = build_inventory(sources)
        self.assertEqual(report["direct_accessors"]["scanner/memory.py"], ["seen_documents"])
        self.assertEqual(report["entrypoint_dependencies"][".github/workflows/worker.yml"],
                         ["review_queue", "seen_documents"])
        self.assertEqual(report["entrypoint_dependencies"][".github/workflows/watchdog.yml"], ["scan_history"])

    def test_python_import_cycle_is_bounded(self):
        report=build_inventory({"scanner/a.py":'from .b import PATH\n',
                                "scanner/b.py":'from .a import missing\nPATH="data/pdf_completion_queue.json"\n'})
        self.assertEqual(report["entrypoint_dependencies"]["scanner/a.py"], ["pdf_completion_queue"])

    def test_unrelated_names_and_incomplete_critical_inventory(self):
        self.assertEqual(direct_refs('not_scan_history.json seen_documents_extra.json'), set())
        with self.assertRaisesRegex(ValueError,"Runtime consumer inventory is incomplete"):
            verify_critical(build_inventory({"scripts/github_scheduler.js":'const x="data/scan_history.json"'}))
