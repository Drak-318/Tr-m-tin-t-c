import time
import re
import xml.etree.ElementTree as ET
from urllib.parse import urljoin, quote_plus
from urllib.parse import urlsplit, parse_qs

import requests
from bs4 import BeautifulSoup
from requests.adapters import HTTPAdapter
from urllib3.exceptions import InvalidHeader, MaxRetryError, ResponseError, NewConnectionError
from urllib3.util.retry import Retry

from .normalizer import (clean_title, canonicalize_url, extract_doc_info,
    document_type_from_number, issuer_from_document_number, normalize_document_number, reconcile_listing_number, danang_number_only_title)
from .deduplication import danang_detail_key
from .fallback_policy import should_try_browser_fallback
from .source_strategy import needs_quality_recovery, document_candidate
from .document_header import fetch_document_header, canonical_number
from .attachments import (FILE_SUFFIXES, IMAGE_SUFFIXES, attachment_candidates,
                          verify_document_attachment, allowed_host)

HEADERS = {"User-Agent":"Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/124.0.0.0 Safari/537.36",
           "Accept":"text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
           "Accept-Language":"vi-VN,vi;q=0.9,en-US;q=0.8"}

class SourceFetchError(RuntimeError):
    def __init__(self, kind, message, http_status=None, url=None):
        super().__init__(message)
        self.kind=kind
        self.http_status=http_status
        self.url=url

class ScanRetry(Retry):
    """Leave long server-requested cooldowns to the source retry queue."""
    def increment(self, method=None, url=None, response=None, error=None, _pool=None, _stacktrace=None):
        # A hard routing failure is not a transient timeout. Retrying the
        # same socket twice in this scan wastes scarce collection time;
        # surface the true CONNECTION failure for the persistent retry queue.
        if isinstance(error,NewConnectionError) and re.search(
                r"\[Errno (?:101|113)\]\s+(?:Network is unreachable|No route to host)",str(error),re.I):
            raise MaxRetryError(_pool,url,error)
        if response is not None:
            try:
                delay = self.get_retry_after(response)
            except InvalidHeader:
                delay = None
            if delay is not None and delay > 15:
                # With raise_on_status disabled, urllib3 returns the original
                # response so the normal source error and retry paths can act.
                raise MaxRetryError(_pool, url, ResponseError("long source Retry-After"))
        return super().increment(method, url, response, error, _pool, _stacktrace)


class ExactConnectProbeAdapter(HTTPAdapter):
    """Per-source session: one connect attempt on the exact prepared URL only."""
    def __init__(self, probe_url, **kwargs):
        super().__init__(**kwargs)
        self.probe_url=requests.Request("GET",probe_url).prepare().url
        # Independent pool avoids mutating the ordinary adapter's retry policy.
        # Preserve the retry type, total, backoff, read/status and Retry-After.
        self.probe_adapter=HTTPAdapter(max_retries=self.max_retries.new(connect=0),
                                       pool_connections=1,pool_maxsize=1)

    def send(self, request, **kwargs):
        if request.method=="GET" and request.url==self.probe_url:
            return self.probe_adapter.send(request,**kwargs)
        return super().send(request,**kwargs)

    def close(self):
        self.probe_adapter.close()
        super().close()


def make_session(probe_url=""):
    session=requests.Session()
    retry=ScanRetry(total=2,connect=2,read=2,status=2,backoff_factor=0.6,
                status_forcelist=(429,500,502,503,504),
                allowed_methods=frozenset(["GET"]),respect_retry_after_header=True,raise_on_status=False)
    adapter=(ExactConnectProbeAdapter(probe_url,max_retries=retry,pool_connections=10,pool_maxsize=10)
             if probe_url else HTTPAdapter(max_retries=retry,pool_connections=10,pool_maxsize=10))
    session.mount("http://",adapter); session.mount("https://",adapter); session.headers.update(HEADERS)
    return session

def local_name(tag): return tag.rsplit("}",1)[-1].lower()

def parse_feed(content,max_items=200):
    try:
        root=ET.fromstring(content)
    except ET.ParseError as exc:
        # A malformed but recognizable feed can still expose useful leads.
        # Parse the already-fetched bytes only; never fetch URLs from the parser.
        try:
            import feedparser
            raw=content.encode("utf-8") if isinstance(content,str) else content
            if not isinstance(raw,bytes) or len(raw)>5_000_000:
                raise ValueError("feed size")
            feed=feedparser.parse(raw)
            version=str(feed.get("version",""))
            recovered=[]
            if version.startswith(("rss","atom")):
                for entry in feed.get("entries",[])[:max_items]:
                    title=clean_title(entry.get("title",""))
                    link=entry.get("link","")
                    if title and urlsplit(link).scheme in {"http","https"}:
                        recovered.append({"title":title,"link":canonicalize_url(link),
                                          "published_date":entry.get("published") or None})
            if recovered:
                return recovered
        except Exception:
            pass
        raise SourceFetchError("PARSER",f"RSS/Atom không đúng định dạng XML: {exc}") from exc
    if local_name(root.tag) not in {"rss", "feed", "rdf"}:
        raise SourceFetchError("PARSER", "XML không phải RSS/Atom/RDF feed")
    results=[]
    publication_tags={"pubdate","published","date","created"}
    issue_tags={"issued"}
    update_tags={"updated"}
    for node in root.iter():
        if local_name(node.tag) not in {"item","entry"}: continue
        title=link=published=issued=updated=publisher_url=""
        for child in list(node):
            tag=local_name(child.tag)
            value="".join(child.itertext()).strip()
            if tag=="title" and not title: title=value
            elif tag=="link" and not link: link=(child.attrib.get("href") or child.text or "").strip()
            elif tag in issue_tags and not issued: issued=value
            elif tag in publication_tags and not published: published=value
            elif tag in update_tags and not updated: updated=value
            elif tag=="source" and not publisher_url: publisher_url=child.attrib.get("url","")
        if title and link:
            item={"title":clean_title(title),"link":canonicalize_url(link),
                  "published_date":published or None}
            if issued: item["issue_date"]=issued
            if updated: item["source_updated_date"]=updated
            if publisher_url: item["rss_publisher_url"]=publisher_url
            results.append(item)
        if len(results)>=max_items: break
    return results

def discover_feed_url(soup,page_url):
    for node in soup.find_all("link",href=True):
        rel=" ".join(node.get("rel",[])).lower(); mime=(node.get("type") or "").lower()
        if "alternate" in rel and any(x in mime for x in ("rss","atom","xml")): return urljoin(page_url,node["href"])
    return None

def _date_from_container(container,soup):
    for node in [container]+container.find_all(["time","meta"],limit=12):
        value=node.get("datetime") or node.get("content") or node.get("data-date") or node.get_text(" ",strip=True)
        if value and any(c.isdigit() for c in value):
            from .normalizer import parse_date
            parsed=parse_date(value)
            if parsed: return parsed.strftime("%Y-%m-%d")
    return None

def catalog_document_number(title, link, config):
    """Trust only direct document URLs with evidence of their own identifier."""
    kind=config.get("public_document_catalog")
    path=urlsplit(link).path
    host=(urlsplit(link).hostname or "").lower()
    if kind=="luatvietnam":
        valid=allowed_host(link,["luatvietnam.vn"]) and bool(re.search(r"-d[12]\.html$",path,re.I))
        if not valid and path.endswith("-d6.html"):
            from .normalizer import tax_dispatch_catalogue_issuer
            title_type, own=extract_doc_info(title)
            own=normalize_document_number(own)
            valid=bool(tax_dispatch_catalogue_issuer(title,own,title_type,{"doc_number":own,"link":link}))
    elif kind=="tvpl":
        valid=allowed_host(link,["thuvienphapluat.vn"]) and bool(re.match(r"^/van-ban/[^/]+/[^/]+\.aspx$",path,re.I))
    else:
        return ""
    if not valid:
        return ""
    from .normalizer import is_draft_title
    if is_draft_title(title):
        return ""
    title=clean_title(title)
    title_type, number=extract_doc_info(title)
    number=normalize_document_number(number)
    if not title_type or not number:
        return ""
    if re.match(r"^\s*"+re.escape(title_type)+r"\s+(?:số\s*)?"+re.escape(number)+r"(?![\w/-])",title,re.I):
        return number
    # Legal catalogues also place a law's own identifier after its name:
    # "Luật Luật sư 2026, số 30/2026/QH16". Accept only an explicit,
    # terminal number with a compatible series and no competing references.
    # A bare cited number in an amendment title is not own-number evidence.
    if title_type in {"Luật","Nghị quyết"} and re.fullmatch(r"\d+/20\d{2}/QH\d+",number):
        tail=re.search(r"\bsố\s*[:：]?\s*"+re.escape(number)+r"\s*[.)]?\s*$",title,re.I)
        references=re.findall(r"\d{1,7}(?:/\d{4})?/[A-ZĐ][A-ZĐ0-9-]*(?:/[A-ZĐ0-9-]+)?",title,re.I)
        if tail and len(references)==1:
            prefix=title[:tail.start()].rstrip()
            if prefix.endswith(",") or not re.search(r"\b(?:sửa đổi|bổ sung|thi hành|thực hiện|hướng dẫn|theo)\b",prefix,re.I):
                return number
    return ""


def _safe_listing_link(page_url,href):
    try:
        target=urljoin(page_url,href)
        parsed=urlsplit(target)
        if parsed.scheme not in {"http","https"} or not parsed.hostname or parsed.username or parsed.password:
            return ""
        return canonicalize_url(target)
    except (TypeError,ValueError):
        return ""


def _gazette_agency(raw, number, page_url):
    """Qualify only an explicitly labelled provincial body on its own Gazette."""
    agency=clean_title(raw)
    if (urlsplit(page_url).hostname or "").lower()!="congbao.nghean.gov.vn":
        return agency
    generic={"ủy ban nhân dân tỉnh":"UBND","ubnd tỉnh":"UBND",
             "hội đồng nhân dân tỉnh":"HĐND","hđnd tỉnh":"HĐND"}
    body=generic.get(agency.casefold())
    if body:
        return f"{body} tỉnh Nghệ An" if str(number or "").upper().endswith("-"+body) else ""
    return agency



def danang_listing_row(row,page_url):
    """Read the two same-ID links, subject, issue date and type from the real SSR table."""
    if urlsplit(page_url).hostname!="danang.gov.vn":
        return {}
    cells=row.find_all("td",recursive=False)
    if len(cells)!=5:
        return {}
    links=[cells[i].find("a",href=True) for i in (1,2)]
    if not all(links):
        return {}
    urls=[_safe_listing_link(page_url,a["href"]) for a in links]
    key=danang_detail_key(urls[0])
    if not key or danang_detail_key(urls[1])!=key:
        return {}
    number=normalize_document_number(links[0].get_text(" ",strip=True))
    title=clean_title(links[1].get_text(" ",strip=True))
    kind=clean_title(cells[4].get_text(" ",strip=True))
    raw=clean_title(cells[3].get_text(" ",strip=True))
    from .normalizer import parse_date
    day=parse_date(raw) if re.fullmatch(r"\d{1,2}/\d{1,2}/20\d{2}",raw) else None
    if not number or not day or not kind or len(title)<12 or danang_number_only_title(title,number,urls[0]):
        return {}
    inferred=document_type_from_number(number)
    if inferred and inferred!=kind:
        return {}
    return {"title":f"{kind} {number} {title}","link":urls[0],"doc_number":number,"doc_type":kind,
            "issue_date":day.strftime("%Y-%m-%d"),"published_date":None,
            "structured_number_evidence":True,"structured_issue_date_evidence":True}

def mst_catalogue_row(row, page_url):
    """Read the ministry's own table cells; the anchor is only a view-more label."""
    from .normalizer import parse_date
    page=urlsplit(page_url)
    if page.hostname!="mst.gov.vn" or not re.fullmatch(r"/van-ban-phap-luat(?:/\d+)?\.htm",page.path):
        return {}
    def cell(selector):
        values=row.select(selector)
        return clean_title(values[0].get_text(" ",strip=True)) if len(values)==1 else ""
    number=normalize_document_number(cell("td.sh"))
    kind=cell("td.ht")
    subject=cell("td.nd > p")
    agency=cell("td.cq")
    date=cell("td.nbh")
    day=parse_date(date) if re.fullmatch(r"\d{1,2}/\d{1,2}/20\d{2}",date) else None
    links=row.select("td.nd > a.view-more[href]")
    if (len(links)!=1 or not number or document_type_from_number(number)!=kind
            or not day or len(subject)<12 or not agency):
        return {}
    anchor=links[0]
    label=clean_title(anchor.get("aria-label",""))
    if label!=f"Xem chi tiết văn bản {number}":
        return {}
    target=_safe_listing_link(page_url,anchor["href"])
    url=urlsplit(target or "")
    if (url.hostname!="mst.gov.vn" or url.query or url.fragment
            or not re.fullmatch(r"/van-ban-phap-luat/\d+\.htm",url.path)):
        return {}
    # A cited serial inside the subject is not the row's own serial.
    # Keep the authoritative prefix, removing only a redundant form label.
    subject=re.sub(r"^"+re.escape(kind)+r"\s+(?!số\s+\d)","",subject,flags=re.I)
    return {"title":f"{kind} {number} {subject}","link":target,"doc_number":number,
            "doc_type":kind,"agency":agency,"issue_date":day.date().isoformat(),
            "published_date":None,"structured_number_evidence":True,
            "structured_issue_date_evidence":True,"structured_agency_evidence":True}


