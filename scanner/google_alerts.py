"""Optional private Google Alerts Atom feeds; never export subscription URLs."""
import os
import re
import requests
import xml.etree.ElementTree as ET
from urllib.parse import urlsplit,parse_qs
from .session_watch import law_candidate
from .normalizer import canonicalize_url

def collect_alerts(entries,year):
    feeds=os.getenv("GOOGLE_ALERTS_RSS_URLS","").split()
    if not feeds:
        print("[GOOGLE-ALERTS] Not configured; regular public RSS remains active.")
        return []
    results=[];seen=set()
    for url in feeds[:3]:
        try:
            p=urlsplit(url)
            if p.scheme!="https" or p.hostname not in {"www.google.com","google.com"} or not p.path.startswith("/alerts/feeds/") or p.username or p.password or p.port not in (None,443):
                continue
            with requests.get(url,timeout=(4,6),stream=True,allow_redirects=False) as response:
                if response.status_code!=200:continue
                data=bytearray()
                for chunk in response.iter_content(65536):
                    data.extend(chunk)
                    if len(data)>1000000:break
            if len(data)>1000000 or b"<!DOCTYPE" in data.upper():continue
            root=ET.fromstring(data)
            for item in root.findall("{*}entry")[:25]:
                title=re.sub(r"<[^>]+>","",item.findtext("{*}title",""))
                link=item.find("{*}link")
                if link is None:continue
                raw=link.get("href","")
                dest=urlsplit(raw)
                if dest.hostname in {"www.google.com","google.com"} and dest.path=="/url":
                    params=parse_qs(dest.query)
                    raw=(params.get("url") or params.get("q") or [""])[0]
                dest=urlsplit(raw)
                if dest.scheme!="https" or dest.username or dest.password or re.search(r"token=|signature=|password=|session=|api[_-]?key=",dest.query,re.I):continue
                public=canonicalize_url(raw)
                if public in seen:continue
                row={"title":title,"link":public,"published_date":None}
                if law_candidate(row,entries,year):
                    results.append(row);seen.add(public)
        except Exception:
            print("[GOOGLE-ALERTS] Feed unavailable or invalid; no private URL logged.")
    print(f"[GOOGLE-ALERTS] {len(results)} public law candidates.")
    return results[:15]
