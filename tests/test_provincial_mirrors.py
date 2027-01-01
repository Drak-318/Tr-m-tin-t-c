import unittest
from datetime import datetime
from zoneinfo import ZoneInfo
from unittest.mock import patch
from scanner.provincial_mirrors import mirror_public_file, verified_central_mirror, effective_group, review_lead
from scanner.pdf_completion import public_url
from scanner.fast_lane import prepare_fast_document
from scanner.deep_document_discovery import is_article
from scanner.config import config_for_source

NB="https://ninhbinh.gov.vn/thong-tin-chi-dao-dieu-hanh"
LD="https://syt.lamdong.gov.vn/van-ban-quan-ly"
BN="https://bacninh.gov.vn/vi/van-ban-chi-dao-dieu-hanh"
A="https://storage-vnportal.vnpt.vn/nbh-ubnd/2925/N%C4%83m%202026/V%C4%83n%20b%E1%BA%A3n/CV%20huong%20dan%20qua%20tet%202027.pdf"
B="https://storage-vnportal.vnpt.vn/gov-ldg/1/vanban/Cong%20van%20so%208997639329481816316318.pdf"
TITLE="Công văn 8997/BGDĐT-GDDH V/v hướng dẫn triển khai thực hiện quy định tại Nghị định số 334/2026/NĐ-CP trong lĩnh vực giáo dục đại học"
SOURCE={"name":"Sở Y tế Lâm Đồng","url":LD,"group":"Địa phương"}
def verified_item():
    return {"title":TITLE,"link":B,"source_url":B,"discovery_article_url":LD,"attachment_url":B,
            "attachment_kind":"pdf","date_source":"document_first_page","header_evidence":True,
            "doc_number":"8997/BGDĐT-GDDH","doc_type":"Công văn","agency":"Bộ Giáo dục và Đào tạo",
            "issue_date":datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).date().isoformat()}

