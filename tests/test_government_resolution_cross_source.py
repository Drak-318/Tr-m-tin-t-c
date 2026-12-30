"""Actual cross-source resolution metadata and one-off local land decision."""
import unittest
from unittest.mock import Mock,patch
from datetime import date
from scanner.normalizer import (government_resolution_detail_key,government_resolution_catalogue_status,
    resolve_document_agency,classify_for_delivery,is_personal_or_one_off_document)
from scanner.review_evidence import verify_review_evidence
from scanner.persistent_memory import RunSeenIndex
from scanner.deduplication import document_identity
from scanner.fast_lane import prepare_fast_document

PAGE="https://chinhphu.vn/?pageid=27160&docid=220882"
ALIAS="https://vanban.chinhphu.vn/?classid=509&docid=220882&pageid=27160"
REF="51/2026/NQ-CP"
TITLE="Về chính sách đặc thù trong thực hiện pháp luật quản lý thuế để tháo gỡ khó khăn cho người nộp thuế"
DAY="2026-12-25"
KIND="Nghị quyết"
LOCAL="UBND Đà Nẵng"
OLD_URL="https://luatvietnam.vn/thue/nghi-quyet-51-2026-nq-cp-ve-chinh-sach-dac-thu-quan-ly-thue-462260-d1.html"
OLD_TITLE=f"Nghị quyết {REF} của Chính phủ về chính sách đặc thù trong thực hiện pháp luật quản lý thuế để tháo gỡ khó khăn cho người nộp thuế"
HTML=f"""<table><tr><td>Số ký hiệu</td><td>{REF}</td></tr>
<tr><td>Ngày ban hành</td><td>25-12-2026</td></tr>
<tr><td>Ngày có hiệu lực</td><td>25-12-2026</td></tr>
<tr><td>Loại văn bản</td><td>Nghị quyết</td></tr>
<tr><td>Cơ quan ban hành</td><td>Chính phủ</td></tr>
<tr><td>Trích yếu</td><td>{TITLE}</td></tr></table>"""

def candidate(**fields):
    return {"title":TITLE,"doc_number":REF,"doc_type":KIND,"agency":LOCAL,"link":PAGE,
            "published_date":DAY,**fields}

def proof(html=HTML,final=ALIAS):
    with patch("scanner.review_evidence.make_session",return_value=Mock()),patch(
        "scanner.review_evidence.fetch_response",return_value=Mock(url=final,text=html)):
        return verify_review_evidence(candidate(),check_attachments=False)

