"""Soft collection deadline: stop scheduling, drain in-flight sources, then deliver."""
import time
import re
import hashlib
from urllib.parse import urlsplit
from datetime import datetime, timezone, timedelta
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED


def prioritize_deferred_sources(sources, deferred_urls, core_urls=()):
    pending=set(deferred_urls or [])
    # Preserve the administrative round-robin order within both groups.
    core={url:index for index,url in enumerate(core_urls)}
    return sorted(sources,key=lambda source: (0,core[source.get("url")]) if source.get("url") in core else (1,source.get("url") not in pending))


def exact_origin(source):
    """Do not infer shared transport health from parent domains or aliases."""
    try:
        u=urlsplit(source.get("url",""))
        if u.scheme not in ("http","https") or not u.hostname:
            return None
        return u.scheme,u.hostname.lower(),u.port or (443 if u.scheme=="https" else 80)
    except ValueError:
        return None


def failed_historical_retries_only(source,result):
    """Old due URLs with independently failed detail connections are not live results."""
    origin=exact_origin(source)
    items=result.get("items") or []
    return bool(origin and items and result.get("primary_item_count")==0
                and not result.get("document_leads") and not result.get("fallback_used")
                and all(item.get("_deep_retry")
                        and item.get("_detail_transport_failure") in {"hard_transport","connect_timeout"}
                        and item.get("detail_access_status")=="retryable_error"
                        and not item.get("header_evidence")
                        and not item.get("metadata_extracted_from")
                        and exact_origin({"url":item.get("link","")})==origin
                        for item in items))


def transport_failure(source,result):
    """Classify only initial connection failures tied to the registered host.

    Redirects, read timeouts, denied HTTP, attachment errors and an empty
    accessible catalogue are not evidence that a different path is unreachable.
    """
    origin=exact_origin(source)
    if (not origin or result.get("primary_access_ok") is not False
            or result.get("http_status") is not None
            or (result.get("items") and not failed_historical_retries_only(source,result))
            or result.get("document_leads") or result.get("fallback_used")
            or result.get("browser_status") in {"success","no_items"}):
        return ""
    # The collector parses the complete initial error before shortening the
    # human-readable diagnostic. Long Liferay query strings can otherwise
    # hide the actual socket exception beyond the log limit.
    evidence=result.get("primary_transport") or {}
    if (isinstance(evidence,dict) and isinstance(evidence.get("origin"),(tuple,list))
            and tuple(evidence["origin"])==origin
            and evidence.get("kind") in {"hard_transport","connect_timeout"}):
        return evidence["kind"]
    error=str(result.get("primary_error") or "")
    pool=re.search(r"\b(HTTPS?ConnectionPool)\(host=['\"]([^'\"]+)['\"],\s*port=(\d+)",error,re.I)
    if (not pool or pool[2].lower()!=origin[1] or int(pool[3])!=origin[2]
            or pool[1].lower()!=origin[0]+"connectionpool"):
        return ""
    # With urllib3's request-path format, classify the exception, not a
    # keyword that may be embedded in the URL. Truncated messages lacking
    # the cause cannot establish a transport failure.
    cause=error[pool.end():]
    if "Max retries exceeded with url:" in cause:
        if " (Caused by " not in cause:
            return ""
        cause=cause.rsplit(" (Caused by ",1)[-1]
    if error.startswith("CONNECTION:") and re.search(
            r"NameResolutionError|Failed to resolve|Network is unreachable|No route to host",cause,re.I):
        return "hard_transport"
    if error.startswith("TIMEOUT:") and "ConnectTimeoutError" in cause and "ReadTimeoutError" not in cause:
        return "connect_timeout"
    return ""


