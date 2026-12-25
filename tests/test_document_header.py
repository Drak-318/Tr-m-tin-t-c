import unittest
from unittest.mock import patch
from bs4 import BeautifulSoup
from scanner.document_header import parse_header, extract_header_bytes
from scanner.collectors import linked_document_references

class DocumentHeaderTests(unittest.TestCase):
    def test_generic_land_notice_operational_recipient_not_just_title(self):
        header="""ỦY BAN NHÂN DÂN CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM
TỈNH ĐỒNG THÁP Độc lập - Tự do - Hạnh phúc
Số: 444 /TB-UBND Đồng Tháp, ngày 24 tháng 12 năm 2026
THÔNG BÁO
Về việc thu hồi đất do vi phạm pháp luật về đất đai
Kính gửi: Công ty Cổ phần Đầu tư Vạn Thành Công
Căn cứ Luật Đất đai ngày 18 tháng 01 năm 2024;
1. Thu hồi đất: của Công ty Cổ phần Đầu tư Vạn Thành Công"""
        row=parse_header(header)
        self.assertEqual(row.get("doc_number"),"444/TB-UBND")
        self.assertIs(row.get("land_case_specific"),True)
        self.assertNotIn("land_case_specific",parse_header(header.replace("1. Thu hồi đất: của","1. Thông tin về")))
        from scanner.normalizer import classify_for_delivery, land_case_review_lead
        args=(row["title"],row["agency"],row["doc_type"],row["doc_number"],"Địa phương")
        with patch("scanner.normalizer.is_too_old",return_value=False):
            self.assertEqual(classify_for_delivery(*args,evidence=row),(False,98))
            self.assertEqual(classify_for_delivery(*args,evidence={}),(False,95))
        item={**row,"link":"https://www.dongthap.gov.vn/web/cong-thong-tin-dtp/chi-tiet?id=13179532"}
        self.assertEqual(land_case_review_lead(item,{}),{})
        item.pop("land_case_specific")
        lead=land_case_review_lead(item,{"group":"Địa phương"})
        self.assertTrue(lead["require_original_header"])
        self.assertTrue(lead["require_land_case_header"])
        self.assertEqual(lead["link"],item["link"])
        from scanner.normalizer import requires_land_case_header
        self.assertFalse(requires_land_case_header("Thông báo quy định trình tự thu hồi đất do vi phạm pháp luật về đất đai","Thông báo","444/TB-UBND"))

    def test_interleaved_provincial_header_does_not_pollute_issuer(self):
        header="""ỦY BAN NHÂN DÂN CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM
TỈNH ĐIỆN BIÊN Độc lập - Tự do - Hạnh phúc
Số: 2807/QĐ-UBND
Điện Biên, ngày 18 tháng 12 năm 2026
QUYẾT ĐỊNH
Giao tài sản công
Căn cứ Luật số 15/2017/QH14"""
        row=parse_header(header)
        self.assertEqual(row["agency"],"ỦY BAN NHÂN DÂN TỈNH ĐIỆN BIÊN")
        self.assertEqual(row["doc_number"],"2807/QĐ-UBND")
        self.assertEqual(row["issue_date"],"2026-12-18")

    def test_public_254_dispatch_masthead_and_ascii_serial(self):
        # First-page PDF text from the publicly linked original (4 pages).
        header="""Cơ quan phát hành: VĂN PHÒNG CHÍNH PHỦ
BAN CHỈ ĐẠO RÀ SOÁT, HOÀN CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM
THIỆN HỆ THÓNG VỊ TRÍ VIỆC LÀM Độc lập Tự do Hạnh phúc
GẮN VỚI XÂY DỰNG ĐỘI NGŨ CÁN
BỘ VÀ QUẢN LÝ BIÊN CHẾ THUỘC
PHẠM VI QUẢN LÝ CỦA CHÍNH PHỦ Hà Nội, ngày 19 tháng 12 năm 2026
SO:254 /BCDCP
V/v hoàn thiện hệ thống vị trí việc làm gắn với
xây dựng đội ngũ cán bộ và quản lý biên chế
Kính gửi:"""
        row=parse_header(header)
        self.assertEqual(row["doc_number"],"254/BCĐCP")
        self.assertEqual(row["issue_date"],"2026-12-19")
        self.assertEqual(row["doc_type"],"Công văn")
        self.assertEqual(row["agency"],"Ban Chỉ đạo rà soát, hoàn thiện hệ thống vị trí việc làm gắn với xây dựng đội ngũ cán bộ và quản lý biên chế thuộc phạm vi quản lý của Chính phủ")
        self.assertNotIn("VĂN PHÒNG CHÍNH PHỦ",row["agency"])
        other=parse_header(header.replace("RÀ SOÁT, HOÀN","CHUYÊN ĐỀ"))
        self.assertNotIn("agency",other)
        from scanner.normalizer import classify_for_delivery
        with patch("scanner.normalizer.is_too_old", return_value=False):
            self.assertTrue(classify_for_delivery(row["title"],row["agency"],row["doc_type"],row["doc_number"],"Văn Bản TW",issue_date=row["issue_date"],evidence={**row,"date_source":"document_first_page","attachment_url":"https://cdn.thuvienphapluat.vn/document.pdf"})[0])

    def test_department_under_explicit_provincial_masthead(self):
        # Public 10955/SYT-NVY, 24/12 from Lâm Đồng Sở Y tế.
        header="""UBND TỈNH LÂM ĐỒNG CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM
SỞ Y TẾ Độc lập - Tự do - Hạnh phúc
Số: 10955 /SYT-NVY Lâm Đồng, ngày 24 tháng 12 năm 2026
V/v thống nhất tổ chức khám
bệnh, chữa bệnh nhân đạo tại xã
Bảo Lâm 5, tỉnh Lâm Đồng
Kính gửi:"""
        row=parse_header(header)
        self.assertEqual(row["agency"],"SỞ Y TẾ TỈNH LÂM ĐỒNG")
        self.assertEqual(row["doc_number"],"10955/SYT-NVY")
        self.assertEqual(row["issue_date"],"2026-12-24")
        self.assertEqual(parse_header(header.replace("UBND TỈNH LÂM ĐỒNG ",""))["agency"],"SỞ Y TẾ")

    def test_ocr_missing_accent_does_not_pollute_agency(self):
        header="""SỞ Y TẾ TỈNHLÂM ĐÔNG CỘNG HÒA XÃ HOI CHỦ NGHĨA VIỆT NAM
Độc lập - Tự do - Hạnh phúc
Số: 966/TB-TTYT
Lâm Đồng, ngày 24 tháng 12 năm 2026
THÔNG BÁO
Danh sách thành viên khám bệnh- chữa bệnh nhân đạo"""
        row=parse_header(header)
        self.assertEqual(row["agency"],"SỞ Y TẾ TỈNHLÂM ĐÔNG")
        self.assertNotIn("CỘNG",row["agency"])

    def test_ministry_circular_uses_header_not_citation(self):
        text="""BỘ Y TẾ
CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM
Độc lập - Tự do - Hạnh phúc
Số: 59 /2026/TT-BYT
Hà Nội, ngày 30 tháng 11 năm 2026
THÔNG TƯ
Quy định về chế độ báo cáo và mẫu biểu báo cáo về an toàn thực phẩm
thuộc phạm vi quản lý của ngành y tế
Căn cứ Luật số 55/2010/QH12;
Điều 1."""
        r=parse_header(text)
        self.assertEqual(r["doc_number"],"59/2026/TT-BYT")
        self.assertEqual(r["issue_date"],"2026-11-30")
        self.assertEqual(r["agency"],"Bộ Y tế")
        self.assertEqual(r["doc_type"],"Thông tư")
        self.assertIn("an toàn thực phẩm",r["title"])

    def test_real_circular_masthead_excludes_cited_number_and_date_in_subject(self):
        text="""BỘ XÂY DỰNG
CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM
Số: 32/2026/TT-BXD
Hà Nội, ngày 22 tháng 6 năm 2026
THÔNG TƯ
Quy định chi tiết một số điều của Nghị định số 207/2026/NĐ-CP ngày 15 tháng
6 năm 2026 của Chính phủ quy định chi tiết một số điều của Luật Xây dựng
Căn cứ Luật Xây dựng số 135/2025/QH15"""
        row=parse_header(text)
        self.assertEqual(row["doc_number"],"32/2026/TT-BXD")
        self.assertEqual(row["issue_date"],"2026-06-22")
        self.assertIn("207/2026/NĐ-CP",row["title"])
        # Neither the cited date nor a cited number can fill an absent header.
        self.assertEqual(parse_header(text.replace("Hà Nội, ngày 22 tháng 6 năm 2026\n","")), {})
        self.assertEqual(parse_header(text.replace("Số: 32/2026/TT-BXD\n","")), {})
        self.assertEqual(parse_header(text.replace("22 tháng 6","22 tháng 20")), {})
        self.assertEqual(parse_header(text.replace("THÔNG TƯ","Hà Nội, ngày 23 tháng 6 năm 2026\nTHÔNG TƯ")), {})

    def test_header_download_reports_http_failure_without_response_content(self):
        from unittest.mock import MagicMock
        from scanner.document_header import fetch_document_header
        session=MagicMock()
        response=session.get.return_value.__enter__.return_value
        response.status_code=429
        config={}
        self.assertEqual(fetch_document_header(session,"https://moh.gov.vn/test.pdf","pdf",["moh.gov.vn"],config),{})
        self.assertEqual(config["_header_error"],"ATTACHMENT_HEADER_HTTP_429")

    def test_letter_without_type_heading(self):
        text="""BỘ NỘI VỤ
CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM
Số: 13451/BNV-CCVC
Hà Nội, ngày 20 tháng 11 năm 2026
V/v tạm dừng tuyển dụng, điều chuyển cán bộ, công chức
Kính gửi: Các bộ, cơ quan ngang bộ"""
        r=parse_header(text)
        self.assertEqual(r["doc_number"],"13451/BNV-CCVC")
        self.assertEqual(r["doc_type"],"Công văn")
        self.assertEqual(r["issue_date"],"2026-11-20")
        self.assertEqual(r["agency"],"Bộ Nội vụ")

    def test_ocr_spelling_variant_and_legal_citation(self):
        text="""CHÍNH PHỦ
CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM
Số: 123/2026/ND-CP
Hà Nội, ngày 29 tháng 11 năm 2026
NGHỊ ĐỊNH
Quy định về công tác văn thư
Căn cứ Luật số 30/2025/QH15"""
        r=parse_header(text)
        self.assertEqual(r["doc_number"],"123/2026/NĐ-CP")
        self.assertEqual(r["issue_date"],"2026-11-29")

    def test_reject_article_and_invalid_date(self):
        self.assertEqual(parse_header("Tin mới: Thông tư số 59/2026/TT-BYT ngày 30 tháng 11 năm 2026"),{})
        self.assertEqual(parse_header("CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM\nSố: 59/2026/TT-BYT\nngày 31 tháng 11 năm 2026"),{})

    def test_ocr_fallback_invoked_only_for_scan(self):
        text="BỘ Y TẾ\nCỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM\nSố: 59/2026/TT-BYT\nngày 30 tháng 11 năm 2026\nTHÔNG TƯ\nQuy định về báo cáo"
        with patch("scanner.document_header._ocr",return_value=text) as ocr:
            self.assertEqual(extract_header_bytes(b"scan","png")["doc_number"],"59/2026/TT-BYT")
            ocr.assert_called_once()
    def test_link_in_local_article(self):
        soup=BeautifulSoup('<p>Xem chi tiết <a href="https://vanban.chinhphu.vn/?pageid=27160&amp;docid=1">Nghị định số 424/2026/NĐ-CP tại đây</a>.</p><p><a href="https://invalid.example/a">Nghị định 425/2026/NĐ-CP</a></p>',"html.parser")
        refs=linked_document_references(soup,"https://ninhbinh.gov.vn/news",["chinhphu.vn"])
        self.assertEqual(len(refs),1)
        self.assertEqual(refs[0]["doc_number"],"424/2026/NĐ-CP")

    def test_undated_law_identity_and_adoption_clause(self):
        from scanner.document_header import law_vote_date
        text="QUỐC HỘI\nCỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM\nLuật số: 56/2026/QH16\nLUẬT\nNHÀ Ở\nCăn cứ Hiến pháp..."
        self.assertEqual(parse_header(text),{})
        identity=parse_header(text,allow_undated_law=True)
        self.assertTrue(identity["header_identity"])
        self.assertFalse(identity["header_evidence"])
        self.assertEqual(identity["doc_type"],"Luật")
        self.assertNotIn("issue_date",identity)
        footer="Luật này được Quốc hội nước Cộng hòa xã hội chủ nghĩa Việt Nam khóa XVI, Kỳ họp thứ 2 thông qua ngày 21 tháng 11 năm 2026."
        self.assertEqual(law_vote_date(footer),"2026-11-21")
        self.assertFalse(law_vote_date("Ngày cập nhật: 05/12/2026"))
        self.assertFalse(law_vote_date(footer+" "+footer.replace("21 tháng","22 tháng")))

    def test_pdf_reads_only_first_and_last_two_pages_for_undated_law(self):
        from unittest.mock import MagicMock
        first=MagicMock()
        first.get_text.return_value="QUỐC HỘI\nCỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM\nLuật số: 56/2026/QH16\nLUẬT\nNHÀ Ở\nCăn cứ Hiến pháp..."
        middle=MagicMock()
        middle.get_text.return_value=""
        last=MagicMock()
        last.get_text.return_value="Luật này được Quốc hội nước Cộng hòa xã hội chủ nghĩa Việt Nam khóa XVI, Kỳ họp thứ 2 thông qua ngày 21 tháng 11 năm 2026."
        pages=[first,middle,middle,middle,last]
        document=MagicMock()
        document.__enter__.return_value=document
        document.__len__.return_value=len(pages)
        document.__getitem__.side_effect=pages.__getitem__
        with patch("pymupdf.open",return_value=document):
            result=extract_header_bytes(b"mock","pdf",enable_ocr=False)
        self.assertEqual(result["session_vote_date"],"2026-11-21")
        self.assertEqual(result["date_source"],"document_law_vote")
        self.assertTrue(result["header_evidence"])
        self.assertNotIn("issue_date",result)
        self.assertEqual(middle.get_text.call_count,1)

