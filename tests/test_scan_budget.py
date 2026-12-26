import unittest
from scanner.scan_budget import collect_with_budget, prioritize_deferred_sources, RunTransportGuard, transport_failure
from scanner.quality_audit import audit_source_outcomes


class ScanBudgetTests(unittest.TestCase):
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
