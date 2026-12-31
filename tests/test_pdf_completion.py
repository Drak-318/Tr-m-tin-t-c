import unittest
from datetime import datetime, timezone
from unittest.mock import patch
from scanner.pdf_completion import schedule, seed_existing, completion_document, verified_pdf, select_due
from scanner.sheets import complete_pdf

class PdfCompletionTests(unittest.TestCase):
    def setUp(self):
        self.news={"doc_number":"432/2026/NĐ-CP","doc_type":"Nghị định","agency":"Chính phủ","title":"Quy định mới về quỹ dự trữ phát hành tiền","link":"https://baochinhphu.vn/432.htm","document_date":"2026-12-01"}
        self.pdf={**self.news,"attachment_kind":"pdf","attachment_url":"https://datafiles.chinhphu.vn/432.pdf","date_source":"document_first_page","issue_date":"2026-12-01"}
        self.now=datetime(2026,12,2,tzinfo=timezone.utc)
    def test_historical_date_only_keeps_exact_tasks_without_pdf_claim(self):
        from scanner.pdf_completion import HISTORICAL_DATE_ONLY_AUDITS, triage_pdf_backlog
        import copy
        now=datetime(2026,12,30,tzinfo=timezone.utc)
        def row(ref,a):
            return {"doc_number":ref,"status":"pending","title":a["title"],
                    "created_at":a["created_at"],"sources":[a["source"]],
                    "attempts":82,"retry_after":"2026-12-30T12:00:00+00:00"}
        items={ref:row(ref,a) for ref,a in HISTORICAL_DATE_ONLY_AUDITS.items()}
        original=copy.deepcopy(items)
        q={"items":items}
        self.assertEqual(triage_pdf_backlog(q,now)["excluded_old"],15)
        for ref,entry in items.items():
            self.assertEqual(entry["status"],"excluded_old")
            self.assertEqual(entry["lookup_status"],"historical_date_only")
            self.assertFalse(entry["resolution"]["original_pdf_verified"])
            self.assertEqual(len(entry["resolution"]["official_references"]),2)
            self.assertNotIn("proof",entry)
            self.assertNotIn("receipt_status",entry)
            self.assertNotIn("retry_after",entry)
            self.assertEqual(entry["attempts"],original[ref]["attempts"])
            self.assertEqual(entry["sources"],original[ref]["sources"])
            self.assertEqual(entry["title"],original[ref]["title"])
            self.assertEqual(entry["created_at"],original[ref]["created_at"])
            self.assertIsNone(completion_document(entry,now=now))
        self.assertEqual(triage_pdf_backlog(q,now)["excluded_old"],0)
        boundary="176/2026/TT-BCA"
        boundary_row=row(boundary,HISTORICAL_DATE_ONLY_AUDITS[boundary])
        boundary_queue={"items":{boundary:boundary_row}}
        self.assertEqual(triage_pdf_backlog(boundary_queue,datetime(2026,12,29,16,59,tzinfo=timezone.utc))["excluded_old"],0)
        self.assertEqual(triage_pdf_backlog(boundary_queue,datetime(2026,12,29,17,0,tzinfo=timezone.utc))["excluded_old"],1)
        ref="06/2026/TT-TANDTC"
        a=HISTORICAL_DATE_ONLY_AUDITS[ref]
        for delta in ({"title":"A different subject"},{"created_at":"2026-12-29T00:00:00+00:00"},
                      {"sources":["https://example.org/6"]},{"previous_link":"https://toaan.gov.vn/old"},
                      {"receipt_status":"pdf_updated"},{"issue_date":"2026-12-28"},{"status":"ready"}):
            pending={**row(ref,a),**delta}
            self.assertEqual(triage_pdf_backlog({"items":{ref:pending}},now)["excluded_old"],0)
        self.assertEqual(triage_pdf_backlog({"items":{ref:row(ref,a)}},datetime(2026,3,10,tzinfo=timezone.utc))["excluded_old"],0)

    def test_historical_date_only_reopens_on_conflicting_verified_original_only(self):
        from scanner.pdf_completion import HISTORICAL_DATE_ONLY_AUDITS, triage_pdf_backlog
        now=datetime(2026,12,29,tzinfo=timezone.utc)
        ref="06/2026/TT-TANDTC"
        a=HISTORICAL_DATE_ONLY_AUDITS[ref]
        entry={"doc_number":ref,"status":"pending","title":a["title"],
               "created_at":a["created_at"],"sources":[a["source"]]}
        q={"items":{ref:entry}}
        self.assertEqual(triage_pdf_backlog(q,now)["excluded_old"],1)
        new={"doc_number":ref,"doc_type":"Thông tư","title":"Thông tư 06/2026/TT-TANDTC giả lập",
             "agency":"Tòa án nhân dân tối cao","issue_date":"2026-12-27",
             "attachment_url":"https://datafiles.chinhphu.vn/fixture-06.pdf","attachment_kind":"pdf",
             "date_source":"document_first_page","header_evidence":True}
        for delta in ({"header_evidence":False},{"date_source":"source_posted_day"},{"agency":"Bộ Tư pháp"},
                      {"attachment_url":"https://example.org/file.pdf"},{"issue_date":a["date"]}):
            self.assertFalse(schedule(q,{**new,**delta},now=now))
        self.assertEqual(entry["status"],"excluded_old")
        self.assertTrue(schedule(q,new,now=now))
        self.assertEqual(entry["status"],"ready")
        self.assertEqual(entry["proof"]["date"],"2026-12-27")
        self.assertEqual(entry["prior_historical_date_resolution"]["issue_date"],a["date"])
        self.assertEqual(entry["prior_historical_date_resolution"]["prior_title"],a["title"])
        self.assertNotIn("receipt_status",entry)

    def test_news_is_not_pdf_and_later_file_upgrades_same_task(self):
        queue={"items":{}}
        self.assertFalse(verified_pdf(self.news))
        self.assertEqual(seed_existing(queue,[self.news],now=self.now),1)
        schedule(queue,self.pdf)
        task=queue["items"][self.news["doc_number"]]
        self.assertEqual(task["status"],"ready")
        self.assertEqual(task["previous_link"],self.news["link"])
        self.assertEqual(completion_document(task,now=self.now)["link"],self.pdf["attachment_url"])
        schedule(queue,self.news)
        self.assertEqual(task["status"],"ready")
    def test_unknown_date_and_non_pdf_do_not_complete(self):
        queue={"items":{}}
        schedule(queue,self.news)
        self.assertIsNone(completion_document(queue["items"][self.news["doc_number"]],now=self.now))
    def test_old_receiver_does_not_post_pdf_upgrade(self):
        with patch("scanner.sheets.check_receiver_version",side_effect=RuntimeError("old receiver")), patch("scanner.sheets._post") as post:
            with self.assertRaises(RuntimeError):
                complete_pdf(self.pdf)
            post.assert_not_called()
    def test_duplicate_ack_is_not_pdf_receipt(self):
        doc={**self.pdf,"link":self.pdf["attachment_url"]}
        with patch("scanner.sheets.check_receiver_version"),patch("scanner.sheets._post",return_value={"status":"saved","skipped_duplicates":1}):
            with self.assertRaises(RuntimeError):
                complete_pdf(doc)
    def test_explicit_pdf_receipt(self):
        doc={**self.pdf,"link":self.pdf["attachment_url"]}
        receipt={"status":"pdf_updated","link":doc["link"],"doc_number":doc["doc_number"]}
        with patch("scanner.sheets.check_receiver_version") as version,patch("scanner.sheets._post",return_value=receipt):
            self.assertEqual(complete_pdf(doc),receipt)
            version.assert_called_once_with("15.5")

    def test_tvpl_reported_slug_is_discovery_only(self):
        from scanner.pdf_completion import lead_reference
        url="https://thuvienphapluat.vn/phap-luat/ho-tro-phap-luat/thong-tu-612026tt-byt-huong-dan-ve-dinh-muc-so-luong-nguoi-lam-viec-tai-tram-y-te-xa-phuong-dac-khu-305173.html"
        ref=lead_reference("Hướng dẫn định mức số lượng người làm việc tại Trạm Y tế",url)
        self.assertEqual(ref,"61/2026/TT-BYT")
        queue={"items":{}}
        schedule(queue,{"doc_number":ref,"link":url,"operator_reported":True})
        self.assertEqual(queue["items"][ref]["status"],"pending")
        self.assertIsNone(completion_document(queue["items"][ref],now=self.now))

    def test_unnumbered_subject_does_not_create_confirmed_number(self):
        from scanner.pdf_completion import schedule_subject, reverse_subject_key
        title="Nghị định Quy định chi tiết một số điều và biện pháp để tổ chức, hướng dẫn thi hành Luật Tín ngưỡng, tôn giáo"
        queue={"items":{}}
        self.assertTrue(schedule_subject(queue,{"title":title,"doc_type":"Nghị định","link":"https://bdttg.gov.vn/nghi-dinh.htm"}))
        self.assertEqual(queue["items"],{})
        self.assertEqual(len(queue["subjects"]),1)
        self.assertEqual(reverse_subject_key(title,"Nghị định"),
          reverse_subject_key("Nghị định 414/2026/NĐ-CP Quy định chi tiết một số điều và biện pháp để tổ chức, hướng dẫn thi hành Luật Tín ngưỡng, tôn giáo ngày 17/11/2026","Nghị định","414/2026/NĐ-CP"))

    def test_verified_vbhn_does_not_queue_cited_decree(self):
        from scanner.pdf_completion import discovery_pdf_lead, schedule_subject
        subject="Quy định địa bàn, khoảng cách làm căn cứ xác định học sinh, học viên không thể đi đến trường và trở về nhà trong ngày; danh mục trang cấp đồ dùng cá nhân và học phẩm cho học sinh trường phổ thông dân tộc nội trú, cơ sở giáo dục phổ thông được cấp có thẩm quyền giao thực hiện nhiệm vụ giáo dục học sinh dân tộc nội trú theo quy định tại Nghị định số 66/2025/NĐ-CP ngày 12 tháng 3 năm 2025 của Chính phủ áp dụng trên địa bàn tỉnh Quảng Ngãi"
        page="https://chinhphu.vn/?pageid=27160&docid=220867"
        row={"title":subject,"doc_type":"Văn bản hợp nhất","doc_number":"03/2026/VBHN-QĐ-UBND",
             "link":page,"structured_number_evidence":True}
        self.assertIsNone(discovery_pdf_lead(row))
        self.assertIsNone(discovery_pdf_lead({**row,"doc_number":""}))
        q={"items":{}}
        candidate={"title":subject,"doc_type":"Nghị định","link":page}
        self.assertTrue(schedule_subject(q,candidate))
        self.assertTrue(schedule_subject(q,{**candidate,"link":page+"&classid=0"}))
        self.assertEqual(len(q["subjects"]),1)
        self.assertTrue(schedule_subject(q,{**candidate,"link":page.replace("220867","220868")}))
        self.assertEqual(len(q["subjects"]),2)

    def test_exact_government_citation_never_creates_new_old_number_task(self):
        from scanner.normalizer import unverified_listing_citation
        from scanner.pdf_completion import discovery_pdf_lead, pdf_reference, schedule
        old="27/2026/NĐ-CP"
        actual="458/2026/NĐ-CP"
        source="https://vanban.chinhphu.vn/?pageid=27160&docid=220917"
        title="Sửa đổi, bổ sung một số điều của Nghị định số 27/2026/NĐ-CP ngày 19 tháng 01 năm 2026 của Chính phủ quy định về Cơ sở dữ liệu quốc gia về cán bộ, công chức, viên chức 28/12/2026"
        row={"title":title,"doc_number":old,"doc_type":"Nghị định","link":source}
        self.assertTrue(unverified_listing_citation(title,old,row))
        self.assertEqual(pdf_reference(row),"")
        self.assertFalse(schedule({"items":{}},row))
        self.assertIsNone(discovery_pdf_lead(row))
        labelled={**row,"doc_number":actual,"structured_number_evidence":True,"structured_issue_date_evidence":True}
        self.assertFalse(unverified_listing_citation(title,actual,labelled))
        self.assertEqual(pdf_reference(labelled),actual)
        self.assertEqual(discovery_pdf_lead(labelled)["doc_number"],actual)
        # Other exact public subject-only amendments remain unnumbered leads.
        other={**row,"link":source.replace("220917","220918")}
        self.assertEqual(discovery_pdf_lead(other)["doc_number"],"")
        self.assertEqual(pdf_reference({**row,"link":"https://example.gov.vn/file"}),old)
        explicit={**row,"title":"Nghị định số 27/2026/NĐ-CP quy định về cơ sở dữ liệu"}
        self.assertEqual(pdf_reference(explicit),old)

    def test_audited_citation_resolution_requires_exact_source_and_delivered_target(self):
        import copy
        from scanner.pdf_completion import reconcile_known_number_alias, NUMBER_ALIAS_AUDITS, schedule
        old="27/2026/NĐ-CP"
        ref="458/2026/NĐ-CP"
        a=NUMBER_ALIAS_AUDITS[old]
        source=a["source_url"]
        row={"doc_number":old,"status":"pending","title":a["misattributed_title"],
             "source_posted_day":a["issue_date"],"sources":[source],"candidate_checks":{source:1},"attempts":1,"retry_after":"2026-12-29T11:38:00+00:00"}
        target={"doc_number":ref,"status":"delivered","receipt_status":"confirmed_memory_receipt","title":a["title"],
                "proof":{"doc_number":ref,"date":a["issue_date"],"agency":a["agency"],"date_source":"document_first_page",
                         "attachment_kind":"pdf","attachment_url":a["official_pdf"],"catalog_url":a["official_catalogue"]}}
        queue={"items":{old:copy.deepcopy(row),ref:copy.deepcopy(target)}}
        self.assertTrue(reconcile_known_number_alias(queue["items"][old],old,queue))
        resolved=queue["items"][old]
        self.assertEqual(resolved["status"],"resolved_number_alias")
        self.assertEqual(resolved["resolved_doc_number"],ref)
        self.assertEqual(resolved["candidate_checks"],row["candidate_checks"])
        self.assertEqual(resolved["sources"],row["sources"])
        self.assertNotIn("receipt_status",resolved)
        self.assertNotIn("proof",resolved)
        self.assertEqual(queue["items"][ref],target)
        self.assertFalse(schedule(queue,{"title":a["misattributed_title"],"doc_number":old,"link":source}))
        self.assertTrue(schedule(queue,{"title":"Nghị định số 27/2026/NĐ-CP","doc_number":old,
                                        "link":"https://vanban.chinhphu.vn/?pageid=27160&docid=216000"}))
        self.assertEqual(queue["items"][old]["status"],"pending")
        for field,bad in (("sources",[source,"https://example.gov.vn/27.pdf"]),("candidate_checks",{source:1,"https://example.gov.vn/27.pdf":1}),
                          ("proof",{"doc_number":old}),("title","Nghị định số 27/2026/NĐ-CP"),("source_posted_day","2026-01-19")):
            q={"items":{old:{**copy.deepcopy(row),field:bad},ref:copy.deepcopy(target)}}
            self.assertFalse(reconcile_known_number_alias(q["items"][old],old,q))
        for field,bad in (("status","ready"),("receipt_status","duplicate"),("title","Other")):
            q={"items":{old:copy.deepcopy(row),ref:{**copy.deepcopy(target),field:bad}}}
            self.assertFalse(reconcile_known_number_alias(q["items"][old],old,q))
        for field,bad in (("attachment_url","https://datafiles.chinhphu.vn/other.pdf"),("date","2026-12-29"),("catalog_url",source.replace("220917","220918"))):
            q={"items":{old:copy.deepcopy(row),ref:copy.deepcopy(target)}}
            q["items"][ref]["proof"][field]=bad
            self.assertFalse(reconcile_known_number_alias(q["items"][old],old,q))

    def test_confirmed_vbhn_reconciles_subject_without_pdf_receipt(self):
        from scanner.pdf_completion import reconcile_consolidated_subjects
        subject="Quy định địa bàn, khoảng cách làm căn cứ xác định học sinh, học viên không thể đi đến trường và trở về nhà trong ngày; danh mục trang cấp đồ dùng cá nhân và học phẩm cho học sinh trường phổ thông dân tộc nội trú, cơ sở giáo dục phổ thông được cấp có thẩm quyền giao thực hiện nhiệm vụ giáo dục học sinh dân tộc nội trú theo quy định tại Nghị định số 66/2025/NĐ-CP ngày 12 tháng 3 năm 2025 của Chính phủ áp dụng trên địa bàn tỉnh Quảng Ngãi"
        page="https://chinhphu.vn/?pageid=27160&docid=220867"
        ref="03/2026/VBHN-QĐ-UBND"
        row={"title":"Văn bản hợp nhất "+ref+" "+subject,"doc_type":"Văn bản hợp nhất",
             "doc_number":ref,"link":page,"agency":"Hệ thống Văn bản Chính phủ",
             "document_date":"2026-12-25","date_basis":"issue_date_detail",
             "sheets_receipt":[ref,"Hệ thống Văn bản Chính phủ",page]}
        q={"items":{},"subjects":{"a":{"title":subject,"doc_type":"Nghị định","link":page,"status":"pending"},
            "b":{"title":subject,"doc_type":"Nghị định","link":page+"&classid=0","status":"pending"},
            "other":{"title":subject,"doc_type":"Nghị định","link":page.replace("220867","220868"),"status":"pending"}}}
        self.assertEqual(reconcile_consolidated_subjects(q,[{**row,"sheets_receipt":[]}]),0)
        self.assertEqual(reconcile_consolidated_subjects(q,[row]),2)
        self.assertEqual(len(q["subjects"]),3)
        self.assertEqual(q["subjects"]["a"]["status"],"resolved_non_pdf_lane")
        self.assertEqual(q["subjects"]["other"]["status"],"pending")
        self.assertEqual(q["items"],{})

    def test_audited_subject_uses_existing_exact_numbered_pdf_receipt(self):
        from scanner.pdf_completion import reconcile_audited_subjects, audited_subject_catalogues
        audits=audited_subject_catalogues()
        a=audits["gov:220775"]; b=audits["gov:220728"]
        ref=a["doc_number"]
        q={"items":{ref:{"status":"delivered","receipt_status":"pdf_updated",
            "proof":{"date":a["issue_date"],"date_source":"document_first_page","doc_number":ref,
                "attachment_kind":"pdf","attachment_url":a["sheet_link"]}}},
            "subjects":{"a":{"title":a["queued_title"],"doc_type":a["queued_type"],"link":a["catalog_url"],"status":"pending"},
                "b":{"title":b["queued_title"],"doc_type":b["queued_type"],"link":b["catalog_url"],"status":"pending"},
                "wrong":{"title":a["queued_title"]+" unrelated","doc_type":a["queued_type"],"link":a["catalog_url"],"status":"pending"}}}
        q["items"][ref]["receipt_status"]="confirmed_memory_receipt"
        self.assertEqual(reconcile_audited_subjects(q),1)
        self.assertEqual(q["subjects"]["a"]["status"],"pending")
        q["items"][ref]["receipt_status"]="pdf_updated"
        self.assertEqual(reconcile_audited_subjects(q),1)
        self.assertEqual(q["subjects"]["a"]["status"],"resolved_numbered_pdf")
        self.assertEqual(q["subjects"]["b"]["status"],"resolved_non_pdf_lane")
        self.assertEqual(q["subjects"]["wrong"]["status"],"pending")
        self.assertEqual(len(q["items"]),1)
        self.assertEqual(len(q["subjects"]),3)

    def test_memory_receipt_requires_exact_audited_legacy_pdf_row(self):
        from scanner.pdf_completion import reconcile_audited_subjects, audited_subject_catalogues
        a=audited_subject_catalogues()["gov:220435"]
        ref=a["doc_number"]
        q={"items":{ref:{"status":"delivered","receipt_status":"confirmed_memory_receipt",
            "proof":{"date":a["issue_date"],"date_source":"document_first_page","doc_number":ref,
                "attachment_kind":"pdf","attachment_url":a["sheet_link"],"audit_sha256":a["pdf_sha256"]}}},
            "subjects":{"a":{"title":a["queued_title"],"doc_type":a["queued_type"],"link":a["catalog_url"],"status":"pending"}}}
        self.assertEqual(reconcile_audited_subjects(q,{"gov:220435":{**a,"legacy_pdf_row_audited":False}}),0)
        self.assertEqual(reconcile_audited_subjects(q,{"gov:220435":{**a,"sheet_number":"68/2026/TT-BNNMT 29/11/2026"}}),0)
        self.assertEqual(reconcile_audited_subjects(q,{"gov:220435":{**a,"sheet_link":"https://mae.gov.vn/unknown.pdf"}}),0)
        self.assertEqual(reconcile_audited_subjects(q),1)
        self.assertEqual(q["subjects"]["a"]["status"],"resolved_numbered_pdf")
        self.assertEqual(q["items"][ref]["receipt_status"],"confirmed_memory_receipt")

    def test_exact_ministry_article_requires_matching_existing_pdf_receipt(self):
        from scanner.pdf_completion import reconcile_audited_subjects, audited_subject_catalogues
        a=next(a for k,a in audited_subject_catalogues().items() if k.startswith("source:") and a["doc_number"]=="414/2026/NĐ-CP")
        ref=a["doc_number"]
        row={"title":a["queued_title"],"doc_type":a["queued_type"],"link":a["source_url"],"status":"pending","attempts":42}
        task={"status":"delivered","receipt_status":"pdf_updated",
              "proof":{"date":a["issue_date"],"date_source":"document_first_page","doc_number":ref,
                       "attachment_kind":"pdf","attachment_url":a["sheet_link"],"agency":a["agency"],"title":a["proof_title"]}}
        q={"items":{ref:task},"subjects":{"a":dict(row),"other":{**row,"link":row["link"]+"?other=2"}}}
        task["proof"]["title"]="Unrelated"
        self.assertEqual(reconcile_audited_subjects(q),0)
        task["proof"]["title"]=a["proof_title"]
        self.assertEqual(reconcile_audited_subjects(q),1)
        self.assertEqual(q["subjects"]["a"]["status"],"resolved_numbered_pdf")
        self.assertEqual(q["subjects"]["a"]["attempts"],42)
        self.assertEqual(q["subjects"]["other"]["status"],"pending")
        self.assertEqual(len(q["items"]),1)

    def test_exact_old_catalogue_subject_preserves_history_not_receipt(self):
        from scanner.pdf_completion import reconcile_audited_subjects, audited_subject_catalogues
        from datetime import datetime, timezone
        a=audited_subject_catalogues()["gov:215369"]
        row={"title":a["queued_title"],"doc_type":a["queued_type"],"link":a["catalog_url"],"status":"pending","attempts":42}
        q={"items":{},"subjects":{"a":dict(row),"b":{**row,"link":"https://vanban.chinhphu.vn/?pageid=27160&docid=215369&classid=1"},
                "wrong":{**row,"title":row["title"]+" mới"},
                "other":{**row,"link":row["link"].replace("215369","215370")}}}
        self.assertEqual(reconcile_audited_subjects(q,now=datetime(2025,10,1,tzinfo=timezone.utc)),0)
        self.assertEqual(reconcile_audited_subjects(q,now=datetime(2026,12,25,tzinfo=timezone.utc)),2)
        self.assertEqual(q["subjects"]["a"]["status"],"excluded_old_subject")
        self.assertEqual(q["subjects"]["b"]["status"],"excluded_old_subject")
        self.assertEqual(q["subjects"]["a"]["attempts"],42)
        self.assertNotIn("receipt_status",q["subjects"]["a"]["resolution"])
        self.assertEqual(q["subjects"]["wrong"]["status"],"pending")
        self.assertEqual(q["subjects"]["other"]["status"],"pending")
        self.assertEqual(q["items"],{})

    def test_exact_old_draft_consultation_not_a_document(self):
        from scanner.pdf_completion import reconcile_audited_subjects, audited_subject_catalogues
        from datetime import datetime, timezone
        a=audited_subject_catalogues()["source:https://dinre.mae.gov.vn/tai-lieu-122.htm"]
        row={"title":a["queued_title"],"doc_type":a["queued_type"],"link":a["source_url"],"status":"pending","attempts":42}
        q={"items":{},"subjects":{"a":dict(row),"wrong":{**row,"link":row["link"].replace("122","123")}}}
        self.assertEqual(reconcile_audited_subjects(q,now=datetime(2021,8,20,tzinfo=timezone.utc)),0)
        self.assertEqual(reconcile_audited_subjects(q,now=datetime(2026,12,25,tzinfo=timezone.utc)),1)
        self.assertEqual(q["subjects"]["a"]["status"],"excluded_non_issued_subject")
        self.assertNotIn("receipt_status",q["subjects"]["a"]["resolution"])
        self.assertNotIn("resolved_doc_number",q["subjects"]["a"])
        self.assertEqual(q["subjects"]["a"]["attempts"],42)
        self.assertEqual(q["subjects"]["wrong"]["status"],"pending")
        self.assertEqual(q["items"],{})

    def test_historical_archive_requires_full_own_reference_and_date(self):
        from scanner.pdf_completion import reconcile_audited_subjects, audited_subject_catalogues
        from datetime import datetime, timezone
        audits=audited_subject_catalogues()
        key=next(k for k,a in audits.items() if a.get("doc_number")=="05/VBHN-BYT")
        a=audits[key]
        row={"title":a["queued_title"],"doc_type":a["queued_type"],"link":a["source_url"],"status":"pending"}
        q={"items":{},"subjects":{"a":dict(row)}}
        now=datetime(2026,12,25,tzinfo=timezone.utc)
        self.assertEqual(reconcile_audited_subjects(q,{key:{**a,"issue_date":"2024-06-15"}},now=now),0)
        self.assertEqual(reconcile_audited_subjects(q,{key:{**a,"doc_number":"06/VBHN-BYT"}},now=now),0)
        self.assertEqual(reconcile_audited_subjects(q,audits,now=now),1)
        self.assertEqual(q["subjects"]["a"]["status"],"excluded_old_subject")
        self.assertEqual(q["subjects"]["a"]["resolved_doc_number"],"05/VBHN-BYT")
        self.assertNotIn("receipt_status",q["subjects"]["a"]["resolution"])

    def test_exact_pdf_and_ministry_catalogue_subjects_require_real_numbered_receipts(self):
        from scanner.pdf_completion import reconcile_audited_subjects, audited_subject_catalogues
        audits=audited_subject_catalogues()
        items={}
        subjects={}
        for ref in ("61/2026/TT-BNNMT","387/2026/NĐ-CP"):
            a=next(a for a in audits.values() if a.get("doc_number")==ref)
            items[ref]={"status":"delivered","receipt_status":"pdf_already_present",
                        "proof":{"doc_number":ref,"date":a["issue_date"],"date_source":"document_first_page",
                                 "attachment_kind":"pdf","attachment_url":a["sheet_link"],"title":a["proof_title"],"agency":a["agency"]}}
            subjects[ref]={"title":a["queued_title"],"doc_type":a["queued_type"],"link":a["source_url"],"status":"pending"}
        q={"items":items,"subjects":subjects}
        items["61/2026/TT-BNNMT"]["receipt_status"]="confirmed_memory_receipt"
        items["387/2026/NĐ-CP"]["proof"]["date"]="2026-10-13"
        self.assertEqual(reconcile_audited_subjects(q),0)
        items["61/2026/TT-BNNMT"]["receipt_status"]="pdf_already_present"
        items["387/2026/NĐ-CP"]["proof"]["date"]="2026-10-12"
        self.assertEqual(reconcile_audited_subjects(q),2)
        self.assertEqual(len(q["items"]),2)
        self.assertTrue(all(r["status"]=="resolved_numbered_pdf" for r in q["subjects"].values()))

    def test_indexed_historical_header_requires_exact_source_and_independent_labels(self):
        from scanner.pdf_completion import reconcile_audited_subjects, audited_subject_catalogues
        from datetime import datetime, timezone
        audits=audited_subject_catalogues()
        key=next(k for k,a in audits.items() if a.get("doc_number")=="12/2019/TT-BYT")
        a=audits[key]
        row={"title":a["queued_title"],"doc_type":a["queued_type"],"link":a["source_url"],"status":"pending","attempts":44}
        q={"items":{},"subjects":{"a":dict(row),"other":{**row,"link":row["link"].replace("Thongtu12","Thongtu33")}}}
        now=datetime(2026,12,25,tzinfo=timezone.utc)
        self.assertEqual(reconcile_audited_subjects(q,{key:{**a,"catalogue_number":"33/2019/TT-BYT"}},now=now),0)
        self.assertEqual(reconcile_audited_subjects(q,{key:{**a,"indexed_issue_date":"2019-06-29"}},now=now),0)
        self.assertEqual(reconcile_audited_subjects(q,{key:{**a,"catalog_url":"https://example.org/other"}},now=now),0)
        self.assertEqual(reconcile_audited_subjects(q,audits,now=datetime(2019,7,1,tzinfo=timezone.utc)),0)
        self.assertEqual(reconcile_audited_subjects(q,audits,now=now),1)
        self.assertEqual(q["subjects"]["a"]["status"],"excluded_old_subject")
        self.assertEqual(q["subjects"]["a"]["resolved_doc_number"],"12/2019/TT-BYT")
        self.assertEqual(q["subjects"]["a"]["attempts"],44)
        self.assertNotIn("receipt_status",q["subjects"]["a"]["resolution"])
        self.assertEqual(q["subjects"]["other"]["status"],"pending")
        self.assertEqual(q["items"],{})

    def test_school_implementation_subject_is_not_own_circular(self):
        from scanner.pdf_completion import schedule_subject, reconcile_audited_subjects, audited_subject_catalogues
        a=next(a for a in audited_subject_catalogues().values() if a.get("source_basis")=="school_implementation_detail")
        link=a["source_url"];key="source:"+link
        row={"title":a["queued_title"],"doc_type":a["queued_type"],"link":link,"status":"pending","attempts":1,"retry_after":"2026-12-31T15:00:00+00:00"}
        q={"items":{},"subjects":{"old":dict(row),"other":{**row,"link":link.replace("172288","172289")}}}
        now=datetime(2026,12,31,tzinfo=timezone.utc)
        self.assertFalse(schedule_subject(q,row))
        # A genuinely standalone circular or another publisher still follows
        # the existing discovery pipeline.
        self.assertTrue(schedule_subject({"items":{}},{**row,"title":"Thông tư Quy định việc tổ chức và điều hành ban đại diện cha mẹ học sinh trên toàn quốc"}))
        self.assertTrue(schedule_subject({"items":{}},{**row,"link":"https://moet.gov.vn/van-ban/notice/vbct/25232/172288"}))
        for field,bad in (("labelled_own_number","81/2026/TT-BGDĐT"),
                          ("cited_doc_number","82/2026/TT-BGDĐT"),
                          ("date_basis","posting_date"),
                          ("labelled_issue_date","2026-12-29"),
                          ("queued_title","Unrelated title")):
            self.assertEqual(reconcile_audited_subjects(q,{key:{**a,field:bad}},now=now),0)
        self.assertEqual(reconcile_audited_subjects(q,now=now),1)
        self.assertEqual(q["subjects"]["old"]["status"],"excluded_old_subject")
        self.assertEqual(q["subjects"]["old"]["resolved_doc_number"],"6012/SGDĐT-KTCN")
        self.assertEqual(q["subjects"]["old"]["attempts"],1)
        self.assertEqual(q["subjects"]["old"]["resolution"]["attachment_error"],"ATTACHMENT_HTTP_403")
        self.assertNotIn("receipt_status",q["subjects"]["old"]["resolution"])
        self.assertEqual(q["subjects"]["other"]["status"],"pending")
        self.assertFalse(q["items"])
        self.assertEqual(reconcile_audited_subjects(q,now=now),0)

    def test_verified_pdf_in_memory_finishes_pending_discovery(self):
        queue={"items":{}}
        schedule(queue,self.news)
        # Verified first-page metadata alone is not a Sheets receipt.
        seed_existing(queue,[self.pdf],now=self.now)
        self.assertEqual(queue["items"][self.news["doc_number"]]["status"],"ready")
        # A separate pending job with the same confirmed PDF may close.
        queue={"items":{}}
        schedule(queue,self.news)
        link=self.pdf["attachment_url"]
        confirmed={**self.pdf,"link":link,
                   "sheets_receipt":[self.pdf["doc_number"],self.pdf["agency"],link]}
        seed_existing(queue,[confirmed],now=self.now)
        self.assertEqual(queue["items"][self.news["doc_number"]]["status"],"delivered")

    def test_fresh_independent_discoveries_beat_operator_examples(self):
        from datetime import timedelta
        now=self.now
        old=(now-timedelta(days=2)).isoformat()
        fresh=(now-timedelta(minutes=5)).isoformat()
        queue={"items":{
            "10/2026/TT-BYT":{"status":"pending","operator_reported":True,"created_at":old,"attempts":0},
            "62/2026/TT-BYT":{"status":"pending","origin":"discovery","first_discovered_at":fresh,"attempts":0},
            "63/2026/TT-BYT":{"status":"pending","origin":"discovery","first_discovered_at":fresh,"attempts":0},
            "169/2026/TT-BTC":{"status":"pending","origin":"discovery","first_discovered_at":fresh,"attempts":0},
        }}
        selected=[ref for ref,_ in select_due(queue,limit=3,now=now)]
        self.assertEqual(selected[:2],["62/2026/TT-BYT","169/2026/TT-BTC"])
        self.assertEqual(selected[2],"10/2026/TT-BYT")

    def test_new_discovery_retries_without_shortening_error_cooldown(self):
        from scanner.pdf_completion import retry_minutes
        from datetime import timedelta
        row={"status":"pending","origin":"discovery","first_discovered_at":self.now.isoformat(),"attempts":1}
        self.assertEqual(retry_minutes(row,self.now),15)
        self.assertEqual(retry_minutes({**row,"last_error":"CONNECTION"},self.now),120)
        self.assertEqual(retry_minutes({**row,"attempts":4},self.now),120)
        self.assertEqual(retry_minutes({**row,"first_discovered_at":(self.now-timedelta(days=2)).isoformat()},self.now),120)

    def test_rediscovery_does_not_reset_discovery_age(self):
        queue={"items":{}}
        schedule(queue,self.news)
        entry=queue["items"][self.news["doc_number"]]
        stamp="2026-11-29T00:00:00+00:00"
        entry["first_discovered_at"]=stamp
        entry["operator_reported"]=True
        schedule(queue,self.news)
        self.assertEqual(entry["first_discovered_at"],stamp)
        self.assertNotIn("operator_reported",entry)

    @staticmethod
    def hcm_signed_url(letter, filename="3092026nd-cp05082026-signed.pdf", host="kiemtra-phapche.hcm.edu.vn"):
        # Synthetic opaque components replicate the observed public route.
        return f"https://{host}/tai/{letter*200}/{letter*32}/{filename}"

    def test_school_signed_url_retry_family_is_narrow(self):
        from scanner.pdf_completion import candidate_key, candidate_count
        a,b=self.hcm_signed_url("A"),self.hcm_signed_url("B")
        self.assertNotEqual(a,b)
        self.assertEqual(candidate_key(a),candidate_key(b))
        self.assertEqual(candidate_count({a:3,b:2},a),5)
        for other in (
                self.hcm_signed_url("B","3092026nd-cp06082026-signed.pdf"),
                self.hcm_signed_url("B","3092026nd-cp05082026-annex.pdf"),
                self.hcm_signed_url("B",host="www.hcm.edu.vn"),
                self.hcm_signed_url("B")+"?download=1",
                self.hcm_signed_url("B").replace("/tai/","/other/")):
            self.assertNotEqual(candidate_key(a),candidate_key(other))
        tt="942026ttbgddtsignedbe6717576.pdf"
        self.assertEqual(candidate_key(self.hcm_signed_url("A",tt)),candidate_key(self.hcm_signed_url("B",tt)))
        self.assertNotEqual(candidate_key(self.hcm_signed_url("A",tt)),candidate_key(self.hcm_signed_url("B","942026ttbgddtsignedbe6717577.pdf")))

    def test_alias_churn_preserves_backoff_and_actual_proof(self):
        from scanner.pdf_completion import merge_pdf_candidates
        from copy import deepcopy
        aliases=[self.hcm_signed_url(chr(65+i)) for i in range(16)]
        catalog="https://kiemtra-phapche.hcm.edu.vn/van-ban/nghi-dinh-309/vbct/41014/90935"
        proof={"attachment_url":aliases[0],"date":"2026-08-05"}
        original_checks={u:1 for u in aliases}
        entry={"sources":aliases[:15]+[catalog],"candidate_checks":deepcopy(original_checks),"proof":deepcopy(proof)}
        fresh=self.hcm_signed_url("Z")
        merge_pdf_candidates(entry,[fresh])
        self.assertEqual(set(entry["sources"]),{fresh,catalog})
        self.assertEqual(entry["candidate_checks"],original_checks)
        self.assertEqual(entry["proof"],proof)
        queue={"items":{"309/2026/NĐ-CP":{**entry,"status":"pending","retry_after":"2026-12-25T07:00:00+00:00"}}}
        schedule(queue,{**self.news,"doc_number":"309/2026/NĐ-CP","title":"Nghị định 309/2026/NĐ-CP","link":self.hcm_signed_url("Y")},now=self.now)
        self.assertEqual(queue["items"]["309/2026/NĐ-CP"]["retry_after"],"2026-12-25T07:00:00+00:00")
        self.assertEqual(queue["items"]["309/2026/NĐ-CP"]["proof"],proof)

    def test_legacy_school_aliases_share_one_attempt_slot(self):
        from scanner.pdf_completion import find_pdf
        a,b=self.hcm_signed_url("A"),self.hcm_signed_url("B")
        independent="https://luatvietnam.vn/van-ban/309-d1.html"
        entry={"doc_number":"309/2026/NĐ-CP","attempts":1,"sources":[a,b,independent]}
        with patch("scanner.collectors.search_central_reference_web",return_value=([],"")), patch("scanner.review_evidence.verify_review_evidence",return_value={}) as verify:
            self.assertEqual(find_pdf(entry),{})
        actual=[c.args[0]["link"] for c in verify.call_args_list]
        self.assertEqual(len(actual),2)
        self.assertIn(independent,actual)
        self.assertEqual(len(set(actual)&{a,b}),1)

    def test_candidate_rotation_eventually_reaches_third_public_source(self):
        from scanner.pdf_completion import find_pdf
        sources=["https://moh.gov.vn/doc/"+str(n) for n in range(4)]
        entry={"doc_number":"80/2026/TT-BYT","sources":sources}
        with patch("scanner.collectors.search_central_reference_web",return_value=([],"")), patch("scanner.review_evidence.verify_review_evidence",return_value={}) as verify:
            find_pdf(entry)
            find_pdf(entry)
        self.assertEqual([call.args[0]["link"] for call in verify.call_args_list],sources)

    def test_untried_independent_official_link_precedes_exhausted_catalogue_and_search(self):
        from scanner.pdf_completion import find_pdf
        old="https://datafiles.chinhphu.vn/old.pdf"
        new="https://moh.gov.vn/new.pdf"
        alternate="https://vanban.chinhphu.vn/?pageid=27160&docid=123"
        ref="80/2026/TT-BYT"
        entry={"doc_number":ref,"sources":[old,alternate,new],"candidate_checks":{old:20}}
        proof={"attachment_kind":"pdf","date_source":"document_first_page","doc_number":ref,"attachment_url":new}
        with patch("scanner.collectors.search_central_reference_web") as search, patch("scanner.review_evidence.verify_review_evidence",side_effect=[{},proof]) as verify:
            self.assertEqual(find_pdf(entry),proof)
        self.assertEqual([c.args[0]["link"] for c in verify.call_args_list],[alternate,new])
        search.assert_not_called()

    def test_two_known_checks_defer_search_but_keep_prior_source_error(self):
        from scanner.pdf_completion import find_pdf
        entry={"doc_number":"80/2026/TT-BYT","sources":["https://datafiles.chinhphu.vn/a.pdf","https://moh.gov.vn/b.pdf"],
               "lookup_status":"source_error"}
        with patch("scanner.collectors.search_central_reference_web") as search, patch("scanner.review_evidence.verify_review_evidence",return_value={}) as verify:
            self.assertEqual(find_pdf(entry),{})
            self.assertEqual(verify.call_count,2)
            search.assert_not_called()
        self.assertEqual(entry["lookup_status"],"source_error")
        self.assertEqual(entry["last_error"],"SourceLookupError")

    def test_full_candidate_queue_admits_new_search_hit(self):
        from scanner.pdf_completion import find_pdf
        sources=["https://moh.gov.vn/doc/"+str(n) for n in range(16)]
        new="https://moh.gov.vn/doc/new"
        entry={"doc_number":"80/2026/TT-BYT","sources":sources,
               "candidate_checks":{url:2 for url in sources}}
        with patch("scanner.collectors.search_central_reference_web",return_value=([{"link":new}],"")), patch("scanner.review_evidence.verify_review_evidence",return_value={}) as verify:
            find_pdf(entry)
        self.assertEqual(verify.call_args_list[0].args[0]["link"],new)
        self.assertEqual(len(entry["sources"]),16)
        self.assertIn(new,entry["sources"])

    def test_full_candidate_queue_admits_new_direct_attachment(self):
        queue={"items":{}}
        schedule(queue,self.news)
        entry=queue["items"][self.news["doc_number"]]
        entry["sources"]=["https://moh.gov.vn/doc/"+str(n) for n in range(16)]
        entry["candidate_checks"]={url:2 for url in entry["sources"]}
        new="https://datafiles.chinhphu.vn/new.pdf"
        schedule(queue,{**self.news,"attachment_url":new})
        self.assertIn(new,entry["sources"])
        self.assertEqual(len(entry["sources"]),16)

    def test_ready_backlog_does_not_starve_fresh_and_historical_pending(self):
        from datetime import timedelta
        old=(self.now-timedelta(days=2)).isoformat()
        fresh=self.now.isoformat()
        queue={"items":{**{
            str(n)+"/2026/TT-BYT":{"status":"ready","created_at":old}
            for n in range(1,8)},
            "80/2026/TT-BYT":{"status":"pending","origin":"discovery","first_discovered_at":fresh},
            "81/2026/TT-BYT":{"status":"pending","created_at":old}}}
        chosen=[ref for ref,_ in select_due(queue,limit=6,now=self.now)]
        self.assertIn("80/2026/TT-BYT",chosen)
        self.assertIn("81/2026/TT-BYT",chosen)
        self.assertEqual(len(chosen),6)

    def test_search_error_with_existing_candidates_is_not_absence(self):
        from scanner.pdf_completion import find_pdf
        entry={"doc_number":"80/2026/TT-BYT","sources":["https://moh.gov.vn/doc/80"]}
        with patch("scanner.collectors.search_central_reference_web",return_value=([],"timeout")), patch("scanner.review_evidence.verify_review_evidence",return_value={}):
            find_pdf(entry)
        self.assertEqual(entry["lookup_status"],"source_error")

    def test_legacy_receiver_does_not_consume_ready_verification_slots(self):
        from scanner.pdf_completion import process_queue
        queue={"items":{
            "80/2026/TT-BYT":{"status":"ready","attempts":0},
            "81/2026/TT-BYT":{"status":"pending","attempts":0}
        }}
        with patch("scanner.sheets.check_receiver_version",side_effect=RuntimeError("old receiver")), patch("scanner.sheets.complete_pdf") as deliver, patch("scanner.pdf_completion.find_pdf",return_value={}) as find, patch("scanner.pdf_completion.save_queue"), patch("scanner.pdf_completion.process_subjects"):
            stats=process_queue(queue,{},limit=1)
        self.assertEqual(find.call_args.args[0],queue["items"]["81/2026/TT-BYT"])
        self.assertEqual(stats["ready"],1)
        self.assertEqual(stats["checked"],1)
        self.assertFalse(stats["receiver_compatible"])
        deliver.assert_not_called()

    def test_newly_verified_historical_pdf_bypasses_delivery_and_manual_review(self):
        from datetime import timedelta
        from scanner.pdf_completion import process_queue, vietnam_calendar_day
        now=datetime.now(timezone.utc)
        year=vietnam_calendar_day(now).year
        ref=f"11/{year}/TT-BNG"
        proof={"doc_number":ref,"date":(vietnam_calendar_day(now)-timedelta(days=61)).isoformat(),
               "date_source":"document_first_page","attachment_kind":"pdf",
               "attachment_url":"https://datafiles.chinhphu.vn/cpp/files/vbpq/2026/7/11-bng.signed.pdf",
               "agency":"Bộ Ngoại giao","title":"Quy định về thi đua"}
        queue={"items":{ref:{"status":"pending","doc_number":ref,"title":"Thông tư "+ref,"attempts":0}}}
        with patch("scanner.pdf_completion.pdf_candidate_hints",return_value={}), \
             patch("scanner.pdf_completion.save_queue"),patch("scanner.pdf_completion.process_subjects"), \
             patch("scanner.sheets.complete_pdf_batch") as batch,patch("scanner.sheets.complete_pdf") as single:
            stats=process_queue(queue,{},limit=1,delivery_limit=1,receiver_health={"version":"15.17"},
                                lookup=lambda row:dict(proof))
        row=queue["items"][ref]
        self.assertEqual(row["status"],"excluded_old")
        self.assertEqual(row["proof"],proof)
        self.assertEqual(row["attempts"],1)
        self.assertEqual(row.get("delivery_attempts",0),0)
        self.assertEqual(stats["triage_excluded_old"],1)
        self.assertEqual(stats["verified_checked"],1)
        self.assertEqual(stats["delivery_attempted"],0)
        self.assertEqual(stats["pending"],0)
        self.assertEqual(stats["delivered"],0)
        batch.assert_not_called()
        single.assert_not_called()

    def test_exact_sixty_day_pdf_and_mismatched_proof_are_not_old_triage(self):
        from datetime import timedelta
        from scanner.pdf_completion import triage_verified_old, vietnam_calendar_day
        now=datetime.now(timezone.utc)
        ref=f"76/{vietnam_calendar_day(now).year}/TT-BXD"
        base={"doc_number":ref,"date_source":"document_first_page","attachment_kind":"pdf",
              "attachment_url":"https://datafiles.chinhphu.vn/cpp/files/vbpq/2026/10/76-bxd.signed.pdf"}
        exact={**base,"date":(vietnam_calendar_day(now)-timedelta(days=60)).isoformat()}
        older={**base,"date":(vietnam_calendar_day(now)-timedelta(days=61)).isoformat()}
        for proof in (exact,{**older,"doc_number":"999/2026/TT-BXD"},
                      {**older,"date_source":"source_posted_date"},{**older,"attachment_kind":"docx"},
                      {**older,"attachment_url":""}):
            row={"status":"ready","doc_number":ref,"proof":proof}
            self.assertEqual(triage_verified_old({"items":{ref:row}},ref,row,now),(False,False))
            self.assertEqual(row["status"],"ready")

    def test_separate_delivery_quota_preserves_search_work(self):
        from scanner.pdf_completion import process_queue
        queue={"items":{"80/2026/TT-BYT":{"status":"ready","attempts":0},
                        "81/2026/TT-BYT":{"status":"pending","attempts":0}}}
        doc={"identity":"a","link":"https://moh.gov.vn/a.pdf"}
        with patch("scanner.sheets.check_receiver_version"), patch("scanner.sheets.complete_pdf",side_effect=RuntimeError("Nhiều dòng cùng số hiệu; cần hậu kiểm trước khi cập nhật.")), patch("scanner.pdf_completion.completion_document",return_value=doc), patch("scanner.pdf_completion.find_pdf",return_value={}) as find, patch("scanner.pdf_completion.save_queue"), patch("scanner.pdf_completion.process_subjects"):
            stats=process_queue(queue,{},limit=1,delivery_limit=1)
        self.assertEqual(stats["verified_checked"],1)
        self.assertEqual(stats["delivery_attempted"],1)
        self.assertEqual(stats["delivered"],0)
        self.assertEqual(queue["items"]["80/2026/TT-BYT"]["delivery_error"],"DUPLICATE_ROWS")
        self.assertEqual(queue["items"]["80/2026/TT-BYT"]["status"],"ready")
        self.assertEqual(queue["items"]["80/2026/TT-BYT"]["attempts"],0)
        find.assert_called_once()

    def test_pdf_delivery_error_does_not_persist_raw_response(self):
        from scanner.pdf_completion import pdf_delivery_error_code
        self.assertEqual(pdf_delivery_error_code(RuntimeError("secret https://example.test/private")), "DELIVERY_UNCLASSIFIED")
        self.assertEqual(pdf_delivery_error_code(RuntimeError("Đã có PDF khác; cần đối chiếu.")), "PDF_CONFLICT")


    def test_main_original_search_skips_form_without_erasing_candidate(self):
        from scanner.pdf_completion import find_pdf
        from scanner.pdf_file_roles import is_supplement_pdf
        ref="16/2026/TT-BNG"
        form="https://datafiles.chinhphu.vn/cpp/files/vbpq/2026/12/2.1._mau_so_01-ng-ls-33493b20ef6f41dba4cc7c35bdcd66.pdf"
        original="https://datafiles.chinhphu.vn/cpp/files/vbpq/2026/12/16-bng.signed.pdf"
        catalogue="https://chinhphu.vn/?pageid=27160&docid=220836"
        row={"status":"pending","doc_number":ref,"sources":[form,original],
             "catalogue_pdf_leads":[{"doc_number":ref,"catalog_url":catalogue,"date":"2026-12-23","url":url} for url in (form,original)]}
        with patch("scanner.pdf_completion.pdf_candidate_hints",return_value={}), \
             patch("scanner.review_evidence.verify_review_evidence",return_value={"basis":"unknown","error":"ATTACHMENT_HEADER_UNVERIFIED"}) as verify, \
             patch("scanner.collectors.search_central_reference_web",return_value=([],"")):
            self.assertEqual(find_pdf(row),{})
        urls=[call.args[0]["link"] for call in verify.call_args_list]
        self.assertIn(original,urls)
        self.assertNotIn(form,urls)
        self.assertIn(form,row["sources"])
        self.assertNotIn(form,row.get("candidate_checks",{}))
        self.assertTrue(is_supplement_pdf("https://datafiles.chinhphu.vn/54-byt-pl1.pdf"))
        self.assertFalse(is_supplement_pdf("https://datafiles.chinhphu.vn/thong-tu-quy-dinh-mau-so-don.pdf"))

    def test_foreign_affairs_circular_not_omitted_from_pdf_queue(self):
        from scanner.pdf_completion import pdf_reference, lead_reference, DOMAINS
        from scanner.normalizer import issuer_from_document_number, extract_central_references
        title="Thông tư 16/2026/TT-BNG quy định thủ tục cấp Giấy phép nhập cảnh thi thể, hài cốt, tro cốt về Việt Nam"
        row={"doc_number":"16/2026/TT-BNG","title":title,"doc_type":"Thông tư","agency":"Bộ Ngoại giao"}
        self.assertEqual(issuer_from_document_number(row["doc_number"]),"Bộ Ngoại giao")
        self.assertEqual(pdf_reference(row),row["doc_number"])
        self.assertEqual(lead_reference(title,"https://vanban.chinhphu.vn/?pageid=27160&docid=220836"),row["doc_number"])
        self.assertIn(row["doc_number"],extract_central_references(title))
        self.assertFalse(pdf_reference({**row,"title":"Dự thảo "+title}))
        self.assertFalse(pdf_reference({**row,"agency":"UBND tỉnh Nghệ An"}))
        self.assertIn("mofa.gov.vn",DOMAINS)
        for ref in ("61/2026/TT-NHNN","21/2026/TT-BDTTG","32/2026/TT-BVHTTDL","12/2026/TT-TANDTC"):
            self.assertIn(ref,extract_central_references("Thông tư số "+ref))

    def test_four_finance_audits_are_historical_only(self):
        from scanner.pdf_completion import audited_pdf_proof, pdf_candidate_hints
        hints=pdf_candidate_hints()
        now=datetime(2026,12,27,tzinfo=timezone.utc)
        for number,date,sha in (
            ("128","2026-08-27","41c37319fc211d18c1eb5aac83972f670bf38b952933aceebbf950b7817c8a07"),
            ("129","2026-08-27","084fae0117e2de2db185b2ad0d2e623e970571536e4dd9f23de290008d41ab98"),
            ("136","2026-09-14","570efe8bc8e4c16e9dad2a0c4b8fce535b4263c1e6ef21a56011e7615fc635d6"),
            ("94","2026-07-01","35e439dd17ce2afd5aeeeaf699ead5d45bc48aee5688dfd1a63e9de4bc59ac13"),
        ):
            ref=number+"/2026/TT-BTC"
            row={"doc_number":ref,"status":"pending"}
            with self.subTest(ref=ref):
                proof=audited_pdf_proof(ref,row,hints,now,triage_only=True)
                self.assertEqual(proof.get("doc_number"),ref)
                self.assertEqual(proof.get("date"),date)
                self.assertEqual(proof.get("audit_sha256"),sha)
                self.assertNotIn("receipt_status",proof)
                self.assertFalse(audited_pdf_proof(ref,row,hints,now))

    def test_tvpl_193_pdf_is_live_hint_not_receipt_or_official_audit(self):
        from scanner.pdf_completion import audited_pdf_proof, pdf_candidate_hints, untried_pdf_hint, find_pdf
        ref="193/2026/TT-BTC"
        url="https://cdn.thuvienphapluat.vn/uploads/tvpldatanew/phap-luat-doanh-nghiep/ngothituyetnhi/2026-12-28/Thong-tu-193.pdf"
        hints=pdf_candidate_hints()
        self.assertEqual(hints[ref]["date"],"2026-12-28")
        self.assertTrue(hints[ref]["mirror_header_lead"])
        row={"doc_number":ref,"status":"pending","sources":[]}
        self.assertFalse(audited_pdf_proof(ref,row,hints,datetime(2026,12,29,tzinfo=timezone.utc)))
        self.assertEqual(untried_pdf_hint(ref,row,hints),url)
        proof={"doc_number":ref,"attachment_url":url,"attachment_kind":"pdf",
               "date_source":"document_first_page","header_evidence":True,
               "date":"2026-12-28","agency":"Bộ Tài chính"}
        for change in ({},{"date":"2026-12-27"},{"agency":"Bộ Tư pháp"},{"header_evidence":False},
                       {"doc_number":"192/2026/TT-BTC"}):
            task={**row,"sources":[]}
            with patch("scanner.review_evidence.verify_review_evidence",return_value={**proof,**change}) as live, \
                 patch("scanner.collectors.search_central_reference_web",return_value=([],"")) as search:
                result=find_pdf(task)
                self.assertTrue(live.called)
                if change:
                    self.assertEqual(result,{})
                else:
                    self.assertEqual(result,proof)
                    self.assertNotIn("receipt_status",result)
                    search.assert_not_called()

    def test_reported_183_audit_has_real_header_and_no_receipt_claim(self):
        from scanner.pdf_completion import audited_pdf_proof, pdf_candidate_hints
        from datetime import datetime,timezone
        ref="183/2026/TT-BTC"
        proof=audited_pdf_proof(ref,{"doc_number":ref,"status":"pending"},pdf_candidate_hints(),datetime(2026,12,24,tzinfo=timezone.utc))
        self.assertEqual(proof.get("doc_number"),ref)
        self.assertEqual(proof.get("date"),"2026-12-23")
        self.assertTrue(proof.get("header_evidence"))
        self.assertEqual(proof.get("audit_sha256"),"03d406d98403f94a8533f9254461313a8ec943b2427088f077d3a2aeee9acb49")
        self.assertNotIn("receipt_status",proof)

    def test_pdf_reference_recovers_matching_truncated_listing_number_not_header(self):
        from scanner.pdf_completion import pdf_reference
        row={"title":"Thông tư 101/2026/TT-BGDĐT sửa đổi chương trình","doc_number":"101/2026/TT-BGD","doc_type":"Thông tư"}
        self.assertEqual(pdf_reference(row),"101/2026/TT-BGDĐT")
        self.assertEqual(pdf_reference({**row,"date_source":"document_first_page"}),"")

    def test_batch_receipts_are_per_item_and_conflicts_remain_ready(self):
        from scanner.pdf_completion import process_queue
        queue={"items":{"80/2026/TT-BYT":{"status":"ready"},"81/2026/TT-BYT":{"status":"ready"}}}
        docs=[{"identity":"a","link":"https://moh.gov.vn/a.pdf","doc_number":"80/2026/TT-BYT"},
              {"identity":"b","link":"https://moh.gov.vn/b.pdf","doc_number":"81/2026/TT-BYT"}]
        receipts=[{"status":"pdf_updated","link":docs[0]["link"],"doc_number":docs[0]["doc_number"]},
                  {"status":"error","error_code":"DUPLICATE_ROWS","link":docs[1]["link"],"doc_number":docs[1]["doc_number"]}]
        state={"documents":{"a":{},"b":{}}}
        with patch("scanner.sheets.check_receiver_version",return_value={"version":"15.8"}), patch("scanner.sheets.complete_pdf_batch",return_value=receipts) as batch, patch("scanner.pdf_completion.completion_document",side_effect=docs), patch("scanner.pdf_completion.record_documents"), patch("scanner.pdf_completion._write_json"), patch("scanner.pdf_completion.save_queue"), patch("scanner.pdf_completion.process_subjects"):
            stats=process_queue(queue,state,limit=0,delivery_limit=2)
        batch.assert_called_once()
        self.assertEqual(stats["delivery_requests"],1)
        self.assertEqual(stats["delivered"],1)
        self.assertEqual(queue["items"]["80/2026/TT-BYT"]["status"],"delivered")
        self.assertEqual(queue["items"]["81/2026/TT-BYT"]["status"],"ready")
        self.assertEqual(queue["items"]["81/2026/TT-BYT"]["delivery_error"],"DUPLICATE_ROWS")
        self.assertEqual(state["documents"]["b"],{})

    def test_batch_receiver_rejects_mismatched_receipt(self):
        from scanner.sheets import complete_pdf_batch
        docs=[{"doc_number":"80/2026/TT-BYT","link":"https://moh.gov.vn/a.pdf"}]
        with patch("scanner.sheets.check_receiver_version"), patch("scanner.sheets._post",return_value={"status":"pdf_batch","results":[{"status":"pdf_updated","doc_number":"81/2026/TT-BYT","link":docs[0]["link"]}]}):
            with self.assertRaises(RuntimeError):
                complete_pdf_batch(docs)

    def test_source_error_is_not_negative_lookup(self):
        from scanner.pdf_completion import find_pdf
        entry={"doc_number":"80/2026/TT-BYT","sources":["https://moh.gov.vn/doc/80"]}
        with patch("scanner.collectors.search_central_reference_web",return_value=([],"")), patch("scanner.review_evidence.verify_review_evidence",return_value={"basis":"fetch_error"}):
            self.assertEqual(find_pdf(entry),{})
        self.assertEqual(entry["lookup_status"],"source_error")
        self.assertEqual(entry["last_error"],"SourceLookupError")

    def test_pending_original_reviews_expose_fresh_leads_once_with_real_source(self):
        from scanner.pdf_completion import pending_original_reviews
        queue={"items":{}}
        with patch("scanner.pdf_completion.now_iso",return_value=self.now.isoformat()):
            schedule(queue,{"doc_number":"88/2026/TT-BYT","title":"Thông tư 88/2026/TT-BYT","link":"https://moh.gov.vn/doc/88"})
            schedule(queue,{"doc_number":"89/2026/TT-BYT","title":"Thông tư 89/2026/TT-BYT"})
            schedule(queue,{"doc_number":"90/2026/TT-BYT","title":"Thông tư 90/2026/TT-BYT","link":"https://moh.gov.vn/doc/90"},existing=True)
        rows=pending_original_reviews(queue,{},now=self.now)
        self.assertEqual([r["doc_number"] for r in rows],["88/2026/TT-BYT"])
        self.assertNotIn("issue_date",rows[0])
        self.assertEqual(pending_original_reviews(queue,{rows[0]["link"]:dict(rows[0], exported_to_sheets=True)},now=self.now),[])

    def test_public_publisher_attachment_hosts_are_narrowly_scoped(self):
        from scanner.pdf_completion import public_url
        self.assertTrue(public_url("https://dbnd.1cdn.vn/docs/123.pdf"))
        self.assertTrue(public_url("https://cdn.giaoduc.net.vn/docs/123.pdf"))
        self.assertTrue(public_url("https://cdn.thuvienphapluat.vn/docs/123.pdf"))
        self.assertFalse(public_url("https://unrelated.1cdn.vn/docs/123.pdf"))
        self.assertFalse(public_url("https://dbnd.1cdn.vn.example.com/docs/123.pdf"))
        self.assertFalse(public_url("https://dbnd.1cdn.vn/docs/123.pdf?token=private"))


