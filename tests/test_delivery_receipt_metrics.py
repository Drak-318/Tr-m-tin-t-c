import unittest
from unittest.mock import patch
from scanner import sheets


class DeliveryReceiptMetricsTests(unittest.TestCase):
    def docs(self, count):
        return [{"identity":f"id-{i}","link":f"https://example.gov.vn/doc/{i}"} for i in range(count)]

    def test_mixed_receipts_do_not_claim_attribution_or_new_archived_rows(self):
        docs=self.docs(4)
        statuses=["visible","visible","alias_visible","archived"]
        receipts={(d["identity"],d["link"]):status for d,status in zip(docs,statuses)}
        with patch("scanner.sheets._post",return_value={"status":"saved","added":1,"skipped_duplicates":3}) as send, \
             patch("scanner.delivery_reconciliation.audit",return_value=receipts) as audit:
            result=sheets.save_results_in_batches(docs,[],receiver={"delivery_audit":1})
        self.assertEqual(result["added"],1)
        self.assertEqual(result["acknowledged_docs"],4)
        self.assertEqual(result["visible_docs"],2)
        self.assertEqual(result["visible_without_added_min"],1)
        self.assertEqual(result["alias_visible_docs"],1)
        self.assertEqual(result["archived_docs"],1)
        self.assertEqual(result["unaudited_docs"],0)
        send.assert_called_once()
        audit.assert_called_once()

    def test_old_receiver_receipt_not_readback(self):
        with patch("scanner.sheets._post",return_value={"status":"saved","added":0,"skipped_duplicates":2}), \
             patch("scanner.delivery_reconciliation.audit") as audit:
            result=sheets.save_results_in_batches(self.docs(2),[],receiver={"version":"15.3"})
        audit.assert_not_called()
        self.assertEqual(result["acknowledged_docs"],2)
        self.assertEqual(result["unaudited_docs"],2)
        self.assertEqual(result["visible_docs"],0)
        self.assertEqual(result["visible_without_added_min"],0)

    def test_missing_readback_never_returns_acknowledgement(self):
        doc=self.docs(1)[0]
        with patch("scanner.sheets._post",return_value={"status":"saved","added":1,"skipped_duplicates":0}), \
             patch("scanner.delivery_reconciliation.audit",return_value={(doc["identity"],doc["link"]):"missing"}):
            with self.assertRaisesRegex(RuntimeError,"chưa xuất hiện"):
                sheets.save_results_in_batches([doc],[],receiver={"delivery_audit":1})

    def test_empty_metadata_is_not_document_receipt(self):
        with patch("scanner.sheets._post",return_value={"status":"saved","added":0,"review_updated":2}), \
             patch("scanner.delivery_reconciliation.audit") as audit:
            result=sheets.save_results_in_batches([],[],receiver={"delivery_audit":1})
        audit.assert_not_called()
        self.assertEqual(result["review_updated"],2)
        self.assertEqual({k:result[k] for k in sheets.empty_delivery_receipts()},sheets.empty_delivery_receipts())

    def test_receipt_aggregation_keeps_counts_separate(self):
        result=sheets.empty_delivery_receipts()
        sheets.accumulate_delivery_receipts(result,{"acknowledged_docs":7,"visible_docs":7,"visible_without_added_min":7})
        sheets.accumulate_delivery_receipts(result,{"acknowledged_docs":2,"visible_docs":1,"archived_docs":1})
        self.assertEqual(result,{"acknowledged_docs":9,"visible_docs":8,"alias_visible_docs":0,
            "archived_docs":1,"unaudited_docs":0,"visible_without_added_min":7})

    def test_failure_diagnostics_distinguish_save_and_readback_without_secret(self):
        import io
        from contextlib import redirect_stdout
        for phase in ("save_reply","readback"):
            out=io.StringIO()
            with patch("scanner.sheets._post",side_effect=RuntimeError("private payload") if phase=="save_reply" else None,
                       return_value={"status":"saved","added":1,"skipped_duplicates":0}), \
                 patch("scanner.delivery_reconciliation.audit",side_effect=RuntimeError("private payload")), redirect_stdout(out):
                with self.assertRaises(RuntimeError):
                    sheets.save_results_in_batches(self.docs(1),[],receiver={"delivery_audit":1})
            self.assertIn("phase="+phase,out.getvalue())
            self.assertNotIn("private payload",out.getvalue())


class OperationsSummaryReceiptTests(unittest.TestCase):
    def test_actual_receiver_summary_preserves_zero_and_unknown(self):
        import shutil
        import subprocess
        from pathlib import Path
        node=shutil.which("node")
        if not node:
            self.skipTest("Node.js not installed")
        code=Path("apps_script/Code.gs").read_text(encoding="utf-8")
        start=code.index("function operationsSummary_(")
        end=code.index("// Readback reconciliation:",start)
        script=code[start:end]+r"""
const assert=require("assert");
const CONFIG={TIMEZONE:"Asia/Ho_Chi_Minh"};
const Utilities={formatDate:()=>"28/12/2026 08:18:10"};
const SpreadsheetApp={flush:()=>{}};
let last;
const sh={getLastRow:()=>19,setFrozenRows:()=>{},getRange:()=>({
    getDisplayValues:()=>[["Chỉ số","Giá trị"]],
    setValues:(values)=>{last=values;},
    setFontWeight:()=>({setBackground:()=>{}})
})};
const ss={getSheetByName:()=>sh};
operationsSummary_(ss,{metrics:{saved:0,acknowledged_docs:7,visible_docs:7,visible_without_added_min:7}});
let map=Object.fromEntries(last);
assert.strictEqual(last.length,19);
assert.strictEqual(map["Số thêm mới theo phản hồi"],0);
assert.strictEqual(map["Hồ sơ đối soát hiện diện đúng link"],7);
assert.strictEqual(map["Hiện diện không quy được cho số thêm mới (ít nhất)"],7);
assert.strictEqual(map["Hồ sơ đã lưu trữ"],"Chưa có số liệu");
operationsSummary_(ss,{metrics:{saved:2}});
map=Object.fromEntries(last);
assert.strictEqual(last.length,19);
assert.strictEqual(map["Số thêm mới theo phản hồi"],2);
assert.strictEqual(map["Hồ sơ đối soát hiện diện đúng link"],"Chưa có số liệu");
"""
        run=subprocess.run([node,"-e",script],capture_output=True,text=True)
        self.assertEqual(run.returncode,0,run.stderr)
