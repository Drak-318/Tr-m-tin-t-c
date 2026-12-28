import unittest
from pathlib import Path
from unittest.mock import patch
from scanner import document_header as header

class AuditedBDTTGCopyTests(unittest.TestCase):
    def test_exact_three_identical_copies_and_own_printed_date(self):
        with patch("scanner.document_header.hashlib.sha256") as digest, patch("scanner.document_header.extract_header_bytes") as parse:
            digest.return_value.hexdigest.return_value=header.BDTTG_1013_SHA
            result=header.cached_header_bytes(b"%PDF-exact fixture","pdf")
        parse.assert_not_called()
        self.assertEqual(result["doc_number"],"1013/QĐ-BDTTG")
        self.assertEqual(result["issue_date"],"2026-12-11")
        self.assertEqual(result["agency"],"Bộ Dân tộc và Tôn giáo")
        self.assertEqual(result["doc_type"],"Quyết định")
        self.assertTrue(result["header_evidence"])
        self.assertIn("thủ tục hành chính",result["title"])
        self.assertEqual(result["verification_method"],"reviewed_scan_sha256")

    def test_annex_is_reference_not_second_instrument(self):
        with patch("scanner.document_header.hashlib.sha256") as digest,patch("scanner.document_header.extract_header_bytes") as parse:
            digest.return_value.hexdigest.return_value=header.BDTTG_1013_APPENDIX_SHA
            result=header.cached_header_bytes(b"%PDF-annex fixture","pdf")
        parse.assert_not_called()
        self.assertEqual(header.non_instrument_kind(result),"reviewed_appendix")
        self.assertEqual(result["cited_decision_number"],"1013/QĐ-BDTTG")
        self.assertNotIn("doc_number",result)
        self.assertNotIn("header_evidence",result)

    def test_exact_url_and_digest_refresh_no_other_or_changed_files(self):
        url="https://vpubnd.daklak.gov.vn/CMS/Content/VanBan/2026/12.2026/1013-Q%C4%90-BDTTG.pdf"
        annex=url.replace(".pdf","%20PL.pdf")
        old={"doc_number":"1013/QĐ-BDTTG"}
        for target in (url,*header.BDTTG_1013_URLS):
            self.assertTrue(header.needs_exact_review_refresh(target,old,header.BDTTG_1013_SHA))
            self.assertFalse(header.needs_exact_review_refresh(target,old,"changed"))
            self.assertFalse(header.needs_exact_review_refresh(target,{**old,"issue_date":"2026-12-11","verification_method":"reviewed_scan_sha256"},header.BDTTG_1013_SHA))
        self.assertFalse(header.needs_exact_review_refresh(url.replace("1013","1014"),old,header.BDTTG_1013_SHA))
        self.assertTrue(header.needs_exact_review_refresh(annex,old,header.BDTTG_1013_APPENDIX_SHA))
        self.assertFalse(header.needs_exact_review_refresh(annex,{"non_instrument":"reviewed_appendix"},header.BDTTG_1013_APPENDIX_SHA))
        self.assertFalse(header.needs_exact_review_refresh(annex,old,header.BDTTG_1013_SHA))
        with patch("scanner.document_header._load_header_cache"),patch("scanner.document_header._CONTENT_CACHE",{}),patch("scanner.document_header.extract_header_bytes",return_value={}) as parse:
            self.assertEqual(header.cached_header_bytes(b"%PDF-different bytes","pdf"),{})
        parse.assert_called_once()

    def test_existing_due_candidate_exact_original_only_and_limit_unchanged(self):
        url="https://vpubnd.daklak.gov.vn/CMS/Content/VanBan/2026/12.2026/1013-QĐ-BDTTG.pdf"
        row={"link":url,"doc_number":"1013/QĐ-BDTTG","title":"1013/QĐ-BDTTG"}
        self.assertTrue(header.reviewed_1013_candidate(row))
        self.assertFalse(header.reviewed_1013_candidate({**row,"link":url.replace(".pdf"," PL.pdf")}))
        self.assertFalse(header.reviewed_1013_candidate({**row,"doc_number":"1014/QĐ-BDTTG"}))
        self.assertFalse(header.reviewed_1013_candidate({**row,"title":"Dự thảo 1013/QĐ-BDTTG"}))
        self.assertFalse(header.reviewed_1013_candidate({**row,"link":url.replace("vpubnd.daklak.gov.vn","example.invalid")}))
        code=(Path(__file__).resolve().parents[1]/"quet_vb.py").read_text()
        self.assertIn("reviewed_1013_candidate(row)][:min(1,remaining_deep)]",code)
        self.assertIn("remaining_deep-=len(reviewed_exact)",code)
        self.assertIn("selected_deep=expiring+reviewed_exact+mirror_selected",code)
        self.assertIn("deep_review_limit-len(selected_deep)",code)