class ProvincialMirrorPolicy(unittest.TestCase):
    def test_public_storage_paths_scoped(self):
        for url in (A,B,"https://bacninh.gov.vn/documents/123/vanban.pdf"):
            self.assertEqual(public_url(url),url)
        for url in (B+"?token=abc",B.replace("gov-ldg","unknown-tenant"),B.replace("gov-ldg","gov-ldg/../unknown"),
                    B.replace("storage-vnportal.vnpt.vn","storage-vnportal.vnpt.vn.evil.example")):
            self.assertFalse(mirror_public_file(url))
            self.assertFalse(public_url(url))
    def test_exact_daklak_candidate_still_requires_live_header(self):
        from scanner.pdf_completion import audited_pdf_proof, find_pdf
        ref="61/2026/TT-BYT"
        url="https://vubon.daklak.gov.vn/uploads/xa-vubon/tuyentruyen/khammienphi/thong-tu-61-2026-tt-byt.pdf"
        self.assertEqual(mirror_public_file(url),url)
        self.assertEqual(public_url(url),url)
        for bad in (url+"?x=1",url+"#page=1",url.replace("61-2026","62-2026"),
                    url.replace("vubon.daklak.gov.vn","vubon.daklak.gov.vn.evil.example")):
            self.assertFalse(mirror_public_file(bad))
            self.assertFalse(public_url(bad))
        hint={ref:{"url":url,"date":"2026-12-01"}}
        entry={"doc_number":ref,"status":"pending","sources":[]}
        self.assertFalse(audited_pdf_proof(ref,entry,hint))
        evidence={"doc_number":ref,"attachment_url":url,"attachment_kind":"pdf",
                  "date_source":"document_first_page","date":"2026-12-01","agency":"Bộ Y tế"}
        with patch("scanner.pdf_completion.pdf_candidate_hints",return_value=hint), \
             patch("scanner.review_evidence.verify_review_evidence",return_value=evidence) as verifier, \
             patch("scanner.collectors.search_central_reference_web") as search:
            self.assertEqual(find_pdf(entry),evidence)
            verifier.assert_called_once_with({"link":url,"doc_number":ref,"deep_file":True,"provincial_mirror":True},
                                             allowed_domains=["vubon.daklak.gov.vn"])
            search.assert_not_called()

    def test_two_archival_quang_ngai_files_are_scoped_live_leads(self):
        from scanner.pdf_completion import pdf_candidate_hints,audited_pdf_proof,find_pdf
        from datetime import timezone
        hints=pdf_candidate_hints()
        for ref in ("06/2026/TT-BNV","08/2026/TT-BTP"):
            hint=hints[ref];url=hint["url"]
            self.assertEqual(mirror_public_file(url),url)
            for bad in (url+"?x=1",url+"#page=1",url.rsplit("/",1)[0]+"/other.pdf"):
                self.assertFalse(mirror_public_file(bad))
                self.assertFalse(public_url(bad))
            row={"doc_number":ref,"status":"pending","sources":[]}
            self.assertFalse(audited_pdf_proof(ref,row,hints,datetime(2026,12,26,tzinfo=timezone.utc),triage_only=True))
            proof={"doc_number":ref,"attachment_url":url,"attachment_kind":"pdf","date_source":"document_first_page","header_evidence":True,"date":hint["date"],"agency":"Bộ Nội vụ" if ref.endswith("BNV") else "Bộ Tư pháp"}
            with patch("scanner.review_evidence.verify_review_evidence",return_value=proof),patch("scanner.collectors.search_central_reference_web") as search:
                self.assertEqual(find_pdf(row),proof)
                search.assert_not_called()

    def test_header_parser_repair_retry_is_once_and_never_for_denial(self):
        from scanner.pdf_completion import untried_pdf_hint
        ref="54/2026/TT-BTC"
        url="https://datafiles.nghean.gov.vn/nan-ubnd/2920/quantritintuc20265/1475597623thong-tu-so-54_2026_tt-btc.pdf"
        hints={ref:{"url":url}}
        row={"status":"pending","candidate_checks":{url:1},"last_attachment_error":"ATTACHMENT_HEADER_UNVERIFIED","last_direct_attachment_error":"ATTACHMENT_HEADER_UNVERIFIED"}
        self.assertEqual(untried_pdf_hint(ref,row,hints),url)
        for error in ("ATTACHMENT_HTTP_401","ATTACHMENT_HTTP_403","ATTACHMENT_HTTP_407","ATTACHMENT_HTTP_429","ATTACHMENT_HEADER_NUMBER_MISMATCH"):
            self.assertFalse(untried_pdf_hint(ref,{**row,"last_attachment_error":error},hints))
            self.assertFalse(untried_pdf_hint(ref,{**row,"last_direct_attachment_error":error},hints))
        self.assertFalse(untried_pdf_hint(ref,{**row,"candidate_checks":{url:2}},hints))
        self.assertFalse(untried_pdf_hint("55/2026/TT-BTC",row,{"55/2026/TT-BTC":{"url":url}}))

    def test_bnv_ocr_repair_retries_exact_bytes_once_only(self):
        from scanner.pdf_completion import untried_pdf_hint,pdf_candidate_hints
        ref="06/2026/TT-BNV"
        hints=pdf_candidate_hints();url=hints[ref]["url"]
        row={"status":"pending","candidate_checks":{url:1},"last_attachment_error":"ATTACHMENT_HEADER_UNVERIFIED","last_direct_attachment_error":"ATTACHMENT_HEADER_UNVERIFIED"}
        self.assertEqual(untried_pdf_hint(ref,row,hints),url)
        self.assertFalse(untried_pdf_hint(ref,{**row,"candidate_checks":{url:2}},hints))
        for error in ("ATTACHMENT_HTTP_401","ATTACHMENT_HTTP_403","ATTACHMENT_HTTP_407","ATTACHMENT_HTTP_429","ATTACHMENT_HEADER_NUMBER_MISMATCH"):
            self.assertFalse(untried_pdf_hint(ref,{**row,"last_attachment_error":error},hints))
            self.assertFalse(untried_pdf_hint(ref,{**row,"last_direct_attachment_error":error},hints))
        self.assertFalse(untried_pdf_hint("08/2026/TT-BTP",row,{"08/2026/TT-BTP":{"url":url}}))

    def test_nghe_an_unsigned_mirror_requires_matching_live_header_and_is_historical(self):
        from scanner.pdf_completion import audited_pdf_proof, find_pdf, triage_pdf_backlog, completion_document
        from datetime import timezone
        ref="54/2026/TT-BTC"
        url="https://datafiles.nghean.gov.vn/nan-ubnd/2920/quantritintuc20265/1475597623thong-tu-so-54_2026_tt-btc.pdf"
        self.assertEqual(public_url(url),url)
        for bad in (url+"?x=1",url+"#page=1",url.replace("54_2026","55_2026")):
            self.assertFalse(mirror_public_file(bad))
            self.assertFalse(public_url(bad))
        hints={ref:{"url":url,"date":"2026-05-15","mirror_header_lead":True}}
        proof={"doc_number":ref,"attachment_url":url,"attachment_kind":"pdf","date_source":"document_first_page","header_evidence":True,"date":"2026-05-15","agency":"Bộ Tài chính"}
        now=datetime(2026,12,26,tzinfo=timezone.utc)
        for change in ({},{"date":"2026-12-20"},{"agency":"Bộ Y tế"},{"header_evidence":False},{"attachment_url":"https://mof.gov.vn/other.pdf"}):
            row={"doc_number":ref,"status":"pending","sources":[],"title":ref}
            with patch("scanner.pdf_completion.pdf_candidate_hints",return_value=hints), \
                 patch("scanner.review_evidence.verify_review_evidence",return_value={**proof,**change}), \
                 patch("scanner.collectors.search_central_reference_web",return_value=([],"")):
                self.assertFalse(audited_pdf_proof(ref,row,hints,now,triage_only=True))
                result=find_pdf(row)
                if change:
                    self.assertEqual(result,{})
                else:
                    self.assertEqual(result,proof)
                    row.update(status="ready",proof=result)
                    self.assertEqual(triage_pdf_backlog({"items":{ref:row}},now)["excluded_old"],1)
                    self.assertIsNone(completion_document(row,now,{}))
                    self.assertNotIn("receipt_status",row)

    def test_own_header_not_local_notice(self):
        item=verified_item()
        self.assertTrue(verified_central_mirror(item))
        self.assertEqual(effective_group(item,"Địa phương"),"Văn Bản TW")
        doc=prepare_fast_document(SOURCE,item,{"items":{}})
        self.assertIsNotNone(doc)
        self.assertEqual(doc["doc_number"],"8997/BGDĐT-GDDH")
        self.assertEqual(doc["agency"],"Bộ Giáo dục và Đào tạo")
        self.assertEqual(doc["link"],B)
        for change in ({"header_evidence":False},{"date_source":""},{"doc_number":"358/SYT-TCCB","agency":"Sở Y tế Lâm Đồng"},{"issue_date":"2020-12-01"}):
            self.assertIsNone(prepare_fast_document(SOURCE,{**item,**change},{"items":{}}))
    def test_verified_provincial_circular_can_be_delivered(self):
        item={**verified_item(),"title":"Thông tư 227/2026/TT-BQP hướng dẫn thực hiện chế độ tiền thưởng","doc_type":"Thông tư","doc_number":"227/2026/TT-BQP","agency":"Bộ Quốc phòng"}
        doc=prepare_fast_document(SOURCE,item,{"items":{}})
        self.assertIsNotNone(doc)
        self.assertEqual(doc["doc_number"],"227/2026/TT-BQP")
        self.assertIsNone(prepare_fast_document(SOURCE,item,{"items":{"227/2026/TT-BQP":{"previous_link":"https://mod.gov.vn/vanban"}}}))
    def test_pending_is_not_a_document(self):
        lead=review_lead({"url":A,"doc_number":"14644/BNV-CNCC","title":"Tải về","error":"DEEP_HEADER_DEFERRED"},{"url":NB})
        self.assertTrue(lead["deep_file"])
        self.assertTrue(lead["require_original_header"])
        self.assertFalse(verified_central_mirror(lead))
        self.assertEqual(lead["doc_number"],"14644/BNV-CNCC")
        self.assertFalse(review_lead({"url":A,"title":"Dự thảo thông tư"},{"url":NB}))
    def test_real_catalog_routes(self):
        self.assertTrue(is_article("https://bacninh.gov.vn/web/so-noi-vu/van-ban-chi-dao/-/g/vanban/4268903"))
        self.assertTrue(is_article("https://cchc.lamdong.gov.vn/links/docchitiet.aspx?docid=15"))
        self.assertFalse(is_article(BN))
    def test_bounded_secondary_pass_and_no_duplicate_registry_rows(self):
        from scanner.source_registry import include_backfill_sources
        from scanner.provincial_mirrors import configure_backfill
        rows=[{"url":NB},{"url":LD},{"url":BN},{"url":"https://moh.gov.vn/"}]
        selected=include_backfill_sources(rows,[NB,LD,BN],[NB,BN])
        self.assertEqual([r["url"] for r in selected],[NB,BN,"https://moh.gov.vn/"])
        config=configure_backfill({"max_pages":3,"max_items":100,"optional_work_budget_seconds":35})
        self.assertEqual(config["max_pages"],6)
        self.assertEqual(config["mirror_listing_limit"],96)
        self.assertTrue(config["mirror_backfill"])

    def test_slow_ninh_binh_petition_files_are_stage_only_even_in_backfill(self):
        from scanner.config import load_source_config
        from scanner.provincial_mirrors import configure_backfill
        from scanner.collectors import scan_source

        source={"url":"https://hdnd.ninhbinh.gov.vn/kien-nghi-cu-tri/van-ban-tra-loi-cua-cac-bo-nganh-trung-uong",
                "name":"Ninh Bình - văn bản trả lời kiến nghị cử tri","group":"Địa phương"}
        cfg=config_for_source(source,load_source_config())
        self.assertEqual(cfg["optional_work_budget_seconds"],60)
        self.assertEqual(cfg["mirror_immediate_checks"],0)
        self.assertTrue(cfg["provincial_mirror_discovery"])
        self.assertEqual(configure_backfill(cfg)["mirror_immediate_checks"],0)
        files={f"https://file-hdnd.ninhbinh.gov.vn/vanban/file-{i}.pdf" for i in range(10)}
        # Model the actual 10 public catalogue candidates. Staging does not
        # assert any PDF identity or download bytes in the collection lane.
        def listing(session,url,config,*args,**kwargs):
            config["_mirror_listing_candidates"]={url:{"url":url,"label":"Tải về","article_url":source["url"]} for url in files}
            return [],1,200
        for variant in (cfg,configure_backfill(cfg)):
            scoped={**variant,"source_validation_only":True,"browser_fallback":False,
                    "browser_fallback_auto":False,"sitemap_path_regex":"","sitemap_article_only":False,
                    "fallback_feed_urls":[]}
            with patch("scanner.collectors._collect_primary",side_effect=listing), \
                 patch("scanner.deep_document_discovery.inspect_candidates") as inspect:
                result=scan_source(source,scoped)
            inspect.assert_not_called()
            self.assertEqual(result["items"],[])
            self.assertEqual({row["link"] for row in result["document_leads"]},files)
            self.assertTrue(all(row["review_lead"] and row["require_original_header"] for row in result["document_leads"]))

    def test_tax_portal_optional_budget_is_exact_and_does_not_weaken_proof(self):
        from scanner.config import load_source_config
        cfg=load_source_config()
        source={"url":"https://angiang.gdt.gov.vn/","name":"Thuế An Giang","group":"Địa phương"}
        self.assertEqual(config_for_source(source,cfg)["optional_work_budget_seconds"],45)
        self.assertNotIn("optional_work_budget_seconds",config_for_source({**source,
            "url":"https://angiang.gdt.gov.vn/other"},cfg))
        self.assertNotIn("require_document_attachment",config_for_source(source,cfg))
        # Other provincial catalogs retain their original immediate checks.
        self.assertEqual(config_for_source({"url":BN},cfg)["mirror_immediate_checks"],2)

    def test_source_configuration(self):
        for url in (NB,LD,BN):
            config=config_for_source({"url":url,"group":"Địa phương"},{"defaults":{},"sources":{}})
            self.assertTrue(config["provincial_mirror_discovery"])
            self.assertTrue(config["deep_document_discovery"])

