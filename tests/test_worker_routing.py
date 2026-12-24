import unittest
from datetime import datetime, timezone, timedelta
from unittest.mock import patch
from scanner.worker_routing import defer_covered_sources, get_worker_coverage
from scanner.early_alerts import select_early_reviews, publish_early_reviews
from scanner.quality_audit import audit_source_outcomes

class WorkerRoutingTests(unittest.TestCase):
    def setUp(self):
        self.a="https://snv.lamdong.gov.vn/a"
        self.b="https://moet.gov.vn/b"
        self.c="https://chinhphu.vn/c"
        self.src=[{"url":u} for u in (self.a,self.b,self.c)]
        self.cfg={"fixed_sources":[self.a],"browser_fixed_sources":[self.b],"hold_sources":[]}
        self.now=datetime(2026,12,5,1,tzinfo=timezone.utc)
    def obs(self,u,w,minutes=10,ok=True):
        return {"url":u,"worker":w,"ok":ok,"observed_at":(self.now-timedelta(minutes=minutes)).isoformat()}
    def route(self,obs,priority=()):
        return defer_covered_sources(self.src,priority,obs,self.now,self.cfg)
    def test_distinct_owners_and_protected_priority(self):
        keep,deferred=self.route([self.obs(self.a,"A"),self.obs(self.b,"B")],[self.b])
        self.assertEqual([s["url"] for s in keep],[self.b,self.c])
        self.assertEqual([s["url"] for s in deferred],[self.a])
        audit=audit_source_outcomes([],deferred)
        self.assertTrue(audit["counts"]["reconciled"])
        self.assertEqual(audit["counts"]["deferred_worker"],1)
    def test_supplemental_gazette_browser_success_does_not_defer_github(self):
        url="https://congbao.lamdong.gov.vn/"
        sources=[{"url":url},{"url":self.a}]
        cfg={"fixed_sources":[self.a],"browser_fixed_sources":[url],"hold_sources":[],"supplemental_sources":[url]}
        self.assertEqual(defer_covered_sources(sources,[],[self.obs(url,"B")],self.now,cfg),(sources,[]))

    def test_stale_failed_wrong_owner_fail_open(self):
        self.assertEqual(self.route([self.obs(self.a,"A",100),self.obs(self.b,"A")]),(self.src,[]))
        self.assertEqual(self.route([self.obs(self.b,"B",1,False),self.obs(self.b,"B",2)]),(self.src,[]))
    def test_missing_receiver_fails_open(self):
        with patch("scanner.worker_routing._post",side_effect=RuntimeError):
            self.assertEqual(get_worker_coverage(),[])
    def test_notice_does_not_claim_delivery(self):
        u="https://chinhphu.vn/?docid=123"
        row={"link":u,"title":"Nghị định 432/2026/NĐ-CP","doc_number":"432/2026/NĐ-CP"}
        state={"urls":{},"documents":{}}
        seen=set()
        self.assertEqual(len(select_early_reviews([row,row],state,seen,{})),1)
        self.assertEqual(state,{"urls":{},"documents":{}})
        with patch("scanner.early_alerts.load_review_queue",return_value={}),patch("scanner.early_alerts.enqueue_review_documents") as review,patch("scanner.early_alerts.enqueue_sheets_export") as queued,patch("scanner.early_alerts._post",side_effect=RuntimeError):
            self.assertEqual(publish_early_reviews([row],state,set()),0)
            review.assert_called_once();queued.assert_called_once()
            self.assertEqual(queued.call_args.args[0]["new_docs"],[])

    def test_fast_notice_receipt_is_per_link(self):
        u="https://chinhphu.vn/?docid=123"
        row={"link":u,"title":"Nghị định 432/2026/NĐ-CP","doc_number":"432/2026/NĐ-CP"}
        state={"urls":{},"documents":{}}
        with patch("scanner.early_alerts.load_review_queue",return_value={}),patch("scanner.early_alerts.enqueue_review_documents"),patch("scanner.early_alerts.enqueue_sheets_export"),patch("scanner.early_alerts._post",return_value={"status":"early_review_saved","added":1,"received":1,"links":[u]}) as post:
            self.assertEqual(publish_early_reviews([row],state,set()),1)
            self.assertEqual(post.call_args.args[0]["action"],"early_review")
            post.return_value["links"]=["https://chinhphu.vn/?docid=999"]
            self.assertEqual(publish_early_reviews([row],state,set()),0)

    def test_worker_metrics_deduplicate_and_distinguish_stale(self):
        from scanner.worker_routing import summarize_worker_observations
        rows=[self.obs(self.a,"A",5,False),self.obs(self.a,"A",10),self.obs(self.b,"B",70)]
        m=summarize_worker_observations(self.src,rows,self.now,self.cfg)
        self.assertEqual(m["A"]["fresh_failure"],1)
        self.assertEqual(m["A"]["fresh_success"],0)
        self.assertEqual(m["B"]["stale"],1)
        self.assertEqual(m["A"]["fixed_without_fresh_success"],1)
        self.assertEqual(m["B"]["fixed_assigned"],1)
        self.assertEqual(m["B"]["latest_observation_minutes_ago"],70)
        self.assertEqual(summarize_worker_observations(self.src,[],self.now,self.cfg)["B"]["fixed_without_fresh_success"],1)
