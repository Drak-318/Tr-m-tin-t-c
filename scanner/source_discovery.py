# -*- coding: utf-8 -*-
"""Discover, validate and persist new document-listing sources.

New URLs are never activated merely because they appear on a page. They must
discover same-site listings and clearly labelled cross-agency portal hubs. Only validated listing pages are activated.
"""
import json
import re
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

from .normalizer import canonicalize_url, clean_title, extract_doc_info
from .source_urls import migrated_danang_policy_source, is_danang_policy_article, is_moit_environment_detail, MOIT_ENVIRONMENT_SOURCE, is_medinet_contact, is_medinet_bluezone_detail, MEDINET_BLUEZONE_LISTING, medinet_catalogue_parent, migrated_bvhttdl_catalogue, bvhttdl_detail_id, bvhttdl_listing_query, BVHTTDL_ROOT, school_law_detail_id, school_law_listing_page

ROOT = Path(__file__).resolve().parent.parent
DISCOVERY_PATH = ROOT / "data" / "discovered_sources.json"
LISTING_TERMS = (
    "van-ban", "vanban", "vbpq", "vbqppl", "he-thong-van-ban",
    "van-ban-phap-luat", "du-thao", "laws", "legal-documents",
    "document-list", "qlvb", "van-ban-quy-pham",
)
AGENCY_LINK_TERMS = (
    "bộ ", "bộ,", "chính phủ", "quốc hội", "trung ương", "cơ quan trung ương",
    "các bộ", "các ngành", "các tỉnh", "tỉnh thành", "địa phương",
    "ủy ban nhân dân", "ubnd", "hội đồng nhân dân", "hđnd",
    "sở ", "ban ngành", "cơ quan chuyên môn", "cục ", "tổng cục",
    "tòa án", "viện kiểm sát", "công an", "bảo hiểm xã hội",
)
CENTRAL_HOSTS = {
    "chinhphu.vn", "vanban.chinhphu.vn", "quochoi.vn", "dangcongsan.vn",
    "moj.gov.vn", "mof.gov.vn", "moet.gov.vn", "moh.gov.vn", "mae.gov.vn",
    "moit.gov.vn", "sbv.gov.vn", "moha.gov.vn", "moc.gov.vn", "mps.gov.vn",
    "baochinhphu.vn", "baohiemxahoi.gov.vn", "vbpl.vn", "phapluat.gov.vn",
}
EXCLUDED_HOSTS = {"news.google.com", "news.googleusercontent.com"}
ALLOWED_OFFICIAL_SUFFIXES = (".gov.vn", ".gov", ".edu.vn", ".mil.vn")
MAX_CANDIDATES_PER_SOURCE = 24
MAX_NEW_CANDIDATES_PER_HOST = 8
ARTICLE_MENU_TERMS = ("chi dao dieu hanh", "tuyen truyen", "pho bien phap luat", "chinh sach moi", "tin phap luat")

def _menu_text(value):
    return " ".join(re.sub(r"[^a-z0-9]+"," ",unicodedata.normalize("NFKD",value.casefold().replace("đ","d")).encode("ascii","ignore").decode()).split())


def _same_site(candidate_url, origin_url):
    candidate = (urlsplit(candidate_url).hostname or "").lower()
    origin = (urlsplit(origin_url).hostname or "").lower()
    return bool(candidate and origin and (candidate == origin or candidate.endswith("." + origin)))


def looks_like_document_detail_url(url, label=""):
    """Reject article/detail URLs from automatic source activation.

    Listing pages may end in .html/.htm too, so use the final slug shape and
    document-like patterns rather than the extension alone.
    """
    if (is_danang_policy_article(url) or is_moit_environment_detail(url)
            or is_medinet_contact(url) or is_medinet_bluezone_detail(url) or medinet_catalogue_parent(url) or bvhttdl_detail_id(url) or school_law_detail_id(url)):
        return True
    from .hcm_gazette import document_route
    if document_route(url):
        return True
    parsed = urlsplit(str(url or ""))
    # The extraction gate already rejects numeric per-document query IDs.
    # Apply the same rule to historical activated sources without erasing them.
    if re.search(r"(?:^|&)(?:docid|itemid|documentid)=\d+(?:&|$)",parsed.query,re.I):
        return True
    if (parsed.hostname=="dbndthanhhoa.gov.vn"
            and parsed.path in {"/portal/Home/van-ban/details.aspx","/portal/home/van-ban/details.aspx"}
            and re.search(r"(?:^|&)v=\d+(?:&|$)",parsed.query)):
        return True
    # Observed Hai Phong agriculture portal: numeric article IDs are details,
    # even when a truncated/title slug is shorter than the generic heuristic.
    # Keep root listings and their page=N pagination in the registry.
    if (parsed.hostname == "sonnmt.haiphong.gov.vn"
            and re.fullmatch(
                r"/van-ban-(?:quy-pham-phap-luat|chi-dao-dieu-hanh)/[a-z0-9-]+-\d{5,8}/?",
                parsed.path.casefold())):
        return True
    slug = (parsed.path or "").rstrip("/").rsplit("/", 1)[-1].casefold()
    if parsed.hostname=="luatvietnam.vn" and re.search(r"-\d+-d[1-9]\.html?$",slug):
        return True
    if not slug:
        return False
    if re.search(r"\.(?:pdf|docx?)$", slug):
        return True
    if re.search(r"-\d{1,4}-\d{3,8}-article\.html?$", slug):
        return True
    if len(slug) >= 86 and slug.count("-") >= 6:
        return True
    if re.search(r"(?:^|-)(?:so|nghi-quyet-so|quyet-dinh-so|thong-tu-so|cong-van-so|chi-thi-so)-?\d", slug) and len(slug) >= 58:
        return True
    if re.search(r"(?:^|/)(?:detail|chi-tiet)/[^/]{70,}$", (parsed.path or "").casefold()):
        return True
    return False


