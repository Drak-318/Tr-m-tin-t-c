import json
import unittest
from datetime import datetime
from tempfile import TemporaryDirectory
from pathlib import Path
from scanner.normalizer import is_too_old
from scanner.config import config_for_source, load_source_config
from scanner.receipt_review import reconcile
from scanner.worker_exchange import same_inbox_record
from scanner.fast_lane import observed_reference_coverage
from scanner.pdf_backlog_report import report_rows
from scanner.deep_document_discovery import is_article


class DecemberRollover(unittest.TestCase):
    def test_vietnam_midnight_and_sixty_days(self):
        now = datetime.fromisoformat("2026-12-31T17:01:00+00:00")
        for day, old in [("2026-11-01", True), ("2026-11-02", False), ("2026-12-31", False)]:
            self.assertEqual(is_too_old("Thông tư", "80/2026/TT-BKHCN", now=now, issue_date=day), old)

    def test_school_detail(self):
        host = "https://thcsnguyenhuetanphu.hcm.edu.vn"
        self.assertTrue(is_article(host+"/van-ban/quy-dinh/vbct/100/200"))
        self.assertFalse(is_article(host+"/van-ban/vbplus/0/0/0/0"))

    def test_category_routes(self):
        import csv
        with open("danh_sach_nguon.csv",encoding="utf-8-sig") as handle:
            rows = list(csv.DictReader(handle))
        config = load_source_config()
        for url in ("https://myquy.tayninh.gov.vn/che-do-chinh-sach-phap-luat/",
                    "https://thcsnguyenhuetanphu.hcm.edu.vn/van-ban/vbplus/0/0/0/0",
                    "https://congkhaivanban.angiang.gov.vn/"):
            matches = [r for r in rows if r["url"].rstrip("/") == url.rstrip("/")]
            self.assertEqual(len(matches), 1)
            self.assertTrue(config_for_source(matches[0], config)["deep_document_discovery"])

    def test_browser_province_conflict(self):
        a = dict(doc_number="10/2026/QĐ-UBND", identity="province:a")
        self.assertFalse(same_inbox_record(a,dict(a,identity="province:b"),True))
        self.assertTrue(same_inbox_record(a,a,True))

    def test_no_sample_is_unknown(self):
        sources = {i:({"url":"https://example.gov.vn/?page="+str(i)},{"primary_access_ok":bool(i)}) for i in (0,1)}
        rows = observed_reference_coverage(sources,{}, {}, {}, [])["unsampled_sources"]
        self.assertEqual(len({r["source_id"] for r in rows}),2)
        self.assertTrue(all(r["gap_pct"] is None for r in rows))

    def test_conflict_is_not_ready(self):
        rows = report_rows({"items":{"test":{"status":"ready","delivery_error":"DUPLICATE_ROWS"}}})
        self.assertIn("Xung đột",rows[0][1])

    def test_receipt_required_and_repeat_safe(self):
        u = "https://example.gov.vn/doc/1"
        row = dict(identity="id", status="pending", link=u, title="Thông tư 01/2025/TT-BYT",
                   doc_number="01/2025/TT-BYT", agency="Bộ Y tế", worker_origin="Browser B")
        known = dict(row,document_date="2025-01-01",date_basis="issue_date")
        state = {"urls":{u:"id"},"documents":{"id":known}}
        with TemporaryDirectory() as d:
            path=Path(d)/"queue.json"
            path.write_text(json.dumps({"items":{u:row}}))
            self.assertFalse(reconcile(state,path))
            known["sheets_receipt"]=[row["doc_number"],row["agency"],u]
            self.assertEqual(len(reconcile(state,path)),1)
            self.assertFalse(reconcile(state,path))

    def test_pdf_preflight_timeout_preserves_repair_authorization(self):
        from unittest.mock import patch
        from scanner import pdf_completion as pdf
        ref = "123/2026/TT-BTC"
        url = "https://example.gov.vn/123.pdf"
        row = {"status":"ready","doc_number":ref,"delivery_error":"URL_CONFLICT",
               "proof":{"attachment_url":url}}
        queue = {"items":{ref:row}}
        clock = [0]
        def prepare(*args, **kwargs):
            clock[0] = 100
            return {"doc_number":ref}
        with patch("time.monotonic",side_effect=lambda:clock[0]), \
             patch.object(pdf,"triage_pdf_backlog",return_value={"excluded_old":0,"number_conflict":0}), \
             patch.object(pdf,"repair_receipts",return_value={ref:{"revision":"fixed","url":url}}), \
             patch.object(pdf,"completion_document",side_effect=prepare) as prepared, \
             patch("scanner.sheets.complete_pdf_batch") as send:
            result = pdf.process_queue(queue,{},limit=0,delivery_limit=1,deadline=30,
                                       receiver_health={"version":"15.17"})
        prepared.assert_called_once()
        send.assert_not_called()
        self.assertEqual(result["delivery_requests"],0)
        self.assertNotIn("operator_repair_revision",row)