def _repeated_transport_probe_url(source, config, record, *, now=None, kind="connect_timeout"):
    """One due direct connection attempt for a precisely observed recurring failure.

    Keep all retry scheduling, browser/feed fallbacks, read/status retries and
    attachment verification unchanged. Never infer failure from another path,
    host, stale observation, HTTP response, read timeout or fallback success.
    """
    raw=str(source.get("url") or "")
    base=str(config.get("listing_url") or raw).strip()
    try:
        u=urlsplit(raw)
        if (not exact_origin(source) or u.username or u.password or u.fragment
                or raw!=base or str(config.get("mode","auto")).lower()=="rss"
                or re.search(r"\.(?:pdf|docx?|xlsx?|zip|rar|png|jpe?g)(?:$|/)",u.path,re.I)):
            return ""
        from .normalizer import canonicalize_url
        if (not isinstance(record,dict) or record.get("url")!=canonicalize_url(raw)
                or record.get("status")!="retry_pending" or int(record.get("attempts",0))<2
                or record.get("primary_access_ok") is not False or record.get("http_status") is not None
                or type(record.get("last_items_collected")) is not int or record["last_items_collected"]!=0
                or record.get("fallback_used") is not False):
            return ""
        now=now or datetime.now(timezone.utc)
        stamp=datetime.fromisoformat(str(record.get("last_failed_at","")).replace("Z","+00:00"))
        if not timedelta(0)<=now-stamp<=timedelta(hours=24):
            return ""
        error=str(record.get("last_error",""))
        compact=record.get("primary_transport") or {}
        if not isinstance(compact,dict):
            compact={}
        if transport_failure(source,{"primary_access_ok":False,"http_status":None,
                "primary_error":error,"browser_status":record.get("browser_status"),
                "primary_transport":compact})!=kind:
            return ""
        # urllib3 logs its actual attempted request path. Do not transfer the
        # policy to a redirected page, another filter, or another pagination URL.
        return raw if exact_attempted_path(raw,error) or (compact.get("exact_request_url")==raw and isinstance(compact.get("origin"),(tuple,list)) and tuple(compact["origin"])==exact_origin(source) and compact.get("kind")==kind) else ""
    except (TypeError,ValueError,OverflowError):
        return ""


def exact_attempted_path(raw,error):
    """Match the actual attempted URL path, not merely a common host."""
    try:
        attempted=re.search(r"Max retries exceeded with url: (\S+) \(Caused by",error,re.I)
        if not attempted:
            return False
        from requests import Request
        from requests.utils import requote_uri
        return requote_uri(attempted[1])==Request("GET",raw).prepare().path_url
    except (TypeError,ValueError):
        return False


def repeated_connect_probe_url(source,config,record,*,now=None):
    # Only connect timeouts change the HTTP retry adapter; hard routing
    # failures already fail fast in ScanRetry.
    return _repeated_transport_probe_url(source,config,record,now=now)


def chronic_connect_probe_policy(source,config,record,*,now=None,stagger=False):
    """Bound optional work only after a repeated exact initial connection failure.

    Preserve the direct test every due run. Alternate a previously failed
    browser timeout with a direct-only probe; the next run restores browser
    fallback because the prior result records that no browser was attempted.
    Never apply to ambiguous/redirect, recovered, RSS or denied sources.
    """
    probe=repeated_connect_probe_url(source,config,record,now=now)
    kind="connect_timeout"
    if not probe:
        probe=_repeated_transport_probe_url(source,config,record,now=now,kind="hard_transport")
        kind="hard_transport"
    if not probe:
        return {}
    try:
        first=datetime.fromisoformat(str(record.get("first_failed_at","")).replace("Z","+00:00"))
        last=datetime.fromisoformat(str(record.get("last_failed_at","")).replace("Z","+00:00"))
        if first.tzinfo is None:
            first=first.replace(tzinfo=timezone.utc)
        if last.tzinfo is None:
            last=last.replace(tzinfo=timezone.utc)
        if int(record.get("attempts",0))<6 or last-first<timedelta(hours=24):
            return {}
        policy={"url":probe,"optional_budget_seconds":45,
                "defer_browser":record.get("browser_attempted") is True and record.get("browser_status")=="error:TimeoutError"}
        # When a broad scan is starving, spread returning same-runner
        # browser probes across three time slots. The direct connection is
        # still checked every admitted run. Force a browser opportunity after
        # two actual direct-only deferrals, even if time-slot scheduling slips.
        if stagger and record.get("browser_status") in {"deferred_after_repeated_timeout","deferred_after_repeated_transport"}:
            streak=max(0,int(record.get("browser_deferred_streak",1)))
            if streak<2:
                stamp=now or datetime.now(timezone.utc)
                slot=int(stamp.timestamp())//1800
                phase=int(hashlib.sha256(probe.encode()).hexdigest()[:8],16)%3
                policy["defer_browser"]=slot%3!=phase
        if kind=="hard_transport":
            # Do not shrink the existing supplemental feed/detail budget.
            # Only alternate the repeatedly timed-out same-runner browser.
            policy["transport_kind"]=kind
        return policy
    except (TypeError,ValueError,OverflowError):
        return {}



