import unittest
from datetime import datetime
from scanner.normalizer import (
    canonicalize_url, extract_doc_info, classify_and_score,
    classify_document, document_identity, is_too_old, make_fingerprint, has_document_date, extract_central_references, document_type_from_number, issuer_from_document_number,
)

class NormalizerTests(unittest.TestCase):

    def test_actual_ct_pc_tax_dispatch_catalogue_issuer(self):
        from scanner.normalizer import resolve_document_agency
        number="10020/CT-PC"
        title="Công văn 10020/CT-PC 2026 của Cục Thuế về việc triển khai thực hiện Điều 9, Điều 11 và khoản 1 Điều 131 Luật Xử lý vi phạm hành chính"
        url="https://luatvietnam.vn/thue/cong-van-10020-ct-pc-2026-cua-cuc-thue-ve-trien-khai-dieu-9-11-va-khoan-1-dieu-131-luat-xu-ly-vi-pham-hanh-chinh-462703-d6.html"
        agency="LuatVietnam - Văn bản mới - Tìm nâng cao"
        row={"doc_number":number,"link":url,"issue_date":"2026-12-28"}
        self.assertEqual(resolve_document_agency(title,number,"Công văn",agency,evidence=row),("Cục Thuế","catalogue_title_slug"))
        self.assertFalse(issuer_from_document_number(number))
        for changed in ({**row,"link":url.replace("10020-ct-pc","10021-ct-pc")},
                        {**row,"link":url.replace("luatvietnam.vn","example.org")},
                        {**row,"link":url.replace("2026-cua","2025-cua")},
                        {**row,"issue_date":"2025-12-28"},{**row,"detail_identity_conflict":True},
                        {**row,"doc_number":"10021/CT-PC"}):
            self.assertEqual(resolve_document_agency(title,number,"Công văn",agency,evidence=changed)[0],agency)
        self.assertEqual(resolve_document_agency(title.replace("của Cục Thuế","của Thuế tỉnh Hà Nội"),number,"Công văn",agency,evidence=row)[0],agency)
        self.assertEqual(resolve_document_agency(title,number,"Công văn","Thuế tỉnh Hà Nội",evidence={**row,"header_evidence":True})[0],"Thuế tỉnh Hà Nội")

    def test_proposal_does_not_borrow_resolution_number(self):
        self.assertEqual(extract_doc_info("Tờ trình về việc sửa đổi Nghị quyết số 65/NQ-HĐND"),("Tờ trình",None))
        self.assertEqual(extract_doc_info("Tờ trình số 12/TTr-UBND về việc sửa đổi Nghị quyết số 65/NQ-HĐND"),("Tờ trình","12/TTR-UBND"))

    def test_signed_government_announcement_does_not_inherit_cited_party_conclusion(self):
        from scanner.normalizer import extract_government_announcement
        title="Chương trình hành động của Chính phủ phát triển công nghiệp vật liệu Việt Nam (Chinhphu.vn) - Thay mặt Chính phủ, Phó Thủ tướng Thường trực Phạm Gia Túc ký Nghị quyết số 424/NQ-CP ngày 23/12/2026 ban hành Chương trình hành động của Chính phủ thực hiện Kết luận số 83-KL/TW ngày 8/8/2026"
        self.assertEqual(extract_doc_info(title),("Nghị quyết","424/NQ-CP"))
        self.assertEqual(extract_government_announcement(title)["issue_date"],"2026-12-23")
        self.assertEqual(extract_government_announcement(title.replace("ký Nghị quyết","đề nghị ký Nghị quyết")),{})
        self.assertEqual(extract_government_announcement(title.replace("23/12/2026","31/11/2026")),{})
        self.assertEqual(extract_government_announcement("Phó Thủ tướng ký Nghị định số 424/2026/NĐ-CP ngày 27/11/2026")["doc_number"],"424/2026/NĐ-CP")

    def test_unstructured_dispatch_number_must_not_borrow_cited_decision(self):
        from scanner.normalizer import unverified_listing_citation
        title="Công văn triển khai thực hiện Quyết định số 122/2026/QĐ-UBND và chấn chỉnh việc cập nhật dữ liệu"
        self.assertTrue(unverified_listing_citation(title,"122/2026/QĐ-UBND"))
        self.assertFalse(unverified_listing_citation(title,"122/2026/QĐ-UBND",{"structured_number_evidence":True}))
        self.assertFalse(unverified_listing_citation("Công văn 122/UBND-VP triển khai quyết định","122/UBND-VP"))

    def test_local_rollout_title_is_not_the_cited_resolution(self):
        from scanner.normalizer import unverified_listing_citation, classify_for_delivery
        title="Triển khai thực hiện Nghị quyết số 47/2026/NQ-HĐND ngày 10/12/2026 của HĐND tỉnh Nghệ An quy định một số chính sách đối với công tác dân số"
        number="47/2026/NQ-HĐND"
        self.assertEqual(extract_doc_info(title),(None,None))
        self.assertTrue(unverified_listing_citation(title,number))
        self.assertEqual(classify_for_delivery(title,"Xã Quỳ Hợp","Nghị quyết",number,"Địa phương"),(False,96))
        self.assertFalse(unverified_listing_citation(title,"2473/UBND-VHXH"))
        self.assertFalse(unverified_listing_citation(title,number,{"structured_number_evidence":True}))
        self.assertEqual(extract_doc_info("Nghị quyết số 47/2026/NQ-HĐND quy định chính sách dân số"),("Nghị quyết",number))
        self.assertEqual(extract_doc_info("Công văn 2473/UBND-VHXH "+title),("Công văn","2473/UBND-VHXH"))
        self.assertEqual(extract_doc_info("Kế hoạch 90/KH-UBND "+title),("Kế hoạch","90/KH-UBND"))

    def test_infer_type_from_number_suffix_when_title_omits_type(self):
        cases = [
            ("Số 123/2026/NĐ-CP về chính sách thuế", "Nghị định", "123/2026/NĐ-CP"),
            ("Số 45/2026/TT-BTC về phí và lệ phí", "Thông tư", "45/2026/TT-BTC"),
            ("Số 18/2026/QĐ-UBND ban hành bảng giá đất", "Quyết định", "18/2026/QĐ-UBND"),
            ("Số 12/2026/NQ-HĐND về mức học phí", "Nghị quyết", "12/2026/NQ-HĐND"),
            ("Số 123-KL/TW về công tác xây dựng Đảng", "Kết luận", "123-KL/TW"),
        ]
        for title, expected_type, expected_number in cases:
            with self.subTest(title=title):
                self.assertEqual(extract_doc_info(title), (expected_type, expected_number))

    def test_extract_common_document_numbers(self):
        cases=[
            ("Nghị định 413/2026/NĐ-CP quy định về...","Nghị định","413/2026/NĐ-CP"),
            ("Nghị quyết 18-NQ/TW về một số vấn đề...","Nghị quyết","18-NQ/TW"),
            ("Quyết định 3538/QĐ-BYT về việc...","Quyết định","3538/QĐ-BYT"),
            ("Văn bản hợp nhất 113/2026/VBHN-TT-BNNMT","Văn bản hợp nhất","113/2026/VBHN-TT-BNNMT"),
            ("Công văn 1234/VPCP-KTTH về việc triển khai...","Công văn","1234/VPCP-KTTH"),
        ]
        for title,typ,num in cases:
            with self.subTest(title=title):
                self.assertEqual(extract_doc_info(title),(typ,num))

    def test_vietnamese_document_identifier_families(self):
        cases = [
            ("Luật số 30/2026/QH16 về Luật Luật sư", "Luật", "30/2026/QH16"),
            ("Nghị định số 414/2026/NĐ-CP quy định chi tiết", "Nghị định", "414/2026/NĐ-CP"),
            ("Thông tư số 74/2026/TT-BCT ngày 26/11/2026", "Thông tư", "74/2026/TT-BCT"),
            ("Nghị quyết 18-NQ/TW về công tác cán bộ", "Nghị quyết", "18-NQ/TW"),
            ("Quyết định 123/QĐ-TTg ngày 01/12/2026", "Quyết định", "123/QĐ-TTG"),
            ("Chỉ thị 12/CT-TTg về nhiệm vụ năm 2027", "Chỉ thị", "12/CT-TTG"),
            ("Kết luận 129-KL/TW về cơ sở dữ liệu quốc gia", "Kết luận", "129-KL/TW"),
            ("Công văn số 1234/VPCP-KTTH về việc triển khai", "Công văn", "1234/VPCP-KTTH"),
            ("Thông báo 123/TB-VPCP về kết luận cuộc họp", "Thông báo", "123/TB-VPCP"),
            ("Pháp lệnh số 01/2026/UBTVQH16", "Pháp lệnh", "01/2026/UBTVQH16"),
            ("Văn bản hợp nhất 12/VBHN-BTP", "Văn bản hợp nhất", "12/VBHN-BTP"),
        ]
        for title, expected_type, expected_number in cases:
            with self.subTest(title=title):
                self.assertEqual(extract_doc_info(title), (expected_type, expected_number))

    def test_date_is_never_extracted_as_document_number(self):
        self.assertEqual(extract_doc_info("Thông tư mới ngày 28/11/2026"), ("Thông tư", None))
        self.assertEqual(extract_doc_info("Quyết định 28/11/2026 về nội dung mới"), ("Quyết định", None))

    def test_news_headline_is_not_misclassified_as_a_document(self):
        self.assertEqual(extract_doc_info("Quy định mới về cơ cấu tổ chức của Bộ Xây dựng"), (None, None))
        self.assertNotEqual(extract_doc_info("Quy định mới về cơ cấu tổ chức của Bộ Xây dựng")[1], "Đang cập nhật")

    def test_law_title_without_number_remains_candidate_without_fake_number(self):
        self.assertEqual(extract_doc_info("Luật Luật sư 2026"), ("Luật", None))

    def test_fallback_document_number_pattern_is_valid(self):
        self.assertEqual(extract_doc_info("Kế hoạch triển khai thực hiện số 606/KH-UBND trên địa bàn"),
                         ("Kế hoạch","606/KH-UBND"))

    def test_phrase_phap_luat_is_not_misclassified_as_luat(self):
        title="Văn bản số 10582/SGDĐT-VP V/v hưởng ứng Cuộc thi trực tuyến tìm hiểu pháp luật"
        self.assertNotEqual(extract_doc_info(title)[0],"Luật")

    def test_luat_at_title_start_is_still_recognized(self):
        self.assertEqual(extract_doc_info("Luật số 12/2026/QH16 về ..."),
                         ("Luật","12/2026/QH16"))

    def test_official_letter_number_with_vv_is_classified_as_cong_van(self):
        title="Văn bản số 10582/SGDĐT-VP V/v hưởng ứng Cuộc thi trực tuyến tìm hiểu pháp luật"
        self.assertEqual(extract_doc_info(title),("Công văn","10582/SGDĐT-VP"))

    def test_explicit_dispatch_label_wins_over_ambiguous_ct_prefix(self):
        from scanner.normalizer import resolve_ambiguous_dispatch_type
        for number in ("9266/CT-QLNT", "9267/CT-QLNT"):
            title=f"Công văn {number} của Cục Thuế về hóa đơn điện tử"
            inferred=document_type_from_number(number)
            self.assertEqual(inferred,"Chỉ thị")
            actual=resolve_ambiguous_dispatch_type(title,number,inferred)
            self.assertEqual(actual,"Công văn")
            self.assertEqual(classify_document(title,"Cục Thuế",actual,number),"Công văn")

    def test_real_directive_and_mismatched_numbers_remain_unchanged(self):
        from scanner.normalizer import resolve_ambiguous_dispatch_type
        self.assertEqual(resolve_ambiguous_dispatch_type("Chỉ thị 12/CT-TTg về nhiệm vụ", "12/CT-TTG", "Chỉ thị"), "Chỉ thị")
        self.assertEqual(resolve_ambiguous_dispatch_type("Công văn 9266/CT-QLNT", "9267/CT-QLNT", "Chỉ thị"), "Chỉ thị")
        self.assertEqual(resolve_ambiguous_dispatch_type("Tin mới về Công văn 9266/CT-QLNT", "9266/CT-QLNT", "Chỉ thị"), "Chỉ thị")

    def test_reconcile_truncated_education_number_only_with_matching_title(self):
        from scanner.normalizer import reconcile_listing_number, normalize_document_number
        title="Thông tư số 101/2026/TT-BGDĐT sửa đổi chương trình giáo dục"
        self.assertEqual(reconcile_listing_number(title,"101/2026/TT-BGD"),"101/2026/TT-BGDĐT")
        self.assertEqual(reconcile_listing_number(title,"102/2026/TT-BGD"),"102/2026/TT-BGD")
        self.assertEqual(reconcile_listing_number(title,"101/2026/TT-BYT"),"101/2026/TT-BYT")
        self.assertEqual(reconcile_listing_number("Tin về "+title,"101/2026/TT-BGD"),"101/2026/TT-BGD")
        self.assertEqual(normalize_document_number("101/2026/TT-BGDDT"),"101/2026/TT-BGDĐT")
        self.assertEqual(normalize_document_number("101/2026/TT-BGDĐT"),"101/2026/TT-BGDĐT")

    def test_unicode_nfc_preserves_document_title(self):
        import unicodedata
        title="Thông tư số 101/2026/TT-BGDĐT"
        self.assertEqual(extract_doc_info(unicodedata.normalize("NFD",title)),("Thông tư","101/2026/TT-BGDĐT"))

    def test_reject_menu_links(self): self.assertEqual(extract_doc_info("Trang chủ"),(None,None))

    def test_canonical_url_removes_tracking(self):
        self.assertEqual(canonicalize_url("HTTPS://Example.com/path/?utm_source=x&fbclid=abc#top"),"https://example.com/path/")

    def test_central_document_is_kept(self):
        keep,score=classify_and_score("Nghị định 413/2026/NĐ-CP quy định...","Nguồn Chính phủ","Nghị định","413/2026/NĐ-CP","Văn Bản TW")
        self.assertTrue(keep); self.assertLess(score,20)

    def test_draft_separate(self):
        self.assertEqual(classify_document("Dự thảo Nghị định quy định về...","Cổng Bộ","Nghị định","", "https://example.gov.vn"),"Dự thảo")

    def test_party_document_recognized(self):
        self.assertEqual(classify_document("Nghị quyết 18-NQ/TW về ...","Nguồn","Nghị quyết","18-NQ/TW"),"Văn bản Đảng")

    def test_official_letter_has_own_category(self):
        self.assertEqual(classify_document("Công văn 1234/VPCP-KTTH về triển khai","Văn phòng Chính phủ","Công văn","1234/VPCP-KTTH"),"Công văn")

    def test_old_issue_date_wins_over_recent_repost_date(self):
        self.assertTrue(is_too_old("Quyết định ban hành ngày 01/01/2024", "12/QĐ-UBND", 60, "2026-11-17", now=datetime(2026,11,17)))

    def test_explicit_issue_date_overrides_old_source_publication_date(self):
        self.assertFalse(is_too_old(
            "Thông tư 12/2026/TT-BTC", "12/2026/TT-BTC", 60,
            "2026-01-01", now=datetime(2026,11,30), issue_date="2026-11-20"
        ))

    def test_missing_date_is_not_treated_as_verified_recent(self):
        self.assertFalse(has_document_date("Công văn 1234/VPCP-KTTH về việc triển khai",None))

    def test_title_issue_date_is_a_reliable_date(self):
        self.assertTrue(has_document_date("Quyết định ban hành ngày 10/11/2026",None))

    def test_recent_publication_date_used_when_issue_date_unknown(self):
        self.assertFalse(is_too_old("Công văn 1234/VPCP-KTTH về việc triển khai","1234/VPCP-KTTH",60,"2026-11-10",now=datetime(2026,11,17)))

    def test_recent_source_date_keeps_old_number_year(self):
        self.assertTrue(is_too_old("Nghị định 320/2025/NĐ-CP", "320/2025/NĐ-CP", 60,
                                   "2026-11-17", now=datetime(2026,11,17)))

    def test_undated_old_number_is_kept_for_manual_review(self):
        self.assertTrue(is_too_old("Nghị định 320/2025/NĐ-CP", "320/2025/NĐ-CP", 60,
                                   None, now=datetime(2026,11,17)))

    def test_document_with_known_old_issue_date_is_excluded(self):
        self.assertTrue(is_too_old("Nghị định ban hành ngày 01/01/2025", "320/2025/NĐ-CP", 60,
                                   "2026-11-17", now=datetime(2026,11,17)))

    def test_current_year_draft_amending_old_instrument_is_retained(self):
        self.assertFalse(is_too_old("Dự thảo Nghị định sửa đổi Nghị định 320/2025/NĐ-CP",
                                    "320/2025/NĐ-CP", 60, None, now=datetime(2026,11,17)))

    def test_older_document_year_is_excluded_even_if_recently_reposted(self):
        self.assertTrue(is_too_old("Nghị định 20/2020/NĐ-CP", "20/2020/NĐ-CP", 60,
                                   "2026-11-29", now=datetime(2026,11,30)))

    def test_current_year_amendment_of_old_instrument_is_retained(self):
        self.assertFalse(is_too_old("Nghị định 141/2026/NĐ-CP sửa đổi Nghị định 320/2025/NĐ-CP",
                                    "141/2026/NĐ-CP", 60, "2026-11-10", now=datetime(2026,11,17)))

    def test_age_filter_accepts_timezone_aware_scan_clock(self):
        from datetime import timezone, timedelta
        now = datetime(2026, 12, 1, 7, 0, tzinfo=timezone(timedelta(hours=7)))
        self.assertFalse(is_too_old(
            "Thông tư 75/2026/TT-BCT", "75/2026/TT-BCT", 60,
            "2026-11-28", now=now
        ))
        self.assertTrue(is_too_old(
            "Thông tư 75/2026/TT-BCT", "75/2026/TT-BCT", 60,
            "2026-09-01", now=now
        ))

    def test_draft_age_filter_accepts_timezone_aware_scan_clock(self):
        from datetime import timezone, timedelta
        now = datetime(2026, 12, 1, 7, 0, tzinfo=timezone(timedelta(hours=7)))
        self.assertFalse(is_too_old(
            "Dự thảo Thông tư sửa đổi quy định", "", 60,
            "2026-11-28", now=now
        ))

    def test_source_date_is_labelled_as_fallback(self):
        from scanner.normalizer import resolve_document_date
        date, basis = resolve_document_date("Công văn 1234/VPCP-KTTH", "2026-11-10")
        self.assertEqual(date.strftime("%Y-%m-%d"), "2026-11-10")
        self.assertEqual(basis, "source_posted_date")

    def test_unknown_date_has_no_fabricated_date(self):
        from scanner.normalizer import resolve_document_date
        date, basis = resolve_document_date("Công văn 1234/VPCP-KTTH", None)
        self.assertIsNone(date)
        self.assertEqual(basis, "unknown")


    def test_local_land_compensation_policy_is_kept(self):
        keep, score = classify_and_score(
            "Quyết định 12/2026/QĐ-UBND ban hành chính sách bồi thường, hỗ trợ khi thu hồi đất",
            "UBND tỉnh An Giang", "Quyết định", "12/2026/QĐ-UBND", "Văn Bản TW"
        )
        self.assertTrue(keep)
        self.assertEqual(score, 30)

    def test_local_land_price_table_is_kept(self):
        keep, _ = classify_and_score(
            "Quyết định ban hành bảng giá đất trên địa bàn tỉnh",
            "UBND tỉnh Đồng Nai", "Quyết định", "", "Địa phương"
        )
        self.assertTrue(keep)


    def test_numbered_local_policy_outside_selected_topics_is_excluded(self):
        keep, priority = classify_and_score(
            "Quyết định 18/2026/QĐ-UBND về việc ban hành quy chế phối hợp liên ngành",
            "UBND tỉnh An Giang", "Quyết định", "18/2026/QĐ-UBND", "Địa phương"
        )
        self.assertFalse(keep)

    def test_local_dispatch_citing_central_instrument_is_not_exported_as_original(self):
        keep, _ = classify_and_score(
            "Công văn 123/SNV-VP về việc triển khai Nghị định 45/2026/NĐ-CP",
            "Sở Nội vụ tỉnh Lâm Đồng", "Công văn", "123/SNV-VP", "Địa phương"
        )
        self.assertFalse(keep)



    def test_central_government_plan_reference_is_discovered(self):
        from scanner.normalizer import extract_central_references, is_local_central_rollout
        title = "V/v triển khai thực hiện Kế hoạch số 01/KH-TTg của Thủ tướng Chính phủ"
        self.assertEqual(extract_central_references(title), ["01/KH-TTG"])
        self.assertTrue(is_local_central_rollout(title, "Công văn", "123/SNV-VP"))

    def test_central_ministry_plan_is_discovered_from_local_rollout(self):
        from scanner.normalizer import extract_central_references, is_local_central_rollout
        title = "V/v triển khai Kế hoạch số 45/KH-BNV của Bộ Nội vụ"
        self.assertEqual(extract_central_references(title), ["45/KH-BNV"])
        self.assertTrue(is_local_central_rollout(title, "Công văn", "123/SNV-VP"))

    def test_local_provincial_plan_is_not_a_central_reference(self):
        from scanner.normalizer import extract_central_references, is_local_central_rollout
        title = "V/v triển khai thực hiện Kế hoạch số 439/KH-UBND của UBND tỉnh"
        self.assertEqual(extract_central_references(title), [])
        self.assertFalse(is_local_central_rollout(title, "Công văn", "123/SXD-VP"))

    def test_local_unrelated_rollout_of_provincial_plan_is_excluded(self):
        keep, _ = classify_and_score(
            "V/v triển khai thực hiện Kế hoạch số 439/KH-UBND về phòng chống hạn hán",
            "UBND xã Lý Sơn", "Công văn", "15543/VPUBND-KT", "Địa phương"
        )
        self.assertFalse(keep)

    def test_local_rollout_of_central_decree_is_excluded_from_local_rows(self):
        from scanner.normalizer import is_local_central_rollout
        title = "V/v triển khai thực hiện Nghị định 45/2026/NĐ-CP"
        self.assertTrue(is_local_central_rollout(title, "Công văn", "123/SNV-VP"))
        keep, _ = classify_and_score(
            title, "Sở Nội vụ tỉnh Lâm Đồng", "Công văn", "123/SNV-VP", "Địa phương"
        )
        self.assertFalse(keep)

    def test_local_flood_response_letter_is_excluded(self):
        keep, _ = classify_and_score(
            "V/v tập trung phòng, tránh, ứng phó mưa lớn, ngập lụt, lũ quét",
            "Sở Xây dựng Quảng Ngãi", "Công văn", "9124/SXD-KCHT", "Địa phương"
        )
        self.assertFalse(keep)


    def test_local_flood_letter_mentioning_roadside_land_is_not_misclassified(self):
        keep, _ = classify_and_score(
            "V/v tập trung phòng tránh sạt lở đất trên các tuyến đường và công trình",
            "Sở Xây dựng Quảng Ngãi", "Công văn", "9737/SXD-KCHT", "Địa phương"
        )
        self.assertFalse(keep)

    def test_local_selected_topics_match_as_complete_phrases(self):
        keep, _ = classify_and_score(
            "Quyết định về vị trí việc làm và phụ cấp đối với viên chức",
            "UBND tỉnh An Giang", "Quyết định", "18/2026/QĐ-UBND", "Địa phương"
        )
        self.assertTrue(keep)

    def test_local_invoice_policy_is_kept(self):
        keep, _ = classify_and_score(
            "Quyết định về quản lý hóa đơn, chứng từ trên địa bàn tỉnh",
            "UBND tỉnh An Giang", "Quyết định", "18/2026/QĐ-UBND", "Địa phương"
        )
        self.assertTrue(keep)

    def test_named_commune_education_asset_transfers_are_case_decisions(self):
        from scanner.normalizer import is_personal_or_one_off_document
        # Twelve exact documents written in the 29 December 09:12 scan.
        cases=[
            ("2897/QĐ-UBND", "QUYẾT ĐỊNH Điều chuyển tài sản công của đơn vị sự nghiệp giáo dục trên địa bàn xã Nà Bủng cho Trường Mầm non Nà Bủng quản lý, sử dụng (Giao UBND xã gửi QĐ đến Hiệu trưởng các Trường)"),
            ("2894/QĐ-UBND", "QUYẾT ĐỊNH Điều chuyển và chuyển đổi công năng sử dụng tài sản công của các đơn vị sự nghiệp giáo dục cho đơn vị trên địa bàn xã Thanh Nưa quản lý, sử dụng (Giao UBND xã gửi QĐ đến Giám đốc Trung tâm Dịch vụ tổng hợp xã Thanh Nưa, Hiệu trưởng Trường Mầm non Thanh Nưa)"),
            ("2903/QĐ-UBND", "Điều chuyển và chuyển đổi công năng sử dụng tài sản cơ sở nhà, đất của các đơn vị sự nghiệp giáo dục trên địa bàn xã Sín Thầu cho phòng Văn hóa - Xã hội xã Sín Thầu và Trung tâm Dịch vụ Tổng hợp xã Sín Thầu quản lý, sử dụng. (Giao UBND xã gửi QĐ đến Giám đốc Trung tâm Dịch vụ tổng hợp xã Sín Thầu,Hiệu trưởng các Trường: PTDTBT Tiểu học Sín Thầu, Mầm non Sín Thầu)"),
            ("2900/QĐ-UBND", "Giao tài sản công là các cơ sở nhà, đất cho các cơ sở Giáo dục công lập trên địa bàn phường Mường Lay quản lý, sử dụng (Giao UBND phường gửi QĐ đến Hiệutrưởng các trường)"),
            ("2904/QĐ-UBND", "Giao tài sản công là cơ sở nhà, đất cho các đơn vị sự nghiệp giáo dục trên địa bàn xã Mường Nhà quản lý, sử dụng (Giao UBND xã gửi QĐ đến Hiệu trưởng các trường)"),
            ("2905/QĐ-UBND", "Giao tài sản công là cơ sở nhà, đất cho các đơn vị sự nghiệp giáo dục trên địa bàn xã Mường Tùng quản lý quản lý, sử dụng (Giao UBND xã gửi QĐ đến Hiệu trưởng các trường)"),
            ("2890/QĐ-UBND", "Giao tài sản công là cơ sở nhà, đất cho các đơn vị sự nghiệp giáo dục trên địa bàn xã Nậm Kè quản lý, sử dụng CHỦ TỊCH ỦY BAN NHÂN DÂN TỈNH ĐIỆN BIÊN"),
            ("2898/QĐ-UBND", "Giao tài sản công là cơ sở nhà, đất cho các đơn vị sự nghiệp giáo dục trên địa bàn xã Sáng Nhè quản lý, sử dụng (Giao UBND xã gửi QĐ đến Hiệu trưởng các trường)"),
            ("2892/QĐ-UBND", "Giao tài sản công là cơ sở nhà, đất cho các đơn vị sự nghiệp giáo dục trên địa bàn xã Sín Thầu quản lý, sử dụng CHỦ TỊCH ỦY BAN NHÂN DÂN TỈNH ĐIỆN BIÊN"),
            ("2902/QĐ-UBND", "Giao tài sản công là cơ sở nhà, đất cho các đơn vị sự nghiệp giáo dục trên địa bàn xã Tuần Giáo quản lý quản lý, sử dụng (Giao UBND xã gửi QĐ đến Hiệu trưởng các trường)"),
            ("2891/QĐ-UBND", "Giao tài sản công là cơ sở nhà, đất của các đơn vị sự nghiệp giáo dục công lập trên địa bàn xã Chiềng Sinh quản lý, sử dụng CHỦ TỊCH ỦY BAN NHÂN DÂN TỈNH ĐIỆN BIÊN"),
            ("2895/QĐ-UBND", "QUYẾT ĐỊNH Giao tài sản công là các cơ sở nhà, đất sự nghiệp giáo dục cho các đơn vị trên địa bàn xã Thanh Yên quản lý, sử dụng (Giao UBND xã gửi QĐ đến Hiệu trưởng các trường)"),
        ]
        for number,title in cases:
            with self.subTest(number=number):
                self.assertTrue(is_personal_or_one_off_document(title,"Quyết định",number))
                keep,_=classify_and_score(title,"UBND tỉnh Điện Biên","Quyết định",number,"Địa phương")
                self.assertFalse(keep)

    def test_education_asset_rule_preserves_general_policy_and_unknown_scope(self):
        from scanner.normalizer import is_personal_or_one_off_document
        for number,title in (
            ("2880/QĐ-UBND","Chấp thuận điều chỉnh tài liệu giáo dục địa phương tỉnh Điện Biên từ lớp 1 đến lớp 12"),
            ("12/2026/QĐ-UBND","Quy định việc giao tài sản công là cơ sở nhà, đất cho các cơ sở giáo dục công lập quản lý, sử dụng"),
            ("2890/QĐ-UBND","Quy định trình tự giao tài sản công là cơ sở nhà, đất của các đơn vị sự nghiệp giáo dục trên địa bàn xã Nậm Kè quản lý, sử dụng"),
            ("2890/QĐ-UBND","Giao tài sản công là cơ sở nhà, đất cho các đơn vị sự nghiệp giáo dục trên địa bàn tỉnh Điện Biên quản lý, sử dụng"),
            ("2890/QĐ-UBND","Giao tài sản công là cơ sở nhà, đất cho các đơn vị sự nghiệp giáo dục trên địa bàn các xã quản lý, sử dụng"),
            ("2890/QĐ-UBND","Giao tài sản công là cơ sở nhà, đất cho các đơn vị sự nghiệp giáo dục trên địa bàn xã có khó khăn quản lý, sử dụng"),
            ("","Giao tài sản công là cơ sở nhà, đất cho các đơn vị sự nghiệp giáo dục trên địa bàn xã Mường Tùng quản lý, sử dụng"),
            ("2890/QĐ-BGDĐT","Giao tài sản công là cơ sở nhà, đất cho các đơn vị sự nghiệp giáo dục trên địa bàn xã Mường Tùng quản lý, sử dụng"),
        ):
            with self.subTest(number=number,title=title):
                self.assertFalse(is_personal_or_one_off_document(title,"Quyết định",number))

    def test_local_personal_land_recovery_is_excluded(self):
        keep, _ = classify_and_score(
            "Quyết định thu hồi đất của hộ ông Nguyễn Văn A để thực hiện dự án",
            "UBND tỉnh An Giang", "Quyết định", "12/QĐ-UBND", "Địa phương"
        )
        self.assertFalse(keep)


    def test_individual_salary_and_manager_transfer_records_rejected(self):
        from scanner.normalizer import classify_for_delivery
        examples=[
            ("Quyết định nâng bậc lương thường xuyên đối với viên chức giữ ngạch Trợ giúp viên pháp lý hạng II (Bùi Thị Hạnh)", "Quyết định", "", "Sở Tư pháp Lâm Đồng"),
            ("Về việc nâng bậc lương thường xuyên đối với viên chức (ông Đặng Thái Sơn, Hiệu trưởng Trường Đại học Hà Tĩnh)", "Quyết định", "3019/QĐ-UBND", "UBND tỉnh Hà Tĩnh"),
            ("V/v nâng bậc lương thường xuyên đối với ông Trần Văn Lườm, Phó Giám đốc Sở Y tế", "Quyết định", "09/QĐ-UBND-TCCB", "UBND tỉnh Đồng Tháp"),
            ("Về việc luân chuyển đối với viên chức quản lý CHỦ TỊCH ỦY BAN NHÂN DÂN TỈNH ĐẮK LẮK", "Quyết định", "4025/QĐ-UBND", "UBND tỉnh Đắk Lắk"),
            ("Thông báo trường hợp không đủ điều kiện nâng bậc lương trước thời hạn do lập thành tích xuất sắc năm 2026. Bệnh viện Đa khoa Bình Thuận", "Thông báo", "", "Sở Y tế Lâm Đồng"),
        ]
        for title,kind,number,agency in examples:
            with self.subTest(title=title):
                keep,score=classify_for_delivery(title,agency,kind,number,"Địa phương",
                    issue_date="2026-12-23",evidence={"structured_number_evidence":True,"structured_issue_date_evidence":True})
                self.assertFalse(keep)
                self.assertEqual(score,98)

    def test_general_salary_and_appointment_rules_remain_collectable(self):
        examples=[
            "Quyết định 1890/QĐ-KTNN 2026 về việc ban hành quy định nâng bậc lương trước thời hạn đối với công chức, viên chức và người lao động lập thành tích xuất sắc",
            "Quyết định 2930/QĐ-CHK 2026 về quy chế xét nâng bậc lương thường xuyên, nâng phụ cấp thâm niên vượt khung và nâng bậc lương trước thời hạn đối với công chức, viên chức và người lao động thuộc Cục Hàng không Việt Nam",
            "Quyết định quy định việc luân chuyển đối với viên chức quản lý",
            "Quyết định hướng dẫn nâng bậc lương với công chức (Bộ Nội vụ)",
        ]
        for title in examples:
            with self.subTest(title=title):
                self.assertTrue(classify_and_score(title,"UBND tỉnh Lâm Đồng","Quyết định","","Địa phương")[0])

    def test_requested_local_public_policy_fields_are_kept_without_broad_keywords(self):
        examples=[
            "Quy định mức chi hỗ trợ người dân trong công tác phòng cháy, chữa cháy",
            "Quy định mức thu phí sử dụng công trình kết cấu hạ tầng",
            "Quy định quy trình lựa chọn nhà thầu",
            "Ban hành Quy định phân cấp, phân công, phân giao trách nhiệm một số nội dung công tác quản lý nhà nước trong lĩnh vực xây dựng trên địa bàn tỉnh Nghệ An",
            "Quy định chính sách hỗ trợ người chấp hành xong hình phạt tù",
            "Quy định quản lý vận tải trên địa bàn tỉnh",
        ]
        for title in examples:
            with self.subTest(title=title):
                self.assertTrue(classify_and_score(title,"UBND tỉnh Nghệ An","Quyết định","86/2026/QĐ-UBND","Địa phương")[0])
        self.assertFalse(classify_and_score("Thông báo kinh phí tổ chức lễ hội", "UBND tỉnh Nghệ An","Thông báo","","Địa phương")[0])
        self.assertFalse(classify_and_score("Quyết định phê duyệt kết quả lựa chọn nhà thầu gói thầu A", "UBND tỉnh Nghệ An","Quyết định","","Địa phương")[0])

    def test_local_individual_award_is_excluded(self):
        keep, _ = classify_and_score(
            "Quyết định về việc khen thưởng cho các cá nhân có thành tích",
            "UBND tỉnh An Giang", "Quyết định", "", "Địa phương"
        )
        self.assertFalse(keep)

    def test_local_individual_fine_is_excluded(self):
        keep, _ = classify_and_score(
            "Quyết định xử phạt vi phạm hành chính đối với Công ty ABC",
            "UBND tỉnh An Giang", "Quyết định", "", "Địa phương"
        )
        self.assertFalse(keep)

    def test_local_individual_certificate_is_excluded(self):
        keep, _ = classify_and_score(
            "Quyết định cấp chứng chỉ hành nghề cho ông Nguyễn Văn A",
            "Sở Y tế tỉnh An Giang", "Quyết định", "", "Địa phương"
        )
        self.assertFalse(keep)

    def test_local_unrelated_administrative_decision_is_excluded(self):
        keep, _ = classify_and_score(
            "Quyết định phê duyệt kết quả tuyển chọn một cá nhân",
            "UBND tỉnh An Giang", "Quyết định", "", "Địa phương"
        )
        self.assertFalse(keep)

    def test_mislabelled_local_source_is_still_filtered(self):
        keep, _ = classify_and_score(
            "Quyết định khen thưởng tập thể",
            "Sở Nội vụ Gia Lai", "Quyết định", "", "Văn Bản TW"
        )
        self.assertFalse(keep)


    def test_central_general_reward_policy_is_not_excluded(self):
        keep, _ = classify_and_score(
            "Nghị định quy định chính sách thi đua, khen thưởng đối với cán bộ, công chức",
            "Chính phủ", "Nghị định", "99/2026/NĐ-CP", "Văn Bản TW"
        )
        self.assertTrue(keep)

    def test_central_rule_on_administrative_penalties_is_kept(self):
        keep, _ = classify_and_score(
            "Nghị định quy định xử phạt vi phạm hành chính trong lĩnh vực thuế",
            "Chính phủ", "Nghị định", "99/2026/NĐ-CP", "Văn Bản TW"
        )
        self.assertTrue(keep)

    def test_local_health_and_education_policy_are_kept(self):
        health = classify_and_score("Quyết định về chính sách hỗ trợ viện phí", "UBND tỉnh", "Quyết định", "", "Địa phương")[0]
        education = classify_and_score("Nghị quyết về mức học phí năm học mới", "HĐND tỉnh", "Nghị quyết", "", "Địa phương")[0]
        self.assertTrue(health)
        self.assertTrue(education)


    def test_central_instrument_found_on_local_portal_is_kept(self):
        keep, score = classify_and_score(
            "Nghị định 23/2026/NĐ-CP quy định về chính sách thuế",
            "Đoàn ĐBQH và HĐND tỉnh Ninh Bình", "Nghị định", "23/2026/NĐ-CP", "Địa phương"
        )
        self.assertTrue(keep)
        self.assertNotEqual(score, 30)

    def test_local_individual_land_certificate_is_excluded(self):
        keep, _ = classify_and_score(
            "Quyết định cấp giấy chứng nhận quyền sử dụng đất cho ông Nguyễn Văn A",
            "UBND tỉnh An Giang", "Quyết định", "", "Địa phương"
        )
        self.assertFalse(keep)

    def test_fingerprint_is_stable(self):
        self.assertEqual(make_fingerprint("12/2026/QĐ-UBND","Quyết định 12/2026/QĐ-UBND"),make_fingerprint("12/2026/QĐ-UBND","Quyết định 12/2026/QĐ-UBND"))

    def test_central_issuer_uses_own_title_not_publisher(self):
        from scanner.normalizer import resolve_document_agency
        title="Thông tư 101/2026/TT-BGDĐT sửa đổi chương trình giáo dục"
        number="101/2026/TT-BGDĐT"
        agency,basis=resolve_document_agency(title,number,"Thông tư","Sở Giáo dục tỉnh Đồng Nai")
        self.assertEqual((agency,basis),("Bộ Giáo dục và Đào tạo","document_number"))
        self.assertEqual(document_identity(number,title,agency,"https://a.gov.vn/doc"),document_identity(number,title,"Bộ Giáo dục và Đào tạo","https://b.gov.vn/doc"))
        self.assertEqual(resolve_document_agency("Triển khai "+title,number,"Thông tư","Sở Giáo dục tỉnh Đồng Nai")[1],"unverified_source_or_agency")

    def test_party_decision_own_issuer_not_quoted_or_publisher(self):
        from scanner.normalizer import resolve_document_agency
        number="806-QĐ/BTCTW"
        title="Quyết định 806-QĐ/BTCTW của Ban Tổ chức Ban Chấp hành Trung ương về việc sửa đổi thủ tục hành chính của Đảng thuộc phạm vi chức năng quản lý của Ban Tổ chức Trung ương"
        source="LuatVietnam - Văn bản mới - Văn bản của Đảng"
        self.assertEqual(extract_doc_info(title),("Quyết định",number))
        self.assertEqual(document_type_from_number(number),"Quyết định")
        self.assertEqual(resolve_document_agency(title,number,"Quyết định",source),
                         ("Ban Tổ chức Trung ương","explicit_title_issuer"))
        for bad in ("Triển khai "+title,"Quyết định 99/QĐ-UBND về thực hiện "+title,"Dự thảo "+title,
                    "Quyết định 806-QĐ/BTCTW về việc giao Ban Tổ chức Trung ương"):
            self.assertEqual(resolve_document_agency(bad,number,"Quyết định",source)[0],source)
        self.assertEqual(resolve_document_agency(title,number,"Quyết định","Bộ Nội vụ",
                         evidence={"structured_agency_evidence":True,"structured_number_evidence":True})[0],"Bộ Nội vụ")

    def test_customs_current_decision_series_resolves_only_own_number(self):
        from scanner.normalizer import resolve_document_agency
        title="Quyết định 2077/QĐ-CHQ của Cục Hải quan về việc thay đổi chức danh lãnh đạo, quản lý"
        source="LuatVietnam - Văn bản mới"
        n="2077/QĐ-CHQ"
        self.assertEqual(resolve_document_agency(title,n,"Quyết định",source),
                         ("Cục Hải quan","document_number"))
        compact="Quyết định 2054/QĐ-CHQ 2026 quy định Văn phòng, Phòng, Đội và Hải quan cửa khẩu"
        self.assertEqual(resolve_document_agency(compact,"2054/QĐ-CHQ","Quyết định",source)[0],"Cục Hải quan")
        self.assertEqual(issuer_from_document_number("748/QĐ-CHQ"),"Cục Hải quan")
        self.assertEqual(issuer_from_document_number("3014/QĐ-TCHQ"),"Tổng cục Hải quan")
        self.assertEqual(issuer_from_document_number("11867/CHQ-PC"),"")
        for cited in ("Triển khai "+title,
                      "Quyết định 99/QĐ-UBND về việc thực hiện "+title,
                      "Dự thảo "+title):
            self.assertEqual(resolve_document_agency(cited,n,"Quyết định",source)[0],source)
        self.assertEqual(document_identity(n,title,source,"https://a.gov.vn/x"),
                         document_identity(n,title,"Cục Hải quan","https://b.gov.vn/y"))
        self.assertEqual(classify_document(title,"Cục Hải quan","Quyết định",n),"Văn bản khác")

    def test_hanoi_service_center_exact_issuer_and_local_category(self):
        from scanner.normalizer import resolve_document_agency
        source="LuatVietnam - Văn bản mới"
        n="1451/QĐ-TTPVHCC"
        title=("Quyết định 1451/QĐ-TTPVHCC của Trung tâm Phục vụ hành chính công Thành phố Hà Nội "
               "về việc phê duyệt quy trình nội bộ giải quyết thủ tục hành chính lĩnh vực Giáo dục và đào tạo")
        agency,basis=resolve_document_agency(title,n,"Quyết định",source)
        self.assertEqual((agency,basis),("Trung tâm Phục vụ hành chính công Thành phố Hà Nội","explicit_title_issuer"))
        self.assertEqual(classify_document(title,agency,"Quyết định",n),"Văn bản địa phương")
        # This narrow normalization does not rewrite the existing identity
        # scheme or allow a known record to be resent under a different key.
        self.assertEqual(document_identity(n,title,source,"https://a.gov.vn/x"),
                         document_identity(n,title,agency,"https://b.gov.vn/y"))
        for unrelated in (
            title.replace("Thành phố Hà Nội","tỉnh Hà Tĩnh"),
            "Quyết định 1451/QĐ-TTPVHCC về việc công bố thủ tục tại Trung tâm Phục vụ hành chính công Thành phố Hà Nội",
            title.replace("1451/QĐ-TTPVHCC","1452/QĐ-TTPVHCC"),
            "Dự thảo "+title,
            title.replace("Trung tâm Phục vụ hành chính công","Ủy ban nhân dân"),
        ):
            self.assertEqual(resolve_document_agency(unrelated,n,"Quyết định",source)[0],source)
        self.assertEqual(resolve_document_agency(title,n,"Quyết định","UBND Thành phố Hà Nội",
                         evidence={"date_source":"document_first_page"}),("UBND Thành phố Hà Nội","document_header"))
        self.assertEqual(resolve_document_agency(
            title.replace("1451/QĐ-TTPVHCC","1451/QĐ-TTPVHCC 2026"),n,"Quyết định",source)[0],agency)

    def test_issuer_from_header_and_structured_row_but_not_draft(self):
        from scanner.normalizer import resolve_document_agency
        self.assertEqual(resolve_document_agency("Quy định mới","35/2026/TT-BVHTTDL","Thông tư","Nguồn",evidence={"structured_number_evidence":True,"structured_issue_date_evidence":True})[0],"Bộ Văn hóa, Thể thao và Du lịch")
        self.assertEqual(resolve_document_agency("Về học phí","12/2026/QĐ-UBND","Quyết định","UBND tỉnh Đồng Nai",evidence={"date_source":"document_first_page"}),("UBND tỉnh Đồng Nai","document_header"))
        self.assertEqual(resolve_document_agency("Dự thảo Thông tư 101/2026/TT-BGDĐT","101/2026/TT-BGDĐT","Thông tư","Nguồn",evidence={"structured_number_evidence":True,"structured_issue_date_evidence":True}),("Nguồn","unverified_source_or_agency"))

    def test_central_reference_does_not_cut_issuer_suffix(self):
        from scanner.normalizer import extract_central_references
        self.assertEqual(extract_central_references("Thông tư 101/2026/TT-BGDĐT-XYZ"),[])
        self.assertEqual(extract_central_references("Thông tư 101/2026/TT-BGDĐT, sửa đổi"),["101/2026/TT-BGDĐT"])

    def test_same_number_different_issuer_not_same_key(self):
        a=document_identity("12/2026/QĐ-UBND","Quyết định 12/2026/QĐ-UBND","", "https://a.vn")
        b=document_identity("12/2026/QĐ-STC","Quyết định 12/2026/QĐ-STC","", "https://b.vn")
        self.assertNotEqual(a,b)

    def test_same_local_number_different_provinces_not_same_key(self):
        a=document_identity("12/2026/QĐ-UBND","Quyết định 12/2026/QĐ-UBND của UBND tỉnh An Giang","", "https://a.vn")
        b=document_identity("12/2026/QĐ-UBND","Quyết định 12/2026/QĐ-UBND của UBND tỉnh Đồng Nai","", "https://b.vn")
        self.assertNotEqual(a,b)

    def test_local_number_without_locality_keeps_different_sources_separate(self):
        a=document_identity("12/2026/QĐ-UBND","Quyết định 12/2026/QĐ-UBND","UBND","https://a.vn")
        b=document_identity("12/2026/QĐ-UBND","Quyết định 12/2026/QĐ-UBND","UBND","https://b.vn")
        self.assertNotEqual(a,b)


    def test_official_letter_number_without_type_prefix_is_recognized(self):
        self.assertEqual(extract_doc_info("11560/VPCP-CN 11/11/2026"),
                         ("Công văn", "11560/VPCP-CN"))

    def test_date_like_fragment_is_not_used_as_document_identity(self):
        a=document_identity("11/2026","11560/VPCP-CN 11/11/2026","Văn phòng Chính phủ","https://a.gov.vn/doc/1")
        b=document_identity("11/2026","11627/VPCP-CN 12/11/2026","Văn phòng Chính phủ","https://a.gov.vn/doc/2")
        self.assertNotEqual(a,b)

    def test_same_local_number_from_different_agencies_is_not_merged(self):
        a=document_identity("12/2026/QĐ-UBND","Quyết định 12/2026/QĐ-UBND","UBND tỉnh An Giang","https://a.gov.vn/doc")
        b=document_identity("12/2026/QĐ-UBND","Quyết định 12/2026/QĐ-UBND","UBND tỉnh Đồng Nai","https://b.gov.vn/doc")
        self.assertNotEqual(a,b)


    def test_government_resolution_is_classified_as_legal_normative_document(self):
        self.assertEqual(
            classify_document(
                "Nghị quyết 01/2026/NQ-CP về nhiệm vụ, giải pháp",
                "Chính phủ", "Nghị quyết", "01/2026/NQ-CP"
            ),
            "Văn bản quy phạm pháp luật"
        )

    def test_local_hdn_d_resolution_is_classified_as_legal_normative_document(self):
        title = "Nghị quyết 12/2026/NQ-HĐND quy định mức học phí"
        self.assertEqual(
            classify_document(title, "HĐND tỉnh An Giang", "Nghị quyết", "12/2026/NQ-HĐND"),
            "Văn bản quy phạm pháp luật"
        )
        keep, _ = classify_and_score(
            title, "HĐND tỉnh An Giang", "Nghị quyết", "12/2026/NQ-HĐND", "Địa phương"
        )
        self.assertTrue(keep)

    def test_party_resolution_remains_party_document(self):
        self.assertEqual(
            classify_document("Nghị quyết 18-NQ/TW về công tác xây dựng Đảng",
                              "Ban Chấp hành Trung ương", "Nghị quyết", "18-NQ/TW"),
            "Văn bản Đảng"
        )



    def test_local_rollout_dispatch_citing_central_decree_is_excluded(self):
        title = "Công văn số 123/SNV-VP về việc triển khai Nghị định 45/2026/NĐ-CP về chính sách hỗ trợ người dân trong lĩnh vực đất đai"
        doc_type, number = extract_doc_info(title)
        self.assertEqual((doc_type, number), ("Công văn", "123/SNV-VP"))
        keep, _ = classify_and_score(
            title, "Sở Nội vụ Lâm Đồng", doc_type, number, "Địa phương"
        )
        self.assertFalse(keep)

    def test_local_hot_topic_dispatch_without_central_rollout_can_be_kept(self):
        title = "Công văn về việc rà soát, tháo gỡ khó khăn trong cấp giấy chứng nhận quyền sử dụng đất"
        keep, _ = classify_and_score(
            title, "Sở Tài nguyên và Môi trường Lâm Đồng", "Công văn", "", "Địa phương"
        )
        self.assertTrue(keep)

    def test_local_direct_central_decree_is_kept_as_original_instrument(self):
        title = "Nghị định 45/2026/NĐ-CP quy định về chính sách đất đai"
        keep, score = classify_and_score(
            title, "Sở Tư pháp Lâm Đồng", "Nghị định", "45/2026/NĐ-CP", "Địa phương"
        )
        self.assertTrue(keep)
        self.assertEqual(score, 10)

    def test_local_cited_decree_without_original_document_title_is_not_promoted(self):
        title = "Công văn hướng dẫn triển khai Nghị định 45/2026/NĐ-CP về chính sách đất đai"
        keep, _ = classify_and_score(
            title, "Sở Nội vụ Lâm Đồng", "Công văn", "", "Địa phương"
        )
        self.assertFalse(keep)

    def test_local_individual_company_permit_amendment_is_excluded(self):
        title = "Quyết định điều chỉnh giấy phép hoạt động cho Công ty ABC"
        keep, _ = classify_and_score(
            title, "Sở Y tế Lâm Đồng", "Quyết định", "123/QĐ-SYT", "Địa phương"
        )
        self.assertFalse(keep)

    def test_local_individual_permit_revocation_is_excluded(self):
        title = "Quyết định thu hồi giấy phép hoạt động đối với Doanh nghiệp ABC"
        keep, _ = classify_and_score(
            title, "Sở Xây dựng Lâm Đồng", "Quyết định", "123/QĐ-SXD", "Địa phương"
        )
        self.assertFalse(keep)

    def test_named_emergency_social_care_placement_is_case_specific(self):
        from scanner.normalizer import classify_for_delivery
        for title in (
            "Về việc đề nghị tiếp nhận đối tượng cần bảo vệ khẩn cấp vào cơ sở trợ giúp xã hội đối với em Nguyễn Văn A",
            "Tờ trình 4170/TTR-UBND V/v đề nghị tiếp nhận đối tượng cần bảo vệ khẩn cấp vào cơ sở trợ giúp xã hội cho bà Trần Thị B",
        ):
            with self.subTest(title=title):
                self.assertEqual(classify_for_delivery(title, "Ủy ban nhân dân", "Tờ trình",
                                                      "4170/TTR-UBND", "Địa phương"), (False, 98))

    def test_emergency_social_care_policy_is_not_a_named_case(self):
        from scanner.normalizer import is_personal_or_one_off_document
        for title, kind, number in (
            ("Tờ trình dự thảo quy định về tiếp nhận đối tượng cần bảo vệ khẩn cấp vào cơ sở trợ giúp xã hội", "Tờ trình", "4170/TTR-UBND"),
            ("Về việc đề nghị tiếp nhận đối tượng cần bảo vệ khẩn cấp vào cơ sở trợ giúp xã hội đối với em nhỏ gặp khó khăn", "Tờ trình", "4170/TTR-UBND"),
            ("Về việc đề nghị tiếp nhận đối tượng cần bảo vệ khẩn cấp vào cơ sở trợ giúp xã hội", "Tờ trình", "4170/TTR-UBND"),
            ("Về việc đề nghị tiếp nhận đối tượng cần bảo vệ khẩn cấp vào cơ sở trợ giúp xã hội đối với em Nguyễn Văn A", "Tờ trình", "123/TTR-SYT"),
            ("Quy định về đối tượng cần bảo vệ khẩn cấp tại cơ sở trợ giúp xã hội", "Văn bản hợp nhất", "25/2026/VBHN-TT-BYT"),
        ):
            with self.subTest(title=title):
                self.assertFalse(is_personal_or_one_off_document(title, kind, number))

    def test_named_clinical_practice_verification_is_case_specific(self):
        for title in (
            "xác minh thông tin hành nghề khám bệnh, chữa bệnh của ông Nguyễn Văn A",
            "Công văn 11007/SYT-NVY V/v xác minh thông tin hành nghề khám bệnh, chữa bệnh Ông Trần Văn B",
            "xác minh thông tin hành nghề khám bệnh, chữa bệnh của bà Lê Thị C",
        ):
            with self.subTest(title=title):
                self.assertEqual(classify_and_score(title, "Sở Y tế Lâm Đồng", "Công văn",
                                                  "11007/SYT-NVY", "Địa phương"), (False, 98))

    def test_named_private_clinic_technical_approval_is_case_specific(self):
        title = ("Quyết định Phê duyệt Danh mục kỹ thuật cho phép thực hiện tại "
                 "Phòng khám Đa khoa Minh Họa thuộc Công ty Cổ phần Phòng khám Minh Họa")
        self.assertEqual(classify_and_score(title, "Sở Y tế Lâm Đồng", "Quyết định",
                                          "2037/QĐ-SYT", "Địa phương"), (False, 98))

    def test_health_case_gate_preserves_general_and_opaque_headings(self):
        from scanner.normalizer import is_personal_or_one_off_document
        for title, kind, number in (
            ("Quy định quy trình xác minh thông tin hành nghề khám bệnh, chữa bệnh", "Quyết định", "100/QĐ-SYT"),
            ("xác minh thông tin hành nghề khám bệnh, chữa bệnh", "Công văn", "11009/SYT-NVY"),
            ("xác minh thông tin hành nghề khám bệnh, chữa bệnh của các cơ sở y tế", "Công văn", "11009/SYT-NVY"),
            ("xác minh thông tin hành nghề khám bệnh, chữa bệnh của ông Nguyễn Văn A", "Công văn", "123/BYT-KCB"),
            ("Quyết định phê duyệt danh mục kỹ thuật cho phép thực hiện tại các cơ sở khám bệnh, chữa bệnh", "Quyết định", "2037/QĐ-SYT"),
            ("Quyết định quy định danh mục kỹ thuật tại phòng khám đa khoa thuộc công ty", "Quyết định", "2037/QĐ-SYT"),
            ("Quyết định phê duyệt danh mục kỹ thuật cho phép thực hiện tại Phòng khám Đa khoa Minh Họa", "Quyết định", "2037/QĐ-SYT"),
            ("Quyết định phê duyệt giá dịch vụ khám bệnh, chữa bệnh tại các cơ sở y tế", "Quyết định", "2040/QĐ-SYT"),
        ):
            with self.subTest(title=title):
                self.assertFalse(is_personal_or_one_off_document(title, kind, number))

    def test_single_registration_center_acting_director_excluded(self):
        title = "Về việc giao quyền Giám đốc Trung tâm đăng kiểm 82.01.S GIÁM ĐỐC SỞ XÂY DỰNG TỈNH QUẢNG NGÃI"
        keep, priority = classify_and_score(title, "Sở Xây dựng tỉnh Quảng Ngãi", "Quyết định", "1636/QĐ-SXD", "Địa phương")
        self.assertFalse(keep)
        self.assertEqual(priority, 98)

    def test_registration_center_general_delegation_stays_eligible_for_review(self):
        from scanner.normalizer import is_personal_or_one_off_document
        self.assertFalse(is_personal_or_one_off_document(
            "Quyết định quy định về giao quyền Giám đốc Trung tâm đăng kiểm trong quản lý giao thông", "Quyết định"))
        self.assertFalse(is_personal_or_one_off_document(
            "Quyết định về giao quyền Giám đốc Trung tâm đăng kiểm", "Quyết định"))

    def test_vehicle_plate_specific_revocation_excluded(self):
        title = "Quyết định Về việc thu hồi phù hiệu xe ô tô không còn kinh doanh vận tải 72A32042 50E02271"
        keep, priority = classify_and_score(
            title, "Sở Xây dựng tỉnh Quảng Ngãi", "Quyết định", "1742/QĐ-SXD", "Địa phương"
        )
        self.assertFalse(keep)
        self.assertEqual(priority, 98)

    def test_general_transport_permit_rule_not_case_filter(self):
        from scanner.normalizer import is_personal_or_one_off_document
        self.assertFalse(is_personal_or_one_off_document(
            "Quyết định quy định trình tự thu hồi phù hiệu xe ô tô kinh doanh vận tải", "Quyết định"))
        self.assertFalse(is_personal_or_one_off_document(
            "Quyết định về thu hồi phù hiệu xe ô tô kinh doanh vận tải", "Quyết định"))

    def test_local_resolution_on_broad_education_policy_is_kept(self):
        title = "Nghị quyết quy định mức học phí đối với cơ sở giáo dục công lập"
        keep, _ = classify_and_score(
            title, "HĐND tỉnh Lâm Đồng", "Nghị quyết", "12/2026/NQ-HĐND", "Địa phương"
        )
        self.assertTrue(keep)



    def test_local_dispatch_without_own_number_is_not_misread_as_cited_decree(self):
        title = "Công văn hướng dẫn triển khai Nghị định 45/2026/NĐ-CP về đất đai"
        self.assertEqual(extract_doc_info(title), ("Công văn", None))
        keep, _ = classify_and_score(
            title, "Sở Tư pháp Lâm Đồng", "Công văn", "Đang cập nhật", "Địa phương"
        )
        self.assertFalse(keep)



    def test_local_announcement_rolling_out_central_decree_is_excluded(self):
        title = "Thông báo triển khai Nghị định 45/2026/NĐ-CP về chính sách đất đai"
        keep, _ = classify_and_score(
            title, "Sở Nội vụ Lâm Đồng", "Thông báo", "Đang cập nhật", "Địa phương"
        )
        self.assertFalse(keep)

    def test_central_national_assembly_resolution_is_recognized_on_local_portal(self):
        title = "Nghị quyết 12/2026/NQ-QH16 về chính sách giáo dục"
        keep, score = classify_and_score(
            title, "Sở Giáo dục và Đào tạo Lâm Đồng", "Nghị quyết",
            "12/2026/NQ-QH16", "Địa phương"
        )
        self.assertTrue(keep)
        self.assertEqual(score, 10)

    def test_local_company_certificate_case_is_excluded(self):
        title = "Quyết định cấp giấy chứng nhận quyền sử dụng đất cho Công ty ABC"
        keep, _ = classify_and_score(
            title, "UBND tỉnh Lâm Đồng", "Quyết định", "123/QĐ-UBND", "Địa phương"
        )
        self.assertFalse(keep)



    def test_general_local_licensing_procedure_outside_selected_topics_is_excluded(self):
        title = "Quyết định quy định trình tự, thủ tục hành chính cấp giấy phép xây dựng cho tổ chức"
        keep, _ = classify_and_score(
            title, "UBND tỉnh Lâm Đồng", "Quyết định", "12/2026/QĐ-UBND", "Địa phương"
        )
        self.assertFalse(keep)



    def test_extract_central_instrument_references_from_local_dispatch(self):
        title = (
            "Công văn số 123/SNV-VP triển khai Nghị định 45/2026/NĐ-CP, "
            "Thông tư 08/2026/TT-BNV và Quyết định 77/2026/QĐ-TTg"
        )
        self.assertEqual(
            extract_central_references(title),
            ["45/2026/NĐ-CP", "08/2026/TT-BNV", "77/2026/QĐ-TTG"]
        )

    def test_central_reference_extractor_ignores_local_instrument_numbers(self):
        self.assertEqual(
            extract_central_references("Quyết định 12/2026/QĐ-UBND và Công văn 45/SNV-VP"),
            []
        )



    def test_local_resolution_citing_central_decree_is_not_mistaken_for_that_decree(self):
        title = "Nghị quyết quy định chính sách hỗ trợ đất đai khi triển khai Nghị định 45/2026/NĐ-CP"
        doc_type, number = extract_doc_info(title)
        self.assertEqual(doc_type, "Nghị quyết")
        keep, _ = classify_and_score(
            title, "HĐND tỉnh Lâm Đồng", doc_type, number, "Địa phương"
        )
        self.assertFalse(keep)

    def test_local_hdn_resolution_with_own_number_is_retained_even_if_it_cites_decree(self):
        title = "Nghị quyết 12/2026/NQ-HĐND quy định hỗ trợ học phí khi thực hiện Nghị định 45/2026/NĐ-CP"
        doc_type, number = extract_doc_info(title)
        self.assertEqual((doc_type, number), ("Nghị quyết", "12/2026/NQ-HĐND"))
        keep, _ = classify_and_score(
            title, "HĐND tỉnh Lâm Đồng", doc_type, number, "Địa phương"
        )
        self.assertTrue(keep)



    def test_central_reference_infers_document_type_and_issuer(self):
        self.assertEqual(document_type_from_number("151/2026/TT-BTC"), "Thông tư")
        self.assertEqual(issuer_from_document_number("151/2026/TT-BTC"), "Bộ Tài chính")
        self.assertEqual(issuer_from_document_number("45/2026/NĐ-CP"), "Chính phủ")
        self.assertEqual(issuer_from_document_number("77/2026/QĐ-TTg"), "Thủ tướng Chính phủ")
        self.assertEqual(issuer_from_document_number("1234/BTC-TCT"), "Bộ Tài chính")


    def test_specific_conversion_charge_and_named_pagoda_grant_are_cases(self):
        from scanner.normalizer import is_personal_or_one_off_document,is_relevant_local_document
        cases=[
            ("Quyết định số 5799/QĐ-UBND Phê duyệt giá đất cụ thể tính tiền chuyển mục đích sử dụng từ đất trồng cây lâu năm sang đất ở để thực hiện dự án Khu dân cư nông thôn kiểu mẫu Green View tại Phường 2 Bảo Lộc","5799/QĐ-UBND"),
            ("Quyết định về việc giao đất cho chùa Trúc Lâm Bửu Thạch tại xã Lộc Thành thành phố Đồng Nai",""),
            ("Quyết định về việc giao đất cho chùa Lộc Thành tại xã Lộc Thành, thành phố Đồng Nai","3890/QĐ-UBND"),
        ]
        for title,number in cases:
            with self.subTest(title=title):
                self.assertTrue(is_personal_or_one_off_document(title,"Quyết định",number))
                self.assertFalse(is_relevant_local_document(title,"Quyết định",number))
        for title,number in [
            ("Quyết định ban hành Quy định mức hỗ trợ đào tạo, chuyển đổi nghề và tìm kiếm việc làm cho người có đất thu hồi trên địa bàn thành phố Đồng Nai",""),
            ("Quyết định quy định giá đất cụ thể để thực hiện dự án khu dân cư trên địa bàn tỉnh","1/2026/QĐ-UBND"),
            ("Quyết định về việc giao đất cho chùa tại xã Lộc Thành","1/QĐ-UBND"),
            ("Quyết định về việc giao đất cho chùa trên địa bàn xã Lộc Thành","2/QĐ-UBND"),
            ("Quyết định quy định giao đất cho chùa Trúc Lâm Bửu Thạch tại xã Lộc Thành, thành phố Đồng Nai","3/2026/QĐ-UBND"),
            ("Quyết định phê duyệt giá đất cụ thể tính tiền chuyển mục đích sử dụng từ đất trồng cây lâu năm sang đất ở để thực hiện dự án Khu dân cư nông thôn kiểu mẫu Green View tại Phường 2 Bảo Lộc","1/2026/QĐ-UBND"),
        ]:
            with self.subTest(title=title):
                self.assertFalse(is_personal_or_one_off_document(title,"Quyết định",number))


if __name__=="__main__": unittest.main()
