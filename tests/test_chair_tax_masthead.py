import json
import unittest
from pathlib import Path
from unittest.mock import patch
from scanner.document_header import parse_header,needs_header_subject_refresh
from scanner.collectors import parse_html_items
from scanner.review_evidence import verify_review_evidence
from scanner.persistent_memory import RunSeenIndex
from scanner.deduplication import document_identity

LD="https://congbao.lamdong.gov.vn/"
CAT=LD+"?pageid=56212&p_Gazette=5088"
FILE="https://storage-vnportal.vnpt.vn/gov-ldg/7074/File%20v%C4%83n%20b%E1%BA%A3n/6.%20138%202026%20Q%C4%90-UBND.signed.pdf"
CHAIR_HEADER="""Ký bởi: TRUNG TÂM THÔNG TIN VÀ HỘI
NGHỊ TỈNH LÂM ĐỒNG
Email: ttth@lamdong.gov.vn
Ngày ký: 25-12-2026 15:33:31 +07:00
26 CÔNG BÁO LÂM ĐỒNG/Số 169 + 170/Ngày 25/12/2026
CHỦ TỊCH ỦY BAN NHÂN DÂN CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM
TỈNH LÂM ĐỒNG Độc lập - Tự do - Hạnh phúc
Số: 138/2026/QĐ-CTUBND Lâm Đồng, ngày 22 tháng 12 năm 2026
QUYẾT ĐỊNH
Phân cấp thẩm quyền quyết định việc khoán kinh phí sử dụng xe ô tô
phục vụ công tác chung tại các cơ quan, tổ chức, đơn vị
thuộc phạm vi quản lý của tỉnh Lâm Đồng
Căn cứ Luật Tổ chức chính quyền địa phương số 72/2025/QH15;"""
TAX_HEADER="""BỘ TÀI CHÍNH CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM
CỤC THUẾ Độc lập - Tự do - Hạnh phúc
Số: 44/CĐ-CT Hà Nội, ngày 25 tháng 12 năm 2026
CÔNG ĐIỆN
Triển khai chính sách thuế giá trị gia tăng từ ngày 01 tháng 01 năm 2027
CỤC TRƯỞNG CỤC THUẾ điện:
- Đồng chí Trưởng thuế tỉnh, thành phố;
Nghị quyết số 204/2025/QH15 ngày 17/6/2025 của Quốc hội"""

