import unittest
from bs4 import BeautifulSoup
from scanner.school_law import catalogue_rows,next_page
from scanner.source_urls import SCHOOL_LAW_ROOT
from scanner.config import config_for_source

DETAIL="/van-ban/nghi-dinh-so-4132026nd-cp/vbct/41014/91450"
DETAIL2="/van-ban/vb-2/vbct/41014/91443"

def table(number="413/2026/NÐ-CP",title="Nghị định số 413/2026/NĐ-CP sửa đổi Nghị định số 104/2025/NĐ-CP",href=DETAIL):
    return f'''<a href="{DETAIL2}">Related document</a>
    <table><thead><tr><th>Số ký hiệu · trích yếu · ngày đăng · cơ quan</th><th>Tệp đính kèm</th></tr></thead>
    <tbody><tr><td class="qi-vb-trich"><div class="qi-vb-so"><b>{number}</b></div>
    <a class="qi-vb-ten" href="{href}">{title}</a><div class="qi-vb-meta">
    <span class="qi-vb-ngay" title="Ngày đăng">24/12/2026</span><span class="qi-vb-phu">Phòng Kiểm tra - Pháp chế</span></div></td>
    <td class="qi-vb-tep"><a href="/tai/public-token/attachment.pdf">Tải về</a></td></tr></tbody></table>
    <a title="Trang cuối" href="{SCHOOL_LAW_ROOT}?trang=18">»</a>
    <a title="Trang sau" href="{SCHOOL_LAW_ROOT}?trang=2">›</a>'''

class SchoolLawTests(unittest.TestCase):
    def test_own_number_only_and_posting_metadata_not_issuance(self):
        [r]=catalogue_rows(BeautifulSoup(table(),"html.parser"),SCHOOL_LAW_ROOT)
        self.assertEqual(r["doc_number"],"413/2026/NĐ-CP")
        self.assertEqual(r["source_published_date"],"2026-12-24")
        self.assertIsNone(r["published_date"])
        self.assertTrue(r["structured_number_evidence"])
        for key in ("issue_date","agency","structured_issue_date_evidence","attachment_url","header_evidence"):
            self.assertNotIn(key,r)
        self.assertEqual(r["link"],"https://kiemtra-phapche.hcm.edu.vn"+DETAIL)

    def test_eth_correction_and_blank_number_preserves_only_detail_lead(self):
        [r]=catalogue_rows(BeautifulSoup(table("114/2026/TT-BGDÐT","Thông tư 114/2026/TT-BGDĐT sửa đổi"),"html.parser"),SCHOOL_LAW_ROOT)
        self.assertEqual(r["doc_number"],"114/2026/TT-BGDĐT")
        [r]=catalogue_rows(BeautifulSoup(table("","Về triển khai Nghị định số 104/2025/NĐ-CP"),"html.parser"),SCHOOL_LAW_ROOT)
        self.assertNotIn("doc_number",r)
        self.assertTrue(r["_sitemap_attachment_only"])
        [r]=catalogue_rows(BeautifulSoup(table("114/2026/TT-BGDÐT","Thông tư 113/2026/TT-BGDĐT sửa đổi"),"html.parser"),SCHOOL_LAW_ROOT)
        self.assertNotIn("doc_number",r)
        self.assertTrue(r["_sitemap_attachment_only"])

    def test_omitted_serial_cell_keeps_numbered_siblings_and_attachment_only(self):
        # Actual public page 17 contained unnumbered catalogues intermixed
        # with numbered regulations. An absent serial node is valid.
        src=BeautifulSoup(table(), "html.parser")
        first=src.select_one("tbody tr")
        missing=BeautifulSoup(table("", "Danh mục văn bản viện dẫn Nghị định số 289/2025/NĐ-CP", DETAIL2),"html.parser").select_one("tbody tr")
        missing.select_one(".qi-vb-so").decompose()
        first.insert_before(missing)
        rows=catalogue_rows(src,SCHOOL_LAW_ROOT+"?trang=17")
        self.assertEqual(len(rows),2)
        self.assertTrue(rows[0]["_sitemap_attachment_only"])
        self.assertNotIn("doc_number",rows[0])
        self.assertNotIn("structured_number_evidence",rows[0])
        self.assertEqual(rows[0]["source_published_date"],"2026-12-24")
        self.assertEqual(rows[1]["doc_number"],"413/2026/NĐ-CP")
        self.assertTrue(rows[1]["structured_number_evidence"])
        # Other mandatory schema markers remain required.
        missing.select_one(".qi-vb-ngay").decompose()
        self.assertIsNone(catalogue_rows(src,SCHOOL_LAW_ROOT+"?trang=17"))

    def test_scope_schema_and_exact_next_page(self):
        s=BeautifulSoup(table(),"html.parser")
        self.assertEqual(next_page(s,SCHOOL_LAW_ROOT),SCHOOL_LAW_ROOT+"?trang=2")
        self.assertIsNone(next_page(s,SCHOOL_LAW_ROOT+"?trang=2"))
        self.assertIsNone(catalogue_rows(s,SCHOOL_LAW_ROOT+"?unknown=1"))
        self.assertIsNone(catalogue_rows(BeautifulSoup(table(href="https://other.gov.vn"+DETAIL),"html.parser"),SCHOOL_LAW_ROOT))
        self.assertIsNone(catalogue_rows(BeautifulSoup(table().replace("ngày đăng · cơ quan","Ngày ban hành"),"html.parser"),SCHOOL_LAW_ROOT))

    def test_admitted_pages_do_not_recrawl_subsequent_pages(self):
        config={"defaults":{"max_pages":5},"sources":{SCHOOL_LAW_ROOT:{"max_pages":3}}}
        self.assertEqual(config_for_source({"url":SCHOOL_LAW_ROOT},config)["max_pages"],3)
        p=config_for_source({"url":SCHOOL_LAW_ROOT+"?trang=2"},config)
        self.assertEqual(p["max_pages"],1)
        self.assertTrue(p["deep_document_discovery"])
        self.assertEqual(config_for_source({"url":SCHOOL_LAW_ROOT+"?unknown=1"},config)["max_pages"],5)