class GovernmentResolutionCrossSource(unittest.TestCase):
    def test_local_label_posting_date_cannot_export_duplicate(self):
        row=candidate()
        self.assertEqual(government_resolution_catalogue_status(TITLE,REF,KIND,row),"pending")
        self.assertEqual(classify_for_delivery(TITLE,LOCAL,KIND,REF,"Địa phương",DAY,evidence=row),(False,95))
        # A previously verified publication date is not own labelled issuance proof.
        self.assertEqual(classify_for_delivery(TITLE,LOCAL,KIND,REF,"Văn Bản TW",DAY,issue_date=DAY,evidence=row),(False,95))
        self.assertIsNone(prepare_fast_document({"name":LOCAL,"group":"Địa phương"},row,{},today=date(2026,12,28)))

    def test_subject_only_direct_government_circular_needs_own_number(self):
        title="Sửa đổi, bổ sung một số điều của Thông tư số 52/2024/TT-BYT ngày 31 tháng 12 năm 2024 về chất lượng nước sạch 28/12/2026"
        page="https://vanban.chinhphu.vn/?pageid=27160&docid=220921"
        row={"title":title,"doc_type":"Thông tư","link":page,"published_date":"2026-12-28","doc_number":""}
        for number in ("","52/2024/TT-BYT","Đang cập nhật","67/2026/NQ-CP"):
            self.assertEqual(government_resolution_catalogue_status(title,number,"Thông tư",row),"pending")
            self.assertEqual(classify_for_delivery(title,"Cổng Thông tin điện tử Chính phủ","Thông tư",number,"Văn Bản TW","2026-12-28",evidence=row),(False,95))
        structured={**row,"doc_number":"67/2026/TT-BYT","structured_number_evidence":True,"issue_date":"2026-12-28"}
        self.assertEqual(government_resolution_catalogue_status(title,"67/2026/TT-BYT","Thông tư",structured),"")
        self.assertEqual(government_resolution_catalogue_status(title,"","Thông tư",{**row,"link":"https://moh.gov.vn/doc"}),"")
        self.assertEqual(government_resolution_catalogue_status("Dự thảo "+title,"","Thông tư",row),"")
        self.assertEqual(government_resolution_catalogue_status("Sửa đổi Nghị định số 27/2026/NĐ-CP","27/2026/NĐ-CP","Nghị định",row),"pending")
        # A bare own number still lacks the subject needed for relevance.
        self.assertEqual(government_resolution_catalogue_status("Nghị định số 458/2026/NĐ-CP","458/2026/NĐ-CP","Nghị định",row),"pending")

    def test_same_expected_number_retains_labelled_fields_and_matches_old_receipt(self):
        result=proof()
        self.assertEqual(result["date"],DAY)
        self.assertEqual(result["basis"],"issue_date_detail")
        self.assertEqual(result["agency"],"Chính phủ")
        self.assertEqual(result["doc_number"],REF)
        for flag in ("structured_number_evidence","structured_issue_date_evidence","structured_agency_evidence","government_catalogue_detail_evidence"):
            self.assertIs(result[flag],True)
        row={**candidate(),**result,"verified_date":DAY}
        self.assertEqual(government_resolution_catalogue_status(TITLE,REF,KIND,row),"verified")
        agency,_=resolve_document_agency(TITLE,REF,KIND,row["agency"],LOCAL,row)
        self.assertEqual(agency,"Chính phủ")
        old_key=document_identity(REF,OLD_TITLE,"Chính phủ",OLD_URL,"2026")
        old={"doc_number":REF,"agency":"Chính phủ","title":OLD_TITLE,"link":OLD_URL,
             "doc_type":KIND,"sheets_receipt":[REF,"Chính phủ",OLD_URL],"document_date":DAY}
        state={"documents":{old_key:old},"urls":{OLD_URL:old_key}}
        new_key=document_identity(REF,TITLE,agency,PAGE,"2026")
        self.assertTrue(RunSeenIndex(state).contains(new_key,PAGE))
        self.assertEqual(list(state["documents"]),[old_key])
        self.assertEqual(old["link"],OLD_URL)

    def test_wrong_issuer_date_number_or_redirect_cannot_verify(self):
        for html,final in [(HTML.replace("Chính phủ</td>","UBND Đà Nẵng</td>"),ALIAS),
                           (HTML.replace("Ngày ban hành","Ngày cập nhật"),ALIAS),
                           (HTML.replace("25-12-2026","25-12-2025"),ALIAS),
                           (HTML.replace(REF,"52/2026/NQ-CP"),ALIAS),
                           (HTML,ALIAS.replace("220882","220883"))]:
            with self.subTest(html=html,final=final):
                self.assertFalse(proof(html,final).get("date"))
        for url in [PAGE+"&docid=220883",PAGE+"&other=1",PAGE.replace("https:","http:"),
                    PAGE.replace("chinhphu.vn","user@chinhphu.vn"),PAGE.replace("chinhphu.vn","other.example"),
                    PAGE.replace("pageid=27160","pageid=41852")]:
            self.assertFalse(government_resolution_detail_key(url))
        self.assertEqual(government_resolution_detail_key(ALIAS),"220882")

    def test_structured_listing_without_locality_label_and_header_scope(self):
        row=candidate(structured_number_evidence=True,structured_issue_date_evidence=True,
                      issue_date=DAY,government_catalogue_origin=True)
        self.assertEqual(government_resolution_catalogue_status(TITLE,REF,KIND,row),"verified")
        self.assertEqual(resolve_document_agency(TITLE,REF,KIND,LOCAL,LOCAL,row)[0],"Chính phủ")
        for bad in ({"structured_agency_evidence":True},{"government_catalogue_origin":False},{"detail_identity_conflict":True},
                    {"doc_number":"52/2026/NQ-CP"},{"issue_date":"2025-12-25"}):
            self.assertEqual(government_resolution_catalogue_status(TITLE,REF,KIND,{**row,**bad}),"pending")
        # Local collective series now has its own strict issuer gate. A
        # central row with a mismatching local own number must be held too.
        self.assertEqual(government_resolution_catalogue_status(TITLE,"51/2026/NQ-HĐND",KIND,row),"pending")
        self.assertEqual(government_resolution_catalogue_status(TITLE,"51/2026/NQ-UBTVQH15",KIND,row),"")
        self.assertEqual(government_resolution_catalogue_status(TITLE,REF,KIND,{**row,"government_catalogue_origin":False,"agency":"Chính phủ","structured_agency_evidence":True}),"pending")
        header=candidate(date_source="document_first_page",attachment_url="https://datafiles.chinhphu.vn/example.pdf",
                         agency="Chính phủ",issue_date=DAY)
        self.assertEqual(government_resolution_catalogue_status(TITLE,REF,KIND,header),"verified")
        self.assertEqual(government_resolution_catalogue_status(TITLE,REF,KIND,{**header,"agency":LOCAL}),"pending")

    def test_government_origin_is_not_inferred_from_foreign_listing(self):
        from scanner.collectors import parse_html_items
        config={"item_selector":"table tr","title_selector":"td:nth-child(3) a",
                "link_selector":"td:nth-child(3) a","document_number_selector":"td:nth-child(1)",
                "issue_date_selector":"td:nth-child(2)"}
        listing=f'<table><tr><td>{REF}</td><td>25/12/2026</td><td><a href="{PAGE}">{TITLE}</a></td></tr></table>'
        for page,expected in [("https://chinhphu.vn/he-thong-van-ban","verified"),
                              ("https://danang.gov.vn/vi/trang-chu","pending")]:
            rows,_=parse_html_items(listing,page,config)
            self.assertEqual(len(rows),1)
            self.assertEqual(government_resolution_catalogue_status(TITLE,REF,KIND,rows[0]),expected)

    def test_named_company_land_extension_not_general_policy(self):
        t="Quyết định 6071/QĐ-UBND Gia hạn tiến độ sử dụng đất cho Công ty Cổ phần Đầu tư phát triển đô thị Ân Phú do không đưa đất vào sử dụng trong thời hạn 12 tháng liên tục kể từ khi nhận bàn giao đất trên thực địa"
        self.assertTrue(is_personal_or_one_off_document(t,"Quyết định","6071/QĐ-UBND"))
        for general in ("Quyết định 6071/QĐ-UBND Quy định về gia hạn tiến độ sử dụng đất cho doanh nghiệp",
                        "Quyết định 6071/QĐ-UBND Gia hạn tiến độ sử dụng đất cho công ty theo quy định pháp luật",
                        "Quyết định 6071/QĐ-UBND Hướng dẫn thủ tục gia hạn tiến độ sử dụng đất"):
            self.assertFalse(is_personal_or_one_off_document(general,"Quyết định","6071/QĐ-UBND"))
        self.assertFalse(is_personal_or_one_off_document(t,"Công văn","6071/UBND-VX"))
