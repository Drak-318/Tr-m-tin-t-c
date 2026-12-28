import hashlib
import unittest
from unittest.mock import Mock,patch
from bs4 import BeautifulSoup
from scanner.daklak_detail import detail_key,primary_candidate,verified_primary
from scanner.deep_document_discovery import discover_candidates,inspect_candidates
from scanner.collectors import enrich_items_from_detail
from scanner.review_evidence import verify_review_evidence
from scanner.subject_dedup import proven_detail_parent_matches
from scanner.normalizer import is_personal_or_one_off_document
from scanner.document_header import cached_header_bytes,needs_exact_review_refresh,non_instrument_kind

PAGE="https://vpubnd.daklak.gov.vn/Documents/Detail/13129"
ALIAS=PAGE+"?alias=quyet-dinh-ban-hanh-huong-dan-dinh-duong-doi-voi-bua-an-hoc-duong-nham-nang-cao-chat-luong-hoat-dong-dinh-duong-hoc-duong-va-phat-trien-the-chat-trong-cac-co-so-giao-duc-tren-dia-ban-tinh-dak-lak"
FILE="https://vpubnd.daklak.gov.vn/CMS/Content/VanBan/2026/12.2026/4119_QĐ_UBND.pdf"
ANNEX=FILE.replace(".pdf","_hdan.pdf")
N="4119/QĐ-UBND"
DAY="2026-12-28"
SUBJECT="Ban hành Hướng dẫn dinh dưỡng đối với bữa ăn học đường nhằm nâng cao chất lượng hoạt động dinh dưỡng học đường và phát triển thể chất trong các cơ sở giáo dục trên địa bàn tỉnh Đắk Lắk"
HTML=f"""<div class="ContentDocument"><table class="table table-bordered"><tbody>
<tr><td class="document-tb-width"><strong>Số / ký hiệu</strong></td><td>{N}</td></tr>
<tr class="ShowPC"><td>Trích yếu</td><td>Quyết định {SUBJECT}</td></tr>
<tr class="ShowMobile"><td colspan="2">Trích yếu: Quyết định {SUBJECT}</td></tr>
<tr><td>Ngày ban hành</td><td>28/12/2026</td></tr>
<tr><td>Ngày hiệu lực</td><td>28/12/2026</td></tr>
<tr><td>Loại văn bản</td><td>Quyết định</td></tr>
<tr><td>Cơ quan ban hành</td><td>Văn bản của tỉnh</td></tr>
<tr><td>File đính kèm:</td><td><div><a href="{FILE}">Tải File</a></div><ul><li><a href="{ANNEX}">hướng dẫn</a></li></ul></td></tr>
</tbody></table></div>"""
HEADER={"doc_number":N,"doc_type":"Quyết định","issue_date":DAY,"agency":"ỦY BAN NHÂN DÂN TỈNH ĐẮK LẮK",
        "header_evidence":True,"title":SUBJECT+" CHỦ TỊCH ỦY BAN NHÂN DÂN TỈNH ĐẮK LẮK"}
CHILD={**HEADER,"link":FILE,"source_url":FILE,"attachment_url":FILE,"attachment_kind":"pdf",
       "discovery_article_url":ALIAS,"date_source":"document_first_page","date_basis":"issue_date","document_date":DAY}
PARENT={"link":PAGE,"source_url":PAGE,"doc_type":"Quyết định","doc_number":"",
        "agency":"Văn phòng UBND tỉnh Đắk Lắk - 4","title":"Quyết định "+SUBJECT,
        "date_basis":"issue_date","document_date":DAY}

