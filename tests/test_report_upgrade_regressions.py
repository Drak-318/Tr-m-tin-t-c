import unittest
from unittest.mock import patch
from datetime import date, datetime, timezone
from scanner.date_verifier import resolve_document_date, extract_issue_date
from scanner.classification import classify_document
from scanner.pdf_completion import seed_existing, schedule, retry_minutes

NOW=datetime(2026,12,23,tzinfo=timezone.utc)
REF="114/2026/TT-BGDĐT"
URL="https://moet.gov.vn/upload/example.pdf"

def verified(receipt=False):
    row={"title":"Thông tư 114/2026/TT-BGDĐT", "doc_number":REF,
         "doc_type":"Thông tư","agency":"Bộ Giáo dục và Đào tạo",
         "date_source":"document_first_page","attachment_kind":"pdf",
         "attachment_url":URL,"link":URL,"document_date":"2026-12-20"}
    if receipt: row["sheets_receipt"]=[REF,row["agency"],URL]
    return row

class ReportUpgradeTests(unittest.TestCase):
    def test_date_range_is_not_issue_date(self):
        self.assertIsNone(extract_issue_date("Thông báo cấp dự báo cháy rừng (từ ngày 22/12/2026 đến ngày 31/12/2026)"))
        d,basis=resolve_document_date("", "2026-12-20", "2027-01-01", today=date(2026,12,23))
        self.assertEqual((d.date(),basis),(date(2026,12,20),"source_posted_date"))
    def test_valid_issue_precedes_post(self):
        value,basis=resolve_document_date("", "2026-12-22", "2026-12-20", today=date(2026,12,23))
        self.assertEqual((value.date(),basis),(date(2026,12,20),"issue_date"))
    def test_party_province(self):
        self.assertEqual(classify_document("Nghị quyết về đào tạo cán bộ","Đảng bộ Phú Thọ","Nghị quyết","43-NQ/TU"),"Văn bản Đảng")
    def test_local_decision_not_party(self):
        self.assertEqual(classify_document("Quyết định về học phí","UBND tỉnh Phú Thọ","Quyết định","43/2026/QĐ-UBND"),"Văn bản địa phương")
    def test_failed_old_lookup_cools(self):
        self.assertEqual(retry_minutes({"attempts":86,"lookup_status":"not_found"},NOW),1440)
        self.assertEqual(retry_minutes({"attempts":12,"last_error":"SourceLookupError"},NOW),360)
    def test_new_work_not_starved(self):
        self.assertEqual(retry_minutes({"attempts":1,"origin":"discovery","first_discovered_at":NOW.isoformat()},NOW),15)
    @patch("scanner.pdf_completion.public_url",side_effect=lambda x: x or "")
    def test_unconfirmed_memory_uses_proof_not_delivery(self,_):
        q={"items":{REF:{"status":"pending","sources":[]}}}
        seed_existing(q,[verified()],NOW)
        self.assertEqual(q["items"][REF]["status"],"ready")
    @patch("scanner.pdf_completion.public_url",side_effect=lambda x: x or "")
    def test_exact_confirmed_memory_receipt(self,_):
        q={"items":{REF:{"status":"pending","sources":[]}}}
        seed_existing(q,[verified(True)],NOW)
        self.assertEqual(q["items"][REF]["status"],"delivered")
    @patch("scanner.pdf_completion.public_url",side_effect=lambda x: x or "")
    def test_different_ready_proof_not_silently_closed(self,_):
        q={"items":{REF:{"status":"ready","sources":[],"proof":{"attachment_url":"https://moet.gov.vn/other.pdf"}}}}
        seed_existing(q,[verified(True)],NOW)
        self.assertEqual(q["items"][REF]["status"],"ready")
    @patch("scanner.pdf_completion.public_url",side_effect=lambda x: x or "")
    def test_new_candidate_reopens_not_repeat(self,_):
        q={"items":{REF:{"status":"pending","sources":[URL],"retry_after":"2026-12-24T00:00:00+00:00"}}}
        row={"doc_number":REF,"doc_type":"Thông tư","agency":"Bộ Giáo dục và Đào tạo","title":"Thông tư "+REF,"link":URL}
        schedule(q,row,now=NOW)
        self.assertIn("retry_after",q["items"][REF])
        schedule(q,{**row,"link":"https://moet.gov.vn/new.pdf"},now=NOW)
        self.assertNotIn("retry_after",q["items"][REF])

class AttachmentTests(unittest.TestCase):
    def test_href_does_not_mask_file(self):
        from scanner.attachments import attachment_candidates
        class Node(dict):
            name="a"
            def get_text(self,*args,**kwargs): return "Tải văn bản"
        class Container:
            def find_all(self,*args): return [Node(href="/article",**{"data-file-url":"/file.pdf"})]
        items=attachment_candidates(Container(),"https://moet.gov.vn/article",["moet.gov.vn"])
        self.assertEqual(items[0]["url"],"https://moet.gov.vn/file.pdf")
    def test_credential_url_rejected(self):
        from scanner.attachments import allowed_host
        self.assertFalse(allowed_host("https://user:pass@moet.gov.vn/test.pdf",["moet.gov.vn"]))

if __name__=="__main__": unittest.main()
