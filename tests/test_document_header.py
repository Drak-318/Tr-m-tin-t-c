import unittest
from unittest.mock import patch
from bs4 import BeautifulSoup
from scanner.document_header import parse_header, extract_header_bytes
from scanner.collectors import linked_document_references

class DocumentHeaderTests(unittest.TestCase):

    def test_bvhttdl_8114_reviewed_overlay_bound_to_exact_bytes(self):
        from scanner.document_header import cached_header_bytes
        digest="0589563d317afbb111d28cc1b37e371c5a2f111a722a671edda262f85dbbfbb5"
        with patch("scanner.document_header.hashlib.sha256") as sha:
            sha.return_value.hexdigest.return_value=digest
            row=cached_header_bytes(b"fixture","pdf",require_issuer_masthead=True)
            self.assertEqual(row["doc_number"],"8114/BVHTTDL-KHTC")
            self.assertEqual(row["issue_date"],"2026-11-27")
            self.assertEqual(row["agency"],"Bộ Văn hóa, Thể thao và Du lịch")
            self.assertTrue(row["issuer_masthead_evidence"])
        self.assertNotEqual(cached_header_bytes(b"changed","pdf",enable_ocr=False).get("doc_number"),"8114/BVHTTDL-KHTC")

    def test_actual_daklak_ttr_header_no_motto_or_rule_in_identity(self):
        from scanner.document_header import needs_header_subject_refresh,needs_deep_header_refresh
        text="""ỦY BAN NHÂN DÂN       CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM
  TỈNH     ĐẮK LẮK               Độc______________________________________lập - Tự do - Hạnh phúc         ___________
Số: 815  /TTr-UBND            Đắk Lắk, ngày 29 tháng 12 năm 2026
TỜ TRÌNH
Đề nghị ban hành Nghị quyết của Hội đồng nhân dân tỉnh
quy định chính sách thu hút, đào tạo, hỗ trợ và phát triển nguồn nhân lực
y tế trên địa bàn tỉnh Đắk Lắk giai đoạn 2027 - 2030                                  __________________________________
Kính gửi: Hội đồng nhân dân tỉnh"""
        result=parse_header(text)
        self.assertEqual(result["doc_number"],"815/TTR-UBND")
        self.assertEqual(result["issue_date"],"2026-12-29")
        self.assertEqual(result["doc_type"],"Tờ trình")
        self.assertEqual(result["agency"],"ỦY BAN NHÂN DÂN TỈNH ĐẮK LẮK")
        self.assertTrue(result["title"].endswith("2027 - 2030"))
        self.assertFalse(needs_header_subject_refresh(result))
        old={**result,"agency":result["agency"]+" Độc______________________________________lập - Tự do - Hạnh phúc ___________","title":result["title"]+" __________________________________"}
        self.assertTrue(needs_header_subject_refresh(old))
        self.assertTrue(needs_deep_header_refresh(old))
        self.assertFalse(parse_header(text.replace("Số: 815  /TTr-UBND","Số:") + "\nSố: 815/TTr-UBND"))

    def test_actual_ct_pc_tax_dispatch_printed_masthead(self):
        from scanner.document_header import needs_header_subject_refresh
        from scanner.normalizer import issuer_from_document_number,resolve_document_agency
        text="""BỘ TÀI CHÍNH     CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM
CỤC THUẾ           Độc lập - Tự do - Hạnh phúc
Số: 10020 /CT - PC    Hà Nội, ngày 28 tháng 12 năm 2026
V/v triển khai thực hiện Điều 9,
Điều 11 và khoản 1 Điều 131 Luật
Xử lý vi phạm hành chính số
40/2026/QH16.
Kính gửi: Thuế các tỉnh, thành phố"""
        result=parse_header(text)
        self.assertEqual(result["doc_number"],"10020/CT-PC")
        self.assertEqual(result["issue_date"],"2026-12-28")
        self.assertEqual(result["doc_type"],"Công văn")
        self.assertEqual(result["agency"],"Cục Thuế")
        self.assertTrue(result["issuer_masthead_evidence"])
        self.assertFalse(needs_header_subject_refresh(result))
        self.assertTrue(needs_header_subject_refresh({**result,"tax_masthead_parser":0}))
        self.assertFalse(issuer_from_document_number(result["doc_number"]))
        self.assertEqual(resolve_document_agency(result["title"],result["doc_number"],result["doc_type"],result["agency"],evidence=result),("Cục Thuế","document_header"))
        for other in (text.replace("CỤC THUẾ","THUẾ TỈNH HÀ NỘI"),text.replace("CỤC THUẾ",""),text.replace("BỘ TÀI CHÍNH","UBND TỈNH HÀ NỘI")):
            self.assertNotEqual(parse_header(other).get("agency"),"Cục Thuế")
    def test_local_event_btc_masthead_not_finance_ministry(self):
        from scanner.normalizer import resolve_document_agency,classify_for_delivery,document_identity
        text="""UBND TỈNH ĐẮK LẮK    CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM
BAN TỔ CHỨC LỄ HỘI CÀ      Độc lập - Tự do - Hạnh phúc
PHÊ BUÔN MA THUỘT LẦN
THỨ 10 NĂM 2027
Số: 10 /QĐ-BTC    Đắk Lắk, ngày 18 tháng 12 năm 2026
QUYẾT ĐỊNH
Về việc ban hành Quy định quyền lợi tài trợ Lễ hội
Cà phê Buôn Ma Thuột lần thứ 10 năm 2027
BAN TỔ CHỨC LỄ HỘI CÀ PHÊ BUÔN MA THUỘT
LẦN THỨ 10 NĂM 2027
Căn cứ Luật Tổ chức chính quyền địa phương ngày 16/6/2025;"""
        r=parse_header(text)
        self.assertEqual(r["doc_number"],"10/QĐ-BTC")
        self.assertEqual(r["issue_date"],"2026-12-18")
        self.assertTrue(r["local_organizer_masthead"])
        self.assertIn("(UBND tỉnh Đắk Lắk)",r["agency"])
        url="https://vpubnd.daklak.gov.vn/CMS/Content/VanBan/2026/12.2026/10-QĐ-BTC.pdf"
        agency,basis=resolve_document_agency(r["title"],r["doc_number"],r["doc_type"],r["agency"],"",r)
        self.assertEqual(basis,"document_header_organizer")
        self.assertFalse(classify_for_delivery(r["title"],agency,r["doc_type"],r["doc_number"],"Văn Bản TW",issue_date=r["issue_date"],evidence=r)[0])
        self.assertTrue(document_identity(r["doc_number"],r["title"],agency,url,issue_year="2026").startswith("url:"))
        self.assertNotEqual(document_identity(r["doc_number"],r["title"],agency,url,issue_year="2026"),
                            document_identity("10/QĐ-BTC","Quyết định của Bộ Tài chính","Bộ Tài chính","https://mof.gov.vn/a.pdf",issue_year="2026"))
        # A subject mention alone, or a different issuing masthead, is not an
        # organizer. Genuine Ministry decisions retain their central issuer.
        for other in (text.replace("UBND TỈNH ĐẮK LẮK","BỘ TÀI CHÍNH"),
                      text.replace("BAN TỔ CHỨC LỄ HỘI CÀ      Độc lập - Tự do - Hạnh phúc","BỘ TÀI CHÍNH      Độc lập - Tự do - Hạnh phúc")):
            result=parse_header(other)
            self.assertFalse(result.get("local_organizer_masthead",False))
            self.assertEqual(result["agency"],"Bộ Tài chính")

    def test_exact_organizer_pdf_cache_refresh(self):
        from scanner.document_header import needs_exact_review_refresh,needs_header_subject_refresh,needs_deep_header_refresh
        url="https://vpubnd.daklak.gov.vn/CMS/Content/VanBan/2026/12.2026/10-QĐ-BTC.pdf"
        digest="2f5f30f55a64a30ae2dfe7f4c379ccc06c8ea26bcf1064c786ff8025a45da710"
        old={"doc_number":"10/QĐ-BTC","agency":"Bộ Tài chính","title":"Quy định tài trợ BAN TỔ CHỨC LỄ HỘI"}
        self.assertTrue(needs_exact_review_refresh(url,old,digest))
        self.assertFalse(needs_exact_review_refresh(url,old,"0"*64))
        self.assertTrue(needs_header_subject_refresh(old))
        self.assertTrue(needs_deep_header_refresh({**old,"link":url}))
        self.assertFalse(needs_deep_header_refresh({**old,"link":url.replace("10-QĐ", "11-QĐ")}))
        self.assertFalse(needs_exact_review_refresh(url,{**old,"organizer_masthead_parser":1,"verification_method":"reviewed_scan_sha256"},digest))

    def test_actual_daklak_dispatch_subject_does_not_replace_masthead_issuer(self):
        from scanner.document_header import needs_local_dispatch_issuer_refresh
        from scanner.normalizer import resolve_document_agency,classify_for_delivery
        # Actual sorted first page, public PDF 20906_UBND_KGVX.pdf,
        # SHA256 9d229060e7d667a2769624e580ecc22db94bf14dd923a6c6e6eb159f9300ba35.
        text="""ỦY BAN NHÂN DÂN      CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM
TỈNH ĐẮK LẮK               Độc lập - Tự do - Hạnh phúc
Số: 20906 /UBND-KGVX        Đắk Lắk, ngày 18 tháng 12năm 2026
V/v triển khai thực hiện Quyết định
số 4766/QĐ-BKHCN ngày
15/12/2026 của Bộ trưởng
Bộ Khoa học và Công nghệ
Kính gửi: Sở Khoa học và Công nghệ"""
        result=parse_header(text)
        self.assertEqual(result["doc_number"],"20906/UBND-KGVX")
        self.assertEqual(result["issue_date"],"2026-12-18")
        self.assertEqual(result["agency"],"ỦY BAN NHÂN DÂN TỈNH ĐẮK LẮK")
        self.assertFalse(needs_local_dispatch_issuer_refresh(result))
        stale={**result,"agency":"Bộ Khoa học và Công nghệ","date_source":"document_first_page"}
        self.assertTrue(needs_local_dispatch_issuer_refresh(stale))
        correct=resolve_document_agency(result["title"],result["doc_number"],"Công văn",result["agency"],"Văn bản TW",result)[0]
        self.assertEqual(correct,result["agency"])
        self.assertEqual(classify_for_delivery(result["title"],correct,"Công văn",result["doc_number"],"Văn Bản TW",issue_date=result["issue_date"],evidence=result),(False,96))
        self.assertFalse(resolve_document_agency(stale["title"],stale["doc_number"],"Công văn",stale["agency"],"Văn bản TW",stale)[0])
        self.assertEqual(classify_for_delivery(stale["title"],stale["agency"],"Công văn",stale["doc_number"],"Văn Bản TW",issue_date=stale["issue_date"],evidence=stale),(False,95))
        self.assertFalse(parse_header(text.replace("ỦY BAN NHÂN DÂN      ","").replace("TỈNH ĐẮK LẮK               ","")))
        self.assertFalse(parse_header(text.replace("TỈNH ĐẮK LẮK               ","")))

    def test_local_dispatch_own_title_authority_not_subject_guess(self):
        from scanner.normalizer import resolve_document_agency
        exact="Công văn 12628/UBND-VX của Ủy ban nhân dân Thành phố Hồ Chí Minh về việc nghỉ Tết Nguyên đán"
        self.assertEqual(resolve_document_agency(exact,"12628/UBND-VX","Công văn","LuatVietnam")[0],"UBND thành phố Hồ Chí Minh")
        self.assertFalse(resolve_document_agency("Công văn 12628/UBND-VX về quyết định của Ủy ban nhân dân Thành phố Hồ Chí Minh","12628/UBND-VX","Công văn","LuatVietnam")[0])

    def test_actual_bnv_ocr_marginal_glyphs_and_number_label(self):
        from scanner.document_header import _normalize_ocr_header
        text=""" . ? SAO Y; Bộ Nội vụ; Thời gian ký: 2026-05-08T 1 1:26:39+07:00
BỘ NỘI VỤ CONG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM
„ Độc lập - Tự do - Hạnh phúc
Sô: 06 /2026/TT-BNV eT
Hà Nội, ngày 29 tháng 4 năm 2026
¬ THÔNG TƯ ;
Sửa đôi, bồ sung một số điều của Thông tư số 10/2025/TT-BNV
| ngày 19 thang 6 năm 2025 của Bộ trưởng Bộ Nội vụ hướng dẫn
| chức năng, nhiệm vụ, quyền hạn của Sở Nội vụ thuộc Ủy ban nhân dân
| Căn cứ Nghị định số 25/2025/NĐ-CP của Chính Phu quy định chức năng"""
        for heading in ("¬ THÔNG TƯ ;","| - THÔNGTƯ _"):
            raw=text.replace("¬ THÔNG TƯ ;",heading)
            normalized=_normalize_ocr_header(raw)
            result=parse_header(normalized)
            self.assertEqual(result["doc_number"],"06/2026/TT-BNV")
            self.assertEqual(result["issue_date"],"2026-04-29")
            self.assertEqual(result["agency"],"Bộ Nội vụ")
            self.assertNotIn("25/2025/NĐ-CP",result["title"])
            # No promotion of a quoted number/date when own header is missing.
            self.assertFalse(parse_header(_normalize_ocr_header(raw.replace("Sô: 06 /2026/TT-BNV eT",""))))
            self.assertFalse(parse_header(_normalize_ocr_header(raw.replace("ngày 29 tháng 4 năm 2026",""))))
            self.assertFalse(parse_header(_normalize_ocr_header(raw.replace("ngày 29 tháng 4 năm 2026","ngày 31 tháng 4 năm 2026"))))
        self.assertEqual(_normalize_ocr_header("¬ THÔNG TƯ số 10/2025/TT-BNV ;"),"¬ THÔNG TƯ số 10/2025/TT-BNV ;")

    def test_actual_finance_header_slash_in_date_label(self):
        text="""Ký bởi: BỘ TÀI CHÍNH
Cơ quan: 28 Trần Hưng Đạo
Thời gian ký: 15/05/2026 16:47:21 +07:00
BỘ TÀI CHÍNH CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAМ
Độc lập - Tự do - Hạnh phúc
Số: 54 /2026/TT-BTC Hà Nội, ngày/15tháng 5 năm 2026
THÔNG TƯ
Quy định chế độ quản lý, tính hao mòn, trích khấu hao tài sản kết cấu hạ tầng thủy lợi
Căn cứ Luật Quản lý, sử dụng tài sản công số 15/2017/QH14"""
        actual=parse_header(text)
        self.assertEqual(actual["doc_number"],"54/2026/TT-BTC")
        self.assertEqual(actual["issue_date"],"2026-05-15")
        self.assertEqual(actual["agency"],"Bộ Tài chính")
        for bad in ("ngày//15tháng 5","ngày/32tháng 5","ngày/15tháng 13","ngày/15tháng 5 năm 2026 ngày 16 tháng 5"):
            changed=text.replace("ngày/15tháng 5",bad)
            self.assertFalse(parse_header(changed))
        self.assertFalse(parse_header(text.replace("ngày/15tháng 5 năm 2026","").replace("THÔNG TƯ","THÔNG TƯ\\nThực hiện ngày/15tháng 5 năm 2026")))

    def test_actual_agriculture_circular_overlay_sorted_header(self):
        text="""BỘ NÔNG NGHIỆP VÀ MÔI TRƯỜNG  CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM
Độc lập - Tự do - Hạnh phúc
Số: 61 /2026/TT-BNNMT             Hà Nội, ngày 27tháng 11năm 2026
THÔNG TƯ
Quy định Kiến trúc dữ liệu, Khung quản trị, quản lý dữ liệu và
Từ điển dữ liệu lĩnh vực bảo tồn thiên nhiên và đa dạng sinh học
Căn cứ Luật Đa dạng sinh học số 20/2008/QH12 được sửa đổi, bổ sung"""
        row=parse_header(text)
        self.assertEqual(row["doc_number"],"61/2026/TT-BNNMT")
        self.assertEqual(row["issue_date"],"2026-11-27")
        self.assertEqual(row["agency"],"Bộ Nông nghiệp và Môi trường")
        self.assertEqual(row["title"],"Quy định Kiến trúc dữ liệu, Khung quản trị, quản lý dữ liệu và Từ điển dữ liệu lĩnh vực bảo tồn thiên nhiên và đa dạng sinh học")

    def test_signed_resolution_filename_only_blocks_contradiction(self):
        from scanner.document_header import signed_resolution_number_conflicts
        url="https://datafiles.chinhphu.vn/cpp/files/vbpq/2026/12/424_nq-cp_23122026-signed.signed.pdf"
        self.assertTrue(signed_resolution_number_conflicts(url,{"doc_number":"42/NQ-CP"}))
        self.assertFalse(signed_resolution_number_conflicts(url,{"doc_number":"424/NQ-CP"}))
        self.assertFalse(signed_resolution_number_conflicts(url,{}))
        self.assertFalse(signed_resolution_number_conflicts(url.replace("datafiles.chinhphu.vn","other.gov.vn"),{"doc_number":"42/NQ-CP"}))
        self.assertFalse(signed_resolution_number_conflicts(url.replace("-signed.signed.pdf","-pl1.pdf"),{"doc_number":"42/NQ-CP"}))
    
    def test_watermark_not_part_of_health_ministry_decision_number(self):
        from scanner.document_header import header_timestamp_cleanup
        text="""BỘ Y TẾ    CỘNG HOÀ XÃ HỘI CHỦ NGHĨA VIỆT NAM
Độc lập - Tự do - Hạnh phúc
Số: 4031 /QĐ-BYT11:16:44     Hà Nội, ngày 25 tháng12năm 2026
QUYẾT ĐỊNH
Về việc ban hành tài liệu chuyên môn
Hướng dẫn chẩn đoán và điều trị đái tháo đường típ 2
Căn cứ Luật Khám bệnh, chữa bệnh năm 2023;"""
        row=parse_header(text)
        self.assertEqual(row["doc_number"],"4031/QĐ-BYT")
        self.assertEqual(row["agency"],"Bộ Y tế")
        self.assertEqual(row["issue_date"],"2026-12-25")
        self.assertEqual(header_timestamp_cleanup("Số: 4031/QĐ-BYT11"),"Số: 4031/QĐ-BYT11")
        self.assertEqual(header_timestamp_cleanup("Số: 4031/QĐ-BYT99:16:44"),"Số: 4031/QĐ-BYT99:16:44")
        self.assertEqual(header_timestamp_cleanup("Số: 4031/QĐ-BCT11:16:44"),"Số: 4031/QĐ-BCT11:16:44")

    def test_exact_audit_validator_refresh(self):
        from scanner.document_header import needs_exact_review_refresh
        url="https://datafiles.chinhphu.vn/cpp/files/vbpq/2026/12/424_nq-cp_23122026-signed.signed.pdf"
        digest="0d508a940a4de35534b028f221f1a92c89e1f9e1e60581e08ddc9f75110a9f2f"
        self.assertTrue(needs_exact_review_refresh(url,{"doc_number":"42/NQ-CP"},digest))
        self.assertFalse(needs_exact_review_refresh(url,{"doc_number":"42/NQ-CP"},"changed"))
        self.assertFalse(needs_exact_review_refresh(url,{"doc_number":"424/NQ-CP","verification_method":"reviewed_scan_sha256"},digest))
        self.assertFalse(needs_exact_review_refresh(url.replace("424_","425_"),{"doc_number":"42/NQ-CP"},digest))

    def test_quangngai_local_consolidated_alias_only_exact_audited_pair(self):
        from scanner.persistent_memory import RunSeenIndex
        from scanner.deduplication import document_identity
        link="https://chinhphu.vn/?pageid=27160&docid=220867"
        file="https://datafiles.chinhphu.vn/cpp/files/vbpq/2026/12/03-vbhn-ubnd-quang-ngai.signed.pdf"
        row={"doc_number":"03/2026/VBHN-QĐ-UBND","document_date":"2026-12-25","link":link,"title":"Văn bản hợp nhất"}
        idx=RunSeenIndex({"documents":{"legacy":row}})
        qn=document_identity(row["doc_number"],row["title"],"UBND tỉnh Quảng Ngãi",file)
        other=document_identity(row["doc_number"],row["title"],"UBND tỉnh Bắc Ninh","https://example.gov.vn/other")
        self.assertTrue(idx.contains(qn,file))
        self.assertFalse(idx.contains(other,"https://example.gov.vn/other"))
        self.assertFalse(RunSeenIndex({"documents":{"legacy":{**row,"link":"https://example.gov.vn/other"}}}).contains(qn,file))

    def test_real_vbhn_decree_masthead_and_subject(self):
        # Public signed 142/2026/VBHN-NĐ-BXD; first-page text in reading order.
        header="""Người ký: CỤC THÔNG TIN VÀ TRUYỀN THÔNG CHÍNH PHỦ
Cơ quan: VĂN PHÒNG CHÍNH PHỦ
Thời gian ký: 25.12.2026 14:25:19 +07:00
CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM
VĂN BẢN HỢP NHẤT             Độc lập - Tự do - Hạnh phúc
Số: 142 /2026/VBHN-NĐ-BXD      Hà Nội, ngày 24  tháng 12 năm 2026
NGHỊ ĐỊNH
Quy định về thu phí sử dụng đường bộ cao tốc đối với phương tiện lưu thông
trên tuyến đường bộ cao tốc thuộc sở hữu toàn dân do nhà nước đại diện chủ
sở hữu và trực tiếp quản lý, khai thác
Nghị định số 130/2024/NĐ-CP ngày 10 tháng 10 năm 2024 của Chính phủ
quy định về thu phí sử dụng đường bộ cao tốc
Nghị định số 435/2026/NĐ-CP ngày 05 tháng 12 năm 2026
Căn cứ Luật Tổ chức Chính phủ ngày 19 tháng 6 năm 2015"""
        row=parse_header(header)
        self.assertEqual(row["doc_number"],"142/2026/VBHN-NĐ-BXD")
        self.assertEqual(row["issue_date"],"2026-12-24")
        self.assertEqual(row["agency"],"Bộ Xây dựng")
        self.assertEqual(row["doc_type"],"Văn bản hợp nhất")
        self.assertTrue(row["title"].startswith("Quy định về thu phí sử dụng đường bộ cao tốc"))
        self.assertNotIn("130/2024",row["title"])
        self.assertNotIn("435/2026",row["title"])
        self.assertEqual(parse_header(header.replace("VĂN BẢN HỢP NHẤT             Độc lập","VĂN BẢN HỢP NHẤT\nĐộc lập")),row)
        from scanner.document_header import needs_header_subject_refresh
        self.assertFalse(needs_header_subject_refresh(row))
        self.assertTrue(needs_header_subject_refresh({"doc_number":row["doc_number"],"doc_type":row["doc_type"]}))
        self.assertFalse(needs_header_subject_refresh({"doc_number":"12/VBHN-BTP","doc_type":row["doc_type"],"title":"Hợp nhất"}))

    def test_consolidated_circular_requires_own_masthead_and_heading(self):
        from scanner.document_header import consolidated_heading
        lines=["CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM","VĂN BẢN HỢP NHẤT","Số: 5/2026/VBHN-TT-BTC","Hà Nội, ngày 24 tháng 12 năm 2026","THÔNG TƯ","Quy định mức thu phí","Thông tư số 9/2024/TT-BTC ngày 1 tháng 2 năm 2024"]
        row=parse_header("\n".join(lines))
        self.assertEqual(row["doc_number"],"5/2026/VBHN-TT-BTC")
        self.assertEqual(row["title"],"Quy định mức thu phí")
        self.assertEqual(row["agency"],"Bộ Tài chính")
        self.assertIsNone(consolidated_heading(lines[:1]+lines[2:]))
        self.assertIsNone(consolidated_heading(lines[:4]+["NGHỊ ĐỊNH"]+lines[5:]))
        self.assertEqual(parse_header("\n".join(lines[:2]+lines[3:])),{})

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
            self.assertEqual(row["plan_subject_parser"],2)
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