def parse_html_items(html,page_url,config):
    if config.get("parser") in {"bhxh_catalog","vbpl_legacy"}:
        from .official_catalogs import parse_official_catalog
        return parse_official_catalog(html,page_url,config["parser"])
    if config.get("parser")=="vbpl_central":
        from .vbpl_central import parse_vbpl_central
        return parse_vbpl_central(html,page_url)
    if config.get("parser")=="hcm_gazette":
        from .hcm_gazette import catalogue_rows
        soup=BeautifulSoup(html,"html.parser")
        rows=catalogue_rows(soup,page_url,config)
        if rows is None:
            raise SourceFetchError("PARSER","Công báo TP.HCM: cấu trúc danh mục chưa xác minh.",url=page_url)
        return rows,soup
    if config.get("parser")=="ninhbinh_hdnd":
        from .ninhbinh_hdnd import parse_ninhbinh_hdnd
        return parse_ninhbinh_hdnd(html,page_url)
    if config.get("parser")=="dien_bien":
        from .dien_bien import parse_dien_bien_table
        return parse_dien_bien_table(html,page_url,config)
    soup=BeautifulSoup(html,"html.parser"); results=[]
    from .school_law import regional_listing
    if regional_listing(page_url):
        from .school_law import catalogue_rows
        regional_rows = catalogue_rows(soup,page_url)
        if regional_rows:
            return regional_rows,soup
    if config.get("parser")=="party_fulltext":
        from .party_fulltext import listing_rows
        rows=listing_rows(soup,page_url)
        if rows is None:
            raise SourceFetchError("PARSER","Cổng Đảng: cấu trúc danh mục toàn văn chưa xác minh.",url=page_url)
        return rows,soup
    from .source_urls import bvhttdl_listing_query
    if bvhttdl_listing_query(page_url) is not None:
        from .bvhttdl import catalogue_rows
        scoped=catalogue_rows(soup,page_url)
        if scoped is None:
            raise SourceFetchError("PARSER","Bộ VHTTDL: cấu trúc danh mục chưa xác minh.",url=page_url)
        return scoped,soup
    from .source_urls import school_law_listing_page
    if school_law_listing_page(page_url) is not None:
        from .school_law import catalogue_rows, human_verification_page
        scoped=catalogue_rows(soup,page_url)
        if scoped is None:
            if human_verification_page(soup,page_url):
                config["_school_law_human_verification"]=True
                raise SourceFetchError("ACCESS_RESTRICTED","Phòng Kiểm tra - Pháp chế TP.HCM: website yêu cầu xác minh người dùng; không truy cập tiếp.",url=page_url)
            raise SourceFetchError("PARSER","Phòng Kiểm tra - Pháp chế TP.HCM: cấu trúc danh mục chưa xác minh.",url=page_url)
        return scoped,soup
    from .source_urls import MEDINET_CATALOGUES
    if page_url in MEDINET_CATALOGUES and not config.get("scan_body_files"):
        from .medinet import medinet_catalogue_rows
        scoped=medinet_catalogue_rows(soup,page_url)
        if scoped is not None:
            return scoped,soup
    if config.get("scan_body_files"):
        from .deep_document_discovery import is_article, safe_public_url
        articles={}
        for anchor in soup.find_all("a",href=True):
            link=safe_public_url(anchor["href"],page_url,config["allowed_final_domains"])
            title=clean_title(anchor.get_text(" ",strip=True) or anchor.get("title") or "")
            if link and is_article(link) and title:
                articles.setdefault(link,{"title":title,"link":link,"published_date":None})
        return sorted(articles.values(),key=lambda x:not bool(re.search(r"giáo dục|tuyển sinh|thi vào|chính sách|quy định|đề xuất|thông tư|nghị định|công văn",x["title"],re.I)))
    if config.get("provincial_mirror_discovery"):
        from .provincial_mirrors import listing_candidates, provincial_host
        from .deep_document_discovery import is_article
        details=config.setdefault("_mirror_detail_items",{})
        for anchor in soup.find_all("a",href=True):
            target=_safe_listing_link(page_url,anchor["href"])
            if not target or provincial_host(target)!=provincial_host(page_url) or not is_article(target):
                continue
            tr=anchor.find_parent("tr")
            title=clean_title(anchor.get_text(" ",strip=True) or anchor.get("title"))
            if len(title)<18 and tr:
                title=clean_title(tr.get_text(" ",strip=True))[:300]
            if title and len(details)<80:
                details.setdefault(target,{"title":title,"link":target,"published_date":None})
        # The download cell often has no visible title. Capture its public URL
        # independently of the ordinary title/number parser and pagination.
        entries=config.setdefault("_mirror_listing_candidates",{})
        for lead in listing_candidates(soup,page_url):
            if len(entries)>=max(24,min(96,int(config.get("mirror_listing_limit",48)))) and lead["url"] not in entries:
                break
            old=entries.get(lead["url"])
            if not old or (not old.get("number") and lead.get("number")):
                entries[lead["url"]]=lead
    item_selector=config.get("item_selector"); title_selector=config.get("title_selector"); link_selector=config.get("link_selector")
    if item_selector:
        containers=soup.select(item_selector)
        for container in containers:
            title_node=container.select_one(title_selector) if title_selector else container
            link_node=container.select_one(link_selector) if link_selector else (title_node if getattr(title_node,"name",None)=="a" else container.find("a",href=True))
            if title_node is None or link_node is None: continue
            title=clean_title(title_node.get_text(" ",strip=True)); href=link_node.get("href","")
            if not title or not href:
                continue
            item={"title":title,"link":_safe_listing_link(page_url,href),
                  "published_date":_date_from_container(container,soup)}
            if not item["link"]:continue
            number_selector=config.get("document_number_selector")
            issue_date_selector=config.get("issue_date_selector")
            document_type_selector=config.get("document_type_selector")
            number_node=container.select_one(number_selector) if number_selector else None
            date_node=container.select_one(issue_date_selector) if issue_date_selector else None
            type_node=container.select_one(document_type_selector) if document_type_selector else None
            if number_node:
                number=reconcile_listing_number(title,number_node.get_text(" ",strip=True))
                if number:
                    item["doc_number"]=number
                    item["structured_number_evidence"]=True
                    # Determine the instrument code before the issuing-agency
                    # suffix (e.g. 1488/KH-SYT vs 9901/SYT-TCCB).
                    parts=number.upper().split("/")
                    tail=parts[-1]
                    if tail=="TW" and len(parts)>1:
                        code=parts[-2].split("-")[-1]
                    else:
                        if tail.isdigit() and len(parts)>1:
                            tail=parts[-2]
                        code=tail.split("-")[0]
                    type_by_code={"KL":"Kết luận","NQ":"Nghị quyết","KH":"Kế hoạch","HD":"Hướng dẫn",
                                  "CT":"Chỉ thị","QD":"Quyết định","QĐ":"Quyết định","CV":"Công văn",
                                  "TB":"Thông báo","QC":"Quy chế","BC":"Báo cáo",
                                  "NĐ":"Nghị định","ND":"Nghị định","TT":"Thông tư",
                                  "VBHN":"Văn bản hợp nhất"}
                    inferred_type=document_type_from_number(number)
                    if inferred_type:
                        item["doc_type"]=inferred_type
                    elif code in type_by_code:
                        item["doc_type"]=type_by_code[code]
                    elif len(number.split("/"))>1 and code in {
                        "SYT","SXD","STC","SNV","STP","SNNMT","SNGV","SGD","SGDĐT",
                        "UBND","VPUBND","HĐND","HDND","VPCP","BTC","BTP","BXD","BYT"
                    }:
                        item["doc_type"]="Công văn"
            if type_node:
                explicit_type=clean_title(type_node.get_text(" ",strip=True))
                if explicit_type:
                    item["doc_type"]=explicit_type
            if date_node:
                issue_date=clean_title(date_node.get_text(" ",strip=True))
                if issue_date:
                    # Preserve issuance date separately from source publication metadata.
                    item["issue_date"]=issue_date
                    item["structured_issue_date_evidence"]=True
                    item["published_date"]=None
            agency_selector=config.get("document_agency_selector")
            agency_node=container.select_one(agency_selector) if agency_selector else None
            if agency_node and item.get("structured_number_evidence"):
                agency=_gazette_agency(agency_node.get_text(" ",strip=True),item["doc_number"],page_url)
                if agency:
                    item["agency"]=agency
                    item["structured_agency_evidence"]=True
            # The origin of the own structured fields matters when a
            # different portal embeds this exact Government detail link.
            from .normalizer import government_resolution_detail_key, government_issued_series
            listing=urlsplit(page_url)
            if (item.get("structured_number_evidence") and item.get("structured_issue_date_evidence")
                    and government_issued_series(item.get("doc_number",""))
                    and government_resolution_detail_key(item["link"])
                    and listing.scheme=="https" and listing.netloc in {"chinhphu.vn","vanban.chinhphu.vn"}
                    and listing.path in {"/","/he-thong-van-ban"}):
                item["government_catalogue_origin"]=True
            if config.get("public_document_catalog")=="nghean_gazette":
                target=urlsplit(item["link"])
                if (target.hostname!="congbao.nghean.gov.vn" or
                        not re.fullmatch(r"/[0-9]+-[0-9]{4}-[a-z]+-(?:ubnd|hdnd)-[0-9]+\.html",target.path,re.I) or
                        not item.get("structured_number_evidence") or not item.get("structured_agency_evidence")):
                    continue
            if config.get("public_document_catalog")=="lamdong_gazette":
                target=urlsplit(item["link"])
                q=parse_qs(target.query,keep_blank_values=True)
                own=item.get("doc_number","")
                if (urlsplit(page_url).hostname!="congbao.lamdong.gov.vn" or target.hostname!="congbao.lamdong.gov.vn"
                        or target.path!="/" or set(q)!={"pageid","p_Gazette"} or q["pageid"]!=["56212"]
                        or len(q["p_Gazette"])!=1 or not q["p_Gazette"][0].isdigit()
                        or not re.fullmatch(r"\d+(?:/20\d{2})?/(?:NQ-HĐND|QĐ-UBND|QĐ-CTUBND|KH-UBND)",own)
                        or not re.match(r"^(?:Nghị quyết|Quyết định|Kế hoạch)\s+(?:số\s*)?"+re.escape(own)+r"(?![\w/])",title,re.I)):
                    continue
            if config.get("require_document_attachment") and item.get("doc_number"):
                domains=config.get("attachment_allowed_domains") or config.get("pdf_allowed_domains") or [urlsplit(page_url).hostname]
                item["attachment_candidates"]=attachment_candidates(container,page_url,domains,item["doc_number"])
                if config.get("public_document_catalog")=="lamdong_gazette":
                    item["attachment_candidates"]=[c for c in item["attachment_candidates"]
                        if urlsplit(c["url"]).hostname=="storage-vnportal.vnpt.vn"
                        and urlsplit(c["url"]).path.startswith("/gov-ldg/")]
            results.append(item)
        return results,soup
    danang_rows={}
    if urlsplit(page_url).hostname=="danang.gov.vn":
        for row in soup.select('tr[data-testid="van-ban-bang-dong"]'):
            item=danang_listing_row(row,page_url)
            if item:
                danang_rows[id(row)]=item
                results.append(item)
    mst_rows={}
    if urlsplit(page_url).hostname=="mst.gov.vn":
        for row in soup.select("tr.row"):
            item=mst_catalogue_row(row,page_url)
            if item:
                mst_rows[id(row)]=item
                results.append(item)
    for anchor in soup.find_all("a",href=True):
        if id(anchor.find_parent("tr")) in danang_rows or id(anchor.find_parent("tr")) in mst_rows:
            continue
        title=clean_title(anchor.get("aria-label") or anchor.get("title") or anchor.get_text(" ",strip=True))
        href=anchor.get("href","").strip()
        # Some official document tables expose only a "Download" link or a
        # generic filename. Keep a bounded PDF lead even with no visible number.
        # No such lead can pass strict verification without its own header.
        if config.get("discover_direct_pdf_links") and config.get("require_document_attachment") and config.get("strict_attachment_identity"):
            direct=_safe_listing_link(page_url,href) if href else ""
            domains=config.get("attachment_allowed_domains") or [urlsplit(page_url).hostname]
            path=urlsplit(direct).path.lower()
            if direct and allowed_host(direct,domains) and re.search(r"\.pdf(?:/|$)",path):
                results.append({"title":title or "Tệp văn bản PDF","link":direct,
                    "published_date":None,"source_url":direct,"_direct_attachment_lead":True,
                    "attachment_candidates":[{"url":direct,"label":title,"number":"","scan":False,"score":10}]})
                continue
        # Some catalogues use only the document number as the clickable label.
        # Keep the URL as a discovery candidate even before the full subject/type is known.
        anchor_number=normalize_document_number(title)
        if (len(title)>=18 or anchor_number) and href and not href.startswith(("javascript:","mailto:","#")):
            # On many government portals the clickable title, document number,
            # and date are separate cells in one table row. Read the nearest
            # semantic row/card so the document is not discarded just because
            # its number is outside the anchor text.
            container=anchor.find_parent(["tr","li","article"]) or anchor.parent or anchor
            # A broad wrapper (body, navigation list, grid, article body) can
            # contain unrelated document numbers and dates. Only a real table
            # row or a local wrapper with one distinct URL may supply context.
            if container.name!="tr":
                context_links={_safe_listing_link(page_url,node.get("href",""))
                               for node in container.find_all("a",href=True)}
                context_links.discard("")
                if container.name in {"body","html","[document]","nav","header","footer","aside"} or len(context_links)>1:
                    container=anchor
            context_text=clean_title(container.get_text(" ",strip=True)) if getattr(container,"get_text",None) else title
            item={"title":title,"link":_safe_listing_link(page_url,href),
                  "published_date":_date_from_container(container,soup)}
            if not item["link"]:continue
            # Exact observed catalogue routes can annotate a strong direct
            # document anchor without discarding their other generic leads.
            # The strict primary catalogue still rejects non-document anchors.
            catalog_kind=config.get("public_document_catalog") or config.get("annotate_direct_document_catalog")
            if catalog_kind:
                catalog_config={**config,"public_document_catalog":catalog_kind}
                own=catalog_document_number(title,item["link"],catalog_config)
                if not own and config.get("public_document_catalog"):
                    continue
                if own:
                    item["doc_number"]=own
                    item["doc_type"]=document_type_from_number(own) or extract_doc_info(title)[0]
                    item["catalog_number_evidence"]=True
                    # Only labelled issue dates, never update/effective dates.
                    from .normalizer import parse_date
                    issued=None
                    # Walk only the nearby card, never a list containing another document.
                    for parent in [anchor, *list(anchor.parents)[:5]]:
                        if parent.name in {"body","html","[document]"}:
                            break
                        text=clean_title(parent.get_text(" ",strip=True))
                        if len(text)>2500:
                            break
                        distinct={_safe_listing_link(page_url,a.get("href","")) for a in parent.find_all("a",href=True) if catalog_document_number(clean_title(a.get_text(" ",strip=True)),_safe_listing_link(page_url,a.get("href","")),catalog_config)}
                        if distinct - {item["link"]}:
                            break
                        matches=re.findall(r"(?:ngày\s*ban\s*hành|ban\s*hành)\s*[:：]?\s*(\d{1,2}[/-]\d{1,2}[/-]\d{4})",text,re.I)
                        if len(set(matches))==1:
                            issued=parse_date(matches[0])
                            if issued:
                                break
                    if issued:
                        item["issue_date"]=issued.strftime("%Y-%m-%d")
                    item["published_date"]=None
                    results.append(item)
                    continue
            if context_text and len(context_text)<=700:
                context_type,context_number=extract_doc_info(context_text)
                if context_type and context_number and context_number!="Đang cập nhật":
                    item["doc_type"]=context_type
                    item["doc_number"]=context_number
            if anchor_number:
                # A number at the start of the actual clickable label is stronger
                # than a different number merely cited elsewhere in the row.
                if item.get("doc_number")!=anchor_number:
                    item.pop("doc_type",None)
                item["doc_number"]=anchor_number
                kind=document_type_from_number(anchor_number)
                if kind and not item.get("doc_type"):
                    item["doc_type"]=kind
            results.append(item)
    if config.get("discover_direct_pdf_links"):
        results.sort(key=lambda item:not item.get("_direct_attachment_lead"))
    return results,soup

# A genuine detail attribute is an isolated label/value, not a phrase in prose.
_DETAIL_DATE = r"(?:\d{1,2}[/-]\d{1,2}[/-]\d{4}|\d{4}-\d{2}-\d{2}|(?:ngày\s+)?\d{1,2}\s+tháng\s+\d{1,2}\s+năm\s+\d{4})"
_ISSUE_LABEL = r"ngày\s*(?:ban\s*hành|ký\s*ban\s*hành|ký)"
_POST_LABEL = r"(?:ngày\s*đăng|đăng\s*ngày)"
_NUMBER_LABEL = r"(?:số\s*,?\s*(?:ký\s*)?hiệu|số\s*/\s*ký\s*hiệu|số\s*(?:văn\s*bản|ký\s*hiệu))"
_AGENCY_LABEL = r"(?:cơ\s*quan\s*ban\s*hành|cơ\s*quan\s*phát\s*hành)"


def _detail_pairs(soup):
    pairs=[]
    for row in soup.find_all("tr"):
        cells=row.find_all(["th","td"],recursive=False)
        pairs.extend((a.get_text(" ",strip=True),b.get_text(" ",strip=True)) for a,b in zip(cells,cells[1:]))
    for dt in soup.find_all("dt"):
        dd=dt.find_next_sibling()
        if dd and dd.name=="dd":
            pairs.append((dt.get_text(" ",strip=True),dd.get_text(" ",strip=True)))
    for label in soup.find_all(["label","strong","b","span"]):
        sibling=label.find_next_sibling()
        if sibling and sibling.name in {"span","div","p","strong","b","time"}:
            pairs.append((label.get_text(" ",strip=True),sibling.get_text(" ",strip=True)))
    return pairs


def _field_values(soup,label_pattern):
    values=[]
    for label,raw in _detail_pairs(soup):
        label=clean_title(label)
        if re.fullmatch(label_pattern+r"\s*[:：]?",label,re.I) or re.match("^"+label_pattern+r"\s*[:：]",label,re.I):
            if raw: values.append(clean_title(raw))
    # Standalone field blocks, including labels whose value shares one HTML node.
    for node in soup.find_all(["p","div","li","span","td","dd","time"]):
        raw=clean_title(node.get_text(" ",strip=True))
        if len(raw)>180:continue
        match=re.fullmatch(label_pattern+r"(?:\s*[:：]\s*|\s+)(.+)",raw,re.I)
        if match:values.append(match[1])
    return list(dict.fromkeys(values))


def party_document_route(page_url):
    try:
        p=urlsplit(page_url)
        return bool(p.scheme=="https" and p.hostname in {"dangcongsan.vn","tulieuvankien.dangcongsan.vn"}
                    and not p.username and not p.password and p.port in (None,443)
                    and re.fullmatch(r"/(?:he-thong-van-ban/)?van-ban-cua-dang/[^/]+\.html",p.path))
    except ValueError:
        return False


def party_detail_metadata(soup,page_url):
    """Read only the official Party portal's labelled document detail block.

    The article headline may omit the own number while the document heading
    and adjacent labelled fields contain it. Do not take a cited number from
    prose or infer identity from the slug alone.
    """
    from .normalizer import parse_date
    if not party_document_route(page_url):
        return {}
    blocks=soup.select(".docummnent-detail-type2")
    if len(blocks)!=1:
        return {}
    block=blocks[0]
    headings=block.select(".title-doccumnent")
    if len(headings)!=1:
        return {}
    title=clean_title(headings[0].get_text(" ",strip=True))
    fields={}
    for row in block.select(".cont-document .layout-info"):
        label=row.select_one(".col-left")
        value=row.select_one(".flex-1")
        if not label or not value:
            continue
        key=clean_title(label.get_text(" ",strip=True)).rstrip(":").casefold()
        fields.setdefault(key,set()).add(clean_title(value.get_text(" ",strip=True)))
    def own(key):
        values=fields.get(key,set())
        return next(iter(values)) if len(values)==1 else ""
    number=normalize_document_number(own("số hiệu"))
    kind=own("loại văn bản")
    date=own("ngày ban hành")
    day=parse_date(date)
    agency=own("cơ quan bh")
    title_kind,title_number=extract_doc_info(title)
    central_party=(re.fullmatch(r"\d+-[A-ZĐ]+/TW",number)
                   and agency in {"Bộ Chính trị","Ban Bí thư","Ban Chấp hành Trung ương"})
    office_party=any(re.fullmatch(pattern,number) and agency==issuer for pattern,issuer in (
        (r"\d+-HD/BTGTW","Ban Tuyên giáo Trung ương"),
        (r"\d+-HD/BTCTW","Ban Tổ chức Trung ương"),
        (r"\d+-(?:QĐ|QD)/BTCTW","Ban Tổ chức Trung ương"),
        (r"\d+-(?:QĐ|QD)/VPTW","Văn phòng Trung ương Đảng"),
        (r"\d+-TB/CQTTBCĐ","Văn phòng Trung ương Đảng")))
    if (not (central_party or office_party) or not day or not kind
            or document_type_from_number(number)!=kind or title_kind!=kind or normalize_document_number(title_number)!=number):
        return {}
    # Heading must print the same own date, not the catalogue posting day.
    heading_kind=re.escape(kind)
    if kind=="Thông báo" and re.fullmatch(r"\d+-TB/CQTTBCĐ",number):
        heading_kind+=r"(?:\s+kết luận)?"
    heading_date=re.match(r"^\s*"+heading_kind+r"\s+(?:số\s*)?"+re.escape(number)
                          +r"\s*,?\s+ngày\s+(\d{1,2}/\d{1,2}/20\d{2})(?!\d)",title,re.I)
    if not heading_date or not parse_date(heading_date[1]) or parse_date(heading_date[1]).date()!=day.date():
        return {}
    return {"title":title,"doc_number":number,"doc_type":kind,"issue_date":day.date().isoformat(),"agency":agency,
            "structured_number_evidence":True,"structured_issue_date_evidence":True,"structured_agency_evidence":True,
            "date_source":"issue_date_detail","metadata_extracted_from":"detail_attributes"}


def extract_detail_identity(soup):
    """Only dedicated number/authority fields; ambiguous fields remain unverified."""
    numbers=set()
    for raw in _field_values(soup,_NUMBER_LABEL):
        number=normalize_document_number(raw)
        if number and re.fullmatch(r"\d[\w/Đ&-]+",re.sub(r"\s*([/&-])\s*",r"\1",raw),re.I):
            numbers.add(number)
    agencies={x for x in _field_values(soup,_AGENCY_LABEL) if 3<=len(x)<=150}
    return {"number":next(iter(numbers)) if len(numbers)==1 else "",
            "conflict":len(numbers)>1,
            "agency":next(iter(agencies)) if len(agencies)==1 else ""}


def government_number_only_subject(soup,page_url,final_url,expected,listing_issue_date=None):
    """Exact own labelled fields; never turn an unrelated linked page into proof."""
    from .normalizer import (government_resolution_detail_key, government_number_only_title, parse_date,
                             government_local_consolidated_number,government_local_collective_number,government_local_consolidated_issuer)
    expected=normalize_document_number(expected)
    key=government_resolution_detail_key(page_url)
    if not key or government_resolution_detail_key(final_url)!=key:
        return {}
    if not government_number_only_title(expected,expected,page_url):
        return {}
    meta=extract_detail_identity(soup)
    ev=extract_detail_date(str(soup))
    day=parse_date(ev.get("date"))
    listed=parse_date(listing_issue_date)
    kind=document_type_from_number(expected)
    agency=issuer_from_document_number(expected)
    labels={v.casefold() for v in _field_values(soup,_AGENCY_LABEL) if 3<=len(v)<=150}
    labelled=labels=={agency.casefold()}
    if government_local_consolidated_number(expected) or government_local_collective_number(expected):
        agency=government_local_consolidated_issuer(expected,meta.get("agency",""))
        labelled=bool(agency and len(labels)==1)
        # Keep the exact labelled spelling for existing ordinary catalogue rows.
        # Deduplication already normalizes full/short collective body labels.
        if agency and government_local_collective_number(expected):
            agency=meta["agency"]
    # Existing exact-number central TT/NĐ evidence determines its issuer
    # even if the Browser A/B detail omits the separate agency label.
    # An ambiguous or explicitly incompatible label never qualifies.
    implicit=not labels and bool(re.fullmatch(r"\d{1,7}/20\d{2}/(?:TT-[A-ZĐ0-9-]+|NĐ-CP)",expected))
    subjects=set(_field_values(soup,r"(?:trích\s*yếu(?:\s*nội\s*dung)?)"))
    if (meta.get("conflict") or meta.get("number")!=expected or not agency
            or not (labelled or implicit)
            or ev.get("basis")!="issue_date_detail" or ev.get("date_conflict") or not day
            or (listed and listed.date()!=day.date()) or not kind or len(subjects)!=1
            or (re.search(r"/20\d{2}/",expected) and day.year!=int(expected.split("/")[1]))):
        return {}
    subject=next(iter(subjects))
    if len(subject)<12 or government_number_only_title(subject,expected,page_url):
        return {}
    # The own number is already established by its labelled cell. Preserve
    # the entire trích yếu; classification needs the actual administrative action.
    return {"title":subject,"doc_number":expected,"doc_type":kind,"agency":agency,
            "issue_date":day.date().isoformat(),"date_source":"issue_date_detail",
            "structured_number_evidence":True,"structured_issue_date_evidence":True,
            **({"structured_agency_evidence":True,"government_catalogue_detail_evidence":True} if labelled else {})}


