"""Exact signed 119/2026 TT-BGDĐT audit remains subject to receipt."""
import unittest
from datetime import datetime,timezone
from scanner.pdf_completion import audited_pdf_proof,pdf_candidate_hints,select_due,eligible_ready_delivery

class Ministry119Audit(unittest.TestCase):
    def test_actual_full_ministry_pdf_prioritizes_pending_without_delivery(self):
        ref="119/2026/TT-BGDĐT"
        now=datetime(2026,12,30,11,6,tzinfo=timezone.utc)
        row={"doc_number":ref,"status":"pending","retry_after":"2026-12-30T12:32:17+00:00"}
        hints=pdf_candidate_hints()
        proof=audited_pdf_proof(ref,row,hints,now)
        self.assertEqual(proof["doc_number"],ref)
        self.assertEqual(proof["date"],"2026-12-29")
        self.assertEqual(proof["agency"],"Bộ Giáo dục và Đào tạo")
        self.assertEqual(proof["audit_sha256"],"bf807769ef0561a346ba6214e367a350acdade4006371497d9adf5b8baa11eb5")
        self.assertEqual(proof["attachment_url"],"https://moet.gov.vn/upload/2007219/20261230/119_2026_TT_BGDDT.signed_2c8e_79ba7.pdf")
        que={"items":{ref:row}}
        self.assertEqual([n for n,_ in select_due(que,1,now,include_ready=False)],[ref])
        self.assertEqual(eligible_ready_delivery(que,now),[])
        self.assertFalse(row.get("receipt_status"))
        self.assertFalse(audited_pdf_proof(ref,row,hints,datetime(2027,1,8,tzinfo=timezone.utc)))
