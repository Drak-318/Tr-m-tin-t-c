import json
import unittest
from pathlib import Path
from scanner.collectors import parse_html_items
from scanner.ninhbinh_hdnd import verified_ninhbinh_header

URL="https://hdnd.ninhbinh.gov.vn/van-ban-tai-lieu/Ngh%E1%BB%8B%20quy%E1%BA%BFt%20k%E1%BB%B3%20h%E1%BB%8Dp%20th%E1%BB%A9%20b%E1%BA%A3y%20H%C4%90ND%20t%E1%BB%89nh"
CONFIG=json.loads((Path(__file__).resolve().parents[1]/"source_config.json").read_text(encoding="utf-8"))["sources"][URL]
TITLE="Nghị quyết số 47/2026/NQ-HĐND Quy định chế độ ưu đãi miễn tiền thuê đất đối với dự án sử dụng đất đầu tư hoạt động trong lĩnh vực xã hội hóa, mục tiêu phi lợi nhuận trên địa bàn tỉnh Ninh Bình"
FILE="https://file-hdnd.ninhbinh.gov.vn/cttpostdocument/1796885881861_nq_47.2026.pdf"
LIST='<table><thead><tr><th>Số ký hiệu</th><th>Ngày ban hành</th><th>Trích yếu</th><th>Tải về</th></tr></thead><tbody><tr><td>Nghị quyết số 47/2026/NQ-HĐND </td><td>3/12/2026</td><td><div><p>'+TITLE+'</p></div></td><td><a download="" href="'+FILE+'"><span aria-label="download"></span></a></td></tr></tbody></table>'
class NinhBinhHDNDTests(unittest.TestCase):
    def test_actual_public_table_is_discovery_only(self):
        rows,_=parse_html_items(LIST,URL,CONFIG)
        self.assertEqual(len(rows),1)
        row=rows[0]
        self.assertEqual(row["doc_number"],"47/2026/NQ-HĐND")
        self.assertEqual(row["issue_date"],"3/12/2026")
        self.assertEqual(row["link"],FILE)
        self.assertEqual(row["attachment_candidates"][0]["url"],FILE)
        self.assertFalse(row.get("pdf_url"))
        self.assertFalse(row.get("header_evidence"))
    def test_reject_unrelated_rows_and_wrong_file_host(self):
        for bad in (LIST.replace("file-hdnd.ninhbinh.gov.vn","other.gov.vn"),LIST.replace("Nghị quyết số 47/2026/NQ-HĐND </td>","Nghị quyết số 48/2026/NQ-HĐND </td>"),LIST.replace("3/12/2026","31/13/2026"),LIST.replace("Ngày ban hành","Ngày cập nhật"),LIST.replace(TITLE,"Dự thảo "+TITLE),LIST.replace("cttpostdocument/","private/"),LIST.replace(FILE,FILE+"?x=1")):
            self.assertEqual(parse_html_items(bad,URL,CONFIG)[0],[])
        self.assertEqual(parse_html_items(LIST,"https://example.gov.vn",CONFIG)[0],[])
    def test_exact_actual_header_required(self):
        row=parse_html_items(LIST,URL,CONFIG)[0][0]
        h={"doc_number":"47/2026/NQ-HĐND","issue_date":"2026-12-03","agency":"Hội đồng nhân dân tỉnh Ninh Bình","header_evidence":True}
        self.assertTrue(verified_ninhbinh_header(row,h,FILE))
        # Actual 47 PDF shows 04/12, while the catalogue states 03/12.
        self.assertTrue(verified_ninhbinh_header(row,{**h,"issue_date":"2026-12-04"},FILE))
        for bad in ({},{**h,"header_evidence":False},{**h,"doc_number":"48/2026/NQ-HĐND"},{**h,"issue_date":"2026-12-10"},{**h,"agency":"HĐND tỉnh Bắc Ninh"}):
            self.assertFalse(verified_ninhbinh_header(row,bad,FILE))
        self.assertFalse(verified_ninhbinh_header(row,h,FILE.replace("file-hdnd.ninhbinh.gov.vn","other.gov.vn")))

    def test_exact_existing_legacy_row_not_duplicated(self):
        from scanner.persistent_memory import RunSeenIndex
        from scanner.deduplication import document_identity
        link="https://ninhbinh.gov.vn/thong-tin-chi-dao-dieu-hanh/trien-khai-chinh-sach-moi-khuyen-khich-can-bo-cong-chuc-vien-chuc-tinh-ninh-binh-nang-cao-trinh--609543"
        ref="53/2026/NQ-HĐND"
        title="Triển khai chính sách mới khuyến khích cán bộ, công chức, viên chức tỉnh Ninh Bình nâng cao trình độ sau đại học"
        row={"title":title,"doc_number":ref,"link":link,"agency":"Cổng TTĐT Ninh Bình - Thông tin chỉ đạo điều hành"}
        state={"documents":{"url:"+link:row},"urls":{link:"url:"+link}}
        own=document_identity(ref,title,"HĐND tỉnh Ninh Bình",FILE)
        other=document_identity(ref,title,"HĐND tỉnh Bắc Ninh",FILE)
        self.assertTrue(RunSeenIndex(state).contains(own,FILE))
        self.assertFalse(RunSeenIndex(state).contains(other,FILE))
        self.assertFalse(RunSeenIndex({"documents":{"url:"+link:{**row,"title":"Unrelated"}}}).contains(own,FILE))
        self.assertEqual(list(state["documents"]),["url:"+link])

    def test_durable_staging_without_inline_pdf_requests(self):
        from scanner.collectors import scan_source, SourceFetchError
        from scanner.config import config_for_source
        from unittest.mock import patch
        source={"url":URL,"name":"HĐND tỉnh Ninh Bình","group":"Địa phương","owner_group":"Địa phương/Ninh Bình/HĐND"}
        config=config_for_source(source,{"sources":{URL:CONFIG}})
        self.assertFalse(config.get("provincial_mirror_discovery"))
        self.assertFalse(config.get("sitemap_path_regex"))
        rows,_=parse_html_items(LIST,URL,CONFIG)
        with patch("scanner.normalizer.is_too_old",return_value=False),patch("scanner.collectors._collect_primary",return_value=(rows,1,200)),patch("scanner.collectors.verify_document_attachment") as inline:
            result=scan_source(source,config)
        inline.assert_not_called()
        self.assertTrue(result["primary_access_ok"])
        self.assertEqual(result["items"],[])
        self.assertEqual(result["attachment_missing_count"],1)
        lead=result["document_leads"][0]
        self.assertEqual(lead["link"],FILE)
        self.assertEqual(lead["catalogue_issue_date"],"2026-12-03")
        self.assertTrue(lead["review_lead"] and lead["deep_file"] and lead["require_original_header"])
        self.assertFalse(lead.get("header_evidence"))
        self.assertFalse(lead.get("verified_date"))
        with patch("scanner.collectors._collect_primary",side_effect=SourceFetchError("TIMEOUT","read timeout")),patch("scanner.collectors.verify_document_attachment") as inline:
            fail=scan_source(source,config)
        inline.assert_not_called()
        self.assertFalse(fail["primary_access_ok"])
        self.assertEqual(fail["document_leads"],[])

    def test_review_still_requires_exact_actual_header(self):
        from scanner.ninhbinh_hdnd import ninhbinh_review_lead
        from scanner.review_evidence import verify_review_evidence
        from unittest.mock import patch
        row=parse_html_items(LIST,URL,CONFIG)[0][0]
        with patch("scanner.normalizer.is_too_old",return_value=False):
            lead=ninhbinh_review_lead(row,{"url":URL})
        self.assertIsNotNone(lead)
        self.assertIsNone(ninhbinh_review_lead(row,{"url":"https://other.gov.vn"}))
        header={"doc_number":"47/2026/NQ-HĐND","doc_type":"Nghị quyết","issue_date":"2026-12-04","agency":"HĐND tỉnh Ninh Bình","header_evidence":True,"title":TITLE}
        with patch("scanner.ninhbinh_hdnd.fetch_ninhbinh_original",return_value=(header,"")):
            proof=verify_review_evidence(lead)
        self.assertEqual(proof["date"],"2026-12-04")
        self.assertEqual(proof["agency"],"HĐND tỉnh Ninh Bình")
        self.assertEqual(proof["attachment_url"],FILE)
        for bad in ({**header,"issue_date":"2026-12-09"},{**header,"agency":"HĐND tỉnh Bắc Ninh"},{**header,"doc_number":"48/2026/NQ-HĐND"},{**header,"header_evidence":False}):
            with patch("scanner.ninhbinh_hdnd.fetch_ninhbinh_original",return_value=(bad,"")):
                self.assertFalse(verify_review_evidence(lead).get("date"))
        with patch("scanner.ninhbinh_hdnd.fetch_ninhbinh_original",return_value=({},"NINHBINH_FILE_TIMEOUT")):
            self.assertFalse(verify_review_evidence(lead).get("date"))

    def test_reviewed_47_transcription_bound_to_exact_file_hash(self):
        from scanner.document_header import cached_header_bytes
        from unittest.mock import patch, Mock
        sha="bcc15c6ed5d5db66978a0a9dac97c4cd135f041a3c983517b19d1bee0aa46708"
        with patch("scanner.document_header.hashlib.sha256",return_value=Mock(hexdigest=Mock(return_value=sha))):
            proof=cached_header_bytes(b"fixture","pdf")
        self.assertEqual(proof["doc_number"],"47/2026/NQ-HĐND")
        self.assertEqual(proof["issue_date"],"2026-12-04")
        self.assertEqual(proof["verification_method"],"reviewed_scan_sha256")
        with patch("scanner.document_header.extract_header_bytes",return_value={}),patch("scanner.document_header.hashlib.sha256",return_value=Mock(hexdigest=Mock(return_value="a"*64))):
            self.assertFalse(cached_header_bytes(b"changed","pdf").get("header_evidence"))

    def test_original_single_full_request_and_exact_bytes(self):
        from scanner.ninhbinh_hdnd import fetch_ninhbinh_original
        from unittest.mock import MagicMock,patch
        body=b"%PDF-1.7\nexample\n%%EOF"
        session=MagicMock()
        session.__enter__.return_value=session
        response=MagicMock(status_code=200,headers={"Content-Length":str(len(body))})
        response.__enter__.return_value=response
        response.iter_content.return_value=iter([body[:8],body[8:]])
        session.get.return_value=response
        proof={"header_evidence":True,"doc_number":"47/2026/NQ-HĐND"}
        with patch("requests.Session",return_value=session),patch("scanner.document_header.cached_header_bytes",return_value=proof) as parse:
            self.assertEqual(fetch_ninhbinh_original(FILE),(proof,""))
        session.get.assert_called_once_with(FILE,stream=True,allow_redirects=False,timeout=(8,25),headers={"Accept":"application/pdf,*/*"})
        parse.assert_called_once_with(body,"pdf",enable_ocr=True)
        # A denied, rate-limited, redirecting, or truncated response never
        # supplies identity proof, even when its URL or filename is familiar.
        for status,data in ((403,body),(429,body),(302,body),(200,body[:-5]),(206,body)):
            session.reset_mock()
            response.status_code=status
            response.iter_content.return_value=iter([data])
            with patch("requests.Session",return_value=session),patch("scanner.document_header.cached_header_bytes") as parse:
                header,error=fetch_ninhbinh_original(FILE)
            self.assertFalse(header)
            self.assertTrue(error)
            session.get.assert_called_once()
            parse.assert_not_called()
        with patch("requests.Session") as open_session:
            self.assertFalse(fetch_ninhbinh_original("https://other.gov.vn/47.pdf")[0])
        open_session.assert_not_called()

    def test_only_legacy_transport_failure_eligible_for_method_change_retry(self):
        from scanner.persistent_memory import pending_review_documents
        from datetime import datetime,timezone
        from unittest.mock import patch
        now=datetime.now(timezone.utc).isoformat()
        row={"ninhbinh_catalogue":True,"status":"manual_review","verification_status":"manual_review",
             "last_error":"ATTACHMENT_HEADER_ConnectionError","last_checked":now,"attempts":3}
        with patch("scanner.persistent_memory.load_review_queue",return_value={FILE:row}):
            due=pending_review_documents(limit=10)
        self.assertEqual(len(due),1)
        self.assertTrue(due[0]["retry_after_method_change"])
        self.assertEqual(due[0]["attempts"],3)
        for changed in ({**row,"last_error":"NINHBINH_FILE_ConnectionError"},{**row,"last_error":"ATTACHMENT_HEADER_HTTP_403"},{**row,"ninhbinh_catalogue":False}):
            with patch("scanner.persistent_memory.load_review_queue",return_value={FILE:changed}):
                self.assertEqual(pending_review_documents(limit=10),[])