def danang_detail_subject(soup, page_url, expected):
    """Use separated own-number and subject fields, never a body citation or SEO title."""
    if not danang_detail_key(page_url) or not expected:
        return {}
    metadata=extract_detail_identity(soup)
    if metadata.get("conflict") or metadata.get("number")!=expected:
        return {}
    subjects=set(_field_values(soup,r"(?:trích\s*yếu(?:\s*nội\s*dung)?)"))
    if len(subjects)!=1:
        return {}
    subject=next(iter(subjects))
    kind=document_type_from_number(expected)
    if not kind or len(subject)<12 or danang_number_only_title(subject,expected,page_url):
        return {}
    result={"title":f"{kind} {expected} {subject}","doc_type":kind,"doc_number":expected,
            "structured_number_evidence":True}
    if (metadata.get("agency","").casefold() in {"ủy ban nhân dân thành phố","ubnd thành phố"}
            and expected.endswith("-UBND")):
        result.update({"agency":"UBND thành phố Đà Nẵng","structured_agency_evidence":True})
    return result


def extract_detail_date(html):
    """Use actual document attributes and explicit publication metadata, not body citations."""
    from .normalizer import parse_date
    soup=BeautifulSoup(html,"html.parser")
    issued={}
    posted={}
    for label,bucket in ((_ISSUE_LABEL,issued),(_POST_LABEL,posted)):
        for raw in _field_values(soup,label):
            if not re.fullmatch(_DETAIL_DATE,raw,re.I):
                continue
            parsed=parse_date(raw)
            if parsed:bucket[parsed.strftime("%Y-%m-%d")]=raw
    issue_keys={"dc.date.issued","dcterms.issued","dateissued","date_issued","issued"}
    published_keys={"article:published_time","datepublished","publishdate","pubdate","date"}
    for node in soup.find_all(["meta","time"]):
        key=(node.get("property") or node.get("name") or node.get("itemprop") or "").strip().lower()
        value=(node.get("content") or node.get("datetime") or node.get_text(" ",strip=True) or "").strip()
        bucket=issued if key in issue_keys else posted if key in published_keys else None
        if bucket is not None:
            parsed=parse_date(value)
            if parsed:bucket[parsed.strftime("%Y-%m-%d")]=f"{key}={value}"[:180]
    if len(issued)>1:
        return {"date":"","basis":"unknown","evidence":"Nhiều ngày ban hành khác nhau; cần xác minh bản gốc.","date_conflict":True}
    if issued:
        value,evidence=next(iter(issued.items()))
        return {"date":value,"basis":"issue_date_detail","evidence":evidence}
    if len(posted)==1:
        value,evidence=next(iter(posted.items()))
        return {"date":value,"basis":"source_posted_date_detail","evidence":evidence}
    return {"date":"","basis":"unknown","evidence":"Nhiều ngày đăng khác nhau; cần xác minh." if posted else ""}


def extract_issuance_statement(soup,title):
    """A narrowly scoped explicit issuance statement, never the first body reference.

    It is discovery metadata, not file-header proof. Notice/dispatch headings and
    multiple competing statements are deliberately excluded.
    """
    from .normalizer import parse_date, extract_government_announcement
    direct=extract_government_announcement(title)
    title_type,title_number=extract_doc_info(title)
    explicit_title=bool(title_type and re.match(r"^\s*"+re.escape(title_type)+r"\b",title,re.I))
    if explicit_title or re.match(r"^\s*(?:v\s*/\s*v|về việc|tờ trình|triển khai|thực hiện|hướng dẫn|căn cứ)\b",title,re.I):
        return {}
    found={(direct["doc_number"],direct["issue_date"]):direct} if direct else {}
    label=r"(?:Nghị định|Thông tư|Nghị quyết|Quyết định|Pháp lệnh|Văn bản hợp nhất)"
    for node in soup.find_all(["h2","p","li"],limit=12):
        body=clean_title(node.get_text(" ",strip=True))
        official=extract_government_announcement(body)
        if official:
            found[(official["doc_number"],official["issue_date"])]=official
            continue
        match=re.match(r"^(?:Chính phủ|Thủ tướng(?: Chính phủ)?|Phó Thủ tướng(?: Chính phủ)?|Bộ trưởng(?: Bộ [^,.;]{2,50})?|Quốc hội|Ủy ban Thường vụ Quốc hội)\s+(?:vừa\s+|đã\s+)?(?:ký(?:\s+ban\s+hành)?|ban\s+hành)\s+("+label+r")\s+(?:số\s*)?(\d[\w/Đ&-]+)\s+ngày\s+("+_DETAIL_DATE+r")",body,re.I)
        if not match:continue
        number=normalize_document_number(match[2])
        kind=document_type_from_number(number)
        day=parse_date(match[3])
        if number and kind and kind.casefold()==match[1].casefold() and day:
            found[(number,day.strftime("%Y-%m-%d"))]={"doc_number":number,"doc_type":kind,"issue_date":day.strftime("%Y-%m-%d"),"agency":issuer_from_document_number(number)}
    return next(iter(found.values())) if len(found)==1 else {}


def verify_document_detail_date(url,config=None):
    """Fetch one document detail page and return date evidence without scan-time fallback."""
    from urllib.parse import urlsplit
    parsed=urlsplit(str(url or ""))
    if parsed.scheme not in {"http","https"} or not parsed.netloc:
        return {"date":"","basis":"fetch_error","evidence":"","error":"URL không hợp lệ"}
    if parsed.hostname in {"news.google.com","news.googleusercontent.com"}:
        return {"date":"","basis":"fetch_error","evidence":"",
                "error":"Liên kết tổng hợp chưa được chuyển về trang nguồn gốc; không dùng ngày Google News."}
    settings=dict(config or {})
    settings.setdefault("timeout_connect",6)
    settings.setdefault("timeout_read",12)
    session=make_session()
    try:
        response=fetch_response(session,url,settings)
        result=extract_detail_date(response.text)
        result["final_url"]=canonicalize_url(response.url)
        return result
    except SourceFetchError as exc:
        return {"date":"","basis":"fetch_error","evidence":"","error":f"{exc.kind}: {exc}"[:350]}
    finally:
        session.close()


def _allowed_document_host(host, allowed_domains):
    host=(host or "").lower().strip(".")
    for domain in allowed_domains:
        domain=str(domain or "").lower().strip(".")
        if domain and (host==domain or host.endswith("."+domain)):
            return True
    return False


def extract_pdf_attachment(soup, page_url, config=None):
    """Return a verified-looking PDF attachment URL from a document detail page.

    Only explicit PDF links/embeds are accepted; article URLs and generic
    'read more' links are never treated as downloadable files.
    """
    settings=dict(config or {})
    page_host=(urlsplit(page_url).hostname or "").lower()
    allowed=settings.get("pdf_allowed_domains") or [page_host]
    candidates=[]
    for node in soup.find_all(["a","iframe","embed","object"]):
        href=(node.get("href") or node.get("src") or node.get("data") or "").strip()
        if not href or href.startswith(("javascript:","mailto:","#")):
            continue
        absolute=canonicalize_url(urljoin(page_url,href))
        parsed=urlsplit(absolute)
        host=(parsed.hostname or "").lower()
        if parsed.scheme not in {"http","https"} or not _allowed_document_host(host,allowed):
            continue
        path=parsed.path.lower()
        query=parsed.query.lower()
        label=clean_title(node.get_text(" ",strip=True) or node.get("title") or node.get("aria-label") or "").casefold()
        download=str(node.get("download") or "").casefold()
        explicit_pdf=(
            path.endswith(".pdf")
            or ".pdf" in query
            or "application/pdf" in str(node.get("type") or "").lower()
            or download.endswith(".pdf")
            or bool(re.search(r"\b(?:pdf|tải\s+(?:file|văn bản)|download\s+pdf)\b",label))
        )
        if explicit_pdf:
            candidates.append(absolute)
    # Prefer a direct .pdf URL over a generic download endpoint labelled PDF.
    candidates.sort(key=lambda value: (0 if urlsplit(value).path.lower().endswith(".pdf") else 1, len(value)))
    return candidates[0] if candidates else ""


def verify_pdf_attachment(session, url, allowed_domains, config=None):
    """Check PDF magic bytes using a bounded read, without downloading the full file."""
    settings=config or {}
    current=str(url or "")
    # Follow only explicitly allowlisted public hosts. Do not bypass access
    # restrictions or disable TLS verification.
    try:
        for _ in range(4):
            parsed=urlsplit(current)
            if parsed.scheme not in {"http","https"} or not _allowed_document_host(parsed.hostname,allowed_domains):
                return "", "PDF_HOST_NOT_ALLOWED"
            response=session.get(current,stream=True,allow_redirects=False,
                headers={"Range":"bytes=0-1023","Accept":"application/pdf,*/*;q=0.5"},
                timeout=(min(8,int(settings.get("timeout_connect",8))),
                         min(12,int(settings.get("timeout_read",12)))))
            try:
                if response.status_code in {301,302,303,307,308}:
                    location=response.headers.get("Location")
                    if not location:
                        return "", "PDF_REDIRECT_WITHOUT_LOCATION"
                    current=urljoin(current,location)
                    continue
                if response.status_code not in {200,206}:
                    return "", f"PDF_HTTP_{response.status_code}"
                prefix=next(response.iter_content(chunk_size=1024),b"")[:1024]
                if not prefix.lstrip().startswith(b"%PDF-"):
                    return "", "PDF_SIGNATURE_MISSING"
                return canonicalize_url(current), ""
            finally:
                response.close()
        return "", "PDF_REDIRECT_LIMIT"
    except requests.RequestException as exc:
        return "", f"PDF_{type(exc).__name__}"


def linked_document_references(soup,page_url,domains):
    """Recognize an explicitly linked legal number, not a random body citation."""
    from .normalizer import extract_central_references
    found=[]
    for a in soup.find_all("a",href=True):
        label=clean_title(a.get_text(" ",strip=True))
        target=canonicalize_url(urljoin(page_url,a["href"]))
        if not allowed_host(target,domains) or target==page_url: continue
        refs=extract_central_references(label,limit=3)
        if not refs and re.search(r"(?:xem thêm|xem chi tiết|tại đây|tải về|toàn văn)",label,re.I):
            parent=a.find_parent(["p","li"])
            if parent: refs=extract_central_references(parent.get_text(" ",strip=True),limit=3)
        if len(refs)==1:
            number=canonical_number(refs[0])
            if number and (number,target) not in [(x["doc_number"],x["link"]) for x in found]:
                found.append({"doc_number":number,"link":target,"title":label})
        if len(found)>=5: break
    return found


def optional_budget_exhausted(config):
    """Cooperative budget for optional work, not a hard network timeout."""
    deadline=config.get("_optional_deadline")
    if deadline is None or time.monotonic()<deadline:
        return False
    config["_optional_budget_exhausted"]=True
    return True