class RealLocalScopeTests(unittest.TestCase):
    plan="""ỦY BAN NHÂN DÂN   CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM
TỈNH ĐẮK LẮK            Độc lập - Tự do - Hạnh phúc
Số: 537 /KH-UBND       Đắk Lắk, ngày 17 tháng 12 năm 2026

KẾ HOẠCH
Triển khai thực hiện Quyết định số 1960/QĐ-TTg ngày 09/10/2026 của
Thủ tướng Chính phủ về việc ban hành Kế hoạch triển khai thực hiện kết
luận của đồng chí Tổng Bí thư, Chủ tịch nước Tô Lâm tại buổi làm việc
với Đảng ủy Chính phủ và các cơ quan về tình hình thực hiện chính sách
an sinh xã hội, hỗ trợ người yếu thế trên địa bàn tỉnh Đắk Lắk

Căn cứ Quyết định số 1960/QĐ-TTg ngày 09/10/2026 của Thủ tướng
Chính phủ về việc ban hành Kế hoạch triển khai thực hiện kết luận của đồng chí
I. MỤC ĐÍCH, YÊU CẦU CỦA KẾ HOẠCH"""
    investment="""ỦY BAN NHÂN DÂN CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM
TỈNH ĐẮK LẮK Độc lập - Tự do - Hạnh phúc
Số: 4093 /QĐ-UBND

QUYẾT ĐỊNH CHẤP THUẬN CHỦ TRƯƠNG ĐẦU TƯ
ĐỒNG THỜI CHẤP THUẬN NHÀ ĐẦU TƯ
(Cấp lần đầu: Ngày 25 tháng 12 năm 2026)

CHỦ TỊCH ỦY BAN NHÂN DÂN TỈNH ĐẮK LẮK
Căn cứ Luật Tổ chức chính quyền địa phương số 72/2025/QH15 ngày
16/6/2025;
Điều 1. Chấp thuận chủ trương đầu tư đồng thời chấp thuận nhà đầu tư"""
    plan_url="https://vpubnd.daklak.gov.vn/CMS/Content/VanBan/2026/12.2026/537_KH_UBND.pdf"

    def test_actual_long_welfare_plan_is_not_rollout_article(self):
        from scanner.normalizer import classify_for_delivery,verified_local_policy_plan
        row=parse_header(self.plan)
        self.assertEqual(row["doc_number"],"537/KH-UBND")
        self.assertEqual(row["issue_date"],"2026-12-17")
        self.assertEqual(len(row["title"]),341)
        self.assertTrue(row["title"].endswith("an sinh xã hội, hỗ trợ người yếu thế trên địa bàn tỉnh Đắk Lắk"))
        self.assertNotIn("Căn cứ",row["title"])
        proof={**row,"date_source":"document_first_page","attachment_url":self.plan_url}
        self.assertTrue(verified_local_policy_plan(row["title"],row["doc_type"],row["doc_number"],row["agency"],proof))
        args=(row["title"],row["agency"],row["doc_type"],row["doc_number"],"Địa phương")
        with patch("scanner.normalizer.is_too_old",return_value=False):
            self.assertTrue(classify_for_delivery(*args,issue_date=row["issue_date"],evidence=proof)[0])
            self.assertFalse(classify_for_delivery(*args,issue_date=row["issue_date"],evidence={})[0])
            self.assertFalse(classify_for_delivery("Triển khai thực hiện Quyết định số 1960/QĐ-TTg",*args[1:],issue_date=row["issue_date"],evidence=proof)[0])

    def test_investment_decision_composite_heading_is_case(self):
        from scanner.normalizer import is_personal_or_one_off_document
        row=parse_header(self.investment)
        self.assertEqual(row["doc_number"],"4093/QĐ-UBND")
        self.assertEqual(row["issue_date"],"2026-12-25")
        self.assertEqual(row["title"],"QUYẾT ĐỊNH CHẤP THUẬN CHỦ TRƯƠNG ĐẦU TƯ ĐỒNG THỜI CHẤP THUẬN NHÀ ĐẦU TƯ")
        self.assertTrue(is_personal_or_one_off_document(row["title"],row["doc_type"],row["doc_number"]))
        self.assertFalse(is_personal_or_one_off_document("Quy định thủ tục chấp thuận chủ trương đầu tư đồng thời chấp thuận nhà đầu tư","Quyết định","1/QĐ-UBND"))

    def test_case_filters_are_scoped_and_number_only_pdf_is_review(self):
        from scanner.normalizer import is_personal_or_one_off_document,daklak_pdf_missing_subject,classify_for_delivery
        samples=[
          ("Quyết định số 3499/QĐ-BCT về việc thu hồi Giấy xác nhận đủ điều kiện làm thương nhân phân phối xăng dầu","3499/QĐ-BCT"),
          ("Về việc hỗ trợ tiền thưởng năm 2026 cho Hợp đồng lao động GIÁM ĐỐC SỞ TƯ PHÁP TỈNH LÂM ĐỒNG","368/QĐ-STP"),
          ("Quyết định về việc giao đất cho Trường Mầm non Minh Khai để thực hiện dự án Phân hiệu 2","")]
        for title,number in samples:
            self.assertTrue(is_personal_or_one_off_document(title,"Quyết định",number),title)
        for title in ("Quy định điều kiện thu hồi Giấy xác nhận đủ điều kiện làm thương nhân phân phối xăng dầu",
                      "Quy định chế độ hỗ trợ tiền thưởng năm 2026 cho hợp đồng lao động",
                      "Quy định thủ tục giao đất cho trường mầm non để thực hiện dự án"):
            self.assertFalse(is_personal_or_one_off_document(title,"Quyết định","3499/QĐ-BCT"),title)
        self.assertTrue(daklak_pdf_missing_subject("Kế hoạch số 537/KH-UBND","Kế hoạch","537/KH-UBND",self.plan_url))
        self.assertFalse(daklak_pdf_missing_subject("Kế hoạch số 537/KH-UBND","Kế hoạch","537/KH-UBND","https://example.gov.vn/file.pdf"))
        with patch("scanner.normalizer.is_too_old",return_value=False):
            self.assertEqual(classify_for_delivery("Kế hoạch số 537/KH-UBND","UBND tỉnh Đắk Lắk","Kế hoạch","537/KH-UBND","Địa phương",evidence={"link":self.plan_url}),(False,95))

    def test_selective_cache_refresh(self):
        from scanner.document_header import needs_header_subject_refresh
        self.assertTrue(needs_header_subject_refresh({"doc_type":"Kế hoạch","plan_subject_parser":1}))
        self.assertFalse(needs_header_subject_refresh({"doc_type":"Kế hoạch","plan_subject_parser":1,"title":"Valid"}))
        self.assertTrue(needs_header_subject_refresh({"doc_type":"Quyết định","doc_number":"4093/QĐ-UBND"}))
        self.assertFalse(needs_header_subject_refresh({"doc_type":"Quyết định","doc_number":"4093/QĐ-UBND","decision_subject_parser":1}))


