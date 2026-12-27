import unittest
from unittest.mock import Mock, patch
from scanner.review_evidence import verify_review_evidence
from scanner.collectors import extract_detail_date, is_original_central_document_result


class ReviewEvidenceTests(unittest.TestCase):
    def test_hcm_gazette_exact_copy_requires_same_city_date_and_catalogue(self):
        url="https://sotaichinh.hochiminhcity.gov.vn/upload/105917/20261119/NQ_91_2026_NQ-HDND_Bai_bo_NQ_25_quy_dinh_tham_quyen_phe_duyet_va_nhiem_vu_CTX_signed_signed_2bfbc.pdf"
        cat="https://congbao.hochiminhcity.gov.vn/cong-bao/van-ban/nghi-quyet/so/91-2026-nq-hdnd/ngay/30-10-2026/50436"
        row={"link":url,"discovery_article_url":cat,"title":"Nghị quyết số 91/2026/NQ-HĐND Bãi bỏ nghị quyết",
             "doc_number":"91/2026/NQ-HĐND","doc_type":"Nghị quyết","gazette_catalogue":"hochiminhcity",
             "catalogue_issue_date":"2026-10-30","deep_file":True,"require_original_header":True}
        header={"header_evidence":True,"doc_number":row["doc_number"],"doc_type":"Nghị quyết",
                "issue_date":"2026-10-30","agency":"HỘI ĐỒNG NHÂN DÂN THÀNH PHỐ HỒ CHÍ MINH","title":"Bãi bỏ nghị quyết"}
        with patch("scanner.review_evidence.verify_document_attachment",return_value=(url,"pdf","")),patch("scanner.review_evidence.fetch_document_header",return_value=header):
            proof=verify_review_evidence(row)
            self.assertEqual(proof["date"],"2026-10-30")
            self.assertEqual(proof["agency"],"HĐND Thành phố Hồ Chí Minh")
            self.assertEqual(proof["title"],row["title"])
            self.assertFalse(verify_review_evidence({**row,"discovery_article_url":cat.replace("50436","50437")}).get("date"))
            self.assertFalse(verify_review_evidence({**row,"catalogue_issue_date":"2026-12-04"}).get("date"))
        for bad in ({**header,"agency":"HĐND tỉnh An Giang"},{**header,"issue_date":"2026-12-04"},{**header,"doc_number":"70/2026/NQ-HĐND"}):
            with patch("scanner.review_evidence.verify_document_attachment",return_value=(url,"pdf","")),patch("scanner.review_evidence.fetch_document_header",return_value=bad):
                self.assertFalse(verify_review_evidence(row).get("date"))

    def test_lamdong_gazette_direct_file_requires_matching_date_and_province(self):
        url="https://storage-vnportal.vnpt.vn/gov-ldg/7074/File%20v%C4%83n%20b%E1%BA%A3n/1.%2084%202026%20NQ-H%C4%90ND.signed.pdf"
        row={"link":url,"title":"Nghị quyết số 84/2026/NQ-HĐND Quy định mức chi thống kê",
             "doc_number":"84/2026/NQ-HĐND","doc_type":"Nghị quyết","gazette_catalogue":"lamdong",
             "catalogue_issue_date":"2026-12-08","deep_file":True,"provincial_mirror":True}
        header={"header_evidence":True,"doc_number":row["doc_number"],"doc_type":"Nghị quyết",
                "issue_date":"2026-12-08","agency":"HỘI ĐỒNG NHÂN DÂN TỈNH LÂM ĐỒNG","title":"Quy định mức chi thống kê"}
        with patch("scanner.review_evidence.verify_document_attachment",return_value=(url,"pdf","")),patch("scanner.review_evidence.fetch_document_header",return_value=header):
            proof=verify_review_evidence(row)
        self.assertEqual(proof["date"],"2026-12-08")
        self.assertEqual(proof["agency"],"HĐND tỉnh Lâm Đồng")
        self.assertEqual(proof["title"],row["title"])
        for bad in ({**header,"agency":"HĐND tỉnh Nghệ An"},{**header,"issue_date":"2026-12-23"},{**header,"doc_number":"85/2026/NQ-HĐND"}):
            with patch("scanner.review_evidence.verify_document_attachment",return_value=(url,"pdf","")),patch("scanner.review_evidence.fetch_document_header",return_value=bad):
                self.assertFalse(verify_review_evidence(row).get("date"))

    def test_review_batch_isolates_one_bad_redirect_without_losing_good_date(self):
        from concurrent.futures import ThreadPoolExecutor
        from scanner.review_evidence import verify_review_safely
        def verify(row,**kwargs):
            if row["link"].endswith("/bad"):
                raise UnicodeDecodeError("utf-8",b"\xa4",0,1,"invalid start byte")
            return {"date":"2026-12-19","basis":"issue_date_detail"}
        with patch("scanner.review_evidence.verify_review_evidence",side_effect=verify):
            with ThreadPoolExecutor(max_workers=2) as pool:
                results=list(pool.map(verify_review_safely,[{"link":"https://example.gov.vn/bad"},{"link":"https://example.gov.vn/good"}]))
        self.assertEqual(results[0]["date"],"")
        self.assertTrue(results[0]["isolated_error"])
        self.assertEqual(results[1]["date"],"2026-12-19")

    def test_date_review_can_recover_missing_number_from_dedicated_attributes(self):
        page="https://example.gov.vn/van-ban/123"
        html="<dl><dt>Số hiệu</dt><dd>123/2026/TT-BTC</dd><dt>Ngày ban hành</dt><dd>18/12/2026</dd><dt>Cơ quan ban hành</dt><dd>Bộ Tài chính</dd></dl>"
        with patch("scanner.review_evidence.make_session",return_value=Mock()),patch("scanner.review_evidence.fetch_response",return_value=Mock(url=page,text=html)):
            result=verify_review_evidence({"link":page,"title":"Quy định về phí"},check_attachments=False)
        self.assertEqual(result["doc_number"],"123/2026/TT-BTC")
        self.assertEqual(result["doc_type"],"Thông tư")
        self.assertEqual(result["date"],"2026-12-18")
        self.assertTrue(result["structured_number_evidence"])

    def test_review_rejects_detail_date_from_another_number(self):
        page="https://example.gov.vn/van-ban/123"
        html="<dl><dt>Số hiệu</dt><dd>124/2026/TT-BTC</dd><dt>Ngày ban hành</dt><dd>18/12/2026</dd></dl>"
        with patch("scanner.review_evidence.make_session",return_value=Mock()),patch("scanner.review_evidence.fetch_response",return_value=Mock(url=page,text=html)):
            result=verify_review_evidence({"link":page,"doc_number":"123/2026/TT-BTC"},check_attachments=False)
        self.assertEqual(result["date"],"")
        self.assertTrue(result["date_conflict"])

    def test_only_update_date_does_not_establish_issuance_or_publication(self):
        for html in (
            '<meta property="article:modified_time" content="2026-11-28T10:00:00+07:00">',
            '<p>Cập nhật ngày 28/11/2026</p>',
            '<time itemprop="dateModified" datetime="2026-11-28">28/11/2026</time>',
        ):
            self.assertEqual(extract_detail_date(html)["date"],"")

    def test_conflicting_issue_dates_remain_pending(self):
        html="<p>Ngày ban hành: 10/11/2026</p><p>Ngày ban hành: 15/11/2026</p>"
        self.assertEqual(extract_detail_date(html)["basis"],"unknown")

    def test_editorial_title_is_not_original_search_result(self):
        self.assertFalse(is_original_central_document_result("Thông tư 100/2026/TT-BGDĐT","https://thuvienphapluat.vn/chinh-sach-phap-luat/thong-tu-100","100/2026/TT-BGDĐT"))

    def test_attachment_header_with_matching_number_overrides_posted_date(self):
        page="https://example.gov.vn/doc/12"
        file="https://example.gov.vn/12.pdf"
        row={"link":page,"doc_number":"12/2026/TT-BYT","pdf_url":file}
        response=Mock(url=page,text='<meta property="article:published_time" content="2026-11-29">')
        with patch("scanner.review_evidence.make_session",return_value=Mock()), patch("scanner.review_evidence.fetch_response",return_value=response), patch("scanner.review_evidence.verify_document_attachment",return_value=(file,"pdf","")), patch("scanner.review_evidence.fetch_document_header",return_value={"header_evidence":True,"doc_number":"12/2026/TT-BYT","issue_date":"2026-11-20","doc_type":"Thông tư"}):
            result=verify_review_evidence(row)
        self.assertEqual(result["date"],"2026-11-20")
        self.assertEqual(result["basis"],"issue_date_attachment")
        self.assertEqual(result["attachment_url"],file)

    def test_editorial_with_wrong_pdf_remains_pending(self):
        page="https://thuvienphapluat.vn/chinh-sach-phap-luat/thong-tu-100"
        file="https://thuvienphapluat.vn/other.pdf"
        row={"link":page,"doc_number":"100/2026/TT-BGDĐT","pdf_url":file}
        response=Mock(url=page,text='<meta property="article:published_time" content="2026-11-29">')
        with patch("scanner.review_evidence.make_session",return_value=Mock()), patch("scanner.review_evidence.fetch_response",return_value=response), patch("scanner.review_evidence.verify_document_attachment",return_value=(file,"pdf","")), patch("scanner.review_evidence.fetch_document_header",return_value={"header_evidence":True,"doc_number":"99/2026/TT-BGDĐT","issue_date":"2026-11-20"}):
            result=verify_review_evidence(row)
        self.assertEqual(result["date"],"")
        self.assertTrue(result["attachment_pending"])
        self.assertNotIn("attachment_url",result)

    def test_exact_catalog_allows_bounded_large_pdf_and_corroborates_issue_date(self):
        page="https://vanban.chinhphu.vn/?pageid=27160&docid=218201"
        file="https://datafiles.chinhphu.vn/cpp/files/vbpq/2026/5/09-bnv.pdf"
        row={"link":page,"doc_number":"09/2026/TT-BNV","official_catalog_pdf":True,"require_original_header":True}
        html="<table><tr><td>Số ký hiệu</td><td>09/2026/TT-BNV</td></tr><tr><td>Ngày ban hành</td><td>15-05-2026</td></tr><tr><td>Tài liệu đính kèm</td><td><a href='"+file+"'>09-bnv.pdf</a></td></tr></table>"
        with patch("scanner.review_evidence.make_session",return_value=Mock()), patch("scanner.review_evidence.fetch_response",return_value=Mock(url=page,text=html)), patch("scanner.review_evidence.attachment_candidates",return_value=[{"url":file}]), patch("scanner.review_evidence.verify_document_attachment",return_value=(file,"pdf","")), patch("scanner.review_evidence.fetch_document_header",return_value={"header_evidence":True,"doc_number":"09/2026/TT-BNV","issue_date":"2026-05-15","doc_type":"Thông tư"}) as header:
            result=verify_review_evidence(row)
            self.assertEqual(result["date"],"2026-05-15")
            self.assertTrue(header.call_args.args[4]["large_numbered_pdf"])
            header.return_value["issue_date"]="2026-05-19"
            result=verify_review_evidence(row)
            self.assertNotIn("attachment_url",result)
            self.assertEqual(result["attachment_error"],"ATTACHMENT_CATALOG_DATE_MISMATCH")

    def test_exact_catalog_reports_attachment_failure_without_promoting_detail(self):
        page="https://vanban.chinhphu.vn/?pageid=27160&docid=218201"
        file="https://datafiles.chinhphu.vn/cpp/files/vbpq/2026/5/09-bnv.pdf"
        row={"link":page,"doc_number":"09/2026/TT-BNV","official_catalog_pdf":True,"require_original_header":True}
        html="<table><tr><td>Số ký hiệu</td><td>09/2026/TT-BNV</td></tr><tr><td>Ngày ban hành</td><td>15-05-2026</td></tr></table>"
        with patch("scanner.review_evidence.make_session",return_value=Mock()),patch("scanner.review_evidence.fetch_response",return_value=Mock(url=page,text=html)),patch("scanner.review_evidence.attachment_candidates",return_value=[{"url":file}]),patch("scanner.review_evidence.verify_document_attachment",return_value=("","","ATTACHMENT_HTTP_429")):
            result=verify_review_evidence(row)
        self.assertEqual(result["attachment_error"],"ATTACHMENT_HTTP_429")
        self.assertEqual(result["date"],"")
        self.assertNotIn("attachment_url",result)

    def test_browser_title_from_exact_labelled_detail(self):
        page="https://chinhphu.vn/?pageid=27160&docid=220457"
        row={"link":page,"doc_number":"432/2026/NĐ-CP","title":"432/2026/NĐ-CP","worker_origin":"Browser B"}
        html="<table><tr><th>Số ký hiệu</th><td>432/2026/NĐ-CP</td></tr><tr><th>Trích yếu</th><td>Quy định thử nghiệm nghiệp vụ</td></tr><tr><th>Ngày ban hành</th><td>20/11/2026</td></tr></table>"
        with patch("scanner.review_evidence.make_session",return_value=Mock()), patch("scanner.review_evidence.fetch_response",return_value=Mock(url=page,text=html)):
            result=verify_review_evidence(row,check_attachments=False)
            self.assertEqual(result["title"],"Nghị định 432/2026/NĐ-CP Quy định thử nghiệm nghiệp vụ")
        with patch("scanner.review_evidence.make_session",return_value=Mock()), patch("scanner.review_evidence.fetch_response",return_value=Mock(url=page,text=html.replace("432/2026","431/2026"))):
            result=verify_review_evidence(row,check_attachments=False)
            self.assertNotIn("title",result)

    def test_deferred_attachment_is_not_downloaded(self):
        page="https://example.gov.vn/doc/12"
        row={"link":page,"doc_number":"12/2026/TT-BYT","pdf_url":"https://example.gov.vn/12.pdf"}
        response=Mock(url=page,text="<p>Ngày ban hành: 20/11/2026</p>")
        with patch("scanner.review_evidence.make_session",return_value=Mock()), patch("scanner.review_evidence.fetch_response",return_value=response), patch("scanner.review_evidence.verify_document_attachment") as verify:
            result=verify_review_evidence(row,check_attachments=False)
        verify.assert_not_called()
        self.assertEqual(result["date"],"2026-11-20")

    def test_law_adoption_from_full_public_text_not_update_date(self):
        page="https://luatvietnam.vn/dat-dai/luat-nha-o-2026-so-56-2026-qh16-459284-d1.html"
        row={"link":page,"doc_number":"56/2026/QH16","doc_type":"Luật","title":"Luật Nhà ở 2026, số 56/2026/QH16"}
        html="<h1>Luật Nhà ở 2026, số 56/2026/QH16</h1><p>Ngày cập nhật: 05/12/2026</p><p>Luật số: 56/2026/QH16</p><p>Luật này được Quốc hội nước Cộng hòa xã hội chủ nghĩa Việt Nam khóa XVI, Kỳ họp thứ 2 thông qua ngày 21 tháng 11 năm 2026.</p>"
        with patch("scanner.review_evidence.make_session",return_value=Mock()), patch("scanner.review_evidence.fetch_response",return_value=Mock(url=page,text=html)):
            result=verify_review_evidence(row,check_attachments=False)
            self.assertEqual(result["date"],"2026-11-21")
            self.assertEqual(result["basis"],"session_vote_date_detail")
        with patch("scanner.review_evidence.make_session",return_value=Mock()), patch("scanner.review_evidence.fetch_response",return_value=Mock(url=page,text=html.replace("Luật số: 56","Luật số: 55"))):
            self.assertFalse(verify_review_evidence(row,check_attachments=False)["date"])

    def test_law_attachment_vote_rejects_resolution_with_same_number(self):
        page="https://static3.luatvietnam.vn/law.pdf"
        row={"link":page,"doc_number":"56/2026/QH16","doc_type":"Luật","title":"Luật Nhà ở số 56/2026/QH16"}
        proof={"header_evidence":True,"doc_number":"56/2026/QH16","doc_type":"Luật","title":"Luật Nhà ở","date_source":"document_law_vote","session_vote_date":"2026-11-21"}
        with patch("scanner.review_evidence.make_session",return_value=Mock()), patch("scanner.review_evidence.verify_document_attachment",return_value=(page,"pdf","")), patch("scanner.review_evidence.fetch_document_header",return_value=proof):
            result=verify_review_evidence(row)
            self.assertEqual(result["basis"],"session_vote_date_attachment")
            self.assertEqual(result["date_source"],"document_law_vote")
        with patch("scanner.review_evidence.make_session",return_value=Mock()), patch("scanner.review_evidence.verify_document_attachment",return_value=(page,"pdf","")), patch("scanner.review_evidence.fetch_document_header",return_value={**proof,"doc_type":"Nghị quyết","issue_date":"2026-11-21"}):
            self.assertFalse(verify_review_evidence(row)["date"])