def enrich_items_from_detail(session, items, base_url, config):
    """Enrich candidate records from their own detail page and find PDF files."""
    requires_attachment=bool(config.get("require_document_attachment"))
    if not config.get("detail_metadata_enrichment") and not config.get("require_pdf_attachment") and not requires_attachment:
        return items
    from .normalizer import extract_central_references, extract_issue_date
    base_host=(urlsplit(base_url).hostname or "").lower().removeprefix("www.")
    allowed_detail=config.get("allowed_final_domains") or [base_host]
    limit=max(1,min(int(config.get("max_detail_enrichment",80)),200))
    checked=0
    local_issuer_checks=0
    local_issuer_limit=max(0,min(12,int(config.get("verify_local_government_issuer",0))))
    deep_enabled=bool(config.get("deep_document_discovery"))
    passive_checks=0
    if deep_enabled:
        from .deep_document_discovery import is_article, inspect_article
        from . import deep_article_memory as deep_memory
        memory_source=config.get("_deep_memory_source")
        deep_deadline=time.monotonic()+max(1,min(90,float(config.get("deep_budget_seconds",30))))
        deep_articles=0
        # Prioritize actual article detail URLs, not menu links.
        items=sorted(items,key=lambda item: (not (item.get("_deep_retry") or item.get("_deep_change")),not is_article(item.get("link",""))))
    from .scan_budget import exact_origin, transport_failure
    deferred_retries=set()
    for item in items:
        # Only old memory retries on the same failing transport may be deferred.
        # Keep the first detail probe; leave later unattempted entries in memory.
        replay_origin=exact_origin({"url":item.get("link","")}) if item.get("_deep_retry") else None
        if replay_origin and replay_origin==config.get("_defer_failed_memory_origin"):
            deferred_retries.add(id(item))
            continue
        if optional_budget_exhausted(config):
            break
        title=clean_title(item.get("title",""))
        link=item.get("link","")
        if not title or not link or checked>=limit:
            continue
        parsed=urlsplit(link)
        item_host=(parsed.hostname or "").lower()
        if parsed.scheme not in {"http","https"} or not _allowed_document_host(item_host,allowed_detail):
            continue
        deep_article=deep_enabled and is_article(link)
        previous=None
        if deep_article and memory_source:
            previous=deep_memory.lookup(memory_source,link)
            from .document_header import needs_deep_header_refresh
            stale_issuer=previous and any(needs_deep_header_refresh(row) for row in previous.get("rows",[]))
            if previous and not stale_issuer and previous.get("next_at","")>deep_memory.now().isoformat():
                config.setdefault("_deep_items",[]).extend(previous.get("rows",[]))
                config.setdefault("_deep_review",[]).extend(previous.get("review",[]))
                config["_deep_cache_hits"]=config.get("_deep_cache_hits",0)+1
                if previous.get("count") or previous.get("status")=="pending":
                    item["_deep_parent"]=True
                    continue
        needs_number=not item.get("doc_number") or str(item.get("doc_number")).strip().casefold()=="đang cập nhật"
        needs_type=not item.get("doc_type")
        needs_subject=danang_number_only_title(title,normalize_document_number(item.get("doc_number")) or normalize_document_number(extract_doc_info(title)[1]),link)
        from .normalizer import government_number_only_title, government_resolution_detail_key
        govt_own=normalize_document_number(item.get("doc_number")) or normalize_document_number(title) or normalize_document_number(extract_doc_info(title)[1])
        govt_number_only=bool(government_resolution_detail_key(link)
                              and government_number_only_title(title,govt_own,link))
        needs_subject=needs_subject or govt_number_only
        from .angiang_detail import source_key as angiang_node_key
        if angiang_node_key(link) and not item.get("angiang_catalogue"):
            needs_subject=True  # own labels must be checked, not a cited serial
        # A local number/date alone does not identify its province. Use the
        # existing bounded detail lane for exact Government catalogue rows.
        from .normalizer import government_resolution_detail_key,government_local_consolidated_number,government_local_collective_number
        govt_local_key=government_resolution_detail_key(link)
        own_ref=normalize_document_number(item.get("doc_number"))
        needs_local_issuer=bool(local_issuer_checks<local_issuer_limit and govt_local_key
            and item.get("structured_number_evidence") is True
            and item.get("structured_issue_date_evidence") is True
            and not item.get("structured_agency_evidence")
            and (government_local_consolidated_number(own_ref) or
                 re.fullmatch(r"\d{1,7}/(?:20\d{2}/)?(?:QĐ|NQ|CT|KH|TB)-(?:UBND|HĐND|CTUBND)",own_ref)))
        govt_local_consolidated=government_local_consolidated_number(own_ref or govt_own)
        needs_subject=needs_subject or needs_local_issuer
        from .provincial_detail_issuer import detail_key as provincial_issuer_key, issuer_pending as provincial_issuer_pending
        provincial_key=provincial_issuer_key(link)
        needs_provincial_issuer=bool(provincial_key and provincial_issuer_pending(own_ref or govt_own,item))
        needs_subject=needs_subject or needs_provincial_issuer
        from .central_public_detail import detail_key as central_detail_key, pending as central_detail_pending
        central_key=central_detail_key(link)
        central_kind=item.get("doc_type") or extract_doc_info(title)[0] or document_type_from_number(own_ref)
        needs_central_detail=bool(central_key and central_detail_pending(title,own_ref or govt_own,central_kind,item))
        needs_subject=needs_subject or needs_central_detail
        from .mst_consolidated import unverified_reference as mst_short_reference
        mst_short=bool(mst_short_reference(item))
        needs_subject=needs_subject or mst_short
        from .official_subject_original import pending as official_subject_pending
        subject_original=official_subject_pending(item)
        needs_subject=needs_subject or subject_original
        if party_document_route(link) and not item.get("structured_agency_evidence"):
            needs_subject=True  # bounded detail fetch supplies own labelled agency/number/date
        needs_pdf=bool(config.get("require_pdf_attachment") or config.get("extract_pdf_attachment"))
        needs_attachment=requires_attachment
        if not needs_subject and ((config.get("discover_structured_document_first") and item.get("structured_number_evidence") and item.get("structured_issue_date_evidence")) or (item.get("catalog_number_evidence") and item.get("issue_date"))):
            continue
        if requires_attachment and item.get("_direct_attachment_lead") and item.get("attachment_candidates"):
            continue  # Validate file signature and header once in the attachment gate.
        if not (needs_local_issuer or govt_number_only or mst_short or subject_original) and requires_attachment and item.get("attachment_candidates") and item.get("doc_number") and item.get("issue_date") and not needs_type:
            # Direct attachments are already associated with their own table row.
            continue
        # A known number/type does not establish the actual issuance date.
        needs_issue_date = not item.get("issue_date")
        verify_gazette=(config.get("public_document_catalog")=="nghean_gazette" and item_host=="congbao.nghean.gov.vn")
        if not needs_subject and not needs_number and not needs_type and not needs_pdf and not needs_attachment and not needs_issue_date and not config.get("collect_linked_references") and not deep_article and not verify_gazette:
            continue
        checked+=1
        if needs_local_issuer:
            local_issuer_checks+=1
        try:
            attachment_domains=config.get("attachment_allowed_domains") or config.get("pdf_allowed_domains") or [base_host]
            if requires_attachment and urlsplit(link).path.lower().endswith(FILE_SUFFIXES) and not urlsplit(link).path.lower().endswith(IMAGE_SUFFIXES):
                item.setdefault("attachment_candidates",[]).append({"url":link,"label":title,"number":reconcile_listing_number(title,item.get("doc_number")),"scan":False,"score":0})
                continue
            try:
                response=fetch_response(session,link,config,optional_detail=True)
            except SourceFetchError as exc:
                if replay_origin and replay_origin==config.get("_failed_listing_origin"):
                    kind=transport_failure({"url":link},{"primary_access_ok":False,
                        "http_status":exc.http_status,"primary_error":f"{exc.kind}: {exc}"})
                    if kind and exc.url==link:
                        item["_detail_transport_failure"]=kind
                        config["_defer_failed_memory_origin"]=replay_origin
                raise
            content_type=(getattr(response,"headers",{}).get("Content-Type") or "").lower()
            final_url=canonicalize_url(getattr(response,"url",link) or link)
            if requires_attachment and ("application/pdf" in content_type or "msword" in content_type or "wordprocessingml" in content_type):
                if allowed_host(final_url,attachment_domains):
                    item.setdefault("attachment_candidates",[]).append({"url":final_url,"label":title,"number":reconcile_listing_number(title,item.get("doc_number")),"scan":False,"score":0})
                continue
            if "application/pdf" in content_type or urlsplit(final_url).path.lower().endswith(".pdf"):
                item["pdf_url"]=final_url
                item["source_url"]=link
                continue
            if not allowed_host(final_url,allowed_detail):
                item["detail_access_status"]="outside_approved_source"
                continue
            if needs_local_issuer and government_resolution_detail_key(final_url)!=govt_local_key:
                item["detail_identity_conflict"]=True
                continue
            soup=BeautifulSoup(response.text,"html.parser")
            if mst_short:
                from .mst_consolidated import fetch_verified
                exact,error=fetch_verified(session,soup,final_url,item,config) if not optional_budget_exhausted(config) else ({},"MST_BUDGET_DEFERRED")
                if exact:
                    item.update(exact)
                else:
                    item["detail_access_status"]="mst_original_unverified"
                    item["detail_access_error"]=error
                continue
            if subject_original:
                from .official_subject_original import fetch_verified as subject_fetch
                exact,error=subject_fetch(session,soup,final_url,item,config) if not optional_budget_exhausted(config) else ({},"OFFICIAL_SUBJECT_BUDGET_DEFERRED")
                if exact:
                    item.update(exact)
                else:
                    item["detail_access_status"]="official_subject_original_unverified"
                    item["detail_access_error"]=error
                continue
            from .central_public_detail import kcb_announcement
            announcement=kcb_announcement(soup,final_url)
            if announcement and canonicalize_url(link)==canonicalize_url(final_url):
                config.setdefault("_central_announcement_reviews",[]).append(announcement)
            if govt_number_only or (needs_local_issuer and (govt_local_consolidated or government_local_collective_number(own_ref))):
                exact=government_number_only_subject(soup,link,final_url,govt_own or own_ref,
                    item.get("issue_date") if item.get("structured_issue_date_evidence") else None)
                if not exact:
                    item["detail_identity_conflict"]=True
                    continue
                item.update(exact)
                title=exact["title"]
                if govt_local_consolidated or government_local_collective_number(own_ref or govt_own):
                    # Preserve explicit province and exact original candidates.
                    discovered=attachment_candidates(soup,final_url,attachment_domains,exact["doc_number"])
                    current=item.setdefault("attachment_candidates",[])
                    known={v.get("url") for v in current}
                    current.extend(v for v in discovered if v.get("url") not in known)
                    continue
            if config.get("parser")=="party_fulltext":
                from .party_fulltext import article_key, metadata
                exact=metadata(soup,final_url) if article_key(final_url)==article_key(link) else {}
                if exact:
                    item.update(exact)
                else:
                    item["detail_access_status"]="official_text_unverified"
                    item["detail_access_error"]="Không xác minh được toàn văn kết luận từ nguồn ban hành."
                # Continue to retain literal-file leads even when the official
                # HTML text itself qualifies. No extra network check here.
                from .deep_document_discovery import discover_candidates,inspect_candidates,PUBLIC_STORAGE
                domains=list(dict.fromkeys(["dangcongsan.vn",*PUBLIC_STORAGE]))
                candidates=discover_candidates(soup,final_url,domains,limit=12,literal_files=True)
                if candidates:
                    _,review,count=inspect_candidates(session,candidates,final_url,domains,config,
                        lambda:False,max_checks=0)
                    config.setdefault("_deep_review",[]).extend(review)
                    config["_deep_count"]=config.get("_deep_count",0)+count
                continue
            from .source_urls import bvhttdl_detail_id
            if bvhttdl_detail_id(link):
                from .bvhttdl import detail_record
                detail=detail_record(soup,final_url) if bvhttdl_detail_id(final_url)==bvhttdl_detail_id(link) else None
                known=normalize_document_number(item.get("doc_number"))
                if not detail or (known and known!=detail["doc_number"]):
                    item["detail_identity_conflict"]=True
                    item["detail_access_status"]="retryable_error"
                    if deep_article and memory_source:
                        deep_memory.record(memory_source,link,title,[],[],0,"BVHTTDL_DETAIL_UNVERIFIED")
                    continue
                item.update(detail)
                item.pop("_sitemap_attachment_only",None)
                # The own public detail was parsed, not the unrelated sibling JSON.
                # File candidates still go through ordinary exact header verification.
                if deep_article and memory_source:
                    deep_memory.record(memory_source,link,title,[],[],0)
                continue
            if angiang_node_key(link):
                from .angiang_detail import record as angiang_record, contradicts
                local=angiang_record(soup,final_url) if angiang_node_key(final_url)==angiang_node_key(link) else None
                if local and not contradicts(item,local):
                    item.update(local)
                    item.pop("_sitemap_attachment_only",None)
                    # Catalogue own metadata is evidence, not a verified PDF.
                    # Retain the exact file/archives in the existing review lane.
                    from .deep_document_discovery import inspect_candidates
                    candidates=local["attachment_candidates"]
                    if candidates:
                        _,review,count=inspect_candidates(session,candidates,final_url,
                            [urlsplit(final_url).hostname],config,lambda:False,max_checks=0)
                        config.setdefault("_deep_review",[]).extend(review)
                        config["_deep_count"]=config.get("_deep_count",0)+count
                    continue
                if local:
                    item["detail_identity_conflict"]=True
                    item["detail_access_status"]="retryable_error"
                    continue
            if needs_central_detail:
                from .central_public_detail import record as central_detail_record, contradicts as central_detail_contradicts
                exact=central_detail_record(soup,final_url) if central_detail_key(final_url)==central_key else None
                if exact and not central_detail_contradicts(item,exact):
                    item.update(exact)
                elif exact or central_detail_key(final_url)!=central_key:
                    item["detail_identity_conflict"]=True
                else:
                    item["detail_access_status"]="official_central_detail_unverified"
                continue
            if needs_provincial_issuer:
                from .provincial_detail_issuer import dongthap_record, phutho_lead, phutho_record, contradicts
                if provincial_issuer_key(final_url)!=provincial_key:
                    item["detail_identity_conflict"]=True
                    continue
                exact=None
                if provincial_key[0]=="dongthap":
                    exact=dongthap_record(soup,final_url)
                elif not optional_budget_exhausted(config):
                    lead=phutho_lead(soup,final_url)
                    # Bound this to the one literal embedded PDF and the own
                    # decision identity; never follow a sidebar or cited file.
                    if lead and lead["number"]==(own_ref or govt_own):
                        header=fetch_document_header(session,lead["url"],"pdf",["phutho.dcs.vn"],
                                                     {**config,"require_issuer_masthead":True})
                        exact=phutho_record(lead,header)
                if exact and not contradicts(item,exact):
                    item.update(exact)
                elif exact:
                    item["detail_identity_conflict"]=True
                else:
                    item["detail_access_status"]="official_issuer_unverified"
                continue
            party=party_detail_metadata(soup,final_url)
            if party:
                current=normalize_document_number(item.get("doc_number"))
                if not current or current==party["doc_number"]:
                    item.update(party)
                else:
                    item["detail_identity_conflict"]=True
            from .daklak_detail import detail_key as daklak_detail_key,primary_candidate as daklak_primary_candidate
            daklak_primary=(daklak_primary_candidate(soup,final_url) if daklak_detail_key(link)
                            and daklak_detail_key(link)==daklak_detail_key(final_url) else None)
            # Reuse detail HTML fetched by the ordinary scanner, including URLs
            # that have no recognizable article slug. Never schedule extra pages.
            if (not daklak_primary and not deep_article and passive_checks<3 and not optional_budget_exhausted(config)
                    and not item.get("structured_number_evidence") and not item.get("catalog_number_evidence")
                    and not item.get("doc_number") and not extract_doc_info(title)[1]
                    and soup.select_one("article, .article-content, .article__body, .content-detail, .news-content, .attachments, .file-dinh-kem")):
                from .deep_document_discovery import discover_candidates,inspect_candidates,PUBLIC_STORAGE
                domains=list(dict.fromkeys([urlsplit(final_url).hostname,*attachment_domains,*PUBLIC_STORAGE,*(config.get("deep_attachment_domains") or [])]))
                candidates=discover_candidates(soup,final_url,domains,limit=24,literal_files=True)
                if candidates:
                    passive_checks+=1
                    # The detail parser owns the active request. Hand off extra
                    # files for bounded verification without fetching them twice.
                    _,review,count=inspect_candidates(session,candidates,final_url,domains,config,
                        lambda:False,max_checks=0)
                    config.setdefault("_deep_review",[]).extend(review)
                    config["_deep_count"]=config.get("_deep_count",0)+count
                    print("[INLINE-FILES]",count,"pending",len(review))
            if deep_article and allowed_host(final_url,allowed_detail) and deep_articles<max(1,min(20,int(config.get("deep_max_articles",8)))) and time.monotonic()<deep_deadline:
                deep_articles+=1
                # An in-progress multi-file article resumes its unprocessed
                # attachments rather than reopening only the same first batch.
                resume=previous if previous and not item.get("_deep_change") else None
                rows,review,count=inspect_article(session,soup,final_url,config,lambda: time.monotonic()>=deep_deadline or optional_budget_exhausted(config),previous=resume)
                config.setdefault("_deep_items",[]).extend(rows)
                config.setdefault("_deep_review",[]).extend(review)
                config["_deep_count"]=config.get("_deep_count",0)+count
                if memory_source:
                    if deep_memory.record(memory_source,link,title,rows,review,count):
                        print(f"[ATTACHMENT-CHANGE] {final_url}: danh sách tệp thay đổi; xử lý theo quy trình xác minh.")
                print(f"[DEEP-DOCUMENT] {final_url}: {count} ứng viên, {len(rows)} xác minh, {len(review)} cần kiểm tra.")
                if count:
                    # Parent article is discovery context, never a separate instrument.
                    item["_deep_parent"]=True
                    continue
            if daklak_primary:
                # Exact own file declared but the optional active deep lane did
                # not run. Retain the literal main/sibling links in the existing
                # bounded review lane instead of exporting a numberless wrapper.
                from .deep_document_discovery import discover_candidates,inspect_candidates,PUBLIC_STORAGE
                domains=list(dict.fromkeys([urlsplit(final_url).hostname,*attachment_domains,*PUBLIC_STORAGE]))
                candidates=discover_candidates(soup,final_url,domains,limit=24,literal_files=True)
                if candidates:
                    _,review,count=inspect_candidates(session,candidates,final_url,domains,config,
                        lambda:False,max_checks=0)
                    config.setdefault("_deep_review",[]).extend(review)
                    config["_deep_count"]=config.get("_deep_count",0)+count
                    item["_deep_parent"]=True
                    continue
            if requires_attachment:
                own=reconcile_listing_number(title,item.get("doc_number"))
                if allowed_host(final_url,allowed_detail):
                    candidates=attachment_candidates(soup,final_url,attachment_domains,own)
                    if not candidates and config.get("follow_document_detail_links"):
                        # Article links may point to a public document page rather than the file itself.
                        for anchor in soup.find_all("a",href=True):
                            target=canonicalize_url(urljoin(final_url,anchor["href"]))
                            label=clean_title(anchor.get_text(" ",strip=True))
                            number=normalize_document_number(extract_doc_info(label)[1])
                            if not own or number!=own or not allowed_host(target,allowed_detail) or "/van-ban/" not in urlsplit(target).path:
                                continue
                            try:
                                detail=fetch_response(session,target,config,optional_detail=True)
                                if allowed_host(detail.url,allowed_detail):
                                    candidates=attachment_candidates(BeautifulSoup(detail.text,"html.parser"),detail.url,attachment_domains,own)
                            except SourceFetchError:
                                pass
                            if candidates: break
                    if candidates:
                        item["attachment_candidates"]=candidates
                # For required attachments, only the selected verified file's label
                # may establish a number that is absent from the listing.

            if needs_pdf:
                pdf_url=extract_pdf_attachment(soup,final_url,config)
                if pdf_url:
                    item["pdf_url"]=pdf_url
                    item["source_url"]=link
                    # The official PDF link label often carries the exact legal
                    # instrument name even when the article headline is generic.
                    for anchor in soup.find_all("a",href=True):
                        anchor_url=canonicalize_url(urljoin(final_url,anchor.get("href","")))
                        if anchor_url!=pdf_url:
                            continue
                        pdf_label=clean_title(anchor.get_text(" ",strip=True) or anchor.get("title") or "")
                        pdf_label=re.sub(r"^(?:toàn văn|tải về(?: file)?|download)\s*[:：\-–]?\s*","",pdf_label,flags=re.I)
                        label_type,label_number=extract_doc_info(pdf_label)
                        current_type,current_number=extract_doc_info(title)
                        if label_type and label_number and (not current_number or current_number==label_number):
                            item["title"]=pdf_label
                            item["doc_type"]=label_type
                            item["doc_number"]=label_number
                            item["metadata_extracted_from"]="pdf_link_label"
                        break
            # Prefer a specific document heading over a generic listing/article title.
            heading_node=soup.select_one("h1")
            if heading_node and not verify_gazette:
                heading=clean_title(heading_node.get_text(" ",strip=True))
                heading_type,heading_number=extract_doc_info(heading)
                current_type,current_number=extract_doc_info(item.get("title",title))
                if heading_type and (not current_number or not heading_number or current_number==heading_number):
                    if not current_type or not current_number:
                        item["title"]=heading
                        item["doc_type"]=heading_type
                        if heading_number:
                            item["doc_number"]=heading_number
                        item["metadata_extracted_from"]="detail_heading"
            content_soup=soup
            for selector in config.get("detail_content_selectors",[]):
                node=soup.select_one(selector)
                if node:
                    content_soup=node
                    break
            body=clean_title(content_soup.get_text(" ",strip=True))
            if config.get("collect_linked_references"):
                item["linked_references"]=linked_document_references(content_soup,final_url,
                    config.get("linked_reference_domains",["chinhphu.vn","cdnchinhphu.vn","vbpl.vn","luatvietnam.vn","thuvienphapluat.vn","moh.gov.vn","moet.gov.vn"]))
            old_issue_date=item.get("issue_date")
            old_date_source=item.get("date_source")
            evidence=extract_detail_date(response.text)
            if evidence.get("basis")=="issue_date_detail" and evidence.get("date"):
                item["issue_date"]=evidence["date"]
                item["date_source"]="issue_date_detail"
            elif not item.get("published_date") and not item.get("issue_date") and evidence.get("basis")=="source_posted_date_detail":
                item["published_date"]=evidence["date"]
                item["date_source"]="source_posted_date_detail"
            metadata=extract_detail_identity(soup)
            current_number=normalize_document_number(item.get("doc_number")) or normalize_document_number(extract_doc_info(item.get("title",title))[1])
            own_number=metadata.get("number")
            if needs_local_issuer:
                from .normalizer import parse_date
                listing_day=parse_date(old_issue_date)
                detail_day=parse_date(evidence.get("date"))
                from .admin_routing import PROVINCES
                authority=own_ref.rsplit("-",1)[-1]
                label={"UBND":r"(?:UBND|Ủy ban nhân dân)",
                       "HĐND":r"(?:HĐND|Hội đồng nhân dân)",
                       "CTUBND":r"Chủ tịch\s+(?:UBND|Ủy ban nhân dân)"}[authority]
                named=re.fullmatch(label+r"\s+(?:tỉnh|thành phố)\s+(.+)",
                                  clean_title(metadata.get("agency","")),re.I)
                provinces={v.casefold() for v in PROVINCES.values()}|{"hồ chí minh","tp. hồ chí minh"}
                if (not own_number or own_number!=own_ref or not listing_day or not detail_day
                        or listing_day.date()!=detail_day.date() or evidence.get("date_conflict")
                        or not named or named[1].casefold() not in provinces):
                    metadata["conflict"]=True
            if verify_gazette and own_number==current_number:
                from .normalizer import parse_date
                listing_day=parse_date(old_issue_date)
                detail_day=parse_date(evidence.get("date"))
                detail_agency=_gazette_agency(metadata.get("agency"),own_number,final_url)
                if (listing_day and detail_day and listing_day.date()!=detail_day.date()) or (
                        detail_agency and item.get("agency") and detail_agency.casefold()!=item["agency"].casefold()):
                    metadata["conflict"]=True
            if metadata.get("conflict") or (own_number and current_number and own_number!=current_number):
                item["detail_identity_conflict"]=True
                # A date on an incompatible page must not attach to another instrument.
                if item.get("date_source")=="issue_date_detail":
                    if old_issue_date: item["issue_date"]=old_issue_date
                    else: item.pop("issue_date",None)
                    if old_date_source: item["date_source"]=old_date_source
                    else: item.pop("date_source",None)
            elif own_number:
                item["doc_number"]=own_number
                item["structured_number_evidence"]=True
                item["doc_type"]=document_type_from_number(own_number) or item.get("doc_type") or extract_doc_info(title)[0]
                item["metadata_extracted_from"]="detail_attributes"
                if item.get("date_source")=="issue_date_detail":
                    item["structured_issue_date_evidence"]=True
                detail_agency=_gazette_agency(metadata.get("agency"),own_number,final_url)
                if detail_agency:
                    item["agency"]=detail_agency
                    item["structured_agency_evidence"]=True
                from .normalizer import government_resolution_detail_key, government_issued_series, issuer_from_document_number
                gov_key=government_resolution_detail_key(link)
                if (gov_key and government_resolution_detail_key(final_url)==gov_key
                        and government_issued_series(own_number)
                        and item.get("structured_issue_date_evidence") and not evidence.get("date_conflict")
                        and clean_title(detail_agency).casefold()==issuer_from_document_number(own_number).casefold()):
                    item["government_catalogue_detail_evidence"]=True
                    subjects=set(_field_values(soup,r"(?:trích\s*yếu(?:\s*nội\s*dung)?)"))
                    if len(subjects)==1 and re.fullmatch(r"\d{1,7}/20\d{2}/NQ-CP",own_number):
                        subject=next(iter(subjects))
                        if len(subject)>=12:
                            prefix=f"Nghị quyết {own_number}"
                            item["title"]=subject if normalize_document_number(extract_doc_info(subject)[1])==own_number else f"{prefix} {subject}"
                if danang_detail_key(final_url)==danang_detail_key(link) and danang_detail_key(link):
                    exact=danang_detail_subject(soup,final_url,own_number)
                    if exact and needs_subject and not evidence.get("date_conflict"):
                        item.update(exact)
                    elif exact.get("agency"):
                        item.update({k:exact[k] for k in ("agency","structured_agency_evidence")})
            elif not requires_attachment and not config.get("require_pdf_attachment"):
                # A positive statement explicitly identifying who issued which
                # instrument on what day can retain a discovery lead. It cannot
                # overwrite a title/metadata identifier or borrow a citation.
                statement=extract_issuance_statement(content_soup,title)
                from .normalizer import extract_government_announcement, is_legal_news_article
                # A government news headline/summary may already have acquired
                # a cited number. Replace only an unstructured article guess;
                # never override labelled catalogue evidence.
                official_news=bool(is_legal_news_article(final_url) and (urlsplit(final_url).hostname or "") in
                    {"baochinhphu.vn","cms.baochinhphu.vn","xaydungchinhsach.chinhphu.vn","vpcp.chinhphu.vn"})
                safe_guess=official_news and not (item.get("structured_number_evidence") or item.get("catalog_number_evidence") or item.get("header_evidence"))
                if statement and (safe_guess or (not current_number and not item.get("doc_type"))) and not evidence.get("date_conflict"):
                    item.update(statement)
                    item["metadata_extracted_from"]="detail_page"
                    item["date_source"]="issue_date_statement"
        except Exception as exc:
            if deep_enabled and deep_article and memory_source:
                prior=deep_memory.lookup(memory_source,link) or {}
                deep_memory.record(memory_source,link,title,prior.get("rows",[]),prior.get("review",[]),prior.get("count",0),type(exc).__name__)
            if isinstance(exc,SourceFetchError):
                item["detail_access_status"]=("access_restricted" if exc.http_status in {401,403,407,429} else "retryable_error")
                item["detail_access_error"]=str(exc)[:180]
            item["detail_metadata_error"]=f"{type(exc).__name__}: {exc}"[:220]
    if deferred_retries:
        config["_deep_transport_deferred"]=len(deferred_retries)
        # No fetch, attempt increment, removal or status change in durable memory.
        return [item for item in items if id(item) not in deferred_retries]
    return items

