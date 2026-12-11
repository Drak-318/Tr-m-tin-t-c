"""Persistent article-level deep discovery queue and short-lived verified metadata cache."""
import threading
import hashlib
import json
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


def register(source, items):
    """Detect new/changed listing entries; never erase previously found evidence."""
    with LOCK:
        state=read()
        changed=False
        stamp=now().isoformat()
        stats={"new":0,"changed":0,"unchanged":0}
        for item in items:
            article=canonicalize_url(item["link"])
            k=key(source,article)
            signature=listing_signature(item)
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
        if changed:
            _write_json(PATH,state)
        return stats


def prioritize(items, retries):
    """Allocate the first slots to a changed/new entry and a due older retry."""
    fresh=sorted([r for r in items if r.get("_deep_change")],
                 key=lambda r:r["_deep_change"]!="changed")
    fresh_urls={canonicalize_url(r["link"]) for r in fresh}
    by_url={canonicalize_url(r["link"]):r for r in items}
    old=[dict(by_url.get(canonicalize_url(r["link"]),r),_deep_retry=True) for r in retries if canonicalize_url(r["link"]) not in fresh_urls]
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
        pending=bool(review or error)
        attempts=int(prior.get("attempts",0))+1 if pending else 0
        minutes=min(1440,15*2**min(7,max(0,attempts-1))) if pending else (360 if count else 120)
        state["items"][k]={"source":source,"article":article,"title":str(title or "")[:300],
            "status":"pending" if pending else "checked","attempts":attempts,
            "updated_at":stamp.isoformat(),"next_at":(stamp+timedelta(minutes=minutes)).isoformat(),
            "rows":rows,"review":review,"count":count,"error":str(error)[:180],
            "listing_signature":prior.get("listing_signature","")}
        _write_json(PATH,state)

def stats(source):
    with LOCK:
        rows=[r for r in read()["items"].values() if r.get("source")==source]
    return {"pending":sum(r.get("status")=="pending" for r in rows),
            "checked":sum(r.get("status")=="checked" for r in rows)}
