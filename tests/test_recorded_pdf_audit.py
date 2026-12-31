import copy
import unittest
from datetime import datetime, timezone
from unittest.mock import patch
from scanner.pdf_completion import audited_pdf_proof, find_pdf, select_due, pdf_candidate_hints

class RecordedFirstPageAuditTests(unittest.TestCase):
    def setUp(self):
        self.now=datetime(2026,12,24,tzinfo=timezone.utc)
        self.hints=pdf_candidate_hints()
        self.ref="106/2026/TT-BGDĐT"
        self.row={"doc_number":self.ref,"status":"pending","sources":[],
                  "candidate_checks":{self.hints[self.ref]["url"]:1},
                  "retry_after":"2026-12-24T12:00:00+00:00"}

    def test_real_audits_are_valid_first_page_proof_not_receipts(self):
        active=tuple(ref for ref,hint in self.hints.items() if hint.get("first_page_audit") and not hint.get("triage_only"))
        self.assertEqual(len(active),85)
        self.assertIn("82/2026/TT-BKHCN",active)
        self.assertIn("123/2026/TT-BGDĐT",active)
        self.assertIn("80/2026/TT-BKHCN",active)
        self.assertIn("466/2026/NĐ-CP",active)
        self.assertIn("65/2026/TT-NHNN",active)
        self.assertIn("67/2026/TT-NHNN",active)
        self.assertIn("41/2026/TT-BNV",active)
        self.assertIn("92/2026/TT-BCT",active)
        self.assertIn("197/2026/TT-BTC",active)
        self.assertIn("463/2026/NĐ-CP",active)
        self.assertIn("24/2026/TT-BTP",active)
        self.assertIn("119/2026/TT-BGDĐT",active)
        self.assertIn("118/2026/TT-BGDĐT",active)
        self.assertIn("63/2026/TT-NHNN",active)
        self.assertIn("194/2026/TT-BTC",active)
        self.assertIn("67/2026/TT-BYT",active)
        self.assertEqual(self.hints["67/2026/TT-BYT"]["sha256"],"3860300219bde34be31e15ce435094ea2705f881e1df306e82633f48456b9048")
        self.assertNotIn("61/2026/TT-BYT",active)
        for ref in active:
            with self.subTest(ref=ref):
                row={"doc_number":ref,"status":"pending"}
                checked=datetime.fromisoformat(self.hints[ref]["checked_at"]).replace(tzinfo=timezone.utc)
                proof=audited_pdf_proof(ref,row,self.hints,max(self.now,checked))
                self.assertEqual(proof["doc_number"],ref)
                self.assertEqual(proof["attachment_url"],self.hints[ref]["url"])
                self.assertEqual(proof["date_source"],"document_first_page")
                self.assertNotIn("receipt_status",proof)
                self.assertEqual(row["status"],"pending")

    def test_exact_audit_is_reusable_after_failed_network_attempt(self):
        with patch("scanner.pdf_completion.pdf_candidate_hints",return_value=self.hints):
            self.assertEqual(len(select_due({"items":{self.ref:self.row}},1,self.now)),1)
            with patch("scanner.pdf_completion.audited_pdf_proof",
                       return_value=audited_pdf_proof(self.ref,self.row,self.hints,self.now)), \
                 patch("scanner.review_evidence.verify_review_evidence") as verify, \
                 patch("scanner.collectors.search_central_reference_web") as search:
                self.assertEqual(find_pdf(self.row)["audit_sha256"],self.hints[self.ref]["sha256"])
                verify.assert_not_called()
                search.assert_not_called()
                self.assertEqual(self.row["status"],"pending")

    def test_all_audited_pending_refs_precede_unrelated_ministry_searches(self):
        items={ref:{"doc_number":ref,"status":"pending","attempts":80,
                    "retry_after":"2026-12-24T15:00:00+00:00"}
               for ref,hint in self.hints.items() if hint.get("first_page_audit") and not hint.get("triage_only")}
        for index,issuer in enumerate(("BTP","BTC","BXD","BCA","BNV","BCT","BKHCN","BGDĐT","BYT","BNNMT")):
            ref=f"{200+index}/2026/TT-{issuer}"
            items[ref]={"doc_number":ref,"status":"pending","attempts":0}
        with patch("scanner.pdf_completion.pdf_candidate_hints",return_value=self.hints):
            audited={ref for ref,hint in self.hints.items() if hint.get("first_page_audit") and not hint.get("triage_only")}
            now=max(self.now,*(datetime.fromisoformat(self.hints[ref]["checked_at"]).replace(tzinfo=timezone.utc) for ref in audited))
            # Registry entries can age out as newer audits arrive. Only
            # currently reusable first-page proofs precede unrelated searches.
            audited={ref for ref in audited if audited_pdf_proof(ref,items[ref],self.hints,now)}
            self.assertNotIn("30/2026/TT-BNV",audited)
            picked=select_due({"items":items},len(audited)+2,now,include_ready=False)
            self.assertEqual(set(ref for ref,_ in picked[:len(audited)]),audited)
            self.assertEqual(len(picked),len(audited)+2)
            self.assertEqual(len(set(ref for ref,_ in picked)),len(audited)+2)
            self.assertEqual(len(select_due({"items":items},0,now,include_ready=False)),0)
        self.assertTrue(all(row["status"]=="pending" for row in items.values()))

    def test_historical_audits_are_triage_only_and_preserve_evidence(self):
        from scanner.pdf_completion import triage_pdf_backlog, completion_document, untried_pdf_hint
        refs=tuple(ref for ref,hint in self.hints.items() if hint.get("triage_only"))
        self.assertEqual(len(refs),93)
        self.assertIn("90/2026/NĐ-CP",refs)
        self.assertIn("11/2026/TT-BXD",refs)
        self.assertIn("27/2026/NĐ-CP",refs)
        self.assertIn("218/2026/NĐ-CP",refs)
        self.assertIn("09/2026/TT-BTP",refs)
        self.assertIn("02/2026/TT-NHNN",refs)
        self.assertIn("56/2026/TT-BGDĐT",refs)
        self.assertIn("73/2026/TT-BXD",refs)
        items={ref:{"doc_number":ref,"status":"pending","title":ref,
                    "sources":[],"last_error":"SourceLookupError"} for ref in refs}
        with patch("scanner.pdf_completion.pdf_candidate_hints",return_value=self.hints):
            for ref,row in items.items():
                now=max(self.now,datetime.fromisoformat(self.hints[ref]["checked_at"]).replace(tzinfo=timezone.utc))
                self.assertEqual(audited_pdf_proof(ref,row,self.hints,now),{})
                self.assertEqual(untried_pdf_hint(ref,row,self.hints),"")
                self.assertEqual(audited_pdf_proof(ref,row,self.hints,now,triage_only=True)["doc_number"],ref)
                single={"items":{ref:row}}
                self.assertEqual(triage_pdf_backlog(single,now)["excluded_old"],1)
                self.assertEqual(triage_pdf_backlog(single,now)["excluded_old"],0)

                self.assertEqual(row["status"],"excluded_old")
                self.assertEqual(row["proof"]["audit_sha256"],self.hints[ref]["sha256"])
                self.assertIn(self.hints[ref]["url"],row["sources"])
                self.assertIsNone(completion_document(row,now,{}))
                self.assertNotIn("receipt_status",row)

    def test_gazette_historical_route_is_exact_and_triage_only(self):
        from scanner.pdf_completion import official_gazette_historical_origin, completion_document
        ref="330/2026/NĐ-CP"
        hint=self.hints[ref]
        row={"doc_number":ref,"status":"pending"}
        self.assertTrue(official_gazette_historical_origin(ref,hint["url"],hint))
        self.assertEqual(audited_pdf_proof(ref,row,self.hints,self.now),{})
        proof=audited_pdf_proof(ref,row,self.hints,self.now,triage_only=True)
        self.assertEqual(proof["date"],"2026-08-19")
        self.assertIsNone(completion_document({**row,"proof":proof},self.now,{}))
        for k,v in (("gazette_catalog_url",hint["gazette_catalog_url"].replace("330-2026","331-2026")),
                    ("gazette_catalog_url","https://example.com/van-ban/nghi-dinh-so-330-2026-nd-cp-470339.htm"),
                    ("gazette_issue",499),
                    ("catalog_url","https://example.com/?pageid=27160&docid=219266"),
                    ("url",hint["url"].replace("g7.cdnchinhphu.vn","other.cdnchinhphu.vn")),
                    ("url",hint["url"].replace("498_330","498_331")),
                    ("url",hint["url"]+"&file_name=other.pdf"),
                    ("url",hint["url"]+"&extra=1")):
            with self.subTest(k=k,v=v):
                h=copy.deepcopy(self.hints)
                h[ref][k]=v
                self.assertEqual(audited_pdf_proof(ref,row,h,self.now,triage_only=True),{})
        h=copy.deepcopy(self.hints)
        h[ref]["first_page_audit"]["pages"]=1
        self.assertEqual(audited_pdf_proof(ref,row,h,self.now,triage_only=True),{})
        h=copy.deepcopy(self.hints)
        h[ref]["date"]=h[ref]["first_page_audit"]["date"]="2026-12-10"
        self.assertEqual(audited_pdf_proof(ref,row,h,self.now,triage_only=True),{})

    def test_certified_mirror_requires_exact_two_publications_and_complete_bytes(self):
        ref="34/2026/TT-BNV"
        row={"doc_number":ref,"status":"pending"}
        now=datetime(2026,12,26,tzinfo=timezone.utc)
        proof=audited_pdf_proof(ref,row,self.hints,now)
        self.assertEqual(proof["doc_number"],ref)
        self.assertEqual(proof["date"],"2026-12-02")
        self.assertEqual(proof["attachment_kind"],"pdf")
        for field,value in (("catalog_url","https://example.com/"),
                            ("second_catalog_url","https://example.com/"),
                            ("second_pdf_url","https://example.com/file.pdf"),
                            ("url","https://bvdk.gialai.gov.vn/wp-content/uploads/2026/12/other.pdf"),
                            ("sha256","a"*64)):
            h=copy.deepcopy(self.hints)
            h[ref][field]=value
            self.assertEqual(audited_pdf_proof(ref,row,h,now),{})
        for field,value in (("pages",1),("size_bytes",1000),("date","2026-12-04")):
            h=copy.deepcopy(self.hints)
            h[ref]["first_page_audit"][field]=value
            self.assertEqual(audited_pdf_proof(ref,row,h,now),{})
        self.assertEqual(row["status"],"pending")

    def test_signed_ministry_publication_pins_full_bytes_and_is_not_a_receipt(self):
        from scanner.pdf_completion import completion_document, public_url
        now=datetime(2026,12,26,tzinfo=timezone.utc)
        for ref in ("29/2026/TT-BNV","30/2026/TT-BNV","24/2026/TT-BVHTTDL","35/2026/TT-BTC","55/2026/TT-BTC"):
            old=ref.startswith(("24/","35/","55/"))
            row={"doc_number":ref,"status":"pending"}
            hint=self.hints[ref]
            proof=audited_pdf_proof(ref,row,self.hints,now,triage_only=old)
            self.assertEqual(proof["doc_number"],ref)
            self.assertEqual(proof["attachment_url"],hint["url"])
            self.assertEqual(row["status"],"pending")
            self.assertNotIn("receipt_status",proof)
            doc=completion_document({**row,"proof":proof},now,{})
            if old:
                self.assertIsNone(doc)
                self.assertEqual(audited_pdf_proof(ref,row,self.hints,now),{})
            else:
                self.assertEqual(doc["link"],hint["url"])
                self.assertEqual(doc["doc_number"],ref)
            for field,value in (("sha256","a"*64),
                                ("signature_integrity","unknown"),
                                ("signature_cn","Unrelated"),
                                ("catalog_url","https://example.com/"),
                                ("url",hint["url"]+"?extra=1")):
                h=copy.deepcopy(self.hints)
                h[ref][field]=value
                self.assertEqual(audited_pdf_proof(ref,row,h,now,triage_only=old),{})
            for field,value in (("pages",1),("size_bytes",1000),("doc_number","99/2026/TT-BNV")):
                h=copy.deepcopy(self.hints)
                h[ref]["first_page_audit"][field]=value
                self.assertEqual(audited_pdf_proof(ref,row,h,now,triage_only=old),{})
        self.assertEqual(public_url("https://thankhe.hungyen.gov.vn/unrelated.pdf"),"")
        self.assertEqual(public_url("https://vpubnd.daklak.gov.vn/unrelated.pdf"),"")

    def test_historical_signed_finance_copy_cannot_be_promoted(self):
        from scanner.pdf_completion import public_url
        now=datetime(2026,12,26,tzinfo=timezone.utc)
        for ref in ("35/2026/TT-BTC","55/2026/TT-BTC"):
            row={"doc_number":ref,"status":"pending"}
            h=copy.deepcopy(self.hints)
            h[ref]["triage_only"]=False
            h[ref]["date"]=h[ref]["first_page_audit"]["date"]="2026-12-20"
            self.assertEqual(audited_pdf_proof(ref,row,h,now),{})
            h[ref]["triage_only"]=True
            h[ref]["date"]=h[ref]["first_page_audit"]["date"]="2026-05-14"
            self.assertEqual(audited_pdf_proof(ref,row,h,now,triage_only=True),{})
        self.assertEqual(public_url(self.hints["35/2026/TT-BTC"]["url"]+"&extra=1"),"")

    def test_historical_audit_does_not_close_incorrect_or_recent_reference(self):
        from scanner.pdf_completion import triage_pdf_backlog
        ref="04/2026/TT-TANDTC"
        for field,value in (("catalog_url","https://example.com/?docid=217248"),("checked_at","2026-12-01"),
                            ("sha256","unknown"),("date","2026-12-20")):
            h=copy.deepcopy(self.hints)
            h[ref][field]=value
            if field=="date":h[ref]["first_page_audit"]["date"]=value
            row={"doc_number":ref,"status":"pending","title":ref}
            with patch("scanner.pdf_completion.pdf_candidate_hints",return_value=h):
                self.assertEqual(triage_pdf_backlog({"items":{ref:row}},self.now)["excluded_old"],0)
                self.assertEqual(row["status"],"pending")
        h=copy.deepcopy(self.hints)
        h[ref]["first_page_audit"]["doc_number"]="05/2026/TT-TANDTC"
        self.assertEqual(audited_pdf_proof(ref,{"doc_number":ref,"status":"pending"},h,self.now,triage_only=True),{})

    def test_historical_audit_preserves_newer_reference_lead(self):
        from scanner.pdf_completion import triage_pdf_backlog
        ref="07/2026/NĐ-CP"
        row={"doc_number":ref,"status":"pending","title":"435/2026/NĐ-CP"}
        q={"items":{ref:row}}
        with patch("scanner.pdf_completion.pdf_candidate_hints",return_value=self.hints):
            result=triage_pdf_backlog(q,self.now)
        self.assertEqual(result["excluded_old"],1)
        self.assertEqual(result["number_conflict"],1)
        self.assertIn("435/2026/NĐ-CP",q["items"])
        self.assertEqual(row["proof"]["doc_number"],ref)

    def test_no_proof_from_incomplete_wrong_or_stale_audit(self):
        for field,value in (("doc_number","107/2026/TT-BGDĐT"),("agency","Bộ Y tế"),
                            ("method","file_name"),("date","2026-12-01"),("size_bytes",40*1024*1024),
                            ("title",""),("pages",0)):
            with self.subTest(field=field):
                h=copy.deepcopy(self.hints)
                h[self.ref]["first_page_audit"][field]=value
                self.assertEqual(audited_pdf_proof(self.ref,self.row,h,self.now),{})
        for field,value in (("sha256","unknown"),("checked_at","2026-12-01"),
                            ("url","https://example.com/file.pdf")):
            h=copy.deepcopy(self.hints);h[self.ref][field]=value
            self.assertEqual(audited_pdf_proof(self.ref,self.row,h,self.now),{})

    def test_ministry_file_routes_reject_wrong_catalogue_issuer_and_partial_file(self):
        from scanner.pdf_completion import completion_document
        for ref in ("191/2026/TT-BCA","217/2026/TT-BQP","32/2026/TT-BVHTTDL"):
            row={"doc_number":ref,"status":"pending"}
            proof=audited_pdf_proof(ref,row,self.hints,self.now)
            self.assertTrue(proof)
            self.assertEqual(completion_document({**row,"proof":proof},self.now,{})["link"],proof["attachment_url"])
            for field,value in (("catalog_url","https://example.com/"),
                                ("catalog_url","https://"+proof["attachment_url"].split("/")[2]+"/news"),
                                ("url",self.hints[ref]["url"].replace(".pdf","-trang-1.pdf"))):
                with self.subTest(ref=ref,field=field,value=value):
                    h=copy.deepcopy(self.hints)
                    h[ref][field]=value
                    self.assertEqual(audited_pdf_proof(ref,row,h,self.now),{})
            h=copy.deepcopy(self.hints)
            other="999/2026/TT-BTC"
            h[other]=h[ref]
            h[other]["first_page_audit"].update(doc_number=other,agency="Bộ Tài chính")
            self.assertEqual(audited_pdf_proof(other,{"doc_number":other,"status":"pending"},h,self.now),{})
            h[ref]["triage_only"]=True
            self.assertEqual(audited_pdf_proof(ref,row,h,self.now,triage_only=True),{})

    def test_catalogue_leads_are_not_proof_and_require_matching_header_date(self):
        from scanner.pdf_completion import untried_pdf_hint,triage_pdf_backlog
        self.assertFalse(any(hint.get("catalog_lead") for hint in self.hints.values()))
        ref="134/2026/TT-BTC"
        # Reconstruct the pre-audit lead from production metadata. Deliberately
        # remove the independent first-page audit and triage authority.
        hint={k:v for k,v in self.hints[ref].items() if k in {"url","date","catalog_url"}}
        hint["catalog_lead"]=True
        self.hints[ref]=hint
        self.assertEqual(audited_pdf_proof(ref,{"doc_number":ref,"status":"pending"},self.hints,self.now),{})
        self.assertEqual(untried_pdf_hint(ref,{"status":"pending"},self.hints),hint["url"])
        row={"doc_number":ref,"status":"pending","sources":[]}
        proof={"date":hint["date"],"doc_number":ref,"attachment_url":hint["url"],"attachment_kind":"pdf","date_source":"document_first_page","agency":"Bộ Tài chính"}
        with patch("scanner.pdf_completion.pdf_candidate_hints",return_value=self.hints), patch("scanner.review_evidence.verify_review_evidence",return_value=proof), patch("scanner.collectors.search_central_reference_web") as search:
            self.assertEqual(triage_pdf_backlog({"items":{ref:row}},self.now)["excluded_old"],0)
            actual=find_pdf(row)
            self.assertEqual(actual["catalog_url"],hint["catalog_url"])
            search.assert_not_called()
            row.update(status="ready",proof=actual)
            self.assertEqual(triage_pdf_backlog({"items":{ref:row}},self.now)["excluded_old"],1)
        row={"doc_number":ref,"status":"pending","sources":[]}
        with patch("scanner.pdf_completion.pdf_candidate_hints",return_value=self.hints), patch("scanner.review_evidence.verify_review_evidence",return_value={**proof,"date":"2026-12-20"}), patch("scanner.collectors.search_central_reference_web",return_value=([],"")):
            self.assertEqual(find_pdf(row),{})
            self.assertEqual(row["last_attachment_error"],"ATTACHMENT_CATALOG_DATE_MISMATCH")

    def test_attachment_network_error_is_not_not_found(self):
        row={"doc_number":"99/2026/TT-BYT","status":"pending","sources":["https://moh.gov.vn/a.pdf"]}
        with patch("scanner.pdf_completion.pdf_candidate_hints",return_value={}), \
             patch("scanner.review_evidence.verify_review_evidence",
                   return_value={"basis":"unknown","error":"ATTACHMENT_HTTP_429"}), \
             patch("scanner.collectors.search_central_reference_web",return_value=([],"")):
            self.assertEqual(find_pdf(row),{})
            self.assertEqual(row["last_error"],"SourceLookupError")
            self.assertEqual(row["last_attachment_error"],"ATTACHMENT_HTTP_429")
            self.assertEqual(row["last_direct_attachment_error"],"ATTACHMENT_HTTP_429")

    def test_exact_large_government_file_only_not_a_global_cap_increase(self):
        from scanner.pdf_completion import completion_document
        ref="444/2026/NĐ-CP"
        row={"doc_number":ref,"status":"pending"}
        now=datetime(2026,12,27,tzinfo=timezone.utc)
        proof=audited_pdf_proof(ref,row,self.hints,now)
        self.assertEqual(proof["doc_number"],ref)
        self.assertEqual(proof["attachment_url"],self.hints[ref]["url"])
        self.assertEqual(completion_document({**row,"proof":proof},now,{})["link"],proof["attachment_url"])
        self.assertNotIn("receipt_status",proof)
        self.assertEqual(row["status"],"pending")
        for field,value in (("sha256","a"*64),("catalog_url","https://vanban.chinhphu.vn/?pageid=27160&docid=220769"),
                            ("url",self.hints[ref]["url"].replace(".pdf","-trang-1.pdf")),
                            ("signature_cn","other"),("signature_integrity","unverified")):
            with self.subTest(field=field):
                h=copy.deepcopy(self.hints);h[ref][field]=value
                self.assertEqual(audited_pdf_proof(ref,row,h,now),{})
        for field,value in (("size_bytes",60105261),("size_bytes",67108865),("pages",1),("date","2026-12-18")):
            with self.subTest(audit=field):
                h=copy.deepcopy(self.hints);h[ref]["first_page_audit"][field]=value
                self.assertEqual(audited_pdf_proof(ref,row,h,now),{})
        h=copy.deepcopy(self.hints);h[ref]["triage_only"]=True
        self.assertEqual(audited_pdf_proof(ref,row,h,datetime(2027,3,1,tzinfo=timezone.utc),triage_only=True),{})
        h=copy.deepcopy(self.hints);h[self.ref]["first_page_audit"]["size_bytes"]=60105262
        self.assertEqual(audited_pdf_proof(self.ref,self.row,h,now),{})
        self.assertEqual(audited_pdf_proof(ref,row,self.hints,datetime(2027,1,5,tzinfo=timezone.utc)),{})

    def test_nd456_pinned_oversize_and_tt189_handwritten_header(self):
        from scanner.pdf_completion import completion_document
        now=datetime(2026,12,29,tzinfo=timezone.utc)
        ref="456/2026/NĐ-CP"
        row={"doc_number":ref,"status":"pending"}
        proof=audited_pdf_proof(ref,row,self.hints,now)
        self.assertEqual(proof["audit_sha256"],"144a791098b00a91c0587c7a5c1664bd50ff4e9541b90d07ddd83b7bbd77ac03")
        self.assertEqual(completion_document({**row,"proof":proof},now,{})["link"],proof["attachment_url"])
        self.assertEqual(row["status"],"pending")
        self.assertNotIn("receipt_status",proof)
        for field,bad in (("sha256","b"*64),("catalog_url","https://chinhphu.vn/?pageid=27160&docid=220920"),
                          ("signature_cn","OTHER"),("signature_integrity","unknown"),
                          ("url",self.hints[ref]["url"].replace(".pdf","-trang-1.pdf"))):
            h=copy.deepcopy(self.hints);h[ref][field]=bad
            self.assertEqual(audited_pdf_proof(ref,row,h,now),{})
        for field,bad in (("size_bytes",80432322),("pages",208),("date","2026-12-29")):
            h=copy.deepcopy(self.hints);h[ref]["first_page_audit"][field]=bad
            self.assertEqual(audited_pdf_proof(ref,row,h,now),{})
        self.assertEqual(audited_pdf_proof(ref,row,self.hints,datetime(2027,1,6,tzinfo=timezone.utc)),{})
        ref189="189/2026/TT-BTC"
        proof189=audited_pdf_proof(ref189,{"doc_number":ref189,"status":"pending"},self.hints,now)
        self.assertEqual(proof189["date"],"2026-12-25")
        self.assertEqual(proof189["agency"],"Bộ Tài chính")
        self.assertEqual(proof189["audit_sha256"],"730332cafde744d63e0461372e320823be99de6c1d4c1c7a2e207ec23fc3164c")
        self.assertNotIn("receipt_status",proof189)

    def test_nd466_large_signed_complete_original_only(self):
        from scanner.pdf_completion import completion_document
        ref="466/2026/NĐ-CP"
        now=datetime(2026,12,31,tzinfo=timezone.utc)
        row={"doc_number":ref,"status":"pending","last_attachment_error":"ATTACHMENT_HEADER_SIZE_LIMIT"}
        proof=audited_pdf_proof(ref,row,self.hints,now)
        self.assertEqual(proof["audit_sha256"],"b587d6de7658929afd32dffba3cf79dca61bce890cd89eb30ae40e44f95f3eb8")
        self.assertEqual(completion_document({**row,"proof":proof},now,{})["link"],proof["attachment_url"])
        self.assertEqual(row["status"],"pending")
        self.assertNotIn("receipt_status",proof)
        for field,bad in (("sha256","b"*64),("catalog_url","https://vanban.chinhphu.vn/?pageid=27160&docid=221013"),
                          ("url",self.hints[ref]["url"].replace(".pdf","-trang-1.pdf")),
                          ("signature_integrity","unknown"),("signature_cn","other")):
            h=copy.deepcopy(self.hints);h[ref][field]=bad
            self.assertEqual(audited_pdf_proof(ref,row,h,now),{})
        for field,bad in (("size_bytes",41106422),("pages",88),("date","2026-12-31")):
            h=copy.deepcopy(self.hints);h[ref]["first_page_audit"][field]=bad
            self.assertEqual(audited_pdf_proof(ref,row,h,now),{})
        self.assertEqual(audited_pdf_proof(ref,row,self.hints,datetime(2027,1,8,tzinfo=timezone.utc)),{})

    def test_mst_number_first_main_pdf_route_requires_matching_catalogue_and_reference(self):
        from scanner.pdf_completion import public_url, official_audit_origin, completion_document
        ref="79/2026/TT-BKHCN"
        hint=self.hints[ref]
        now=datetime(2026,12,27,tzinfo=timezone.utc)
        row={"doc_number":ref,"status":"pending"}
        link=hint["url"]
        self.assertEqual(public_url(link),link)
        self.assertTrue(official_audit_origin(ref,link,hint["catalog_url"]))
        proof=audited_pdf_proof(ref,row,self.hints,now)
        self.assertEqual(proof["doc_number"],ref)
        self.assertEqual(completion_document({**row,"proof":proof},now,{})["link"],link)
        self.assertNotIn("receipt_status",proof)
        for bad in (link.replace("792026","782026"), link.replace("ttbkhcn0001","ttbkhcn0002"),
                    link.replace("ttbkhcn0001","ttbtc0001"),link+"?token=1",
                    link.replace("mic.mediacdn.vn","mic.mediacdn.vn.example.com"),
                    link.replace("mic.mediacdn.vn","mic.mediacdn.vn:8443")):
            with self.subTest(link=bad):
                changed=copy.deepcopy(self.hints)
                changed[ref]["url"]=bad
                self.assertEqual(audited_pdf_proof(ref,row,changed,now),{})
        for bad in ("https://mst.gov.vn/news/35604.htm","https://other.gov.vn/van-ban-phap-luat/35604.htm"):
            changed=copy.deepcopy(self.hints)
            changed[ref]["catalog_url"]=bad
            self.assertEqual(audited_pdf_proof(ref,row,changed,now),{})

    def test_historical_btp_two_exact_signed_public_copies_and_government_218(self):
        now=datetime(2026,12,28,tzinfo=timezone.utc)
        for ref,day,sha in (
            ("09/2026/TT-BTP","2026-06-15","b0c578f05ec4e66c649739d9806aab2841ccd1d2d4f40448e955a458ab1f1726"),
            ("218/2026/NĐ-CP","2026-06-19","5dc73f63af285c3f7ec9c707922d31d7070c50d83153121e26ab10fb85d4d8d3"),
        ):
            row={"doc_number":ref,"status":"pending"}
            proof=audited_pdf_proof(ref,row,self.hints,now,triage_only=True)
            self.assertEqual(proof["doc_number"],ref)
            self.assertEqual(proof["date"],day)
            self.assertEqual(proof["audit_sha256"],sha)
            self.assertFalse(audited_pdf_proof(ref,row,self.hints,now))
        ref="09/2026/TT-BTP"
        for key,value in (("sha256","1"*64),("catalog_url","https://eaktur.daklak.gov.vn/"),("signature_cn","unknown"),("url",self.hints[ref]["corroborating_pdf_url"]),("signature_integrity","unknown")):
            with self.subTest(key=key):
                hints=copy.deepcopy(self.hints)
                hints[ref][key]=value
                self.assertFalse(audited_pdf_proof(ref,{"doc_number":ref,"status":"pending"},hints,now,triage_only=True))
        hints=copy.deepcopy(self.hints)
        hints[ref]["triage_only"]=False
        self.assertFalse(audited_pdf_proof(ref,{"doc_number":ref,"status":"pending"},hints,now))

    def test_signed_historical_bvhttdl_detail_cannot_become_active_proof(self):
        ref="12/2026/TT-BVHTTDL"
        row={"doc_number":ref,"status":"pending"}
        now=datetime(2026,12,27,tzinfo=timezone.utc)
        proof=audited_pdf_proof(ref,row,self.hints,now,triage_only=True)
        self.assertEqual(proof["date"],"2026-05-22")
        self.assertEqual(proof["doc_number"],ref)
        self.assertEqual(audited_pdf_proof(ref,row,self.hints,now),{})
        for field,value in (("catalog_url","https://bvhttdl.gov.vn/van-ban-chi-tiet?vbid=122804"),("sha256","a"*64),("signature_integrity","unknown")):
            altered=copy.deepcopy(self.hints);altered[ref][field]=value
            self.assertEqual(audited_pdf_proof(ref,row,altered,now,triage_only=True),{})
        altered=copy.deepcopy(self.hints);altered[ref]["triage_only"]=False
        self.assertEqual(audited_pdf_proof(ref,row,altered,now),{})

    def test_nd453_public_mirror_is_only_a_live_header_candidate(self):
        from scanner.pdf_completion import untried_pdf_hint
        ref="453/2026/NĐ-CP"
        row={"doc_number":ref,"status":"pending","sources":[]}
        now=datetime(2026,12,27,tzinfo=timezone.utc)
        hint=self.hints[ref]
        self.assertEqual(audited_pdf_proof(ref,row,self.hints,now),{})
        self.assertEqual(untried_pdf_hint(ref,row,self.hints),hint["url"])
        evidence={"date":"2026-12-25","doc_number":ref,"agency":"Chính phủ","attachment_kind":"pdf",
                  "attachment_url":hint["url"],"date_source":"document_first_page","header_evidence":True}
        with patch("scanner.pdf_completion.pdf_candidate_hints",return_value=self.hints), \
             patch("scanner.review_evidence.verify_review_evidence",return_value=evidence) as verify:
            self.assertEqual(find_pdf(copy.deepcopy(row))["attachment_url"],hint["url"])
            verify.assert_called_once()
        for invalid in ({**evidence,"date":"2026-12-26"},{**evidence,"agency":"Bộ Xây dựng"},{**evidence,"header_evidence":False}):
            with patch("scanner.pdf_completion.pdf_candidate_hints",return_value=self.hints), \
                 patch("scanner.review_evidence.verify_review_evidence",return_value=invalid), \
                 patch("scanner.collectors.search_central_reference_web",return_value=([],"")):
                self.assertEqual(find_pdf(copy.deepcopy(row)),{})

if __name__=="__main__": unittest.main()
