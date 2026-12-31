import copy
from datetime import datetime, timezone, timedelta
import unittest
from unittest.mock import patch

from scripts.kcb_metadata_repair import (apply_verified_memory,expected_readback,load_repair,run,validate_state)


class KcbRepairTests(unittest.TestCase):
    def setUp(self):
        self.e=load_repair();e=self.e
        old={"doc_number":e["old_number"],"agency":e["old_agency"],"title":e["old_title"],"fingerprint":e["old_fingerprint"],
             "doc_type":e["doc_type"],"category":e["category"],"document_date":e["issue_date"],"date_basis":"issue_date",
             "link":e["url"],"source_url":e["url"],"attachment_url":e["url"],"attachment_kind":"pdf",
             "date_source":"document_first_page","sheets_receipt":[e["old_number"],e["old_agency"],e["url"]],
             "first_seen":"preserve","last_seen":"preserve","unrelated_field":"preserve"}
        self.state={"version":2,"documents":{e["old_identity"]:old,"other":{"doc_number":"999/QĐ-BYT"}},
                    "urls":{e["url"]:e["old_identity"],"https://example.gov.vn/other":"other"}}

    def test_confirmed_repair_same_url_no_data_loss(self):
        e=self.e;s=self.state;before=copy.deepcopy(s)
        self.assertEqual(validate_state(s,e),"old")
        result=apply_verified_memory(s,e,expected_readback(e))
        self.assertEqual(s,before)
        self.assertEqual(validate_state(result,e),"new")
        self.assertEqual(len(result["documents"]),len(s["documents"]))
        self.assertEqual(len(result["urls"]),len(s["urls"]))
        self.assertEqual(result["documents"]["other"],s["documents"]["other"])
        r=result["documents"][e["identity"]]
        self.assertEqual(r["legacy_identity_repair"]["old_title"],e["old_title"])
        self.assertEqual(r["legacy_identity_repair"]["old_identity"],e["old_identity"])
        self.assertEqual(r["unrelated_field"],"preserve")
        self.assertEqual(r["first_seen"],"preserve")
        self.assertIs(apply_verified_memory(result,e,expected_readback(e)),result)

    def test_stale_incomplete_duplicate_and_wrong_readback_rejected(self):
        e=self.e
        for mutate in (
            lambda s:s["documents"][e["old_identity"]].update(fingerprint="changed"),
            lambda s:s["documents"][e["old_identity"]].update(document_date="2026-12-26"),
            lambda s:s["documents"]["other"].update(doc_number=e["ref"]),
            lambda s:s["documents"].update({e["identity"]:{}}),
            lambda s:s["urls"].update({"https://example.gov.vn/foreign":e["old_identity"]}),
            lambda s:s["urls"].update({e["url"]:e["identity"]}),
        ):
            s=copy.deepcopy(self.state);mutate(s)
            with self.assertRaises(RuntimeError):validate_state(s,e)
        receipt=expected_readback(e);receipt["ref"]="wrong"
        with self.assertRaises(RuntimeError):apply_verified_memory(self.state,e,receipt)

    def test_no_live_capability_no_network_mutation(self):
        with patch("scripts.kcb_metadata_repair.load_state",return_value=self.state), \
             patch("scripts.kcb_metadata_repair.check_receiver_version",return_value={"version":"15.17"}), \
             patch("scripts.kcb_metadata_repair.verify_pdf_bytes") as check, \
             patch("scripts.kcb_metadata_repair._post") as post, \
             patch("scripts.kcb_metadata_repair._write_json") as save:
            with self.assertRaises(RuntimeError):run()
            check.assert_not_called();post.assert_not_called();save.assert_not_called()

    def test_readback_recovery_and_preview_only(self):
        e=self.e;digest="a"*64
        preview={"status":"kcb_metadata_repair_preview","count":0,"digest":digest}
        result={"status":"kcb_metadata_repair_applied","count":0,"digest":digest,"verified":expected_readback(e)}
        day=datetime(2026,12,31,9)
        with patch("scripts.kcb_metadata_repair.datetime") as clock,\
             patch("scripts.kcb_metadata_repair.load_state",return_value=self.state), \
             patch("scripts.kcb_metadata_repair.check_receiver_version",return_value={"kcb_metadata_repair":1}), \
             patch("scripts.kcb_metadata_repair.verify_pdf_bytes"), \
             patch("scripts.kcb_metadata_repair._post",side_effect=[preview,preview,result]) as post, \
             patch("scripts.kcb_metadata_repair._write_json") as save:
            clock.now.return_value=day
            self.assertEqual(run(),preview);save.assert_not_called()
            self.assertEqual(run(True),result)
            self.assertEqual(validate_state(save.call_args.args[1],e),"new")
            self.assertEqual(post.call_args.kwargs["attempts"],1)

    def test_no_apply_at_night(self):
        with patch("scripts.kcb_metadata_repair.datetime") as clock,\
             patch("scripts.kcb_metadata_repair.load_state") as state:
            clock.now.return_value=datetime(2026,12,31,1)
            with self.assertRaises(RuntimeError):run(True)
            state.assert_not_called()

    def test_serialized_readback_reconciles_only_exact_fresh_pair(self):
        import json
        from pathlib import Path
        from scripts.kcb_metadata_repair import reconcile_observed_sheet_readback, ROOT
        e=self.e; before=copy.deepcopy(self.state)
        evidence=json.loads((ROOT/"kcb_metadata_repair_manifest.json").read_text())["verified_sheet_readback"]
        now=datetime(2026,12,31,15,5,tzinfo=timezone.utc)
        with patch("scripts.kcb_metadata_repair._post") as post,patch("scripts.kcb_metadata_repair._write_json") as write:
            after=reconcile_observed_sheet_readback(self.state,now=now,readback=evidence)
            self.assertEqual(self.state,before)
            self.assertEqual(validate_state(after,e),"new")
            self.assertEqual(len(after["documents"]),len(before["documents"]))
            self.assertEqual(len(after["urls"]),len(before["urls"]))
            self.assertEqual(after["documents"][e["identity"]]["legacy_identity_repair"]["readback_basis"],evidence["basis"])
            self.assertIs(reconcile_observed_sheet_readback(after,now=now,readback=evidence),after)
            for field,bad in (("main_matches",2),("memory_matches",0),("basis","unverified"),("observed_at","2027-01-01T00:00:00+00:00"),("main",[]),("memory",[])):
                self.assertIs(reconcile_observed_sheet_readback(self.state,now=now,readback={**evidence,field:bad}),self.state)
            self.assertIs(reconcile_observed_sheet_readback(self.state,now=now+timedelta(days=1),readback=evidence),self.state)
            stale=copy.deepcopy(self.state);stale["documents"][e["old_identity"]]["fingerprint"]="changed"
            self.assertIs(reconcile_observed_sheet_readback(stale,now=now,readback=evidence),stale)
            post.assert_not_called();write.assert_not_called()

    def test_merge_never_resurrects_exact_audited_old_key(self):
        import json
        from scripts.kcb_metadata_repair import reconcile_merged_repair,reconcile_observed_sheet_readback,ROOT
        from scanner.state_merge import merge_seen_documents
        e=self.e;old=self.state;before=copy.deepcopy(old)
        evidence=json.loads((ROOT/"kcb_metadata_repair_manifest.json").read_text())["verified_sheet_readback"]
        new=reconcile_observed_sheet_readback(old,now=datetime(2026,12,31,15,5,tzinfo=timezone.utc),readback=evidence)
        for remote,local in ((old,new),(new,old)):
            merged=merge_seen_documents(remote,local)
            self.assertEqual(merged,new)
            self.assertEqual(validate_state(merged,e),"new")
            self.assertEqual(len(merged["documents"]),len(old["documents"]))
        self.assertEqual(old,before)
        corrupted=copy.deepcopy(new);corrupted["documents"][e["old_identity"]]=old["documents"][e["old_identity"]]
        self.assertEqual(reconcile_merged_repair(corrupted),new)
        self.assertEqual(merge_seen_documents(corrupted,corrupted),corrupted)
        self.assertEqual(merge_seen_documents(corrupted,new),new)
        self.assertEqual(merge_seen_documents(new,corrupted),new)
        # Changed old metadata or untrusted/replaced new marker is not
        # authorized by the exact historical proof. Retain both records.
        for mutate in (
            lambda x:x["documents"][e["old_identity"]].update(unrelated_field="changed"),
            lambda x:x["documents"][e["identity"]]["legacy_identity_repair"].update(readback_at="2025-12-31T00:00:00+00:00"),
            lambda x:x["documents"][e["identity"]].update(title="different"),
            lambda x:x["urls"].update({"https://example.gov.vn/extra":e["identity"]}),
        ):
            bad=copy.deepcopy(corrupted);mutate(bad)
            self.assertIs(reconcile_merged_repair(bad),bad)
