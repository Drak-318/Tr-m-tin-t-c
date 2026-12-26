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

    def test_registry_review_seed_does_not_fabricate_listing_change_or_reset_receipt(self):
        seeds=[self.entry(link=self.url+"-seed-"+str(i)) for i in range(6)]
        listing=[self.entry()]
        counts=m.register(self.source,listing,seed_items=seeds)
        self.assertEqual(counts,{"new":1,"changed":0,"unchanged":0,"seeded":6})
        self.assertEqual(len(listing),1)
        self.assertEqual(len(m.due(self.source,limit=3,exclude=[self.url])),3)
        url=seeds[0]["link"]
        m.record(self.source,url,"Verified historical seed",[{"link":"https://example.org/a.pdf"}],[],1)
        prior=m.lookup(self.source,url)
        self.assertEqual(m.register(self.source,[self.entry()],seed_items=seeds)["seeded"],0)
        self.assertEqual(m.lookup(self.source,url),prior)
        self.assertEqual(m.stats(self.source),{"pending":6,"checked":1})

class ContextualLawSearchTests(unittest.TestCase):
    def test_observed_number_is_search_hint_only(self):
        from urllib.parse import parse_qs,urlsplit
        from scanner.session_watch import law_search_url,law_scope,law_candidate
        target={"id":22,"title":"Luật Đấu thầu","query_title":"Luật Đấu thầu",
                "observed_number":"60/2026/QH16"}
        query=parse_qs(urlsplit(law_search_url([target])).query)["q"][0]
        self.assertIn('"60/2026/QH16"',query)
        self.assertIn('OR "Luật Đấu thầu"',query)
        self.assertEqual(law_scope("Luật Đấu thầu số 61/2026/QH16","61/2026/QH16","Luật",[target],2026),"allowed")
        item={"title":"Nghị quyết 60/2026/QH16","link":"https://vanban.chinhphu.vn/?docid=123"}
        self.assertFalse(law_candidate(item,[target],2026))

class DuplicateListingTests(unittest.TestCase):
    setUp=ListingChangeTests.setUp
    entry=ListingChangeTests.entry
    def test_duplicate_urls_stable_across_order(self):
        variants=[self.entry(title="Tin mới"),self.entry(title="Thông tư mới")]
        self.assertEqual(m.register(self.source,variants)["new"],1)
        self.assertEqual(m.register(self.source,list(reversed([dict(x) for x in variants])))["changed"],0)
    def test_legal_titles_preferred(self):
        ordinary=self.entry(link=self.url+"-1",title="Hội nghị")
        legal=self.entry(link=self.url+"-2",title="Thông tư mới")
        m.register(self.source,[ordinary,legal])
        self.assertEqual(m.prioritize([ordinary,legal],[])[0]["link"],legal["link"])

class ArticleRefreshTests(unittest.TestCase):
    setUp=ListingChangeTests.setUp
    entry=ListingChangeTests.entry
    def test_expired_checked_article_revisited_without_listing_change(self):
        from datetime import timedelta
        item=self.entry()
        m.register(self.source,[item])
        m.record(self.source,self.url,item["title"],[],[],0)
        self.assertFalse(m.refresh_due(self.source,[self.entry()]))
        with patch.object(m,"now",return_value=m.now()+timedelta(hours=7)):
            refresh=m.refresh_due(self.source,[self.entry()])
            self.assertEqual(len(refresh),1)
            self.assertTrue(m.prioritize([self.entry()],refresh)[0]["_deep_refresh"])
            self.assertFalse(m.refresh_due(self.source,[]))

    def test_new_attachment_under_same_article(self):
        m.register(self.source,[self.entry()])
        self.assertFalse(m.record(self.source,self.url,"Thông tư",[],[],0))
        self.assertTrue(m.record(self.source,self.url,"Thông tư",[],[{"url":"https://example.org/file.pdf"}],1))
        self.assertFalse(m.record(self.source,self.url,"Thông tư",[],[{"url":"https://example.org/file.pdf"}],1))
