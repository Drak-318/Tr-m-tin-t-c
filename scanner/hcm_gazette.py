"""Scoped Công báo TP.HCM city-level catalogues and original-file review."""
import re
from datetime import datetime
from zoneinfo import ZoneInfo
from urllib.parse import urlsplit, urljoin, parse_qs
from .normalizer import clean_title, normalize_document_number, document_type_from_number, parse_date
from .deduplication import document_identity

HOST="congbao.hochiminhcity.gov.vn"
BASE="https://"+HOST+"/cong-bao/van-ban/"
HDND=BASE+"van-ban-phap-luat-thanh-pho/hoi-dong-nhan-dan-thanh-pho-ho-chi-minh/263?advance=True"
UBND=BASE+"van-ban-phap-luat-thanh-pho/uy-ban-nhan-dan-thanh-pho-ho-chi-minh/262?advance=True"
HEADERS=["Ngày ban hành","Trích yếu nội dung","Ngày hiệu lực"]
KINDS={"nghi-quyet":("Nghị quyết","NQ-HĐND","HĐND"),"quyet-dinh":("Quyết định","QĐ-UBND","UBND"),
       "chi-thi":("Chỉ thị","CT-UBND","UBND")}


def _parts(url):
    try:
        p=urlsplit(str(url or ""))
        if p.scheme=="https" and p.netloc==HOST and not p.fragment:
            return p
    except (TypeError,ValueError):
        pass
    return None


def listing_scope(url):
    p=_parts(url)
    if not p:
        return None
    body=next((b for root,b in ((HDND,"HĐND"),(UBND,"UBND")) if p.path==urlsplit(root).path),"")
    q=parse_qs(p.query,keep_blank_values=True)
    if not body or set(q)-{"advance","page"} or q.get("advance")!=["True"]:
        return None
    page=q.get("page",["1"])
    if len(page)!=1 or not re.fullmatch(r"[1-9]\d{0,3}",page[0]):
        return None
    return body,int(page[0])


def document_route(url):
    p=_parts(url)
    if not p or p.query:
        return None
    m=re.fullmatch(r"/cong-bao/van-ban/(nghi-quyet|quyet-dinh|chi-thi)/so/(\d{1,7})-(?:(20\d{2})-)?([a-z-]+)/ngay/(\d{2}-\d{2}-20\d{2})(?:/(noi-dung|tai-ve|so-do))?/(\d{1,9})",p.path)
    if not m:
        return None
    kind,suffix,body=KINDS[m[1]]
    if m[4]!=suffix.lower().replace("đ","d"):
        return None
    day=parse_date(m[5])
    if not day or (m[3] and m[3]!=str(day.year)):
        return None
    return {"doc_number":m[2]+("/"+m[3] if m[3] else "")+"/"+suffix,
            "issue_date":day.date().isoformat(),"doc_type":kind,"body":body,
            "id":m[7],"view":m[6] or "attributes"}


def _same_document(a,b):
    return bool(a and b and {k:v for k,v in a.items() if k!="view"}=={k:v for k,v in b.items() if k!="view"})


