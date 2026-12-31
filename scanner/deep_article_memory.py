"""Persistent article-level deep discovery queue and short-lived verified metadata cache."""
import threading
import hashlib
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from .persistent_memory import _read_json, _write_json, DATA_DIR
from .normalizer import canonicalize_url

PATH=DATA_DIR/"deep_article_memory.json"
LOCK=threading.RLock()

def now():
    return datetime.now(timezone.utc)

def read():
    return _read_json(PATH, {"version":1,"items":{}})

def key(source, article):
    return canonicalize_url(source)+"|"+canonicalize_url(article)

def listing_signature(item):
    """Only observable listing data, not volatile scrape timestamps or position."""
    attachments=sorted({canonicalize_url(a.get("url","")) for a in
                        (item.get("attachment_candidates") or []) if isinstance(a,dict) and a.get("url")})
    fields=[ " ".join(str(item.get(k) or "").split()) for k in
             ("title","issue_date","source_updated_date","doc_number","pdf_url")]
    return hashlib.sha256(json.dumps([fields,attachments],ensure_ascii=False).encode()).hexdigest()


def register(source, items, seed_items=()):
    """Detect new/changed listing entries; never erase previously found evidence."""
    with LOCK:
        state=read()
        changed=False
        stamp=now().isoformat()
        stats={"new":0,"changed":0,"unchanged":0}
        grouped={}
        for item in items:
            item.pop("_deep_change",None)
            grouped.setdefault(canonicalize_url(item["link"]),[]).append(item)
        for article, variants in grouped.items():
            # Navigation and headline links can repeat the same article with
            # different labels. Compare the whole stable set, not each label.
            item=max(variants,key=lambda r:(legal_relevance(r),len(str(r.get("title") or "")),listing_signature(r)))
            k=key(source,article)
            signatures=sorted({listing_signature(r) for r in variants})
            signature=signatures[0] if len(signatures)==1 else hashlib.sha256("|".join(signatures).encode()).hexdigest()
            prior=state["items"].get(k)
            if prior is None:
                state["items"][k]={"source":source,"article":article,"title":str(item.get("title") or "")[:300],
                                  "status":"pending","attempts":0,"updated_at":stamp,"next_at":stamp,
                                  "listing_signature":signature}
                item["_deep_change"]="new"
                stats["new"]+=1
                changed=True
            elif prior.get("listing_signature") and prior["listing_signature"]!=signature:
                prior.update({"listing_signature":signature,"title":str(item.get("title") or "")[:300],
                              "status":"pending","next_at":stamp,"updated_at":stamp})
                item["_deep_change"]="changed"
                stats["changed"]+=1
                changed=True
            else:
                # Migrate existing memory without forcing a full re-scan.
                if not prior.get("listing_signature"):
                    prior["listing_signature"]=signature
                    prior["updated_at"]=stamp
                    changed=True
                stats["unchanged"]+=1
        # Historical registry detail routes are durable review seeds, not
        # observations on the current listing. Never replace an existing
        # listing signature, completed evidence, status or retry timer.
        if seed_items:
            stats["seeded"]=0
            for item in seed_items:
                article=canonicalize_url(item.get("link",""))
                if not article:
                    continue
                k=key(source,article)
                if k in state["items"]:
                    continue
                state["items"][k]={"source":source,"article":article,"title":str(item.get("title") or "")[:300],
                                  "status":"pending","attempts":0,"updated_at":stamp,"next_at":stamp}
                stats["seeded"]+=1
                changed=True
        if changed:
            _write_json(PATH,state)
        return stats


def legal_relevance(item):
    return bool(re.search(r"\b(?:luật|nghị định|thông tư|nghị quyết|quyết định|công văn|văn bản|chỉ thị|quy định|chính sách|công báo)\b",
                          str(item.get("title") or ""),re.I) or item.get("doc_number") or item.get("_sitemap_lead"))


def prioritize(items, retries):
    """Allocate the first slots to a changed/new entry and a due older retry."""
    fresh=sorted([r for r in items if r.get("_deep_change")],
                 key=lambda r:(not legal_relevance(r),r["_deep_change"]!="changed"))
    fresh_urls={canonicalize_url(r["link"]) for r in fresh}
    by_url={canonicalize_url(r["link"]):r for r in items}
    old=[dict(by_url.get(canonicalize_url(r["link"]),r),_deep_retry=True,_deep_refresh=bool(r.get("_deep_refresh"))) for r in retries if canonicalize_url(r["link"]) not in fresh_urls]
    ordered=[]
    for i in range(max(len(fresh),len(old))):
        if i<len(fresh): ordered.append(fresh[i])
        if i<len(old): ordered.append(old[i])
    selected={canonicalize_url(r["link"]) for r in ordered}
    return ordered+[r for r in items if canonicalize_url(r["link"]) not in selected]

