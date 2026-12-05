"""Persistent article-level deep discovery queue and short-lived verified metadata cache."""
import threading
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

def register(source, items):
    """Remember public article leads, even when scan time runs out."""
    with LOCK:
        state=read()
        changed=False
        stamp=now().isoformat()
        for item in items:
            article=canonicalize_url(item["link"])
            k=key(source,article)
            if k not in state["items"]:
                state["items"][k]={"source":source,"article":article,"title":str(item.get("title") or "")[:300],
                                  "status":"pending","attempts":0,"updated_at":stamp,"next_at":stamp}
                changed=True
        if changed:
            _write_json(PATH,state)

def due(source, limit=3):
    stamp=now().isoformat()
    with LOCK:
        entries=[r for r in read()["items"].values() if r.get("source")==source and r.get("status")=="pending" and r.get("next_at","")<=stamp]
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
            "rows":rows,"review":review,"count":count,"error":str(error)[:180]}
        _write_json(PATH,state)

def stats(source):
    with LOCK:
        rows=[r for r in read()["items"].values() if r.get("source")==source]
    return {"pending":sum(r.get("status")=="pending" for r in rows),
            "checked":sum(r.get("status")=="checked" for r in rows)}