class RunTransportGuard:
    """Defer later paths on the same observed failing origin in this run only."""
    def __init__(self):
        self.hard=set()
        self.timeouts={}
    def observe(self,source,result):
        origin=exact_origin(source)
        if not origin:
            return
        if result.get("primary_access_ok") is True:
            self.hard.discard(origin)
            self.timeouts.pop(origin,None)
            return
        previously_blocked=self.blocked(source)
        kind=transport_failure(source,result)
        if not kind:
            # A freshly confirmed failed socket on this exact path is still
            # transport evidence if already discovered, queued references
            # survive. Do not hide these leads; only defer later same-origin
            # paths when no fresh primary listing, browser or feed succeeded.
            compact=result.get("primary_transport") or {}
            if (result.get("primary_access_ok") is False and result.get("http_status") is None
                    and result.get("primary_item_count")==0 and not result.get("items")
                    and not result.get("fallback_used") and not result.get("feed_supplement_used")
                    and result.get("browser_status") not in {"success","no_items"}
                    and isinstance(compact,dict)
                    and compact.get("exact_request_url")==source.get("url")
                    and isinstance(compact.get("origin"),(tuple,list))
                    and tuple(compact.get("origin",()))==origin
                    and compact.get("kind") in {"hard_transport","connect_timeout"}):
                kind=compact["kind"]
        if kind=="hard_transport":
            self.hard.add(origin)
        elif kind=="connect_timeout":
            # Two distinct URLs, not repeated requests to the same route.
            self.timeouts.setdefault(origin,set()).add(source.get("url"))
        if not previously_blocked and self.blocked(source):
            print(f"[TRANSPORT-GUARD] {origin[0]}://{origin[1]}:{origin[2]} kind={kind}; chỉ hoãn đường dẫn chưa chạy cùng máy chủ trong lượt này.")
    def blocked(self,source):
        origin=exact_origin(source)
        return bool(origin and (origin in self.hard or len(self.timeouts.get(origin,()))>=2))


def collect_with_budget(sources, scan_one, on_complete, workers, deadline, clock=None):
    clock=clock or time.monotonic
    sources=list(sources)
    pending=list(sources)
    attempted=[]
    active={}
    transport=RunTransportGuard()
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
                if transport.blocked(source):
                    continue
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
            completed=[]
            for future in sorted(done,key=lambda f:active[f]):
                i=active.pop(future)
                try:
                    result=future.result()
                except Exception as exc:
                    result={"items":[],"status":f"Lỗi: {type(exc).__name__}"[:45],"http_status":None,
                            "pages":0,"duration":0,"error":str(exc)[:500],"fallback_used":False,
                            "primary_access_ok":False}
                transport.observe(attempted[i],result)
                completed.append((i,attempted[i],result))
            # Observe every already completed result before admitting new paths;
            # two simultaneous connect failures must close the same origin before
            # a third path is submitted. Still refill before coordinator writes.
            while len(active)<workers and submit_next():
                pass
            for i,source,result in completed:
                on_complete(i,source,result)
            while len(active)<workers and submit_next():
                pass
    # A later successful in-flight path can reopen the origin. Only mark
    # origins still blocked at end of run, never remove them from the registry.
    return attempted,[{**row,"defer_reason":"host_transport"} if transport.blocked(row) else row for row in pending]