def find_next_page(soup,page_url,config):
    if config.get("parser")=="hcm_gazette":
        from .hcm_gazette import next_page
        return next_page(soup,page_url)
    from .source_urls import bvhttdl_listing_query
    if bvhttdl_listing_query(page_url) is not None:
        from .bvhttdl import next_page
        return next_page(soup,page_url)
    from .source_urls import school_law_listing_page
    if school_law_listing_page(page_url) is not None:
        from .school_law import next_page
        return next_page(soup,page_url)
    if config.get("public_document_catalog")=="lamdong_gazette":
        current=urlsplit(page_url)
        if current.hostname!="congbao.lamdong.gov.vn" or current.path!="/":
            return None
        pages={}
        for node in soup.find_all("a",href=True):
            target=urlsplit(urljoin(page_url,node["href"]))
            q=parse_qs(target.query,keep_blank_values=True)
            if (target.scheme in {"http","https"} and target.netloc==current.netloc and target.path=="/"
                    and set(q)=={"pageid","num"} and q["pageid"]==["56211"] and len(q["num"])==1
                    and q["num"][0].isdigit() and re.match(r"^Số\s+\d",clean_title(node.get_text(" ",strip=True)),re.I)):
                pages[int(q["num"][0])]=canonicalize_url(target.geturl())
        q=parse_qs(current.query,keep_blank_values=True)
        if not q and pages:
            # Homepage already displays the most recent issue.
            ceiling=max(pages)
        elif set(q)=={"pageid","num"} and q["pageid"]==["56211"] and len(q["num"])==1 and q["num"][0].isdigit():
            ceiling=int(q["num"][0])
        else:
            return None
        older=[num for num in pages if num<ceiling]
        return pages[max(older)] if older else None
    if config.get("public_document_catalog")=="nghean_gazette":
        current=urlsplit(page_url)
        query=parse_qs(current.query,keep_blank_values=True)
        page=query.pop("page",["1"])
        if (current.hostname!="congbao.nghean.gov.vn" or current.path not in {"","/"} or
                query!={"cattype":["group"],"id":["1"]} or len(page)!=1 or not page[0].isdigit()):
            return None
        for node in soup.find_all("a",href=True):
            target=urlsplit(urljoin(page_url,node["href"]))
            params=parse_qs(target.query,keep_blank_values=True)
            if (target.scheme in {"http","https"} and target.netloc==current.netloc and target.path==current.path
                    and params=={**query,"page":[str(int(page[0])+1)]}):
                return canonicalize_url(target.geturl())
        return None
    if config.get("public_document_catalog")=="luatvietnam":
        # The public list displays numeric PageIndex links, often without
        # rel=next. Only follow a real link to the adjacent page on the
        # same endpoint, never an inferred URL or a different filter.
        current=urlsplit(page_url)
        current_query=parse_qs(current.query,keep_blank_values=True)
        pages=current_query.get("PageIndex",["1"])
        if len(pages)==1 and pages[0].isdigit():
            expected=int(pages[0])+1
            base_filter={k:v for k,v in current_query.items() if k not in {"PageIndex","PageSize"}}
            for node in soup.find_all("a",href=True):
                href=str(node.get("href") or "").strip()
                target=urlsplit(urljoin(page_url,href))
                if target.scheme not in {"http","https"} or target.netloc!=current.netloc or target.path!=current.path:
                    continue
                query=parse_qs(target.query,keep_blank_values=True)
                if query.get("PageIndex")!=[str(expected)]:
                    continue
                if {k:v for k,v in query.items() if k not in {"PageIndex","PageSize"}}!=base_filter:
                    continue
                if current_query.get("PageSize") and query.get("PageSize")!=current_query.get("PageSize"):
                    continue
                return canonicalize_url(target.geturl())
            return None
    selector=config.get("pagination_selector"); candidates=soup.select(selector) if selector else soup.select('a[rel~="next"]')
    if not candidates and config.get("follow_pagination"): candidates=soup.find_all("a",href=True)
    for node in candidates:
        label=clean_title(node.get_text(" ",strip=True)).lower(); rel=" ".join(node.get("rel",[])).lower()
        if selector or "next" in rel or label in {"sau","tiếp","tiếp theo","next","›","»"}:
            href=str(node.get("href","") or "").strip()
            # ASP.NET pager controls may use javascript:__doPostBack rather than a
            # navigable URL. Never pass script pseudo-URLs to requests; keep the
            # successfully parsed current page instead of failing the whole source.
            if not href or href.startswith("#") or href.lower().startswith(("javascript:", "mailto:")):
                continue
            if urlsplit(href).scheme and urlsplit(href).scheme not in {"http", "https"}:
                continue
            return canonicalize_url(urljoin(page_url,href))
    return None

def fetch_response(session,url,config,optional_detail=False):
    timeout=(int(config.get("timeout_connect",8)),int(config.get("timeout_read",18)))
    # requests' read timeout is an inactivity timeout, not a total body
    # deadline. Optional enrichment must not spend minutes downloading a
    # file whose URL is all this stage needs. The attachment lane still
    # validates bytes, host, signature and identity; headers alone are not proof.
    bounded=optional_detail and config.get("_optional_deadline") is not None
    response=None
    if bounded:
        if optional_budget_exhausted(config):
            raise SourceFetchError("OPTIONAL_BUDGET","Hết ngân sách hậu kiểm chi tiết.",url=url)
        remaining=max(0.25,config["_optional_deadline"]-time.monotonic())
        # Leave room for the adapter's at most three attempts. Do not alter
        # the primary catalogue or mandatory file verification timeouts.
        timeout=tuple(min(value,max(0.25,remaining/3)) for value in timeout)
    try:
        kwargs={"timeout":timeout,"allow_redirects":True}
        if bounded:
            kwargs["stream"]=True
        response=session.get(url,**kwargs)
        response.raise_for_status()
        if bounded:
            if optional_budget_exhausted(config):
                raise SourceFetchError("OPTIONAL_BUDGET","Hết ngân sách hậu kiểm chi tiết.",url=url)
            content_type=(response.headers.get("Content-Type") or "").lower()
            path=urlsplit(response.url or url).path.lower()
            if ("application/pdf" in content_type or path.endswith(".pdf")
                    or (config.get("require_document_attachment") and
                        ("msword" in content_type or "wordprocessingml" in content_type))):
                # The caller consumes only the public candidate URL and media
                # type in this branch. Do not read or promote the file here.
                response._content=b""
                # Leave _content_consumed false until close() releases the
                # unread socket instead of returning it to the pool.
            else:
                body=bytearray()
                for chunk in response.iter_content(chunk_size=8192):
                    if optional_budget_exhausted(config):
                        raise SourceFetchError("OPTIONAL_BUDGET","Hết ngân sách đọc nội dung chi tiết.",url=url)
                    if len(body)+len(chunk)>8*1024*1024:
                        raise SourceFetchError("OPTIONAL_BODY_LIMIT","Trang chi tiết vượt giới hạn 8 MiB; giữ URL để hậu kiểm.",url=url)
                    body.extend(chunk)
                response._content=bytes(body)
                response._content_consumed=True
        return response
    except UnicodeError as exc:
        # requests decodes Location headers during redirects; some portals
        # return a non-UTF-8 Location. Do not guess or rewrite the target.
        raise SourceFetchError("REDIRECT_ENCODING","Liên kết chuyển hướng có mã hóa không hợp lệ; cần kiểm tra URL gốc.",url=url) from exc
    except requests.exceptions.SSLError as exc:
        raise SourceFetchError("SSL",f"Không xác minh được chứng chỉ TLS: {exc}",url=url) from exc
    except requests.exceptions.HTTPError as exc:
        response=getattr(exc,"response",None)
        status=response.status_code if response is not None else None
        kind = "ACCESS_RESTRICTED" if status in {401, 403, 407, 451} else ("RATE_LIMIT" if status == 429 else "HTTP")
        raise SourceFetchError(kind,f"Website trả HTTP {status}: {exc}",http_status=status,url=url) from exc
    except requests.exceptions.Timeout as exc:
        raise SourceFetchError("TIMEOUT",f"Hết thời gian chờ: {exc}",url=url) from exc
    except requests.exceptions.ConnectionError as exc:
        # requests can wrap a socket read timeout in ConnectionError on some
        # urllib3 versions. Preserve the distinction so safe Chromium fallback
        # is considered for a stalled response, but not for unreachable hosts.
        message=str(exc)
        normalized_message=message.casefold()
        # urllib3/requests may wrap socket read timeouts as ConnectionError
        # and expose only the class name "ReadTimeoutError" (no spaces).
        if "timeout" in normalized_message or "timed out" in normalized_message:
            raise SourceFetchError("TIMEOUT",f"Hết thời gian chờ khi đọc phản hồi: {exc}",url=url) from exc
        raise SourceFetchError("CONNECTION",f"Lỗi kết nối: {exc}",url=url) from exc
    except requests.exceptions.RequestException as exc:
        raise SourceFetchError("REQUEST",str(exc),url=url) from exc
    finally:
        if bounded and response is not None:
            response.close()

def _listing_priority(item,config):
    """Discovery order only; the downstream identity/date gates remain authoritative."""
    if item.get("header_evidence") or item.get("metadata_extracted_from")=="deep_document_discovery":
        return 5
    if (item.get("_direct_attachment_lead") or item.get("structured_number_evidence")
            or item.get("catalog_number_evidence") or item.get("attachment_candidates")):
        return 4
    if document_candidate(item) or normalize_document_number(item.get("doc_number")):
        return 3
    link=item.get("link","")
    try:
        if urlsplit(link).path.lower().endswith((".pdf",".doc",".docx")):
            return 3
        if config.get("deep_document_discovery"):
            from .deep_document_discovery import is_article
            if is_article(link):
                return 2
    except ValueError:
        pass
    return 0


def _select_listing(items,limit,config,prioritize=True):
    """Deduplicate URLs before applying the configured cap, not after it.

    For generic sources use evidence to order candidates, preserving arrival
    order within each tier. Weak leads remain eligible for unused slots.
    """
    if not config.get("quality_recovery"):
        return _deduplicate_items(items,limit)
    unique={}
    def evidence(item):
        return (_listing_priority(item,config),bool(item.get("issue_date")),
                bool(item.get("published_date")),len(item.get("title","")))
    for item in items:
        title=clean_title(item.get("title"))
        link=canonicalize_url(item.get("link"))
        if not title or not link:
            continue
        candidate={**item,"title":title,"link":link}
        old=unique.get(link)
        if old is None or evidence(candidate)>evidence(old):
            unique[link]=candidate
    ordered=list(unique.values())
    if prioritize:
        ordered.sort(key=lambda item:-_listing_priority(item,config))
    return ordered[:limit]


def _collect_primary(session,base_url,config,max_items,max_pages,initial_response=None,discovery_sink=None):
    response=initial_response or fetch_response(session,base_url,config); page_count=1; items=[]
    content_type=(response.headers.get("Content-Type") or "").lower(); body_start=response.text[:500].lower()
    is_feed="rss" in content_type or "atom" in content_type or "<rss" in body_start or "<feed" in body_start
    mode=str(config.get("mode","auto")).lower()
    if mode=="rss" or (mode=="auto" and is_feed):
        return parse_feed(response.content,max_items),page_count,response.status_code
    # A published site-wide RSS feed is a supplement, not a substitute for the
    # specific requested catalogue. The HTML has already been fetched.
    native_feed_url=None
    if mode=="auto":
        native_feed_url=discover_feed_url(BeautifulSoup(response.text,"html.parser"),response.url)
    page_url,html=response.url,response.text; seen_pages={canonicalize_url(page_url)}
    raw_count=0
    while True:
        visible_text = BeautifulSoup(html, "html.parser").get_text(" ", strip=True) if html else ""
        if len(visible_text) < 180 and re.search(r"(__NEXT_DATA__|__NUXT__|ng-version|webpack|chunk-vendors)", html or "", re.I):
            config["_browser_render_suspected"] = True
        try:
            page_items,soup=parse_html_items(html,page_url,config)
        except SourceFetchError as exc:
            if config.get("_school_law_human_verification") and page_count>1:
                # Preserve pages collected before the interstitial, not the challenge.
                config.setdefault("_partial_errors",[]).append(f"Pagination {exc.kind}: {exc}")
                page_count-=1
                break
            raise
        items.extend(page_items)
        raw_count+=len(page_items)
        if discovery_sink is not None:
            from .source_discovery import extract_source_candidates
            discovery_sink.extend(extract_source_candidates(
                html, page_url, config.get("_source_name", ""),
                config.get("_source_group", "Văn Bản TW")
            ))
        unique=_select_listing(items,len(items),config,prioritize=False)
        # Repeated menu links, duplicate anchor labels and stale page furniture
        # cannot fill the document budget and prematurely stop pagination.
        enough=sum(_listing_priority(item,config)>0 for item in unique)>=max_items if config.get("quality_recovery") else len(unique)>=max_items
        if enough or page_count>=max_pages: break
        if (config.get("mirror_backfill") or config.get("quality_recovery")) and optional_budget_exhausted(config):
            print("[LISTING-BUDGET] Hết ngân sách phân trang; giữ các liên kết đã thu thập.")
            break
        next_url=find_next_page(soup,page_url,config)
        if not next_url or next_url in seen_pages: break
        from .source_urls import migrated_danang_policy_source
        if migrated_danang_policy_source(next_url) and migrated_danang_policy_source(next_url)==migrated_danang_policy_source(page_url):
            break
        seen_pages.add(next_url)
        try:
            nr=fetch_response(session,next_url,config)
        except SourceFetchError as exc:
            config.setdefault("_partial_errors",[]).append(f"Pagination {exc.kind}: {exc}")
            break
        page_url,html=nr.url,nr.text; page_count+=1
    native_feed_count=0
    if native_feed_url and not config.get("_school_law_human_verification") and not optional_budget_exhausted(config):
        domains=config.get("allowed_final_domains") or [urlsplit(response.url).hostname]
        if allowed_host(native_feed_url,domains):
            try:
                fr=fetch_response(session,native_feed_url,config)
                final_feed_url=getattr(fr,"url",None)
                if isinstance(final_feed_url,str) and allowed_host(final_feed_url,domains):
                    feed_items=[item for item in parse_feed(fr.content,max_items)
                                if allowed_host(item.get("link",""),domains)]
                    native_feed_count=len(feed_items)
                    items.extend(feed_items)
            except SourceFetchError:
                pass  # The requested HTML catalogue remains available.
    unique=_select_listing(items,len(items),config,prioritize=False)
    chosen=_select_listing(unique,max_items,config)
    metrics={"raw_listing_links":raw_count,"native_rss_items":native_feed_count,
             "unique_links":len(unique),"priority_links":sum(_listing_priority(x,config)>0 for x in unique),
             "selected_links":len(chosen),"pages":page_count}
    config["_listing_metrics"]=metrics
    if len(unique)>len(chosen) or native_feed_count:
        print(f"[LISTING-COVERAGE] {base_url}: {metrics}")
    return chosen,page_count,response.status_code


def _deduplicate_items(items,max_items):
    unique={}
    for item in items:
        title=clean_title(item.get("title")); link=canonicalize_url(item.get("link"))
        if title and link:
            old=unique.get(link)
            if old is None or (not old.get("published_date") and item.get("published_date")):
                unique[link]={**item,"title":title,"link":link}
    return list(unique.values())[:max_items]

def _automatic_official_feed_url(source_url):
    """Build a narrowly scoped discovery feed for an official source host.

    This is a discovery route only: returned links must resolve to the same
    official host, and feed timestamps are never treated as issuance dates.
    """
    host=(urlsplit(str(source_url or "")).hostname or "").lower().rstrip(".")
    if host.startswith("www."):
        host=host[4:]
    official=(host.endswith((".gov.vn",".dcs.vn",".edu.vn")) or host in {
        "chinhphu.vn","quochoi.vn","dangcongsan.vn","vbpl.vn",
        "baohiemxahoi.vn","congbao.chinhphu.vn"
    })
    if not official:
        return None
    query=f'site:{host} ("văn bản" OR "nghị định" OR "thông tư" OR "quyết định" OR "công văn" OR "dự thảo") when:60d'
    return "https://news.google.com/rss/search?q="+quote_plus(query)+"&hl=vi&gl=VN&ceid=VN:vi"


def rss_discovery_leads(items,config):
    """Retain number hints from approved RSS publishers before redirects.
    A feed title is only discovery evidence, not an issuance date or file URL.
    """
    from .pdf_completion import lead_reference, pdf_reference
    from .normalizer import is_too_old
    domains=config.get("allowed_final_domains") or []
    if not domains:
        return []
    leads={}
    for item in items:
        url=item.get("link","")
        if (urlsplit(url).hostname or "").lower() not in {"news.google.com","news.googleusercontent.com"}:
            continue
        publisher=item.get("rss_publisher_url","")
        if not publisher or not allowed_host(publisher,domains):
            continue
        title=item.get("title","")
        ref=lead_reference(title,"")
        if not ref or is_too_old(title,ref,60,item.get("published_date") or item.get("source_published_date")):
            continue
        lead={"title":title[:500],"doc_number":ref,"doc_type":document_type_from_number(ref),
              "agency":issuer_from_document_number(ref),"rss_discovery":True,"source_published_date":item.get("source_published_date") or item.get("published_date")}
        if pdf_reference(lead):
            leads.setdefault(ref,lead)
    return list(leads.values())[:60]


def _resolve_aggregator_links(session,items,config=None):
    from concurrent.futures import ThreadPoolExecutor
    settings = dict(config or {})
    allowed_domains = tuple(
        str(x).lower().lstrip(".").rstrip(".")
        for x in settings.get("allowed_final_domains", [])
        if str(x).strip()
    )
    def is_allowed_host(host):
        host=(host or "").lower().rstrip(".")
        return (
            not allowed_domains
            or any(host == domain or host.endswith("." + domain) for domain in allowed_domains)
        )
    # RSS feeds can contain direct links as well as Google News redirect links.
    # Apply the same allowlist to both; never let a pre-resolved external URL
    # bypass the official-domain restriction.
    resolved=[]
    aggregator_items=[]
    for item in items:
        host=(urlsplit(item.get("link","")).hostname or "").lower()
        if host in {"news.google.com","news.googleusercontent.com"}:
            aggregator_items.append(item)
        elif is_allowed_host(host):
            resolved.append(item)
    aggregator_items=aggregator_items[:60]
    def resolve(item):
        try:
            response=session.get(item.get("link",""),timeout=(4,8),allow_redirects=True)
            final_url=canonicalize_url(response.url)
            host=(urlsplit(final_url).hostname or "").lower()
            allowed = is_allowed_host(host)
            if response.ok and host not in {"news.google.com","news.googleusercontent.com"} and allowed:
                return {**item,"link":final_url,"link_resolved_from_aggregator":True}
        except requests.exceptions.RequestException:
            pass
        return None
    with ThreadPoolExecutor(max_workers=5) as pool:
        for item in pool.map(resolve,aggregator_items):
            if item: resolved.append(item)
    return resolved

