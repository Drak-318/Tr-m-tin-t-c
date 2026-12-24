"""Public Ninh Bình HĐND table with direct original-file leads.

The displayed list is discovery evidence, never a delivery receipt.
"""
import re
from urllib.parse import urlsplit, unquote
from bs4 import BeautifulSoup
from .normalizer import clean_title, extract_doc_info, normalize_document_number, parse_date

LIST_PATH="/van-ban-tai-lieu/Nghị quyết kỳ họp thứ bảy HĐND tỉnh"
FILE_HOST="file-hdnd.ninhbinh.gov.vn"
AGENCY="HĐND tỉnh Ninh Bình"

def parse_ninhbinh_hdnd(html, page_url):
    soup=BeautifulSoup(html,"html.parser")
    source=urlsplit(page_url)
    if source.hostname!="hdnd.ninhbinh.gov.vn" or unquote(source.path)!=LIST_PATH or source.query or source.username or source.password:
        return [],soup
    rows=[]
    for table in soup.find_all("table"):
        labels=[clean_title(t.get_text(" ",strip=True)) for t in table.select("thead th")]
        if labels!=["Số ký hiệu","Ngày ban hành","Trích yếu","Tải về"]:
            continue
        for tr in table.select("tbody tr"):
            cells=tr.find_all("td",recursive=False)
            if len(cells)!=4:
                continue
            cell_number=clean_title(cells[0].get_text(" ",strip=True))
            cell_match=re.fullmatch(r"Nghị quyết\s+(?:số\s*)?(\d+/20\d{2}/NQ-HĐND)",cell_number,re.I)
            number=normalize_document_number(cell_match.group(1)) if cell_match else ""
            title=clean_title(cells[2].get_text(" ",strip=True))
            kind,own=extract_doc_info(title)
            day=clean_title(cells[1].get_text(" ",strip=True))
            if (not re.fullmatch(r"\d+/20\d{2}/NQ-HĐND",number) or kind!="Nghị quyết"
                    or normalize_document_number(own)!=number
                    or not re.match(r"^Nghị quyết\s+(?:số\s*)?"+re.escape(number)+r"(?![\w/])",title,re.I)
                    or not parse_date(day)):
                continue
            files=[]
            for a in cells[3].select("a[download][href]"):
                target=a["href"].strip()
                u=urlsplit(target)
                if (u.scheme=="https" and u.netloc==FILE_HOST and not u.query and not u.fragment
                        and re.fullmatch(r"/cttpostdocument/\d+_[^/]+\.pdf",u.path,re.I)):
                    files.append(target)
            if len(set(files))!=1:
                continue
            url=files[0]
            rows.append({"title":title,"link":url,"doc_number":number,"doc_type":"Nghị quyết",
                         "issue_date":day,"published_date":None,"structured_number_evidence":True,
                         "structured_issue_date_evidence":True,
                         "_direct_attachment_lead":True,
                         "attachment_candidates":[{"url":url,"label":title,"number":number,"scan":False,"score":10}]})
    return rows,soup

def verified_ninhbinh_header(item,header,verified_url):
    """Only the actual PDF's own number, issue date and provincial authority qualify."""
    target=urlsplit(verified_url)
    listed=parse_date(item.get("issue_date"))
    actual=parse_date(header.get("issue_date"))
    return bool(target.scheme=="https" and target.netloc==FILE_HOST
        and re.fullmatch(r"/cttpostdocument/\d+_[^/]+\.pdf",target.path,re.I)
        and not target.query and not target.fragment
        and header.get("doc_number")==item.get("doc_number")
        and header.get("header_evidence")
        and listed and actual and abs((listed.date()-actual.date()).days)<=1
        and re.fullmatch(r"(?:HĐND|Hội đồng nhân dân)\s+tỉnh\s+Ninh Bình",clean_title(header.get("agency")),re.I))

