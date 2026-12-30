import json
import subprocess
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from scanner.document_header import extract_header_bytes, parse_header
from scanner.pdf_layout import recover_layout_header, verify_layout_header

FIXTURES=json.loads((Path(__file__).parent/"fixtures/pdf_layout_20261231.json").read_text())


class PdfLayoutTests(unittest.TestCase):
    def test_actual_split_overlay_headers(self):
        for f in FIXTURES:
            with self.subTest(file=f["name"]):
                self.assertFalse(parse_header(f["primary"]))
                r=verify_layout_header(f["primary"],f["layout"])
                self.assertEqual({k:r[k] for k in f["expected"]},f["expected"])
                self.assertTrue(r["header_evidence"])
                self.assertTrue(r["issuer_masthead_evidence"])
                self.assertEqual(r["verification_method"],"poppler_layout_crosscheck")

    def test_conflicting_and_incomplete_proof_fails_closed(self):
        f=FIXTURES[0];p=f["primary"];q=f["layout"]
        for bad in (q.replace("27814","27815"),
                    q.replace("13 tháng 12","14 tháng 12"),
                    q.replace("13 tháng 12","32 tháng 12"),
                    q.replace("SỞ NỘI VỤ","SỞ TƯ PHÁP"),
                    q.replace("LÂM ĐỒNG","NINH BÌNH"),
                    q.replace("Số: 27814","Số: 27814\nSố: 99"),
                    q.replace("Số: 27814",""),q.replace("QUYẾT ĐỊNH","BÁO CÁO"),
                    q.replace("CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM",""),
                    q.replace("Độc lập - Tự do - Hạnh phúc",""),
                    q.replace("… /QĐ-SNV","… /QĐ-SNV11"),
                    q.replace("ngày 13 tháng 12 năm 2026","ngày … tháng 12 năm 2026"),
                    q.replace("QUYẾT ĐỊNH","BẢN NHẬN XÉT\nQUYẾT ĐỊNH"),
                    q.replace("QUYẾT ĐỊNH","PHỤ LỤC\nQUYẾT ĐỊNH")):
            self.assertEqual(verify_layout_header(p,bad),{},bad)
        self.assertFalse(verify_layout_header(p.replace("2…78 1 4","2…79 1 4"),q))
        self.assertFalse(verify_layout_header(p.replace("13   tháng","14   tháng"),q))
        self.assertFalse(verify_layout_header(p.replace("13   tháng","    tháng"),q))
        self.assertFalse(verify_layout_header(p.replace("SỞ NỘI VỤ","SỞ TƯ PHÁP"),q))
        self.assertFalse(verify_layout_header(p.replace("QUYẾT ĐỊNH","THÔNG CÁO BÁO CHÍ\nQUYẾT ĐỊNH"),q))
        # Detached overlay day is not guessed from the second extractor.
        f=next(x for x in FIXTURES if x["name"]=="1560")
        self.assertFalse(verify_layout_header(f["primary"].replace(" 30\n"," 31\n"),f["layout"]))

    def test_optional_engine_is_bounded_and_not_called_for_generic_or_scanned(self):
        f=FIXTURES[0]
        with patch("scanner.pdf_layout.shutil.which",return_value="/usr/bin/pdftotext"),\
             patch("scanner.pdf_layout.subprocess.run",return_value=SimpleNamespace(stdout=f["layout"].encode())) as child:
            r=recover_layout_header(b"%PDF-1",f["primary"])
            self.assertEqual(r["doc_number"],f["expected"]["doc_number"])
            args=child.call_args
            self.assertEqual(args.args[0],["pdftotext","-f","1","-l","1","-layout","-enc","UTF-8","-","-"])
            self.assertEqual(args.kwargs["timeout"],5)
            self.assertTrue(args.kwargs["check"])
            self.assertFalse(recover_layout_header(b"%PDF-1","BẢN NHẬN XÉT\nQuyết định số 27814/QĐ-SNV"))
            self.assertFalse(recover_layout_header(b"%PDF-1",""))
            self.assertFalse(recover_layout_header(b"x"*(32*1024*1024+1),f["primary"]))
            child.assert_called_once()
        with patch("scanner.pdf_layout.shutil.which",return_value=None),\
             patch("scanner.pdf_layout.subprocess.run") as child:
            self.assertFalse(recover_layout_header(b"%PDF-1",f["primary"]))
            child.assert_not_called()
        with patch("scanner.pdf_layout.shutil.which",return_value="/usr/bin/pdftotext"),\
             patch("scanner.pdf_layout.subprocess.run",side_effect=subprocess.TimeoutExpired("pdftotext",5)):
            self.assertFalse(recover_layout_header(b"%PDF-1",f["primary"]))
        with patch("scanner.pdf_layout.shutil.which",return_value="/usr/bin/pdftotext"),\
             patch("scanner.pdf_layout.subprocess.run",return_value=SimpleNamespace(stdout=b"x"*(128*1024+1))):
            self.assertFalse(recover_layout_header(b"%PDF-1",f["primary"]))

    def test_fallback_is_before_ocr_but_never_overrides_strict_result(self):
        import pymupdf
        with pymupdf.open() as pdf:
            pdf.new_page()
            data=pdf.tobytes()
        actual=verify_layout_header(FIXTURES[0]["primary"],FIXTURES[0]["layout"])
        with patch("scanner.document_header.parse_header",return_value={}),\
             patch("scanner.pdf_layout.recover_layout_header",return_value=actual) as layout,\
             patch("scanner.document_header._ocr") as ocr:
            self.assertEqual(extract_header_bytes(data,"pdf",True),actual)
            layout.assert_called_once();ocr.assert_not_called()
        strict={"doc_number":"1/QĐ-BYT","agency":"Bộ Y tế","header_evidence":True}
        with patch("scanner.document_header.parse_header",return_value=strict),\
             patch("scanner.pdf_layout.recover_layout_header") as layout:
            self.assertEqual(extract_header_bytes(data,"pdf",True),strict)
            layout.assert_not_called()

    def test_missing_agency_may_refresh_only_exact_header_match(self):
        import pymupdf
        from scanner.document_header import needs_header_subject_refresh
        with pymupdf.open() as pdf:
            pdf.new_page()
            data=pdf.tobytes()
        f=next(x for x in FIXTURES if x["name"]=="417")
        verified=verify_layout_header(f["primary"],f["layout"])
        old={**verified,"agency":""}
        with patch("scanner.document_header.shutil.which",return_value="/usr/bin/pdftotext"):
            self.assertTrue(needs_header_subject_refresh(old))
            self.assertFalse(needs_header_subject_refresh(old,"docx"))
            self.assertFalse(needs_header_subject_refresh({**old,"layout_masthead_checked":1}))
        with patch("scanner.document_header.parse_header",return_value=old),\
             patch("scanner.pdf_layout.recover_layout_header",return_value=verified):
            self.assertEqual(extract_header_bytes(data,"pdf",False),verified)
        for different in ({**verified,"issue_date":"2026-12-01"},{**verified,"doc_number":"418/KH-UBND"}):
            with patch("scanner.document_header.parse_header",return_value=old),\
                 patch("scanner.pdf_layout.recover_layout_header",return_value=different):
                self.assertEqual(extract_header_bytes(data,"pdf",False),old)