class PdfRepairRetryTests(unittest.TestCase):
    def test_sheet_repair_allows_only_one_matching_conflict_retry(self):
        from scanner.pdf_completion import select_ready_delivery, repair_retry_token
        from datetime import datetime,timezone,timedelta
        now=datetime(2026,12,7,tzinfo=timezone.utc)
        ref="80/2026/TT-BYT"
        row={"status":"ready","delivery_error":"URL_CONFLICT","retry_after":(now+timedelta(hours=6)).isoformat(),"proof":{"attachment_url":"https://moh.gov.vn/a.pdf"}}
        queue={"items":{ref:row}}
        receipts={ref:{"revision":"repair1","url":"https://moh.gov.vn/a.pdf"}}
        self.assertEqual(len(select_ready_delivery(queue,now,receipts)),1)
        row["operator_repair_revision"]=repair_retry_token(ref,row,receipts)
        self.assertEqual(select_ready_delivery(queue,now,receipts),[])
        row.pop("operator_repair_revision")
        receipts[ref]["url"]="https://moh.gov.vn/b.pdf"
        self.assertEqual(select_ready_delivery(queue,now,receipts),[])

    def test_public_catalog_can_deliver_before_pdf_but_not_editorial_or_unverified_file(self):
        from scanner.pdf_completion import document_delivery_link
        page="https://vanban.chinhphu.vn/?pageid=27160&docid=220123"
        self.assertTrue(document_delivery_link({"link":page,"doc_number":"80/2026/TT-BYT"}))
        self.assertEqual(document_delivery_link({"link":"https://thuvienphapluat.vn/phap-luat/news.html"}),"")
        self.assertEqual(document_delivery_link({"link":"https://datafiles.chinhphu.vn/a.pdf"}),"")
        self.assertEqual(document_delivery_link({"link":"https://news.google.com/rss/articles/x"}),"")
        self.assertTrue(document_delivery_link({"link":"https://thuvienphapluat.vn/phap-luat/news.html","attachment_url":"https://datafiles.chinhphu.vn/a.pdf","date_source":"document_first_page","doc_number":"80/2026/TT-BYT"}))

    def test_citations_and_news_do_not_become_original_documents(self):
        from scanner.pdf_completion import document_delivery_link
        for link in (
            "https://www.dongthap.gov.vn/web/cong-thong-tin-dtp/chi-tiet?id=12337616",
            "https://congan.cantho.gov.vn/phong-chong-toi-pham/hang-tram-chim-en-duoc-giai-cuu-5-nguoi-bi-xu-phat-12431.html",
            "https://baochinhphu.vn/sua-doi-dieu-kien-thuc-hien-viec-thu-phi-su-dung-duong-bo-cao-toc-102261205181928643.htm",
            "https://moh.gov.vn/tin-noi-bat/-/asset_publisher/a/content/thong-tu"
        ):
            self.assertEqual(document_delivery_link({"link":link,"doc_number":"435/2026/NĐ-CP"}),"")
        self.assertTrue(document_delivery_link({"link":"https://thuvienphapluat.vn/van-ban/example.aspx","doc_number":"80/2026/TT-BYT"}))
        self.assertTrue(document_delivery_link({"link":"https://luatvietnam.vn/y-te/example-123-d1.html","doc_number":"80/2026/TT-BYT"}))

