import copy
import unittest
from unittest.mock import patch
from scripts import central_issuer_repair as repair

class CentralIssuerRepairTests(unittest.TestCase):
    def setUp(self):
        self.repairs=repair.load_repairs()
        self.state={"version":1,"documents":{},"urls":{}}
        for e in self.repairs:
            self.state["documents"][e["memory_identity"]]={"doc_number":e["ref"],"doc_type":e["doc_type"],"title":e["title"],
                "link":e["url"],"agency":e["old_agency"],"fingerprint":e["fingerprint"],"document_date":e["issue_date"],
                "date_basis":"issue_date","sheets_receipt":[e["ref"],e["old_agency"],e["url"]],"category":"preserve","last_seen":"2026-12-28"}
            self.state["urls"][e["url"]]=e["memory_identity"]
        e=next(e for e in self.repairs if e["ref"]=="66/2026/TT-BYT")
        self.state["documents"][e["memory_identity"]]["sheets_receipt"]=[e["ref"],e["agency"],e["url"]]
        self.verified=[{"ref":e["ref"],"url":e["url"],"agency":e["agency"],"identity":e["memory_identity"],"fingerprint":e["fingerprint"]} for e in self.repairs]

    def test_exact_manifest_and_runtime_update_preserve_everything_else(self):
        self.assertEqual(len(self.repairs),12)
        before=copy.deepcopy(self.state)
        repair.apply_verified_memory(self.state,self.repairs,self.verified)
        expected=copy.deepcopy(before)
        for e in self.repairs:
            row=expected["documents"][e["memory_identity"]]
            row["agency"]=e["agency"]
            row["sheets_receipt"]=[e["ref"],e["agency"],e["url"]]
        self.assertEqual(self.state,expected)
        repair.apply_verified_memory(self.state,self.repairs,self.verified)
        self.assertEqual(self.state,expected)

    def test_wrong_stale_record_or_receipt_never_edits_state(self):
        for changed in [{"agency":"Unknown"},{"fingerprint":"changed"},{"document_date":"2026-12-25"},{"sheets_receipt":None},{"date_basis":"source_posted_date"}]:
            bad=copy.deepcopy(self.state)
            bad["documents"][self.repairs[0]["memory_identity"]].update(changed)
            previous=copy.deepcopy(bad)
            with self.assertRaises(RuntimeError):repair.apply_verified_memory(bad,self.repairs,self.verified)
            self.assertEqual(bad,previous)
        for wrong in [self.verified[:-1],self.verified+[self.verified[0]],[{**self.verified[0],"agency":"wrong"}]+self.verified[1:]]:
            before=copy.deepcopy(self.state)
            with self.assertRaises(RuntimeError):repair.apply_verified_memory(self.state,self.repairs,wrong)
            self.assertEqual(self.state,before)

    @patch.object(repair,"_post")
    @patch.object(repair,"check_receiver_version",return_value={"version":"15.17"})
    def test_legacy_receiver_fail_closed(self,health,post):
        with patch.object(repair,"load_state",return_value=self.state),patch.object(repair,"_write_json") as write:
            with self.assertRaises(RuntimeError):repair.run(True)
            post.assert_not_called()
            write.assert_not_called()

    @patch.object(repair,"_post")
    @patch.object(repair,"check_receiver_version",return_value={"version":"15.18","central_issuer_repair":1})
    def test_preview_no_write_apply_exact_verified_readback_and_idempotence(self,health,post):
        digest="a"*64
        preview={"status":"central_issuer_repair_preview","count":12,"digest":digest}
        applied={"status":"central_issuer_repair_applied","count":12,"digest":digest,"verified":self.verified}
        with patch.object(repair,"load_state",return_value=self.state),patch.object(repair,"_write_json") as write:
            post.return_value=preview
            self.assertEqual(repair.run(),preview)
            self.assertEqual(post.call_count,1)
            write.assert_not_called()
            post.reset_mock();post.side_effect=[preview,applied]
            self.assertEqual(repair.run(True),applied)
            self.assertEqual(post.call_count,2)
            self.assertEqual(post.call_args.args[0]["digest"],digest)
            self.assertEqual(post.call_args.kwargs["attempts"],1)
            write.assert_called_once()
            post.reset_mock();write.reset_mock()
            post.side_effect=[{**preview,"count":0},{**applied,"count":0}]
            self.assertEqual(repair.run(True)["count"],0)
            self.assertEqual(post.call_count,2)
            write.assert_called_once()

    @patch.object(repair,"_post")
    @patch.object(repair,"check_receiver_version",return_value={"version":"15.18","central_issuer_repair":1})
    def test_bad_readback_never_persists_memory(self,health,post):
        digest="a"*64
        post.side_effect=[{"status":"central_issuer_repair_preview","count":12,"digest":digest},
                          {"status":"central_issuer_repair_applied","count":12,"digest":digest,"verified":self.verified[:-1]}]
        with patch.object(repair,"load_state",return_value=self.state),patch.object(repair,"_write_json") as write:
            with self.assertRaises(RuntimeError):repair.run(True)
            write.assert_not_called()

