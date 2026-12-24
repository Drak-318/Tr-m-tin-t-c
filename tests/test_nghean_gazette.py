import unittest
from types import SimpleNamespace
from unittest.mock import patch
from bs4 import BeautifulSoup
from scanner.collectors import parse_html_items, enrich_items_from_detail, find_next_page
from scanner.deduplication import document_identity
from scanner.normalizer import resolve_document_agency
import json
from pathlib import Path

URL = "https://congbao.nghean.gov.vn/?cattype=group&id=1"
DETAIL = "https://congbao.nghean.gov.vn/86-2026-qd-ubnd-287.html"
CONFIG = json.loads((Path(__file__).resolve().parents[1] / "source_config.json").read_text(encoding="utf-8"))["sources"][URL]
LIST = """<table class="group-doc-table"><tr><td class="col-code"><a href="/86-2026-qd-ubnd-287.html" class="doc-code-link">86/2026/QĐ-UBND</a></td><td class="col-date">01/12/2026</td><td class="col-org">Ủy ban nhân dân tỉnh</td><td class="col-abstract"><a href="/86-2026-qd-ubnd-287.html" class="doc-abstract-link">Ban hành Quy định phân cấp, phân công, phân giao trách nhiệm một số nội dung công tác quản lý nhà nước trong lĩnh vực xây dựng trên địa bàn tỉnh Nghệ An</a></td></tr></table>"""
HTML = """<table class="congbao-meta-table"><tr><td class="meta-label">Số, ký hiệu:</td><td class="meta-value"><strong class="meta-code">86/2026/QĐ-UBND</strong></td></tr><tr><td class="meta-label">Cơ quan ban hành:</td><td class="meta-value">Ủy ban nhân dân tỉnh</td></tr><tr><td class="meta-label">Ngày ban hành:</td><td class="meta-value">01/12/2026</td></tr></table><a href="/download/?doc_id=287&amp;file_index=0">QD-86-2026-UBND.doc</a>"""


class NgheAnGazetteTests(unittest.TestCase):
    def listing(self):
        return parse_html_items(LIST,URL,CONFIG)[0][0]

    def test_exact_catalogue_metadata_and_province_identity(self):
        row=self.listing()
        self.assertEqual(row["link"],DETAIL)
        self.assertEqual(row["doc_number"],"86/2026/QĐ-UBND")
        self.assertEqual(row["issue_date"],"01/12/2026")
        self.assertEqual(row["agency"],"UBND tỉnh Nghệ An")
        self.assertIsNone(row["published_date"])
        self.assertTrue(row["structured_agency_evidence"])
        self.assertEqual(resolve_document_agency(row["title"],row["doc_number"],row["doc_type"],row["agency"],"Công báo",row)[0],"UBND tỉnh Nghệ An")
        self.assertNotEqual(document_identity(row["doc_number"],row["title"],row["agency"],DETAIL),
                            document_identity(row["doc_number"],row["title"],"UBND tỉnh Lâm Đồng","https://example.gov.vn/doc"))
        self.assertFalse(row.get("header_evidence"))

    def test_actual_label_and_original_not_claimed_verified(self):
        with patch("scanner.collectors.fetch_response",return_value=SimpleNamespace(text=HTML,url=DETAIL,headers={})):
            row=enrich_items_from_detail(SimpleNamespace(),[self.listing()],URL,CONFIG)[0]
        self.assertEqual(row["metadata_extracted_from"],"detail_attributes")
        self.assertEqual(row["issue_date"],"2026-12-01")
        self.assertEqual(row["agency"],"UBND tỉnh Nghệ An")
        self.assertFalse(row.get("pdf_url"))
        self.assertFalse(row.get("header_evidence"))

    def test_conflicting_detail_identity_or_date_keeps_listing_for_review(self):
        for text in (HTML.replace("86/2026/QĐ-UBND","85/2026/QĐ-UBND"),HTML.replace("01/12/2026","02/12/2026")):
            with patch("scanner.collectors.fetch_response",return_value=SimpleNamespace(text=text,url=DETAIL,headers={})):
                row=enrich_items_from_detail(SimpleNamespace(),[self.listing()],URL,CONFIG)[0]
            self.assertTrue(row["detail_identity_conflict"])
            self.assertEqual(row["doc_number"],"86/2026/QĐ-UBND")
            self.assertEqual(row["issue_date"],"01/12/2026")

    def test_no_cross_host_or_other_group_pagination(self):
        soup=BeautifulSoup('<a href="https://elsewhere.gov.vn/?cattype=group&id=1&page=2">2</a><a href="?cattype=group&id=3&page=2">2</a><a href="?cattype=group&id=1&page=3">3</a><a href="?cattype=group&id=1&page=2">2</a>',"html.parser")
        self.assertEqual(find_next_page(soup,URL,CONFIG),URL+"&page=2")
        self.assertEqual(parse_html_items(LIST.replace('href="/86','href="https://elsewhere.gov.vn/86'),URL,CONFIG)[0],[])
        self.assertEqual(parse_html_items(LIST,"https://elsewhere.gov.vn/",CONFIG)[0],[])
