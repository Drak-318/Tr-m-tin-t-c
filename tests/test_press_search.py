import unittest
from scanner.press_search import feed_articles
class PressSearchTests(unittest.TestCase):
    def test_without_number(self):
        rows=feed_articles(b'<rss><channel><item><title>Thi vao lop</title><link>https://example.org</link></item></channel></rss>')
        self.assertEqual(rows,[])
        xml='<rss><channel>'+''.join(f'<item><title>Tuyển sinh đầu cấp</title><link>https://{host}/abc-post123.vnp</link></item>' for host in ['www.vietnamplus.vn','bad.example','www.vietnamplus.vn'])+'</channel></rss>'
        self.assertEqual(feed_articles(xml.encode()),['https://www.vietnamplus.vn/abc-post123.vnp'])
