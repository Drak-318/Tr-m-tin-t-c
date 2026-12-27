import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scanner import source_discovery as discovery


class SourceDiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "discovered_sources.json"
        self.patch = patch.object(discovery, "DISCOVERY_PATH", self.path)
        self.patch.start()

    def tearDown(self):
        self.patch.stop()
        self.temp.cleanup()

    def test_danang_policy_articles_move_from_sources_to_root_review(self):
        from scanner.source_urls import DANANG_POLICY_SOURCE,is_danang_policy_article
        from scanner.deep_document_discovery import is_article
        urls=["https://danang.gov.vn/web/dng/-/cac-chinh-sach-moi-noi-bat-trong-thang-4-2026",
              "https://danang.gov.vn/web/dng/-/chinh-sach-moi-co-hieu-luc-tu-thang-12-2026",
              "https://danang.gov.vn/web/dng/-/chinh-sach-moi-co-hieu-luc-tu-thang-5-2026",
              "https://danang.gov.vn/web/dng/-/chinh-sach-moi-co-hieu-luc-tu-thang-6-2026",
              "https://danang.gov.vn/web/dng/-/chinh-sach-moi-co-hieu-luc-tu-thang-7-2026",
              "https://danang.gov.vn/web/dng/-/chinh-sach-moi-co-hieu-luc-tu-thang-8-2026",
              "https://danang.gov.vn/web/dng/-/chinh-sach-moi-co-hieu-luc-tu-thang-9-2026",
              "https://danang.gov.vn/web/dng/-/nhieu-chinh-sach-moi-co-hieu-luc-tu-thang-11-2026",
              "https://danang.gov.vn/web/dng/-/nhung-chinh-sach-moi-cua-thanh-pho-co-hieu-luc-trong-thang-6-2026",
              "https://danang.gov.vn/web/dng/-/nhung-chinh-sach-moi-cua-thanh-pho-co-hieu-luc-tu-thang-8-2026",
              "https://danang.gov.vn/web/dng/-/nhung-chinh-sach-moi-noi-bat-co-hieu-luc-tu-thang-10-2026"]
        listing=DANANG_POLICY_SOURCE
        rows={url:{"status":"active","name":"Chính sách mới","anchor_label":"Bài chính sách","origin_url":"https://danang.gov.vn/chinh-sach-moi"} for url in urls}
        rows[listing]={"status":"active","name":"Chính sách mới"}
        other=urls[0].replace("danang.gov.vn","other.gov.vn")
        rows[other]={"status":"active","name":"Other"}
        discovery._write({"items":rows},self.path)
        self.assertEqual(set(r["url"] for r in discovery.active_sources(path=self.path)),{listing,other})
        self.assertEqual(set(r["link"] for r in discovery.danang_policy_article_seeds(path=self.path)),set(urls))
        self.assertTrue(all(is_article(u) for u in urls))
        self.assertFalse(is_article(listing))
        self.assertFalse(is_danang_policy_article(other))
        self.assertFalse(is_danang_policy_article(urls[0]+"?unknown=1"))
        self.assertFalse(is_danang_policy_article(urls[0].replace("thang-4","thang-13")))
        html=''.join(f'<a href="{u}">Chính sách mới tháng 4</a>' for u in urls)
        self.assertEqual(discovery.extract_source_candidates(html,listing),[])
        self.assertEqual(len(discovery._read(self.path)["items"]),len(rows))

    def test_moit_observed_details_are_review_seeds_not_recurring_sources(self):
        from scanner.source_urls import MOIT_ENVIRONMENT_SOURCE,is_moit_environment_detail
        from scanner.deep_document_discovery import is_article
        urls=[
            "https://moit.gov.vn/bao-ve-moi-truong/van-ban-ve-moi-truong/ban-hanh-danh-muc-cu-the-cong-nghe-thiet-bi-san-pham-nganh-cong-nghiep-moi-truong.html",
            "https://moit.gov.vn/bao-ve-moi-truong/van-ban-ve-moi-truong/dang-ky-nhiem-vu-moi-truong-su-dung-kinh-phi-su-nghiep-bao-ve-moi-truong-nam-2025.html",
            "https://moit.gov.vn/bao-ve-moi-truong/van-ban-ve-moi-truong/v-v-trien-khai-thuc-hien-nhiem-vu-bao-ve-moi-truong-nam-2025.html",
            "https://moit.gov.vn/bao-ve-moi-truong/van-ban-ve-moi-truong/ve-tang-cuong-cong-tac-quan-ly-tin-chi-cac-bon-nham-thuc-hien-dong-gop-do-quoc-gia-tu-quyet-dinh.html",
            "https://moit.gov.vn/bao-ve-moi-truong/van-ban-ve-moi-truong/ve-viec-giao-thuc-hien-nhiem-vu-bao-ve-moi-truong-nam-2024.html",
            "https://moit.gov.vn/bao-ve-moi-truong/van-ban-ve-moi-truong/vv-chuan-bi-nghiem-thu-cac-nhiem-vu-bao-ve-moi-truong-nam-2023.html",
        ]
        root=MOIT_ENVIRONMENT_SOURCE
        rows={u:{"status":"active","name":"Văn bản môi trường","origin_url":root} for u in urls}
        rows[urls[-1]]["origin_url"]=urls[3]
        other=root+"/unknown-category.html"
        retained=root+"/?page=2"
        rows.update({root:{"status":"active"},retained:{"status":"active"},other:{"status":"active"}})
        discovery._write({"items":rows},self.path)
        self.assertEqual(set(r["url"] for r in discovery.active_sources(path=self.path)),{root,retained,other})
        self.assertEqual(set(r["link"] for r in discovery.moit_environment_article_seeds(path=self.path)),set(urls))
        self.assertTrue(all(is_article(u) and is_moit_environment_detail(u) for u in urls))
        self.assertFalse(is_article(root))
        self.assertFalse(is_moit_environment_detail(urls[2]+"?unknown=1"))
        self.assertFalse(is_moit_environment_detail(urls[2].replace("moit.gov.vn","example.gov.vn")))
        self.assertFalse(is_moit_environment_detail(other))
        html=''.join(f'<a href="{u}">Văn bản môi trường</a>' for u in urls)
        self.assertEqual(discovery.extract_source_candidates(html,root),[])
        self.assertEqual(discovery._read(self.path)["items"],rows)

    def test_school_law_detail_sidebar_is_not_a_recurring_listing(self):
        from scanner.source_urls import SCHOOL_LAW_ROOT,school_law_detail_id,school_law_listing_page
        from scanner.deep_document_discovery import is_article
        details=[
            "https://kiemtra-phapche.hcm.edu.vn/van-ban/ve-viec-huong-dan-kiem-tra-chuyen-nganh-trong-linh-vuc-giao-duc-nam-hoc-2026-20/vbct/41014/90724",
            "https://kiemtra-phapche.hcm.edu.vn/van-ban/ve-viec-huong-dan-to-chuc-ngay-van-hoa-viet-nam-gan-voi-trien-khai-xay-dung-van/vbct/41014/91038",
        ]
        pages=[SCHOOL_LAW_ROOT,SCHOOL_LAW_ROOT+"?trang=3"]
        rows={u:{"status":"active","name":"Văn bản", "origin_url":pages[i%2]}
              for i,u in enumerate(details+pages)}
        discovery._write({"items":rows},self.path)
        self.assertEqual({r["url"] for r in discovery.active_sources(path=self.path)},set(pages))
        self.assertEqual({r["link"] for r in discovery.school_law_article_seeds(path=self.path)},set(details))
        self.assertEqual(discovery._read(self.path)["items"],rows)
        self.assertTrue(all(school_law_detail_id(u) and is_article(u) for u in details))
        self.assertTrue(all(school_law_listing_page(u) and not school_law_detail_id(u) for u in pages))
        self.assertFalse(school_law_detail_id(details[0]+"?unknown=1"))
        self.assertFalse(school_law_detail_id(details[0].replace("/41014/","/41015/")))
        self.assertFalse(school_law_detail_id(details[0].replace("kiemtra-phapche.hcm.edu.vn","other.gov.vn")))
        html="".join(f'<a href="{u}">Văn bản</a>' for u in details)
        self.assertEqual(discovery.extract_source_candidates(html,SCHOOL_LAW_ROOT),[])
        pending={u:dict(row,status="pending",attempts=0) for u,row in rows.items()}
        discovery._write({"items":pending},self.path)
        self.assertEqual({r["url"] for r in discovery.pending_candidates(path=self.path)},set(pages))
        self.assertEqual({r["link"] for r in discovery.school_law_article_seeds(path=self.path)},set(details))
        self.assertEqual(discovery._read(self.path)["items"],pending)

    def test_medinet_verified_navigation_and_detail_routes_are_not_sources(self):
        from scanner.source_urls import MEDINET_BLUEZONE_LISTING,is_medinet_contact,is_medinet_bluezone_detail
        from scanner.deep_document_discovery import is_article
        host="https://medinet.hochiminhcity.gov.vn"
        contacts=[host+"/"+p+"/Contact.aspx" for p in (
            "van-ban-chi-dao-dieu-hanh-cai-cach-hanh-chinh",
            "van-ban-cua-so-y-te","van-ban-phap-luat","van-ban-qlnn-ve-y-te")]
        articles=[host+"/van-ban-qlnn-ve-y-te/vv-trien-khai-cai-dat-va-su-dung-ung-dung-bluezone-"+suffix+".aspx"
                  for suffix in ("c4638-31679","vbct4638-31679")]
        retained=[MEDINET_BLUEZONE_LISTING,host+"/van-ban-vb25.aspx",host+"/van-ban-phap-luat-vb1291.aspx"]
        rows={u:{"status":"active","name":"Văn bản","origin_url":MEDINET_BLUEZONE_LISTING}
              for u in contacts+articles+retained}
        rows[articles[0]]["origin_url"]=host+"/Default.aspx"
        discovery._write({"items":rows},self.path)
        self.assertEqual({r["url"] for r in discovery.active_sources(path=self.path)},set(retained))
        self.assertEqual({r["link"] for r in discovery.medinet_bluezone_article_seeds(path=self.path)},set(articles))
        self.assertEqual(discovery._read(self.path)["items"],rows)
        self.assertTrue(all(is_medinet_contact(u) and not is_article(u) for u in contacts))
        self.assertTrue(all(is_medinet_bluezone_detail(u) and is_article(u) for u in articles))
        for u in contacts+articles:
            self.assertFalse(is_medinet_contact(u+"?unknown=1"))
            self.assertFalse(is_medinet_bluezone_detail(u+"?unknown=1"))
            self.assertFalse(is_medinet_contact(u.replace("medinet.hochiminhcity.gov.vn","other.gov.vn")))
            self.assertFalse(is_medinet_bluezone_detail(u.replace("medinet.hochiminhcity.gov.vn","other.gov.vn")))
        html="".join(f'<a href="{u}">Văn bản pháp luật</a>' for u in contacts+articles)
        self.assertEqual(discovery.extract_source_candidates(html,MEDINET_BLUEZONE_LISTING),[])
        pending={u:dict(row,status="pending",attempts=0) for u,row in rows.items()}
        discovery._write({"items":pending},self.path)
        self.assertEqual({r["url"] for r in discovery.pending_candidates(path=self.path)},set(retained))
        self.assertEqual(discovery.medinet_bluezone_article_seeds(path=self.path),[])
        self.assertEqual(discovery._read(self.path)["items"],pending)

    def test_legacy_active_details_are_not_recurring_sources(self):
        detail_urls=[
            "http://csdl.ubdt.gov.vn/noidung/vanban/Pages/chi-tiet-vbpq.aspx?ItemId=21157",
            "https://dbndthanhhoa.gov.vn/portal/Home/van-ban/details.aspx?v=2292",
            "https://luatvietnam.vn/van-hoa/van-ban-hop-nhat-21-2026-vbhn-tt-bvhttdl-2026-quy-dinh-to-chuc-thi-lien-hoan-van-nghe-quan-chung-456790-d5.html"
        ]
        listing="https://luatvietnam.vn/van-ban-luat-viet-nam.html?PageSize=20&PageIndex=2"
        rows={u:{"status":"active","name":"Test"} for u in detail_urls+[listing]}
        discovery._write({"items":rows},self.path)
        self.assertEqual([r["url"] for r in discovery.active_sources(path=self.path)],[listing])
        self.assertEqual(len(discovery._read(self.path)["items"]),4)

    def test_extracts_same_site_listing_link_only(self):
        html = """
        <a href="/van-ban-phap-luat">Văn bản pháp luật</a>
        <a href="https://other.gov.vn/van-ban">Văn bản ngoài</a>
        <a href="/van-ban/123">Thông tư số 12/2026/TT-BTC về phí</a>
        <a href="/news/latest">Tin mới</a>
        """
        rows = discovery.extract_source_candidates(
            html, "https://example.gov.vn/", "Cổng thông tin", "Văn Bản TW"
        )
        self.assertEqual(len(rows), 2)
        by_url = {row["url"]: row for row in rows}
        self.assertIn("https://example.gov.vn/van-ban-phap-luat", by_url)
        self.assertIn("https://other.gov.vn/van-ban", by_url)
        self.assertEqual(by_url["https://example.gov.vn/van-ban-phap-luat"]["status"], "pending")
        self.assertEqual(by_url["https://other.gov.vn/van-ban"]["group"], "Địa phương")


    def test_discovers_cross_agency_official_portal_as_hub_not_active_source(self):
        html = '<a href="https://snv.lamdong.gov.vn/">Sở Nội vụ tỉnh Lâm Đồng</a>'
        rows = discovery.extract_source_candidates(
            html, "https://moha.gov.vn/", "Cơ quan Trung ương", "Văn Bản TW"
        )
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["url"], "https://snv.lamdong.gov.vn/")
        self.assertEqual(rows[0]["group"], "Địa phương")
        self.assertEqual(rows[0]["candidate_kind"], "portal_hub")
        discovery.record_candidates(rows, path=self.path)
        self.assertEqual(discovery.active_sources(path=self.path), [])
        self.assertEqual(len(discovery.pending_candidates(path=self.path)), 1)

    def test_discovers_central_ministry_from_local_portal_directory(self):
        html = '<a href="https://moha.gov.vn/">Bộ Nội vụ</a>'
        rows = discovery.extract_source_candidates(
            html, "https://snv.lamdong.gov.vn/", "Sở Nội vụ Lâm Đồng", "Địa phương"
        )
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["group"], "Văn Bản TW")
        self.assertEqual(rows[0]["candidate_kind"], "portal_hub")

    def test_ignores_cross_site_non_official_or_unlabelled_links(self):
        html = '''
        <a href="https://example.com/van-ban">Văn bản</a>
        <a href="https://random.gov.vn/">Trang chủ</a>
        <a href="https://facebook.com/example">Sở Nội vụ</a>
        '''
        rows = discovery.extract_source_candidates(
            html, "https://moha.gov.vn/", "Bộ", "Văn Bản TW"
        )
        self.assertEqual(rows, [])

    def test_candidate_becomes_active_only_after_explicit_validation_update(self):
        rows = discovery.extract_source_candidates(
            '<a href="/van-ban">Văn bản</a>',
            "https://example.gov.vn/", "Cổng", "Văn Bản TW"
        )
        discovery.record_candidates(rows, path=self.path)
        self.assertEqual(len(discovery.pending_candidates(path=self.path)), 1)
        self.assertEqual(discovery.active_sources(path=self.path), [])
        url = rows[0]["url"]
        discovery.update_candidate(url, {"status": "active", "validated_document_count": 3}, path=self.path)
        self.assertEqual(discovery.pending_candidates(path=self.path), [])
        self.assertEqual(discovery.active_sources(path=self.path)[0]["url"], url)

    def test_capacity_counts_only_eligible_pending_and_never_evicts_history(self):
        active="https://example.gov.vn/van-ban"
        rejected="https://example.gov.vn/van-ban-cu"
        detail="https://vanban.chinhphu.vn/?pageid=27160&docid=220852"
        exhausted="https://example.gov.vn/van-ban-het"
        pending="https://example.gov.vn/van-ban-moi"
        old={active:{"status":"active","attempts":1},rejected:{"status":"rejected","attempts":3},
             detail:{"status":"pending","attempts":0},exhausted:{"status":"pending","attempts":3},
             pending:{"status":"pending","attempts":0}}
        discovery._write({"items":old},self.path)
        ordinary="https://new.gov.vn/van-ban"
        operator="https://priority.gov.vn/van-ban"
        late="https://third.gov.vn/van-ban"
        new=[{"url":ordinary},{"url":operator,"operator_candidate":True},{"url":late},
             {"url":"https://datafiles.chinhphu.vn/vanban/abc.pdf"}]
        self.assertEqual(discovery.record_candidates(new,path=self.path,max_total=3),2)
        saved=discovery._read(self.path)["items"]
        self.assertEqual({u:saved[u] for u in old},old)
        self.assertIn(operator,saved)
        self.assertEqual(len(saved),len(old)+2)
        self.assertEqual(len(discovery.pending_candidates(20,path=self.path)),3)
        self.assertEqual(discovery.record_candidates(new,path=self.path,max_total=3),0)
        self.assertEqual(set(discovery._read(self.path)["items"]),set(saved))
        self.assertTrue(discovery.update_candidate(operator,{"status":"active"},path=self.path))
        self.assertEqual(discovery.record_candidates(new,path=self.path,max_total=3),1)
        self.assertTrue(all(u in discovery._read(self.path)["items"] for u in old))

    def test_existing_validation_precedes_optional_gap_but_admission_waits_for_late_leads(self):
        source=(Path(__file__).resolve().parent.parent/"quet_vb.py").read_text(encoding="utf-8")
        early=source.index("candidates_to_check=pending_candidates(limit=2")
        gap=source.index('if not supplemental_allowed("gap_lookup"')
        late=source.index('discovered_candidates=[]',gap)
        self.assertLess(early,gap)
        self.assertLess(gap,late)
        self.assertIn("supplement_deadline-45",source[early:early+300])
        self.assertIn("len(unique_links)>=3",source[early:gap])
        self.assertIn("primary_access_ok",source[early:gap])

    def test_one_noisy_host_cannot_fill_new_admission_slots(self):
        noisy=[{"url":f"https://noisy.gov.vn/van-ban?page={i}"} for i in range(1,30)]
        quiet=[{"url":"https://quiet.gov.vn/van-ban"}]
        count=discovery.record_candidates(noisy+quiet,path=self.path,max_total=20)
        self.assertEqual(count,discovery.MAX_NEW_CANDIDATES_PER_HOST+1)
        self.assertIn(quiet[0]["url"],discovery._read(self.path)["items"])

    def test_validation_excludes_denied_or_rate_limited_hosts_without_mutating_queue(self):
        urls=["https://denied.gov.vn/van-ban","https://limited.gov.vn/van-ban","https://ok.gov.vn/van-ban"]
        rows={url:{"status":"pending","attempts":0} for url in urls}
        discovery._write({"items":rows},self.path)
        outcomes=[{"url":"https://denied.gov.vn/root","http_status":403},
                  {"url":"https://limited.gov.vn/other","last_error":"Website trả HTTP 429"},
                  {"url":"https://ok.gov.vn/root","http_status":503}]
        blocked=discovery.blocked_validation_hosts(outcomes)
        self.assertEqual(blocked,{"denied.gov.vn","limited.gov.vn"})
        self.assertEqual([r["url"] for r in discovery.pending_candidates(10,self.path,blocked)],[urls[2]])
        self.assertEqual(discovery._read(self.path)["items"],rows)

    def test_pending_validation_is_fair_across_hosts_without_losing_operator_priority(self):
        noisy=[f"https://noisy.gov.vn/van-ban?page={i}" for i in range(1,10)]
        quiet=["https://quiet.gov.vn/van-ban","https://another.gov.vn/van-ban"]
        operator="https://priority.gov.vn/van-ban"
        rows={u:{"status":"pending","attempts":0,"first_seen":"2026-11-01"} for u in noisy}
        rows.update({u:{"status":"pending","attempts":0,"first_seen":"2026-12-01"} for u in quiet})
        rows[operator]={"status":"pending","attempts":2,"first_seen":"2026-12-26","operator_candidate":True}
        discovery._write({"items":rows},self.path)
        picked=[r["url"] for r in discovery.pending_candidates(4,path=self.path)]
        self.assertEqual(picked[0],operator)
        self.assertEqual(set(picked[1:]),{noisy[0],*quiet})
        self.assertEqual(discovery._read(self.path)["items"],rows)

    def test_repeated_candidate_is_not_duplicated(self):
        rows = discovery.extract_source_candidates(
            '<a href="/van-ban">Văn bản</a>',
            "https://example.gov.vn/", "Cổng", "Văn Bản TW"
        )
        self.assertEqual(discovery.record_candidates(rows, path=self.path), 1)
        self.assertEqual(discovery.record_candidates(rows, path=self.path), 0)
        self.assertEqual(len(discovery.pending_candidates(path=self.path)), 1)

    def test_document_detail_urls_are_not_auto_discovered_as_sources(self):
        html = '''
        <a href="/van-ban-cua-dang/chi-thi-so-16-ct-tw-ngay-02-11-2026-cua-ban-bi-thu-ve-day-manh-cong-tac.html">Văn bản của Đảng</a>
        <a href="/van-ban-cua-dang">Văn bản của Đảng</a>
        <a href="/tin-van-ban-moi-c186-article.html">Tin văn bản mới</a>
        <a href="/tin-van-ban-moi/doanh-nghiep-nho-va-vua-duoc-ho-tro-80-chi-phi-186-112349-article.html">Tin mới</a>
        '''
        rows = discovery.extract_source_candidates(
            html, "https://dangcongsan.vn/", "Cổng Đảng", "Văn Bản Đảng"
        )
        urls = {row["url"] for row in rows}
        self.assertIn("https://dangcongsan.vn/van-ban-cua-dang", urls)
        self.assertIn("https://dangcongsan.vn/tin-van-ban-moi-c186-article.html", urls)
        self.assertNotIn("https://dangcongsan.vn/van-ban-cua-dang/chi-thi-so-16-ct-tw-ngay-02-11-2026-cua-ban-bi-thu-ve-day-manh-cong-tac.html", urls)
        self.assertFalse(any("112349-article.html" in url for url in urls))

    def test_existing_active_detail_url_is_retained_but_not_scanned(self):
        rows = discovery.extract_source_candidates(
            '<a href="/van-ban">Văn bản</a>',
            "https://example.gov.vn/", "Cổng", "Văn Bản TW"
        )
        discovery.record_candidates(rows, path=self.path)
        listing_url = rows[0]["url"]
        detail_url = "https://example.gov.vn/van-ban/quyet-dinh-so-12-ngay-01-11-2026-ve-viec-abc-def-ghi-jkl-mno.html"
        # Simulate a previously persisted legacy detail row (new admissions
        # now reject detail URLs before they enter the validation queue).
        data=discovery._read(self.path)
        data["items"][detail_url]={"url":detail_url,"name":"Quyết định số 12","status":"active"}
        discovery._write(data,self.path)
        discovery.update_candidate(listing_url, {"status": "active"}, path=self.path)
        active = discovery.active_sources(path=self.path)
        self.assertEqual([row["url"] for row in active], [listing_url])
        saved = discovery._read(self.path)["items"]
        self.assertEqual(saved[detail_url]["status"], "active")
        self.assertIn(detail_url, saved)

    def test_haiphong_short_detail_routes_are_never_recurring_or_validated(self):
        root="https://sonnmt.haiphong.gov.vn"
        details=[
            root+"/van-ban-chi-dao-dieu-hanh/hoi-nghi-tap-huan-kien-thuc-an-toan-thuc-pham-nam-2026-898239",
            root+"/van-ban-quy-pham-phap-luat/van-ban-hop-nhat-thong-tu-quy-dinh-ve-do-trong-luc-chi-tiet-996732",
            root+"/van-ban-quy-pham-phap-luat/van-ban-hop-nhat-thong-tu-quy-dinh-ve-kiem-dich-thuc-vat-noi-dia-996698",
            root+"/van-ban-chi-dao-dieu-hanh/chuong-trinh-cong-tac-nam-2026-cua-so-nong-nghiep-va-moi-truong-1012199"
        ]
        listings=[
            root+"/van-ban-quy-pham-phap-luat",
            root+"/van-ban-quy-pham-phap-luat?page=2",
            root+"/van-ban-chi-dao-dieu-hanh",
            root+"/he-thong-van-ban",
            root+"/van-ban-hanh-chinh",
        ]
        for url in details:
            self.assertTrue(discovery.looks_like_document_detail_url(url))
        for url in listings:
            self.assertFalse(discovery.looks_like_document_detail_url(url))
        page="".join(f'<a href="{url}">Danh mục văn bản</a>' for url in details+listings)
        candidates=discovery.extract_source_candidates(page,root+"/")
        self.assertEqual({r["url"] for r in candidates},set(listings))
        # Existing active and pending rows are retained verbatim; only their
        # listing-scheduler view excludes them. A parent still scans attachments.
        rows={}
        for index,url in enumerate(details+listings):
            rows[url]={"status":"active" if index%2==0 else "pending","attempts":0,
                       "name":"Danh mục văn bản","origin_url":listings[0],
                       "last_validation_status":"Hoạt động"}
        discovery._write({"items":rows},self.path)
        self.assertEqual({r["url"] for r in discovery.active_sources(path=self.path)},
                         {url for url in listings if rows[url]["status"]=="active"})
        self.assertEqual({r["url"] for r in discovery.pending_candidates(path=self.path,limit=20)},
                         {url for url in listings if rows[url]["status"]=="pending"})
        self.assertEqual(discovery._read(self.path)["items"],rows)
        self.assertFalse(discovery.looks_like_document_detail_url(
            "https://example.gov.vn/van-ban-quy-pham-phap-luat/chuyen-muc-123456"))

    def test_legacy_pending_details_do_not_consume_validation_slots(self):
        details=[
            "https://vanban.chinhphu.vn/?pageid=27160&docid=220852",
            "https://datafiles.chinhphu.vn/cpp/files/vbpq/2026/12/64-byt.signed.pdf",
            "https://luatvietnam.vn/y-te/thong-tu-64-2026-tt-byt-462100-d1.html",
        ]
        listing="https://example.gov.vn/van-ban-phap-luat"
        rows={u:{"status":"pending","attempts":0,"first_seen":"2026-11-01","name":"Văn bản"}
              for u in details+[listing]}
        discovery._write({"items":rows},self.path)
        self.assertEqual([r["url"] for r in discovery.pending_candidates(path=self.path,limit=1)],[listing])
        self.assertEqual(discovery._read(self.path)["items"],rows)

    def test_known_listing_html_urls_are_not_overfiltered(self):
        self.assertFalse(discovery.looks_like_document_detail_url("https://luatvietnam.vn/du-thao-moi.html"))
        self.assertFalse(discovery.looks_like_document_detail_url("https://bdttg.gov.vn/gop-y-du-thao-van-ban.htm"))
        self.assertFalse(discovery.looks_like_document_detail_url("https://luatvietnam.vn/tin-van-ban-moi-c186-article.html"))


if __name__ == "__main__":
    unittest.main()
