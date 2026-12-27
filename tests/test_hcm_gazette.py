import unittest
from datetime import date
from bs4 import BeautifulSoup
from scanner.hcm_gazette import (HDND, UBND, BASE, catalogue_rows, next_page,
    document_route, review_lead, parse_gazette_text, verified_header, listing_scope)

REF="97/2026/NQ-HĐND"
PATH="/cong-bao/van-ban/nghi-quyet/so/97-2026-nq-hdnd/ngay/30-10-2026"
ATTR="https://congbao.hochiminhcity.gov.vn"+PATH+"/50442"
FILE="https://congbao.hochiminhcity.gov.vn"+PATH+"/tai-ve/50442"

def page():
    return f'''<a href="{PATH}/noi-dung/50443">Sidebar unrelated</a>
    <table class="table_content"><tr><th>Ngày ban hành</th><th>Trích yếu nội dung</th><th>Ngày hiệu lực</th></tr>
    <tr><td>30-10-2026</td><td><a href="{PATH}/noi-dung/50442"><span>Nghị quyết số {REF}</span> Quy định diện tích nhà ở để đăng ký thường trú</a>
    <div class="doc_nav"><a class="tag" href="{PATH}/50442">Thuộc tính</a><a class="map" href="{PATH}/so-do/50442">Sơ đồ</a>
    <a class="download" href="{PATH}/tai-ve/50442">Tải về</a></div></td><td>10/11/2026</td></tr></table>
    <a href="{HDND}&amp;page=2">&gt;</a><a href="{HDND}&amp;page=88">&gt;&gt;</a>'''

TEXT="""Ký bởi: TRUNG TÂM THÔNG TIN ĐIỆN TỬ
Cơ quan: VĂN PHÒNG ỦY BAN NHÂN DÂN
CÔNG BÁO TP.HCM/Số 426/Ngày 15-12-2026  13
HỘI ðỒNG NHÂN DÂN    CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM
THÀNH PHỐ HỒ CHÍ MINH     ðộc lập - Tự do - Hạnh phúc
Số: 97/2026/NQ-HðND       Thành phố Hồ Chí Minh, ngày 30 tháng 10 năm 2026
NGHỊ QUYẾT
Quy ñịnh diện tích nhà ở tối thiểu ñể ñược ñăng ký thường trú
Căn cứ Luật Tổ chức chính quyền ñịa phương số 72/2025/QH15;
"""