def _official_host(host):
    host = (host or "").lower().rstrip(".")
    return host in CENTRAL_HOSTS or any(host.endswith(suffix) for suffix in ALLOWED_OFFICIAL_SUFFIXES)


def _source_group_for_link(host, label, fallback_group):
    host = (host or "").lower()
    label_low = (label or "").casefold()
    if host in CENTRAL_HOSTS or any(term in label_low for term in (
        "chính phủ", "quốc hội", "bộ nội vụ", "bộ tài chính", "bộ tư pháp",
        "bộ giáo dục", "bộ y tế", "bộ công an", "bộ xây dựng",
        "bộ nông nghiệp", "bộ công thương", "trung ương", "tổng cục", "cục thuế",
    )):
        return "Văn Bản TW"
    if host.endswith((".gov.vn", ".edu.vn", ".mil.vn")):
        return "Địa phương"
    return fallback_group or "Văn Bản TW"


def extract_source_candidates(html, page_url, source_name="", source_group="Văn Bản TW",
                              limit=MAX_CANDIDATES_PER_SOURCE):
    """Find same-site legal listings and cross-agency official portal hubs."""
    from urllib.parse import urljoin

    soup = BeautifulSoup(html or "", "html.parser")
    found = {}
    origin_host = (urlsplit(page_url).hostname or "").lower()
    for anchor in soup.find_all("a", href=True):
        href = str(anchor.get("href") or "").strip()
        label = clean_title(anchor.get("aria-label") or anchor.get("title") or anchor.get_text(" ", strip=True))
        if not href or href.startswith(("#", "javascript:", "mailto:", "tel:")):
            continue
        url = canonicalize_url(urljoin(page_url, href))
        url = migrated_danang_policy_source(url) or migrated_bvhttdl_catalogue(url) or url
        parsed = urlsplit(url)
        host = (parsed.hostname or "").lower()
        if (parsed.scheme not in {"http", "https"} or not host or host in EXCLUDED_HOSTS
                or parsed.username or parsed.password or parsed.port not in {None, 80, 443}
                or canonicalize_url(url) == (migrated_danang_policy_source(page_url) or migrated_bvhttdl_catalogue(page_url) or canonicalize_url(page_url))):
            continue

        same_site = _same_site(url, page_url)
        path = (parsed.path or "").lower()
        label_low = label.casefold()
        menu = _menu_text(label)
        route = _menu_text(path)
        is_article_menu = same_site and any(term in menu or term in route for term in ARTICLE_MENU_TERMS) and len(label)<=90
        if is_article_menu and re.search(r"/(?:newsid|articleid|id)/\d+|-(?:post)?\d+\.html?$",path,re.I):
            is_article_menu=False
        is_listing = (
            (same_site or _official_host(host))
            and (
                any(term in path for term in LISTING_TERMS)
                or any(term.replace("-", " ") in menu for term in LISTING_TERMS)
                or is_article_menu
            )
        )
        is_agency_link = (
            not same_site and _official_host(host)
            and any(term in label_low for term in AGENCY_LINK_TERMS)
        )
        if not is_listing and not is_agency_link:
            continue
        if looks_like_document_detail_url(url, label) or re.search(r"(?:^|[?&])(?:docid|itemid|documentid)=\d+", parsed.query, re.I):
            continue
        if is_listing and (extract_doc_info(label)[1] not in (None,"","Đang cập nhật") or re.search(r"\b(?:số|so)\s*\d", label_low)):
            continue
        if len(label) > 160:
            continue

        kind = "listing" if is_listing else "portal_hub"
        group = source_group if same_site else _source_group_for_link(host, label, source_group)
        key = canonicalize_url(url)
        found[key] = {
            "name": clean_title(f"{source_name} - {label}")[:120] if label else f"{source_name} - Cổng cơ quan",
            "url": key,
            "group": group,
            "origin_url": canonicalize_url(page_url),
            "origin_host": origin_host,
            "anchor_label": label[:160],
            "candidate_kind": kind,
            "status": "pending",
        }
    # Prioritize actual listing pages but reserve a share for cross-agency hubs.
    listings=[v for v in found.values() if v["candidate_kind"]=="listing"]
    hubs=[v for v in found.values() if v["candidate_kind"]=="portal_hub"]
    cap=max(0,int(limit))
    reserve=min(len(hubs),cap//3)
    chosen=listings[:cap-reserve]+hubs[:reserve]
    return (chosen+listings[cap-reserve:]+hubs[reserve:])[:cap]


def _read(path=DISCOVERY_PATH):
    if not path.exists():
        return {"version": 1, "items": {}}
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("discovered_sources.json không đúng cấu trúc")
    data.setdefault("version", 1)
    data.setdefault("items", {})
    return data


def _write(data, path=DISCOVERY_PATH):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                    encoding="utf-8")
    temp.replace(path)


