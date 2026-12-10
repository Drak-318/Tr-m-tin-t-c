import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import patch
from scanner import persistent_memory as m
from scanner.collectors import parse_html_items
class CheckpointTests(unittest.TestCase):
    def test_prefix_ack_preserves_remaining_packages(self):
        with TemporaryDirectory() as d,patch.object(m,"EXPORT_QUEUE_PATH",Path(d)/"q.json"):
            m.enqueue_sheets_export({"new_docs":[],"source_status":[{"url":"a"}]})
            m.enqueue_sheets_export({"new_docs":[],"source_status":[{"url":"b"}]})
            rows=m.load_sheets_export_queue()
            m.acknowledge_sheets_exports({},[rows[0]],prefix_count=1)
            self.assertEqual(m.load_sheets_export_queue(),rows[1:])
    def test_invalid_anchor_does_not_discard_valid_listing(self):
        items,_=parse_html_items('<a href="http://[bad">Thông tư 1/2026/TT-BTC quy định thuế</a><a href="/good">Thông tư 2/2026/TT-BTC quy định thuế</a>',"https://example.gov.vn/list",{})
        self.assertEqual(len(items),1)
        self.assertEqual(items[0]["link"],"https://example.gov.vn/good")
