import unittest
from types import SimpleNamespace
from unittest.mock import patch
from bs4 import BeautifulSoup
from scanner.party_fulltext import ROOT, article_key, listing_rows, metadata
from scanner.collectors import parse_html_items, enrich_items_from_detail
from scanner.normalizer import extract_doc_info, classify_and_score

URL="https://dangcongsan.vn/tin-hoat-dong/bo-chinh-tri-ban-hanh-ket-luan-ve-he-thong-vi-tri-viec-lam-va-quan-ly-bien-che.html"
NAV="?menuId=6825579653d58aefae04bfb5&categoryId=3000065"
HEADLINE="Bộ Chính trị ban hành kết luận về hệ thống vị trí việc làm và quản lý biên chế"
LEAD="(ĐCSVN) - Ngày 25/12/2026, đồng chí Trần Cẩm Tú, Ủy viên Bộ Chính trị, Thường trực Ban Bí thư thay mặt Bộ Chính trị ký ban hành Kết luận số 150-KL/TW về kết quả thực hiện Kết luận số 107-KL/TW và phương án giao biên chế của hệ thống chính trị giai đoạn 2027-2031."
# Synthetic substantive paragraphs; this fixture checks structure rather than
# reproducing the published full text.
BODY="".join("<p>"+("Nội dung kiểm thử kỹ thuật về công bố văn bản chính thức và phân biệt với thông tin tổng hợp. "*4)+"</p>" for _ in range(3))
HTML='<article class="article-new"><div class="article-brief"><p>'+LEAD+'</p></div><div class="content-detail"><p>Nội dung Kết luận số 150-KL/TW như sau:</p>'+BODY+'</div></article>'
CONFIG={"parser":"party_fulltext","detail_metadata_enrichment":True,"allowed_final_domains":["dangcongsan.vn"]}

class PartyFullTextTests(unittest.TestCase):
    def test_actual_own_identity_not_cited_conclusion(self):
        doc=metadata(BeautifulSoup(HTML,"html.parser"),URL)
        self.assertEqual((doc["doc_number"],doc["agency"],doc["issue_date"]),("150-KL/TW","Bộ Chính trị","2026-12-25"))
        self.assertEqual(extract_doc_info(doc["title"]),("Kết luận","150-KL/TW"))
        self.assertTrue(classify_and_score(doc["title"],doc["agency"],doc["doc_type"],doc["doc_number"],"Văn Bản Đảng",issue_date=doc["issue_date"])[0])
        self.assertNotIn("attachment_url",doc)
        self.assertEqual(doc["date_source"],"official_party_fulltext")

    def test_brief_marker_role_and_complete_structure_required(self):
        for bad in (HTML.replace("Nội dung Kết luận số 150-KL/TW","Nội dung Kết luận số 107-KL/TW"),
                    HTML.replace("Thường trực Ban Bí thư thay mặt Bộ Chính trị ký ban hành","đề nghị Bộ Chính trị ký ban hành"),
                    HTML.replace(BODY,"<p>Đây là bài tóm tắt.</p>"),
                    HTML.replace("Nội dung Kết luận số 150-KL/TW như sau:","Theo một số nguồn tin:"),
                    HTML.replace("25/12/2026","31/02/2026")):
            self.assertEqual(metadata(BeautifulSoup(bad,"html.parser"),URL),{})
        self.assertEqual(metadata(BeautifulSoup(HTML,"html.parser"),URL.replace("dangcongsan.vn","example.com")),{})

    def test_listing_scope_and_navigation_alias(self):
        listing='<div class="top-hightlight"><div class="title-lg"><a href="'+URL+NAV.replace("&","&amp;")+'">'+HEADLINE+'</a></div></div><section class="section-list"><div class="article-title"><a href="'+URL+'">'+HEADLINE+'</a></div><div class="article-title"><a href="'+URL.replace("bo-chinh-tri-","editorial-")+'">Định hướng tuyên truyền các Kết luận của Bộ Chính trị</a></div></section>'
        self.assertEqual(article_key(URL+NAV),URL)
        for bad in (URL+"?id=1",URL.replace("https:","http:"),URL.replace("/tin-hoat-dong/","/van-ban-cua-dang/")):
            self.assertEqual(article_key(bad),"")
        result,_=parse_html_items(listing,ROOT,CONFIG)
        self.assertEqual([x["link"] for x in result],[URL])
        self.assertIsNone(listing_rows(BeautifulSoup(listing,"html.parser"),ROOT+"x"))

    def test_collector_enriches_only_verified_official_text(self):
        with patch("scanner.collectors.fetch_response",return_value=SimpleNamespace(text=HTML,url=URL,headers={"Content-Type":"text/html"})):
            rows=enrich_items_from_detail(SimpleNamespace(),[{"title":HEADLINE,"link":URL}],ROOT,dict(CONFIG))
        self.assertEqual(rows[0]["doc_number"],"150-KL/TW")
        self.assertEqual(rows[0]["metadata_extracted_from"],"official_party_fulltext")
        with patch("scanner.collectors.fetch_response",return_value=SimpleNamespace(text=HTML.replace(BODY,""),url=URL,headers={"Content-Type":"text/html"})):
            rows=enrich_items_from_detail(SimpleNamespace(),[{"title":HEADLINE,"link":URL}],ROOT,dict(CONFIG))
        self.assertNotIn("doc_number",rows[0])
        self.assertEqual(rows[0]["detail_access_status"],"official_text_unverified")

    def test_mirror_own_conclusion_title_names_issuer_not_posting_portal(self):
        from scanner.normalizer import resolve_document_agency
        title="Kết luận số 150-KL/TW của Bộ Chính trị: Giảm khoảng 10% biên chế"
        self.assertEqual(resolve_document_agency(title,"150-KL/TW","Kết luận","Cổng Thông tin điện tử tỉnh Hà Tĩnh")[0],"Bộ Chính trị")
        self.assertEqual(resolve_document_agency(title.replace("của Bộ Chính trị","của Ban Bí thư"),"150-KL/TW","Kết luận","Nguồn tin")[0],"Ban Bí thư")
        for bad in ("Kết luận số 150-KL/TW về việc thực hiện chỉ đạo của Bộ Chính trị",
                    "Triển khai Kết luận số 150-KL/TW của Bộ Chính trị",
                    "Kết luận số 151-KL/TW của Bộ Chính trị"):
            self.assertNotEqual(resolve_document_agency(bad,"150-KL/TW","Kết luận","Nguồn tin")[0],"Bộ Chính trị")
        self.assertEqual(resolve_document_agency(title,"150-KL/TW","Kết luận","Ban Bí thư",evidence={"structured_number_evidence":True,"structured_agency_evidence":True})[0],"Ban Bí thư")