class PressReleaseEvidenceTests(unittest.TestCase):
    # Actual public PDF first page, 27 Dec: own masthead and cited subject.
    press="""UBND THÀNH PHỐ ĐỒNG NAI  CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM
SỞ KHOA HỌC VÀ CÔNG NGHỆ       Độc lập - Tự do - Hạnh phúc
Số: 7441/TCBC-SKHCN         Đồng Nai, ngày 16 tháng 12 năm 2026
THÔNG CÁO BÁO CHÍ
Nghị quyết số 60/2026/NQ-HĐND ngày 10 tháng 12 năm 2026 của Hội đồng
nhân dân thành phố Đồng Nai quy định mức hỗ trợ đăng ký bảo hộ tài sản
trí tuệ đến năm 2030 trên địa bàn thành phố Đồng Nai
Căn cứ Quyết định số 977/QĐ-TTg ngày 11 tháng 8 năm 2022"""
    def test_press_masthead_is_positive_non_original_evidence(self):
        from unittest.mock import patch
        for text in (self.press,self.press.replace("Đồng Nai, ngày 16 tháng 12 năm 2026",""),
                     self.press.replace("Số: 7441/TCBC-SKHCN","")):
            row=parse_header(text)
            self.assertEqual(row.get("non_instrument"),"press_release")
            self.assertNotIn("doc_number",row)
            self.assertFalse(row.get("header_evidence"))
        import pymupdf
        # Mock the PDF text API because actual first-page Unicode is above.
        from unittest.mock import MagicMock
        fake=MagicMock()
        fake.__enter__.return_value=fake
        fake.__len__.return_value=1
        fake.__getitem__.return_value.get_text.return_value=self.press
        with patch("pymupdf.open",return_value=fake),patch("scanner.document_header._ocr") as ocr:
            self.assertEqual(extract_header_bytes(b"fixture","pdf"),{"non_instrument":"press_release","press_release_number":"7441/TCBC-SKHCN"})
            ocr.assert_not_called()

    def test_genuine_resolution_with_press_release_subject_not_blocked(self):
        original="""HỘI ĐỒNG NHÂN DÂN THÀNH PHỐ ĐỒNG NAI
CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM
Số: 60/2026/NQ-HĐND
Đồng Nai, ngày 10 tháng 12 năm 2026
NGHỊ QUYẾT
Thông cáo báo chí
Quy định mức hỗ trợ đăng ký bảo hộ tài sản trí tuệ
Căn cứ Luật số 72/2025/QH15"""
        row=parse_header(original)
        self.assertEqual(row["doc_number"],"60/2026/NQ-HĐND")
        self.assertTrue(row["header_evidence"])
        self.assertNotIn("non_instrument",row)

    def test_audited_stale_cache_only_exact_file(self):
        from scanner.document_header import needs_exact_review_refresh,needs_deep_header_refresh,PRESS_RELEASE_AUDIT_URL,PRESS_RELEASE_AUDIT_SHA
        old={"doc_number":"60/2026/NQ-HĐND","agency":"SỞ KHOA HỌC VÀ CÔNG NGHỆ","link":PRESS_RELEASE_AUDIT_URL,"header_evidence":True}
        self.assertTrue(needs_deep_header_refresh(old))
        self.assertFalse(needs_deep_header_refresh({**old,"link":"https://example.gov.vn/genuine.pdf"}))
        self.assertTrue(needs_exact_review_refresh(PRESS_RELEASE_AUDIT_URL,old,PRESS_RELEASE_AUDIT_SHA))
        self.assertFalse(needs_exact_review_refresh(PRESS_RELEASE_AUDIT_URL,old,"changed-bytes"))
        self.assertFalse(needs_exact_review_refresh(PRESS_RELEASE_AUDIT_URL,{"non_instrument":"press_release"},PRESS_RELEASE_AUDIT_SHA))

    def test_header_api_exposes_explicit_no_original_diagnostic(self):
        from unittest.mock import MagicMock,patch
        from scanner.document_header import fetch_document_header,NON_INSTRUMENT_PRESS_RELEASE
        session=MagicMock()
        response=session.get.return_value.__enter__.return_value
        response.status_code=200
        response.headers={}
        response.iter_content.return_value=[b"fixture"]
        config={}
        with patch("scanner.document_header.cached_header_bytes",return_value={"non_instrument":"press_release"}),patch("scanner.document_header._persist_header_cache"),patch("scanner.document_header._load_header_cache"),patch("scanner.document_header._VALIDATOR_CACHE",{}):
            self.assertEqual(fetch_document_header(session,"https://example.gov.vn/file.pdf","pdf",["example.gov.vn"],config),{})
        self.assertEqual(config["_header_error"],NON_INSTRUMENT_PRESS_RELEASE)

    def test_press_title_is_context_not_number_evidence(self):
        from scanner.normalizer import extract_doc_info,reconcile_listing_number,unverified_listing_citation
        title="Thông cáo báo chí Nghị quyết số 60/2026/NQ-HĐND về hỗ trợ tài sản trí tuệ"
        self.assertEqual(extract_doc_info(title),(None,None))
        self.assertEqual(reconcile_listing_number(title,"60/2026/NQ-HĐND"),"")
        self.assertTrue(unverified_listing_citation(title,"60/2026/NQ-HĐND"))
        self.assertEqual(extract_doc_info(title.removeprefix("Thông cáo báo chí ")),("Nghị quyết","60/2026/NQ-HĐND"))
