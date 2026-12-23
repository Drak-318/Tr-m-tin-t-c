import unittest
from unittest.mock import patch
from scanner.pdf_completion import merge_pdf_candidates,find_pdf,candidate_count

A="https://vanban.chinhphu.vn/?pageid=27160&docid=219734&classid=0"
B="https://chinhphu.vn/?pageid=27160&docid=219734&orggroupid=2"
C="https://vanban.chinhphu.vn/?pageid=27160&docid=219735"
class OfficialCandidates(unittest.TestCase):
    def test_catalog_filters_do_not_consume_slots(self):
        e={"sources":[A,B,C],"candidate_checks":{B:3}}
        merge_pdf_candidates(e,["https://moh.gov.vn/doc/"+str(i) for i in range(30)])
        self.assertIn(A,e["sources"])
        self.assertNotIn(B,e["sources"])
        self.assertIn(C,e["sources"])
        self.assertEqual(candidate_count(e["candidate_checks"],A),3)
        self.assertEqual(len(e["sources"]),16)
    def test_catalog_precedes_search_after_previous_attempts(self):
        e={"doc_number":"75/2026/TT-BXD","sources":[A,B,"https://moc.gov.vn/old.pdf"],"candidate_checks":{A:3,B:2}}
        proof={"attachment_kind":"pdf","attachment_url":"https://datafiles.chinhphu.vn/file.pdf","date_source":"document_first_page","doc_number":e["doc_number"]}
        with patch("scanner.review_evidence.verify_review_evidence",return_value=proof) as verify,patch("scanner.collectors.search_central_reference_web") as search:
            self.assertEqual(find_pdf(e),proof)
            self.assertEqual(verify.call_args.args[0]["link"],A)
            self.assertTrue(verify.call_args.args[0]["official_catalog_pdf"])
            self.assertTrue(verify.call_args.args[0]["require_original_header"])
            search.assert_not_called()