class DanangReviewTests(unittest.TestCase):
    def test_number_only_review_requires_own_subject_and_date(self):
        from unittest.mock import patch,Mock
        from types import SimpleNamespace
        from scanner.review_evidence import verify_review_evidence
        url="https://danang.gov.vn/web/dng/trang-chu/-/van-ban/23071"
        row={"link":url,"title":"666/KH-UBND","doc_number":"666/KH-UBND","doc_type":"Kế hoạch"}
        html='<table><tr><th>Số văn bản</th><td>666/KH-UBND</td></tr><tr><th>Trích yếu</th><td>Phát triển các ngành công nghiệp văn hoá thành phố Đà Nẵng đến năm 2030</td></tr><tr><th>Ngày ban hành</th><td>24/12/2026</td></tr></table>'
        with patch("scanner.review_evidence.make_session",return_value=Mock()), patch("scanner.review_evidence.fetch_response",return_value=SimpleNamespace(text=html,url=url)):
            result=verify_review_evidence(row,check_attachments=False)
        self.assertEqual(result["date"],"2026-12-24")
        self.assertIn("Phát triển các ngành",result["title"])
        with patch("scanner.review_evidence.make_session",return_value=Mock()), patch("scanner.review_evidence.fetch_response",return_value=SimpleNamespace(text=html.replace("Trích yếu","Nội dung"),url=url)):
            result=verify_review_evidence(row,check_attachments=False)
        self.assertFalse(result["date"])
