"""Quality-aware retrieval signals. Discovery is not verified legal identity."""
from urllib.parse import urlsplit
from datetime import datetime
from zoneinfo import ZoneInfo
from .date_verifier import resolve_document_date
from .normalizer import extract_doc_info, normalize_document_number, is_personal_or_one_off_document

def document_candidate(item):
    title=item.get("title","")
    kind,own=extract_doc_info(title)
    supplied=normalize_document_number(item.get("doc_number"))
    kind=item.get("doc_type") or kind
    if not kind or is_personal_or_one_off_document(title,kind,supplied or own):
        return False
    # A type alone (e.g. 'Văn bản') isn't sufficient; retain drafts as leads.
    return bool(supplied or own or kind=="Dự thảo" or
                str(item.get("link","")).lower().split("?")[0].endswith((".pdf",".doc",".docx")))

def freshness_counts(items,today=None):
    today=today or datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).date()
    recent=stale=undated=0
    for item in items or []:
        if not document_candidate(item):
            continue
        day,basis=resolve_document_date(item.get("title",""),item.get("published_date"),issue_date=item.get("issue_date"),today=today)
        if day is None:undated+=1
        elif (today-day.date()).days>60:stale+=1
        else:recent+=1
    return {"recent_candidates":recent,"stale_candidates":stale,"undated_candidates":undated}

def yield_counts(items,leads=()):
    freshness=freshness_counts(items)
    return {"raw_items":len(items or []),
            "document_candidates":sum(freshness.values()),**freshness,
            "numbered_leads":sum(bool(normalize_document_number(x.get("doc_number"))) for x in leads or [])}

def needs_quality_recovery(items,config):
    if not (config.get("quality_recovery") and not config.get("source_validation_only")
                and config.get("mode")!="rss" and items):
        return False
    signals=freshness_counts(items)
    # Unknown dates remain eligible for independent verification. Only a
    # list with no plausible or no non-stale candidates needs extra discovery.
    return not (signals["recent_candidates"] or signals["undated_candidates"])

def method_plan(source,config):
    host=urlsplit(source.get("url","")).hostname or ""
    parser=config.get("parser","")
    if parser=="egp_public_catalog":primary="public_api"
    elif parser:primary="specialized_parser"
    elif config.get("mode")=="rss":primary="rss"
    else:primary="http"
    return {"primary":primary,"chromium":bool(config.get("browser_fallback") or config.get("browser_fallback_auto",True)),
            "rss_supplement":bool(config.get("fallback_feed_urls") or host.endswith((".gov.vn",".dcs.vn",".edu.vn")) or host in {"quochoi.vn","chinhphu.vn","vbpl.vn","dangcongsan.vn","baohiemxahoi.vn"}),
            "api_status":"verified_adapter" if primary=="public_api" else "not_verified",
            "avoid_restricted":True}