CHALLENGE="""<html><body><div>Please enable JavaScript to view the page content.</div>
<p>Your support ID is: 123456789. This question is for testing whether you are a human visitor and to prevent automated spam submission.</p>
<form><p>What code is in the image?</p><input><button>submit</button></form></body></html>"""

class SchoolLawHumanVerificationTests(unittest.TestCase):
    def test_exact_challenge_not_generic_malformed_html(self):
        from scanner.collectors import parse_html_items, SourceFetchError
        from scanner.school_law import human_verification_page
        soup=BeautifulSoup(CHALLENGE,"html.parser")
        self.assertTrue(human_verification_page(soup,SCHOOL_LAW_ROOT))
        self.assertTrue(human_verification_page(soup,SCHOOL_LAW_ROOT+"?trang=16"))
        self.assertFalse(human_verification_page(soup,"https://example.org/"))
        self.assertFalse(human_verification_page(BeautifulSoup("<p>What code is in the image?</p>","html.parser"),SCHOOL_LAW_ROOT))
        cfg={}
        with self.assertRaises(SourceFetchError) as err:
            parse_html_items(CHALLENGE,SCHOOL_LAW_ROOT,cfg)
        self.assertEqual(err.exception.kind,"ACCESS_RESTRICTED")
        self.assertIsNone(err.exception.http_status)
        self.assertTrue(cfg["_school_law_human_verification"])
        cfg={}
        with self.assertRaises(SourceFetchError) as err:
            parse_html_items("<html><body>Unknown layout</body></html>",SCHOOL_LAW_ROOT,cfg)
        self.assertEqual(err.exception.kind,"PARSER")
        self.assertNotIn("_school_law_human_verification",cfg)
        # Exact genuine table is not rejected even if its page contains a
        # quotation about human verification.
        rows,_=parse_html_items(table()+CHALLENGE,SCHOOL_LAW_ROOT,{})
        self.assertEqual(len(rows),1)

    def test_source_stops_after_challenge_and_preserves_prior_page_leads(self):
        from unittest.mock import patch, Mock
        from scanner.collectors import scan_source
        from scanner.fallback_policy import should_try_browser_fallback
        self.assertFalse(should_try_browser_fallback({"browser_fallback":True},"ACCESS_RESTRICTED"))
        self.assertFalse(should_try_browser_fallback({"browser_fallback":True},"RATE_LIMIT"))
        def response(url,html):
            return Mock(url=url,text=html,headers={"Content-Type":"text/html"},status_code=200)
        source={"url":SCHOOL_LAW_ROOT,"group":"Địa phương","name":"Phòng Kiểm tra - Pháp chế TP.HCM"}
        cfg={"mode":"html","max_pages":3,"max_items":150,"follow_pagination":True,
             "browser_fallback":True,"fallback_feed_urls":["https://example.org/rss"],
             "deep_document_discovery":True,"_deep_memory_source":SCHOOL_LAW_ROOT,
             "detail_metadata_enrichment":True}
        first=response(SCHOOL_LAW_ROOT,table())
        block=response(SCHOOL_LAW_ROOT+"?trang=2",CHALLENGE)
        for calls,n,leads in (([response(SCHOOL_LAW_ROOT,CHALLENGE)],1,0),([first,block],2,1)):
            with self.subTest(leads=leads), patch("scanner.collectors.make_session"), \
                 patch("scanner.collectors.fetch_response",side_effect=calls) as fetch, \
                 patch("scanner.browser_collector.fetch_rendered_html") as browser, \
                 patch("scanner.collectors.enrich_items_from_detail") as enrich:
                result=scan_source(source,cfg)
                self.assertEqual(fetch.call_count,n)
                browser.assert_not_called()
                enrich.assert_not_called()
                self.assertFalse(result["primary_access_ok"])
                self.assertEqual(result["status"],"Lỗi: ACCESS_RESTRICTED")
                self.assertEqual(result["items"],[])
                self.assertEqual(len(result["document_leads"]),leads)
                if leads:
                    lead=result["document_leads"][0]
                    self.assertTrue(lead["review_lead"])
                    self.assertTrue(lead["require_original_header"])
                    self.assertEqual(lead["doc_number"],"413/2026/NĐ-CP")
                    self.assertNotIn("issue_date",lead)
