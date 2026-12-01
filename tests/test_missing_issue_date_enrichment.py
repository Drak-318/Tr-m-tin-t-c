import unittest
from unittest.mock import Mock, patch

from scanner.collectors import enrich_items_from_detail


class MissingIssueDateTest(unittest.TestCase):
    def test_known_number_and_type_still_fetch_missing_issue_date(self):
        item = {"title": "Thông tư 12/2026/TT-BTC", "link": "https://example.gov.vn/document/12",
                "doc_number": "12/2026/TT-BTC", "doc_type": "Thông tư",
                "published_date": "2026-11-30"}
        response = Mock()
        response.url = item["link"]
        response.headers = {"Content-Type": "text/html"}
        response.text = "<html><body><p>Ngày ban hành: 25/11/2026</p></body></html>"
        with patch("scanner.collectors.fetch_response", return_value=response) as fetch:
            enrich_items_from_detail(Mock(), [item], "https://example.gov.vn/",
                                     {"detail_metadata_enrichment": True})
        fetch.assert_called_once()
        self.assertEqual(item["issue_date"], "2026-11-25")
        self.assertEqual(item["date_source"], "issue_date_detail")
        self.assertEqual(item["published_date"], "2026-11-30")

    def test_known_issue_date_does_not_require_extra_fetch(self):
        item = {"title": "Thông tư 12/2026/TT-BTC", "link": "https://example.gov.vn/document/12",
                "doc_number": "12/2026/TT-BTC", "doc_type": "Thông tư", "issue_date": "2026-11-25"}
        with patch("scanner.collectors.fetch_response") as fetch:
            enrich_items_from_detail(Mock(), [item], "https://example.gov.vn/",
                                     {"detail_metadata_enrichment": True})
        fetch.assert_not_called()