class AdditionalIssuerRepairTests(unittest.TestCase):
    def make_state(self,batch):
        entries=repair.load_repairs(batch)
        state={"documents":{},"urls":{}}
        for e in entries:
            state["documents"][e["memory_identity"]]={"doc_number":e["ref"],"doc_type":e["doc_type"],
                "title":e["title"],"link":e["url"],"agency":e["old_agency"],"fingerprint":e["fingerprint"],
                "document_date":e["issue_date"],"date_basis":e.get("state_date_basis","issue_date"),
                "sheets_receipt":[e["ref"],e["old_agency"],e["url"]],"category":"preserved"}
            state["urls"][e["url"]]=e["memory_identity"]
        verified=[{"ref":e["ref"],"url":e["url"],"agency":e["agency"],"identity":e["memory_identity"],
                   "fingerprint":e["fingerprint"]} for e in entries]
        return entries,state,verified

    def test_independent_bounded_batches_preserve_old_receipts_and_date_basis(self):
        for batch,count in (("additional-ministry",4),("additional-vpqh",10)):
            entries,state,verified=self.make_state(batch)
            self.assertEqual(len(entries),count)
            before=copy.deepcopy(state)
            repair.apply_verified_memory(state,entries,verified)
            for e in entries:
                row=before["documents"][e["memory_identity"]]
                row["agency"]=e["agency"]
                row["sheets_receipt"]=[e["ref"],e["agency"],e["url"]]
            self.assertEqual(state,before)
        self.assertEqual(len(repair.load_repairs()),12)
        with self.assertRaises(ValueError):repair.load_repairs("all")

    def test_posted_date_basis_exception_only_for_three_exact_rows(self):
        entries,state,verified=self.make_state("additional-vpqh")
        for e in entries:
            changed=copy.deepcopy(state)
            row=changed["documents"][e["memory_identity"]]
            row["date_basis"]="issue_date" if e.get("state_date_basis") else "source_posted_date"
            before=copy.deepcopy(changed)
            with self.assertRaises(RuntimeError):repair.apply_verified_memory(changed,entries,verified)
            self.assertEqual(changed,before)

    @patch.object(repair,"_post")
    @patch.object(repair,"check_receiver_version",return_value={"version":"15.18","central_issuer_repair":1})
    def test_single_batch_capability_blocks_new_scope(self,health,post):
        _,state,_=self.make_state("additional-ministry")
        with patch.object(repair,"load_state",return_value=state),patch.object(repair,"_write_json") as write:
            with self.assertRaises(RuntimeError):repair.run(True,"additional-ministry")
            post.assert_not_called()
            write.assert_not_called()

    @patch.object(repair,"_post")
    @patch.object(repair,"check_receiver_version",return_value={"version":"15.18","central_issuer_repair":1,"central_issuer_repair_batches":1})
    def test_batch_apply_requires_exact_verified_readback(self,health,post):
        entries,state,verified=self.make_state("additional-ministry")
        digest="b"*64
        preview={"status":"central_issuer_repair_preview","count":4,"digest":digest}
        result={"status":"central_issuer_repair_applied","count":4,"digest":digest,"verified":verified}
        with patch.object(repair,"load_state",return_value=state),patch.object(repair,"_write_json") as write:
            post.side_effect=[preview,{**result,"verified":verified[:-1]}]
            with self.assertRaises(RuntimeError):repair.run(True,"additional-ministry")
            write.assert_not_called()
            post.reset_mock();post.side_effect=[preview,result]
            self.assertEqual(repair.run(True,"additional-ministry"),result)
            self.assertEqual(post.call_args.args[0]["repairs"],entries)
            self.assertEqual(post.call_args.kwargs["attempts"],1)
            write.assert_called_once()


if __name__=="__main__": unittest.main()
