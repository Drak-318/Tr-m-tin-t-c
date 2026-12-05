"""Read official public listing cards without confusing references and issue dates."""
import re
from urllib.parse import urljoin,urlsplit,parse_qs
from bs4 import BeautifulSoup
from .normalizer import (clean_title,canonicalize_url,normalize_document_number,
    extract_doc_info,document_type_from_number,parse_date,is_draft_title)

ISSUE=re.compile(r"(?:Ngày\s+)?ban\s+hành\s*:\s*(\d{1,2}[/-]\d{1,2}[/-]\d{4})",re.I)
SUBJECT=re.compile(r"Trích\s+yếu\s*:\s*(.*?)(?=\s+(?:Ngày\s+ban\s+hành|Ngày\s+có\s+hiệu\s+lực|Trạng\s+thái\s+văn\s+bản|Hiển\s+thị\s+chi\s+tiết)\s*:?\s*|$)",re.I)

def parse_official_catalog(html,page_url,parser):
    soup=BeautifulSoup(html or "","html.parser")
    origin=urlsplit(page_url).hostname
    def detail(anchor):
        target=canonicalize_url(urljoin(page_url,anchor.get("href","")))
        p=urlsplit(target)
        query={k.lower():v for k,v in parse_qs(p.query).items()}
        if p.scheme!="https" or p.username or p.password or p.hostname!=origin:
            return ""
        if not re.fullmatch(r"\d+",(query.get("itemid") or [""])[0]):
            return ""
        path=p.path.lower()
        if parser=="bhxh_catalog" and path!="/vanban/pages/default.aspx":return ""
        if parser=="vbpl_legacy" and not path.endswith("/pages/vbpq-toanvan.aspx"):return ""
        return target
    out={}
    for a in soup.find_all("a",href=True):
        link=detail(a)
        if not link or link in out:continue
        label=clean_title(a.get_text(" ",strip=True))
        kind,n=extract_doc_info(label)
        n=normalize_document_number(n or label)
        if not n or is_draft_title(label):continue
        kind=kind or document_type_from_number(n)
        if not kind:continue
        subject="";issued=None
        for parent in list(a.parents)[:8]:
            if parent.name in {"body","html","[document]"}:break
            t=clean_title(parent.get_text(" ",strip=True))
            if len(t)>3000:break
            competing={detail(x) for x in parent.find_all("a",href=True)}-{link,""}
            if competing:break
            dates={m.group(1) for m in ISSUE.finditer(t)}
            if len(dates)>1:break
            if len(dates)==1:
                issued=parse_date(next(iter(dates)))
                m=SUBJECT.search(t)
                if m:subject=m.group(1).strip()
                elif parser=="vbpl_legacy":
                    subject=re.split(r"\s+(?:VB liên quan|Thuộc tính|Lược đồ|Ban hành:)",t,1)[0]
                    if subject.startswith(label):subject=subject[len(label):].strip()
                break
        title=clean_title(f"{kind} {n} {subject}") if subject else clean_title(f"{kind} {n}")
        row={"title":title,"link":link,"doc_type":kind,"doc_number":n,
             "structured_number_evidence":True,"published_date":None}
        if issued:
            row.update(issue_date=issued.strftime("%Y-%m-%d"),structured_issue_date_evidence=True,date_source="issue_date_listing")
        out[link]=row
    return list(out.values()),soup
