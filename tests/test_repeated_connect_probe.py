import unittest
from datetime import datetime, timezone
from unittest.mock import patch, Mock

import requests
from requests.adapters import HTTPAdapter
from scanner.scan_budget import repeated_connect_probe_url
from scanner.collectors import make_session, ExactConnectProbeAdapter, ScanRetry, SourceFetchError, scan_source
from scanner.normalizer import canonicalize_url


class RepeatedConnectProbeTests(unittest.TestCase):
    def setUp(self):
        self.source={"url":"https://snv.example.gov.vn/van-ban?year=2026","name":"Nguồn"}
        self.now=datetime(2026,12,28,16,tzinfo=timezone.utc)
        self.record={"url":canonicalize_url(self.source["url"]),"status":"retry_pending","attempts":14,
            "primary_access_ok":False,"http_status":None,"last_items_collected":0,
            "fallback_used":False,"browser_status":"error:TimeoutError","last_failed_at":"2026-12-28T15:37:28+00:00",
            "last_error":"TIMEOUT: Hết thời gian chờ: HTTPSConnectionPool(host='snv.example.gov.vn', port=443): Max retries exceeded with url: /van-ban?year=2026 (Caused by ConnectTimeoutError('timed out'))"}
    def test_only_exact_due_historical_failed_path_has_probe(self):
        self.assertEqual(repeated_connect_probe_url(self.source,{},self.record,now=self.now),self.source["url"])
        for config in ({"listing_url":"https://snv.example.gov.vn/van-ban?year=2025"},{"mode":"rss"}):
            self.assertEqual(repeated_connect_probe_url(self.source,config,self.record,now=self.now),"")
        for change in ({"attempts":1},{"status":"recovered"},{"primary_access_ok":True},{"http_status":403},
                {"last_items_collected":1},{"fallback_used":True},{"browser_status":"success"},{"browser_status":"no_items"},
                {"last_failed_at":"2026-12-26T15:37:28+00:00"},{"last_failed_at":"2026-12-29T15:37:28+00:00"},
                {"last_failed_at":"invalid"},{"last_error":self.record["last_error"].replace("ConnectTimeoutError","ReadTimeoutError")},
                {"last_error":self.record["last_error"].replace("year=2026","year=2025")},
                {"last_error":self.record["last_error"].replace("snv.example.gov.vn","other.example.gov.vn")},
                {"last_error":self.record["last_error"].replace("port=443","port=8443")},
                {"url":"https://snv.example.gov.vn/van-ban?year=2025"}):
            with self.subTest(change=change):
                self.assertEqual(repeated_connect_probe_url(self.source,{},dict(self.record,**change),now=self.now),"")
    def test_exact_prepared_url_only_one_connect_retry_budget(self):
        session=make_session(self.source["url"])
        self.addCleanup(session.close)
        adapter=session.get_adapter(self.source["url"])
        self.assertIsInstance(adapter,ExactConnectProbeAdapter)
        self.assertIsInstance(adapter.probe_adapter.max_retries,ScanRetry)
        calls=[]
        def send(instance,request,**kwargs):
            retry=instance.max_retries
            calls.append((request.method,request.url,retry.connect,retry.read,retry.status,retry.total,retry.respect_retry_after_header))
            return Mock()
        with patch.object(HTTPAdapter,"send",autospec=True,side_effect=send):
            for method,url in (("GET",self.source["url"]),("GET","https://snv.example.gov.vn/van-ban?year=2025"),
                    ("GET","https://snv.example.gov.vn/detail.pdf"),("GET","https://other.example.gov.vn/van-ban?year=2026"),
                    ("POST",self.source["url"]),("GET",self.source["url"])):
                adapter.send(requests.Request(method,url).prepare())
        self.assertEqual([x[2] for x in calls],[0,2,2,2,2,0])
        self.assertTrue(all(x[3:]==(2,2,2,True) for x in calls))
        self.assertEqual(adapter.max_retries.connect,2)
    def test_urllib3_single_connect_exhaustion_keeps_read_retries(self):
        from urllib3.exceptions import ConnectTimeoutError, MaxRetryError, ReadTimeoutError
        with make_session(self.source["url"]) as session:
            adapter=session.get_adapter(self.source["url"])
            normal=adapter.max_retries
            probe=adapter.probe_adapter.max_retries
            with self.assertRaises(MaxRetryError):
                probe.increment(method="GET",url="/van-ban",error=ConnectTimeoutError("timeout"))
            self.assertEqual(normal.increment(method="GET",url="/van-ban",error=ConnectTimeoutError("timeout")).connect,1)
            self.assertEqual(probe.increment(method="GET",url="/van-ban",error=ReadTimeoutError(None,"/van-ban","timeout")).read,1)

    def test_encoded_reserved_path_is_not_an_alias_for_other_path(self):
        source={"url":"https://snv.example.gov.vn/van-ban%2Fchild","name":"Nguồn"}
        record={**self.record,"url":canonicalize_url(source["url"]),"last_error":self.record["last_error"].replace("/van-ban?year=2026","/van-ban/child")}
        self.assertFalse(repeated_connect_probe_url(source,{},record,now=self.now))
        record["last_error"]=record["last_error"].replace("/van-ban/child","/van-ban%2Fchild")
        self.assertEqual(repeated_connect_probe_url(source,{},record,now=self.now),source["url"])

    def test_normal_session_retains_existing_retry(self):
        with make_session() as session:
            adapter=session.get_adapter(self.source["url"])
            self.assertNotIsInstance(adapter,ExactConnectProbeAdapter)
            self.assertEqual(adapter.max_retries.connect,2)
    def test_configured_probe_still_uses_browser_fallback_on_timeout(self):
        source={**self.source,"group":"Văn Bản TW"}
        config={"_repeated_connect_probe_url":source["url"],"browser_fallback":True,"mode":"html",
                "fallback_feed_urls":[],"browser_fallback_auto":False}
        with patch("scanner.collectors.make_session",return_value=Mock()) as session, \
             patch("scanner.collectors._collect_primary",side_effect=SourceFetchError("TIMEOUT","Connect timeout")), \
             patch("scanner.browser_collector.fetch_rendered_html",return_value=("<html></html>",source["url"])) as browser, \
             patch("scanner.collectors.parse_html_items",return_value=([],None)), \
             patch("scanner.collectors._automatic_official_feed_url",return_value=""):
            result=scan_source(source,config)
        session.assert_called_once_with(source["url"])
        browser.assert_called_once()
        self.assertFalse(result["primary_access_ok"])
        self.assertEqual(result["browser_status"],"no_items")
        self.assertEqual(result["items"],[])
    def test_changed_listing_does_not_use_probe(self):
        config={"_repeated_connect_probe_url":self.source["url"],"listing_url":"https://snv.example.gov.vn/other","source_validation_only":True}
        with patch("scanner.collectors.make_session",return_value=Mock()) as session, \
             patch("scanner.collectors._collect_primary",return_value=([],1,200)):
            scan_source(self.source,config)
        session.assert_called_once_with()
