"""Read-only inventory and bounded public source probe; usable on GitHub or VPS.
Never requires Sheets secrets, writes scan memory, or publishes documents.
"""
import argparse
from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import time
from urllib.parse import urlsplit
import requests
from bs4 import BeautifulSoup
from scanner.config import load_source_config, config_for_source
from scanner.source_registry import load_sources_from_csv
from scanner.admin_routing import assign_sources, source_route
from scanner.worker_exchange import safe_url
from scanner.source_strategy import method_plan,yield_counts
from scanner.persistent_memory import load_source_retry_queue, recent_scan_history
from scanner.normalizer import canonicalize_url
from scanner.scan_budget import collect_with_budget
from scanner.collectors import parse_html_items,parse_feed,HEADERS
from scanner.egp_catalog import scan_catalog

def plan_rows(sources,config,retry,history):
    last={}
    for run in history:
        for row in run.get("source_outcome_audit",{}).get("sources",[]):
            if not str(row.get("status","")).startswith("deferred"):
                last[canonicalize_url(row.get("url",""))]=row
    rows=[]
    for source in sources:
        url=source["url"];key=canonicalize_url(url)
        observation=last.get(key,{})
        blocked=retry.get(key,{})
        status=blocked.get("http_status") if blocked.get("status")=="retry_pending" else observation.get("http_status")
        rows.append({"name":source["name"],"url":url,"group":source["group"],"owner":source_route(source),
            "discovered":bool(source.get("discovered")),"plan":method_plan(source,config_for_source(source,config)),
            "last_http_status":status,"previous_method":observation.get("retrieval_method",""),
            "previous_raw_items":observation.get("item_count"),"previous_candidates":observation.get("document_candidates"),
            "status":"not_probed"})
    return rows

def probe(row,cfg):
    start=time.monotonic();code=None
    # No credentials, arbitrary API probes, CAPTCHA, or access restriction bypass.
    if row.get("last_http_status") in {401,403,407,429,451}:
        return {"status":"prior_access_restriction","http_status":row["last_http_status"]}
    url=cfg.get("listing_url") or row["url"]
    if not safe_url(url) and not (url.startswith("http://") and safe_url("https://"+url[7:])):
        return {"status":"unsupported_or_sensitive_url"}
    session=requests.Session();session.headers.update(HEADERS)
    try:
        if cfg.get("parser")=="egp_public_catalog":
            result=scan_catalog(session,{**cfg,"max_pages":1,"timeout_connect":4,"timeout_read":7})
            return {"status":"api_metadata" if result["primary_access_ok"] else "api_error",
                "http_status":result["http_status"],"raw_items":result["primary_item_count"],
                **{k:v for k,v in yield_counts([],result["document_leads"]).items() if k!="raw_items"},
                "duration":round(time.monotonic()-start,2)}
        # One GET on configured public URL. No retries during an audit.
        response=session.get(url,timeout=(4,7),stream=True,allow_redirects=True)
        code=response.status_code
        with response:
            if code!=200:return {"status":"http_error","http_status":code}
            if urlsplit(response.url).hostname!=urlsplit(url).hostname:
                return {"status":"redirect_review","http_status":code}
            data=bytearray()
            for chunk in response.iter_content(65536):
                data.extend(chunk)
                if len(data)>2_000_000:return {"status":"body_limit","http_status":code}
        body=bytes(data)
        # Evidence of a script data layer is a lead for manual adapter review,
        # not permission to call an arbitrary endpoint.
        text=body.decode(response.encoding or "utf-8",errors="replace")
        if cfg.get("mode")=="rss" or re.search(r"<(?:rss|feed)\b",text[:500],re.I):
            items=parse_feed(body,200);hints=0
        else:
            soup=BeautifulSoup(body,"html.parser")
            hints=sum(bool(re.search(r'(?i)(?:/api/|/services/|__NEXT_DATA__|__NUXT__)',s.get_text() or s.get("src",""))) for s in soup.find_all("script"))
            items,_=parse_html_items(body,response.url,cfg)
        signals=yield_counts(items)
        return {"status":"has_candidates" if signals["document_candidates"] else "weak_or_empty",
                "http_status":code,**signals,"api_script_hints":hints,"duration":round(time.monotonic()-start,2)}
    except requests.RequestException as e:
        return {"status":"network_error","http_status":code,"error":type(e).__name__}
    except Exception as e:
        return {"status":"parser_error","http_status":code,"error":type(e).__name__}
    finally:session.close()

def main():
    ap=argparse.ArgumentParser();ap.add_argument("--inventory-only",action="store_true")
    ap.add_argument("--offset",type=int,default=0);ap.add_argument("--limit",type=int,default=10000)
    ap.add_argument("--budget",type=int,default=600);ap.add_argument("--output",default="fleet_probe.json")
    a=ap.parse_args();config=load_source_config()
    sources=list(assign_sources(load_sources_from_csv()))
    rows=plan_rows(sources,config,load_source_retry_queue(),recent_scan_history(30))
    mapping={r["url"]:r for r in rows}
    selected=sources[max(0,a.offset):max(0,a.offset)+max(0,a.limit)]
    if not a.inventory_only:
        def work(src):return probe(mapping[src["url"]],config_for_source(src,config))
        def complete(i,src,result):
            mapping[src["url"]].update(result)
            print(src["name"],result.get("status"),result.get("http_status"),result.get("document_candidates"),flush=True)
        collect_with_budget(selected,work,complete,5,time.monotonic()+max(5,min(a.budget,1500)))
    summary={"generated_at":datetime.now(timezone.utc).isoformat(),"registered":len(rows),
        "configured":sum(not r["discovered"] for r in rows),"auto_discovered":sum(r["discovered"] for r in rows),
        "methods":dict(Counter(r["plan"]["primary"] for r in rows)),
        "results":dict(Counter(r["status"] for r in rows)),"rows":rows}
    Path(a.output).write_text(json.dumps(summary,ensure_ascii=False,indent=2)+"\n")
    print({k:v for k,v in summary.items() if k!="rows"})
if __name__=="__main__":main()
