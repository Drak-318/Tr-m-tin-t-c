"""Byte-bound role audit for official 118 circular and its two curricula."""
import unittest
from unittest.mock import patch
from scanner import document_header as h
from scanner.pdf_completion import pdf_candidate_hints, audited_pdf_proof, untried_pdf_hint
from datetime import datetime, timezone

class ReviewedMoet118Components(unittest.TestCase):
    def read(self,digest):
        with patch.object(h.hashlib,"sha256") as mock:
            mock.return_value.hexdigest.return_value=digest
            return h.cached_header_bytes(b"fixture","pdf",enable_ocr=False)

    def test_stamped_main_complete_instrument_and_separate_curricula(self):
        main=self.read(h.MOET_118_MAIN_SHA)
        self.assertEqual((main["doc_number"],main["issue_date"],main["agency"]),
                         ("118/2026/TT-BGDĐT","2026-12-25","Bộ Giáo dục và Đào tạo"))
        self.assertTrue(main["header_evidence"])
        self.assertTrue(h.needs_exact_review_refresh(h.MOET_118_MAIN_URL,{},h.MOET_118_MAIN_SHA))
        self.assertFalse(h.needs_exact_review_refresh(h.MOET_118_MAIN_URL,main,h.MOET_118_MAIN_SHA))
        for url,sha in h.MOET_118_APPENDIX_AUDITS.items():
            result=self.read(sha)
            self.assertEqual(h.non_instrument_kind(result),"reviewed_appendix")
            self.assertEqual(result["cited_document_number"],"118/2026/TT-BGDĐT")
            self.assertFalse(result.get("header_evidence"))
            self.assertTrue(h.needs_exact_review_refresh(url,{"header_evidence":True},sha))
            self.assertFalse(h.needs_exact_review_refresh(url,result,sha))
            self.assertFalse(h.needs_exact_review_refresh(url,{},'0'*64))
        registry=pdf_candidate_hints()["118/2026/TT-BGDĐT"]
        self.assertEqual(registry["url"],h.MOET_118_MAIN_URL)
        self.assertEqual(registry["first_page_audit"]["pages"],1)
        self.assertEqual({v["url"]:v["sha256"] for v in registry["appendices"]},h.MOET_118_APPENDIX_AUDITS)
        self.assertEqual(sum(v["pages"] for v in registry["appendices"]),118)

    def test_historical_mirror_has_exact_header_not_official_audit(self):
        result=self.read(h.BTC_10_COPY_SHA)
        self.assertEqual((result["doc_number"],result["issue_date"],result["agency"]),("10/2026/TT-BTC","2026-02-04","Bộ Tài chính"))
        self.assertTrue(result["header_evidence"])
        ref="10/2026/TT-BTC";row={"doc_number":ref,"status":"pending"}
        hints=pdf_candidate_hints();now=datetime(2026,12,30,tzinfo=timezone.utc)
        self.assertTrue(hints[ref]["mirror_header_lead"])
        self.assertEqual(audited_pdf_proof(ref,row,hints,now),{})
        self.assertEqual(audited_pdf_proof(ref,row,hints,now,triage_only=True),{})
        self.assertEqual(untried_pdf_hint(ref,row,hints),h.BTC_10_COPY_URL)
        self.assertTrue(h.needs_exact_review_refresh(h.BTC_10_COPY_URL,{},h.BTC_10_COPY_SHA))
        self.assertFalse(h.needs_exact_review_refresh(h.BTC_10_COPY_URL,result,h.BTC_10_COPY_SHA))
