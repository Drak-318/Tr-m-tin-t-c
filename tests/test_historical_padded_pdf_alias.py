import copy
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

from scanner.pdf_completion import (HISTORICAL_PADDED_ALIAS, audited_pdf_proof,
    pdf_candidate_hints, triage_pdf_backlog, schedule)


class HistoricalPaddedPdfAliasTests(unittest.TestCase):
    def setUp(self):
        self.a=HISTORICAL_PADDED_ALIAS
        self.ref=self.a["queued_ref"]
        self.printed=self.a["printed_ref"]
        self.now=datetime(2026,12,28,14,tzinfo=timezone.utc)
        self.row={"doc_number":self.ref,"status":"pending","title":self.a["title"],
                  "sources":[self.a["source"]],"attempts":62,
                  "candidate_checks":{self.a["source"]:4},"retry_after":"2026-12-29T10:39:38+00:00"}
        self.hints=pdf_candidate_hints()

    def test_actual_legacy_alias_preserves_printed_number_and_history(self):
        queue={"items":{self.ref:self.row}}
        self.assertEqual(triage_pdf_backlog(queue,self.now),{"excluded_old":1,"number_conflict":0})
        self.assertEqual(self.row["status"],"excluded_old")
        self.assertEqual(self.row["doc_number"],self.ref)
        self.assertEqual(self.row["resolved_doc_number"],self.printed)
        self.assertEqual(self.row["proof"]["doc_number"],self.printed)
        self.assertEqual(self.row["proof"]["audit_sha256"],self.a["sha256"])
        self.assertEqual(self.row["proof"]["date"],"2026-03-31")
        self.assertEqual(self.row["attempts"],62)
        self.assertIn(self.a["source"],self.row["sources"])
        self.assertEqual(self.row["candidate_checks"][self.a["source"]],4)
        self.assertNotIn("receipt_status",self.row)
        self.assertNotIn("retry_after",self.row)
        self.assertEqual(triage_pdf_backlog(queue,self.now)["excluded_old"],0)
        self.assertFalse(schedule(queue,{"doc_number":self.ref,"title":self.a["title"],"link":self.a["source"]},now=self.now))
        self.assertNotIn(self.printed,queue["items"])

    def test_no_global_leading_zero_alias(self):
        for change in ({"title":"Một văn bản khác"},{"sources":["https://example.org/other"]},
                       {"sources":[self.a["source"],"https://example.org/other"]},
                       {"doc_number":"3/2026/TT-NHNN"},{"status":"ready"},
                       {"previous_link":"https://example.org/existing"}):
            with self.subTest(change=change):
                row={**self.row,**change}
                before=copy.deepcopy(row)
                q={"items":{self.ref:row}}
                self.assertEqual(triage_pdf_backlog(q,self.now)["excluded_old"],0)
                self.assertEqual(row,before)

    def test_changed_hash_or_stale_audit_never_closes_alias(self):
        for change in ({"sha256":"0"*64},{"checked_at":"2026-12-01"},{"triage_only":False},
                       {"url":"https://datafiles.chinhphu.vn/other.pdf"}):
            hints=copy.deepcopy(self.hints)
            hints[self.printed].update(change)
            row=copy.deepcopy(self.row)
            with patch("scanner.pdf_completion.pdf_candidate_hints",return_value=hints):
                self.assertEqual(triage_pdf_backlog({"items":{self.ref:row}},self.now)["excluded_old"],0)
            self.assertEqual(row,self.row)

    def test_printed_ref_is_history_only_and_separate_task_untouched(self):
        exact={"doc_number":self.printed,"status":"pending"}
        self.assertEqual(audited_pdf_proof(self.printed,exact,self.hints,self.now,triage_only=True)["doc_number"],self.printed)
        self.assertFalse(audited_pdf_proof(self.printed,exact,self.hints,self.now))
        ready={"doc_number":self.printed,"status":"delivered","receipt_status":"pdf_updated"}
        q={"items":{self.ref:self.row,self.printed:ready}}
        self.assertEqual(triage_pdf_backlog(q,self.now)["excluded_old"],1)
        self.assertEqual(q["items"][self.printed],ready)
