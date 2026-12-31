import json
from pathlib import Path
import subprocess
import unittest
from unittest.mock import Mock, patch
from urllib.parse import quote

from scanner.local_vbhn import crosscheck, recover, needs_review
from scanner.normalizer import local_pdf_missing_subject
from scanner.delivery_reconciliation import replay_block_reason

ROWS=json.loads((Path(__file__).parent/"fixtures/local_vbhn_certification_20261231.json").read_text())
URL="https://storage-vnportal.vnpt.vn/nbh-ubnd/2925/Năm 2026/Quyết định/47_VBHN QD115-2025- QD114-2026- UBND_Ninh_Binh.pdf"
REF="148/2026/VBHN-QĐ-UBND"
FP="e39dc76d63bee952f9a385fff53d73b774ec9286fb165357c64e268ac0bdf6d3"

class LocalVbhnTests(unittest.TestCase):
    def test_actual_two_engine_first_and_certification_pages(self):
        for row in ROWS:
            with self.subTest(row=row["name"]):
                actual=crosscheck(row["primary"],row["primary_tail"],row["layout"],row["layout_tail"])
                self.assertEqual({k:actual[k] for k in row["expected"]},row["expected"])
                self.assertEqual(actual["doc_type"],"Văn bản hợp nhất")
                self.assertTrue(actual["issuer_certification_evidence"])
                self.assertNotIn("issuer_masthead_evidence",actual)
                self.assertTrue(actual["header_evidence"])

    def test_reject_conflicting_or_missing_formal_proof(self):
        r=ROWS[0]; args=[r["primary"],r["primary_tail"],r["layout"],r["layout_tail"]]
        for i,old,new in (
                (0,"1 4 8","1 4 9"),(2,"148","149"),
                (2,"10 tháng 12 năm 2026","11 tháng 12 năm 2026"),
                (3,"Ninh Bình, ngày 10","Ninh Bình, ngày 11"),
                (1,"TỈNH NINH BÌNH","TỈNH HÀ TĨNH"),
                (3,"XÁC THỰC VĂN BẢN HỢP NHẤT","PHỤ LỤC"),
                (2,"VĂN BẢN HỢP NHẤT","BẢN NHẬN XÉT"),
                (0,"QUYẾT ĐỊNH","NGHỊ ĐỊNH"),
                (2,"Quy định địa bàn","Quy định khác"),
                (2,"Số:","Số: 149/2026/VBHN-QĐ-UBND\nSố:")):
            self.assertIn(old,args[i])
            copy=args[:];copy[i]=copy[i].replace(old,new,1)
            self.assertEqual(crosscheck(*copy),{},(i,old,new))
        self.assertEqual(crosscheck(args[0],"Ủy ban nhân dân tỉnh Ninh Bình",args[2],args[3]),{})

    def test_bounded_optional_extractor_reads_only_first_and_last(self):
        r=ROWS[0]
        from unittest.mock import MagicMock
        doc=MagicMock();doc.__len__.return_value=6;doc[-1].get_text.return_value=r["primary_tail"]
        with patch("scanner.local_vbhn.shutil.which",return_value="/usr/bin/pdftotext"), \
             patch("scanner.local_vbhn.subprocess.run",side_effect=[Mock(stdout=r["layout"].encode()),Mock(stdout=r["layout_tail"].encode())]) as run:
            self.assertEqual(recover(b"pdf",r["primary"],doc)["doc_number"],REF)
            self.assertEqual(run.call_count,2)
            for call,page in zip(run.call_args_list,("1","6")):
                self.assertEqual(call.args[0][1:5],["-f",page,"-l",page])
                self.assertEqual(call.kwargs["timeout"],5)
        with patch("scanner.local_vbhn.shutil.which",return_value="/usr/bin/pdftotext"), \
             patch("scanner.local_vbhn.subprocess.run",side_effect=subprocess.TimeoutExpired("pdftotext",5)):
            self.assertEqual(recover(b"pdf",r["primary"],doc),{})
        with patch("scanner.local_vbhn.shutil.which",return_value=None):
            self.assertEqual(recover(b"pdf",r["primary"],doc),{})

    def test_scoped_cache_and_historical_row_guard(self):
        old={"doc_number":REF,"doc_type":"Văn bản hợp nhất","header_evidence":True,"title":"Văn bản hợp nhất số "+REF}
        with patch("scanner.local_vbhn.shutil.which",return_value="/usr/bin/pdftotext"):
            self.assertTrue(needs_review(old))
            self.assertFalse(needs_review({**old,"local_vbhn_checked":1}))
            self.assertFalse(needs_review({**old,"doc_number":"148/2026/VBHN-TT-BTC"}))
        self.assertTrue(local_pdf_missing_subject(old["title"],old["doc_type"],REF,URL))
        self.assertTrue(local_pdf_missing_subject(old["title"],old["doc_type"],REF,quote(URL,safe=":/")))
        self.assertFalse(local_pdf_missing_subject(ROWS[0]["expected"]["title"],old["doc_type"],REF,URL))
        self.assertFalse(local_pdf_missing_subject(old["title"],old["doc_type"],REF,URL.replace("/2925/","/1/")))
        self.assertEqual(replay_block_reason({"link":URL,"doc_number":REF,"fingerprint":FP},set()),
                         "audited_attachment_metadata_pending_repair")
        self.assertNotEqual(replay_block_reason({"link":URL,"doc_number":REF,"fingerprint":"0"*64},set()),
                            "audited_attachment_metadata_pending_repair")
