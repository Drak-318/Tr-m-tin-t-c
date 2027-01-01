"""Read public provincial copies without confusing posting portal and issuer."""
import re
from urllib.parse import urlsplit, unquote, parse_qsl
from .normalizer import (canonicalize_url, normalize_document_number, issuer_from_document_number, parse_date,
    document_type_from_number, document_identity, is_draft_title, is_personal_or_one_off_document,
    is_local_scope, has_verified_original_attachment, clean_title)

PROVINCES=("lamdong.gov.vn","bacninh.gov.vn","ninhbinh.gov.vn")
STORAGE="storage-vnportal.vnpt.vn"
TENANTS=("gov-ldg","nbh-ubnd")
FILE_RE=re.compile(r"\.(?:pdf|docx?)$",re.I)
# Exact public article attachment, not a province-wide host grant or issuance proof.
EXACT_PUBLIC_MIRROR_FILES = frozenset({
    "https://dinhcuong.quangngai.gov.vn/upload/2007030/20260519/Thong%20tu%2006_2026_TT-BNV%20ngay%2029.4.2026.pdf",
    "https://stp.quangngai.gov.vn/upload/2006755/20260623/5__TT08_2026_TT-BTP_f4455.pdf",
    "https://datafiles.nghean.gov.vn/nan-ubnd/2920/quantritintuc20265/1475597623thong-tu-so-54_2026_tt-btc.pdf",
    "https://vubon.daklak.gov.vn/uploads/xa-vubon/tuyentruyen/khammienphi/thong-tu-61-2026-tt-byt.pdf",
})

def provincial_host(value):
    try:
        host=(urlsplit(value).hostname or "").lower()
        return next((d for d in PROVINCES if host==d or host.endswith("."+d)),"")
    except ValueError:
        return ""

def mirror_public_file(value):
    """Only public HTTPS files on known provincial hosts or observed tenants."""
    try:
        p=urlsplit(str(value or ""))
        path=unquote(p.path)
        if p.scheme!="https" or p.username or p.password or p.port not in (None,443):
            return ""
        if any(part in {".",".."} for part in path.split("/")) or "\\" in path or not FILE_RE.search(path):
            return ""
        if any(re.search(r"token|signature|credential|authorization|session|password|^key$|^auth$|^sig$|api[_-]?key",k,re.I) for k,_ in parse_qsl(p.query)):
            return ""
        host=(p.hostname or "").lower()
        if str(value) in EXACT_PUBLIC_MIRROR_FILES and not p.query and not p.fragment:
            return canonicalize_url(value)
        if provincial_host(value) or (host==STORAGE and path.split("/")[1] in TENANTS and len(path.split("/"))>=4):
            return canonicalize_url(value)
    except (ValueError,IndexError,TypeError):
        pass
    return ""

def verified_central_mirror(item):
    """Positive evidence of the original, not a reference in a provincial notice."""
    n=normalize_document_number(item.get("doc_number"))
    if not n or not issuer_from_document_number(n) or is_draft_title(item.get("title","")):
        return False
    if is_local_scope("",item.get("agency","")):
        return False
    file=item.get("attachment_url")
    safe=bool(mirror_public_file(file))
    if not safe and provincial_host(item.get("discovery_article_url","")):
        # A province may link directly to the ministry's official file host.
        from .pdf_completion import public_url
        safe=bool(public_url(file) and (urlsplit(file).hostname or "").endswith(".gov.vn"))
    return bool(item.get("header_evidence") and item.get("date_source")=="document_first_page"
        and has_verified_original_attachment(item) and safe
        and (item.get("issue_date") or item.get("verified_date") or item.get("document_date")))

def effective_group(item,group):
    return "Văn Bản TW" if verified_central_mirror(item) else group

def review_lead(record,source):
    """Persist a discovered file as a lead, never as a delivered document."""
    link=mirror_public_file(record.get("url") or record.get("link"))
    if not link or not provincial_host(source.get("url","")):
        return None
    n=normalize_document_number(record.get("doc_number") or record.get("number"))
    kind=document_type_from_number(n)
    issuer=issuer_from_document_number(n)
    label=clean_title(record.get("title") or record.get("label"))[:400]
    if record.get("non_instrument") or is_draft_title(label) or record.get("doc_type")=="Dự thảo" or record.get("draft_candidate"):
        return None
    if record.get("error") in {"DEEP_ARCHIVE_REVIEW_REQUIRED","DEEP_DRAFT_REVIEW_REQUIRED"}:
        return None
    if n and is_personal_or_one_off_document(label,kind,n):
        return None
    title=(f"{kind} {n} {label}" if issuer and kind and n not in label else label) or "Tệp văn bản cần kiểm tra trang đầu"
    return {"title":title,"link":link,"doc_number":n,"doc_type":kind or "",
            "agency":issuer or "","identity":document_identity(n,title,issuer,link),
            "source_group":"Địa phương","discovery_article_url":record.get("article_url") or source.get("url",""),
            "review_lead":True,"deep_file":True,"require_original_header":True,
            "provincial_mirror":True,"deep_number_conflict":bool(record.get("conflict") or record.get("error")=="DEEP_CONFLICTING_LABELS"),
            "verification_priority":55 if issuer else 27,
            "reason":"Tệp công khai từ cổng địa phương; chờ xác minh trang đầu và cơ quan ban hành.",
            "discovery_error":str(record.get("error") or "")[:100]}

