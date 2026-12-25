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
