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
