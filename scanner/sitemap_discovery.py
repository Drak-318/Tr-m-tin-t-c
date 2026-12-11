"""Bounded discovery via public sitemap; lastmod is never an issue date."""
import re
import gzip
import io
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit, urlunsplit, unquote
from .normalizer import canonicalize_url

MAX_BYTES=2_000_000

def same_host(url, base):
    try:
        p,b=urlsplit(url),urlsplit(base)
        return (p.scheme=="https" and not re.search(r"(?:token|secret|password|signature|session|api[_-]?key)=",p.query,re.I) and not p.username and not p.password
                and p.port in (None,80,443) and (p.hostname or "").removeprefix("www.")==(b.hostname or "").removeprefix("www.")
                and bool(p.hostname))
    except ValueError:return False

def parse_sitemap(content, base, *, now=None, path_regex=None, limit=15, allow_undated=False):
    if len(content)>MAX_BYTES or b"<!DOCTYPE" in content.upper():raise ValueError("Sitemap too large or unsupported")
    root=ET.fromstring(content)
    tag=lambda x:x.tag.rsplit("}",1)[-1]
    kind=tag(root)
    if kind not in {"urlset","sitemapindex"}:raise ValueError("Not a sitemap")
    now=now or datetime.now(timezone.utc)
    rows=[]
    undated=[]
    for entry in root:
        fields={tag(x):(x.text or "").strip() for x in entry}
        loc=fields.get("loc","")
        if not same_host(loc,base):continue
        if kind=="sitemapindex":
            rows.append({"link":canonicalize_url(loc),"lastmod":fields.get("lastmod","")})
            continue
        p=urlsplit(loc)
        if path_regex and not path_regex.search(unquote(p.path)):continue
        try:
            news_date=next(((x.text or "").strip() for x in entry.iter() if tag(x)=="publication_date"),"")
            stamp=datetime.fromisoformat((fields.get("lastmod") or news_date).replace("Z","+00:00"))
            if stamp.tzinfo is None:stamp=stamp.replace(tzinfo=timezone.utc)
        except ValueError:
            if not allow_undated:continue
            stamp=None
        if stamp is not None and not now-timedelta(days=60)<=stamp<=now+timedelta(days=1):continue
        title=unquote(p.path.rsplit("/",1)[-1] or p.path.rstrip("/").rsplit("/",1)[-1])
        title=re.sub(r"[-_]+"," ",re.sub(r"\.html?$","",title,flags=re.I)).strip()
        if not title:continue
        (rows if stamp is not None else undated).append({"link":canonicalize_url(loc),"title":title,"source_updated_date":fields.get("lastmod") or news_date,"published_date":None,"date_source":"sitemap_lastmod_unverified" if stamp is not None else "sitemap_undated","_sitemap_lead":True})
    rows.sort(key=lambda r:r.get("lastmod",r.get("source_updated_date","")),reverse=True)
    return kind,rows[:limit]+undated[:min(2,max(0,limit-len(rows)))]

def discover(session, base, config, deadline):
    """At most three bounded requests; no redirects outside the registered host."""
    p=urlsplit(base); origin=urlunsplit((p.scheme,p.netloc,"","",""))
    def get(url):
        if not same_host(url,base) or time.monotonic()>=deadline:raise ValueError("Sitemap outside scope or budget")
        with session.get(url,timeout=(4,8),allow_redirects=False,stream=True) as r:
            r.raise_for_status()
            if r.status_code!=200:raise ValueError("Sitemap HTTP not 200")
            chunks=[];size=0
            for chunk in r.iter_content(65536):
                size+=len(chunk)
                if size>MAX_BYTES or time.monotonic()>=deadline:raise ValueError("Sitemap budget")
                chunks.append(chunk)
            data=b"".join(chunks)
            if data.startswith(b"\x1f\x8b"):
                with gzip.GzipFile(fileobj=io.BytesIO(data)) as gz:
                    data=gz.read(MAX_BYTES+1)
                if len(data)>MAX_BYTES:raise ValueError("Sitemap decompressed size")
            return data
    urls=list(config.get("sitemap_urls") or [])
    requests_left=3
    if not urls:
        try:
            requests_left-=1
            robots=get(origin+"/robots.txt").decode("utf-8","replace")
            urls=[x.split(":",1)[1].strip() for x in robots.splitlines() if x.lower().startswith("sitemap:")]
        except Exception:pass
    if not urls:urls=[origin+"/sitemap.xml"]
    found=[];seen=set();errors=[];parsed_count=0
    pattern=re.compile(config["sitemap_path_regex"],re.I)
    while urls and requests_left and time.monotonic()<deadline:
        url=urls.pop(0)
        if url in seen or not same_host(url,base):continue
        seen.add(url);requests_left-=1
        try:
            kind,rows=parse_sitemap(get(url),base,path_regex=pattern,limit=20,allow_undated=bool(config.get("sitemap_allow_undated")))
            parsed_count+=1
            if kind=="sitemapindex":urls=[r["link"] for r in rows]+urls
            else:found.extend(rows)
        except Exception as exc:errors.append(type(exc).__name__)
    config["_sitemap_probe"]={"requests":len(seen),"parsed":parsed_count,"candidate_urls":len({r["link"] for r in found}),"deferred_maps":len(urls)}
    return list({r["link"]:r for r in found}.values())[:10],errors
