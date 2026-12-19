import ast
import json
import tempfile
import unittest
from pathlib import Path
from scripts.state_inventory import RUNTIME, inventory
from scripts.apps_script_preflight import inspect


class OperationsTests(unittest.TestCase):
    def test_inventory_refuses_missing_or_invalid_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "data").mkdir()
            for name in RUNTIME:
                (root / "data" / (name + ".json")).write_text("{}")
            self.assertEqual(len(inventory(root)), 14)
            (root / "data" / "sheets_export_queue.json").write_text("invalid")
            with self.assertRaises(ValueError):
                inventory(root)
            (root / "data" / "pdf_completion_queue.json").unlink()
            with self.assertRaises((ValueError, FileNotFoundError)):
                inventory(root)

    def test_clasp_preflight_preserves_extra_remote_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            local = root / "local"
            local.mkdir()
            receiver = "function doGet() {} function doPost() {}"
            monitor = "function monitorTramHealth() {}"
            (root / "Mã.js").write_text(receiver)
            (root / "HealthMonitor.js").write_text(monitor)
            (root / "Other.js").write_text("function other() {}")
            (root / "appsscript.json").write_text(json.dumps({"timeZone": "Asia/Ho_Chi_Minh"}))
            (local / "Code.gs").write_text(receiver)
            (local / "HealthMonitor.gs").write_text(monitor)
            result = inspect(root, local)
            self.assertEqual(result["preserve"], ["Other.js"])
            self.assertTrue(result["compare"]["Code.gs"]["matches"])
            (root / "Other.js").write_text(receiver)
            with self.assertRaises(ValueError):
                inspect(root, local)

    def test_disabled_session_with_catalog_file_does_not_report(self):
        # Exercise the actual summary branch with tracking disabled but file present.
        tree = ast.parse(Path("quet_vb.py").read_text(encoding="utf-8"))
        main = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "main")
        summary = next(n for n in main.body if isinstance(n, ast.If)
                       and "law_status_report" in ast.unparse(n))
        init = [n for n in main.body if isinstance(n, ast.Assign)
                and any(isinstance(t, ast.Name) and t.id in {"catalog", "entries"} for t in n.targets)]
        scope = {"report": [], "session_path": Path("session_law_watchlist.json")}
        self.assertTrue(scope["session_path"].exists())
        exec(compile(ast.Module(body=init + [summary], type_ignores=[]), "session-summary", "exec"), scope)
        self.assertEqual(scope["report"], [])