def _pending_eligible(url,row):
    return (row.get("status")=="pending" and int(row.get("attempts",0))<3
            and not looks_like_document_detail_url(url,row.get("anchor_label") or row.get("name",""))
            and (not migrated_danang_policy_source(url) or migrated_danang_policy_source(url)==url)
            and (not migrated_bvhttdl_catalogue(url) or migrated_bvhttdl_catalogue(url)==url))


def _round_robin_hosts(rows):
    """Rotate host families within priority/attempt tiers, preserving URLs."""
    from collections import deque
    buckets={}
    for row in rows:
        host=(urlsplit(row["url"]).hostname or "").lower().removeprefix("www.")
        buckets.setdefault(host,deque()).append(row)
    while buckets:
        for host in list(buckets):
            yield buckets[host].popleft()
            if not buckets[host]:
                del buckets[host]


def _ordered_candidate_rows(rows):
    # Explicit operator candidates remain first. Within each attempts tier,
    # keep oldest first per host and diversify the bounded network requests.
    rows=sorted(rows,key=lambda row:(not bool(row.get("operator_candidate")),
                int(row.get("attempts",0)),str(row.get("first_seen","")),row["url"]))
    from itertools import groupby
    for _,tier in groupby(rows,key=lambda row:(not bool(row.get("operator_candidate")),int(row.get("attempts",0)))):
        yield from _round_robin_hosts(tier)


def record_candidates(candidates, path=DISCOVERY_PATH, max_total=500):
    """Admit bounded new validation work without evicting any prior history.

    max_total is the pending validation capacity, not a deletion threshold
    for active, rejected, hub, exhausted or legacy-detail records. Existing
    queues above capacity drain normally; do not admit and instantly discard
    candidates (which caused repeat "new" counts on each full scan).
    """
    data = _read(path)
    items = data.setdefault("items", {})
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    new={}
    for candidate in candidates:
        url=canonicalize_url(candidate.get("url",""))
        url=migrated_danang_policy_source(url) or migrated_bvhttdl_catalogue(url) or url
        if not url:
            continue
        current=items.get(url)
        if current is not None:
            current["last_seen"]=now
            continue
        try:
            parsed=urlsplit(url)
            safe=parsed.scheme in {"http","https"} and parsed.hostname and not parsed.username and not parsed.password and parsed.port in {None,80,443}
        except ValueError:
            safe=False
        if not safe:
            continue
        proposed={**candidate,"url":url,"status":"pending","first_seen":now,"last_seen":now,"attempts":0}
        if not _pending_eligible(url,proposed):
            continue
        if url not in new or (proposed.get("operator_candidate") and not new[url].get("operator_candidate")):
            new[url]=proposed
    live_pending=sum(_pending_eligible(url,row) for url,row in items.items())
    slots=max(0,int(max_total)-live_pending)
    added=0
    admitted_by_host={}
    for row in _ordered_candidate_rows(new.values()):
        if added>=slots:
            break
        host=(urlsplit(row["url"]).hostname or "").lower().removeprefix("www.")
        if not row.get("operator_candidate") and admitted_by_host.get(host,0)>=MAX_NEW_CANDIDATES_PER_HOST:
            continue
        items[row["url"]]=row
        admitted_by_host[host]=admitted_by_host.get(host,0)+1
        added+=1
    data["updated_at"]=now
    _write(data,path)
    return added


