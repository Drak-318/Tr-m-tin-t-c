import unittest
from datetime import date
from scripts.gemini_pdf_audit import public_pdf, select_candidates, assess

class GeminiAuditTests(unittest.TestCase):
    def test_only_official_public_pdf(self):
        self.assertTrue(public_pdf("https://datafiles.chinhphu.vn/a.pdf"))
        for url in ("https://evil.example/a.pdf","http://moet.gov.vn/a.pdf","https://moet.gov.vn/a.pdf?token=x","https://moet.gov.vn.evil.example/a.pdf","https://user@moet.gov.vn/a.pdf"):
            self.assertFalse(public_pdf(url))

    def test_cap_only_pending(self):
        rows={f"{i}/2026/TT-BTC":{"status":"pending","sources":["https://mof.gov.vn/a.pdf"]} for i in range(1,8)}
        rows["8/2026/TT-BTC"]={"status":"delivered","sources":["https://mof.gov.vn/b.pdf"]}
        self.assertEqual(len(select_candidates({"items":rows})),3)

    def test_ai_proposal_not_proof(self):
        text="BỘ TÀI CHÍNH\nCỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM\nSố: 1/2026/TT-BTC\nHà Nội, ngày 18 tháng 12 năm 2026\nTHÔNG TƯ"
        result=assess("1/2026/TT-BTC",text,today=date(2026,12,23))
        self.assertEqual(result["status"],"ai_suggestion_not_verified")
        self.assertEqual(assess("2/2026/TT-BTC",text,today=date(2026,12,23))["status"],"unresolved")
        self.assertEqual(assess("1/2026/TT-BTC",text,today=date(2027,4,1))["status"],"outside_window")
