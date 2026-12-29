import unittest
from unittest.mock import patch
import json
from datetime import date, datetime, timezone
from scripts.gemini_pdf_audit import public_pdf, select_candidates, assess, main, GeminiHTTPError, local_header, plan

class GeminiAuditTests(unittest.TestCase):
    def test_only_official_public_pdf(self):
        self.assertTrue(public_pdf("https://datafiles.chinhphu.vn/a.pdf"))
        for url in ("https://evil.example/a.pdf","http://moet.gov.vn/a.pdf","https://moet.gov.vn/a.pdf?token=x","https://moet.gov.vn.evil.example/a.pdf","https://user@moet.gov.vn/a.pdf"):
            self.assertFalse(public_pdf(url))

    def test_cap_only_pending(self):
        rows={f"{i}/2026/TT-BTC":{"status":"pending","sources":["https://mof.gov.vn/a.pdf"]} for i in range(1,8)}
        rows["8/2026/TT-BTC"]={"status":"delivered","sources":["https://mof.gov.vn/b.pdf"]}
        self.assertEqual(len(select_candidates({"items":rows})),3)

    def test_exact_catalogue_original_before_forms_and_unrelated_sources(self):
        ref="16/2026/TT-BNG"
        form="https://datafiles.chinhphu.vn/cpp/files/vbpq/2026/12/2.1._mau_so_01-ng-ls-33493b20ef6f41dba4cc7c35bdcd66.pdf"
        original="https://datafiles.chinhphu.vn/cpp/files/vbpq/2026/12/16-bng.signed.pdf"
        q={"items":{ref:{"status":"pending","sources":[form,"https://datafiles.chinhphu.vn/other.pdf",original],
                         "catalogue_pdf_leads":[{"doc_number":ref,"url":form},{"doc_number":ref,"url":original}]}}}
        self.assertEqual(select_candidates(q),[(ref,original)])
        q={"items":{ref:{"status":"pending","sources":[form]}}}
        self.assertEqual(select_candidates(q),[])

    def test_rate_limit_or_unavailable_model_stops_remaining_paid_calls(self):
        queue={"items":{f"{i}/2026/TT-BTC":{"status":"pending","sources":[f"https://datafiles.chinhphu.vn/{i}.pdf"]} for i in range(1,4)}}
        for code in (401,403,404,408,429,500,502,503,504):
            with self.subTest(code=code),patch.dict("os.environ",{"GEMINI_API_KEY":"test-key"},clear=True), \
                 patch("pathlib.Path.read_text",return_value=json.dumps(queue)),patch("pathlib.Path.exists",return_value=False), \
                 patch("scripts.gemini_pdf_audit.read_header",return_value=(b"fake",{})), \
                 patch("scripts.gemini_pdf_audit.gemini_transcribe",side_effect=GeminiHTTPError(code)) as call,patch("builtins.print") as log:
                main()
                self.assertEqual(call.call_count,1)
                result=json.loads(log.call_args.args[0])
                self.assertEqual(result[0]["http_status"],code)

    def test_local_header_mismatch_never_sent_to_ai(self):
        queue={"items":{"16/2026/TT-BNG":{"status":"pending","sources":["https://datafiles.chinhphu.vn/16.pdf"]}}}
        with patch.dict("os.environ",{"GEMINI_API_KEY":"test-key"},clear=True), \
             patch("pathlib.Path.read_text",return_value=json.dumps(queue)),patch("pathlib.Path.exists",return_value=False), \
             patch("scripts.gemini_pdf_audit.read_header",return_value=(b"fake",{"doc_number":"14/2026/TT-BNG","header_evidence":True})), \
             patch("scripts.gemini_pdf_audit.gemini_transcribe") as call,patch("builtins.print") as log:
            main()
            call.assert_not_called()
            self.assertEqual(json.loads(log.call_args.args[0])[0]["status"],"local_header_mismatch")

    def test_authoritative_cooldown_skips_future_and_invalid_timestamps(self):
        now=datetime(2026,12,26,10,0,tzinfo=timezone.utc)
        rows={}
        for number, retry in enumerate(("2026-12-26T13:36:21+00:00",
                                        "2026-12-26T17:00:00+07:00",
                                        "2026-12-26T09:59:00Z",
                                        "2026-12-26T10:00:00",
                                        "invalid", ""),1):
            rows[f"{number}/2026/TT-BTC"]={"status":"pending","retry_after":retry,
                                          "sources":[f"https://mof.gov.vn/{number}.pdf"]}
        self.assertEqual({ref for ref,_ in select_candidates({"items":rows},now)},
                         {"2/2026/TT-BTC","3/2026/TT-BTC","6/2026/TT-BTC"})

    def test_deterministic_ocr_runs_only_for_unreadable_text(self):
        proof="BỘ TÀI CHÍNH\nCỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM\nSố: 1/2026/TT-BTC\nHà Nội, ngày 18 tháng 12 năm 2026\nTHÔNG TƯ"
        with patch("scripts.gemini_pdf_audit._ocr",return_value=proof) as ocr:
            self.assertEqual(local_header(proof,b"fake")["audit_method"],"text")
            ocr.assert_not_called()
            result=local_header("",b"fake")
            self.assertEqual(result["audit_method"],"ocr")
            self.assertEqual(result["doc_number"],"1/2026/TT-BTC")
            ocr.assert_called_once_with(b"fake")

    def test_local_ocr_header_never_sent_to_gemini(self):
        queue={"items":{"1/2026/TT-BTC":{"status":"pending","sources":["https://mof.gov.vn/1.pdf"]}}}
        with patch.dict("os.environ",{"GEMINI_API_KEY":"test-key"},clear=True), \
             patch("pathlib.Path.read_text",return_value=json.dumps(queue)),patch("pathlib.Path.exists",return_value=False), \
             patch("scripts.gemini_pdf_audit.read_header",return_value=(b"fake",{"doc_number":"1/2026/TT-BTC","header_evidence":True,"audit_method":"ocr"})), \
             patch("scripts.gemini_pdf_audit.gemini_transcribe") as call,patch("builtins.print") as log:
            main()
            call.assert_not_called()
            result=json.loads(log.call_args.args[0])[0]
            self.assertEqual(result["status"],"local_header_already_readable")
            self.assertEqual(result["method"],"ocr")

    def test_all_cooling_candidates_make_no_fetch_or_ai_call(self):
        queue={"items":{"1/2026/TT-BTC":{"status":"pending","retry_after":"2099-01-01T00:00:00Z","sources":["https://mof.gov.vn/1.pdf"]}}}
        with patch.dict("os.environ",{"GEMINI_API_KEY":"test-key"},clear=True), \
             patch("pathlib.Path.read_text",return_value=json.dumps(queue)),patch("pathlib.Path.exists",return_value=False), \
             patch("scripts.gemini_pdf_audit.read_header") as fetch, \
             patch("scripts.gemini_pdf_audit.gemini_transcribe") as call,patch("builtins.print") as log:
            main()
            fetch.assert_not_called()
            call.assert_not_called()
            self.assertEqual(json.loads(log.call_args.args[0]),[])

    def test_plan_logs_only_candidate_count_and_calls_no_network(self):
        queue={"items":{"1/2026/TT-BTC":{"status":"pending","retry_after":"2099-01-01T00:00:00Z","sources":["https://mof.gov.vn/1.pdf"]}}}
        with patch.dict("os.environ",{},clear=True), \
             patch("pathlib.Path.read_text",return_value=json.dumps(queue)),patch("pathlib.Path.exists",return_value=False), \
             patch("scripts.gemini_pdf_audit.read_header") as fetch, \
             patch("scripts.gemini_pdf_audit.gemini_transcribe") as call,patch("builtins.print") as log:
            plan()
            fetch.assert_not_called()
            call.assert_not_called()
            self.assertEqual(json.loads(log.call_args.args[0]),{"eligible_candidates":0,"maximum_ai_calls":0})

    def test_valid_independent_audit_is_not_a_gemini_candidate(self):
        from scanner.pdf_completion import pdf_candidate_hints
        ref="194/2026/TT-BCA"
        now=datetime(2026,12,29,tzinfo=timezone.utc)
        queue={"items":{ref:{"doc_number":ref,"status":"pending","sources":["https://datafiles.chinhphu.vn/cpp/files/vbpq/2026/12/194-bca.signed.pdf"]}}}
        hints=pdf_candidate_hints()
        self.assertEqual(select_candidates(queue,now,hints),[])
        self.assertEqual(select_candidates(queue,now,{}),[(ref,"https://datafiles.chinhphu.vn/cpp/files/vbpq/2026/12/194-bca.signed.pdf")])
        self.assertEqual(select_candidates(queue,datetime(2027,1,6,tzinfo=timezone.utc),hints),[(ref,"https://datafiles.chinhphu.vn/cpp/files/vbpq/2026/12/194-bca.signed.pdf")])

    def test_oversized_header_reports_local_defer_without_stream_or_ai(self):
        from unittest.mock import MagicMock
        from scripts.gemini_pdf_audit import read_header, LocalPDFHeaderError, MAX_BYTES
        response=MagicMock()
        response.__enter__.return_value=response
        response.status_code=200
        response.headers={"Content-Length":str(MAX_BYTES+1)}
        with patch("requests.get",return_value=response):
            with self.assertRaises(LocalPDFHeaderError) as err:
                read_header("https://datafiles.chinhphu.vn/file.pdf")
            self.assertEqual(err.exception.reason,"size_limit")
            response.iter_content.assert_not_called()
        queue={"items":{"1/2026/TT-BTC":{"status":"pending","sources":["https://mof.gov.vn/1.pdf"]}}}
        with patch.dict("os.environ",{"GEMINI_API_KEY":"test-key"},clear=True), \
             patch("pathlib.Path.read_text",return_value=json.dumps(queue)),patch("pathlib.Path.exists",return_value=False), \
             patch("scripts.gemini_pdf_audit.read_header",side_effect=LocalPDFHeaderError("size_limit")), \
             patch("scripts.gemini_pdf_audit.gemini_transcribe") as call,patch("builtins.print") as log:
            main()
            call.assert_not_called()
            result=json.loads(log.call_args.args[0])[0]
            self.assertEqual(result["status"],"local_header_deferred")
            self.assertEqual(result["reason"],"size_limit")

    def test_ai_proposal_not_proof(self):
        text="BỘ TÀI CHÍNH\nCỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM\nSố: 1/2026/TT-BTC\nHà Nội, ngày 18 tháng 12 năm 2026\nTHÔNG TƯ"
        result=assess("1/2026/TT-BTC",text,today=date(2026,12,23))
        self.assertEqual(result["status"],"ai_suggestion_not_verified")
        self.assertEqual(assess("2/2026/TT-BTC",text,today=date(2026,12,23))["status"],"unresolved")
        self.assertEqual(assess("1/2026/TT-BTC",text,today=date(2027,4,1))["status"],"outside_window")


    def test_press_release_no_ocr_or_paid_ai_call(self):
        text="SỞ KHOA HỌC VÀ CÔNG NGHỆ\nCỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM\nSố: 7441/TCBC-SKHCN\nĐồng Nai, ngày 16 tháng 12 năm 2026\nTHÔNG CÁO BÁO CHÍ\nNghị quyết số 60/2026/NQ-HĐND"
        with patch("scripts.gemini_pdf_audit._ocr") as ocr:
            result=local_header(text,b"fake")
            self.assertEqual(result.get("non_instrument"),"press_release")
            ocr.assert_not_called()
        queue={"items":{"60/2026/TT-BTC":{"status":"pending","sources":["https://mof.gov.vn/file.pdf"]}}}
        with patch.dict("os.environ",{"GEMINI_API_KEY":"test-key"},clear=True), \
             patch("pathlib.Path.read_text",return_value=json.dumps(queue)),patch("pathlib.Path.exists",return_value=False), \
             patch("scripts.gemini_pdf_audit.read_header",return_value=(b"fake",result)), \
             patch("scripts.gemini_pdf_audit.gemini_transcribe") as call,patch("builtins.print") as log:
            main()
            call.assert_not_called()
            self.assertEqual(json.loads(log.call_args.args[0])[0]["status"],"local_non_instrument_press_release")
