"""Exercise exact-head publication against a disposable local bare origin."""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from scripts.state_inventory import RUNTIME
from scripts.state_publish import publish_candidate, remote_head
from scripts.state_snapshot import git


class StatePublishTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)/"work"
        self.origin=Path(tmp.name)/"origin.git"
        self.root.mkdir()
        self.git("init","-q","-b","main")
        self.git("config","user.name","Fixture only")
        self.git("config","user.email","fixture@example.invalid")
        for name in RUNTIME:
            self.put("data/"+name+".json",{})
        self.put("data/seen_documents.json",{"documents":{},"urls":{}})
        self.put("data/sheets_export_queue.json",{"items":[]})
        self.put("data/pdf_completion_queue.json",{"items":{}})
        self.put("data/source_retry_queue.json",{"items":{}})
        self.base=self.commit("base")
        subprocess.check_call(["git","init","--bare","-q",str(self.origin)])
        self.git("remote","add","origin",str(self.origin))
        self.git("push","-q","origin","HEAD:refs/heads/main")

    def git(self,*args):
        return git(self.root,*args).decode().strip()

    def put(self,path,value):
        target=self.root/path
        target.parent.mkdir(parents=True,exist_ok=True)
        target.write_text(json.dumps(value),encoding="utf-8")

    def commit(self,message):
        self.git("add","-A")
        self.git("commit","-qm",message)
        return self.git("rev-parse","HEAD")

    def retry_candidate(self):
        self.put("data/source_retry_queue.json",{"items":{"official":{"status":"retry_pending"}}})
        return self.commit("retry state")


    def shallow_clone(self):
        # file:// forces the real transport's shallow negotiation even
        # though this throwaway bare origin is local.
        root=self.root.parent/"shallow"
        subprocess.check_call(["git","clone","-q","--no-tags","--depth=1","--branch","main",self.origin.as_uri(),str(root)])
        git(root,"config","user.name","Shallow fixture")
        git(root,"config","user.email","fixture@example.invalid")
        self.assertEqual(git(root,"rev-parse","--is-shallow-repository").decode().strip(),"true")
        return root

    def shallow_refresh(self,root,baseline):
        # Exact new receipt workflow commands. Pin the original immutable
        # object across shallow fetch/reset and retries.
        git(root,"update-ref","refs/ttt/receipt-base",baseline)
        git(root,"fetch","--no-tags","--depth=1","origin","+refs/heads/main:refs/remotes/origin/main")
        git(root,"reset","--hard","origin/main")
        self.assertEqual(git(root,"rev-parse","refs/ttt/receipt-base").decode().strip(),baseline)
        self.assertEqual(git(root,"cat-file","-t",baseline).decode().strip(),"commit")
        return git(root,"rev-parse","HEAD").decode().strip()

    @staticmethod
    def write_shallow(root,path,value,message):
        (root/path).write_text(json.dumps(value),encoding="utf-8")
        git(root,"add",path)
        git(root,"commit","-qm",message)
        return git(root,"rev-parse","HEAD").decode().strip()

    def test_shallow_checkpoint_and_delivery_survive_code_advance_and_reject_stale_queue(self):
        self.put("data/sheets_export_queue.json",{"items":[{"id":"pending"}]})
        self.put("data/pdf_completion_queue.json",{"items":{"pdf":{"status":"ready"},"conflict":{"status":"ready","last_error":"URL_CONFLICT"}}})
        baseline=self.commit("current receipt state")
        self.git("push","-q","origin",baseline+":refs/heads/main")
        root=self.shallow_clone()
        self.put("code.json",{"revision":1})
        code=self.commit("code only from another worker")
        self.git("push","-q","origin",code+":refs/heads/main")
        self.assertEqual(self.shallow_refresh(root,baseline),code)
        child=self.write_shallow(root,"data/pdf_completion_queue.json",
            {"items":{"pdf":{"status":"delivered"},"conflict":{"status":"ready","last_error":"URL_CONFLICT"}}},"PDF receipt")
        self.assertTrue(publish_candidate(root,baseline,code,child,"pdf_publish","main")["published"])
        self.assertEqual(remote_head(root,"main"),child)
        # A second receipt writer starts after the acknowledged checkpoint.
        current=self.shallow_refresh(root,child)
        receipt=self.write_shallow(root,"data/sheets_export_queue.json",{"items":[]},"FIFO ack")
        self.assertTrue(publish_candidate(root,child,current,receipt,"delivery","main")["published"])
        self.assertEqual(remote_head(root,"main"),receipt)
        # A stale complete queue snapshot cannot resurrect either ACK.
        self.assertEqual(self.shallow_refresh(root,baseline),receipt)
        stale=self.write_shallow(root,"data/sheets_export_queue.json",{"items":[{"id":"pending"}]},"stale queue")
        with self.assertRaisesRegex(ValueError,"Stale runtime generation"):
            publish_candidate(root,baseline,receipt,stale,"delivery","main")
        self.assertEqual(remote_head(root,"main"),receipt)
        self.shallow_refresh(root,receipt)
        pdf=json.loads((root/"data/pdf_completion_queue.json").read_text())
        self.assertEqual(pdf["items"]["pdf"]["status"],"delivered")
        self.assertEqual(pdf["items"]["conflict"]["last_error"],"URL_CONFLICT")
        self.assertEqual(json.loads((root/"data/sheets_export_queue.json").read_text())["items"],[])

    def test_shallow_exact_lease_rejects_remote_rewind(self):
        self.put("code.json",{"revision":1})
        parent=self.commit("parent")
        self.git("push","-q","origin",parent+":refs/heads/main")
        root=self.shallow_clone()
        child=self.write_shallow(root,"data/source_retry_queue.json",{"items":{"pending":{"status":"retry_pending"}}},"scoped child")
        def race(local,*args):
            if args[0]=="push":
                subprocess.check_call(["git","--git-dir",str(self.origin),"update-ref","refs/heads/main",self.base,parent])
            return git(local,*args)
        with patch("scripts.state_publish.git",side_effect=race):
            with self.assertRaises(subprocess.CalledProcessError):
                publish_candidate(root,parent,parent,child,"source_audit","main")
        self.assertEqual(remote_head(root,"main"),self.base)

    def test_receipt_workflows_pin_before_bounded_fetch(self):
        root=Path(__file__).resolve().parents[1]/".github/workflows"
        for filename,count in (("pdf_worker.yml",2),("drain_delivery.yml",1)):
            text=(root/filename).read_text()
            self.assertNotIn("fetch-depth: 0",text)
            self.assertEqual(text.count("git fetch --no-tags --depth=1 origin +refs/heads/main:refs/remotes/origin/main"),count)
            self.assertEqual(text.count("git update-ref refs/ttt/receipt-base"),count)
            for block in text.split("for attempt in 1 2 3; do")[1:]:
                self.assertIn("git reset --hard origin/main",block)
                self.assertIn("python -m scripts.state_publish",block)

    def test_exact_direct_child_is_published_to_existing_branch(self):
        child=self.retry_candidate()
        proof=publish_candidate(self.root,self.base,self.base,child,"source_audit","main")
        self.assertTrue(proof["published"])
        self.assertEqual(remote_head(self.root,"main"),child)
        self.assertEqual(proof["changed_files"],1)
        self.assertEqual(self.git("rev-parse","HEAD"),child)

    def test_reject_out_of_scope_before_any_push(self):
        self.put("data/sheets_export_queue.json",{"items":[{"id":"not acked"}]})
        child=self.commit("different scope")
        with self.assertRaisesRegex(ValueError,"Out-of-scope"):
            publish_candidate(self.root,self.base,self.base,child,"source_audit","main")
        self.assertEqual(remote_head(self.root,"main"),self.base)

    def test_stale_authority_ref_rejected_without_rewrite(self):
        child=self.retry_candidate()
        # A separate code-only commit was already published by another writer.
        self.git("checkout","--detach",self.base)
        self.put("code.json",{"revision":1})
        current=self.commit("newer code")
        self.git("push","-q","origin",current+":refs/heads/main")
        with self.assertRaisesRegex(RuntimeError,"Authority head moved"):
            publish_candidate(self.root,self.base,self.base,child,"source_audit","main")
        self.assertEqual(remote_head(self.root,"main"),current)

    def test_lease_rejects_race_even_if_remote_rewinds_to_ancestor(self):
        self.put("code.json",{"revision":1})
        parent=self.commit("code-only parent")
        self.git("push","-q","origin",parent+":refs/heads/main")
        child=self.retry_candidate()
        def race(root,*args):
            if args[0]=="push":
                # Deliberately rewind only this throwaway bare fixture between
                # validation and publication. Plain fast-forward would succeed.
                subprocess.check_call(["git","--git-dir",str(self.origin),
                    "update-ref","refs/heads/main",self.base,parent])
            return git(root,*args)
        with patch("scripts.state_publish.git",side_effect=race):
            with self.assertRaises(subprocess.CalledProcessError):
                publish_candidate(self.root,self.base,parent,child,"source_audit","main")
        self.assertEqual(remote_head(self.root,"main"),self.base)
        self.assertEqual(self.git("rev-parse","HEAD"),child)

    def test_scanner_cannot_replay_complete_queue_after_authority_ack(self):
        self.put("data/sheets_export_queue.json",{"items":[{"id":"pending"}]})
        scan_base=self.commit("pending queue")
        self.git("push","-q","origin",scan_base+":refs/heads/main")
        self.put("data/sheets_export_queue.json",{"items":[]})
        self.put("data/pdf_completion_queue.json",{"items":{"pdf":{"status":"delivered"}}})
        current=self.commit("authority acknowledged")
        self.git("push","-q","origin",current+":refs/heads/main")
        # A stale scanner's complete queue is not a delta. It cannot resurrect
        # the acknowledged export or replace the authoritative PDF outcome.
        self.put("data/sheets_export_queue.json",{"items":[{"id":"pending"}]})
        self.put("data/pdf_completion_queue.json",{"items":{"pdf":{"status":"ready"}}})
        child=self.commit("stale complete queues")
        with self.assertRaisesRegex(ValueError,"Stale runtime generation"):
            publish_candidate(self.root,scan_base,current,child,"scanner","main")
        self.assertEqual(remote_head(self.root,"main"),current)

    def test_scanner_can_rebase_after_code_only_main_advance(self):
        self.put("code.json",{"revision":2})
        current=self.commit("code-only update")
        self.git("push","-q","origin",current+":refs/heads/main")
        self.put("data/sheets_export_queue.json",{"items":[{"id":"new pending"}]})
        child=self.commit("new scanner queue")
        proof=publish_candidate(self.root,self.base,current,child,"scanner","main")
        self.assertTrue(proof["published"])
        self.assertEqual(remote_head(self.root,"main"),child)

    def test_pdf_receipt_requires_confirmed_checkpoint_as_its_new_base(self):
        self.put("data/pdf_completion_queue.json",{"items":{"pdf":{"status":"ready"}}})
        checkpoints=self.commit("verified checkpoint")
        self.assertTrue(publish_candidate(self.root,self.base,self.base,checkpoints,"pdf_publish","main")["published"])
        self.put("data/pdf_completion_queue.json",{"items":{"pdf":{"status":"delivered"}}})
        self.put("data/document_trace.json",{"documents":{"pdf":{"status":"sheets_acknowledged"}}})
        receipt=self.commit("receiver acknowledged")
        # The verification base cannot authorize changing the acknowledged lane.
        with self.assertRaisesRegex(ValueError,"Stale runtime generation"):
            publish_candidate(self.root,self.base,checkpoints,receipt,"pdf_publish","main")
        self.assertEqual(remote_head(self.root,"main"),checkpoints)
        self.assertTrue(publish_candidate(self.root,checkpoints,checkpoints,receipt,"pdf_publish","main")["published"])
        self.assertEqual(remote_head(self.root,"main"),receipt)

    def test_reject_unapproved_destination(self):
        child=self.retry_candidate()
        with self.assertRaisesRegex(ValueError,"Unknown authority branch"):
            publish_candidate(self.root,self.base,self.base,child,"source_audit","unrelated")
        self.assertEqual(remote_head(self.root,"main"),self.base)

    def test_primary_shallow_workflows_pin_immutable_scan_base_before_fetch(self):
        text=(Path(__file__).resolve().parents[1]/".github/workflows/auto_scan.yml").read_text()
        self.assertEqual(text.count("fetch-depth: 1"),2)
        self.assertNotIn("fetch-depth: 0",text)
        self.assertEqual(text.count("git update-ref refs/ttt/scan-base"),2)
        self.assertEqual(text.count("git fetch --no-tags --depth=1 origin +refs/heads/main:refs/remotes/origin/main"),2)
        self.assertEqual(text.count("python -m scanner.state_merge --local-dir /tmp/scanner-memory-local --repo-root ."),2)
        for block in text.split("      - name: Save persistent scanner memory")[1:]:
            self.assertLess(block.index('SCAN_BASE="$(git rev-parse HEAD)"'),block.index('git update-ref refs/ttt/scan-base "$SCAN_BASE"'))
            self.assertLess(block.index('git update-ref refs/ttt/scan-base "$SCAN_BASE"'),block.index("for attempt in 1 2 3; do"))
            self.assertLess(block.index("git fetch --no-tags --depth=1"),block.index("git reset --hard origin/main"))
            self.assertIn('--expected "$SCAN_BASE" --current HEAD^ --candidate HEAD --writer scanner --branch main',block)
            self.assertIn("unsaved-scanner-state-",block)

    def test_backup_shallow_workflow_pin_immutable_scan_base_before_fetch(self):
        text=(Path(__file__).resolve().parents[1]/".github/workflows/priority_backup.yml").read_text()
        self.assertEqual(text.count("fetch-depth: 1"),1)
        self.assertNotIn("fetch-depth: 0",text)
        self.assertEqual(text.count("git update-ref refs/ttt/scan-base"),1)
        self.assertEqual(text.count("git fetch --no-tags --depth=1 origin +refs/heads/main:refs/remotes/origin/main"),1)
        self.assertEqual(text.count("python -m scanner.state_merge --local-dir /tmp/scanner-memory-local --repo-root ."),1)
        for block in text.split("      - name: Save persistent scanner memory")[1:]:
            self.assertLess(block.index('SCAN_BASE="$(git rev-parse HEAD)"'),block.index('git update-ref refs/ttt/scan-base "$SCAN_BASE"'))
            self.assertLess(block.index('git update-ref refs/ttt/scan-base "$SCAN_BASE"'),block.index("for attempt in 1 2 3; do"))
            self.assertLess(block.index("git fetch --no-tags --depth=1"),block.index("git reset --hard origin/main"))
            self.assertIn('--expected "$SCAN_BASE" --current HEAD^ --candidate HEAD --writer scanner --branch main',block)
            self.assertIn("unsaved-scanner-state-",block)

    def test_shallow_primary_full_merge_matches_full_checkout_and_rejects_old_snapshot(self):
        import shutil
        from scanner.state_merge import STATE_FILES, STATE_COLLECTIONS, LIST_STATES, merge_state_files, validate_state_tree
        from scripts.state_generation import SCOPES
        self.assertEqual(set(STATE_FILES),set(SCOPES["scanner"]))
        for path in STATE_FILES:
            name=Path(path).stem
            value=[] if name in LIST_STATES else {key:kind() for key,kind in STATE_COLLECTIONS.get(name,{}).items()}
            self.put(path,value)
        old={"last_seen":"2026-12-27","sheets_receipt":["old","agency","https://example.invalid/old"]}
        self.put("data/seen_documents.json",{"documents":{"old":old},"urls":{"https://example.invalid/old":"old"}})
        self.put("data/sheets_export_queue.json",{"items":[{"package_id":"acked","new_docs":[{"identity":"old"}]}]})
        self.put("data/pdf_completion_queue.json",{"items":{"ack":{"status":"ready"},"conflict":{"status":"ready","last_error":"URL_CONFLICT"}}})
        self.put("data/scheduler_health.json",{"marker":"not owned by scanner"})
        baseline=self.commit("valid complete scanner baseline")
        self.git("push","-q","origin",baseline+":refs/heads/main")
        shallow=self.shallow_clone()
        snapshot=self.root.parent/"scan-snapshot"
        for path in STATE_FILES:
            p=snapshot/path
            p.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(shallow/path,p)
        def update(path,value):
            (snapshot/("data/"+path+".json")).write_text(json.dumps(value),encoding="utf-8")
        update("seen_documents",{"documents":{"old":old,"new":{"last_seen":"2026-12-28"}},"urls":{"https://example.invalid/old":"old","https://example.invalid/new":"new"}})
        update("sheets_export_queue",{"items":[{"package_id":"new-pending","new_docs":[{"identity":"new"}]}]})
        update("pdf_completion_queue",{"items":{"ack":{"status":"delivered"},"conflict":{"status":"ready","last_error":"URL_CONFLICT"}}})
        update("scan_history",[{"finished_at":"2026-12-28T05:30:00Z","sources":37}])
        update("document_relationships",[{"source_doc_number":"1/2026/QĐ-UBND","source_url":"https://example.invalid/new","referenced_doc_number":"2/2026/QĐ-UBND"}])
        update("relationship_scan_state",{"next_candidate":7})
        update("review_queue",{"items":{"lead":{"status":"pending","attempts":2}}})
        update("discovered_sources",{"items":{"https://example.invalid":{"status":"active","attempts":1}}})
        update("source_retry_queue",{"items":{"https://example.invalid":{"status":"retry_pending","last_failed_at":"2026-12-28"}}})
        update("sequence_audit_state",{"references":{"ref":{"last_checked_at":"2026-12-28"}}})
        update("document_trace",{"documents":{"new":{"last_updated_at":"2026-12-28"}}})
        update("deep_article_memory",{"items":{"article":{"updated_at":"2026-12-28","status":"checked"}}})
        update("sheets_bootstrap",{"bootstrapped":True})
        validate_state_tree(snapshot)
        # A normal code-only update must not force a re-scan or lose local receipts.
        self.put("code.json",{"revision":2})
        current=self.commit("code only advance")
        self.git("push","-q","origin",current+":refs/heads/main")
        git(shallow,"update-ref","refs/ttt/scan-base",baseline)
        git(shallow,"fetch","--no-tags","--depth=1","origin","+refs/heads/main:refs/remotes/origin/main")
        git(shallow,"reset","--hard","origin/main")
        self.assertEqual(git(shallow,"rev-parse","refs/ttt/scan-base").decode().strip(),baseline)
        self.assertEqual(git(shallow,"cat-file","-t",baseline).decode().strip(),"commit")
        self.assertEqual(git(shallow,"rev-parse","HEAD").decode().strip(),current)
        scheduler_before=(shallow/"data/scheduler_health.json").read_bytes()
        merge_state_files(snapshot,self.root)
        merge_state_files(snapshot,shallow)
        for path in STATE_FILES:
            self.assertEqual((shallow/path).read_bytes(),(self.root/path).read_bytes(),path)
        self.assertEqual((shallow/"data/scheduler_health.json").read_bytes(),scheduler_before)
        git(shallow,"add",*STATE_FILES)
        git(shallow,"commit","-qm","full scanner merge")
        candidate=git(shallow,"rev-parse","HEAD").decode().strip()
        proof=publish_candidate(shallow,baseline,current,candidate,"scanner","main")
        self.assertTrue(proof["published"])
        self.assertEqual(proof["changed_files"],len(STATE_FILES))
        self.assertEqual(remote_head(shallow,"main"),candidate)
        self.assertEqual(json.loads((shallow/"data/sheets_export_queue.json").read_text())["items"][0]["package_id"],"new-pending")
        pdf=json.loads((shallow/"data/pdf_completion_queue.json").read_text())["items"]
        self.assertEqual(pdf["ack"]["status"],"delivered")
        self.assertEqual(pdf["conflict"]["last_error"],"URL_CONFLICT")
        self.assertEqual(json.loads((shallow/"data/seen_documents.json").read_text())["documents"]["old"],old)
        # The pinned initial generation cannot authorize a stale full queue.
        stale=self.write_shallow(shallow,"data/sheets_export_queue.json",{"items":[{"package_id":"acked"}]},"stale complete queue")
        with self.assertRaisesRegex(ValueError,"Stale runtime generation"):
            publish_candidate(shallow,baseline,candidate,stale,"scanner","main")
        self.assertEqual(remote_head(shallow,"main"),candidate)
