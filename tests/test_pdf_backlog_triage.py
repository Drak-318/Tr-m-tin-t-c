import unittest
from datetime import datetime, timezone
from scanner.pdf_completion import triage_pdf_backlog

class PDFBacklogTriageTests(unittest.TestCase):

    def test_reopened_citation_27_is_independently_verified_historical_original(self):
        from scanner.pdf_completion import audited_pdf_proof,pdf_candidate_hints
        ref="27/2026/NĐ-CP"
        prior={"correct_doc_number":"458/2026/NĐ-CP","kind":"catalogue_citation"}
        row={"status":"pending","doc_number":ref,"attempts":2,
             "title":"Tích hợp đăng nhập Cơ sở dữ liệu quốc gia về cán bộ, công chức, viên chức bằng VNeID",
             "prior_number_alias_resolution":prior.copy(),
             "sources":["https://vanban.chinhphu.vn/?pageid=27160&docid=220917",
                        "https://luatvietnam.vn/tin-van-ban-moi/dang-nhap-co-so-du-lieu-quoc-gia-ve-can-bo-cong-chuc-vien-chuc-bang-vneid-186-117998-article.html"]}
        now=datetime(2026,12,30,tzinfo=timezone.utc)
        self.assertFalse(audited_pdf_proof(ref,row,pdf_candidate_hints(),now))
        q={"items":{ref:row}}
        self.assertEqual(triage_pdf_backlog(q,now)["excluded_old"],1)
        self.assertEqual(row["status"],"excluded_old")
        self.assertEqual(row["proof"]["date"],"2026-01-19")
        self.assertEqual(row["proof"]["doc_number"],ref)
        self.assertEqual(row["attempts"],2)
        self.assertEqual(row["prior_number_alias_resolution"],prior)
        self.assertNotIn("receipt_status",row)
    def test_exact_misnumbered_pdf_task_retired_without_rewriting_original(self):
        from scanner.pdf_completion import schedule,completion_document,NUMBER_ALIAS_AUDITS
        from copy import deepcopy
        ref="476/2026/TT-BNNMT"
        correct="46/2026/TT-BNNMT"
        audit=NUMBER_ALIAS_AUDITS[ref]
        proof={"doc_number":correct,"date":audit["issue_date"],"agency":audit["agency"],"title":audit["title"],"attachment_kind":"pdf","date_source":"document_first_page","attachment_url":audit["official_pdf"]}
        wrong={"status":"pending","doc_number":ref,"title":audit["title"],"sources":[],"candidate_checks":{},"attempts":68,"retry_after":"2026-12-27T00:00:00+00:00"}
        good={"status":"delivered","doc_number":correct,"receipt_status":"pdf_added","proof":proof}
        now=datetime(2026,12,26,tzinfo=timezone.utc)
        q={"items":{ref:wrong,correct:good}}
        untouched=deepcopy(good)
        self.assertEqual(triage_pdf_backlog(q,now)["number_conflict"],1)
        self.assertEqual(wrong["status"],"resolved_number_alias")
        self.assertEqual(wrong["attempts"],68)
        self.assertEqual(wrong["resolved_doc_number"],correct)
        self.assertEqual(good,untouched)
        self.assertNotIn("receipt_status",wrong)
        self.assertIsNone(completion_document(wrong,now,{}))
        self.assertEqual(triage_pdf_backlog(q,now)["number_conflict"],0)
        for url in (audit["source_url"],audit["official_pdf"],audit["official_catalogue"]):
            self.assertFalse(schedule(q,{"doc_number":ref,"title":audit["title"],"link":url},now=now))
        self.assertTrue(schedule(q,{"doc_number":ref,"title":"Văn bản mới cần xác minh","link":"https://mae.gov.vn/van-ban/moi"},now=now))
        self.assertEqual(wrong["status"],"pending")
        self.assertIn("prior_number_alias_resolution",wrong)
        self.assertEqual(triage_pdf_backlog(q,now)["number_conflict"],0)

    def test_number_alias_does_not_close_uncertain_or_new_evidence(self):
        from scanner.pdf_completion import NUMBER_ALIAS_AUDITS
        from copy import deepcopy
        ref="476/2026/TT-BNNMT"
        audit=NUMBER_ALIAS_AUDITS[ref];correct=audit["correct_doc_number"]
        wrong={"status":"pending","doc_number":ref,"title":audit["title"],"sources":[]}
        proof={"doc_number":correct,"date":audit["issue_date"],"agency":audit["agency"],"title":audit["title"],"attachment_kind":"pdf","date_source":"document_first_page","attachment_url":audit["official_pdf"]}
        good={"status":"delivered","doc_number":correct,"receipt_status":"pdf_added","proof":proof}
        now=datetime(2026,12,26,tzinfo=timezone.utc)
        for row,target in ((wrong,{**good,"receipt_status":"confirmed_memory_receipt"}), (wrong,{**good,"status":"ready"}),(wrong,{**good,"proof":{**proof,"doc_number":ref}}),({**wrong,"title":"Khác"},good),({**wrong,"sources":["https://mae.gov.vn/other"]},good),({**wrong,"proof":proof},good),({**wrong,"status":"ready"},good)):
            q={"items":{ref:deepcopy(row),correct:deepcopy(target)}}
            self.assertEqual(triage_pdf_backlog(q,now)["number_conflict"],0)
            self.assertNotEqual(q["items"][ref]["status"],"resolved_number_alias")

    def test_old_proof_is_retained_as_terminal_not_delivered(self):
        ref="06/2026/TT-BGDĐT"
        row={"status":"manual_review","doc_number":ref,"title":ref,
             "proof":{"date":"2026-02-15","doc_number":ref,"date_source":"document_first_page",
                      "attachment_kind":"pdf","attachment_url":"https://datafiles.chinhphu.vn/cpp/files/vbpq/2026/3/06-bgddt.pdf"}}
        q={"items":{ref:row}}
        result=triage_pdf_backlog(q,datetime(2026,12,8,tzinfo=timezone.utc))
        self.assertEqual(result["excluded_old"],1)
        self.assertEqual(row["status"],"excluded_old")
        self.assertIn("proof",row)

    def test_old_mismatched_reference_is_closed_but_new_reference_preserved(self):
        ref="06/2022/NĐ-CP"
        row={"status":"manual_review","doc_number":ref,"title":"396/2026/NĐ-CP 26/10/2026",
             "proof":{"date":"2022-01-07","doc_number":ref,"date_source":"document_first_page",
                      "attachment_kind":"pdf","attachment_url":"https://datafiles.chinhphu.vn/cpp/files/vbpq/2022/01/06-nd.signed.pdf"}}
        q={"items":{ref:row}}
        result=triage_pdf_backlog(q,datetime(2026,12,8,tzinfo=timezone.utc))
        self.assertEqual(result["number_conflict"],1)
        self.assertEqual(row["status"],"excluded_old")
        self.assertIn("396/2026/NĐ-CP",q["items"])

    def test_known_pdf_does_not_depend_on_search_provider(self):
        from unittest.mock import patch
        from scanner.pdf_completion import find_pdf
        ref="434/2026/NĐ-CP"
        url="https://datafiles.chinhphu.vn/cpp/files/vbpq/2026/12/434.pdf"
        proof={"doc_number":ref,"date":"2026-12-04","attachment_kind":"pdf",
               "date_source":"document_first_page","attachment_url":url}
        entry={"doc_number":ref,"sources":[url]}
        with patch("scanner.collectors.search_central_reference_web",side_effect=RuntimeError("offline")) as search:
            with patch("scanner.review_evidence.verify_review_evidence",return_value=proof):
                self.assertEqual(find_pdf(entry),proof)
                search.assert_not_called()

    def test_year_rollover(self):
        from scanner.pdf_completion import schedule, reference_year_expired
        now=datetime(2027,1,1,tzinfo=timezone.utc)
        self.assertFalse(reference_year_expired("162/2026/TT-BTC",now))
        self.assertTrue(reference_year_expired("179/2025/NĐ-CP",now))
        q={"items":{"179/2025/NĐ-CP":{"status":"pending"}}}
        self.assertEqual(triage_pdf_backlog(q,now)["excluded_old"],1)
        self.assertFalse(schedule(q,{"doc_number":"24/2012/NĐ-CP","title":"Nghị định 24/2012/NĐ-CP"},now=now))
        self.assertTrue(schedule(q,{"doc_number":"1/2027/NĐ-CP","title":"Nghị định 1/2027/NĐ-CP"},now=now))

    def test_vietnam_midnight_controls_pdf_age_and_delivery_payload(self):
        from scanner.pdf_completion import completion_document
        ref="8/2026/TT-BTC"
        proof={"date":"2026-11-01","doc_number":ref,"date_source":"document_first_page",
               "attachment_kind":"pdf","attachment_url":"https://datafiles.chinhphu.vn/fixture.pdf"}
        before=datetime(2026,12,31,16,59,59,tzinfo=timezone.utc)
        after=datetime(2026,12,31,17,0,0,tzinfo=timezone.utc)
        def queue():
            return {"items":{ref:{"status":"ready","doc_number":ref,"title":"Thông tư "+ref,
                                 "proof":proof.copy()}}}
        q=queue()
        self.assertEqual(triage_pdf_backlog(q,before)["excluded_old"],0)
        self.assertIsNotNone(completion_document(q["items"][ref],before))
        q=queue()
        self.assertIsNone(completion_document(q["items"][ref],after))
        self.assertEqual(triage_pdf_backlog(q,after)["excluded_old"],1)
        self.assertEqual(q["items"][ref]["status"],"excluded_old")
        self.assertEqual(q["items"][ref]["proof"],proof)

    def test_late_december_and_new_year_are_separate_at_local_midnight(self):
        from scanner.pdf_completion import schedule, reference_year_expired
        from scanner.normalizer import is_too_old
        from scanner.deduplication import document_identity
        now=datetime(2026,12,31,17,0,0,tzinfo=timezone.utc)
        q={"items":{}}
        old={"doc_number":"7/2026/TT-BTC","title":"Thông tư 7/2026/TT-BTC","doc_type":"Thông tư"}
        new={"doc_number":"7/2027/TT-BTC","title":"Thông tư 7/2027/TT-BTC","doc_type":"Thông tư"}
        self.assertFalse(reference_year_expired(old["doc_number"],now))
        self.assertFalse(is_too_old(old["title"],old["doc_number"],60,"2027-01-01",now=now,issue_date="2026-12-29"))
        self.assertTrue(schedule(q,old,now=now))
        self.assertTrue(schedule(q,new,now=now))
        self.assertEqual(set(q["items"]),{old["doc_number"],new["doc_number"]})
        self.assertTrue(all(row["status"]=="pending" for row in q["items"].values()))
        self.assertNotEqual(document_identity(old["doc_number"],old["title"],"Bộ Tài chính"),
                            document_identity(new["doc_number"],new["title"],"Bộ Tài chính"))

    def test_same_year_old_pdf_with_newer_title_keeps_new_lead(self):
        ref="09/2026/NĐ-CP"
        row={"status":"manual_review","title":"383/2026/NĐ-CP 08/10/2026",
             "proof":{"date":"2026-01-10","doc_number":ref,"date_source":"document_first_page",
                      "attachment_kind":"pdf","attachment_url":"https://datafiles.chinhphu.vn/cpp/files/vbpq/2026/01/09.pdf"}}
        q={"items":{ref:row}}
        result=triage_pdf_backlog(q,datetime(2026,12,10,tzinfo=timezone.utc))
        self.assertEqual(result["excluded_old"],1)
        self.assertEqual(row["status"],"excluded_old")
        self.assertIn("proof",row)
        self.assertIn("383/2026/NĐ-CP",q["items"])
