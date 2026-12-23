"""Bounded fallback for missing central documents. Only file headers are evidence."""
import re,time
from urllib.parse import urlsplit
from .collectors import BeautifulSoup,make_session,parse_feed
from .deep_document_discovery import discover_candidates,safe_public_url,inspect_candidates
from .document_header import canonical_number

FEED="https://www.vietnamplus.vn/rss/xahoi/giaoduc-316.rss"
PAPERS={"vietnamplus.vn":("media.vietnamplus.vn",),"daibieunhandan.vn":("dbnd.1cdn.vn",),
        "baochinhphu.vn":("cdnchinhphu.vn",),"xaydungchinhsach.chinhphu.vn":("cdnchinhphu.vn",)}
FILES=tuple(sorted({d for hosts in PAPERS.values() for d in hosts}))
TOPIC=re.compile(r"đầu cấp|tuyển sinh|lớp (?:1|6|10)\b|thông tư|quy chế|trường chuyên|bộ giáo dục|bộ gd",re.I)

def feed_articles(content):
    links=[]
    for item in parse_feed(content,50):
        url=safe_public_url(item["link"],FEED,["vietnamplus.vn"])
        if url and urlsplit(url).hostname in ("www.vietnamplus.vn","vietnamplus.vn") and TOPIC.search(item["title"]):
            links.append(url)
    return list(dict.fromkeys(links))

def read(session,url):
    with session.get(url,timeout=(4,7),allow_redirects=False,stream=True) as r:
        if r.status_code!=200:raise ValueError("HTTP "+str(r.status_code))
        buf=bytearray()
        for chunk in r.iter_content(65536):
            buf.extend(chunk)
            if len(buf)>4000000:raise ValueError("too large")
        return bytes(buf)

def search(refs,deadline,seen=None):
    refs={canonical_number(n) for n in refs if n}
    if not refs:return [],[]
    articles=[]; candidates={}; errors=[]
    def add(url,article=""):
        url=safe_public_url(url,article or FEED,FILES)
        if not url:return
        p=urlsplit(url)
        if p.scheme!="https" or p.query or not p.path.lower().endswith(".pdf"):return
        if seen and seen.contains("",url):return
        candidates.setdefault(url,{"url":url,"label":"","number":"","article_url":article})
    with make_session() as session:
        if any(n.endswith("/TT-BGDĐT") for n in refs):
            try:articles=feed_articles(read(session,FEED))
            except Exception as exc:errors.append("feed-"+type(exc).__name__)
        if time.monotonic()<deadline:
            try:
                from ddgs import DDGS
                query=" OR ".join('"'+n+'"' for n in sorted(refs)[:3])
                for hit in DDGS(timeout=5).text(query+" filetype:pdf",region="vn-vi",max_results=6,backend="auto") or []:
                    link=hit.get("href") or hit.get("url") or ""
                    if not link.startswith("https://"):continue
                    if urlsplit(link).path.lower().endswith(".pdf"):add(link)
                    elif urlsplit(link).hostname.removeprefix("www.") in PAPERS:articles.append(link)
            except Exception as exc:errors.append("search-"+type(exc).__name__)
        for url in list(dict.fromkeys(articles))[:5]:
            if time.monotonic()>=deadline:break
            try:
                host=urlsplit(url).hostname.removeprefix("www.")
                if host not in PAPERS or not safe_public_url(url,FEED,[host]):continue
                soup=BeautifulSoup(read(session,url),"html.parser")
                for item in discover_candidates(soup,url,PAPERS[host],limit=12,entire_page=True,literal_files=True):
                    if not item.get("conflict") and not item.get("draft_candidate"):add(item["url"],url)
            except Exception as exc:errors.append("article-"+type(exc).__name__)
        rows,pending,_=inspect_candidates(session,list(candidates.values()),"",FILES,{"enable_header_ocr":True},lambda:time.monotonic()>=deadline,max_checks=3)
    # Never infer number/date from a snippet, article or query.
    verified=[r for r in rows if r.get("header_evidence") and canonical_number(r["doc_number"]) in refs]
    for row in rows:
        if row not in verified and row.get("header_evidence"):
            pending.append({"url":row["link"],"article_url":row.get("discovery_article_url",""),
                            "doc_number":row.get("doc_number",""),"title":row.get("title","")})
    print("[PRESS-SEARCH]",len(articles),"articles",len(candidates),"files",[(r["doc_number"],r["issue_date"]) for r in verified],"pending",len(pending),"errors",errors)
    return verified,pending