try:
    from bs4 import BeautifulSoup
except ImportError:
    BeautifulSoup=None

@unittest.skipUnless(BeautifulSoup,"BeautifulSoup required for HTML fixtures")
class ProvincialHTMLTests(unittest.TestCase):
    def test_citizen_response_catalogue_does_not_requeue_clearly_old_rows(self):
        from scanner.provincial_mirrors import listing_candidates
        from datetime import date
        page="https://hdnd.ninhbinh.gov.vn/kien-nghi-cu-tri/van-ban-tra-loi-cua-cac-bo-nganh-trung-uong"
        file="https://file-hdnd.ninhbinh.gov.vn/cttpostdocument/1786349090404_cv_5922_bo_y_te.pdf"
        newer="https://file-hdnd.ninhbinh.gov.vn/cttpostdocument/1798767777000_cv_new.pdf"
        def row(n,d,url):
            return f'<tr><td>{n}</td><td>{d}</td><td>Bộ Y tế trả lời kiến nghị cử tri</td><td><a download href="{url}">Tải về</a></td></tr>'
        def table(rows):
            return BeautifulSoup('<table><thead><tr><th>Số ký hiệu</th><th>Ngày ban hành</th><th>Trích yếu</th><th>Tải về</th></tr></thead><tbody>'+rows+'</tbody></table>',"html.parser")
        old=row("5922/BYT-VPB","6/8/2026",file)
        future=row("9999/BYT-VPB","31/12/2026",newer)
        today=date(2027,1,1)
        candidates=listing_candidates(table(old+future),page,today=today)
        self.assertEqual([r["url"] for r in candidates],[newer])
        self.assertEqual(candidates[0]["catalogue_issue_date"],"2026-12-31")
        self.assertNotIn("issue_date",candidates[0])
        self.assertEqual(len(listing_candidates(table(old.replace("6/8/2026","31/10/2026")),page,today=today)),1)
        self.assertEqual(len(listing_candidates(table(old),page.replace("/kien-nghi-cu-tri/","/other/"),today=today)),1)
        conflict=old+row("5922/BYT-VPB","31/12/2026",file)
        self.assertEqual(len(listing_candidates(table(conflict),page,today=today)),1)

    def test_direct_listing_download_and_exact_number(self):
        from scanner.provincial_mirrors import listing_candidates
        html=f'<table><tr><td>8997/BGDĐT-GDDH</td><td>Hướng dẫn thực hiện Nghị định số 334/2026/NĐ-CP</td><td><button data-file-url="{B}"></button></td></tr></table>'
        rows=listing_candidates(BeautifulSoup(html,"html.parser"),LD)
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]["url"],B)
        self.assertEqual(rows[0]["number"],"8997/BGDĐT-GDDH")
    def test_generic_label_does_not_claim_cited_decree(self):
        from scanner.deep_document_discovery import discover_candidates
        html=f'<article><a href="{B}">V/v hướng dẫn triển khai Nghị định số 334/2026/NĐ-CP</a></article>'
        row=discover_candidates(BeautifulSoup(html,"html.parser"),LD,["storage-vnportal.vnpt.vn"])[0]
        self.assertEqual(row["number"],"")
    def test_two_hidden_links_remain_independent_on_budget_expiry(self):
        from scanner.deep_document_discovery import inspect_article
        html=f'<article><p><a href="{A}">Xem thêm</a><button data-download-url="{B}">Tải về</button></p></article>'
        page=NB+"/test-123"
        docs,pending,count=inspect_article(None,BeautifulSoup(html,"html.parser"),page,{},lambda:True)
        self.assertEqual(count,2)
        self.assertEqual(docs,[])
        leads=[review_lead(r,{"url":NB}) for r in pending]
        self.assertEqual({r["link"] for r in leads},{A,B})
    @patch("scanner.review_evidence.fetch_document_header")
    @patch("scanner.review_evidence.verify_document_attachment")
    def test_verified_alternate_link_and_mismatch(self,verify,header):
        from scanner.review_evidence import verify_review_evidence
        alt=B.replace("Cong","cong")
        verify.side_effect=[("","","ATTACHMENT_HTTP_404"),(alt,"pdf","")]
        header.return_value={"doc_number":"8997/BGDĐT-GDDH","doc_type":"Công văn","agency":"Bộ Giáo dục và Đào tạo","issue_date":datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).date().isoformat(),"header_evidence":True}
        row={"link":B,"alternate_file_urls":[alt],"doc_number":"8997/BGDĐT-GDDH","deep_file":True,"provincial_mirror":True}
        proof=verify_review_evidence(row)
        self.assertEqual(proof["attachment_url"],alt)
        self.assertTrue(proof["header_evidence"])
        verify.side_effect=None
        verify.return_value=(B,"pdf","")
        header.return_value["doc_number"]="334/2026/NĐ-CP"
        self.assertFalse(verify_review_evidence(row)["date"])

if __name__=="__main__":
    unittest.main()