class ChairTaxMastheadTests(unittest.TestCase):
    def test_actual_gazette_chair_masthead_and_printed_date_not_stamp(self):
        result=parse_header(CHAIR_HEADER)
        self.assertEqual(result["doc_number"],"138/2026/QĐ-CTUBND")
        self.assertEqual(result["issue_date"],"2026-12-22")
        self.assertEqual(result["agency"],"Chủ tịch UBND tỉnh Lâm Đồng")
        self.assertEqual(result["doc_type"],"Quyết định")
        self.assertTrue(result["header_evidence"])
        self.assertFalse(needs_header_subject_refresh(result))
        self.assertTrue(needs_header_subject_refresh({"doc_number":result["doc_number"],"doc_type":"Quyết định","header_evidence":True}))
        wrong=CHAIR_HEADER.replace("TỈNH LÂM ĐỒNG Độc lập","TỈNH AN GIANG Độc lập")
        self.assertEqual(parse_header(wrong)["agency"],"Chủ tịch UBND tỉnh An Giang")
        # A later cited authority, a collective masthead or two conflicting
        # chair mastheads cannot supply the own provincial chair.
        for bad in (CHAIR_HEADER.replace("CHỦ TỊCH ỦY BAN NHÂN DÂN","ỦY BAN NHÂN DÂN").replace("QUYẾT ĐỊNH","QUYẾT ĐỊNH\nCHỦ TỊCH UBND TỈNH LÂM ĐỒNG"),
                    CHAIR_HEADER.replace("Số: 138","CHỦ TỊCH UBND TỈNH AN GIANG\nSố: 138")):
            self.assertNotIn("agency",parse_header(bad))

    def test_tax_masthead_actual_44_and_36_screenshot_fields(self):
        for n,day,subject in [("44","25 tháng 12","Triển khai chính sách thuế giá trị gia tăng từ ngày 01 tháng 01 năm 2027"),
                              ("36","23 tháng 11","Về triển khai Nghị quyết số 63/2026/QH16 về chính sách đặc thù xử lý nợ lệ phí môn bài")]:
            text=TAX_HEADER.replace("44/CĐ-CT",n+"/CĐ-CT").replace("25 tháng 12",day).replace("Triển khai chính sách thuế giá trị gia tăng từ ngày 01 tháng 01 năm 2027",subject)
            r=parse_header(text)
            self.assertEqual(r["agency"],"Cục Thuế")
            self.assertEqual(r["doc_number"],n+"/CĐ-CT")
            self.assertEqual(r["title"],subject)
            self.assertEqual(r["issue_date"],"2026-12-25" if n=="44" else "2026-11-23")
            self.assertFalse(needs_header_subject_refresh(r))
            self.assertTrue(needs_header_subject_refresh({"doc_number":r["doc_number"],"agency":"Bộ Tài chính","header_evidence":True}))
        for bad in (TAX_HEADER.replace("CỤC THUẾ Độc lập","CỤC THUẾ TỈNH LÂM ĐỒNG Độc lập"),
                   TAX_HEADER.replace("CỤC THUẾ Độc lập","Độc lập").replace("CÔNG ĐIỆN","CÔNG ĐIỆN\nCỤC THUẾ")):
            self.assertNotEqual(parse_header(bad).get("agency"),"Cục Thuế")

    def test_actual_lamdong_catalogue_admits_chair_but_not_filename_as_proof(self):
        cfg=json.loads((Path(__file__).resolve().parents[1]/"source_config.json").read_text())["sources"][LD]
        title="Quyết định số 138/2026/QĐ-CTUBND Phân cấp thẩm quyền quyết định việc khoán kinh phí sử dụng xe ô tô phục vụ công tác chung tại các cơ quan, tổ chức, đơn vị thuộc phạm vi quản lý của tỉnh Lâm Đồng"
        html=f'<table><tr><td class="t2">22/12/2026</td><td class="t3"><a href="/?pageid=56212&amp;p_Gazette=5088">{title}</a></td><td class="t5"><a href="{FILE}">1</a></td></tr></table>'
        rows,_=parse_html_items(html,LD,cfg)
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]["doc_number"],"138/2026/QĐ-CTUBND")
        self.assertEqual(rows[0]["issue_date"],"22/12/2026")
        self.assertEqual(rows[0]["link"],CAT)
        self.assertEqual(rows[0]["attachment_candidates"][0]["url"],FILE)
        self.assertFalse(rows[0].get("header_evidence"))
        self.assertEqual(parse_html_items(html.replace("Quyết định số","Báo cáo về Quyết định số"),LD,cfg)[0],[])
        row={"link":FILE,"title":title,"doc_number":"138/2026/QĐ-CTUBND","doc_type":"Quyết định",
             "gazette_catalogue":"lamdong","catalogue_issue_date":"2026-12-22","deep_file":True,"provincial_mirror":True}
        h=parse_header(CHAIR_HEADER)
        with patch("scanner.review_evidence.verify_document_attachment",return_value=(FILE,"pdf","")),patch("scanner.review_evidence.fetch_document_header",return_value=h):
            actual=verify_review_evidence(row)
            self.assertEqual(actual["date"],"2026-12-22")
            self.assertEqual(actual["agency"],"Chủ tịch UBND tỉnh Lâm Đồng")
        for wrong in ({**h,"agency":"UBND tỉnh Lâm Đồng"},{**h,"agency":"Chủ tịch UBND tỉnh An Giang"},{**h,"issue_date":"2026-12-25"}):
            with patch("scanner.review_evidence.verify_document_attachment",return_value=(FILE,"pdf","")),patch("scanner.review_evidence.fetch_document_header",return_value=wrong):
                self.assertFalse(verify_review_evidence(row).get("date"))

    def test_specific_confirmed_catalogue_url_alias_not_shared_number_key(self):
        n="138/2026/QĐ-CTUBND"
        old="number:"+n+"|issuer:QĐ-CTUBND|locality:|authority:"
        agency="Công báo điện tử tỉnh Lâm Đồng - Danh mục chính thức"
        rec={"doc_number":n,"agency":agency,"link":CAT,"title":"Quyết định số 138/2026/QĐ-CTUBND Phân cấp thẩm quyền quyết định việc khoán kinh phí sử dụng xe ô tô phục vụ công tác chung tại các cơ quan, tổ chức, đơn vị thuộc phạm vi quản lý của tỉnh Lâm Đồng","sheets_receipt":[n,agency,CAT],"document_date":"2026-12-28"}
        state={"documents":{old:rec},"urls":{CAT:old}}
        own=document_identity(n,"Quyết định","Chủ tịch UBND tỉnh Lâm Đồng",FILE)
        other=document_identity(n,"Quyết định","Chủ tịch UBND tỉnh An Giang","https://example.invalid/other")
        self.assertTrue(RunSeenIndex(state).contains(own,FILE))
        self.assertFalse(RunSeenIndex(state).contains(other,"https://example.invalid/other"))
        self.assertFalse(RunSeenIndex({"documents":{old:{**rec,"sheets_receipt":None}},"urls":{CAT:old}}).contains(own,FILE))
        self.assertFalse(RunSeenIndex({"documents":{old:{**rec,"title":rec["title"].replace("Lâm Đồng","An Giang")}}}).contains(own,FILE))
        self.assertEqual(rec["document_date"],"2026-12-28")
        self.assertEqual(list(state["documents"]),[old])