def due(source, limit=3, exclude=()):
    stamp=now().isoformat()
    excluded={canonicalize_url(url) for url in exclude}
    with LOCK:
        entries=[r for r in read()["items"].values() if r.get("source")==source and r.get("article") not in excluded and r.get("status")=="pending" and r.get("next_at","")<=stamp]
    entries.sort(key=lambda r:(r.get("next_at",""),r.get("updated_at","")))
    return [{"link":r["article"],"title":r["title"],"_deep_retry":True} for r in entries[:limit]]

def refresh_due(source, items, limit=1):
    """Reserve a bounded revisit for cached articles still present on a listing.
    A file can appear later without changing headline or URL.
    """
    stamp=now().isoformat()
    current={canonicalize_url(r["link"]):r for r in items if not r.get("_deep_change")}
    with LOCK:
        candidates=[r for r in read()["items"].values()
                    if r.get("source")==source and r.get("status")=="checked"
                    and r.get("article") in current and r.get("next_at","")<=stamp]
        listed={canonicalize_url(r["link"]) for r in items}
        cutoff=(now()-timedelta(days=7)).isoformat()
        archived=[r for r in read()["items"].values() if r.get("source")==source
                  and r.get("status")=="checked" and r.get("article") not in listed
                  and cutoff<=r.get("updated_at","") and r.get("next_at","")<=stamp and legal_relevance(r)]
    candidates.sort(key=lambda r:(not legal_relevance(r),r.get("next_at","")))
    # An overdue archived article must not depend on a particular cron hour.
    overdue = (now()-timedelta(hours=24)).isoformat()
    if items and archived and limit>0 and (not candidates or now().hour%3==0
            or min(r["next_at"] for r in archived) <= overdue < candidates[0]["next_at"]):
        old=min(archived,key=lambda r:r["next_at"])
        current[old["article"]]={"link":old["article"],"title":old["title"]}
        candidates.insert(0,old)
    return [dict(current[r["article"]],_deep_retry=True,_deep_refresh=True)
            for r in candidates[:max(0,limit)]]

def lookup(source, article):
    with LOCK:
        return read()["items"].get(key(source,article))

def cached(source,article):
    row=lookup(source,article)
    if row and row.get("status")=="checked" and row.get("next_at","")>now().isoformat():
        return row
    return None

def record(source, article, title, rows, review, count, error=""):
    with LOCK:
        state=read()
        k=key(source,article)
        prior=state["items"].get(k,{})
        stamp=now()
        # Cache only a completed scan; keep unresolved work retryable.
        pending=bool(error or any(not row.get("non_instrument") for row in review))
        attempts=int(prior.get("attempts",0))+1 if pending else 0
        minutes=min(1440,15*2**min(7,max(0,attempts-1))) if pending else (360 if count else 120)
        # A known remaining batch is ordinary queued work, not a source failure.
        # Keep it moving instead of pushing it into a one-day failure backoff.
        from .deep_document_discovery import DEFERRED_FILE_REASONS
        if any(row.get("error") in DEFERRED_FILE_REASONS for row in review):
            minutes=min(minutes,30)
        attachment_urls=sorted({canonicalize_url(r.get("attachment_url") or r.get("url") or r.get("link"))
                                for r in rows+review if r.get("attachment_url") or r.get("url") or r.get("link")})
        # A changed attachment list is a lead, not proof of changed file bytes.
        prior_urls=prior.get("attachment_urls")
        attachment_changed=not error and prior_urls is not None and prior_urls!=attachment_urls
        state["items"][k]={"source":source,"article":article,"title":str(title or "")[:300],
            "attachment_urls":prior_urls if error and prior_urls is not None else attachment_urls,
            "status":"pending" if pending else "checked","attempts":attempts,
            "updated_at":stamp.isoformat(),"next_at":(stamp+timedelta(minutes=minutes)).isoformat(),
            "rows":rows,"review":review,"count":count,"error":str(error)[:180],
            "listing_signature":prior.get("listing_signature","")}
        _write_json(PATH,state)
        return attachment_changed

def stats(source):
    with LOCK:
        rows=[r for r in read()["items"].values() if r.get("source")==source]
    return {"pending":sum(r.get("status")=="pending" for r in rows),
            "checked":sum(r.get("status")=="checked" for r in rows)}
