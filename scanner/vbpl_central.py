"""Conservative rendered-card parser for the public VBPL central listing.
Only a genuine per-document URL and the card's labelled issue date count.
"""
import re
from urllib.parse import urljoin,urlsplit
from bs4 import BeautifulSoup
from .normalizer import clean_title,extract_doc_info,normalize_document_number,canonicalize_url,parse_date,is_draft_title

ISSUED=re.compile(r"ngày\s*ban\s*hành\s*[:：]?\s*(\d{1,2}[/-]\d{1,2}[/-]\d{4})",re.I)

def parse_vbpl_central(html,page_url):
    soup=BeautifulSoup(html,"html.parser")
    results={}
    for anchor in soup.find_all("a",href=True):
        title=clean_title(anchor.get_text(" ",strip=True) or anchor.get("title") or anchor.get("aria-label"))
        kind,number=extract_doc_info(title)
        number=normalize_document_number(number)
        if not kind or not number or is_draft_title(title):
            continue
        if not re.match(r"^"+re.escape(kind)+r"\b",title,re.I):
            continue
        raw=str(anchor.get("href") or "").strip()
        if not raw or raw.startswith(("#","javascript:","mailto:")):
            continue
        link=canonicalize_url(urljoin(page_url,raw))
        target=urlsplit(link)
        if target.scheme not in {"https","http"} or target.hostname not in {"vbpl.vn","www.vbpl.vn"} or target.username or target.password:
            continue
        if link==canonicalize_url(page_url) or target.path.rstrip("/") in {"","/van-ban/trung-uong","/van-ban/dia-phuong"}:
            continue
        issued=None
        for parent in list(anchor.parents)[:7]:
            if parent.name in {"body","html","[document]"}:
                break
            text=clean_title(parent.get_text(" ",strip=True))
            if len(text)>3000:
                break
            # Do not borrow dates from neighbouring documents.
            competing=set()
            for other in parent.find_all("a",href=True):
                ot=clean_title(other.get_text(" ",strip=True))
                ok,on=extract_doc_info(ot)
                on=normalize_document_number(on)
                if ok and on and re.match(r"^"+re.escape(ok)+r"\b",ot,re.I):
                    competing.add((ok,on))
            if competing-{(kind,number)}:
                break
            matches={m.group(1) for m in ISSUED.finditer(text)}
            if len(matches)==1:
                issued=parse_date(next(iter(matches)))
                if issued: break
            if len(matches)>1:
                break
        row={"title":title,"link":link,"doc_type":kind,"doc_number":number,
             "structured_number_evidence":True,"published_date":None}
        if issued:
            row.update(issue_date=issued.strftime("%Y-%m-%d"),structured_issue_date_evidence=True,date_source="issue_date_listing")
        results.setdefault(link,row)
    return list(results.values()),soup
