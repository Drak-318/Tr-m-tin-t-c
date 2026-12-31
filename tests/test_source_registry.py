import unittest

from scanner.source_registry import filter_priority_sources, filter_non_priority_sources, load_sources_from_csv


class PrioritySourceTests(unittest.TestCase):

    def test_school_archive_rotation_preserves_root_and_unrelated_sources(self):
        from scanner.source_registry import rotate_school_page_sources
        from scanner.source_urls import SCHOOL_LAW_ROOT
        from scanner.quality_audit import audit_source_outcomes
        base={"name":"School","url":SCHOOL_LAW_ROOT}
        pages=[{"name":str(n),"url":SCHOOL_LAW_ROOT+f"?trang={n}","discovered":True} for n in (2,3,4,16,17)]
        other={"name":"Other","url":"https://other.gov.vn/van-ban?trang=2","discovered":True}
        manual={"url":SCHOOL_LAW_ROOT+"?trang=25"}
        history=[{"finished_at":"2026-12-27T12:00:00Z","source_outcome_audit":{"sources":[
            {"url":pages[0]["url"],"status":"failed"},{"url":pages[1]["url"],"status":"accessible_no_items"},
            {"url":pages[2]["url"],"status":"deferred_retry"},{"url":pages[3]["url"],"status":"failed"},
            {"url":pages[4]["url"],"status":"deferred_budget"}]}}]
        original=[base,*pages,other,manual]
        kept,deferred=rotate_school_page_sources(original,history)
        self.assertEqual(kept,[base,pages[2],other,manual])
        self.assertEqual({r["url"] for r in deferred},{r["url"] for r in pages if r!=pages[2]})
        self.assertTrue(all(r["defer_reason"]=="school_archive_rotation" for r in deferred))
        self.assertEqual(original,[base,*pages,other,manual])
        audit=audit_source_outcomes([],deferred)
        self.assertTrue(audit["counts"]["reconciled"])
        self.assertEqual(audit["counts"]["deferred_budget"],4)
        self.assertEqual(audit["counts"]["failed"],0)
        history.append({"finished_at":"2026-12-27T13:00:00Z","source_outcome_audit":{"sources":[{"url":pages[2]["url"],"status":"failed"}]}})
        kept,_=rotate_school_page_sources(original,history)
        self.assertIn(pages[4],kept)
        # If retry/access gates omit a page, the rotation never re-admits it.
        kept,_=rotate_school_page_sources([base,pages[0],other],history)
        self.assertEqual(kept,[base,pages[0],other])

    def test_disabled_fixed_source_cannot_reappear_as_discovered(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        disabled="https://congbao.lamdong.gov.vn/congbao/congbao.nsf/TrangChu"
        enabled="https://congbao.lamdong.gov.vn/"
        other="https://other.gov.vn/van-ban"
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"registry.csv"
            path.write_text("name,url,group,enabled\nOld,"+disabled+",Địa phương,false\nNew,"+enabled+",Địa phương,true\n",encoding="utf-8")
            with patch("scanner.source_discovery.active_sources",return_value=[{"url":disabled},{"url":other}]):
                self.assertEqual([x["url"] for x in load_sources_from_csv(path)],[enabled,other])

    def test_filter_keeps_only_configured_priority_sources(self):
        sources = [
            {"name": "Other", "url": "https://other.gov.vn/list"},
            {"name": "Government", "url": "https://chinhphu.vn/he-thong-van-ban"},
            {"name": "TVPL", "url": "https://thuvienphapluat.vn/phap-luat/phap-luat-vua-ban-hanh"},
        ]
        selected, missing = filter_priority_sources(
            sources,
            [
                "https://chinhphu.vn/he-thong-van-ban/",
                "https://thuvienphapluat.vn/phap-luat/phap-luat-vua-ban-hanh",
                "https://vbpl.vn/",
            ],
        )
        self.assertEqual([row["name"] for row in selected], ["Government", "TVPL"])
        self.assertEqual(missing, ["https://vbpl.vn"])

    def test_all_priority_urls_exist_in_source_registry(self):
        import json
        from pathlib import Path
        from scanner.source_registry import load_sources_from_csv

        priority = json.loads(Path("priority_sources.json").read_text(encoding="utf-8"))
        sources = load_sources_from_csv()
        selected, missing = filter_priority_sources(sources, priority["urls"])
        self.assertEqual(len(selected), len(priority["urls"]))
        self.assertEqual(missing, [])

    def test_direct_policy_and_law_sources_are_prioritized(self):
        import json
        from pathlib import Path
        from scanner.config import config_for_source
        priority=json.loads(Path("priority_sources.json").read_text(encoding="utf-8"))
        urls=priority["urls"]
        self.assertIn("https://xaydungchinhsach.chinhphu.vn/chinh-sach-moi.htm",urls)
        self.assertIn("https://vqa.moet.gov.vn/vi/news/",urls)
        self.assertTrue(any("site%3Aluatvietnam.vn" in url and "%22QH16%22" in url for url in urls))
        cfg={"sources":{"https://vqa.moet.gov.vn/vi/news/":{"browser_fallback":True}}}
        self.assertTrue(config_for_source({"url":"https://vqa.moet.gov.vn/vi/news/"},cfg)["browser_fallback"])
        self.assertTrue(config_for_source({"url":"https://vqa.moet.gov.vn/vi/news"},cfg)["browser_fallback"])

    def test_government_type_groups_are_independently_core_priority(self):
        import json
        from pathlib import Path
        from scanner.config import config_for_source
        urls=[f"https://vanban.chinhphu.vn/he-thong-van-ban?classid=1&mode=1&typegroupid={i}" for i in (3,4,6)]
        priority=json.loads(Path("priority_sources.json").read_text(encoding="utf-8"))
        config=json.loads(Path("source_config.json").read_text(encoding="utf-8"))
        sources=load_sources_from_csv()
        selected,missing=filter_priority_sources(sources,urls)
        self.assertEqual(missing,[])
        self.assertEqual(len(selected),3)
        for url in urls:
            self.assertIn(url,priority["urls"])
            self.assertIn(url,priority["core_urls"])
            cfg=config_for_source({"url":url},config)
            self.assertTrue(cfg["discover_structured_document_first"])
            self.assertTrue(cfg["require_document_attachment"])
            self.assertEqual(cfg["issue_date_selector"],"td:nth-child(2) > span.issued-date")

    def test_moet_connection_errors_do_not_repeat_chromium_but_timeout_can(self):
        import json
        from pathlib import Path
        from scanner.fallback_policy import should_try_browser_fallback
        config=json.loads(Path("source_config.json").read_text(encoding="utf-8"))
        sources=[v for k,v in config["sources"].items() if k.startswith("https://moet.gov.vn/van-ban/")]
        self.assertGreaterEqual(len(sources),3)
        for cfg in sources:
            self.assertFalse(should_try_browser_fallback(cfg,"CONNECTION"))
            self.assertTrue(should_try_browser_fallback(cfg,"TIMEOUT"))
            self.assertFalse(should_try_browser_fallback(cfg,"HTTP",403))
        self.assertTrue(should_try_browser_fallback({"browser_fallback":True},"CONNECTION"))

    def test_filter_non_priority_excludes_every_priority_url(self):
        sources = [
            {"name":"Government","url":"https://chinhphu.vn/he-thong-van-ban"},
            {"name":"TVPL","url":"https://thuvienphapluat.vn/list"},
            {"name":"Other","url":"https://other.gov.vn/list"},
        ]
        remaining = filter_non_priority_sources(
            sources, ["https://chinhphu.vn/he-thong-van-ban/", "https://thuvienphapluat.vn/list"]
        )
        self.assertEqual([row["name"] for row in remaining], ["Other"])

    def test_priority_filter_does_not_casefold_case_sensitive_paths(self):
        sources = [{"name":"Upper","url":"https://example.gov.vn/VanBan"}]
        selected, missing = filter_priority_sources(
            sources, ["https://example.gov.vn/vanban"]
        )
        self.assertEqual(selected, [])
        self.assertEqual(missing, ["https://example.gov.vn/vanban"])

    def test_empty_priority_list_does_not_select_any_source(self):
        selected, missing = filter_priority_sources(
            [{"name": "A", "url": "https://a.gov.vn"}], []
        )
        self.assertEqual(selected, [])
        self.assertEqual(missing, [])



    def test_registry_preserves_case_sensitive_paths_and_query_variants(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import patch

        content = (
            "name,url,group,enabled\n"
            "Upper,https://example.gov.vn/VanBan,Văn Bản TW,true\n"
            "Lower,https://example.gov.vn/vanban,Văn Bản TW,true\n"
            "QueryA,https://example.gov.vn/list?type=1,Văn Bản TW,true\n"
            "QueryB,https://example.gov.vn/list?type=2,Văn Bản TW,true\n"
        )
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "sources.csv"
            path.write_text(content, encoding="utf-8")
            with patch("scanner.source_discovery.active_sources", return_value=[]):
                rows = load_sources_from_csv(path)
        self.assertEqual([row["name"] for row in rows],
                         ["Upper", "Lower", "QueryA", "QueryB"])

    def test_all_user_requested_sources_are_registered(self):
        from scanner.source_registry import load_sources_from_csv

        expected = {
            "https://kiemtra-phapche.hcm.edu.vn/van-ban/vbplus/41014/0/0/0",
            "https://snv.lamdong.gov.vn/van-ban-chi-dao-dieu-hanh",
            "https://qppl.thanhhoa.gov.vn/vbpq_thanhhoa.nsf",
            "https://syt.lamdong.gov.vn/van-ban-quan-ly",
            "https://stc.lamdong.gov.vn/",
            "https://stp.lamdong.gov.vn/van-ban-chi-dao-dieu-hanh",
            "https://songoaivu.lamdong.gov.vn/",
            "https://snnmt.lamdong.gov.vn/he-thong-van-ban",
            "https://sxd.lamdong.gov.vn/van-ban",
            "https://sxd.quangngai.gov.vn/",
            "https://nhandan.vn/",
        }
        registered = {row["url"].rstrip("/") for row in load_sources_from_csv()}
        expected = {url.rstrip("/") for url in expected}
        self.assertTrue(expected.issubset(registered), expected - registered)

    def test_law_and_resolution_discovery_feeds_are_registered(self):
        from scanner.source_registry import load_sources_from_csv

        names = {row["name"] for row in load_sources_from_csv()}
        self.assertIn("Dò tìm Luật mới - Google News RSS", names)
        self.assertIn("Dò tìm Nghị quyết cấp Trung ương - Google News RSS", names)
        self.assertIn("Tìm kiếm văn bản cấp Trung ương - RSS", names)
        self.assertIn("Dò tìm chính sách địa phương có tác động rộng - Google News RSS", names)

        rows = load_sources_from_csv()
        central = next(row for row in rows if row["name"] == "Tìm kiếm văn bản cấp Trung ương - RSS")
        local = next(row for row in rows if row["name"] == "Dò tìm chính sách địa phương có tác động rộng - Google News RSS")
        self.assertEqual(central["group"], "Văn Bản TW")
        self.assertEqual(local["group"], "Địa phương")
        self.assertIn("site%3Aquochoi.vn", central["url"])
        self.assertNotIn("site%3Alamdong.gov.vn", central["url"])
        self.assertIn("site%3Alamdong.gov.vn", local["url"])


    def test_central_rss_config_excludes_provincial_domains(self):
        import json
        from pathlib import Path

        rows = load_sources_from_csv()
        central = next(row for row in rows if row["name"] == "Tìm kiếm văn bản cấp Trung ương - RSS")
        local = next(row for row in rows if row["name"] == "Dò tìm chính sách địa phương có tác động rộng - Google News RSS")
        config = json.loads(Path("source_config.json").read_text(encoding="utf-8"))
        central_domains = set(config["sources"][central["url"]]["allowed_final_domains"])
        local_domains = set(config["sources"][local["url"]]["allowed_final_domains"])
        self.assertIn("chinhphu.vn", central_domains)
        self.assertIn("vbpl.vn", central_domains)
        self.assertNotIn("lamdong.gov.vn", central_domains)
        self.assertEqual(local_domains, {"lamdong.gov.vn"})



    def test_original_rss_source_urls_are_preserved(self):
        rows = load_sources_from_csv()
        registered = {row["url"] for row in rows}
        original_urls = {
            "https://news.google.com/rss/search?q=site%3Agov.vn%20(%22Ngh%E1%BB%8B%20%C4%91%E1%BB%8Bnh%22%20OR%20%22Th%C3%B4ng%20t%C6%B0%22%20OR%20%22Quy%E1%BA%BFt%20%C4%91%E1%BB%8Bnh%22%20OR%20%22Ngh%E1%BB%8B%20quy%E1%BA%BFt%22%20OR%20%22K%E1%BA%BFt%20lu%E1%BA%ADn%22%20OR%20%22C%C3%B4ng%20v%C4%83n%22)%20when%3A60d&hl=vi&gl=VN&ceid=VN:vi",
            "https://news.google.com/rss/search?q=(%22Ngh%E1%BB%8B%20quy%E1%BA%BFt%22%20OR%20%22NQ-CP%22%20OR%20%22NQ-H%C4%90ND%22)%20(site%3Aquochoi.vn%20OR%20site%3Achinhphu.vn%20OR%20site%3Avanban.chinhphu.vn%20OR%20site%3Avbpl.vn%20OR%20site%3Aphapluat.gov.vn%20OR%20site%3Agov.vn)%20when%3A60d&hl=vi&gl=VN&ceid=VN:vi",
            "https://news.google.com/rss/search?q=site%3Alamdong.gov.vn%20(%22v%C4%83n%20b%E1%BA%A3n%22%20OR%20%22quy%E1%BA%BFt%20%C4%91%E1%BB%8Bnh%22%20OR%20%22ngh%E1%BB%8B%20quy%E1%BA%BFt%22%20OR%20%22c%C3%B4ng%20v%C4%83n%22%20OR%20%22th%C3%B4ng%20t%C6%B0%22)%20when%3A60d&hl=vi&gl=VN&ceid=VN:vi",
        }
        self.assertTrue(original_urls.issubset(registered), original_urls - registered)


if __name__ == "__main__":
    unittest.main()


class DanangMigratedSourceTests(unittest.TestCase):
    def old(self,cur=("1","8"),extra=""):
        prefix="com_liferay_asset_publisher_web_portlet_AssetPublisherPortlet_INSTANCE_upbt"
        query="p_p_id="+prefix+"&p_p_lifecycle=0&p_p_state=normal&p_p_mode=view&_"+prefix+"_delta=20&p_r_p_resetCur=false"
        return "https://danang.gov.vn/chinh-sach-moi?"+query+"".join("&_"+prefix+"_cur="+v for v in cur)+extra

    def test_only_verified_pagination_aliases(self):
        from scanner.source_urls import migrated_danang_policy_source,DANANG_POLICY_SOURCE
        for cur in (("1","1"),("1","3"),("1","8"),("2",),("8",)):
            self.assertEqual(migrated_danang_policy_source(self.old(cur)),DANANG_POLICY_SOURCE)
        for url in (self.old(("1","9")),self.old(("3",)),self.old(extra="&page=9"),
                    self.old().replace("danang.gov.vn","other.gov.vn"),
                    self.old().replace("/chinh-sach-moi?","/chinh-sach-moi/-/document?"),
                    "https://danang.gov.vn/web/dng/chinh-sach-moi?page=2"):
            self.assertEqual(migrated_danang_policy_source(url),"")
    def test_registry_preserves_real_pages_and_collapses_legacy_aliases(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        from scanner.source_urls import DANANG_POLICY_SOURCE
        unknown="https://danang.gov.vn/web/dng/chinh-sach-moi?page=2"
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"registry.csv"
            path.write_text("name,url,group,enabled\nCurrent,"+DANANG_POLICY_SOURCE+",Địa phương,true\n",encoding="utf-8")
            with patch("scanner.source_discovery.active_sources",return_value=[
                {"url":"https://danang.gov.vn/chinh-sach-moi"},{"url":self.old()},{"url":unknown}]):
                self.assertEqual([x["url"] for x in load_sources_from_csv(path)],[DANANG_POLICY_SOURCE,unknown])
    def test_discovery_does_not_register_same_ignored_pagination(self):
        from scanner.source_discovery import extract_source_candidates
        from scanner.source_urls import DANANG_POLICY_SOURCE
        import html
        fragment='<a href="'+html.escape(self.old())+'">Chính sách mới</a><a href="/web/dng/chinh-sach-moi?page=2">Chính sách mới</a>'
        result=extract_source_candidates(fragment,DANANG_POLICY_SOURCE,"Đà Nẵng","Địa phương")
        self.assertEqual([r["url"] for r in result],["https://danang.gov.vn/web/dng/chinh-sach-moi?page=2"])
