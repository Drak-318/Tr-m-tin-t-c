import unittest
from datetime import datetime,timezone
from scanner.sitemap_discovery import parse_sitemap,same_host
import re
class SitemapTests(unittest.TestCase):
    def test_lastmod_never_issue_date_and_no_external(self):
        body=b'''<urlset><url><loc>https://example.gov.vn/news/nghi-dinh-moi.html</loc><lastmod>2026-12-10</lastmod></url><url><loc>https://evil.invalid/news/fake.html</loc><lastmod>2026-12-10</lastmod></url><url><loc>https://example.gov.vn/news/old.html</loc><lastmod>2026-01-01</lastmod></url></urlset>'''
        kind,rows=parse_sitemap(body,"https://example.gov.vn",now=datetime(2026,12,11,tzinfo=timezone.utc),path_regex=re.compile("news/"))
        self.assertEqual(kind,"urlset");self.assertEqual(len(rows),1)
        self.assertIsNone(rows[0]["published_date"]);self.assertNotIn("issue_date",rows[0])
        self.assertFalse(same_host("https://example.gov.vn.evil.invalid","https://example.gov.vn"))
    def test_xml_entity_rejected(self):
        with self.assertRaises(ValueError):parse_sitemap(b'<!DOCTYPE foo><urlset/>',"https://example.gov.vn")
