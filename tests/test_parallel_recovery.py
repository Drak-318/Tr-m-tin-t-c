import unittest
from unittest.mock import patch
from threading import Barrier
from scanner.collectors import parse_feed
from scanner.pdf_completion import process_queue

class ParallelRecoveryTests(unittest.TestCase):
    def test_malformed_rss_preserves_publication_not_update_date(self):
        xml=b'<rss version="2.0"><channel><title>News</title><item><title>Public document</title><link>https://example.gov.vn/doc</link><pubDate>Tue, 08 Dec 2026 01:00:00 GMT</pubDate></item></channel>'
        rows=parse_feed(xml)
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]["link"],"https://example.gov.vn/doc")
        self.assertTrue(rows[0]["published_date"])

    def test_three_pdf_verifications_run_concurrently_and_merge(self):
        refs=["1/2026/NĐ-CP","2/2026/NĐ-CP","3/2026/NĐ-CP"]
        queue={"items":{ref:{"status":"pending","doc_number":ref,"attempts":0,"sources":[]} for ref in refs}}
        barrier=Barrier(3,timeout=3)
        def verify(row):
            barrier.wait()
            row["lookup_status"]="not_found"
            return {}
        with patch("scanner.pdf_completion.find_pdf",side_effect=verify),patch("scanner.pdf_completion.save_queue"),patch("scanner.pdf_completion.process_subjects"),patch("scanner.sheets.check_receiver_version",side_effect=RuntimeError("offline")):
            result=process_queue(queue,{},limit=3)
        self.assertEqual(result["verified_checked"],3)
        self.assertTrue(all(r["attempts"]==1 and r.get("lookup_status")=="not_found" for r in queue["items"].values()))
