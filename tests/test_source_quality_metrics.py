import unittest
from scanner.quality_audit import summarize_source_quality, select_empty_recovery_sources


class SourceQualityTests(unittest.TestCase):
    def test_empty_streak_and_successful_methods(self):
        def row(status, items=0, method="direct"):
            return {"url":"https://example.gov.vn/list","name":"Test","status":status,
                    "item_count":items,"duration_seconds":2,"retrieval_method":method}
        history=[{"source_outcome_audit":{"sources":[row("accessible_with_items",5,"chromium")]}},
                 {"source_outcome_audit":{"sources":[row("accessible_no_items")]}},
                 {"source_outcome_audit":{"sources":[row("accessible_no_items")]}},
                 {"source_outcome_audit":{"sources":[row("deferred_retry")]}}]
        result=summarize_source_quality(history,{"sources":[row("accessible_no_items")]})
        value=result["https://example.gov.vn/list"]
        self.assertEqual(value["attempts"],4)
        self.assertEqual(value["consecutive_empty"],3)
        self.assertEqual(value["reachability_percent"],100)
        self.assertEqual(value["yield_percent"],25)
        self.assertEqual(value["preferred_observed_method"],"chromium")

    def test_many_priority_runs_do_not_hide_broad_source_attempts(self):
        broad={"url":"https://broad.gov.vn/list","status":"accessible_no_items"}
        priority={"url":"https://priority.gov.vn/list","status":"accessible_with_items","item_count":1}
        history=[]
        for i in range(3):
            history.append({"source_outcome_audit":{"sources":[broad]}})
            history.extend({"source_outcome_audit":{"sources":[priority]}} for _ in range(5))
        result=summarize_source_quality(history,{"sources":[{**broad,"status":"deferred_budget"}]},window=10)
        self.assertEqual(result[broad["url"]]["consecutive_empty"],3)
        self.assertEqual(result[broad["url"]]["attempts"],3)
        self.assertEqual(result[priority["url"]]["attempts"],10)

    def test_recovery_uses_only_due_lane_and_distinct_hosts(self):
        due=["https://a.gov.vn/1","https://a.gov.vn/2","https://b.gov.vn/list",
             "https://c.gov.vn/list","https://syt.lamdong.gov.vn/list","https://healthy.gov.vn/list"]
        metrics={url:{"consecutive_empty":3} for url in due+["https://other.gov.vn/list"]}
        metrics[due[-1]]={"consecutive_empty":2}
        chosen=select_empty_recovery_sources(metrics,[{"url":u} for u in due],0)
        self.assertEqual(chosen,["https://a.gov.vn/1","https://b.gov.vn/list","https://c.gov.vn/list"])
        self.assertEqual(select_empty_recovery_sources(metrics,[{"url":u} for u in due],1800),
                         ["https://a.gov.vn/2","https://b.gov.vn/list","https://c.gov.vn/list"])
        self.assertEqual(select_empty_recovery_sources(metrics,[],1800),[])

    def test_latest_real_attempt_resets_empty_streak(self):
        url="https://x.gov.vn/list"
        empty={"url":url,"status":"accessible_no_items"}
        history=[{"source_outcome_audit":{"sources":[empty]}} for _ in range(12)]
        result=summarize_source_quality(history,{"sources":[{"url":url,"status":"failed"}]},window=10)
        self.assertEqual(result[url]["consecutive_empty"],0)
        self.assertEqual(result[url]["attempts"],10)

    def test_no_recovery_slots_for_rss_or_explicitly_disabled_or_existing_recovery(self):
        modes=[{"mode":"rss"},{"browser_fallback":False},{"quality_recovery":False},
               {"network_documents":True},{"browser_fallback_auto":False},{"parser":"egp_public_catalog"},{}]
        sources=[{"url":f"https://host{i}.gov.vn/list","config":mode} for i,mode in enumerate(modes)]
        metrics={s["url"]:{"consecutive_empty":4} for s in sources}
        self.assertEqual(select_empty_recovery_sources(metrics,sources,0,config_for=lambda s:s["config"]),
                         [sources[-1]["url"]])

    def test_google_news_rss_auto_variant_never_consumes_html_recovery_slot(self):
        url="https://news.google.com/rss/search?q=site%3Athuvienphapluat.vn%2Fvan-ban&hl=vi&gl=VN&ceid=VN:vi"
        html="https://example.gov.vn/rss-news.html"
        sources=[{"url":url},{"url":html}]
        metrics={s["url"]:{"consecutive_empty":4} for s in sources}
        self.assertEqual(select_empty_recovery_sources(metrics,sources,0,config_for=lambda s:{"mode":"auto"}),[html])
