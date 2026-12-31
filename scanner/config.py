import json
import os
from pathlib import Path

# Endpoint chỉ được lấy từ GitHub Actions Secret hoặc biến môi trường tại máy chạy.
# Không lưu URL triển khai Apps Script trong repository công khai.
WEB_APP_URL = os.getenv("SHEETS_WEB_APP_URL", "").strip()

CONFIG_PATH = Path(__file__).resolve().parent.parent / "source_config.json"
DEFAULT_SOURCE_CONFIG = {
    "mode": "auto", "max_pages": 1, "max_items": 200,
    "timeout_connect": 8, "timeout_read": 18, "follow_pagination": False,
    "quality_recovery": True, "fallback_reserved_seconds": 8,
}

def load_source_config():
    if not CONFIG_PATH.exists():
        return {"defaults": {}, "sources": {}}
    try:
        with CONFIG_PATH.open("r", encoding="utf-8") as handle:
            data = json.load(handle)
        if not isinstance(data, dict):
            raise ValueError("Expected a JSON object")
        data.setdefault("defaults", {})
        data.setdefault("sources", {})
        return data
    except Exception as exc:
        raise RuntimeError(f"Cannot read source_config.json: {exc}") from exc

def config_for_source(source, config_data):
    merged = dict(DEFAULT_SOURCE_CONFIG)
    merged.update(config_data.get("defaults", {}))
    source_map = config_data.get("sources", {})
    raw_url = (source.get("url") or "").strip()
    url_key = raw_url.rstrip("/")
    name_key = (source.get("name") or "").strip()
    from urllib.parse import urlsplit
    # Host defaults apply to newly discovered descendant URLs as well.
    host=urlsplit(raw_url).hostname or ""
    if host=="mst.gov.vn":
        # Short consolidated references require the ministry detail and original.
        merged.setdefault("detail_metadata_enrichment",True)
    if host=="snnmt.angiang.gov.vn":
        merged.update(detail_metadata_enrichment=True,max_detail_enrichment=12,optional_work_budget_seconds=45)
    if host=="hdnd.hue.gov.vn":
        merged.update({"mode":"html","max_pages":4,"max_items":160,"browser_fallback":True,
                       "browser_timeout_ms":25000,"detail_metadata_enrichment":True,
                       "collect_linked_references":True,"deep_document_discovery":True,
                       "max_detail_enrichment":16,"deep_max_articles":8,"deep_budget_seconds":40,
                       "optional_work_budget_seconds":55,"allowed_final_domains":[host],
                       "attachment_allowed_domains":[host,"hue.gov.vn"]})
    # Exact keys win; preserve case/query variants, but accept a trailing
    # slash mismatch on ordinary paths. Otherwise VQA's configuration is ignored.
    merged.update(source_map.get(raw_url) or source_map.get(url_key)
                  or (source_map.get(url_key + "/") if "?" not in raw_url and "#" not in raw_url else None)
                  or source_map.get(name_key) or {})
    if merged.get("parser") in {"ninhbinh_hdnd","hcm_gazette","nso_catalogue"}:
        return merged  # Dedicated catalogue; no auto mirror or sitemap expansion.
    # Provincial portals distribute copies of central originals in their public
    # download cells and in implementation articles. Inspect even title-less files.
    import re
    # This school-law catalogue and its discovered pagination aliases can
    # occupy two workers for several minutes of optional detail requests.
    # Keep primary listings and ordinary review leads; bound only optional
    # pagination/enrichment rather than disabling sources or loosening proof.
    from .source_urls import school_law_listing_page
    school_page=school_law_listing_page(raw_url)
    if school_page is not None:
        merged.setdefault("optional_work_budget_seconds",55)
        merged.update(mode="html",deep_document_discovery=True,detail_metadata_enrichment=True)
        merged.setdefault("allowed_final_domains",[host])
        # Page sources remain independently eligible after root failures,
        # but do not each rescan the following pages.
        if school_page>1:
            merged["max_pages"]=1
    from .provincial_mirrors import provincial_host
    province=provincial_host(raw_url)
    if province and merged.get("mode")!="rss" and re.search(r"van-ban|vanban|docfile|vanbanquanly|chi-dao|dieu-hanh|chinh-sach|tracuuvanban|tin-tuc",urlsplit(raw_url).path,re.I):
        merged.setdefault("provincial_mirror_discovery",True)
        merged.setdefault("deep_document_discovery",True)
        merged.setdefault("detail_metadata_enrichment",True)
        merged.setdefault("collect_linked_references",True)
        merged.setdefault("mirror_immediate_checks",2)
        merged.setdefault("deep_attachment_domains",[province,"storage-vnportal.vnpt.vn"])
        merged["allowed_final_domains"]=list(dict.fromkeys([*(merged.get("allowed_final_domains") or [host]),province]))
        # Prefer HTML table/file discovery to an unrelated feed on these portals.
        if merged.get("mode")=="auto":
            merged["mode"]="html"
    # Public government news/dispatch sections get a bounded sitemap probe.
    # Exact source configuration overrides auto discovery; never treat a slug as a document.
    import re
    path=urlsplit(raw_url).path.lower()
    host=host.lower().removeprefix("www.")
    if ((host.endswith(".gov.vn") or host in {"baochinhphu.vn","xaydungchinhsach.chinhphu.vn","kcb.vn","giaoduc.net.vn","daibieunhandan.vn"})
            and re.search(r"chi-dao|dieu-hanh|tin-tuc|tin-hoat-dong|chinh-sach|van-ban|vbpq|laws|tintuc|pho-bien|huong-dan",path)
            and merged.get("mode")!="rss" and not re.search(r"token=|gidzl=|password=|signature=",raw_url,re.I)):
        merged.setdefault("sitemap_path_regex",r"(?:chi-dao|dieu-hanh|tin-tuc|tin-hoat-dong|chinh-sach|nghi-dinh|thong-tu|nghi-quyet|quyet-dinh|cong-van|cong-dien|van-ban|luat).*?(?:-\d+(?:\.html?)?/?$|\.aspx$|[0-9]+\.htm$)")
        merged.setdefault("sitemap_article_only",True)
        merged.setdefault("sitemap_allow_undated",True)
        merged.setdefault("deep_document_discovery",True)
        merged.setdefault("detail_metadata_enrichment",True)
        merged.setdefault("max_detail_enrichment",12)
        merged.setdefault("deep_max_articles",5)
        merged.setdefault("deep_budget_seconds",25)
    return merged
