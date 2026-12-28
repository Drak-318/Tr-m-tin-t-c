"""Actual 2880 catalogue discrepancy and draft-assignment guard."""
import unittest
from unittest.mock import patch
from scanner.dien_bien import parse_dien_bien_table,verified_collective_to_chair
from scanner.document_header import parse_header,cached_header_bytes,needs_exact_review_refresh
from scanner.collectors import scan_source
from scanner.normalizer import is_draft_feedback_report

URL="https://qppl.dienbien.gov.vn/qlvb/vbpq.nsf/FFAC9D192222B29547258EDB0028DE82/$file/Thang-12.-QD-chap-thuan-dieu-chinh-tai-lieu-giao-duc-dia-phuong_doanhd-25-12-2026_14h08p23_signed_doatnv_25-12-2026-18-29-59(26.12.2026_15h12p49)_signed.pdf"
APPENDIX="https://qppl.dienbien.gov.vn/qlvb/vbpq.nsf/FFAC9D192222B29547258EDB0028DE82/$file/Thang-12.-Phu-luc-kem-theo-QD-dieu-chinh-tai-lieu-GDDP_doanhd-25-12-2026_14h08p58(26.12.2026_15h14p38)_signed.pdf"
MAIN_SHA="2ce9c10e9d2bd7a8732d6e54ce0f979eacb55b10c0575074493941d117d3053c"
APP_SHA="e162e72e27c682eecb53945afd5133488a809edd64d2fc6ef914f7f64276433f"
CAT="https://qppl.dienbien.gov.vn/qlvb/vbpq.nsf/vanbanquypham?openview&count=15"
SUBJECT="Chấp thuận điều chỉnh tài liệu giáo dục địa phương tỉnh Điện Biên từ lớp 1 đến lớp 12"
HTML=f'<table><tr><td><a href="{URL}"><img title="tệp PDF"></a><a href="{APPENDIX}">Phụ lục</a></td><td>2880/QĐ-UBND</td><td>26/12/2026</td><td>UBND tỉnh Điện Biên</td><td>{SUBJECT}</td></tr></table>'
HEADER="""Ký bởi: UBND tỉnh Điện Biên
CHỦ TỊCH ỦY BAN NHÂN
DÂN TỈNH ĐIỆN BIÊN
CỘNG HOÀ XÃ HỘI CHỦ NGHĨA VIỆT NAM
Số:2880 /QĐ-CTUBND
Điện Biên, ngày 26 tháng 12 năm 2026
Độc lập - Tự do - Hạnh phúc
QUYẾT ĐỊNH
Về việc chấp thuận điều chỉnh tài liệu giáo dục địa phương
tỉnh Điện Biên từ lớp 1 đến lớp 12
---------CHỦ TỊCH ỦY BAN NHÂN DÂN TỈNH ĐIỆN BIÊN
Căn cứ Luật Tổ chức chính quyền địa phương số 72/2025/QH15 ngày 16/6/2025"""

class DienBienChairCorrectionTests(unittest.TestCase):
    def test_wrapped_positive_masthead_actual_row_and_negative_conflicts(self):
        item=parse_dien_bien_table(HTML,CAT,{})[0][0]
        header=parse_header(HEADER)
        self.assertEqual((header["doc_number"],header["agency"],header["issue_date"]),("2880/QĐ-CTUBND","Chủ tịch UBND tỉnh Điện Biên","2026-12-26"))
        self.assertTrue(verified_collective_to_chair(item,header,URL,item["doc_number"]))
        for wrong in [{"doc_number":"2881/QĐ-CTUBND"},{"agency":"Chủ tịch UBND tỉnh Hưng Yên"},{"issue_date":"2026-12-25"},
                      {"title":"Chấp thuận điều chỉnh tài liệu giáo dục địa phương tỉnh Điện Biên từ lớp 1 đến lớp 11"},
                      {"header_evidence":False},{"chair_masthead_parser":0}]:
            self.assertFalse(verified_collective_to_chair(item,{**header,**wrong},URL,item["doc_number"]))
        self.assertFalse(verified_collective_to_chair(item,header,APPENDIX,item["doc_number"]))
        self.assertFalse(verified_collective_to_chair(item,header,URL.replace("qppl.dienbien.gov.vn","example.invalid"),item["doc_number"]))
        bad=HEADER.replace("DÂN TỈNH ĐIỆN BIÊN","DÂN TỈNH HƯNG YÊN",1)
        self.assertNotEqual(parse_header(bad).get("agency"),"Chủ tịch UBND tỉnh Điện Biên")

    def test_real_scanner_entry_preserves_catalogue_provenance_and_own_number(self):
        config={"parser":"dien_bien","require_document_attachment":True,"attachment_allowed_domains":["dienbien.gov.vn"],"mode":"html"}
        source={"url":CAT,"name":"Cổng QPPL Điện Biên","group":"Văn bản địa phương"}
        items=parse_dien_bien_table(HTML,CAT,config)[0]
        with patch("scanner.collectors._collect_primary",return_value=(items,1,200)),patch("scanner.collectors._automatic_official_feed_url",return_value=""),patch("scanner.collectors.verify_document_attachment",return_value=(URL,"pdf","")),patch("scanner.collectors.fetch_document_header",return_value=parse_header(HEADER)):
            result=scan_source(source,config)
        self.assertEqual(len(result["items"]),1)
        row=result["items"][0]
        self.assertEqual((row["doc_number"],row["agency"],row["catalogue_number"],row["catalogue_issue_date"],row["date_source"]),("2880/QĐ-CTUBND","Chủ tịch UBND tỉnh Điện Biên","2880/QĐ-UBND","2026-12-26","document_first_page"))
        self.assertEqual(row["attachment_identity_reconciled"],"dien_bien_chair_catalogue_label")

    def test_exact_reviewed_decision_and_reference_annex_cache(self):
        for digest,url in [(MAIN_SHA,URL),(APP_SHA,APPENDIX)]:
            with patch("scanner.document_header.hashlib.sha256") as sha:
                sha.return_value.hexdigest.return_value=digest
                result=cached_header_bytes(b"%PDF-fixture","pdf",False)
            if digest==MAIN_SHA:self.assertEqual(result["doc_number"],"2880/QĐ-CTUBND")
            else:self.assertEqual(result,{"non_instrument":"reviewed_appendix","cited_decision_number":"2880/QĐ-CTUBND"})
            self.assertTrue(needs_exact_review_refresh(url,{"doc_number":"2880/QĐ-UBND"},digest))
            self.assertFalse(needs_exact_review_refresh(url,result,digest))
            self.assertFalse(needs_exact_review_refresh(url,{}, "changed"))

    def test_draft_assignment_not_the_public_draft(self):
        title="V/v giao góp ý Hồ sơ dự thảo Nghị định quy định chi tiết Luật sửa đổi, bổ sung một số điều của Luật Bảo hiểm xã hội"
        self.assertTrue(is_draft_feedback_report(title))
        self.assertTrue(is_draft_feedback_report("Công văn 13841/UBND-VX1 "+title))
        for good in ("Dự thảo Nghị định quy định chi tiết Luật Bảo hiểm xã hội","V/v lấy ý kiến Hồ sơ dự thảo Nghị định","Công văn 123/BNV về việc lấy ý kiến hồ sơ dự thảo"):
            self.assertFalse(is_draft_feedback_report(good))

if __name__=="__main__":
    unittest.main()
