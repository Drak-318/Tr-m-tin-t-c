import json
import tempfile
import unittest
from pathlib import Path

from scanner.state_merge import merge_seen_documents, merge_scan_history, merge_state_files

class StateMergeTests(unittest.TestCase):

    def test_scoped_receipt_merge_matches_existing_semantics_and_preserves_other_bytes(self):
        import shutil
        from scanner.state_merge import merge_scoped_state_files
        from scripts.state_generation import SCOPES
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)/"root"; baseline=Path(temp)/"full"; local=Path(temp)/"local"
            for folder in (root,baseline,local):
                (folder/"data").mkdir(parents=True)
            initial={"seen_documents":{"version":1,"documents":{"old":{"last_seen":"2026-12-23"}},"urls":{"https://example.invalid/old":"old"}},
                     "pdf_completion_queue":{"version":1,"items":{"conflict":{"status":"ready","last_error":"URL_CONFLICT"},"ack":{"status":"ready"}}},
                     "document_trace":{"documents":{"old":{"last_updated_at":"2026-12-23"}}},
                     "review_queue":{"items":{"lead":{"attempts":1,"status":"pending"}}},
                     "sheets_export_queue":{"items":[{"queued_at":"old","new_docs":[{"identity":"old"}]}]},
                     "scan_history":[{"finished_at":"2026-12-23","sources":4}],
                     "document_relationships":[{"source_doc_number":"Đang cập nhật"}]}
            for name,value in initial.items():
                (root/"data"/(name+".json")).write_text(json.dumps(value))
            for writer in ("pdf_publish","delivery"):
                scope=SCOPES[writer]
                for path in scope: shutil.copyfile(root/path,local/path)
                (local/"data/pdf_completion_queue.json").write_text(json.dumps({"version":1,"items":{"conflict":{"status":"ready","last_error":"URL_CONFLICT"},"ack":{"status":"delivered"}}}))
                if writer=="delivery":
                    (local/"data/sheets_export_queue.json").write_text(json.dumps({"items":[]}))
                for path in (root/"data").glob("*.json"): shutil.copyfile(path,baseline/"data"/path.name)
                before={str(path.relative_to(root)):path.read_bytes() for path in (root/"data").glob("*.json")}
                merge_state_files(local,baseline)
                result=merge_scoped_state_files(local,root,writer)
                self.assertEqual(result["scoped_files"],len(scope))
                for path in scope:self.assertEqual((root/path).read_bytes(),(baseline/path).read_bytes())
                for path,data in before.items():
                    if path not in scope:self.assertEqual((root/path).read_bytes(),data)
                self.assertEqual(json.loads((root/"data/pdf_completion_queue.json").read_text())["items"]["conflict"]["last_error"],"URL_CONFLICT")
                self.assertEqual(json.loads((root/"data/pdf_completion_queue.json").read_text())["items"]["ack"]["status"],"delivered")
                if writer=="delivery":self.assertEqual(json.loads((root/"data/sheets_export_queue.json").read_text())["items"],[])
                for file in (local/"data").glob("*.json"):file.unlink()
            # Missing/extra scope cannot partially apply or change current receipts.
            before={p:p.read_bytes() for p in (root/"data").glob("*.json")}
            with self.assertRaisesRegex(ValueError,"Incomplete or out-of-scope"):
                merge_scoped_state_files(local,root,"pdf_publish")
            for path in SCOPES["pdf_publish"]:shutil.copyfile(root/path,local/path)
            shutil.copyfile(root/"data/review_queue.json",local/"data/review_queue.json")
            with self.assertRaisesRegex(ValueError,"Incomplete or out-of-scope"):
                merge_scoped_state_files(local,root,"pdf_publish")
            for path,raw in before.items():self.assertEqual(path.read_bytes(),raw)

    def test_source_audit_scoped_publish_without_third_party_packages(self):
        import subprocess
        import sys
        from scanner.state_merge import merge_scoped_state_files
        repo=Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)/"root"; local=Path(temp)/"audit"
            for folder in (root,local):
                (folder/"data").mkdir(parents=True)
            retry="data/source_retry_queue.json"
            u="https://example.gov.vn/van-ban"
            current={"status":"recovered","recovered_at":"2026-12-30T10:00:00+00:00"}
            (root/retry).write_text(json.dumps({"items":{u:current},"updated_at":"2026-12-30T10:00:00+00:00"}))
            # Other writer state must be byte-identical, including formatting.
            (root/"data/scan_history.json").write_text('[ {"run_id":"old"} ]')
            (root/"data/sheets_export_queue.json").write_text('{"items": [ {"queued_at":"pending"} ]}')
            def run_at(stamp):
                (local/retry).write_text(json.dumps({"items":{u:{"status":"retry_pending","last_failed_at":stamp}},"updated_at":stamp}))
                result=subprocess.check_output([sys.executable,"-S","-m","scanner.state_merge",
                    "--local-dir",str(local),"--repo-root",str(root),"--writer","source_audit"],cwd=repo,text=True)
                self.assertIn('"scoped_files": 1',result)
            before={p:p.read_bytes() for p in (root/"data").glob("*.json") if p!=root/retry}
            for stamp in ("2026-12-30T09:59:59+00:00","2026-12-30T10:00:00+00:00"):
                run_at(stamp)
                self.assertEqual(json.loads((root/retry).read_text())["items"][u],current)
            run_at("2026-12-30T10:00:01+00:00")
            self.assertEqual(json.loads((root/retry).read_text())["items"][u]["status"],"retry_pending")
            for p,value in before.items():self.assertEqual(p.read_bytes(),value)
            subprocess.check_call([sys.executable,"-S","-m","scripts.state_publish","--help"],cwd=repo,stdout=subprocess.DEVNULL)
            # A malformed or extra artifact cannot touch even the owned file.
            snapshot=(root/retry).read_bytes()
            (local/"data/sheets_export_queue.json").write_text('{"items":[]}')
            with self.assertRaisesRegex(ValueError,"Incomplete or out-of-scope"):
                merge_scoped_state_files(local,root,"source_audit")
            self.assertEqual((root/retry).read_bytes(),snapshot)
            (local/"data/sheets_export_queue.json").unlink()
            (local/retry).write_text('{"items": []}')
            with self.assertRaisesRegex(ValueError,"Invalid runtime state collection"):
                merge_scoped_state_files(local,root,"source_audit")
            self.assertEqual((root/retry).read_bytes(),snapshot)

    def test_retry_state_audit_older_or_tied_observation_cannot_overwrite_authority(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)/"repo"; local=Path(temp)/"local"
            (root/"data").mkdir(parents=True); (local/"data").mkdir(parents=True)
            url="https://example.gov.vn/van-ban"
            remote={"status":"recovered","recovered_at":"2026-12-25T10:00:00+00:00","attempts":3}
            def write(at):
                (local/"data/source_retry_queue.json").write_text(json.dumps({"items":{url:{
                    "status":"retry_pending","last_failed_at":at,"attempts":2}}}))
            path=root/"data/source_retry_queue.json"
            path.write_text(json.dumps({"items":{url:remote}}))
            for at in ("2026-12-25T09:59:59+00:00","2026-12-25T10:00:00+00:00"):
                write(at)
                merge_state_files(local,root)
                self.assertEqual(json.loads(path.read_text())["items"][url],remote)
            write("2026-12-25T10:00:01+00:00")
            merge_state_files(local,root)
            self.assertEqual(json.loads(path.read_text())["items"][url]["status"],"retry_pending")

    def test_sequence_audit_retry_state_merges_latest_attempt(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)/"repo"; local=Path(temp)/"local"
            (root/"data").mkdir(parents=True); (local/"data").mkdir(parents=True)
            (root/"data/sequence_audit_state.json").write_text(json.dumps({
                "version":1,"references":{"414/2026/NĐ-CP":{"status":"no_result","last_checked_at":"2026-11-28T00:00:00+00:00"}}
            }),encoding="utf-8")
            (local/"data/sequence_audit_state.json").write_text(json.dumps({
                "version":1,"references":{"414/2026/NĐ-CP":{"status":"found","last_checked_at":"2026-11-29T00:00:00+00:00"}}
            }),encoding="utf-8")
            merge_state_files(local,root)
            merged=json.loads((root/"data/sequence_audit_state.json").read_text(encoding="utf-8"))
            self.assertEqual(merged["references"]["414/2026/NĐ-CP"]["status"],"found")

    def test_full_merge_reports_written_state_without_remerging(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)/"root"; local=Path(temp)/"local"
            for folder in (root,local):
                (folder/"data").mkdir(parents=True)
            for folder,identity in ((root,"old"),(local,"new")):
                (folder/"data/seen_documents.json").write_text(json.dumps({
                    "documents":{identity:{"last_seen":"2026-12-31"}},
                    "urls":{"https://example.invalid/"+identity:identity}}))
                (folder/"data/scan_history.json").write_text(json.dumps([
                    {"finished_at":"2026-12-30T10:00:00Z","run_id":identity}]))
            with patch("scanner.state_merge.merge_scan_history",wraps=merge_scan_history) as history, \
                 patch("scanner.state_merge.merge_seen_documents",wraps=merge_seen_documents) as seen:
                summary=merge_state_files(local,root)
                self.assertEqual(history.call_count,1)
                self.assertEqual(seen.call_count,1)
            self.assertEqual(summary["documents"],len(json.loads((root/"data/seen_documents.json").read_text())["documents"]))
            self.assertEqual(summary["history"],len(json.loads((root/"data/scan_history.json").read_text())))
            self.assertEqual(summary["documents"],2)
            self.assertEqual(summary["history"],2)

    def test_seen_documents_union_preserves_distinct_local_authorities(self):
        remote = {"version":1,"documents":{"a":{"doc_number":"12/QĐ-UBND","agency":"UBND tỉnh A","last_seen":"2026-11-01"}},
                  "urls":{"https://a.gov.vn/12":"a"}}
        local = {"version":1,"documents":{"b":{"doc_number":"12/QĐ-UBND","agency":"UBND tỉnh B","last_seen":"2026-11-02"}},
                 "urls":{"https://b.gov.vn/12":"b"}}
        merged = merge_seen_documents(remote,local)
        self.assertEqual(set(merged["documents"]),{"a","b"})
        self.assertIn("https://a.gov.vn/12",merged["urls"])
        self.assertIn("https://b.gov.vn/12",merged["urls"])

    def test_scan_history_merges_without_duplicate_rows(self):
        a = {"finished_at":"2026-11-01T00:00:00Z","collected":10}
        b = {"finished_at":"2026-11-02T00:00:00Z","collected":20}
        self.assertEqual(merge_scan_history([a],[a,b]),[a,b])


    def test_export_queue_acknowledgement_clears_previous_jobs(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)/"repo"; local=Path(temp)/"local"
            (root/"data").mkdir(parents=True); (local/"data").mkdir(parents=True)
            (root/"data/sheets_export_queue.json").write_text(
                json.dumps({"version":1,"items":[{"queued_at":"old","new_docs":[1]}]}),encoding="utf-8")
            (local/"data/sheets_export_queue.json").write_text(
                json.dumps({"version":1,"items":[]}),encoding="utf-8")
            merge_state_files(local,root)
            result=json.loads((root/"data/sheets_export_queue.json").read_text(encoding="utf-8"))
            self.assertEqual(result["items"],[])

    def test_bootstrap_marker_is_persisted_after_memory_merge(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)/"repo"; local=Path(temp)/"local"
            (root/"data").mkdir(parents=True); (local/"data").mkdir(parents=True)
            marker={"completed_at":"2026-11-17T12:00:00Z","urls":937}
            (local/"data/sheets_bootstrap.json").write_text(json.dumps(marker),encoding="utf-8")
            merge_state_files(local,root)
            saved=json.loads((root/"data/sheets_bootstrap.json").read_text(encoding="utf-8"))
            self.assertEqual(saved,marker)

    def test_merge_state_files_keeps_remote_and_local_relationships(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)/"repo"; local=Path(temp)/"local"
            (root/"data").mkdir(parents=True); (local/"data").mkdir(parents=True)
            (root/"data/seen_documents.json").write_text(json.dumps({"version":1,"documents":{"r":{"last_seen":"2026-11-01"}},"urls":{}}))
            (local/"data/seen_documents.json").write_text(json.dumps({"version":1,"documents":{"l":{"last_seen":"2026-11-02"}},"urls":{}}))
            (root/"data/scan_history.json").write_text('[{"finished_at":"2026-11-01"}]')
            (local/"data/scan_history.json").write_text('[{"finished_at":"2026-11-02"}]')
            (root/"data/document_relationships.json").write_text('[{"source_url":"https://a.gov.vn/1","source_doc_number":"1/2026/QĐ-UBND","referenced_doc_number":"1/2026/NĐ-CP","relation_type":"can_cu"}]')
            (local/"data/document_relationships.json").write_text('[{"source_url":"https://b.gov.vn/2","source_doc_number":"2/2026/QĐ-UBND","referenced_doc_number":"2/2026/NĐ-CP","relation_type":"trien_khai"},{"source_url":"https://noise.gov.vn/3","source_doc_number":"","referenced_doc_number":"3/2026/NĐ-CP","relation_type":"trien_khai"}]')
            (local/"data/relationship_scan_state.json").write_text('{"next_candidate":3}')
            result=merge_state_files(local,root)
            self.assertEqual(result["documents"],2)
            self.assertEqual(result["history"],2)
            self.assertEqual(result["relationships"],2)
            self.assertEqual(json.loads((root/"data/relationship_scan_state.json").read_text())["next_candidate"],3)

    def test_discovered_sources_merge_preserves_activated_sources(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)/"repo"; local=Path(temp)/"local"
            (root/"data").mkdir(parents=True); (local/"data").mkdir(parents=True)
            remote={"version":1,"items":{
                "https://a.gov.vn/van-ban":{"url":"https://a.gov.vn/van-ban","status":"pending","attempts":1}
            }}
            local_state={"version":1,"items":{
                "https://a.gov.vn/van-ban":{"url":"https://a.gov.vn/van-ban","status":"active","attempts":2},
                "https://b.gov.vn/van-ban":{"url":"https://b.gov.vn/van-ban","status":"pending","attempts":0}
            }}
            (root/"data/discovered_sources.json").write_text(json.dumps(remote),encoding="utf-8")
            (local/"data/discovered_sources.json").write_text(json.dumps(local_state),encoding="utf-8")
            merge_state_files(local,root)
            merged=json.loads((root/"data/discovered_sources.json").read_text(encoding="utf-8"))
            self.assertEqual(merged["items"]["https://a.gov.vn/van-ban"]["status"],"active")
            self.assertIn("https://b.gov.vn/van-ban",merged["items"])


    def test_document_trace_merge_keeps_latest_state_and_is_bounded(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)/"repo"; local=Path(temp)/"local"
            (root/"data").mkdir(parents=True); (local/"data").mkdir(parents=True)
            (root/"data/document_trace.json").write_text(json.dumps({
                "version":1,"documents":{
                    "same":{"key":"same","latest_status":"collected","last_updated_at":"2026-11-28T00:00:00+00:00"},
                    "remote":{"key":"remote","latest_status":"duplicate","last_updated_at":"2026-11-28T00:00:00+00:00"}
                }
            }),encoding="utf-8")
            (local/"data/document_trace.json").write_text(json.dumps({
                "version":1,"documents":{
                    "same":{"key":"same","latest_status":"sheets_acknowledged","last_updated_at":"2026-11-29T00:00:00+00:00"},
                    "local":{"key":"local","latest_status":"ready_for_delivery","last_updated_at":"2026-11-29T00:00:00+00:00"}
                }
            }),encoding="utf-8")
            merge_state_files(local,root)
            merged=json.loads((root/"data/document_trace.json").read_text(encoding="utf-8"))
            self.assertEqual(set(merged["documents"]),{"same","remote","local"})
            self.assertEqual(merged["documents"]["same"]["latest_status"],"sheets_acknowledged")



if __name__ == "__main__": unittest.main()
