# -*- coding: utf-8 -*-
"""Load the source registry maintained in the repository."""
import csv
from pathlib import Path
from urllib.parse import urlparse
from .source_urls import migrated_danang_policy_source, migrated_bvhttdl_catalogue

REGISTRY_PATH = Path(__file__).resolve().parent.parent / "danh_sach_nguon.csv"


def _source_key(value):
    """Normalize only scheme/host and a trailing path slash; path case and query stay distinct."""
    value=migrated_danang_policy_source(value) or migrated_bvhttdl_catalogue(value) or str(value or "").strip()
    parsed = urlparse(value)
    if not parsed.scheme or not parsed.netloc:
        return str(value or "").strip()
    path = parsed.path.rstrip("/") or "/"
    return (
        parsed.scheme.lower(), parsed.netloc.lower(), path,
        parsed.params, parsed.query, parsed.fragment,
    )


def load_sources_from_csv(path=REGISTRY_PATH):
    if not path.exists():
        return []

    sources = []
    seen = set()
    disabled = set()
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        required = {"name", "url"}
        if not reader.fieldnames or not required.issubset(set(reader.fieldnames)):
            raise ValueError("danh_sach_nguon.csv cần có tối thiểu hai cột name,url")

        for line_no, raw in enumerate(reader, start=2):
            url = (raw.get("url") or "").strip()
            url = migrated_bvhttdl_catalogue(url) or url
            if not url:
                continue
            enabled = (raw.get("enabled") or "true").strip().lower()
            if enabled in {"false", "0", "no", "off", "không"}:
                disabled.add(_source_key(url))
                continue
            parsed = urlparse(url)
            if parsed.scheme not in {"http", "https"} or not parsed.netloc:
                raise ValueError(f"URL không hợp lệ tại dòng {line_no}: {url}")
            canonical = _source_key(url)
            if canonical in seen:
                continue
            seen.add(canonical)
            name = (raw.get("name") or "").strip() or f"Nguồn dòng {line_no}"
            group = (raw.get("group") or "Văn Bản TW").strip()
            sources.append({
                "name": name,
                "url": url,
                "group": group or "Văn Bản TW",
                "row": None,
                "registry_line": line_no,
            })
    # Sources discovered in earlier scans are activated only after live validation.
    from .source_discovery import active_sources
    known = {_source_key(row["url"]) for row in sources}
    for discovered in active_sources():
        url = (discovered.get("url") or "").strip()
        parsed = urlparse(url)
        canonical = _source_key(url)
        if parsed.scheme in {"http", "https"} and parsed.netloc and canonical not in known and canonical not in disabled:
            sources.append({
                "name": discovered.get("name") or f"Nguồn tự phát hiện: {parsed.netloc}",
                "url": url,
                "group": discovered.get("group") or "Văn Bản TW",
                "row": None,
                "registry_line": None,
                "discovered": True,
            })
            known.add(canonical)
    return sources


def filter_priority_sources(sources, priority_urls):
    """Return only explicitly configured priority sources and report missing URLs."""
    allowed = {_source_key(url) for url in priority_urls if str(url or "").strip()}
    selected = [
        source for source in sources
        if _source_key(source.get("url")) in allowed
    ]
    present = {_source_key(source.get("url")) for source in selected}
    missing_keys = allowed - present
    missing = sorted({
        str(url).strip().rstrip("/") for url in priority_urls
        if str(url or "").strip() and _source_key(url) in missing_keys
    })
    return selected, missing


def filter_non_priority_sources(sources, priority_urls):
    """Return every enabled source except explicitly configured priority URLs."""
    excluded = {_source_key(url) for url in priority_urls if str(url or "").strip()}
    return [source for source in sources if _source_key(source.get("url")) not in excluded]


def include_backfill_sources(sources,priority_urls,backfill_urls):
    """Keep remaining sources and explicitly reserve a second pass on selected portals."""
    remaining=filter_non_priority_sources(sources,priority_urls)
    selected,_=filter_priority_sources(sources,backfill_urls)
    seen={_source_key(row.get("url")) for row in selected}
    return selected+[row for row in remaining if _source_key(row.get("url")) not in seen]

def rotate_school_page_sources(sources,history,limit=1):
    """Keep the primary school catalogue and rotate discovered page variants.

    The caller supplies only sources due under existing retry/access rules.
    Historic records are not removed, and deferred rows are not attempts.
    The official root has its own bounded pagination and detail queue.
    """
    from .source_urls import school_law_listing_page
    candidates=[]
    for source in sources:
        page=school_law_listing_page(source.get("url"))
        if source.get("discovered") and page is not None and page>1:
            candidates.append((source,page))
    if len(candidates)<=limit:
        return list(sources),[]
    attempted={}
    for scan in history:
        stamp=str(scan.get("finished_at") or scan.get("started_at") or "")
        for row in scan.get("source_outcome_audit",{}).get("sources",[]):
            if row.get("status") in {"failed","accessible_no_items","accessible_with_items"} and school_law_listing_page(row.get("url")) is not None:
                url=row["url"]
                if stamp>attempted.get(url,""):
                    attempted[url]=stamp
    candidates.sort(key=lambda pair:(attempted.get(pair[0]["url"],""),pair[1],pair[0]["url"]))
    admitted={row["url"] for row,_ in candidates[:max(0,limit)]}
    deferred={row["url"] for row,_ in candidates if row["url"] not in admitted}
    return ([row for row in sources if row.get("url") not in deferred],
            [{**row,"defer_reason":"school_archive_rotation"} for row in sources if row.get("url") in deferred])
