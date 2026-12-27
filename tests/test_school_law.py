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