class HCMGazetteTests(unittest.TestCase):
    def test_exact_row_own_date_and_original_file_route(self):
        s=BeautifulSoup(page(),"html.parser")
        cfg={}
        [r]=catalogue_rows(s,HDND,cfg)
        self.assertEqual(cfg["_hcm_unparsed"],0)
        self.assertEqual((r["doc_number"],r["issue_date"],r["agency"],r["link"],r["hcm_gazette_file"]),
                        (REF,"2026-10-30","HĐND Thành phố Hồ Chí Minh",ATTR,FILE))
        self.assertIsNone(r["published_date"])
        self.assertEqual(next_page(s,HDND,date(2026,12,27)),HDND+"&page=2")
        self.assertIsNone(next_page(s,HDND,date(2027,1,1)))
        self.assertIsNone(next_page(s,HDND+"&page=2",date(2026,12,27)))

    def test_cited_file_or_wrong_dates_and_other_cities_not_accepted(self):
        for html in (page().replace("tai-ve/50442","tai-ve/50444"),page().replace("<td>30-10-2026</td>","<td>15-12-2026</td>"),page().replace("Nghị quyết số "+REF,"Nghị quyết số 91/2026/NQ-HĐND")):
            cfg={}
            self.assertEqual(catalogue_rows(BeautifulSoup(html,"html.parser"),HDND,cfg),[])
            self.assertEqual(cfg["_hcm_unparsed"],1)
        self.assertEqual(catalogue_rows(BeautifulSoup(page(),"html.parser"),UBND),[])
        self.assertIsNone(listing_scope(HDND+"&unknown=1"))
        self.assertIsNone(document_route(FILE+"?foo=1"))
        self.assertIsNone(document_route(FILE.replace("congbao.hochiminhcity.gov.vn","other.gov.vn")))

    def test_gazette_publication_date_never_becomes_issuance(self):
        [r]=catalogue_rows(BeautifulSoup(page(),"html.parser"),HDND)
        lead=review_lead(r,date(2026,12,27))
        self.assertTrue(lead["require_original_header"])
        self.assertEqual(lead["link"],FILE)
        self.assertEqual(lead["catalogue_issue_date"],"2026-10-30")
        self.assertIsNone(review_lead(r,date(2027,1,1)))
        proof=parse_gazette_text(TEXT)
        self.assertEqual(proof["doc_number"],REF)
        self.assertEqual(proof["issue_date"],"2026-10-30")
        self.assertIn("đăng ký",proof["title"])
        self.assertTrue(verified_header(lead,proof,FILE))
        for bad in ({**proof,"agency":"HĐND tỉnh An Giang"},{**proof,"doc_number":"91/2026/NQ-HĐND"},{**proof,"issue_date":"2026-12-15"},{**proof,"header_evidence":False}):
            self.assertFalse(verified_header(lead,bad,FILE))
        self.assertFalse(verified_header(lead,proof,FILE.replace("50442","50444")))
        self.assertFalse(verified_header({**lead,"discovery_article_url":ATTR.replace("50442","50444")},proof,FILE))

    def test_printed_chairman_suffix_cannot_inherit_catalogue_ubnd_number(self):
        # Actual QĐ118 file has QĐ-CTUBND, not catalogue QĐ-UBND.
        a=BASE+"quyet-dinh/so/118-2026-qd-ubnd/ngay/15-12-2026/50490"
        p=BASE+"quyet-dinh/so/118-2026-qd-ubnd/ngay/15-12-2026/tai-ve/50490"
        lead={"doc_number":"118/2026/QĐ-UBND","catalogue_issue_date":"2026-12-15","discovery_article_url":a}
        h={"header_evidence":True,"doc_number":"118/2026/QĐ-CTUBND","issue_date":"2026-12-15","doc_type":"Quyết định","agency":"UBND Thành phố Hồ Chí Minh","title":"Quy định thu giá dịch vụ"}
        self.assertFalse(verified_header(lead,h,p))

    def test_read_time_alias_does_not_mutate_old_receipt_or_other_province(self):
        from scanner.persistent_memory import RunSeenIndex
        from scanner.deduplication import document_identity
        row={"doc_number":"120/2026/QĐ-UBND","agency":"LuatVietnam - Văn bản mới","title":"Quyết định 120/2026/QĐ-UBND TP.HCM quy định đường giao thông cho phương tiện chữa cháy","link":"https://luatvietnam.vn/dat-dai/quyet-dinh-120-2026-qd-ubnd-tp-hcm-quy-dinh-duong-giao-thong-cho-phuong-tien-chua-chay-461469-d2.html"}
        state={"documents":{"old":row},"urls":{}}
        hcm=document_identity(row["doc_number"],row["title"],"UBND Thành phố Hồ Chí Minh","https://example.gov.vn/file.pdf")
        other=document_identity(row["doc_number"],row["title"],"UBND tỉnh Lâm Đồng","https://example.gov.vn/file.pdf")
        idx=RunSeenIndex(state)
        self.assertTrue(idx.contains(hcm,""))
        self.assertFalse(idx.contains(other,""))
        self.assertEqual(list(state["documents"]),["old"])
        self.assertEqual(state["documents"]["old"],row)
        wrong={**row,"title":"Quyết định 120/2026/QĐ-UBND tỉnh An Giang có nhắc đến TP.HCM"}
        self.assertFalse(RunSeenIndex({"documents":{"old":wrong}}).contains(hcm,""))

    def test_live_review_rejects_number_date_issuer_mismatch(self):
        from unittest.mock import patch
        from scanner.review_evidence import verify_review_evidence
        [r]=catalogue_rows(BeautifulSoup(page(),"html.parser"),HDND)
        lead=review_lead(r,date(2026,12,27))
        proof=parse_gazette_text(TEXT)
        with patch("scanner.hcm_gazette.fetch_original",return_value=(proof,"")):
            result=verify_review_evidence(lead)
            self.assertEqual(result["date"],"2026-10-30")
            self.assertEqual(result["agency"],"HĐND Thành phố Hồ Chí Minh")
            self.assertEqual(result["attachment_url"],FILE)
        with patch("scanner.hcm_gazette.fetch_original",return_value=({**proof,"agency":"HĐND tỉnh An Giang"},"")):
            self.assertFalse(verify_review_evidence(lead).get("date"))
        with patch("scanner.hcm_gazette.fetch_original",return_value=({},"HCM_GAZETTE_FILE_HTTP_403")):
            res=verify_review_evidence(lead)
            self.assertFalse(res.get("date"))
            self.assertEqual(res["error"],"HCM_GAZETTE_FILE_HTTP_403")
    
    def test_partial_catalogue_failure_keeps_first_page_leads(self):
        from unittest.mock import patch, Mock
        from scanner.collectors import scan_source, SourceFetchError
        first=Mock(url=HDND,text=page(),status_code=200)
        with patch("scanner.collectors.fetch_response",side_effect=[first,SourceFetchError("TIMEOUT","test",url=HDND+"&page=2")]), patch("scanner.hcm_gazette.next_page",return_value=HDND+"&page=2"):
            result=scan_source({"url":HDND,"name":"Công báo TP.HCM","group":"Địa phương"},{"parser":"hcm_gazette"})
        # In the actual Dec 27 deployment the fixture is still in the 60-day window.
        # Test the parser/partial retention independently of execution date.
        self.assertEqual(result["pages"],1)
        self.assertEqual(result["listing_metrics"]["raw_listing_links"],1)
        self.assertFalse(result["primary_access_ok"])
        self.assertIn("TIMEOUT",result["error"])

    def test_combined_gazette_issue_numbers_and_signer_overlay(self):
        # The actual NQ78 and NQ79 PDFs have issue 420+421, with
        # NQ78 sharing a line with the digital-signature issuer overlay.
        [r]=catalogue_rows(BeautifulSoup(page(),"html.parser"),HDND)
        lead=review_lead(r,date(2026,12,27))
        for banner in ("CÔNG BÁO TP.HCM/Số 420+421/Ngày 15-12-2026  33",
                       "BAN NHÂN DÂN THÀNH PHỐ HỒ CHÍ MINH CÔNG BÁO TP.HCM/Số 420+421/Ngày 15-12-2026  33"):
            evidence=parse_gazette_text(TEXT.replace("CÔNG BÁO TP.HCM/Số 426/Ngày 15-12-2026  13",banner))
            self.assertTrue(verified_header(lead,evidence,FILE))
            self.assertEqual(evidence["issue_date"],"2026-10-30")
            self.assertFalse(verified_header(lead,{**evidence,"issue_date":"2026-12-15"},FILE))

    def test_expiring_batch_exact_bounded_and_retains_other_lanes(self):
        from scanner.hcm_gazette import expiring_review_batch
        [r]=catalogue_rows(BeautifulSoup(page(),"html.parser"),HDND)
        base=review_lead(r,date(2026,12,27))
        other={**base,"doc_number":"98/2026/NQ-HĐND",
               "link":FILE.replace("/97-","/98-").replace("50442","50443"),
               "discovery_article_url":ATTR.replace("/97-","/98-").replace("50442","50443"),
               "verification_priority":98}
        mismatch={**base,"discovery_article_url":ATTR.replace("50442","50443")}
        wrong_date={**base,"catalogue_issue_date":"2026-12-15"}
        rows=[base,other,other,mismatch,wrong_date,{**base,"gazette_catalogue":"other"},{**base,"exported_to_sheets":True}]
        self.assertEqual(expiring_review_batch(rows,4,date(2026,12,27)),[other,base])
        self.assertEqual(expiring_review_batch(rows,3,date(2026,12,27)),[other])
        self.assertEqual(expiring_review_batch(rows,0,date(2026,12,27)),[])
        self.assertEqual(expiring_review_batch(rows,4,date(2026,12,29)),[other,base])
        self.assertEqual(expiring_review_batch(rows,4,date(2026,12,30)),[])
        self.assertEqual(expiring_review_batch(rows,4,date(2026,12,20)),[])
