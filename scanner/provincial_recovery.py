"""Bounded discovery lane for deferred provincial sources; not a primary retry."""
import re
from urllib.parse import urlsplit
from .normalizer import canonicalize_url
from .provincial_mirrors import provincial_host
from .collectors import _automatic_official_feed_url


def select_recovery_feeds(deferred, registered_sources, history=(), limit=2):
    """Select host-restricted public feeds, rotate across neglected hosts.

    Never fetch a blocked primary URL here and never report its recovery.
    """
    registered={canonicalize_url(r.get("url","")) for r in registered_sources}
    recent={}
    for index,run in enumerate(history):
        for row in run.get("provincial_recovery",[]):
            if row.get("host"):
                recent[row["host"]]=index+1
    by_host={}
    for source in deferred:
        if source.get("defer_reason"):
            continue
        url=source.get("url","")
        province=provincial_host(url)
        host=(urlsplit(url).hostname or "").lower().removeprefix("www.")
        if not province or not host:
            continue
        error=str(source.get("last_error","")).upper()
        if source.get("http_status") in {401,403,407,429} or re.search(r"HTTP\s*(?:401|403|407|429)|CAPTCHA|ACCESS DENIED|FORBIDDEN",error):
            continue
        if not error.startswith(("TIMEOUT:","CONNECTION:")):
            continue
        feed=_automatic_official_feed_url(url)
        if not feed or canonicalize_url(feed) in registered:
            continue
        row={"host":host,"province":province,"primary_url":url,
             "source":{"name":str(source.get("name") or host)+" – RSS khám phá độc lập","url":feed,"group":source.get("group","Địa phương"),"row":None,"provincial_recovery":True},
             "config":{"mode":"rss","max_pages":1,"max_items":12,"timeout_connect":5,"timeout_read":8,
                       "allowed_final_domains":[host],"optional_work_budget_seconds":14,
                       "apps_script_fallback":False,"detail_metadata_enrichment":False}}
        # Same host shares one discovery feed. Keep the primary catalogue itself
        # registered separately; a result here never changes its retry state.
        by_host.setdefault(host,row)
    candidates=sorted(by_host.values(),key=lambda r:(recent.get(r["host"],0),r["province"],r["host"]))
    selected=[];provinces=set()
    for row in candidates:
        if row["province"] in provinces:continue
        selected.append(row);provinces.add(row["province"])
        if len(selected)>=max(0,int(limit)):break
    return selected if limit>0 else []
