import unittest
from unittest.mock import patch
from bs4 import BeautifulSoup
from scanner.deep_document_discovery import discover_candidates, inspect_article, is_article

PAGE="https://ninhbinh.gov.vn/thong-tin-chi-dao-dieu-hanh/trien-khai-401245"
A="https://storage-vnportal.vnpt.vn/nbh-ubnd/2453/2024/Vanban/13701%20bo.pdf"
B="https://storage-vnportal.vnpt.vn/nbh-ubnd/2453/2024/Vanban/7449%20vp3.pdf"
HTML=f"""<article><a href="{A}">Xem</a><a href="{A}">Văn bản số 13701/BNNMT-MT;</a>
<button data-file-url="{B}" href="#">Văn bản số 7449/VPUBND-VP3 tại đây.</button>
<a href="https://untrusted.example/fake.pdf">Tải về</a>
<a href="{A}?token=abc">Tải về</a></article>"""
class DeepDiscoveryTest(unittest.TestCase):
    def test_provincial_detail_query_and_public_data_attributes(self):
        from scanner.deep_document_discovery import is_article,discover_candidates
        from bs4 import BeautifulSoup
        url="https://syt.lamdong.gov.vn/?pageid=52444&p_steering=716445"
        self.assertTrue(is_article(url))
        self.assertFalse(is_article("https://syt.lamdong.gov.vn/?pageid=52444"))
        soup=BeautifulSoup('<article><span data-file-url="/files/one.pdf">Tải về</span><a href="/files/two.pdf">123/2026/TT-BTC</a><button onclick="window.open(\'/files/bad.pdf\')">Tải về</button></article>',"html.parser")
        candidates=discover_candidates(soup,url,["lamdong.gov.vn"])
        self.assertEqual({r["url"] for r in candidates},{"https://syt.lamdong.gov.vn/files/one.pdf","https://syt.lamdong.gov.vn/files/two.pdf"})
        self.assertEqual(next(r for r in candidates if r["url"].endswith("two.pdf"))["number"],"123/2026/TT-BTC")

    @patch("scanner.deep_document_discovery.fetch_document_header")
    @patch("scanner.deep_document_discovery.verify_document_attachment")
    def test_quyhop_rollout_article_uses_own_attachment_number(self,verify,header):
        page="https://quyhop.nghean.gov.vn/tiep-can-thong-tin-tuyen-truyen-pbpl/trien-khai-thuc-hien-nghi-quyet-so-47-2026-nq-hdnd--1105320"
        attached="https://datafiles.nghean.gov.vn/nan-ubnd/2940/quantritintuc202612/cong%20v%C4%83n%202473.pdf"
        settings={"deep_attachment_domains":["datafiles.nghean.gov.vn"]}
        self.assertTrue(is_article(page))
        self.assertFalse(is_article(page.rsplit("/",1)[0]))
        self.assertFalse(is_article(page.replace("quyhop.nghean.gov.vn","other.example")))
        soup=BeautifulSoup(f'<article><h1>Triển khai thực hiện Nghị quyết số 47/2026/NQ-HĐND</h1><a href="{attached}">Tải về</a><iframe src="{attached}"></iframe><a href="https://untrusted.example/false.pdf">Tải về</a></article>',"html.parser")
        verify.return_value=(attached,"pdf","")
        header.return_value={"doc_number":"2473/UBND-VHXH","issue_date":"2026-12-31","doc_type":"Công văn","agency":"UBND xã Quỳ Hợp","title":"V/v triển khai thực hiện Nghị quyết số 47/2026/NQ-HĐND"}
        rows,review,count=inspect_article(None,soup,page,settings,lambda:False)
        self.assertEqual(count,1)
        self.assertEqual(review,[])
        self.assertEqual([x["doc_number"] for x in rows],["2473/UBND-VHXH"])

    def test_multi_file_labels_and_safe_domains(self):
        rows=discover_candidates(BeautifulSoup(HTML,"html.parser"),PAGE,["ninhbinh.gov.vn","storage-vnportal.vnpt.vn"])
        self.assertEqual({r["url"] for r in rows},{A,B})
        self.assertEqual({r["number"] for r in rows},{"13701/BNNMT-MT","7449/VPUBND-VP3"})
        self.assertTrue(is_article(PAGE))
        self.assertFalse(is_article("https://ninhbinh.gov.vn/thong-tin-chi-dao-dieu-hanh"))
    @patch("scanner.deep_document_discovery.fetch_document_header")
    @patch("scanner.deep_document_discovery.verify_document_attachment")
    def test_two_independent_documents(self,verify,header):
        verify.side_effect=lambda session,url,*args:(url,"pdf","")
        header.side_effect=lambda session,url,*args:{"doc_number":"13701/BNNMT-MT" if url==A else "7449/VPUBND-VP3","issue_date":"2026-12-01","doc_type":"Công văn","agency":"Cơ quan thử nghiệm"}
        rows,review,count=inspect_article(None,BeautifulSoup(HTML,"html.parser"),PAGE,{},lambda:False)
        self.assertEqual(count,2)
        self.assertEqual(review,[])
        self.assertEqual({x["source_url"] for x in rows},{A,B})
        self.assertTrue(all(x["discovery_article_url"]==PAGE and x["published_date"] is None for x in rows))
    @patch("scanner.deep_document_discovery.fetch_document_header",return_value={})
    @patch("scanner.deep_document_discovery.verify_document_attachment")
    def test_missing_header_stays_pending(self,verify,header):
        verify.side_effect=lambda session,url,*args:(url,"pdf","")
        rows,review,count=inspect_article(None,BeautifulSoup(HTML,"html.parser"),PAGE,{},lambda:False)
        self.assertEqual(rows,[])
        self.assertEqual(len(review),2)
        self.assertTrue(all(x["error"]=="DEEP_HEADER_UNVERIFIED" for x in review))
    @patch("scanner.deep_document_discovery.verify_document_attachment")
    def test_budget_keeps_candidates_visible(self,verify):
        rows,review,count=inspect_article(None,BeautifulSoup(HTML,"html.parser"),PAGE,{},lambda:True)
        self.assertEqual(rows,[])
        self.assertEqual(len(review),2)
        verify.assert_not_called()



    @patch("scanner.deep_document_discovery.fetch_document_header")
    @patch("scanner.deep_document_discovery.verify_document_attachment")
    def test_large_article_retains_and_resumes_every_file(self,verify,header):
        urls=[f"https://ninhbinh.gov.vn/files/{i}.pdf" for i in range(1,9)]
        html="<article>"+ "".join(f'<a href="{url}">Thông tư số {i}/2026/TT-BTC</a>' for i,url in enumerate(urls,1))+"</article>"
        soup=BeautifulSoup(html,"html.parser")
        verify.side_effect=lambda session,url,*args:(url,"pdf","")
        header.side_effect=lambda session,url,*args:{"doc_number":f"{urls.index(url)+1}/2026/TT-BTC","issue_date":"2026-12-01","doc_type":"Thông tư","agency":"Bộ Tài chính"}
        cfg={"deep_max_files_per_article":3}
        rows,review,count=inspect_article(None,soup,PAGE,cfg,lambda:False)
        self.assertEqual(count,8)
        self.assertEqual(len(rows),3)
        self.assertEqual(len(review),5)
        self.assertTrue(all(x["error"]=="DEEP_BATCH_DEFERRED" for x in review))
        rows,review,count=inspect_article(None,soup,PAGE,cfg,lambda:False,previous={"status":"pending","rows":rows,"review":review})
        self.assertEqual(len(rows),6)
        self.assertEqual(len(review),2)
        rows,review,count=inspect_article(None,soup,PAGE,cfg,lambda:False,previous={"status":"pending","rows":rows,"review":review})
        self.assertEqual(len(rows),8)
        self.assertFalse(review)
        self.assertEqual({row["link"] for row in rows},set(urls))
        self.assertEqual(verify.call_count,8)

    @patch("scanner.deep_document_discovery.fetch_document_header")
    @patch("scanner.deep_document_discovery.verify_document_attachment")
    def test_deferred_files_get_slots_before_repeat_failure(self,verify,header):
        urls=[f"https://ninhbinh.gov.vn/files/{i}.pdf" for i in range(1,5)]
        html="<article>"+ "".join(f'<a href="{url}">Thông tư số {i}/2026/TT-BTC</a>' for i,url in enumerate(urls,1))+"</article>"
        soup=BeautifulSoup(html,"html.parser")
        verify.side_effect=lambda session,url,*args:("",None,"ATTACHMENT_HTTP_503") if url==urls[0] else (url,"pdf","")
        header.side_effect=lambda session,url,*args:{"doc_number":f"{urls.index(url)+1}/2026/TT-BTC","issue_date":"2026-12-01","doc_type":"Thông tư"}
        cfg={"deep_max_files_per_article":2}
        rows,review,count=inspect_article(None,soup,PAGE,cfg,lambda:False)
        self.assertEqual(verify.call_count,2)
        rows,review,count=inspect_article(None,soup,PAGE,cfg,lambda:False,previous={"status":"pending","rows":rows,"review":review})
        self.assertEqual(len(rows),3)
        self.assertEqual(len(review),1)
        self.assertEqual(review[0]["url"],urls[0])
        self.assertEqual(verify.call_count,4)

    def test_nhan_dan_multi_number_and_viewer(self):
        page="https://nhandan.vn/cong-bo-nghi-quyet-post1007495.html"
        html="""<article>
        <a href="https://cdn.nhandan.vn/files/54.pdf">Nghị quyết số 54/2026/QH16</a>
        <a href="https://cdn.nhandan.vn/files/63.pdf">Nghị quyết số 63/2026/QH16</a>
        <iframe src="/viewer.html?file=https%3A%2F%2Fcdn.nhandan.vn%2Ffiles%2F24.pdf" title="Nghị quyết số 24/2026/UBTVQH16"></iframe>
        <a href="https://cdn.nhandan.vn/files/25.pdf">Nghị quyết số 25/2026/UBTVQH16</a>
        </article>"""
        rows=discover_candidates(BeautifulSoup(html,"html.parser"),page,["nhandan.vn"])
        self.assertTrue(is_article(page))
        self.assertEqual(len(rows),4)
        self.assertEqual({r["number"] for r in rows},{"54/2026/QH16","63/2026/QH16","24/2026/UBTVQH16","25/2026/UBTVQH16"})
        self.assertIn("https://cdn.nhandan.vn/files/24.pdf",{r["url"] for r in rows})

    def test_archive_is_reviewed_not_exported(self):
        page="https://nhandan.vn/cong-bo-nghi-quyet-post1007495.html"
        soup=BeautifulSoup('<article><a href="/files/document.zip">Tải về</a><a href="/files/document.rar">Tải về</a></article>',"html.parser")
        rows,review,count=inspect_article(None,soup,page,{},lambda:False)
        self.assertEqual(count,2)
        self.assertFalse(rows)
        self.assertTrue(all(x["error"]=="DEEP_ARCHIVE_REVIEW_REQUIRED" for x in review))

