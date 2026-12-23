"""Soft collection deadline: stop scheduling, drain in-flight sources, then deliver."""
import time
from urllib.parse import urlsplit
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED


def prioritize_deferred_sources(sources, deferred_urls, core_urls=()):
    pending=set(deferred_urls or [])
    # Preserve the administrative round-robin order within both groups.
    core={url:index for index,url in enumerate(core_urls)}
    return sorted(sources,key=lambda source: (0,core[source.get("url")]) if source.get("url") in core else (1,source.get("url") not in pending))


def collect_with_budget(sources, scan_one, on_complete, workers, deadline, clock=None):
    clock=clock or time.monotonic
    sources=list(sources)
    pending=list(sources)
    attempted=[]
    active={}
    def host_of(source):
        host=(urlsplit(source.get("url","")).hostname or "").lower().removeprefix("www.")
        # Related provincial subdomains share one infrastructure budget.
        parts=host.split(".")
        if len(parts)>=4 and parts[-2:]==["gov","vn"]:
            return ".".join(parts[-3:])
        return host
    with ThreadPoolExecutor(max_workers=max(1,min(5,workers))) as pool:
        workers=max(1,min(5,workers))
        def submit_next():
            if not pending or (attempted and clock()>=deadline):
                return False
            # Skip a temporarily saturated host rather than leaving idle workers
            # while independent sources are waiting. Pending order stays stable.
            counts={}
            for j in active.values():
                host=host_of(attempted[j])
                counts[host]=counts.get(host,0)+1
            for pos,source in enumerate(pending):
                host=host_of(source)
                if host and counts.get(host,0)>=2:
                    continue
                source=pending.pop(pos)
                index=len(attempted)
                attempted.append(source)
                active[pool.submit(scan_one,source)]=index
                return True
            return False
        while len(active)<workers and submit_next():
            pass
        while active:
            done,_=wait(active,return_when=FIRST_COMPLETED)
            for future in sorted(done,key=lambda f:active[f]):
                i=active.pop(future)
                try:
                    result=future.result()
                except Exception as exc:
                    result={"items":[],"status":f"Lỗi: {type(exc).__name__}"[:45],"http_status":None,
                            "pages":0,"duration":0,"error":str(exc)[:500],"fallback_used":False,
                            "primary_access_ok":False}
                # Refill freed collection slots before the coordinator performs
                # synchronous persistence/delivery. Source workers remain read-only
                # and the coordinator still owns every callback and Sheet write.
                while len(active)<workers and submit_next():
                    pass
                on_complete(i,attempted[i],result)
            while len(active)<workers and submit_next():
                pass
    return attempted,pending