def catalogue_rows(soup,page_url,config=None):
    scope=listing_scope(page_url)
    table=soup.select_one("table.table_content")
    if not scope or table is None or [clean_title(x.get_text(" ",strip=True)) for x in table.find_all("th")]!=HEADERS:
        return None
    result=[]; skipped=0
    for row in table.find_all("tr"):
        cells=row.find_all("td",recursive=False)
        if not cells:
            continue
        if len(cells)!=3:
            skipped+=1
            continue
        a=cells[1].find("a",recursive=False)
        tag=cells[1].select_one(".doc_nav a.tag[href]")
        download=cells[1].select_one(".doc_nav a.download[href]")
        serial=a.find("span",recursive=False) if a else None
        if a is None or not a.get("href") or serial is None or tag is None or download is None:
            skipped+=1
            continue
        content=urljoin(page_url,a["href"])
        attributes=urljoin(page_url,tag["href"])
        file=urljoin(page_url,download["href"])
        route=document_route(attributes)
        content_route=document_route(content)
        file_route=document_route(file)
        day=parse_date(clean_title(cells[0].get_text(" ",strip=True)))
        heading=clean_title(serial.get_text(" ",strip=True))
        if (not route or route["view"]!="attributes" or route["body"]!=scope[0]
                or not _same_document(route,content_route) or content_route["view"]!="noi-dung"
                or not _same_document(route,file_route) or file_route["view"]!="tai-ve"
                or not day or day.date().isoformat()!=route["issue_date"]
                or not re.fullmatch(re.escape(route["doc_type"])+r"\s+(?:số\s*)?"+re.escape(route["doc_number"]),heading,re.I)):
            skipped+=1
            continue
        title=clean_title(a.get_text(" ",strip=True))
        result.append({"title":title,"link":attributes,"doc_number":route["doc_number"],
                       "doc_type":route["doc_type"],"agency":route["body"]+" Thành phố Hồ Chí Minh",
                       "issue_date":route["issue_date"],"published_date":None,
                       "structured_number_evidence":True,"structured_issue_date_evidence":True,
                       "structured_agency_evidence":True,"hcm_gazette_file":file})
    if config is not None:
        config["_hcm_unparsed"]=config.get("_hcm_unparsed",0)+skipped
    return result


def next_page(soup,page_url,today=None):
    scope=listing_scope(page_url)
    if scope is None:
        return None
    rows=catalogue_rows(soup,page_url)
    today=today or datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).date()
    if rows:
        dates=[parse_date(r["issue_date"]).date() for r in rows]
        # Pagination is chronological in the observed catalogue. Stop at a
        # fully observed older tail, but not out-of-order dates or unknown rows.
        table=soup.select_one("table.table_content")
        if len(rows)==sum(bool(x.find_all("td",recursive=False)) for x in table.find_all("tr")) and dates==sorted(dates,reverse=True) and (today-dates[-1]).days>60:
            return None
    for a in soup.find_all("a",href=True):
        if clean_title(a.get_text(" ",strip=True))!=">":
            continue
        u=urljoin(page_url,a["href"])
        if listing_scope(u)==(scope[0],scope[1]+1):
            return u
    return None


def review_lead(row,today=None):
    today=today or datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).date()
    day=parse_date(row.get("issue_date"))
    if not day or not 0<=(today-day.date()).days<=60:
        return None
    # Header must independently establish original city/serial/date. An
    # effective or publication date is never a substitute.
    return {"title":row["title"],"link":row["hcm_gazette_file"],"doc_number":row["doc_number"],
            "doc_type":row["doc_type"],"agency":row["agency"],"discovery_article_url":row["link"],
            "identity":document_identity(row["doc_number"],row["title"],row["agency"],row["hcm_gazette_file"],str(day.year)),
            "deep_file":True,"review_lead":True,"require_original_header":True,
            "gazette_catalogue":"hcm_public","catalogue_issue_date":row["issue_date"],
            "source_group":"Địa phương","verification_priority":96 if (today-day.date()).days>=55 else 88,
            "reason":"Công báo TP.HCM: đường dẫn tải công khai; chờ đối chiếu số hiệu, ngày và cơ quan trên trang đầu."}