def is_original_central_document_result(title,link,reference):
    """Require the result itself to be the cited instrument, not a rollout article."""
    from .normalizer import is_legal_news_article
    if is_legal_news_article(link):
        return False
    clean=clean_title(title)
    compact=re.sub(r"\s+","",clean).upper()
    expected=re.sub(r"\s+","",str(reference)).upper()
    if expected not in compact:
        return False
    doc_type=document_type_from_number(reference)
    _,own=extract_doc_info(clean)
    if canonical_number(own)!=canonical_number(reference):
        return False
    if doc_type and re.match(r"^\s*"+re.escape(doc_type)+r"\b",clean,re.I):
        return True
    if not doc_type and re.fullmatch(r"\d+/20\d{2}/QH\d+",str(reference),re.I):
        return bool(re.match(r"^\s*(?:Bộ luật|Luật|Nghị quyết)\b",clean,re.I))
    return bool(re.match(r"^\s*"+re.escape(str(reference))+r"\b",clean,re.I))


def search_central_reference_web(reference,allowed_domains,max_results=8,*,context_title="",expected_type=""):
    """Best-effort exact-reference search, restricted to approved central hosts.

    Google News RSS remains the first search path. This metasearch fallback is
    used only when RSS returns no verified central result; it never accepts a
    provincial page merely because that page cites the central instrument.
    """
    try:
        from ddgs import DDGS
    except ImportError:
        return [],"DDGS_NOT_INSTALLED"
    allowed=tuple(str(x).lower().lstrip(".") for x in (allowed_domains or []))
    try:
        query=f'"{reference}"'
        # Optional context is a search hint only. Exact-number and type
        # verification below still control results.
        context_type=expected_type or document_type_from_number(reference)
        if context_title or expected_type:
            if context_type:
                query+=f' "{context_type}"'
            subject=clean_title(context_title).replace('"',"")
            subject=re.sub(re.escape(reference),"",subject,flags=re.I).strip(" :-")
            if len(subject.split())>=5:
                query+=" "+" ".join(subject.split()[-8:])[:120]
        results=DDGS(timeout=10).text(
            query,region="vn-vi",safesearch="moderate",
            max_results=max(1,min(int(max_results),12)),backend="auto"
        )
        items=[]
        seen=set()
        expected=re.sub(r"\s+","",str(reference)).upper()
        for row in results or []:
            title=clean_title(row.get("title",""))
            link=canonicalize_url(row.get("href") or row.get("url") or "")
            if not link or link in seen:
                continue
            host=(urlsplit(link).hostname or "").lower()
            if not any(host==domain or host.endswith("."+domain) for domain in allowed):
                continue
            body=clean_title(row.get("body",""))
            searchable=re.sub(r"\s+","",f"{title} {body} {link}").upper()
            if expected_type and extract_doc_info(title)[0]!=expected_type:
                continue
            if expected not in searchable or not is_original_central_document_result(title,link,reference):
                continue
            seen.add(link)
            items.append({
                "title":title,"link":link,"published_date":None,
                "source_published_date":row.get("date") or "",
                "date_source":"DDGS search result; not an issuance date",
                "doc_number":reference,
                "doc_type":document_type_from_number(reference) or extract_doc_info(title)[0],
                "agency":issuer_from_document_number(reference),
                "source":"DDGS"
            })
        return items,""
    except Exception as exc:
        return [],f"{type(exc).__name__}: {str(exc)[:300]}"