class DaklakOwnDetailTests(unittest.TestCase):
    def soup(self,html=HTML):
        return BeautifulSoup(html,"html.parser")

    def test_exact_primary_is_numbered_and_annex_preserved(self):
        lead=primary_candidate(self.soup(),ALIAS)
        self.assertEqual((lead["url"],lead["number"],lead["catalogue_issue_date"]),(FILE,N,DAY))
        self.assertNotIn("agency",lead)
        candidates=discover_candidates(self.soup(),PAGE,["vpubnd.daklak.gov.vn"],limit=12,literal_files=True)
        self.assertEqual([(c["url"],c["number"]) for c in candidates],[(FILE,N),(ANNEX,"")])
        self.assertTrue(verified_primary(lead,HEADER,FILE,"pdf"))

    def test_conflicting_label_attachment_and_host_do_not_prove_identity(self):
        for bad in (HTML.replace(N,"4120/QĐ-UBND"),HTML.replace("Ngày ban hành","Ngày cập nhật"),
                    HTML.replace("Văn bản của tỉnh","UBND tỉnh"),HTML.replace("Tải File","hướng dẫn"),
                    HTML.replace(FILE,ANNEX),HTML.replace("Quyết định Ban hành","Kế hoạch Ban hành")):
            self.assertIsNone(primary_candidate(self.soup(bad),PAGE))
        for url in (PAGE+"?id=1",ALIAS+"&alias=x",PAGE+"?alias=../other",PAGE.replace("https:","http:"),
                    PAGE.replace("vpubnd.daklak.gov.vn","user@vpubnd.daklak.gov.vn"),PAGE+"#a"):
            self.assertFalse(detail_key(url))
        self.assertEqual(detail_key(ALIAS),PAGE)
        lead=primary_candidate(self.soup(),PAGE)
        for bad in ({"doc_number":"4118/QĐ-UBND"},{"issue_date":"2026-12-27"},
                    {"agency":"UBND tỉnh Lâm Đồng"},{"header_evidence":False},{"doc_type":"Kế hoạch"}):
            self.assertFalse(verified_primary(lead,{**HEADER,**bad},FILE,"pdf"))
        self.assertFalse(verified_primary(lead,HEADER,ANNEX,"pdf"))

    def test_actual_alias_and_masthead_duplicate_requires_unique_verified_child(self):
        self.assertEqual(proven_detail_parent_matches([PARENT],[CHILD]),{0:{"matched_url":FILE,"matched_number":N,"status":"verified_detail_wrapper"}})
        for changed in ({"discovery_article_url":ALIAS.replace("13129","13130")},
                        {"discovery_article_url":ALIAS+"&extra=1"},{"agency":"UBND tỉnh Lâm Đồng"},
                        {"date_source":"issue_date_detail"},{"document_date":"2026-12-27"},
                        {"link":PAGE},{"attachment_url":FILE+"?x=1"}):
            self.assertEqual(proven_detail_parent_matches([PARENT],[{**CHILD,**changed}]),{})
        another={**CHILD,"doc_number":"4120/QĐ-UBND","link":FILE.replace("4119","4120"),"attachment_url":FILE.replace("4119","4120")}
        self.assertEqual(proven_detail_parent_matches([PARENT],[CHILD,another]),{})
        self.assertEqual(proven_detail_parent_matches([{**PARENT,"doc_number":"4120/QĐ-UBND"}],[CHILD]),{})

    def test_existing_bounded_review_lane_retains_exact_labelled_evidence(self):
        config={"detail_metadata_enrichment":True,"max_detail_enrichment":1}
        with patch("scanner.collectors.fetch_response",return_value=Mock(url=PAGE,text=HTML,headers={"Content-Type":"text/html"})):
            rows=enrich_items_from_detail(Mock(),[{"title":PARENT["title"],"link":PAGE,"published_date":DAY}],PAGE,config)
        self.assertTrue(rows[0]["_deep_parent"])
        pending=config["_deep_review"]
        self.assertEqual(len(pending),2)
        lead=next(p for p in pending if p["url"]==FILE)
        self.assertTrue(lead["daklak_catalogue"])
        self.assertEqual(lead["catalogue_issue_date"],DAY)
        self.assertEqual(lead["doc_number"],N)
        self.assertEqual(lead["error"],"DEEP_BATCH_DEFERRED")

    def test_header_mismatch_remains_pending_and_cannot_pass_review(self):
        lead=primary_candidate(self.soup(),PAGE)
        wrong={**HEADER,"issue_date":"2026-12-27"}
        with patch("scanner.deep_document_discovery.verify_document_attachment",return_value=(FILE,"pdf","")),patch("scanner.deep_document_discovery.fetch_document_header",return_value=wrong):
            rows,pending,_=inspect_candidates(Mock(),[lead],PAGE,["vpubnd.daklak.gov.vn"],{},lambda:False)
        self.assertEqual(rows,[])
        self.assertEqual(pending[0]["error"],"DAKLAK_OWN_HEADER_MISMATCH")
        review={"link":FILE,"doc_number":N,"title":PARENT["title"],"deep_file":True,"require_original_header":True,
                "daklak_catalogue":True,"catalogue_issue_date":DAY,"discovery_article_url":PAGE}
        with patch("scanner.review_evidence.verify_document_attachment",return_value=(FILE,"pdf","")),patch("scanner.review_evidence.fetch_document_header",return_value=wrong):
            self.assertFalse(verify_review_evidence(review).get("date"))
        with patch("scanner.review_evidence.verify_document_attachment",return_value=(FILE,"pdf","")),patch("scanner.review_evidence.fetch_document_header",return_value=HEADER):
            self.assertEqual(verify_review_evidence(review)["date"],DAY)

    def test_audited_annex_hash_not_a_second_document(self):
        digest="79c2b80f1e28ae27a6b5990d3cab892e5fc035a340942f6b516d2c7983e0bc99"
        self.assertTrue(needs_exact_review_refresh(ANNEX,{},digest))
        self.assertFalse(needs_exact_review_refresh(ANNEX,{}, "0"*64))
        self.assertFalse(needs_exact_review_refresh(FILE,{},digest))
        with patch("scanner.document_header.hashlib.sha256",return_value=Mock(hexdigest=Mock(return_value=digest))):
            result=cached_header_bytes(b"fixture","pdf",False)
        self.assertEqual(non_instrument_kind(result),"reviewed_appendix")
        self.assertEqual(result["cited_decision_number"],N)

    def test_case_specific_danang_news_vs_general_policy(self):
        title="Gia hạn 14 tháng tiến độ sử dụng đất đối với Công ty Cổ phần Đầu tư phát triển đô thị Ân Phú"
        self.assertTrue(is_personal_or_one_off_document(title,"Quyết định","6071/QĐ-UBND"))
        for policy in ("Gia hạn 14 tháng tiến độ sử dụng đất đối với công ty cổ phần hoạt động trong lĩnh vực xây dựng",
                       "Quy định việc gia hạn 14 tháng tiến độ sử dụng đất đối với Công ty Cổ phần Đầu tư phát triển đô thị Ân Phú",
                       "Gia hạn 14 tháng tiến độ sử dụng đất đối với Công ty Cổ phần có trụ sở tại Việt Nam"):
            self.assertFalse(is_personal_or_one_off_document(policy,"Quyết định","6071/QĐ-UBND"))
        self.assertFalse(is_personal_or_one_off_document(title,"Công văn","6071/UBND-VX"))
