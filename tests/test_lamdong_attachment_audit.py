import unittest
from unittest.mock import patch
from urllib.parse import quote

from scanner.document_header import cached_header_bytes, needs_exact_review_refresh
from scanner.lamdong_attachment_audit import AUDITS, ASSESSMENT_URL, ASSESSMENT_SHA, LEGACY, KCB_URL
from scanner.delivery_reconciliation import replay_block_reason
from scanner.normalizer import local_pdf_missing_subject, classify_for_delivery


class AuditedLamDongTests(unittest.TestCase):
    def test_exact_hash_proofs_and_changed_file(self):
        for url,(sha,number,kind,agency,day,title) in AUDITS.items():
            with self.subTest(number=number), patch("scanner.document_header.hashlib.sha256") as h:
                h.return_value.hexdigest.return_value=sha
                result=cached_header_bytes(b"fixture","pdf",False)
                self.assertEqual((result["doc_number"],result["agency"],result["issue_date"],result["title"]),
                                 (number,agency,day,title))
                self.assertTrue(result["header_evidence"])
                self.assertTrue(needs_exact_review_refresh(quote(url,safe=":/"),{"doc_number":number},sha))
                self.assertFalse(needs_exact_review_refresh(url,result,sha))
                self.assertFalse(needs_exact_review_refresh(url,{},"0"*64))
                self.assertFalse(needs_exact_review_refresh(url+"/other",{},sha))
        with patch("scanner.document_header.hashlib.sha256") as h:
            h.return_value.hexdigest.return_value=ASSESSMENT_SHA
            result=cached_header_bytes(b"fixture","pdf",False)
            self.assertEqual(result,{"non_instrument":"reviewed_appendix","cited_decision_number":"2583/QĐ-SNNMT"})
            self.assertTrue(needs_exact_review_refresh(ASSESSMENT_URL,{"doc_number":"2583/QĐ-SNNMT"},ASSESSMENT_SHA))
            self.assertFalse(needs_exact_review_refresh(ASSESSMENT_URL,result,ASSESSMENT_SHA))
        with patch("scanner.document_header.extract_header_bytes",return_value={}) as fallback:
            self.assertEqual(cached_header_bytes(b"changed bytes","pdf",False),{})
            fallback.assert_called_once()

    def test_legacy_exact_replay_hold_not_a_receipt_or_broad_dedup(self):
        for url,(number,fingerprint) in LEGACY.items():
            row={"link":url,"doc_number":number,"fingerprint":fingerprint}
            self.assertEqual(replay_block_reason(row,set()),"audited_attachment_metadata_pending_repair")
            self.assertEqual(replay_block_reason({**row,"link":url+".other"},set()),"")
            self.assertEqual(replay_block_reason({**row,"fingerprint":"different"},set()),"")
        self.assertEqual(replay_block_reason({"link":KCB_URL,"doc_number":"4031/QĐ-BYT",
                         "fingerprint":LEGACY[KCB_URL][1]},set()),"")

    def test_lamdong_number_only_needs_subject_not_drop_general_policy(self):
        for url,(_,number,kind,agency,day,title) in AUDITS.items():
            opaque=f"{kind} số {number}"
            self.assertTrue(local_pdf_missing_subject(opaque,kind,number,url))
            self.assertEqual(classify_for_delivery(opaque,agency,kind,number,"Địa phương",issue_date=day,
                             evidence={"link":url}),(False,95))
            self.assertFalse(local_pdf_missing_subject(title,kind,number,url))
            for other in (url.replace("/gov-ldg/","/gov-tnn/"),url.replace("https://","http://"),
                          url.replace("/vanban/","/tintuc/"),url.replace("vnpt.vn","vnpt.vn.example")):
                self.assertFalse(local_pdf_missing_subject(opaque,kind,number,other))