def expiring_review_batch(rows,limit,today=None):
    """Reserve no more than half the caller's existing deep review budget.

    The caller has already applied retry timing and terminal-state filters.
    Only exact public catalogue routes approaching the existing 60-day
    cutoff qualify; catalogue dates set order, never establish eligibility
    for delivery without original-header proof.
    """
    today=today or datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).date()
    candidates=[]
    used=set()
    for row in rows:
        if (row.get("gazette_catalogue")!="hcm_public" or not row.get("deep_file")
                or not row.get("require_original_header") or row.get("exported_to_sheets")):
            continue
        link=row.get("link","")
        route=document_route(link)
        detail=document_route(row.get("discovery_article_url",""))
        if (not route or not detail or route["view"]!="tai-ve" or detail["view"]!="attributes"
                or not _same_document(route,detail) or row.get("doc_number")!=route["doc_number"]
                or row.get("catalogue_issue_date")!=route["issue_date"] or link in used):
            continue
        day=parse_date(route["issue_date"])
        if not day or not 55<=(today-day.date()).days<=60:
            continue
        used.add(link)
        candidates.append((route["issue_date"],row))
    candidates.sort(key=lambda pair:(pair[0],-int(pair[1].get("verification_priority") or 0),
                    int(pair[1].get("attempts") or 0),str(pair[1].get("first_seen") or ""),
                    pair[1]["link"]))
    return [row for _,row in candidates[:max(0,limit//2)]]

def parse_gazette_text(text):
    from .document_header import parse_header
    lines=(text or "").splitlines()
    # This exact printed Gazette banner precedes the instrument masthead and
    # digital-signing overlay. For this edition only, repair legacy font
    # encoding in the actual document below it, never use the Gazette date.
    banner=next((i for i,line in enumerate(lines[:12]) if re.search(r"CÔNG BÁO TP\.HCM/Số\s+\d+(?:\+\d+){0,4}/Ngày\s+\d{2}-\d{2}-20\d{2}",line)),None)
    if banner is not None:
        text="\n".join(lines[banner+1:]).translate(str.maketrans({"ð":"đ","Ð":"Đ","ñ":"đ","Ñ":"Đ"}))
    return parse_header(text)


def verified_header(row,header,url):
    route=document_route(url)
    detail=document_route(row.get("discovery_article_url",""))
    if (not route or not detail or route["view"]!="tai-ve" or detail["view"]!="attributes"
            or not _same_document(route,detail) or row.get("doc_number")!=route["doc_number"]
            or row.get("catalogue_issue_date")!=route["issue_date"] or not header.get("header_evidence")
            or header.get("doc_number")!=route["doc_number"] or header.get("issue_date")!=route["issue_date"]
            or header.get("doc_type")!=route["doc_type"] or not header.get("title")):
        return False
    body=r"(?:HĐND|Hội đồng nhân dân)" if route["body"]=="HĐND" else r"(?:UBND|Ủy ban nhân dân)"
    return bool(re.fullmatch(body+r"\s+thành phố\s+Hồ Chí Minh",clean_title(header.get("agency")),re.I))


def fetch_original(url):
    """One bounded complete public file request; no bypass or blind retry."""
    import time
    import requests
    import pymupdf
    from .document_header import cached_header_bytes
    route=document_route(url)
    if not route or route["view"]!="tai-ve":
        return {},"HCM_GAZETTE_FILE_OUTSIDE_CATALOGUE"
    cap=12*1024*1024
    deadline=time.monotonic()+35
    try:
        with requests.Session() as session:
            with session.get(url,stream=True,allow_redirects=False,timeout=(6,15),
                             headers={"Accept":"application/pdf,*/*","User-Agent":"Mozilla/5.0"}) as response:
                if response.status_code!=200:
                    return {},f"HCM_GAZETTE_FILE_HTTP_{response.status_code}"
                data=bytearray()
                for chunk in response.iter_content(65536):
                    if time.monotonic()>deadline:
                        return {},"HCM_GAZETTE_FILE_DEADLINE"
                    if len(data)+len(chunk)>cap:
                        return {},"HCM_GAZETTE_FILE_SIZE"
                    data.extend(chunk)
                if not data.lstrip().startswith(b"%PDF-") or b"%%EOF" not in data[-4096:]:
                    return {},"HCM_GAZETTE_FILE_INCOMPLETE"
                if not response.headers.get("Content-Encoding") and response.headers.get("Content-Length"):
                    if int(response.headers["Content-Length"])!=len(data):
                        return {},"HCM_GAZETTE_FILE_INCOMPLETE"
                with pymupdf.open(stream=bytes(data),filetype="pdf") as doc:
                    if not len(doc):
                        return {},"HCM_GAZETTE_FILE_INCOMPLETE"
                    text=doc[0].get_text("text",sort=True)
                header=parse_gazette_text(text)
                if not header and not re.search(r"CÔNG BÁO TP\.HCM/Số",text):
                    header=cached_header_bytes(bytes(data),"pdf",enable_ocr=True)
                return header or {}, "" if header.get("header_evidence") else "HCM_GAZETTE_HEADER_UNVERIFIED"
    except (requests.RequestException,ValueError,RuntimeError) as exc:
        return {},"HCM_GAZETTE_FILE_"+type(exc).__name__
