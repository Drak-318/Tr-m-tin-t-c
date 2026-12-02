"""Soft collection deadline: stop scheduling, drain in-flight sources, then deliver."""
import time
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED


def prioritize_deferred_sources(sources, deferred_urls, core_urls=()):
    pending=set(deferred_urls or [])
    # Preserve the administrative round-robin order within both groups.
    core={url:index for index,url in enumerate(core_urls)}
    return sorted(sources,key=lambda source: (0,core[source.get("url")]) if source.get("url") in core else (1,source.get("url") not in pending))


def collect_with_budget(sources, scan_one, on_complete, workers, deadline, clock=None):
    clock=clock or time.monotonic
    sources=list(sources)
    next_index=0
    active={}
    with ThreadPoolExecutor(max_workers=max(1,workers)) as pool:
        def submit_next():
            nonlocal next_index
            if next_index>=len(sources) or (next_index and clock()>=deadline):
                return False
            i=next_index
            next_index+=1
            active[pool.submit(scan_one,sources[i])]=i
            return True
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
                on_complete(i,sources[i],result)
            while len(active)<workers and submit_next():
                pass
    return sources[:next_index],sources[next_index:]