if __name__=="__main__":
    unittest.main()


class PlanSubjectTests(unittest.TestCase):
    # Public signed 549/KH-UBND, first-page layout/text.
    prefix="""ỦY BAN NHÂN DÂN                  CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM
TỈNH ĐẮK LẮK                         Độc lập – Tự do – Hạnh phúc
Số: 549    /KH-UBND                   Đắk Lắk, ngày 24 tháng 12 năm 2026


KẾ HOẠCH
Thực hiện Chiến lược phát triển gia đình Việt Nam
đến năm 2030 trên địa bàn tỉnh Đắk Lắk"""
    body="""Thực hiện Quyết định số 2238/QĐ-TTg ngày 30/12/2021 của Thủ tướng
Chính phủ phê duyệt Chiến lược phát triển gia đình Việt Nam đến năm 2030, UBND
tỉnh ban hành Kế hoạch triển khai thực hiện Chiến lược phát triển gia đình Việt Nam
đến năm 2030 trên địa bàn tỉnh Đắk Lắk (gọi tắt là Kế hoạch), cụ thể như sau:
I. MỤC ĐÍCH, YÊU CẦU
1. Mục đích
a) Tổ chức thực hiện đầy đủ các quan điểm, mục tiêu, nhiệm vụ và giải pháp"""
    subject="Thực hiện Chiến lược phát triển gia đình Việt Nam đến năm 2030 trên địa bàn tỉnh Đắk Lắk"
    def test_real_plan_subject_with_and_without_blank_lines(self):
        for sep in ("\n\n","\n"):
            row=parse_header(self.prefix+sep+self.body)
            self.assertEqual(row["doc_number"],"549/KH-UBND")
            self.assertEqual(row["issue_date"],"2026-12-24")
            self.assertEqual(row["agency"],"ỦY BAN NHÂN DÂN TỈNH ĐẮK LẮK")
            self.assertEqual(row["title"],self.subject)
            self.assertEqual(row["plan_subject_parser"],1)
    def test_title_can_itself_reference_a_decision(self):
        head=self.prefix.split("KẾ HOẠCH")[0]+"KẾ HOẠCH\nThực hiện Quyết định số 2238/QĐ-TTg\ntrên địa bàn tỉnh Đắk Lắk"
        self.assertEqual(parse_header(head+"\n\n"+self.body)["title"],
                         "Thực hiện Quyết định số 2238/QĐ-TTg trên địa bàn tỉnh Đắk Lắk")
    def test_missing_subject_and_cached_plan_refresh(self):
        from scanner.document_header import needs_plan_subject_refresh
        row=parse_header(self.prefix.split("KẾ HOẠCH")[0]+"KẾ HOẠCH\nI. MỤC ĐÍCH, YÊU CẦU\n1. Mục đích")
        self.assertNotIn("title",row)
        self.assertTrue(needs_plan_subject_refresh({"doc_type":"Kế hoạch","header_evidence":True}))
        self.assertFalse(needs_plan_subject_refresh(row))
        self.assertFalse(needs_plan_subject_refresh({"doc_type":"Thông tư","header_evidence":True}))
