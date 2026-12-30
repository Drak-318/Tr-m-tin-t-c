"""The independent verifier can stage an exact fresh audit, not duplicate scans."""
import copy
import unittest
from datetime import datetime,timezone,timedelta
from unittest.mock import patch
from scanner.pdf_completion import (pdf_candidate_hints,pdf_lane_view,select_due,process_queue,
                                    eligible_ready_delivery,audited_pdf_proof)
from scripts.pdf_worker import verification_changes,merge

REF="119/2026/TT-BGDĐT"
NOW=datetime(2026,12,30,12,16,tzinfo=timezone.utc)
class FreshAuditedWorker(unittest.TestCase):
    def setUp(self):
        self.hints=pdf_candidate_hints()
        self.fresh={"doc_number":REF,"status":"pending","origin":"discovery",
                    "first_discovered_at":"2026-12-30T09:44:12+00:00","retry_after":"2026-12-30T12:32:17+00:00"}
        self.other={"doc_number":"463/2026/NĐ-CP","status":"pending","origin":"discovery",
                    "first_discovered_at":"2026-12-30T10:13:09+00:00"}
        self.backlog={"doc_number":"151/2026/TT-BCA","status":"pending","origin":"discovery",
                      "first_discovered_at":"2026-12-27T10:13:09+00:00"}
    def test_fresh_real_audit_included_only_by_opt_in(self):
        queue={"items":{REF:self.fresh,self.other["doc_number"]:self.other,self.backlog["doc_number"]:self.backlog}}
        saved=copy.deepcopy(queue)
        self.assertEqual(list(pdf_lane_view(queue,"backlog",NOW)["items"]),[self.backlog["doc_number"]])
        allowed=pdf_lane_view(queue,"backlog",NOW,include_fresh_audits=True)
        self.assertEqual(set(allowed["items"]),{REF,self.backlog["doc_number"]})
        self.assertEqual([n for n,_ in select_due(allowed,1,NOW,include_ready=False)],[REF])
        self.assertEqual(queue,saved)
        self.assertEqual(eligible_ready_delivery(queue,NOW),[])
    def test_unverified_hint_expired_or_ready_cannot_enter_fresh_audit_lane(self):
        hint={"url":self.hints[REF]["url"]}
        for bad in (hint,{**self.hints[REF],"checked_at":"2026-12-20"}):
            with patch("scanner.pdf_completion.pdf_candidate_hints",return_value={REF:bad}):
                self.assertFalse(pdf_lane_view({"items":{REF:self.fresh}},"backlog",NOW,include_fresh_audits=True)["items"])
        ready={**self.fresh,"status":"ready"}
        self.assertFalse(pdf_lane_view({"items":{REF:ready}},"backlog",NOW,include_fresh_audits=True)["items"])
    def test_verify_only_transports_proof_without_receipt_or_stale_overwrite(self):
        row={**self.fresh,"retry_after":(datetime.now(timezone.utc)+timedelta(hours=1)).isoformat(),
             "first_discovered_at":datetime.now(timezone.utc).isoformat()}
        # Actual runtime clock may differ in local test execution; use a
        # mocked proof tied to the exact verified audit, not a filename hint.
        proof=audited_pdf_proof(REF,self.fresh,self.hints,NOW)
        other={**self.other,"first_discovered_at":row["first_discovered_at"]}
        queue={"items":{REF:row,other["doc_number"]:other},"subjects":{}}
        before=copy.deepcopy(queue["items"])
        with patch("scanner.pdf_completion.audited_pdf_proof",side_effect=lambda n,r,*a,**k:proof if n==REF and r["status"]=="pending" else {}),patch("scanner.pdf_completion.save_queue"),patch("scanner.pdf_completion.triage_pdf_backlog",return_value={"excluded_old":0,"number_conflict":0}),patch("scanner.pdf_completion.triage_verified_old",return_value=(0,0)),patch("scanner.pdf_completion.reconcile_consolidated_subjects",return_value=0),patch("scanner.pdf_completion.reconcile_audited_subjects",return_value=0),patch("scanner.pdf_completion.find_pdf",return_value=proof) as lookup:
            stats=process_queue(queue,{},limit=1,delivery_limit=0,lane="backlog",verify_only=True)
        self.assertEqual(stats["verified_checked"],1)
        self.assertEqual(stats["delivered"],0)
        self.assertEqual(lookup.call_count,1)
        self.assertEqual(queue["items"][REF]["status"],"ready")
        self.assertFalse(queue["items"][REF].get("receipt_status"))
        changes=verification_changes(before,queue["items"],NOW)
        self.assertEqual(set(changes),{REF})
        stale={"items":copy.deepcopy(before)}
        stale["items"][REF]["attempts"]=99
        self.assertEqual(merge(stale,changes),0)
        target={"items":copy.deepcopy(before)}
        self.assertEqual(merge(target,changes),1)
        self.assertEqual(target["items"][REF]["status"],"ready")
