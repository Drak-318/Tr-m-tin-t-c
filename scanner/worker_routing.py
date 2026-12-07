"""Fail-open source ownership using recent, positive, per-URL observations."""
from datetime import datetime, timezone
from pathlib import Path
import json
from .normalizer import canonicalize_url
from .sheets import _post

def get_worker_coverage():
    try:
        data=_post({"action":"worker_coverage"},timeout=12,attempts=1)
        if data.get("status")=="worker_coverage" and data.get("version")==1:
            return data.get("observations",[])
    except Exception as exc:
        print(f"[WORKER-COVERAGE] Chưa có xác nhận từ cổng nhận ({type(exc).__name__}); GitHub giữ nhiệm vụ.")
    return []

def defer_covered_sources(sources,priority_urls,observations,now=None,routing=None):
    now=now or datetime.now(timezone.utc)
    routing=routing if routing is not None else json.loads((Path(__file__).resolve().parents[1]/"apps_script/worker_sources.json").read_text(encoding="utf-8"))
    key=canonicalize_url
    priority={key(u) for u in priority_urls}
    fixed={key(u):"A" for u in routing.get("fixed_sources",[])}
    fixed.update({key(u):"B" for u in routing.get("browser_fixed_sources",[])})
    held={key(u) for u in routing.get("hold_sources",[])}
    latest={}
    for row in observations or []:
        if not isinstance(row,dict):continue
        u=key(row.get("url",""));worker=row.get("worker")
        if fixed.get(u)!=worker or u in held or u in priority:continue
        # Deep-discovery newspapers are supplemental; GitHub retains its own scan.
        from urllib.parse import urlsplit
        if (urlsplit(u).hostname or "").removeprefix("www.") in {"nhandan.vn","giaoducthoidai.vn"}:continue
        try:
            stamp=datetime.fromisoformat(str(row.get("observed_at","")).replace("Z","+00:00"))
            age=(now-stamp).total_seconds()
        except (ValueError,TypeError):continue
        if not 0<=age<=7200:continue
        if u not in latest or age<latest[u][0]:
            latest[u]=(age,worker,row.get("ok") is True)
    keep=[]; deferred=[]
    for src in sources:
        u=key(src.get("url","")); observation=latest.get(u)
        if observation and observation[2] and observation[0]<= (90 if observation[1]=="A" else 60)*60:
            deferred.append({**src,"defer_reason":"worker_coverage","worker":observation[1]})
        else:keep.append(src)
    # Never turn a full/remaining run into an empty successful scan.
    return (keep,deferred) if keep else (sources,[])


def summarize_worker_observations(registry, observations, now=None):
    """Summarize latest observation per worker/source, never claim yield or delivery from a status alone."""
    now=now or datetime.now(timezone.utc)
    known={canonicalize_url(r.get("url","")) for r in registry}
    latest={}
    for row in observations or []:
        if not isinstance(row,dict):
            continue
        worker=row.get("worker")
        url=canonicalize_url(row.get("url",""))
        if worker not in {"A","B"} or url not in known:
            continue
        try:
            stamp=datetime.fromisoformat(str(row.get("observed_at","")).replace("Z","+00:00"))
            age=(now-stamp).total_seconds()
        except (ValueError,TypeError):
            continue
        if age<0:
            continue
        key=(worker,url)
        if key not in latest or age<latest[key][0]:
            latest[key]=(age,row.get("ok") is True)
    metrics={w:{"observed_sources":0,"fresh_success":0,"fresh_failure":0,"stale":0} for w in ("A","B")}
    for (w,_), (age,ok) in latest.items():
        m=metrics[w]
        m["observed_sources"]+=1
        if age>(90 if w=="A" else 60)*60:
            m["stale"]+=1
        else:
            m["fresh_success" if ok else "fresh_failure"]+=1
    return metrics
