import unittest
from unittest.mock import Mock, patch
from scanner.collectors import enrich_items_from_detail, optional_budget_exhausted


class OptionalBudgetTests(unittest.TestCase):
    def test_budget_preserves_listing_candidates(self):
        items=[{"title":"Thông tư 99/2026/TT-BGDĐT","link":"https://example.gov.vn/99"}]
        cfg={"detail_metadata_enrichment":True,"_optional_deadline":1}
        with patch("scanner.collectors.time.monotonic",return_value=2), patch("scanner.collectors.fetch_response") as fetch:
            result=enrich_items_from_detail(Mock(),items,"https://example.gov.vn",cfg)
        self.assertEqual(result,items)
        fetch.assert_not_called()
        self.assertTrue(cfg["_optional_budget_exhausted"])

    def test_unconfigured_budget_does_not_limit_work(self):
        self.assertFalse(optional_budget_exhausted({}))

    def test_slow_school_catalogue_and_pagination_share_optional_budget(self):
        from scanner.config import config_for_source, load_source_config
        root="https://kiemtra-phapche.hcm.edu.vn/van-ban/vbplus/41014/0/0/0"
        data=load_source_config()
        for u in (root,root+"?trang=16",root+"?trang=17",root+"?trang=2"):
            cfg=config_for_source({"url":u},data)
            self.assertEqual(cfg["optional_work_budget_seconds"],55)
            self.assertTrue(cfg["follow_pagination"])
        self.assertNotIn("optional_work_budget_seconds",config_for_source({"url":root.replace("41014","41015")},data))
        custom={"defaults":{},"sources":{root:{"optional_work_budget_seconds":80}}}
        self.assertEqual(config_for_source({"url":root},custom)["optional_work_budget_seconds"],80)

    def test_sbv_observed_public_catalogue_routes_only(self):
        from scanner.config import config_for_source, load_source_config
        root="https://sbv.gov.vn/vi/van-ban-cai-cach-hanh-chinh"
        portlet="com_liferay_asset_publisher_web_portlet_AssetPublisherPortlet_INSTANCE_ncdx"
        query=(f"?p_p_id={portlet}&p_p_lifecycle=0&p_p_state=normal&p_p_mode=view"
               f"&_{portlet}_redirect=%2Fvi%2Fvan-ban-cai-cach-hanh-chinh"
               f"&_{portlet}_delta=10&p_r_p_resetCur=false&_{portlet}_cur=")
        data=load_source_config()
        for url in [root]+[root+query+str(page) for page in range(1,6)]:
            with self.subTest(url=url):
                cfg=config_for_source({"url":url},data)
                self.assertEqual(cfg["optional_enrichment_budget_seconds"],55)
                self.assertNotIn("optional_work_budget_seconds",cfg)
                self.assertEqual(cfg["max_pages"],data["defaults"]["max_pages"])
                self.assertEqual(cfg["max_items"],data["defaults"]["max_items"])
                self.assertTrue(cfg["follow_pagination"])
        for url in (root+query+"6",root+"?id=12",root.replace("sbv.gov.vn","example.gov.vn"),
                    "https://sbv.gov.vn/vi/van-ban-cchc"):
            self.assertNotIn("optional_enrichment_budget_seconds",config_for_source({"url":url},data))

    def test_post_listing_budget_keeps_pages_and_candidates(self):
        from scanner.collectors import scan_source
        source={"url":"https://example.gov.vn/list","name":"public catalogue"}
        item={"title":"Thông tư 99/2026/TT-BGDĐT","link":"https://example.gov.vn/99"}
        now=[1]
        def primary(session,url,cfg,max_items,max_pages,**kwargs):
            self.assertNotIn("_optional_deadline",cfg)
            self.assertEqual(max_pages,5)
            now[0]=300  # Full primary pagination is deliberately unaffected.
            return [item],5,200
        def detail(session,items,url,cfg):
            self.assertEqual(cfg["_optional_deadline"],355)
            now[0]=356
            return enrich_items_from_detail(session,items,url,cfg)
        config={"mode":"html","max_pages":5,"max_items":250,
                "source_validation_only":True,"detail_metadata_enrichment":True,
                "optional_enrichment_budget_seconds":55}
        with patch("scanner.collectors.time.monotonic",side_effect=lambda:now[0]), \
                patch("scanner.collectors.make_session"), \
                patch("scanner.collectors._collect_primary",side_effect=primary), \
                patch("scanner.collectors.enrich_items_from_detail",side_effect=detail), \
                patch("scanner.collectors.fetch_response") as fetch:
            result=scan_source(source,config)
        self.assertEqual(result["items"],[item])
        self.assertEqual(result["pages"],5)
        self.assertIn("OPTIONAL_BUDGET",result["error"])
        fetch.assert_not_called()

    def test_post_listing_budget_never_limits_strict_attachment_gate(self):
        from scanner.collectors import scan_source
        source={"url":"https://example.gov.vn/list","name":"strict catalogue"}
        items=[{"title":"Thông tư 99/2026/TT-BGDĐT","link":"https://example.gov.vn/99"}]
        for key in ("require_document_attachment","require_pdf_attachment"):
            with self.subTest(key=key):
                cfg={"mode":"html","source_validation_only":True,
                     "optional_enrichment_budget_seconds":55,key:True}
                with patch("scanner.collectors.make_session"), \
                        patch("scanner.collectors._collect_primary",return_value=(items,1,200)), \
                        patch("scanner.collectors.enrich_items_from_detail",return_value=items) as detail:
                    scan_source(source,cfg)
                detail.assert_called_once()
                self.assertNotIn("_optional_deadline",detail.call_args.args[3])

    @staticmethod
    def streamed_response(url, content_type, chunks):
        from requests import Response
        response=Response()
        response.status_code=200
        response.url=url
        response.headers["Content-Type"]=content_type
        response.iter_content=Mock(return_value=iter(chunks))
        response.close=Mock()
        return response

    def test_optional_pdf_detail_never_downloads_body_and_keeps_candidate(self):
        from scanner.collectors import fetch_response
        url="https://example.gov.vn/download/123"
        response=self.streamed_response(url,"application/pdf",[b"must not read"])
        session=Mock()
        session.get.return_value=response
        cfg={"_optional_deadline":31,"timeout_connect":8,"timeout_read":18}
        with patch("scanner.collectors.time.monotonic",return_value=1):
            self.assertIs(fetch_response(session,url,cfg,optional_detail=True),response)
        response.iter_content.assert_not_called()
        response.close.assert_called_once()
        self.assertEqual(response.content,b"")
        self.assertEqual(response.url,url)
        self.assertTrue(session.get.call_args.kwargs["stream"])
        self.assertEqual(session.get.call_args.kwargs["timeout"],(8,10))

    def test_optional_html_retains_complete_body_and_closes(self):
        from scanner.collectors import fetch_response
        url="https://example.gov.vn/detail"
        response=self.streamed_response(url,"text/html",[b"<html>",b"abc</html>"])
        session=Mock()
        session.get.return_value=response
        with patch("scanner.collectors.time.monotonic",return_value=1):
            result=fetch_response(session,url,{"_optional_deadline":60},optional_detail=True)
        self.assertEqual(result.content,b"<html>abc</html>")
        response.close.assert_called_once()

    def test_optional_stream_abandons_expired_or_oversize_body(self):
        from scanner.collectors import fetch_response, SourceFetchError
        url="https://example.gov.vn/detail"
        for size,clock,kind in [(1,[1,1,1,3],"OPTIONAL_BUDGET"),
                                (8*1024*1024+1,[1,1,1,1],"OPTIONAL_BODY_LIMIT")]:
            with self.subTest(kind=kind):
                cfg={"_optional_deadline":2}
                response=self.streamed_response(url,"text/html",[b"x"*size])
                session=Mock()
                session.get.return_value=response
                with patch("scanner.collectors.time.monotonic",side_effect=clock), self.assertRaises(SourceFetchError) as error:
                    fetch_response(session,url,cfg,optional_detail=True)
                self.assertEqual(error.exception.kind,kind)
                response.close.assert_called_once()
                self.assertFalse(response._content_consumed)

    def test_primary_and_unbudgeted_detail_keep_existing_fetch_behavior(self):
        from scanner.collectors import fetch_response
        url="https://example.gov.vn/list"
        session=Mock()
        for optional,cfg in [(False,{"_optional_deadline":0}),(True,{})]:
            with self.subTest(optional=optional):
                fetch_response(session,url,cfg,optional_detail=optional)
                session.get.assert_called_with(url,timeout=(8,18),allow_redirects=True)