class DeepMemoryTest(unittest.TestCase):
    def test_persistent_retry_and_cache(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from scanner import deep_article_memory as memory
        with TemporaryDirectory() as d, patch.object(memory,"PATH",Path(d)/"memory.json"):
            source="https://ninhbinh.gov.vn/"
            memory.register(source,[{"link":PAGE,"title":"Công bố văn bản"}])
            self.assertEqual(len(memory.due(source)),1)
            memory.record(source,PAGE,"Công bố văn bản",[],[{"url":A}],1)
            self.assertEqual(len(memory.due(source)),0)
            self.assertEqual(memory.lookup(source,PAGE)["attempts"],1)
            self.assertEqual(memory.stats(source)["pending"],1)
            memory.record(source,PAGE,"Công bố văn bản",[{"link":A}],[],1)
            self.assertEqual(memory.cached(source,PAGE)["rows"],[{"link":A}])
            self.assertEqual(memory.stats(source)["checked"],1)


class EducationDeepDiscoveryTest(unittest.TestCase):
    page="https://giaoducthoidai.vn/quy-dinh-post768950.html"
    def test_generic_link_number_from_context(self):
        html='<article><p>Xem toàn văn Thông tư 08/2026/TT-BGDĐT <a href="https://cdn.giaoducthoidai.vn/files/08-2026-tt-bgddt-signed.pdf">TẠI ĐÂY.</a></p></article>'
        candidates=discover_candidates(BeautifulSoup(html,"html.parser"),self.page,["giaoducthoidai.vn"])
        self.assertTrue(is_article(self.page))
        self.assertFalse(is_article("https://giaoducthoidai.vn/chinh-sach/"))
        self.assertEqual(candidates[0]["number"],"08/2026/TT-BGDĐT")
        self.assertEqual(candidates[0]["number_basis"],"nearby_text")
    def test_filename_hint_not_verified(self):
        html='<article><a href="https://cdn.giaoducthoidai.vn/files/22-2026-tt-bgddt-signed.pdf">TẠI ĐÂY.</a></article>'
        c=discover_candidates(BeautifulSoup(html,"html.parser"),self.page,["giaoducthoidai.vn"])[0]
        self.assertEqual(c["number"],"22/2026/TT-BGDĐT")
        self.assertEqual(c["number_basis"],"filename_hint")
    @patch("scanner.deep_document_discovery.verify_document_attachment")
    def test_conflicting_number_not_exported(self,verify):
        html='<article><p>Xem toàn văn Thông tư 08/2026/TT-BGDĐT <a href="/22-2026-tt-bgddt-signed.pdf">TẠI ĐÂY.</a></p></article>'
        rows,review,count=inspect_article(None,BeautifulSoup(html,"html.parser"),self.page,{},lambda:False)
        self.assertFalse(rows)
        self.assertEqual(review[0]["error"],"DEEP_CONFLICTING_LABELS")
        verify.assert_not_called()
    @patch("scanner.deep_document_discovery.fetch_document_header")
    @patch("scanner.deep_document_discovery.verify_document_attachment")
    def test_draft_kept_separately_without_fake_number(self,verify,header):
        html='<article><p>Xem toàn văn dự thảo Thông tư về bữa ăn học đường <a href="/28102026-dt-thong-tu-du-thao.docx">TẠI ĐÂY.</a></p></article>'
        verify.side_effect=lambda session,url,*args:(url,"docx","")
        rows,review,count=inspect_article(None,BeautifulSoup(html,"html.parser"),self.page,{},lambda:False)
        self.assertFalse(rows)
        self.assertEqual(review[0]["error"],"DEEP_DRAFT_REVIEW_REQUIRED")
        self.assertEqual(review[0]["doc_number"],"")
        self.assertEqual(review[0]["doc_type"],"Dự thảo")
        header.assert_not_called()

class ObservedNinhBinhLinksTest(unittest.TestCase):
    def test_duplicate_anchor_two_public_files(self):
        a="https://storage-vnportal.vnpt.vn/nbh-ubnd/2453/2024/Vanban/13701%20b%E1%BB%99.pdf"
        b="https://storage-vnportal.vnpt.vn/nbh-ubnd/2453/2024/Vanban/7449%20vp3.pdf"
        html=f'<article><p><a href="{a}">Xem&nbsp;</a><a href="{a}">Văn bản số 13701/BNNMT-MT;</a>&nbsp;<a href="{b}">Văn bản số 7449/VPUBND-VP3 tại đây.</a></p></article>'
        rows=discover_candidates(BeautifulSoup(html,"html.parser"),PAGE,["ninhbinh.gov.vn","storage-vnportal.vnpt.vn"])
        self.assertEqual({r["number"] for r in rows},{"13701/BNNMT-MT","7449/VPUBND-VP3"})
        self.assertEqual(len(rows),2)


class PressReleaseAttachmentTests(unittest.TestCase):
    def test_non_original_file_does_not_hide_verified_sibling(self):
        from scanner.deep_document_discovery import inspect_candidates
        from scanner.document_header import NON_INSTRUMENT_PRESS_RELEASE,PRESS_RELEASE_AUDIT_URL
        url="https://dongnai.gov.vn/files/60-nq-original.pdf"
        candidates=[{"url":u,"number":"60/2026/NQ-HĐND","label":"Nghị quyết số 60/2026/NQ-HĐND"} for u in (PRESS_RELEASE_AUDIT_URL,url)]
        cfg={}
        def header(session,verified,kind,domains,config):
            config.pop("_header_error",None)
            if verified==PRESS_RELEASE_AUDIT_URL:
                config["_header_error"]=NON_INSTRUMENT_PRESS_RELEASE
                return {}
            return {"doc_number":"60/2026/NQ-HĐND","issue_date":"2026-12-10","doc_type":"Nghị quyết","agency":"HĐND thành phố Đồng Nai","header_evidence":True}
        with patch("scanner.deep_document_discovery.verify_document_attachment",side_effect=lambda session,u,*args:(u,"pdf","")),patch("scanner.deep_document_discovery.fetch_document_header",side_effect=header):
            rows,review,count=inspect_candidates(None,candidates,"https://dongnai.gov.vn/news/press",["dongnai.gov.vn"],cfg,lambda:False)
        self.assertEqual(count,2)
        self.assertEqual([r["link"] for r in rows],[url])
        self.assertEqual(review[0]["status"],"not_original")
        self.assertEqual(review[0]["doc_number"],"")
        self.assertEqual(review[0]["non_instrument"],"press_release")
        from scanner.provincial_mirrors import review_lead
        self.assertIsNone(review_lead(review[0],{"url":"https://dongnai.gov.vn","name":"Đồng Nai"}))