def ninhbinh_response_catalogue(soup,page):
    """Literal own reference and displayed date from the exact public table.

    Date is only a catalogue hint. The observed HĐND page can display a day
    earlier than the signed file, so never use it as verified issue evidence.
    """
    p=urlsplit(page)
    if (p.scheme!="https" or p.netloc!="hdnd.ninhbinh.gov.vn" or p.query or p.fragment
            or p.path not in {"/kien-nghi-cu-tri/van-ban-tra-loi-cua-cac-bo-nganh-trung-uong",
                              "/doucument-detail/van-ban-tra-loi-cua-cac-bo-nganh-trung-uong"}):
        return {}
    rows={}
    conflicts=set()
    for table in soup.find_all("table"):
        if [clean_title(th.get_text(" ",strip=True)) for th in table.select("thead th")]!=["Số ký hiệu","Ngày ban hành","Trích yếu","Tải về"]:
            continue
        for tr in table.select("tbody tr"):
            cells=tr.find_all("td",recursive=False)
            if len(cells)!=4:
                continue
            raw=clean_title(cells[0].get_text(" ",strip=True))
            number=normalize_document_number(raw)
            stamp=clean_title(cells[1].get_text(" ",strip=True))
            day=parse_date(stamp) if re.fullmatch(r"\d{1,2}/\d{1,2}/20\d{2}",stamp) else None
            if not number or re.sub(r"\s*([/&-])\s*",r"\1",raw).upper()!=number or not issuer_from_document_number(number) or not day:
                continue
            links=[a["href"].strip() for a in cells[3].select("a[download][href]")]
            if len(links)!=1:
                continue
            link=links[0]; u=urlsplit(link)
            if (u.scheme!="https" or u.netloc!="file-hdnd.ninhbinh.gov.vn" or u.query or u.fragment
                    or not re.fullmatch(r"/cttpostdocument/\d+_[^/]+\.pdf",u.path,re.I)):
                continue
            title=clean_title(cells[2].get_text(" ",strip=True))
            if not title:
                continue
            candidate={"number":number,"catalogue_issue_date":day.date().isoformat(),"label":title}
            if link in rows and rows[link]!=candidate:
                conflicts.add(link)
            rows[link]=candidate
    return {k:v for k,v in rows.items() if k not in conflicts}


def listing_candidates(soup,page,limit=24,*,today=None):
    """Read file links directly in catalog rows, including generic download icons."""
    from .deep_document_discovery import discover_candidates
    province=provincial_host(page)
    if not province:
        return []
    rows=discover_candidates(soup,page,[province,STORAGE],limit=max(1,min(100,limit*3)),entire_page=True)
    # Only exact, clearly stale catalogue rows are omitted from new review.
    # Keep a two-day margin and retain all ambiguous, unmatched or near-cutoff
    # files. No state row is changed, no signed date or delivery is asserted.
    from datetime import datetime
    from zoneinfo import ZoneInfo
    today=today or datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).date()
    response_rows=ninhbinh_response_catalogue(soup,page)
    old=[]
    candidates=[]
    for r in rows:
        if not mirror_public_file(r["url"]):
            continue
        listed=response_rows.get(r["url"])
        if listed and not r.get("conflict") and normalize_document_number(r.get("number")) in {"",listed["number"]}:
            day=parse_date(listed["catalogue_issue_date"])
            if day and (today-day.date()).days>62:
                old.append((listed["number"],listed["catalogue_issue_date"]))
                continue
            r={**r,**listed,"number_basis":"catalogue_row"}
        if r.get("number_basis")=="nearby_text" and not issuer_from_document_number(r.get("number")):
            r={**r,"number":"","number_basis":""}
        candidates.append({**r,"article_url":page})
    if old:
        print(f"[MIRROR-CATALOGUE-OLD] {page}: {len(old)} hồ sơ danh mục quá 62 ngày, chưa xác minh ngày trên bản gốc: {old[:20]}")
    return sorted(candidates,key=lambda r:not bool(issuer_from_document_number(r.get("number"))))[:limit]


def configure_backfill(config):
    """Deepen only a scheduled secondary pass; never increase worker concurrency."""
    return {**config,"max_pages":max(int(config.get("max_pages",1)),6),
            "max_items":max(int(config.get("max_items",120)),320),
            "optional_work_budget_seconds":65,"deep_budget_seconds":40,
            "deep_max_articles":max(int(config.get("deep_max_articles",5)),12),
            "max_detail_enrichment":max(int(config.get("max_detail_enrichment",12)),22),
            "mirror_listing_limit":96,
            # Respect explicit stage-only routes: slow direct PDFs belong in
            # the review lane, even during the broader rotating backfill.
            "mirror_immediate_checks":max(0,min(2,int(config.get("mirror_immediate_checks",2)))),
            "mirror_backfill":True}
