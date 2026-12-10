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
    return merged
