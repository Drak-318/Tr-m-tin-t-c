"""Isolated historical proofs must survive serialized publication."""
from copy import deepcopy
from datetime import datetime,timezone
import unittest
from unittest.mock import patch
from scripts.pdf_worker import verification_changes,merge
from scanner.pdf_completion import (triage_verified_old,triage_pdf_backlog,
    HISTORICAL_PDF_TRIAGE_REASON)
from scanner.normalizer import is_personal_or_one_off_document,classify_for_delivery

REF="10/2026/TT-BTC"
URL="https://cdn.thuvienphapluat.vn/uploads/nhadat/2026/NTTU/11022026/TT-10.pdf"
NOW=datetime(2026,12,30,tzinfo=timezone.utc)
PROOF={"doc_number":REF,"date":"2026-02-04","agency":"Bộ Tài chính",
       "attachment_kind":"pdf","attachment_url":URL,"date_source":"document_first_page","header_evidence":True}
def pending(title="Thông tư 10/2026/TT-BTC"):
    return {"doc_number":REF,"status":"pending","title":title,"attempts":45,"sources":[]}

class HistoricalProofTransport(unittest.TestCase):
    def test_verified_old_mirror_reaches_serialized_triage_without_delivery(self):
        old=pending()
        before={REF:deepcopy(old)}
        isolated={REF:{**old,"attempts":46,"status":"ready","proof":PROOF,"lookup_status":"verified"}}
        self.assertTrue(triage_verified_old({"items":isolated},REF,isolated[REF],NOW)[0])
        self.assertEqual(isolated[REF]["status"],"excluded_old")
        changes=verification_changes(before,isolated,NOW)
        self.assertEqual(changes[REF][1]["status"],"ready")
        self.assertEqual(changes[REF][1]["proof"],PROOF)
        self.assertNotIn("triage_reason",changes[REF][1])
        self.assertEqual(isolated[REF]["status"],"excluded_old")
        shared={"items":deepcopy(before)}
        self.assertEqual(merge(shared,changes),1)
        with patch("scanner.pdf_completion.pdf_candidate_hints",return_value={}):
            self.assertEqual(triage_pdf_backlog(shared,NOW)["excluded_old"],1)
        self.assertEqual(shared["items"][REF]["status"],"excluded_old")
        self.assertEqual(shared["items"][REF]["proof"],PROOF)
        self.assertNotIn("receipt_status",shared["items"][REF])

    def test_no_stale_or_incomplete_terminal_decisions_are_transported(self):
        before={REF:pending()}
        after={**before[REF],"status":"excluded_old","triage_reason":HISTORICAL_PDF_TRIAGE_REASON}
        for proof in ({},{**PROOF,"date":"2026-12-30"},{**PROOF,"doc_number":"11/2026/TT-BTC"},
                      {**PROOF,"date_source":"issue_date_detail"},{**PROOF,"attachment_kind":"html"},
                      {**PROOF,"attachment_url":"file:///tmp/10.pdf"}):
            self.assertEqual(verification_changes(before,{REF:{**after,"proof":proof}},NOW),{})
        self.assertEqual(verification_changes(before,{REF:{**after,"proof":PROOF,"triage_reason":"Metadata only"}},NOW),{})
        change=verification_changes(before,{REF:{**after,"proof":PROOF}},NOW)
        for different in ({"status":"delivered"},{"previous_link":"https://example.org/new"},{"attempts":46}):
            latest={"items":{REF:{**before[REF],**different}}}
            self.assertEqual(merge(latest,change),0)
            self.assertEqual(latest["items"][REF]["status"],different.get("status","pending"))

    def test_conflicting_reference_is_recomputed_under_publisher_lock(self):
        before={REF:pending("Thông tư 191/2026/TT-BTC sửa đổi quy định")}
        isolated={REF:{**before[REF],"status":"ready","proof":PROOF}}
        self.assertEqual(triage_verified_old({"items":isolated},REF,isolated[REF],NOW),(True,True))
        self.assertIn("191/2026/TT-BTC",isolated)
        changes=verification_changes(before,isolated,NOW)
        self.assertNotIn("191/2026/TT-BTC",changes)
        self.assertNotIn("conflicting_new_reference",changes[REF][1])
        shared={"items":deepcopy(before)}
        self.assertEqual(merge(shared,changes),1)
        with patch("scanner.pdf_completion.pdf_candidate_hints",return_value={}):
            stats=triage_pdf_backlog(shared,NOW)
        self.assertEqual(stats,{"excluded_old":1,"number_conflict":1})
        self.assertEqual(shared["items"]["191/2026/TT-BTC"]["status"],"pending")

    def test_actual_lamdong_certificate_case_without_person_name(self):
        title="Quyết định số 5876/QĐ-UBND Về việc thu hồi Chứng chỉ hành nghề luật sư"
        n="5876/QĐ-UBND"
        self.assertTrue(is_personal_or_one_off_document(title,"Quyết định",n))
        self.assertTrue(is_personal_or_one_off_document("Về việc thu hồi Chứng chỉ hành nghề luật sư","Quyết định",n))
        self.assertEqual(classify_for_delivery(title,"UBND tỉnh Lâm Đồng","Quyết định",n,"Địa phương",issue_date="2026-12-17"),(False,98))
        for other in ("Quyết định ban hành quy trình thu hồi Chứng chỉ hành nghề luật sư",
                      "Quyết định quy định thẩm quyền thu hồi Chứng chỉ hành nghề luật sư",
                      "Quyết định về việc thu hồi Chứng chỉ hành nghề luật sư và điều chỉnh chính sách"):
            self.assertFalse(is_personal_or_one_off_document(other,"Quyết định",n))
        self.assertFalse(is_personal_or_one_off_document("Về việc thu hồi Chứng chỉ hành nghề luật sư","Thông tư","1/2026/TT-BTP"))