def ninhbinh_review_lead(item, source):
    """Durable unverified lead from the exact public list; no date or PDF receipt."""
    from .normalizer import is_too_old, document_identity
    number=item.get("doc_number","")
    title=clean_title(item.get("title",""))
    link=item.get("link","")
    target=urlsplit(link)
    page=urlsplit(source.get("url",""))
    listed=parse_date(item.get("issue_date"))
    kind,own=extract_doc_info(title)
    if (page.scheme!="https" or page.netloc!="hdnd.ninhbinh.gov.vn" or unquote(page.path)!=LIST_PATH
            or page.query or page.fragment or target.scheme!="https" or target.netloc!=FILE_HOST
            or target.query or target.fragment or not re.fullmatch(r"/cttpostdocument/\d+_[^/]+\.pdf",target.path,re.I)
            or not re.fullmatch(r"\d+/20\d{2}/NQ-HĐND",number) or kind!="Nghị quyết"
            or normalize_document_number(own)!=number or not item.get("structured_number_evidence")
            or not item.get("structured_issue_date_evidence") or not listed
            or is_too_old(title,number,60,None,issue_date=item.get("issue_date"))):
        return None
    return {"title":title,"link":link,"doc_number":number,"doc_type":"Nghị quyết",
            "agency":AGENCY,"identity":document_identity(number,title,AGENCY,link),
            "source_group":"Địa phương","discovery_article_url":source["url"],
            "catalogue_issue_date":listed.strftime("%Y-%m-%d"),"ninhbinh_catalogue":True,
            "review_lead":True,"deep_file":True,"require_original_header":True,
            "verification_priority":80,"reason":"Danh mục HĐND Ninh Bình: chờ đối chiếu trang đầu PDF gốc."}

def fetch_ninhbinh_original(url):
    """Verify signature and header from ONE bounded full request; never reuse a partial GET.

    No redirects, retry loops, or stale audit acceptance here. The persistent
    review queue handles retries, and the exact reviewed SHA is recognized
    only after current complete bytes arrive.
    """
    import time
    import requests
    from .collectors import HEADERS
    from .document_header import cached_header_bytes
    target=urlsplit(url)
    if (target.scheme!="https" or target.netloc!=FILE_HOST or target.query or target.fragment
            or not re.fullmatch(r"/cttpostdocument/\d+_[^/]+\.pdf",target.path,re.I)):
        return {},"NINHBINH_FILE_OUTSIDE_CATALOGUE"
    cap=12*1024*1024
    deadline=time.monotonic()+50
    try:
        # requests.Session defaults to no HTTP retries. Do not turn a 403/429
        # into additional requests, and let unrelated sources finish.
        with requests.Session() as session:
            session.headers.update(HEADERS)
            with session.get(url,stream=True,allow_redirects=False,timeout=(8,25),headers={"Accept":"application/pdf,*/*"}) as response:
                if response.status_code!=200:
                    return {},f"NINHBINH_FILE_HTTP_{response.status_code}"
                data=bytearray()
                for chunk in response.iter_content(65536):
                    if time.monotonic()>deadline:
                        return {},"NINHBINH_FILE_DEADLINE"
                    if len(data)+len(chunk)>cap:
                        return {},"NINHBINH_FILE_SIZE_LIMIT"
                    data.extend(chunk)
                if not data.lstrip().startswith(b"%PDF-") or b"%%EOF" not in data[-4096:]:
                    return {},"NINHBINH_FILE_INCOMPLETE_OR_NOT_PDF"
                if not response.headers.get("Content-Encoding") and response.headers.get("Content-Length"):
                    try:
                        if int(response.headers["Content-Length"])!=len(data):
                            return {},"NINHBINH_FILE_INCOMPLETE_OR_NOT_PDF"
                    except ValueError:
                        return {},"NINHBINH_FILE_LENGTH_INVALID"
                header=cached_header_bytes(bytes(data),"pdf",enable_ocr=True)
                return (header,"") if header.get("header_evidence") else ({},"NINHBINH_FILE_HEADER_UNVERIFIED")
    except requests.RequestException as exc:
        return {},"NINHBINH_FILE_"+type(exc).__name__
