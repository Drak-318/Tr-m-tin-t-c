import unittest
from unittest.mock import Mock, patch

import requests
from scanner.collectors import SourceFetchError, parse_feed, _collect_primary, fetch_response


class SourceHealthFeedTest(unittest.TestCase):
    def test_non_feed_xml_is_parser_error(self):
        with self.assertRaises(SourceFetchError) as ctx:
            parse_feed(b"<error>Unavailable</error>")
        self.assertEqual(ctx.exception.kind, "PARSER")

    def test_valid_empty_feed(self):
        self.assertEqual(parse_feed(b"<rss><channel></channel></rss>"), [])

    def test_empty_discovered_feed_falls_back_to_html(self):
        page = Mock()
        page.url = "https://example.gov.vn/"
        page.status_code = 200
        page.headers = {"Content-Type": "text/html"}
        page.text = '<html><head><link rel="alternate" type="application/rss+xml" href="/rss"/></head><body><a href="/vb/12">Thông tư 12/2026/TT-BTC hướng dẫn thực hiện</a></body></html>'
        feed = Mock()
        feed.content = b"<rss><channel></channel></rss>"
        with patch("scanner.collectors.fetch_response", return_value=feed):
            items, pages, status = _collect_primary(Mock(), page.url, {}, 10, 1, initial_response=page)
        self.assertEqual(len(items), 1)
        self.assertEqual(status, 200)

    def test_access_denial_is_distinct_from_rate_limit(self):
        for status, kind in [(403, "ACCESS_RESTRICTED"), (429, "RATE_LIMIT"), (500, "HTTP")]:
            session = Mock()
            response = requests.Response()
            response.status_code = status
            response.url = "https://example.gov.vn/"
            session.get.return_value = response
            with self.assertRaises(SourceFetchError) as ctx:
                fetch_response(session, response.url, {})
            self.assertEqual(ctx.exception.kind, kind)
            self.assertEqual(ctx.exception.http_status, status)
