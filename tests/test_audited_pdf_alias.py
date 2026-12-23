import copy
import json
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

from scanner.pdf_completion import completion_document, repair_receipts, select_ready_delivery

class AuditedPdfAliasTests(unittest.TestCase):
    def setUp(self):
        self.ref = "102/2026/TT-BGDĐT"
        self.source = "https://datafiles.chinhphu.vn/cpp/files/vbpq/2026/12/102-bgddt.signed.pdf"
        self.existing = "https://moet.gov.vn/upload/102.pdf"
        self.now = datetime(2026, 12, 23, tzinfo=timezone.utc)
        self.row = {
            "status": "ready", "doc_number": self.ref, "delivery_error": "PDF_CONFLICT",
            "retry_after": "2026-12-24T00:00:00+00:00",
            "proof": {"doc_number": self.ref, "attachment_url": self.source, "date": "2026-11-30",
                      "attachment_kind": "pdf", "date_source": "document_first_page",
                      "title": "Hướng dẫn tổ chức thi kỹ năng nghề"},
        }
        self.audit = {self.ref: {
            "revision": "verified-1", "url": self.source,
            "equivalent_pdf": {"url": self.existing, "doc_number": self.ref,
                               "agency": "Bộ Giáo dục và Đào tạo", "date": "2026-11-30",
                               "method": "all_page_image_match", "pages": 27,
                               "source_sha256": "a" * 64, "existing_sha256": "b" * 64}
        }}

    def test_exact_audit_preserves_proof_and_requests_visible_pdf_receipt(self):
        snapshot = copy.deepcopy(self.row)
        selected = select_ready_delivery({"items": {self.ref: self.row}}, self.now, self.audit)
        self.assertEqual(len(selected), 1)
        doc = completion_document(self.row, self.now, self.audit)
        self.assertEqual(doc["link"], self.existing)
        self.assertEqual(doc["attachment_url"], self.existing)
        self.assertEqual(doc["document_date"], "2026-11-30")
        self.assertEqual(self.row, snapshot)
        self.assertEqual(self.row["status"], "ready")

    def test_mismatched_audits_never_select_alternate_pdf(self):
        for key, value in (("date", "2026-12-01"), ("doc_number", "103/2026/TT-BGDĐT"),
                           ("agency", "Bộ Y tế"), ("method", "filename_match"),
                           ("pages", 0), ("source_sha256", "unknown"),
                           ("url", "https://moet.gov.vn/a.pdf?token=secret"),
                           ("url", "https://example.com/102.pdf")):
            with self.subTest(key=key, value=value):
                audit = copy.deepcopy(self.audit)
                audit[self.ref]["equivalent_pdf"][key] = value
                self.assertEqual(completion_document(self.row, self.now, audit)["link"], self.source)
        audit = copy.deepcopy(self.audit)
        audit[self.ref]["url"] = "https://datafiles.chinhphu.vn/other.pdf"
        self.assertEqual(completion_document(self.row, self.now, audit)["link"], self.source)

    def test_production_audit_records_have_exact_proof_and_existing_url(self):
        receipts = repair_receipts()
        for number in (102, 103, 104, 105):
            ref = f"{number}/2026/TT-BGDĐT"
            entry = receipts[ref]
            audit = entry["equivalent_pdf"]
            row = copy.deepcopy(self.row)
            row["doc_number"] = ref
            row["proof"].update(doc_number=ref, attachment_url=entry["url"])
            doc = completion_document(row, self.now, receipts)
            self.assertEqual(doc["link"], audit["url"])
            self.assertEqual(row["proof"]["attachment_url"], entry["url"])

    def test_repaired_catalog_rows_keep_appendices_and_retry_signed_main_only(self):
        from scanner.pdf_completion import repair_retry_token
        receipts = repair_receipts()
        for number in (54, 55):
            ref = f"{number}/2026/TT-BYT"
            repair = receipts[ref]
            row = {"status":"ready", "doc_number":ref, "delivery_error":"PDF_CONFLICT",
                   "retry_after":"2026-12-24T00:00:00+00:00",
                   "proof":{"doc_number":ref, "date":"2026-11-29",
                            "attachment_url":repair["url"], "attachment_kind":"pdf",
                            "date_source":"document_first_page"}}
            self.assertIn("-byt.signed.pdf", repair["url"])
            self.assertIn("-byt-pl", repair["sheet_repair"]["preserved_appendix_url"])
            self.assertEqual(len(select_ready_delivery({"items":{ref:row}},self.now,receipts)),1)
            self.assertEqual(completion_document(row,self.now,receipts)["link"],repair["url"])
            self.assertEqual(row["status"],"ready")
            self.assertNotIn("receipt_status",row)
            row["operator_repair_revision"] = repair_retry_token(ref,row,receipts)
            self.assertEqual(select_ready_delivery({"items":{ref:row}},self.now,receipts),[])
            row.pop("operator_repair_revision")
            row["proof"]["attachment_url"] = repair["sheet_repair"]["preserved_appendix_url"]
            self.assertEqual(select_ready_delivery({"items":{ref:row}},self.now,receipts),[])

    def test_independently_verified_signed_original_of_gazette_document(self):
        ref = "406/2026/NĐ-CP"
        receipts = repair_receipts()
        audit = receipts[ref]["equivalent_pdf"]
        row = {"doc_number": ref, "status": "ready", "delivery_error": "PDF_CONFLICT",
               "retry_after": "2026-12-24T00:00:00+00:00",
               "previous_link": "https://chinhphu.vn/?pageid=27160&docid=220300",
               "proof": {"doc_number": ref, "attachment_url": receipts[ref]["url"],
                         "date": "2026-11-11", "attachment_kind": "pdf",
                         "date_source": "document_first_page", "title": audit["title"]}}
        snapshot = copy.deepcopy(row)
        self.assertEqual(completion_document(row, self.now, receipts)["link"], audit["url"])
        self.assertEqual(row, snapshot)
        self.assertEqual(len(select_ready_delivery({"items": {ref: row}}, self.now, receipts)), 1)
        for key, value in (("catalog_url", "https://vanban.chinhphu.vn/?pageid=27160&docid=220301"),
                           ("title", "Unrelated subject"), ("url", "https://moet.gov.vn/406.pdf")):
            invalid = copy.deepcopy(receipts)
            invalid[ref]["equivalent_pdf"][key] = value
            self.assertEqual(completion_document(row, self.now, invalid)["link"],
                             completion_document(row, self.now, {})["link"])

if __name__ == "__main__":
    unittest.main()
