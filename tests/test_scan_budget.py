import unittest
from scanner.scan_budget import collect_with_budget, prioritize_deferred_sources, RunTransportGuard, transport_failure
from scanner.quality_audit import audit_source_outcomes


class ScanBudgetTests(unittest.TestCase):
    def test_chronic_exact_connect_policy_alternates_browser_without_hiding_source(self):
        from datetime import datetime,timedelta,timezone
        from scanner.scan_budget import chronic_connect_probe_policy
        source={"url":"https://sonnmt.haiphong.gov.vn/van-ban-hanh-chinh"}
        now=datetime(2026,12,30,tzinfo=timezone.utc)
        error="TIMEOUT: HTTPSConnectionPool(host='sonnmt.haiphong.gov.vn', port=443): Max retries exceeded with url: /van-ban-hanh-chinh (Caused by ConnectTimeoutError('timeout'))"
        record={"url":source["url"],"status":"retry_pending","attempts":19,"primary_access_ok":False,"http_status":None,
                "last_items_collected":0,"fallback_used":False,"last_error":error,
                "first_failed_at":(now-timedelta(days=3)).isoformat(),"last_failed_at":(now-timedelta(hours=4)).isoformat(),
                "browser_attempted":True,"browser_status":"error:TimeoutError"}
        config={"mode":"html"}
        policy=chronic_connect_probe_policy(source,config,record,now=now)
        self.assertEqual(policy,{"url":source["url"],"optional_budget_seconds":45,"defer_browser":True})
        recovery=chronic_connect_probe_policy(source,config,{**record,"browser_attempted":False,"browser_status":"deferred_after_repeated_timeout"},now=now)
        self.assertFalse(recovery["defer_browser"])
        for delta in ({"attempts":5},{"first_failed_at":(now-timedelta(hours=8)).isoformat()},
                      {"fallback_used":True},{"primary_access_ok":True},{"http_status":403},
                      {"last_error":error.replace("ConnectTimeoutError","ReadTimeoutError")},
                      {"last_error":error.replace("/van-ban-hanh-chinh","/other-path")}):
            self.assertEqual(chronic_connect_probe_policy(source,config,{**record,**delta},now=now),{})
        self.assertEqual(chronic_connect_probe_policy(source,{"mode":"rss"},record,now=now),{})
        self.assertEqual(chronic_connect_probe_policy(source,{**config,"listing_url":source["url"]+"/other"},record,now=now),{})

    def test_actual_initial_connect_failure_skips_only_alternate_browser_probe(self):
        from unittest.mock import patch
        from scanner.collectors import scan_source,SourceFetchError
        source={"url":"https://sonnmt.haiphong.gov.vn/van-ban-hanh-chinh","name":"catalogue"}
        error="HTTPSConnectionPool(host='sonnmt.haiphong.gov.vn', port=443): Max retries exceeded with url: /van-ban-hanh-chinh (Caused by ConnectTimeoutError('timeout'))"
        policy={"url":source["url"],"optional_budget_seconds":45,"defer_browser":True}
        cfg={"mode":"html","source_validation_only":True,"browser_fallback":True,"_chronic_connect_probe":policy}
        with patch("scanner.collectors.make_session"),patch("scanner.collectors._collect_primary",side_effect=SourceFetchError("TIMEOUT",error,url=source["url"])),patch("scanner.browser_collector.fetch_rendered_html") as browser:
            result=scan_source(source,cfg)
        browser.assert_not_called()
        self.assertFalse(result["primary_access_ok"])
        self.assertFalse(result["browser_attempted"])
        self.assertEqual(result["browser_status"],"deferred_after_repeated_timeout")
        self.assertEqual(result["primary_transport"]["kind"],"connect_timeout")
        for current_error,change in ((error,{"defer_browser":False}),
                                     (error.replace("ConnectTimeoutError","ReadTimeoutError"),{"defer_browser":True})):
            with patch("scanner.collectors.make_session"),patch("scanner.collectors._collect_primary",side_effect=SourceFetchError("TIMEOUT",current_error,url=source["url"])),patch("scanner.browser_collector.fetch_rendered_html",side_effect=TimeoutError) as browser:
                result=scan_source(source,{**cfg,"_chronic_connect_probe":{**policy,**change}})
            browser.assert_called_once()
            self.assertTrue(result["browser_attempted"])
            self.assertEqual(result["browser_status"],"error:TimeoutError")


    def test_chronic_hard_transport_alternates_without_changing_http_retries(self):
        from datetime import datetime,timedelta,timezone
        from scanner.scan_budget import chronic_connect_probe_policy,repeated_connect_probe_url
        source={"url":"https://bacninh.gov.vn/vi/web/so-noi-vu/van-ban-chi-dao"}
        now=datetime(2026,12,30,14,tzinfo=timezone.utc)
        error="CONNECTION: HTTPSConnectionPool(host='bacninh.gov.vn', port=443): Max retries exceeded with url: /vi/web/so-noi-vu/van-ban-chi-dao (Caused by NewConnectionError('[Errno 101] Network is unreachable'))"
        row={"url":source["url"],"status":"retry_pending","attempts":73,"primary_access_ok":False,"http_status":None,
             "last_items_collected":0,"fallback_used":False,"last_error":error,
             "first_failed_at":(now-timedelta(days=14)).isoformat(),"last_failed_at":(now-timedelta(hours=1)).isoformat(),
             "browser_attempted":True,"browser_status":"error:TimeoutError"}
        self.assertEqual(repeated_connect_probe_url(source,{},row,now=now),"")
        policy=chronic_connect_probe_policy(source,{},row,now=now)
        self.assertEqual(policy["transport_kind"],"hard_transport")
        self.assertTrue(policy["defer_browser"])
        self.assertFalse(chronic_connect_probe_policy(source,{},dict(row,browser_attempted=False,browser_status="deferred_after_repeated_transport"),now=now)["defer_browser"])
        for delta in ({"last_items_collected":1},{"fallback_used":True},{"attempts":5},{"http_status":403},
                      {"last_error":error.replace("/van-ban-chi-dao","/other")},
                      {"last_error":error.replace("Network is unreachable","Connection refused")},
                      {"last_failed_at":(now-timedelta(days=3)).isoformat()},
                      {"browser_status":"success"}):
            self.assertEqual(chronic_connect_probe_policy(source,{},dict(row,**delta),now=now),{})

    def test_hard_transport_browser_deferral_requires_current_exact_failure(self):
        from unittest.mock import patch
        from scanner.collectors import scan_source,SourceFetchError
        source={"url":"https://bacninh.gov.vn/vi/web/so-noi-vu/van-ban-chi-dao","name":"catalogue"}
        error="HTTPSConnectionPool(host='bacninh.gov.vn', port=443): Max retries exceeded with url: /vi/web/so-noi-vu/van-ban-chi-dao (Caused by NewConnectionError('[Errno 101] Network is unreachable'))"
        policy={"url":source["url"],"optional_budget_seconds":45,"defer_browser":True,"transport_kind":"hard_transport"}
        cfg={"mode":"html","source_validation_only":True,"browser_fallback":True,"_chronic_connect_probe":policy}
        for err,p,expected in ((error,policy,False),
                               (error,dict(policy,defer_browser=False),True),
                               (error.replace("/van-ban-chi-dao","/other"),policy,True),
                               (error.replace("Network is unreachable","Connection refused"),policy,True)):
            with patch("scanner.collectors.make_session"),patch("scanner.collectors._collect_primary",side_effect=SourceFetchError("CONNECTION",err,url=source["url"])),patch("scanner.browser_collector.fetch_rendered_html",side_effect=TimeoutError) as browser:
                result=scan_source(source,{**cfg,"_chronic_connect_probe":p})
            self.assertEqual(browser.called,expected)
            self.assertFalse(result["primary_access_ok"])
            self.assertEqual(result["browser_attempted"],expected)
            if not expected:
                self.assertEqual(result["browser_status"],"deferred_after_repeated_transport")
                self.assertEqual(result["primary_transport"]["kind"],"hard_transport")

    def test_partial_scan_keeps_completed_results_and_rotates_remaining(self):
        sources=[{"url":str(i)} for i in range(5)]
        results=[]
        now=[0]
        def scan(source):
            now[0]=10
            return {"items":[source]}
        done,remaining=collect_with_budget(sources,scan,lambda i,s,r:results.append((i,s,r)),1,5,clock=lambda:now[0])
        self.assertEqual(done,sources[:1])
        self.assertEqual(remaining,sources[1:])
        self.assertEqual(len(results),1)
        self.assertEqual(prioritize_deferred_sources(sources,[r["url"] for r in remaining]),sources[1:]+sources[:1])
    def test_budget_deferrals_not_counted_as_network_failure(self):
        audit=audit_source_outcomes([],deferred_sources=[{"url":"https://example.gov.vn","defer_reason":"collection_budget"}])
        self.assertEqual(audit["counts"]["deferred_budget"],1)
        self.assertEqual(audit["counts"]["failed"],0)
        self.assertTrue(audit["counts"]["reconciled"])

    def test_core_sources_precede_deferred_but_do_not_restore_backoff_sources(self):
        sources=[{"url":"deferred"},{"url":"regular"},{"url":"fresh-feed"},{"url":"catalog"}]
        result=prioritize_deferred_sources(sources,["deferred"],["fresh-feed","catalog","backoff"])
        self.assertEqual([r["url"] for r in result],["fresh-feed","catalog","deferred","regular"])


    def test_saturated_host_does_not_block_independent_sources(self):
        import threading
        block=threading.Event()
        urls=["https://a.gov.vn/1","https://a.gov.vn/2","https://a.gov.vn/3","https://b.gov.vn/1"]
        sources=[{"url":u} for u in urls]
        events=[]
        def scan(source):
            if source["url"].startswith("https://b."):
                block.set()
            else:
                block.wait(1)
            return {"items":[source]}
        done,remaining=collect_with_budget(sources,scan,lambda i,s,r:events.append((i,s["url"])),3,999999999)
        self.assertEqual([r["url"] for r in done],[urls[0],urls[1],urls[3],urls[2]])
        self.assertEqual(remaining,[])
        self.assertEqual(dict(events),{i:r["url"] for i,r in enumerate(done)})

    def test_collection_continues_while_coordinator_delivers(self):
        import threading
        import time
        next_started=threading.Event()
        sources=[{"url":"https://a.gov.vn/1"},{"url":"https://b.gov.vn/2"}]
        def scan(source):
            if source==sources[1]:
                next_started.set()
            return {"items":[source]}
        def completed(index,source,result):
            if index==0:
                self.assertTrue(next_started.wait(2))
        done,left=collect_with_budget(sources,scan,completed,1,time.monotonic()+10)
        self.assertEqual(done,sources)
        self.assertEqual(left,[])

    def test_same_exact_origin_dns_failure_defers_only_later_paths(self):
        sources=[{"url":u} for u in ("https://a.gov.vn/1","https://a.gov.vn/2","https://b.a.gov.vn/3","https://www.a.gov.vn/4","https://a.gov.vn/5")]
        attempted,remaining=collect_with_budget(
            sources,lambda s: self.failure("a.gov.vn","NameResolutionError") if s==sources[0] else {"items":[],"primary_access_ok":True},
            lambda *a:None,1,5,clock=lambda:0)
        self.assertEqual(attempted,[sources[0],sources[2],sources[3]])
        self.assertEqual([s["url"] for s in remaining],[sources[1]["url"],sources[4]["url"]])
        self.assertTrue(all(s["defer_reason"]=="host_transport" for s in remaining))
        audit=audit_source_outcomes([],deferred_sources=remaining)
        self.assertEqual(audit["counts"]["deferred_host_transport"],2)
        self.assertEqual(audit["counts"]["failed"],0)
        self.assertTrue(audit["counts"]["reconciled"])
        # A new run starts with no inherited host circuit.
        self.assertFalse(RunTransportGuard().blocked(sources[0]))

    @staticmethod
    def failure(host,kind):
        prefix="TIMEOUT" if kind=="ConnectTimeoutError" or kind=="ReadTimeoutError" else "CONNECTION"
        return {"items":[],"primary_access_ok":False,"http_status":None,
                "primary_error":f"{prefix}: HTTPSConnectionPool(host='{host}', port=443): {kind}"}

    def test_two_distinct_connect_timeouts_and_inflight_success_reopens(self):
        guard=RunTransportGuard()
        first={"url":"https://a.gov.vn/1"}; second={"url":"https://a.gov.vn/2"}
        error=self.failure("a.gov.vn","ConnectTimeoutError")
        guard.observe(first,error); guard.observe(first,error)
        self.assertFalse(guard.blocked(second))
        guard.observe(second,error)
        self.assertTrue(guard.blocked(first))
        guard.observe(second,{"primary_access_ok":True})
        self.assertFalse(guard.blocked(first))

    def test_path_local_or_redirect_errors_never_close_origin(self):
        source={"url":"https://a.gov.vn/1"}
        for error in (self.failure("b.gov.vn","NameResolutionError"),
                      self.failure("a.gov.vn","ReadTimeoutError"),
                      {**self.failure("a.gov.vn","NameResolutionError"),"http_status":429},
                      {**self.failure("a.gov.vn","NameResolutionError"),"items":[{"title":"fallback"}]},
                      {**self.failure("a.gov.vn","NameResolutionError"),"document_leads":[{"title":"lead"}]},
                      {"primary_access_ok":True,"primary_error":"CONNECTION: NameResolutionError"}):
            with self.subTest(error=error):
                self.assertEqual(transport_failure(source,error),"")

    def test_failed_historical_retries_are_not_a_live_listing(self):
        source={"url":"https://sonnmt.haiphong.gov.vn/van-ban-chi-dao-dieu-hanh"}
        first={"url":"https://sonnmt.haiphong.gov.vn/he-thong-van-ban"}
        third={"url":"https://sonnmt.haiphong.gov.vn/van-ban-hanh-chinh"}
        error=self.failure("sonnmt.haiphong.gov.vn","ConnectTimeoutError")
        retry={"link":"https://sonnmt.haiphong.gov.vn/old-item",
               "_deep_retry":True,"_detail_transport_failure":"connect_timeout",
               "detail_access_status":"retryable_error"}
        result={**error,"items":[retry],"primary_item_count":0,"browser_status":"error:TimeoutError"}
        self.assertEqual(transport_failure(source,result),"connect_timeout")
        for modifier in ({"browser_status":"no_items"},{"fallback_used":True},
                         {"primary_item_count":1},{"document_leads":[{"title":"lead"}]},
                         {"items":[{**retry,"metadata_extracted_from":"detail_page"}]},
                         {"items":[{**retry,"header_evidence":True}]},
                         {"items":[{**retry,"link":"https://other.haiphong.gov.vn/old-item"}]},
                         {"items":[{**retry,"_detail_transport_failure":""}]}):
            with self.subTest(modifier=modifier):
                self.assertEqual(transport_failure(source,{**result,**modifier}),"")
        guard=RunTransportGuard()
        guard.observe(first,error)
        guard.observe(source,result)
        self.assertTrue(guard.blocked(third))
        self.assertFalse(guard.blocked({"url":"https://other.haiphong.gov.vn/van-ban"}))
        self.assertFalse(guard.blocked({"url":"http://sonnmt.haiphong.gov.vn/van-ban"}))

    def test_long_public_query_keeps_initial_transport_evidence(self):
        from unittest.mock import patch
        from scanner.collectors import scan_source, SourceFetchError
        host="thainguyen.dms.gov.vn"
        path="/web/guest/van-ban-phap-luat?p_p_id="+("com_soft_elegaldocument_"*18)
        source={"url":"https://"+host+path,"name":"catalogue"}
        prefix=f"Hết thời gian chờ: HTTPSConnectionPool(host='{host}', port=443): Max retries exceeded with url: {path}"
        error=prefix+f" (Caused by ConnectTimeoutError('Connection to {host} timed out.'))"
        cfg={"mode":"html","source_validation_only":True,"browser_fallback":False,"browser_fallback_auto":False}
        with patch("scanner.collectors.make_session"), patch("scanner.collectors._collect_primary",
                side_effect=SourceFetchError("TIMEOUT",error,url=source["url"])):
            result=scan_source(source,cfg)
        self.assertNotIn("ConnectTimeoutError",result["primary_error"])
        self.assertEqual(transport_failure(source,result),"connect_timeout")
        self.assertEqual(result["primary_transport"]["origin"],("https",host,443))
        guard=RunTransportGuard()
        guard.observe(source,result)
        guard.observe({"url":"https://"+host+"/vi/web/guest/van-ban-quy-pham-phap-luat"},
                      self.failure(host,"ConnectTimeoutError"))
        self.assertTrue(guard.blocked({"url":"https://"+host+"/third"}))
        self.assertFalse(guard.blocked({"url":"https://other."+host+"/third"}))
        for changes in ({"primary_access_ok":True},{"http_status":403},{"document_leads":[{"link":"https://"+host+"/doc"}]},
                        {"browser_status":"no_items"},{"fallback_used":True},{"items":[{"link":"x"}]}):
            self.assertEqual(transport_failure(source,{**result,**changes}),"")
        for bad in (prefix+" (Caused by ReadTimeoutError('read timeout'))",
                    prefix+"ConnectTimeoutError",
                    prefix.replace(host,"other.gov.vn")+" (Caused by ConnectTimeoutError('connection timeout'))"):
            self.assertEqual(transport_failure(source,{"primary_access_ok":False,"http_status":None,
                "primary_error":"TIMEOUT: "+bad}),"")

    def test_observe_all_completed_before_refilling_same_origin(self):
        from unittest.mock import patch
        from concurrent.futures import wait as real_wait, ALL_COMPLETED
        sources=[{"url":"https://a.gov.vn/"+str(i)} for i in range(3)]
        sources.append({"url":"https://b.gov.vn/1"})
        def scan(source):
            return self.failure("a.gov.vn","ConnectTimeoutError") if source["url"].startswith("https://a.") else {"items":[],"primary_access_ok":True}
        completed=[]
        # Force two already finished same-origin futures in one coordinator wake.
        with patch("scanner.scan_budget.wait",side_effect=lambda futures,**kwargs:real_wait(futures,return_when=ALL_COMPLETED)):
            attempted,left=collect_with_budget(sources,scan,lambda i,s,r:completed.append(s),2,5,clock=lambda:0)
        self.assertEqual(attempted,[sources[0],sources[1],sources[3]])
        self.assertEqual(completed,attempted)
        self.assertEqual(left,[{**sources[2],"defer_reason":"host_transport"}])
