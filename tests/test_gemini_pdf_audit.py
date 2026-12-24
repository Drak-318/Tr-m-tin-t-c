import unittest
from unittest.mock import patch
import json
from datetime import date
from scripts.gemini_pdf_audit import public_pdf, select_candidates, assess, main, GeminiHTTPError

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
        for code in (401,403,404,429):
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

    def test_ai_proposal_not_proof(self):
        text="BỘ TÀI CHÍNH\nCỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM\nSố: 1/2026/TT-BTC\nHà Nội, ngày 18 tháng 12 năm 2026\nTHÔNG TƯ"
        result=assess("1/2026/TT-BTC",text,today=date(2026,12,23))
        self.assertEqual(result["status"],"ai_suggestion_not_verified")
        self.assertEqual(assess("2/2026/TT-BTC",text,today=date(2026,12,23))["status"],"unresolved")
        self.assertEqual(assess("1/2026/TT-BTC",text,today=date(2027,4,1))["status"],"outside_window")
