import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from scanner import deep_article_memory as m

class ListingChangeTests(unittest.TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.patcher=patch.object(m,"PATH",Path(self.tmp.name)/"memory.json")
        self.patcher.start()
        self.addCleanup(self.patcher.stop)
        self.source="https://example.org/news"
        self.url="https://example.org/news/article-12345"
    def entry(self,**kw):
        return dict({"link":self.url,"title":"Công bố văn bản"},**kw)
    def test_unchanged_cache_and_changed_title(self):
        self.assertEqual(m.register(self.source,[self.entry()])["new"],1)
        m.record(self.source,self.url,"Công bố văn bản",[{"link":"https://example.org/a.pdf"}],[],1)
        self.assertEqual(m.register(self.source,[self.entry()])["unchanged"],1)
        self.assertIsNotNone(m.cached(self.source,self.url))
        changed=self.entry(title="Công bố văn bản - bổ sung file")
        self.assertEqual(m.register(self.source,[changed])["changed"],1)
        self.assertIsNone(m.cached(self.source,self.url))
        self.assertEqual(len(m.lookup(self.source,self.url)["rows"]),1)
        self.assertEqual(changed["_deep_change"],"changed")
    def test_attachment_change(self):
        m.register(self.source,[self.entry()])
        item=self.entry(attachment_candidates=[{"url":"https://example.org/new.pdf"}])
        self.assertEqual(m.register(self.source,[item])["changed"],1)
    def test_fresh_and_backlog_share_slots(self):
        old=self.entry(link=self.url+"-old")
        m.register(self.source,[old])
        fresh=[self.entry(link=self.url+str(i)) for i in range(10)]
        m.register(self.source,fresh)
        due=m.due(self.source,exclude=[x["link"] for x in fresh])
        ordered=m.prioritize(fresh,due)
        self.assertEqual(ordered[0]["link"],fresh[0]["link"])
        self.assertEqual(ordered[1]["link"],old["link"])
        self.assertEqual(len(ordered),11)
    def test_signatures_ignore_scrape_timestamp(self):
        self.assertEqual(m.listing_signature(self.entry(published_date="2026-12-10")),
                         m.listing_signature(self.entry(published_date="2026-12-11")))
