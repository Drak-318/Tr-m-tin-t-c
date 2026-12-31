import copy
import hashlib
import unittest
from datetime import datetime, timedelta, timezone

from scanner.scan_budget import RunTransportGuard,chronic_connect_probe_policy
from scanner.persistent_memory import _apply_source_scan_result
from scanner.pdf_file_roles import is_supplement_pdf
from scanner.pdf_completion import (BNV41_REF,BNV41_MAIN,BNV41_SUPPLEMENT,
    hold_audited_bnv41_supplement,eligible_ready_delivery,completion_document)

class BroadProbeAndSupplementGuardTests(unittest.TestCase):
    def test_stagger_only_broad_chronic_and_force_browser_after_two(self):
        source={"url":"https://a.gov.vn/list"}
        now=datetime(2026,12,31,8,tzinfo=timezone.utc)
        phase=int(hashlib.sha256(source["url"].encode()).hexdigest()[:8],16)%3
        while int(now.timestamp())//1800%3==phase:
            now+=timedelta(minutes=30)
        transport={"origin":["https","a.gov.vn",443],"kind":"connect_timeout","exact_request_url":source["url"]}
        row={"url":source["url"],"status":"retry_pending","attempts":30,"primary_access_ok":False,
             "http_status":None,"last_items_collected":0,"fallback_used":False,
             "last_error":"TIMEOUT: truncated long URL","primary_transport":transport,
             "first_failed_at":(now-timedelta(days=5)).isoformat(),"last_failed_at":(now-timedelta(hours=1)).isoformat(),
             "browser_attempted":False,"browser_status":"deferred_after_repeated_timeout"}
        self.assertFalse(chronic_connect_probe_policy(source,{},row,now=now)["defer_browser"])
        self.assertTrue(chronic_connect_probe_policy(source,{},row,now=now,stagger=True)["defer_browser"])
        self.assertFalse(chronic_connect_probe_policy(source,{},dict(row,browser_deferred_streak=2),now=now,stagger=True)["defer_browser"])
        self.assertEqual(chronic_connect_probe_policy(source,{},dict(row,primary_transport={**transport,"exact_request_url":"https://a.gov.vn/else"}),now=now,stagger=True),{})
        queue={"items":{source["url"]:row}}
        result={"primary_access_ok":False,"items":[],"browser_status":"deferred_after_repeated_timeout","primary_transport":transport}
        _apply_source_scan_result(queue,source,result,observed_at=now)
        self.assertEqual(queue["items"][source["url"]]["browser_deferred_streak"],2)
        self.assertEqual(queue["items"][source["url"]]["primary_transport"],transport)
        _apply_source_scan_result(queue,source,dict(result,browser_status="error:TimeoutError"),observed_at=now)
        self.assertEqual(queue["items"][source["url"]]["browser_deferred_streak"],0)

    def test_retained_lead_never_masks_two_exact_failed_paths(self):
        guard=RunTransportGuard()
        def result(url):
            return {"primary_access_ok":False,"primary_item_count":0,"items":[],
                    "document_leads":[{"title":"previously discovered lead"}],
                    "primary_transport":{"exact_request_url":url,"origin":["https","a.gov.vn",443],"kind":"connect_timeout"}}
        a={"url":"https://a.gov.vn/a"}; b={"url":"https://a.gov.vn/b"}
        guard.observe(a,result(a["url"]))
        for mutation in ({"http_status":429},{"primary_item_count":1},{"browser_status":"success"},
                         {"feed_supplement_used":True},{"fallback_used":True},{"primary_transport":{"kind":"connect_timeout"}}):
            guard.observe(b,{**result(b["url"]),**mutation})
            self.assertFalse(guard.blocked(b))
        guard.observe(b,result(b["url"]))
        self.assertTrue(guard.blocked(b))
        self.assertFalse(guard.blocked({"url":"https://www.a.gov.vn/b"}))
        guard.observe(b,{"primary_access_ok":True})
        self.assertFalse(guard.blocked(a))

    def test_supplement_role_strict_and_receipt_reopened_only_with_exact_evidence(self):
        now=datetime(2026,12,31,8,tzinfo=timezone.utc)
        self.assertTrue(is_supplement_pdf(BNV41_SUPPLEMENT))
        self.assertFalse(is_supplement_pdf(BNV41_MAIN))
        self.assertFalse(is_supplement_pdf(BNV41_SUPPLEMENT.replace("datafiles.chinhphu.vn","example.org")))
        row={"doc_number":BNV41_REF,"agency":"Bộ Nội vụ","link":BNV41_SUPPLEMENT,
             "attachment_url":BNV41_SUPPLEMENT,"fingerprint":"7c340f131b9670cc1086578b9e315e447df26eb296057690b47c0ff8f77188d0",
             "sheets_receipt":[BNV41_REF,"Bộ Nội vụ",BNV41_SUPPLEMENT]}
        task={"doc_number":BNV41_REF,"status":"delivered","receipt_status":"pdf_updated",
              "previous_link":"https://chinhphu.vn/?pageid=27160&docid=221005",
              "proof":{"attachment_url":BNV41_SUPPLEMENT,"date":"2026-12-30"}}
        self.assertIsNone(completion_document(task,now,{}))
        for key,val in (("fingerprint","wrong"),("sheets_receipt",[]),("agency","other"),("link",BNV41_MAIN)):
            queue={"items":{BNV41_REF:copy.deepcopy(task)}}
            self.assertFalse(hold_audited_bnv41_supplement(queue,{**row,key:val},now))
            self.assertEqual(queue["items"][BNV41_REF],task)
        queue={"items":{BNV41_REF:copy.deepcopy(task)}}
        self.assertTrue(hold_audited_bnv41_supplement(queue,row,now))
        held=queue["items"][BNV41_REF]
        self.assertEqual(held["proof"]["attachment_url"],BNV41_MAIN)
        self.assertEqual(held["prior_supplement_receipt"]["proof"],task["proof"])
        self.assertEqual(held["delivery_error"],"PDF_CONFLICT")
        self.assertNotIn("receipt_status",held)
        self.assertFalse(eligible_ready_delivery(queue,now,{}))
        self.assertFalse(hold_audited_bnv41_supplement(queue,row,now))