def scan_source(source,config):
    started=time.monotonic(); config=dict(config or {})
    probe_url=config.get("_repeated_connect_probe_url")
    if probe_url and probe_url==source.get("url") and probe_url==str(config.get("listing_url") or source["url"]).strip():
        session=make_session(probe_url)
        print(f"[CONNECT-PROBE] {source.get('name','')}: một lần kết nối trực tiếp; giữ hậu kiểm và nguồn dự phòng.")
    else:
        session=make_session()
    if config.get("parser")=="egp_public_catalog":
        from .egp_catalog import LIST_URL, scan_catalog
        if source.get("url")==LIST_URL:
            return scan_catalog(session,config)
    if config.get("parser")=="hcm_gazette":
        # Read only the city-level table; stage exact direct PDF leads for
        # ordinary bounded date/header review. No sidebar or recursive sources.
        from .hcm_gazette import review_lead, catalogue_rows, next_page, listing_scope
        deadline=started+40
        items=[]; pages=0; status=None; errors=[]; primary_errors=[]
        page_url=source["url"]
        try:
            while pages<4:
                if pages and time.monotonic()>=deadline:
                    errors.append("HCM_GAZETTE_PAGE_BUDGET: còn trang danh mục cần hậu kiểm")
                    break
                try:
                    response=fetch_response(session,page_url,config)
                    if listing_scope(response.url)!=listing_scope(page_url):
                        raise SourceFetchError("PARSER","Công báo TP.HCM: chuyển sang danh mục khác.",url=response.url)
                    soup=BeautifulSoup(response.text,"html.parser")
                    current=catalogue_rows(soup,response.url,config)
                    if current is None:
                        raise SourceFetchError("PARSER","Công báo TP.HCM: cấu trúc danh mục chưa xác minh.",url=response.url)
                    status=response.status_code
                except SourceFetchError as exc:
                    primary_errors.append(f"{exc.kind}: {exc}"[:350])
                    if not pages:
                        status=exc.http_status
                    break
                items.extend(current); pages+=1
                next_url=next_page(soup,response.url)
                if not next_url:
                    break
                page_url=next_url
                if pages>=4:
                    errors.append("HCM_GAZETTE_PAGE_LIMIT: còn trang danh mục cần hậu kiểm")
            leads=[lead for item in items if (lead:=review_lead(item))]
            skipped=config.get("_hcm_unparsed",0)
            if skipped:
                errors.append(f"HCM_GAZETTE_UNPARSED: {skipped} dòng ngoài cấu trúc đã xác minh")
            errors=primary_errors+errors
            print(f"[HCM-GAZETTE] {len(items)} hàng theo số hiệu/ngày/cơ quan; {len(leads)} tệp trong cửa sổ 60 ngày; {skipped} dòng cần đối chiếu.")
            return {"items":[],"document_leads":leads,"http_status":status,"pages":pages,
                    "duration":round(time.monotonic()-started,2),
                    "listing_metrics":{"raw_listing_links":len(items),"unique_links":len({r["link"] for r in items}),"selected_links":len(items),"pages":pages},
                    "status":(f"Lỗi: {primary_errors[0].split(':',1)[0]}" if not pages and primary_errors else
                              "Đã truy cập, cần hậu kiểm độ bao phủ" if errors else "Đã truy cập, chưa xác minh được tệp văn bản" if leads else "Đã truy cập, chưa tìm thấy mục"),
                    "attachment_missing_count":len(leads),"header_verified_count":0,
                    "primary_access_ok":bool(pages and not primary_errors),
                    "primary_error":"; ".join(primary_errors)[:350],
                    "error":"; ".join(errors)[:500],"fallback_used":False,
                    "retrieval_method":"direct" if pages else "none","browser_attempted":False,"browser_status":"not_needed"}
        finally:
            session.close()
    if config.get("parser")=="nso_catalogue":
        # One official static inventory; no pagination, RSS, sitemap, deep
        # crawl or per-file downloads here. The review lane owns proof.
        from .nso_catalogue import listing_scope,parse_catalogue,catalogue_leads
        try:
            if not listing_scope(source["url"]):
                raise SourceFetchError("PARSER","Cục Thống kê: sai đường dẫn danh mục.",url=source["url"])
            response=fetch_response(session,source["url"],config)
            parsed=parse_catalogue(response.text,response.url)
            if parsed is None:
                raise SourceFetchError("PARSER","Cục Thống kê: cấu trúc danh mục chưa xác minh.",url=response.url)
            rows,metrics=parsed
            leads,unresolved,historical=catalogue_leads(rows,source)
            metrics.update(raw_listing_links=metrics["date_labels"],unique_links=len({u for r in rows for u in r["urls"]}),
                           selected_links=len(leads),pages=1,historical_labels=historical,unresolved_current=len(unresolved))
            warnings=[]
            if metrics["orphan_date_labels"]:
                warnings.append(f"NSO_ORPHAN_DATE_LABELS: {metrics['orphan_date_labels']}")
            if unresolved:
                warnings.append(f"NSO_UNRESOLVED_CURRENT: {len(unresolved)}")
            print(f"[NSO-CATALOGUE] {metrics['date_labels']} nhãn ngày; {historical} mục ngoài cửa sổ, {len(leads)} đầu mối, {metrics['shared_url_rows']} hàng trùng URL, {len(unresolved)} cần đối chiếu.")
            return {"items":[],"document_leads":leads,"http_status":response.status_code,"pages":1,
                    "duration":round(time.monotonic()-started,2),"listing_metrics":metrics,
                    "status":"Đã truy cập, cần hậu kiểm độ bao phủ" if warnings else "Đã truy cập, chưa xác minh được tệp văn bản" if leads else "Đã truy cập, chưa tìm thấy mục",
                    "attachment_missing_count":len(leads),"header_verified_count":0,
                    "access_review":unresolved[:15],"primary_access_ok":True,"primary_error":"","error":"; ".join(warnings),
                    "fallback_used":False,"retrieval_method":"direct","browser_attempted":False,"browser_status":"not_needed"}
        except SourceFetchError as exc:
            return {"items":[],"document_leads":[],"status":f"Lỗi: {exc.kind}","http_status":exc.http_status,
                    "pages":0,"duration":round(time.monotonic()-started,2),"error":str(exc)[:500],
                    "primary_error":f"{exc.kind}: {exc}"[:350],"primary_access_ok":False,
                    "fallback_used":False,"retrieval_method":"none","browser_attempted":False,"browser_status":"not_needed"}
        except Exception as exc:
            return {"items":[],"document_leads":[],"status":f"Lỗi: {type(exc).__name__}","http_status":None,
                    "pages":0,"duration":round(time.monotonic()-started,2),"error":type(exc).__name__,
                    "primary_error":type(exc).__name__,"primary_access_ok":False,"fallback_used":False,
                    "retrieval_method":"none","browser_attempted":False,"browser_status":"not_needed"}
        finally:
            session.close()
    if config.get("parser")=="ninhbinh_hdnd":
        # This table includes direct files with slow servers. Stage all exact
        # numbered leads once, then let the bounded review lane verify bytes.
        # Never run broad provincial mirrors / sitemap scans on this catalogue.
        from .ninhbinh_hdnd import ninhbinh_review_lead
        try:
            items,pages,status=_collect_primary(session,source["url"],config,10,1)
            leads=[lead for item in items if (lead:=ninhbinh_review_lead(item,source))]
            return {"items":[],"document_leads":leads,"http_status":status,"pages":pages,
                    "duration":round(time.monotonic()-started,2),
                    "listing_metrics":config.get("_listing_metrics",{}),
                    "status":"Đã truy cập, chưa xác minh được tệp văn bản" if leads else "Đã truy cập, chưa tìm thấy mục",
                    "attachment_missing_count":len(leads),"header_verified_count":0,
                    "primary_access_ok":True,"primary_error":"","error":"","fallback_used":False,
                    "retrieval_method":"direct","browser_attempted":False,"browser_status":"not_needed"}
        except SourceFetchError as exc:
            return {"items":[],"document_leads":[],"status":f"Lỗi: {exc.kind}",
                    "http_status":exc.http_status,"pages":0,"duration":round(time.monotonic()-started,2),
                    "error":str(exc)[:500],"primary_error":f"{exc.kind}: {exc}"[:350],
                    "primary_access_ok":False,"fallback_used":False,"retrieval_method":"none",
                    "browser_attempted":False,"browser_status":"not_needed"}
        except Exception as exc:
            return {"items":[],"document_leads":[],"status":f"Lỗi: {type(exc).__name__}",
                    "http_status":None,"pages":0,"duration":round(time.monotonic()-started,2),
                    "error":type(exc).__name__,"primary_error":type(exc).__name__,
                    "primary_access_ok":False,"fallback_used":False,"retrieval_method":"none",
                    "browser_attempted":False,"browser_status":"not_needed"}
        finally:
            session.close()
    # Some official portals expose document tables on a dedicated subpage while
    # the registered source URL is the department homepage. Keep the registry
    # URL unchanged and let source_config.json select the actual listing page.
    base_url=str(config.get("listing_url") or source["url"]).strip()
    budget=float(config.get("optional_work_budget_seconds",0) or 0)
    # Strict file-only sources still need their mandatory validation.
    if budget>0 and (config.get("public_document_catalog") or config.get("discover_structured_document_first") or not (config.get("require_document_attachment") or config.get("require_pdf_attachment"))):
        config["_optional_deadline"]=started+budget
    config["_source_name"]=source.get("name","")
    config["_source_group"]=source.get("group","Văn Bản TW")
    if str(source.get("owner_group","")).startswith("Địa phương/"):
        config.setdefault("deep_document_discovery",True)
    if config.get("deep_document_discovery"):
        config.setdefault("detail_metadata_enrichment",True)
    max_items=max(1,int(config.get("max_items",200))); max_pages=max(1,min(int(config.get("max_pages",1)),10))
    items=[]; page_count=0; errors=[]; primary_errors=[]; fallback_used=False; http_status=None
    primary_access_ok=False
    primary_transport={}
    browser_attempted=False
    browser_status="not_needed"
    retrieval_method="direct"
    discovered_candidates=[]
    document_leads=[]
    try:
        try:
            items,page_count,http_status=_collect_primary(session,base_url,config,max_items,max_pages,discovery_sink=discovered_candidates)
            primary_access_ok=True
            primary_errors.extend(config.get("_partial_errors",[]))
            errors.extend(primary_errors)
            # HTTP 200 may still be an empty JavaScript shell. Render only
            # explicitly configured sources once before reporting no documents.
            if (not config.get("_school_law_human_verification") and (not items or config.get("browser_year_label") or (needs_quality_recovery(items,config) and not optional_budget_exhausted(config))) and (config.get("browser_fallback", False) or
                    (config.get("browser_fallback_auto", True) and config.get("_browser_render_suspected")))
                    and str(config.get("mode", "auto")).lower() != "rss"):
                try:
                    from .browser_collector import fetch_rendered_html
                    browser_attempted=True
                    browser_status="attempted"
                    rendered_html, rendered_url = fetch_rendered_html(base_url, config)
                    browser_items, _ = parse_html_items(rendered_html, rendered_url, config)
                    from .source_discovery import extract_source_candidates
                    discovered_candidates.extend(extract_source_candidates(rendered_html,rendered_url,config.get("_source_name",""),config.get("_source_group","Văn Bản TW")))
                    if browser_items:
                        # Keep HTTP-only documents even when Chromium is used for a
                        # recovery pass or a year-filtered catalogue.
                        if items:
                            items = _select_listing(browser_items+items,max_items+20,config)
                        else:
                            items = _select_listing(browser_items,max_items,config)
                        page_count = max(1, page_count)
                        config["_retrieval_method"] = "chromium"
                        retrieval_method="chromium"
                        browser_status="success"
                        print(f"[CHROMIUM] {source.get('name', base_url)}: tìm thấy {len(items)} mục sau khi render JavaScript.")
                    else:
                        browser_status="no_items"
                        errors.append("CHROMIUM: Trang đã render nhưng không có mục phù hợp bộ chọn.")
                except Exception as browser_exc:
                    browser_status=f"error:{type(browser_exc).__name__}"
                    errors.append(f"CHROMIUM: {type(browser_exc).__name__}: {browser_exc}"[:350])
        except SourceFetchError as exc:
            primary_errors.append(f"{exc.kind}: {exc}")
            errors.append(f"{exc.kind}: {exc}")
            http_status=exc.http_status
            # Record only compact exact-origin transport evidence from the
            # full initial exception, before diagnostics are truncated.
            from .scan_budget import exact_origin, transport_failure, exact_attempted_path
            origin=exact_origin(source)
            if origin and origin==exact_origin({"url":base_url}):
                kind=transport_failure(source,{"primary_access_ok":False,
                    "http_status":http_status,"primary_error":primary_errors[-1]})
                if kind:
                    primary_transport={"origin":origin,"kind":kind}
                    if base_url==source.get("url") and exact_attempted_path(base_url,primary_errors[-1]):
                        primary_transport["exact_request_url"]=base_url
            # Use headless Chromium only for explicitly enabled sources after
            # the standard HTTP collector fails. Never bypass access controls.
            # Do not launch a browser for explicit access denials or rate limits.
            # A chronic exact-origin connection failure can consume the optional
            # budget on old cached articles and the same browser timeout.
            # Only after this run's direct probe fails; successful HTTP and
            # other error kinds retain the ordinary configured behavior.
            policy=config.get("_chronic_connect_probe") or {}
            deferred_browser=False
            if (isinstance(policy,dict) and policy.get("url")==base_url==source.get("url")
                    and policy.get("optional_budget_seconds")==45
                    and primary_transport.get("kind")==policy.get("transport_kind","connect_timeout")
                    and exact_attempted_path(base_url,primary_errors[-1])):
                hard=primary_transport["kind"]=="hard_transport"
                if not hard:
                    deadline=started+45
                    config["_optional_deadline"]=min(float(config.get("_optional_deadline") or deadline),deadline)
                deferred_browser=policy.get("defer_browser") is True and should_try_browser_fallback(config,exc.kind,exc.http_status)
                if deferred_browser:
                    browser_status="deferred_after_repeated_transport" if hard else "deferred_after_repeated_timeout"
                print(f"[CONNECT-PROBE-BOUND] {source.get('name',base_url)}: {primary_transport['kind']}; hoãn Chromium={deferred_browser}, giữ nguồn và hàng chờ.")
            if not deferred_browser and should_try_browser_fallback(config, exc.kind, exc.http_status):
                try:
                    from .browser_collector import fetch_rendered_html
                    browser_attempted=True
                    browser_status="attempted"
                    rendered_html, rendered_url = fetch_rendered_html(base_url, config)
                    browser_items, browser_soup = parse_html_items(rendered_html, rendered_url, config)
                    from .source_discovery import extract_source_candidates
                    discovered_candidates.extend(extract_source_candidates(rendered_html,rendered_url,config.get("_source_name",""),config.get("_source_group","Văn Bản TW")))
                    if browser_items:
                        items = _select_listing(browser_items,max_items,config)
                        page_count = max(1, page_count)
                        primary_access_ok = True
                        errors = [e for e in errors if not e.startswith(f"{exc.kind}:")]
                        primary_errors = []
                        config["_retrieval_method"] = "chromium"
                        retrieval_method="chromium"
                        browser_status="success"
                    else:
                        browser_status="no_items"
                        errors.append("CHROMIUM: Trình duyệt tải được trang nhưng không tìm thấy mục theo cấu hình")
                except Exception as browser_exc:
                    browser_status=f"error:{type(browser_exc).__name__}"
                    errors.append(f"CHROMIUM: {type(browser_exc).__name__}: {browser_exc}"[:350])
        if config.get("_school_law_human_verification"):
            # A real interstitial is not a broken parser or a JS shell. Do
            # not use RSS, sitemap, cached detail refresh or a different browser
            # to continue this source in the same run. Prior valid pages
            # survive as ordinary verification leads, not delivered originals.
            msg="ACCESS_RESTRICTED: Phòng Kiểm tra - Pháp chế TP.HCM: website yêu cầu xác minh người dùng."
            staged=[{**it,"review_lead":True,"require_original_header":True,
                     "source_group":source.get("group","Địa phương"),
                     "reason":"Danh mục đã đọc trước trang yêu cầu xác minh; giữ để hậu kiểm.",
                     "verification_priority":55}
                    for it in items if it.get("school_law_catalogue") and it.get("link")]
            return {"items":[],"document_leads":staged,
                    "http_status":http_status,"pages":page_count,"duration":round(time.monotonic()-started,2),
                    "status":"Lỗi: ACCESS_RESTRICTED","error":msg,"primary_error":msg,
                    "primary_access_ok":False,"fallback_used":False,"feed_supplement_used":False,
                    "retrieval_method":"direct" if staged else "none","browser_attempted":browser_attempted,
                    "browser_status":browser_status,"primary_item_count":len(staged),
                    "listing_metrics":config.get("_listing_metrics",{}),"discovered_candidates":discovered_candidates}
        # A dedicated Google News RSS discovery source is accepted only after
        # redirects resolve to explicitly allowed official domains. Its feed
        # timestamp is provenance, never an issuance date.
        if urlsplit(base_url).hostname in {"news.google.com", "news.googleusercontent.com"}:
            for item in items:
                item["source_published_date"] = item.get("published_date")
                item["published_date"] = None
                item["date_source"] = "fallback_aggregator"
            document_leads.extend(rss_discovery_leads(items,config))
            items = _resolve_aggregator_links(session, items, config)

        # RSS aggregators supplement incomplete listings, not only completely
        # failed sources. Their publication dates remain provenance only.
        primary_item_count=len(items)
        feed_supplement_used=False
        feed_urls=list(config.get("fallback_feed_urls",[])[:3])
        # If the registered official portal is inaccessible or yields an empty
        # listing, try one host-restricted discovery feed automatically. This
        # avoids repeatedly retrying the same dead URL without changing the
        # source registry or treating Google News as the document publisher.
        if not config.get("source_validation_only") and (not items or not primary_access_ok or needs_quality_recovery(items,config)) and str(config.get("mode","auto")).lower() != "rss":
            automatic_feed=_automatic_official_feed_url(base_url)
            if automatic_feed and automatic_feed not in feed_urls and len(feed_urls)<3:
                feed_urls.append(automatic_feed)
        # A full list of navigation/news links is not a full document scan.
        # Reserve a small supplemental allowance without dropping original items.
        recovery=needs_quality_recovery(items,config)
        effective_max=max(max_items,len(items))+ (15 if recovery else 0)
        if feed_urls and len(items)<effective_max:
            # Give a failed portal a separate, bounded discovery budget rather
            # than letting HTTP/Chromium consume every fallback opportunity.
            reserve=max(0,min(20,int(config.get("fallback_reserved_seconds",0))))
            if (not primary_access_ok or recovery) and reserve and optional_budget_exhausted(config):
                config["_optional_deadline"]=time.monotonic()+reserve
                feed_urls=feed_urls[:1]
            feed_budget=min(15 if recovery else 60,effective_max-len(items))
            for feed_url in feed_urls:
                if optional_budget_exhausted(config):
                    break
                try:
                    response=fetch_response(session,feed_url,config)
                    fallback_items=parse_feed(response.content,feed_budget)
                    if fallback_items:
                        for item in fallback_items:
                            item["source_published_date"]=item.get("published_date")
                            item["published_date"]=None
                            item["date_source"]="fallback_aggregator"
                        resolver_config=dict(config)
                        # Every per-source fallback feed is constrained to the
                        # registered portal's official host unless an explicit
                        # broader allowlist was reviewed and configured.
                        if not resolver_config.get("allowed_final_domains"):
                            host=(urlsplit(base_url).hostname or "").lower().rstrip(".")
                            if host.startswith("www."):
                                host=host[4:]
                            if host and host not in {"news.google.com","news.googleusercontent.com"}:
                                resolver_config["allowed_final_domains"]=[host]
                        if feed_url==_automatic_official_feed_url(base_url):
                            host=(urlsplit(base_url).hostname or "").lower().rstrip(".")
                            if host.startswith("www."):
                                host=host[4:]
                            resolver_config["allowed_final_domains"]=[host] if host else []
                        document_leads.extend(rss_discovery_leads(fallback_items,resolver_config))
                        fallback_items=_resolve_aggregator_links(session,fallback_items,resolver_config)
                        if fallback_items:
                            items.extend(fallback_items)
                            if primary_item_count:
                                feed_supplement_used=True
                            else:
                                fallback_used=True
                            feed_budget=max(0,min(15 if recovery else 60,effective_max-len(items)))
                            if feed_budget<=0:
                                break
                except SourceFetchError as exc:
                    errors.append(f"Fallback {exc.kind}: {exc}")
        # Only explicitly configured strict-attachment news sources may use
        # sitemap leads. They still pass the normal deep-file/date checks.
        if (config.get("sitemap_path_regex") and config.get("deep_document_discovery")
                and (config.get("require_document_attachment") or config.get("sitemap_article_only")) and not optional_budget_exhausted(config)):
            from .sitemap_discovery import discover
            sitemap_deadline=min(config.get("_optional_deadline",float("inf")),time.monotonic()+12)
            try:
                sitemap_rows,sitemap_errors=discover(session,base_url,config,sitemap_deadline)
                existing={canonicalize_url(x.get("link","")) for x in items}
                extra=[x for x in sitemap_rows if x["link"] not in existing]
                if config.get("sitemap_article_only"):
                    from .deep_document_discovery import is_article
                    extra=[x for x in extra if is_article(x["link"])]
                    for x in extra: x["_sitemap_attachment_only"]=True
                items.extend(extra)
                if extra and not primary_access_ok:
                    retrieval_method="sitemap"
                config["_sitemap_metrics"]={"attempted":1,"leads":len(extra),"errors":len(sitemap_errors),**config.get("_sitemap_probe",{})}
                print(f"[SITEMAP] {source.get('name',base_url)}: {len(extra)} URL bổ sung, {len(sitemap_errors)} lỗi.")
            except Exception as exc:
                config["_sitemap_metrics"]={"attempted":1,"leads":0,"errors":1}
                print(f"[SITEMAP] {source.get('name',base_url)}: {type(exc).__name__}; giữ kết quả nguồn chính.")
        if config.get("sitemap_path_regex") and not config.get("_sitemap_metrics"):
            config["_sitemap_metrics"]={"attempted":0,"leads":0,"errors":0,"deferred":1}
        if config.get("provincial_mirror_discovery"):
            existing_links={canonicalize_url(r.get("link","")) for r in items}
            items.extend(r for u,r in config.get("_mirror_detail_items",{}).items() if u not in existing_links)
        # Deduplicate identical listing/RSS/Sitemap URLs before spending detail
        # and attachment budgets. Retain the best available evidence.
        items=_select_listing(items,len(items),config,prioritize=False)
        if config.get("scan_body_files"):
            from .deep_document_discovery import safe_public_url,is_article
            from datetime import date as calendar_date
            for hint in config.get("article_backfill",[]):
                url=safe_public_url(hint["link"],base_url,config["allowed_final_domains"])
                if url and is_article(url) and calendar_date.today().isoformat()<=hint["until"]:
                    items=[{"link":url,"title":hint["title"],"published_date":None}]+[x for x in items if x.get("link")!=url]
        # Some public catalogues spend minutes on optional article metadata
        # after their listings have already been collected. A post-listing
        # budget protects pagination and discovered leads, without changing
        # strict attachment checks or extending an existing source deadline.
        enrichment_budget=float(config.get("optional_enrichment_budget_seconds",0) or 0)
        if enrichment_budget>0 and not (config.get("require_document_attachment") or config.get("require_pdf_attachment")):
            config["_optional_deadline"]=min(config.get("_optional_deadline",float("inf")),time.monotonic()+enrichment_budget)
        if config.get("deep_document_discovery") and config.get("_deep_memory_source"):
            # Retain known monthly articles under their canonical listing, not
            # as separate crawlers of repeated sidebar/navigation links.
            from .source_urls import DANANG_POLICY_SOURCE, migrated_danang_policy_source, MOIT_ENVIRONMENT_SOURCE, MEDINET_BLUEZONE_LISTING
            if primary_access_ok and migrated_danang_policy_source(base_url)==DANANG_POLICY_SOURCE:
                from .source_discovery import danang_policy_article_seeds
                existing={canonicalize_url(row.get("link","")) for row in items}
                items.extend(row for row in danang_policy_article_seeds() if canonicalize_url(row["link"]) not in existing)
            from . import deep_article_memory as deep_memory
            from .deep_document_discovery import is_article
            memory_source=config["_deep_memory_source"]
            allowed=config.get("allowed_final_domains") or [urlsplit(base_url).hostname]
            leads=[x for x in items if is_article(x.get("link","")) and allowed_host(x.get("link",""),allowed)
                   and not (x.get("bvhttdl_catalogue") and x.get("structured_number_evidence") and x.get("structured_issue_date_evidence"))]
            seeds=[]
            from .source_urls import BVHTTDL_ROOT
            if primary_access_ok and base_url==memory_source==BVHTTDL_ROOT:
                from .source_discovery import bvhttdl_article_seeds
                current_urls={canonicalize_url(row.get("link","")) for row in items}
                seeds=[row for row in bvhttdl_article_seeds() if canonicalize_url(row["link"]) not in current_urls]
            if primary_access_ok and base_url.rstrip("/")==MOIT_ENVIRONMENT_SOURCE and memory_source.rstrip("/")==MOIT_ENVIRONMENT_SOURCE:
                from .source_discovery import moit_environment_article_seeds
                seeds=moit_environment_article_seeds()
            if primary_access_ok and base_url==MEDINET_BLUEZONE_LISTING and memory_source==MEDINET_BLUEZONE_LISTING:
                from .source_discovery import medinet_bluezone_article_seeds
                seeds=medinet_bluezone_article_seeds()
            from .source_urls import MEDINET_CATALOGUES
            if primary_access_ok and base_url==memory_source and base_url in MEDINET_CATALOGUES:
                from .source_discovery import medinet_catalogue_article_seeds
                seeds=list({row["link"]:row for row in seeds+medinet_catalogue_article_seeds(base_url)}.values())
            from .source_urls import SCHOOL_LAW_ROOT
            if primary_access_ok and base_url==memory_source==SCHOOL_LAW_ROOT:
                from .source_discovery import school_law_article_seeds
                current_urls={canonicalize_url(row.get("link","")) for row in items}
                seeds=list({row["link"]:row for row in seeds+school_law_article_seeds() if canonicalize_url(row["link"]) not in current_urls}.values())
            changes=deep_memory.register(memory_source,leads,seed_items=seeds) if seeds else deep_memory.register(memory_source,leads)
            excluded=[x["link"] for x in leads if x.get("_deep_change")]
            # Current structured ministry rows already expose their own files;
            # do not spend historical slots reloading those detail pages.
            excluded.extend(x["link"] for x in items if x.get("bvhttdl_catalogue")
                            and x.get("structured_number_evidence") and x.get("structured_issue_date_evidence"))
            retries=deep_memory.due(memory_source,limit=3,exclude=excluded)
            refresh=deep_memory.refresh_due(memory_source,leads,limit=1)
            # No live listing/feed/sitemap evidence, and an explicit initial
            # connection failure on this exact origin. Probe a due old detail
            # once; only a second independently observed transport failure
            # can defer additional same-origin history within this source.
            from .scan_budget import exact_origin, transport_failure
            if not items and not document_leads and not fallback_used and not primary_access_ok:
                if transport_failure({"url":base_url},{"primary_access_ok":False,
                        "http_status":http_status,"primary_error":"; ".join(primary_errors),
                        "browser_status":browser_status}):
                    config["_failed_listing_origin"]=exact_origin({"url":base_url})
            # One periodic article revisit receives a slot before the old backlog.
            items=deep_memory.prioritize(items,refresh+retries)
            if refresh:
                print(f"[ATTACHMENT-RECHECK] {source.get('name',base_url)}: {len(refresh)} bài kiểm tra lại.")
            print(f"[LISTING-CHANGE] {source.get('name',base_url)}: {changes}")
        if items and (config.get("detail_metadata_enrichment") or config.get("require_pdf_attachment") or config.get("require_document_attachment")):
            before=len(items)
            items=enrich_items_from_detail(session,items,base_url,config)
            if config.get("_deep_transport_deferred"):
                print(f"[DEEP-TRANSPORT-DEFER] {source.get('name',base_url)}: {config['_deep_transport_deferred']} hồ sơ cũ giữ nguyên lịch hậu kiểm; lỗi kết nối cùng máy chủ.")
            items=[item for item in items if not item.get("_deep_parent") and not item.get("_sitemap_attachment_only")]
            enriched=sum(1 for item in items if item.get("metadata_extracted_from")=="detail_page")
            pdf_found=sum(1 for item in items if item.get("pdf_url"))
            if enriched or config.get("require_pdf_attachment"):
                print(f"[DETAIL-METADATA] {source.get('name',base_url)}: bổ sung metadata {enriched}/{before}; tìm thấy PDF {pdf_found}/{before}.")

        document_leads.extend(config.get("_central_announcement_reviews",[]))
        # Never deliver an unverified ministry consolidated or dispatch reference from HTML,
        # browser, RSS or a deferred detail. Preserve it for the same strict
        # original-file review instead of creating an alias row in Sheets.
        from .mst_consolidated import review_lead as mst_review_lead
        from .official_subject_original import review_lead as subject_review_lead
        held=[]
        remaining=[]
        for item in items:
            lead=mst_review_lead(item,source) or subject_review_lead(item,source)
            if lead:
                held.append(lead)
            else:
                remaining.append(item)
        if held:
            document_leads.extend(held)
            errors.append(f"OFFICIAL_ORIGINAL_PENDING: {len(held)} hồ sơ nguồn chính thức chờ bản gốc.")
            items=remaining
        # Preserve discovery evidence independently of the strict attachment gate.
        # A rejected file must not erase the number or public source page.
        from .pdf_completion import discovery_pdf_lead
        for item in items:
            lead=discovery_pdf_lead(item)
            if lead:
                document_leads.append(lead)
        document_leads=document_leads[:max_items]
        pdf_missing_count=0
        attachment_missing_count=0
        access_review=[{"title":it.get("title","")[:180],"url":it.get("source_url") or it.get("link",""),"status":it.get("detail_access_status"),"error":it.get("detail_access_error","")} for it in items if it.get("detail_access_status")][:15]
        header_verified_count=0
        if config.get("parser")=="party_fulltext":
            unverified=[item for item in items if item.get("metadata_extracted_from")!="official_party_fulltext"]
            if unverified:
                config["_party_fulltext_unverified"]=len(unverified)
                errors.append(f"PARTY_FULLTEXT_UNVERIFIED: {len(unverified)} bài chưa xác minh toàn văn; tiếp tục đối chiếu.")
            items=[item for item in items if item.get("metadata_extracted_from")=="official_party_fulltext"]
        if config.get("require_document_attachment"):
            from .dispatch_lane import dispatch_review_lead, opaque_pdf_review_lead
            opaque_count=0
            eligible=[]
            header_checks=0
            header_limit=max(0,min(int(config.get('max_header_checks',30)),80))
            attachment_domains=config.get("attachment_allowed_domains") or config.get("pdf_allowed_domains") or [urlsplit(base_url).hostname]
            for item in items:
                candidates=item.get("attachment_candidates") or []
                own=reconcile_listing_number(item.get("title",""),item.get("doc_number"))
                # A dedicated legal catalog row with its own number and issue
                # date is evidence of discovery, even without a downloaded file.
                # Only explicitly configured catalog sources may use this path.
                page=item.get("source_url") or item.get("link","")
                structured = (config.get("discover_structured_document_first") and item.get("structured_number_evidence") and item.get("structured_issue_date_evidence")
                              and (not item.get("bvhttdl_catalogue") or item.get("structured_agency_evidence")))
                catalog = bool(item.get("catalog_number_evidence") and catalog_document_number(item.get("title",""),page,config))
                if (structured or catalog) and own and allowed_host(page, config.get("allowed_final_domains") or attachment_domains) and not urlsplit(page).path.lower().endswith(FILE_SUFFIXES):
                    from .normalizer import parse_date
                    if (catalog or parse_date(item.get("issue_date"))) and (document_type_from_number(own) or item.get("doc_type")):
                        item["doc_number"]=canonical_number(own)
                        item["doc_type"]=document_type_from_number(own) or item.get("doc_type")
                        item["attachment_status"]="Chưa xác minh tệp; hậu kiểm thủ công"
                        item.pop("pdf_url",None)
                        item.pop("attachment_url",None)
                        item["link"]=page
                        attachment_missing_count+=1
                        eligible.append(item)
                        if len(access_review)<15:
                            access_review.append({"title":item.get("title","")[:180],"url":page,"status":"attachment_unverified","error":"ATTACHMENT_DEFERRED_DISCOVERY_FIRST"})
                        continue
                non_original=False
                from .pdf_file_roles import is_supplement_pdf
                for candidate in candidates[:5]:
                    if is_supplement_pdf(candidate["url"]):
                        # Keep separate attachments discoverable, but never
                        # promote their cited serial to a main-document link.
                        continue
                    if optional_budget_exhausted(config):
                        break
                    if own and candidate.get("number") and candidate["number"]!=own:
                        continue
                    verified,kind,error=verify_document_attachment(session,candidate["url"],attachment_domains,config,allow_scan=candidate.get("scan",False))
                    if not verified:
                        if len(access_review)<15:
                            access_review.append({"title":item.get("title","")[:180],"url":item.get("source_url") or item.get("link",""),"status":"access_restricted" if error in {"ATTACHMENT_HTTP_401","ATTACHMENT_HTTP_403","ATTACHMENT_HTTP_407","ATTACHMENT_HTTP_429"} else "attachment_unverified","error":error})
                        errors.append(f"{error}: tệp đính kèm chưa xác minh")
                        continue
                    number=canonical_number(own or candidate.get("number",""))
                    header={}
                    if header_checks<header_limit and kind in {"pdf","docx","jpeg","png","tiff"}:
                        header_checks+=1
                        header=fetch_document_header(session,verified,kind,attachment_domains,config)
                        from .document_header import non_instrument_kind, NON_INSTRUMENT_ERRORS
                        reference_kind=non_instrument_kind(header,config.get("_header_error",""))
                        if reference_kind:
                            non_original=True
                            if len(access_review)<15:
                                access_review.append({"title":item.get("title","")[:180],"url":verified,"status":"not_original","error":NON_INSTRUMENT_ERRORS[reference_kind],"non_instrument":reference_kind})
                            continue
                        if config.get("_header_error")=="ATTACHMENT_HEADER_SIGNED_SERIAL_CONFLICT":
                            errors.append("ATTACHMENT_HEADER_SIGNED_SERIAL_CONFLICT")
                            if opaque_count<3:
                                lead=opaque_pdf_review_lead(item,verified,source)
                                if lead:
                                    document_leads.append(lead)
                                    opaque_count+=1
                            if len(access_review)<15:
                                access_review.append({"title":item.get("title","")[:180],"url":verified,"status":"attachment_unverified","error":"ATTACHMENT_HEADER_SIGNED_SERIAL_CONFLICT"})
                            continue
                    if config.get("parser")=="ninhbinh_hdnd":
                        from .ninhbinh_hdnd import verified_ninhbinh_header, AGENCY
                        if not verified_ninhbinh_header(item,header,verified):
                            errors.append("NINHBINH_HEADER_UNVERIFIED: số hiệu/ngày/cơ quan chưa khớp")
                            continue
                        item["catalogue_issue_date"]=item["issue_date"]
                        header["agency"]=AGENCY
                        header["title"]=item["title"]
                    if item.get("bvhttdl_catalogue"):
                        from .bvhttdl import header_agrees
                        if not header_agrees(item,header):
                            errors.append("BVHTTDL_HEADER_UNVERIFIED: số hiệu/ngày/cơ quan chưa khớp")
                            continue
                    if config.get("public_document_catalog")=="lamdong_gazette":
                        from .normalizer import parse_date
                        # The numbered file is accepted only after its own first-page
                        # number, date and provincial issuing authority agree.
                        listed=parse_date(item.get("issue_date"))
                        actual_day=parse_date(header.get("issue_date"))
                        body="Chủ tịch UBND" if number.endswith("-CTUBND") else "HĐND" if number.endswith("-HĐND") else "UBND"
                        expected_body=(r"Chủ tịch\s+(?:UBND|Ủy ban nhân dân)" if body=="Chủ tịch UBND" else
                                       r"(?:HĐND|Hội đồng nhân dân)" if body=="HĐND" else r"(?:UBND|Ủy ban nhân dân)")
                        if (not header or not listed or not actual_day or listed.date()!=actual_day.date()
                                or not re.fullmatch(expected_body+r"\s+tỉnh\s+Lâm Đồng",clean_title(header.get("agency")),re.I)):
                            errors.append("GAZETTE_HEADER_UNVERIFIED: số hiệu/ngày/cơ quan chưa khớp")
                            continue
                        header["agency"]=f"{body} tỉnh Lâm Đồng"
                        header["title"]=item["title"]  # Preserve the own numbered Gazette heading.
                    if header:
                        header_verified_count+=1
                        actual=header["doc_number"]
                        if number and actual!=number:
                            if config.get("parser")=="dien_bien":
                                from .dien_bien import verified_collective_to_chair
                                corrected=verified_collective_to_chair(item,header,verified,number)
                            else:
                                corrected=False
                            if not corrected:
                                errors.append("ATTACHMENT_NUMBER_MISMATCH: "+number+" != "+actual)
                                continue
                            item["catalogue_number"]=number
                            item["catalogue_issue_date"]=item.get("issue_date")
                            item["attachment_identity_reconciled"]="dien_bien_chair_catalogue_label"
                            print(f"[DIEN-BIEN-CHAIR] {number} -> {actual}: ngày, trích yếu và cơ quan trên tệp gốc khớp.")
                        number=actual
                        item.update(header)
                        item["date_source"]="document_first_page"
                    if config.get("strict_attachment_identity") and not header and (not own or canonical_number(candidate.get("number",""))!=canonical_number(own)):
                        errors.append("ATTACHMENT_IDENTITY_UNVERIFIED: tệp chưa chứng minh cùng số hiệu")
                        if kind=="pdf" and not header and opaque_count<3:
                            lead=opaque_pdf_review_lead(item,verified,source)
                            if lead:
                                document_leads.append(lead)
                                opaque_count+=1
                        if len(access_review)<15:
                            access_review.append({"title":item.get("title","")[:180],"url":verified,"status":"attachment_unverified","error":"ATTACHMENT_IDENTITY_UNVERIFIED"})
                        continue
                    if not number:
                        # Keep an ambiguous file out of the verified document output.
                        if kind=="pdf" and not header and opaque_count<3:
                            lead=opaque_pdf_review_lead(item,verified,source)
                            if lead:
                                document_leads.append(lead)
                                opaque_count+=1
                        continue
                    label=re.sub(r"^(?:toàn văn|tải về(?: file)?|download)\s*[:：\-–]?\s*","",candidate.get("label",""),flags=re.I)
                    label_type,label_number=extract_doc_info(label)
                    if not header.get("title") and label_type and canonical_number(label_number)==number and len(label)>len(item.get("title","")):
                        item["title"]=label
                    item["doc_number"]=number
                    item["doc_type"]=header.get("doc_type") or document_type_from_number(number) or item.get("doc_type") or label_type
                    if item.get("_direct_attachment_lead") and header and not header.get("title"):
                        item["title"]=f"{item.get('doc_type') or 'Văn bản'} {number}"
                    item["source_url"]=item.get("source_url") or item.get("link","")
                    item["attachment_url"]=verified
                    item["attachment_kind"]=kind
                    item["link"]=verified
                    if kind=="pdf": item["pdf_url"]=verified
                    eligible.append(item)
                    break
                else:
                    attachment_missing_count+=1
                    # Keep a public legal database page when the attachment
                    # requires a subscription; do not claim file verification.
                    page=item.get("source_url") or item.get("link","")
                    host=(urlsplit(page).hostname or "").lower()
                    if not non_original and config.get("allow_document_page_without_attachment") and allowed_host(page,attachment_domains) and own and ("/van-ban/" in urlsplit(page).path or (host.endswith("luatvietnam.vn") and re.search(r"-d[12]\.html$",urlsplit(page).path))):
                        item["doc_number"]=canonical_number(own)
                        item["doc_type"]=document_type_from_number(item["doc_number"]) or item.get("doc_type")
                        item["attachment_status"]="Chưa xác minh tệp; kiểm tra trang văn bản"
                        # Never export a stale/unverified attachment URL as the document.
                        for field in ("pdf_url","attachment_url","attachment_kind"):
                            item.pop(field,None)
                        item["link"]=page
                        eligible.append(item)
                # A budget break is not a negative discovery result.
                if not any(existing is item for existing in eligible):
                    lead=dispatch_review_lead(item,source)
                    if lead and not any(x.get("link")==lead["link"] and x.get("review_lead") for x in document_leads):
                        document_leads.append(lead)
            items=eligible
            print(f"[ATTACHMENT-GATE] {source.get('name',base_url)}: giữ {len(items)} mục có tệp; {attachment_missing_count} mục chưa xác minh được tệp.")
        elif config.get("require_pdf_attachment"):
            eligible=[]
            for item in items:
                pdf_url=item.get("pdf_url","")
                if not pdf_url and urlsplit(item.get("link","")).path.lower().endswith(".pdf"):
                    pdf_url=canonicalize_url(item.get("link",""))
                    item["pdf_url"]=pdf_url
                    item["source_url"]=item.get("link","")
                if pdf_url and not optional_budget_exhausted(config):
                    allowed_pdf=config.get("pdf_allowed_domains") or [urlsplit(base_url).hostname]
                    verified_pdf,pdf_error=verify_pdf_attachment(session,pdf_url,allowed_pdf,config)
                    if verified_pdf:
                        item["source_url"]=item.get("source_url") or item.get("link","")
                        item["pdf_url"]=verified_pdf
                        item["link"]=verified_pdf
                        eligible.append(item)
                        continue
                    item["pdf_verification_error"]=pdf_error
                    errors.append(f"{pdf_error}: PDF chưa xác minh được")
                pdf_missing_count+=1
            items=eligible
            print(f"[PDF-GATE] {source.get('name',base_url)}: giữ {len(items)} mục có PDF; loại {pdf_missing_count} bài không có tệp PDF.")

        if config.get("provincial_mirror_discovery"):
            from .provincial_mirrors import review_lead, provincial_host, STORAGE, mirror_public_file
            from .deep_document_discovery import inspect_candidates
            # A couple of direct links get immediate header checks if time remains.
            # Every other discovered link is persisted in the separate review queue.
            candidates=list(config.get("_mirror_listing_candidates",{}).values())
            candidates.sort(key=lambda r:not bool(issuer_from_document_number(r.get("number"))))
            known={r.get("attachment_url") or r.get("link") for r in config.get("_deep_items",[])}
            candidates=[r for r in candidates if r["url"] not in known]
            limit=max(0,min(4,int(config.get("mirror_immediate_checks",2))))
            immediate=candidates[:limit]
            if immediate and not optional_budget_exhausted(config):
                domains=[provincial_host(base_url),STORAGE]
                rows,review,count=inspect_candidates(session,immediate,base_url,domains,config,lambda: optional_budget_exhausted(config))
                # The direct-listing path must remain scoped to recognised public mirrors after redirects.
                config.setdefault("_deep_items",[]).extend(r for r in rows if mirror_public_file(r.get("attachment_url")))
                config.setdefault("_deep_review",[]).extend(review)
                config["_deep_count"]=config.get("_deep_count",0)+count
                deferred=candidates[limit:]
            else:
                deferred=candidates
            for candidate in deferred:
                lead=review_lead(candidate,source)
                if lead:
                    document_leads.append(lead)
            print(f"[PROVINCIAL-MIRROR] {source.get('name',base_url)}: {len(candidates)} tệp danh mục | {len(deferred)} chuyển hậu kiểm.")
        if config.get("deep_document_discovery") or config.get("_deep_count"):
            deep_rows=config.get("_deep_items",[])
            deep_review=config.get("_deep_review",[])
            # Deep rows already passed individual signature and header checks.
            items=deep_rows+items
            access_review.extend(deep_review)
            if not config.get("provincial_mirror_discovery"):
                from .deep_document_discovery import safe_public_url
                for pending in deep_review:
                    page=pending.get("article_url") or base_url
                    domains=[urlsplit(base_url).hostname,"storage-vnportal.vnpt.vn","media.vietnamplus.vn",*(config.get("deep_attachment_domains") or []),*(config.get("attachment_allowed_domains") or []),*(config.get("allowed_final_domains") or [])]
                    file=safe_public_url(pending.get("url",""),page,[d for d in domains if d])
                    if not file or not urlsplit(file).path.lower().endswith((".pdf",".docx")):
                        continue
                    if pending.get("doc_type")=="Dự thảo" or pending.get("non_instrument"): continue
                    document_leads.append({"link":file,"title":pending.get("title") or "Tệp chờ xác minh",
                        "review_lead":True,"deep_file":True,"require_original_header":True,
                        "doc_number":pending.get("doc_number",""),"discovery_article_url":page,
                        "deep_number_conflict":pending.get("error") in {"DEEP_CONFLICTING_LABELS","DEEP_NUMBER_MISMATCH"},
                        "verification_priority":55,"discovery_error":pending.get("error",""),
                        **({"daklak_catalogue":True,"catalogue_issue_date":pending["catalogue_issue_date"]} if pending.get("daklak_catalogue") else {}),
                        **({"angiang_catalogue":True,"catalogue_issue_date":pending["catalogue_issue_date"],
                           "catalogue_agency":pending["catalogue_agency"]} if pending.get("angiang_catalogue") else {})})
            if config.get("provincial_mirror_discovery"):
                # Previously these records existed only in the article cache/access report.
                from .provincial_mirrors import review_lead
                for pending in deep_review:
                    lead=review_lead(pending,source) if not pending.get("non_instrument") else None
                    if lead:
                        document_leads.append(lead)
                unique={}
                ordinary=[]
                for lead in document_leads:
                    if lead.get("provincial_mirror"):
                        old=unique.get(lead["link"])
                        if not old or (not old.get("doc_number") and lead.get("doc_number")):
                            unique[lead["link"]]=lead
                    else:
                        ordinary.append(lead)
                document_leads=ordinary+list(unique.values())
            header_verified_count+=len(deep_rows)
            unresolved_deep=[row for row in deep_review if not row.get("non_instrument")]
            attachment_missing_count+=len(unresolved_deep)
            if unresolved_deep:
                errors.append(f"DEEP_PENDING: {len(unresolved_deep)} tệp cần hậu kiểm")
            if len(unresolved_deep)!=len(deep_review):
                print(f"[DEEP-NON-INSTRUMENT] {len(deep_review)-len(unresolved_deep)} tệp chỉ là tài liệu tham chiếu.")
            print(f"[DEEP-SOURCE] {source.get('name',base_url)}: {config.get('_deep_count',0)} ứng viên | {len(deep_rows)} xác minh | {len(deep_review)} chờ | {config.get('_deep_cache_hits',0)} cache.")
            if config.get("_deep_memory_source"):
                from .deep_article_memory import stats
                print(f"[DEEP-QUEUE] {source.get('name',base_url)}: {stats(config['_deep_memory_source'])}")
        if access_review:
            print(f"[ACCESS-REVIEW] {source.get('name',base_url)}: {len(access_review)} mục cần kiểm tra quyền tải hoặc lỗi tệp.")
        if header_verified_count:
            print(f"[HEADER-VERIFIED] {source.get('name',base_url)}: {header_verified_count} trang đầu đọc được thông tin.")
        if config.get("_optional_budget_exhausted"):
            # Keep the actual primary failure first; a budget warning is not an access error.
            errors.append("OPTIONAL_BUDGET: Tạm dừng hậu kiểm hoặc RSS bổ sung; cần đối chiếu độ bao phủ.")
        final_items=_select_listing(items,effective_max if config.get("quality_recovery") else max_items,config)
        if final_items:
            from .scan_budget import failed_historical_retries_only
            replay_only=failed_historical_retries_only({"url":base_url},
                {"items":final_items,"primary_item_count":primary_item_count,
                 "document_leads":document_leads,"fallback_used":fallback_used})
            status=(
                "Lỗi: nguồn chính; hậu kiểm chưa truy cập" if replay_only and not primary_access_ok else
                "Hoạt động + RSS bổ sung" if feed_supplement_used else
                ("Dự phòng hoạt động; nguồn chính lỗi" if fallback_used and not primary_access_ok else
                 ("Hoạt động (dự phòng)" if fallback_used else "Hoạt động"))
            )
            return {"items":final_items,"status":status,"http_status":http_status,"pages":page_count,
                    "duration":round(time.monotonic()-started,2),"listing_metrics":config.get("_listing_metrics",{}),"sitemap_metrics":config.get("_sitemap_metrics",{}),"error":"; ".join(errors)[:500],
                    "fallback_used":fallback_used,"feed_supplement_used":feed_supplement_used,
                    "primary_access_ok":bool(primary_access_ok and not primary_errors),
                    "primary_error":"; ".join(primary_errors)[:350],"primary_transport":primary_transport,
                    "primary_item_count":primary_item_count,"deep_transport_deferred":config.get("_deep_transport_deferred",0),"pdf_missing_count":pdf_missing_count,"attachment_missing_count":attachment_missing_count,"access_review":access_review,"header_verified_count":header_verified_count,
                    "discovered_candidates":discovered_candidates,"document_leads":document_leads,
                    "retrieval_method":(
                        "direct+aggregator" if feed_supplement_used else ("aggregator" if fallback_used else retrieval_method)
                    ),"browser_attempted":browser_attempted,"browser_status":browser_status}
        if attachment_missing_count or config.get("_deep_review"):
            return {"items":[],"status":"Đã truy cập, chưa xác minh được tệp văn bản","http_status":http_status,
                    "pages":page_count,"duration":round(time.monotonic()-started,2),"listing_metrics":config.get("_listing_metrics",{}),"sitemap_metrics":config.get("_sitemap_metrics",{}),
                    "error":"; ".join(errors)[:500],"fallback_used":fallback_used,
                    "attachment_missing_count":attachment_missing_count,"access_review":access_review,"header_verified_count":header_verified_count,
                    "primary_access_ok":bool(primary_access_ok and not primary_errors),
                    "primary_error":"; ".join(primary_errors)[:350],"primary_transport":primary_transport,
                    "retrieval_method":retrieval_method,"browser_attempted":browser_attempted,
                    "browser_status":browser_status,"discovered_candidates":discovered_candidates,"document_leads":document_leads}
        if pdf_missing_count:
            return {"items":[],"status":"Đã truy cập, không có tệp PDF hợp lệ","http_status":http_status,
                    "pages":page_count,"duration":round(time.monotonic()-started,2),"listing_metrics":config.get("_listing_metrics",{}),"sitemap_metrics":config.get("_sitemap_metrics",{}),
                    "error":"","fallback_used":fallback_used,"pdf_missing_count":pdf_missing_count,
                    "primary_access_ok":bool(primary_access_ok and not primary_errors),
                    "primary_error":"; ".join(primary_errors)[:350],"primary_transport":primary_transport,
                    "retrieval_method":retrieval_method,"browser_attempted":browser_attempted,
                    "browser_status":browser_status,"discovered_candidates":discovered_candidates,"document_leads":document_leads}
        # A supplemental feed failure must not relabel a successfully accessed primary page.
        if errors and primary_access_ok and not primary_errors:
            # Preserve the established empty-list status for ordinary feed failures;
            # distinguish an attempted browser or exhausted optional budget.
            coverage_status=("Đã truy cập, cần hậu kiểm độ bao phủ" if browser_attempted or config.get("_optional_budget_exhausted") or config.get("_party_fulltext_unverified") else "Đã truy cập, chưa tìm thấy mục")
            return {"items":[],"status":coverage_status,"http_status":http_status,"pages":page_count,
                    "duration":round(time.monotonic()-started,2),"listing_metrics":config.get("_listing_metrics",{}),"sitemap_metrics":config.get("_sitemap_metrics",{}),"error":"; ".join(errors)[:500],"fallback_used":False,
                    "primary_access_ok":True,"primary_error":"","retrieval_method":retrieval_method,
                    "browser_attempted":browser_attempted,"browser_status":browser_status,"discovered_candidates":discovered_candidates,"document_leads":document_leads}
        if errors:
            primary_kind=(primary_errors[0] if primary_errors else errors[0]).split(":",1)[0]
            return {"items":[],"status":f"Lỗi: {primary_kind}"[:45],"http_status":http_status,"pages":page_count,
                    "duration":round(time.monotonic()-started,2),"listing_metrics":config.get("_listing_metrics",{}),"sitemap_metrics":config.get("_sitemap_metrics",{}),"error":"; ".join(errors)[:500],"fallback_used":False,
                    "primary_access_ok":False,"primary_error":"; ".join(primary_errors)[:350],"primary_transport":primary_transport,
                    "primary_item_count":primary_item_count,
                    "retrieval_method":"none","browser_attempted":browser_attempted,"browser_status":browser_status,
                    "discovered_candidates":discovered_candidates,"document_leads":document_leads}
        return {"items":[],"status":"Đã truy cập, chưa tìm thấy mục","http_status":http_status,"pages":page_count,
                "duration":round(time.monotonic()-started,2),"listing_metrics":config.get("_listing_metrics",{}),"sitemap_metrics":config.get("_sitemap_metrics",{}),"error":"","fallback_used":False,
                "primary_access_ok":bool(primary_access_ok and not primary_errors),"primary_error":"; ".join(primary_errors)[:350],"primary_transport":primary_transport,
                "retrieval_method":retrieval_method,"browser_attempted":browser_attempted,"browser_status":browser_status,
                "discovered_candidates":discovered_candidates,"document_leads":document_leads}
    except Exception as exc:
        return {"items":[],"status":f"Lỗi: {type(exc).__name__}"[:45],"http_status":http_status,"pages":page_count,
                "duration":round(time.monotonic()-started,2),"listing_metrics":config.get("_listing_metrics",{}),"sitemap_metrics":config.get("_sitemap_metrics",{}),"error":str(exc)[:500],"fallback_used":fallback_used,
                "retrieval_method":"none","browser_attempted":browser_attempted,"browser_status":browser_status,
                "discovered_candidates":discovered_candidates,"document_leads":document_leads}
    finally: session.close()
