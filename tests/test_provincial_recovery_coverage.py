import unittest
from datetime import datetime
from zoneinfo import ZoneInfo
from scanner.provincial_recovery import select_recovery_feeds
from scanner.fast_lane import observed_reference_coverage


class ProvincialRecoveryCoverageTests(unittest.TestCase):
    def test_bounded_host_rotation_and_access_restrictions(self):
        sources=[
            {"url":"https://bacninh.gov.vn/van-ban","name":"BN","last_error":"CONNECTION: reset"},
            {"url":"https://bacninh.gov.vn/chi-dao","name":"BN 2","last_error":"TIMEOUT: read timed out"},
            {"url":"https://syt.lamdong.gov.vn/van-ban","name":"LD","last_error":"TIMEOUT: read timed out"},
            {"url":"https://ninhbinh.gov.vn/van-ban","name":"NB","last_error":"CONNECTION: reset"},
            {"url":"https://snv.bacninh.gov.vn/van-ban","name":"Blocked","last_error":"HTTP 403","http_status":403},
            {"url":"https://sxd.lamdong.gov.vn/van-ban","name":"Proxy","last_error":"CONNECTION: proxy","http_status":407},
            {"url":"https://sgddt.bacninh.gov.vn/van-ban","name":"held","last_error":"TIMEOUT: read timed out","defer_reason":"worker_coverage"},
        ]
        chose=select_recovery_feeds(sources,[],history=[{"provincial_recovery":[{"host":"bacninh.gov.vn"}]}])
        self.assertEqual({r["host"] for r in chose},{"syt.lamdong.gov.vn","ninhbinh.gov.vn"})
        self.assertTrue(all("news.google.com/rss" in r["source"]["url"] and r["config"]["allowed_final_domains"]==[r["host"]] for r in chose))
        self.assertTrue(all(r["source"]["provincial_recovery"] for r in chose))
        self.assertEqual(select_recovery_feeds(sources,[],limit=0),[])

    def test_independent_coverage_requires_distinct_publishers_and_own_evidence(self):
        today=datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).date()
        number=f"211/{today.year}/TT-BTC"
        other=f"212/{today.year}/TT-BTC"
        row={"title":"Thông tư "+number+" quy định về phí","doc_number":number,"issue_date":today.isoformat()}
        citation={"title":"Triển khai Thông tư "+other,"doc_number":other,"issue_date":today.isoformat()}
        def entry(url,doc):
            return ({"url":url,"group":"Văn Bản TW"},{"items":[{**doc,"link":url}]})
        results={
            0:entry("https://vanban.chinhphu.vn/?docid=211",row),
            1:entry("https://xaydungchinhsach.chinhphu.vn/article-211.htm",row),
            2:entry("https://luatvietnam.vn/van-ban/211-d1.html",row),
            3:entry("https://thuvienphapluat.vn/van-ban/abc.aspx",citation),
        }
        m=observed_reference_coverage(results,{"documents":{}},{},{"items":{}},[])
        self.assertEqual(m["observed"],1)
        self.assertEqual(m["independently_observed"],1)
        self.assertEqual(m["independent_unaccounted_percent"],100.0)
        self.assertEqual(m["independent_unaccounted_sample"][0]["publishers"],["chinhphu.vn","luatvietnam.vn"])
        del results[2]
        m=observed_reference_coverage(results,{"documents":{}},{},{"items":{}},[])
        self.assertEqual(m["independently_observed"],0)
        self.assertIsNone(m["independent_unaccounted_percent"])
