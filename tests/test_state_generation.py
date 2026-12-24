"""Test migration-generation preflight using only disposable Git commits."""
import json
from pathlib import Path
import re
import subprocess
import tempfile
import unittest

from scripts.state_generation import SCOPES, generation, require_current_generation, validate_candidate
from scripts.state_inventory import RUNTIME


class StateGenerationTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.git("init","-q")
        self.git("config","user.name","Offline fixture")
        self.git("config","user.email","test@example.invalid")
        for name in RUNTIME:
            self.put("data/"+name+".json",{})
        self.put("data/seen_documents.json",{"documents":{},"urls":{}})
        self.put("data/sheets_export_queue.json",{"items":[]})
        self.put("data/pdf_completion_queue.json",{"items":{}})
        self.put("data/source_retry_queue.json",{"items":{}})
        self.base=self.commit("base")

    def git(self,*args):
        return subprocess.check_output(["git","-C",str(self.root),*args],stderr=subprocess.STDOUT).decode().strip()

    def put(self,path,value):
        target=self.root/path
        target.parent.mkdir(parents=True,exist_ok=True)
        target.write_text(json.dumps(value),encoding="utf-8")

    def commit(self,message):
        self.git("add","-A")
        self.git("commit","-qm",message)
        return self.git("rev-parse","HEAD")

    def test_code_advance_allowed_only_with_current_parent_and_scope(self):
        self.put("config.json",{"v":1})
        current=self.commit("code change only")
        self.assertEqual(generation(self.root,self.base)["blobs"],generation(self.root,current)["blobs"])
        self.put("data/sheets_export_queue.json",{"items":[{"id":"pending"}]})
        proposed=self.commit("delivery queue")
        result=validate_candidate(self.root,self.base,current,proposed,"delivery")
        self.assertEqual(result["changed_files"],1)
        self.assertEqual(result["expected_head"],current)
        with self.assertRaisesRegex(ValueError,"Out-of-scope"):
            validate_candidate(self.root,self.base,current,proposed,"source_audit")
        # Check does not change branch or worktree.
        self.assertEqual(self.git("rev-parse","HEAD"),proposed)
        self.assertEqual(self.git("status","--porcelain"),"")

    def test_stale_generation_rejects_even_scoped_writer(self):
        self.put("data/pdf_completion_queue.json",{"items":{"97":{"status":"delivered"}}})
        current=self.commit("ack")
        with self.assertRaisesRegex(ValueError,"Stale runtime generation"):
            require_current_generation(self.root,self.base,current)

    def test_whole_candidate_diff_and_parent_checked(self):
        self.put("data/sheets_export_queue.json",{"items":[],"version":2})
        self.put("unrelated.json",{"change":1})
        candidate=self.commit("mixed state and code")
        with self.assertRaisesRegex(ValueError,"Out-of-scope"):
            validate_candidate(self.root,self.base,self.base,candidate,"delivery")
        self.put("data/sheets_export_queue.json",{"items":[],"version":3})
        descendant=self.commit("not direct child")
        with self.assertRaisesRegex(ValueError,"direct child"):
            validate_candidate(self.root,self.base,self.base,descendant,"delivery")

    def test_missing_and_corrupt_runtime_files_rejected(self):
        self.put("data/sheets_export_queue.json",{})
        bad=self.commit("no authoritative queue")
        with self.assertRaisesRegex(ValueError,"sheets_export_queue"):
            validate_candidate(self.root,self.base,self.base,bad,"delivery")
        (self.root/"data/scheduler_health.json").unlink()
        deleted=self.commit("missing state")
        with self.assertRaisesRegex(ValueError,"Incomplete runtime inventory"):
            generation(self.root,deleted)

    def test_unknown_writer_cannot_publish(self):
        with self.assertRaisesRegex(ValueError,"Unknown state writer"):
            validate_candidate(self.root,self.base,self.base,self.base,"unknown")

    def test_scope_contract_matches_live_workflow_writer_lists(self):
        workflows=Path(__file__).resolve().parents[1]/".github/workflows"
        for file in ("auto_scan.yml","priority_backup.yml","recovery_scan_once.yml"):
            text=(workflows/file).read_text()
            for paths in re.findall(r'MEMORY_FILES="([^"]+)"',text):
                self.assertEqual(set(paths.split()),SCOPES["scanner"])
        for file,scope in (("pdf_worker.yml","pdf_publish"),("drain_delivery.yml","delivery")):
            text=(workflows/file).read_text()
            paths=re.search(r'files="([^"]+)"',text).group(1)
            self.assertEqual(set(paths.split()),SCOPES[scope])
        source=(workflows/"source_audit.yml").read_text()
        self.assertIn("git add data/source_retry_queue.json",source)
        self.assertEqual(SCOPES["source_audit"],{"data/source_retry_queue.json"})