def blocked_validation_hosts(source_outcomes):
    """Do not use a new discovered route to circumvent an active denial."""
    blocked=set()
    for row in source_outcomes:
        error=str(row.get("last_error") or row.get("error") or "").upper()
        if str(row.get("http_status")) in {"401","403","407","429"} or re.search(r"\bHTTP[ _:-]*(?:401|403|407|429)\b",error):
            host=(urlsplit(row.get("url") or "").hostname or "").lower()
            if host:
                blocked.add(host)
    return blocked


def pending_candidates(limit=3, path=DISCOVERY_PATH, excluded_hosts=()):
    items=_read(path).get("items", {})
    excluded={str(x).lower() for x in excluded_hosts}
    rows=[dict(row,url=url) for url,row in items.items() if _pending_eligible(url,row)
          and (urlsplit(url).hostname or "").lower() not in excluded]
    from itertools import islice
    return list(islice(_ordered_candidate_rows(rows),max(0,int(limit))))


def update_candidate(url, updates, path=DISCOVERY_PATH):
    canonical = canonicalize_url(url)
    data = _read(path)
    row = data.setdefault("items", {}).get(canonical)
    if row is None:
        return False
    row.update(updates)
    row["updated_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    data["updated_at"] = row["updated_at"]
    _write(data, path)
    return True


def active_sources(path=DISCOVERY_PATH):
    """Return active listing sources; keep detail URLs stored but do not scan them as sources."""
    items = _read(path).get("items", {})
    return [dict(row, url=url, row=None) for url, row in items.items()
            if row.get("status") == "active"
            and not looks_like_document_detail_url(url, row.get("anchor_label") or row.get("name", ""))]


def danang_policy_article_seeds(path=DISCOVERY_PATH):
    """Preserve former recurring articles as bounded, normal deep-review leads.

    No registry/state deletion. Only the observed policy-root article family
    is moved to the canonical listing's existing article refresh queue.
    """
    items=_read(path).get("items", {})
    return [{"link":url,"title":row.get("anchor_label") or row.get("name") or url}
            for url,row in items.items() if row.get("status")=="active"
            and is_danang_policy_article(url)
            and migrated_danang_policy_source(row.get("origin_url"))]


def moit_environment_article_seeds(path=DISCOVERY_PATH):
    """Retain the six former discovered detail routes in their real listing's queue."""
    items=_read(path).get("items",{})
    return [{"link":url,"title":row.get("anchor_label") or row.get("name") or url}
            for url,row in items.items() if row.get("status")=="active"
            and is_moit_environment_detail(url)
            and (row.get("origin_url")==MOIT_ENVIRONMENT_SOURCE
                 or is_moit_environment_detail(row.get("origin_url")))]


def medinet_bluezone_article_seeds(path=DISCOVERY_PATH):
    """Keep exact confirmed articles in the real listing's bounded review queue."""
    items=_read(path).get("items",{})
    return [{"link":url,"title":row.get("anchor_label") or row.get("name") or url}
            for url,row in items.items() if row.get("status")=="active"
            and is_medinet_bluezone_detail(url)
            and row.get("origin_url") in {
                MEDINET_BLUEZONE_LISTING,"https://medinet.hochiminhcity.gov.vn/Default.aspx",
            }]


def medinet_catalogue_article_seeds(listing,path=DISCOVERY_PATH):
    """Rehome persisted detail rows under the observed genuine parent listing."""
    items=_read(path).get("items",{})
    return [{"link":url,"title":row.get("anchor_label") or row.get("name") or url}
            for url,row in items.items() if row.get("status")=="active"
            and listing and medinet_catalogue_parent(url)==listing]


def bvhttdl_article_seeds(path=DISCOVERY_PATH):
    """Keep actual prior detail observations in the canonical root's bounded review.
    The stored registry is not edited. Pending/active details are not listings.
    """
    items=_read(path).get("items",{})
    return [{"link":url,"title":row.get("anchor_label") or row.get("name") or url}
            for url,row in items.items() if row.get("status") in {"active","pending"}
            and bvhttdl_detail_id(url) and
            (migrated_bvhttdl_catalogue(row.get("origin_url"))==BVHTTDL_ROOT
             or bvhttdl_listing_query(row.get("origin_url")) is not None)]


def school_law_article_seeds(path=DISCOVERY_PATH):
    """Historic detail routes are kept in the root's normal bounded queue."""
    items=_read(path).get("items",{})
    return [{"link":url,"title":row.get("anchor_label") or row.get("name") or url}
            for url,row in items.items() if row.get("status") in {"active","pending"}
            and school_law_detail_id(url)
            and school_law_listing_page(row.get("origin_url")) is not None]
