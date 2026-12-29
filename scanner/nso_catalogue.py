"""One-page public Cục Thống kê catalogue; listing metadata is discovery only."""
from datetime import datetime
from zoneinfo import ZoneInfo
from collections import defaultdict
import re
from urllib.parse import urljoin, urlsplit, unquote
from bs4 import BeautifulSoup
from .normalizer import clean_title, extract_doc_info, normalize_document_number, parse_date, document_identity

LIST_PATH="/van-ban-phap-ly_gso"
HOSTS={"www.nso.gov.vn","nso.gov.vn"}
LABEL=re.compile(r"^(Ngày ban hành|Cơ quan ban hành|Cơ quan phát hành)\s*[:：]\s*(.+)$",re.I)

def listing_scope(url):
    try:
        p=urlsplit(url)
        return bool(p.scheme=="https" and p.netloc in HOSTS and not p.query and not p.fragment and p.path.rstrip("/")==LIST_PATH)
    except ValueError:
        return False

def public_pdf(url):
    try:
        p=urlsplit(url)
        return bool(p.scheme=="https" and p.netloc in HOSTS and not p.query and not p.fragment
                    and re.fullmatch(r"/wp-content/uploads/20\d{2}/(?:0[1-9]|1[0-2])/[^/\\]+\.pdf",unquote(p.path),re.I))
    except ValueError:
        return False

def metadata(node):
    if getattr(node,"name",None)!="p":
        return None
    return LABEL.fullmatch(clean_title(node.get_text(" ",strip=True)))

def heading(node):
    if getattr(node,"name",None) not in {"p","ul","h3"}:
        return None
    if node.name=="ul" and any(metadata(p) for p in node.find_all("p")):
        # Some catalogue entries put the last item's labels after a list
        # whose prior items each have their own metadata. Only that last
        # unlabelled title can own following labels; never join prior links.
        items=node.find_all("li",recursive=False)
        if (len(items)>=2 and all(any(metadata(p) for p in li.find_all("p")) for li in items[:-1])
                and not any(metadata(p) for p in items[-1].find_all("p"))):
            heads=items[-1].find_all("h3",recursive=False)
            if len(heads)==1 and heads[0].find("a",href=True):
                return heads[0]
        return None
    return node if node.find("a",href=True) and not metadata(node) and not any(metadata(p) for p in node.find_all("p")) else None

def parse_catalogue(html,page_url):
    if not listing_scope(page_url):
        return None
    soup=BeautifulSoup(html,"html.parser")
    tabs=soup.select("div.tab-pane")
    if not tabs:
        return None
    rows=[]
    labels=0
    orphans=0
    owners=defaultdict(set)
    for tab in tabs:
        parents={}
        for p in tab.find_all("p"):
            match=metadata(p)
            if match:
                parents[id(p.parent)]=p.parent
                labels+=match[1].casefold()=="ngày ban hành"
        def finish(block):
            nonlocal orphans
            if not block:
                return
            title=block["title"]
            kind,raw_number=extract_doc_info(title)
            number=normalize_document_number(raw_number)
            own=bool(kind and number and re.match(r"^"+re.escape(kind)+r"\s+(?:số\s*[:：]?\s*)?"+re.escape(number)+r"(?![\w/])",title,re.I))
            if not block["metadata"] and not own:
                return
            date_values={m[2] for m in block["metadata"] if m[1].casefold()=="ngày ban hành"}
            agencies={m[2] for m in block["metadata"] if m[1].casefold()!="ngày ban hành"}
            parsed=parse_date(next(iter(date_values))) if len(date_values)==1 else None
            agency=next(iter(agencies)) if len(agencies)==1 else ""
            urls=block["urls"]
            row={"title":title,"doc_number":number if own else "","doc_type":kind if own else "",
                    "issue_date":parsed.date().isoformat() if parsed else "",
                    "date_conflict":len(date_values)>1,"agency":agency,"agency_conflict":len(agencies)>1,
                    "urls":urls,"date_labels":len([m for m in block["metadata"] if m[1].casefold()=="ngày ban hành"])}
            rows.append(row)
            for url in urls:
                owners[url].add((title.casefold(),row["doc_number"],row["issue_date"],agency.casefold()))
        for parent in parents.values():
            block=None
            for node in parent.find_all(recursive=False):
                if (head:=heading(node)) is not None:
                    finish(block)
                    block={"title":clean_title(head.get_text(" ",strip=True)),
                           "urls":list(dict.fromkeys(urljoin(page_url,a["href"]) for a in head.find_all("a",href=True))),
                           "metadata":[]}
                elif (match:=metadata(node)):
                    if block is None:
                        orphans+=match[1].casefold()=="ngày ban hành"
                    else:
                        block["metadata"].append(match)
                elif getattr(node,"name",None) in {"ul","h3","div"}:
                    # Never carry labels across a nested object or next section.
                    finish(block);block=None
            finish(block)
    if not rows or not labels:
        return None
    for row in rows:
        row["shared_url"]=any(len(owners[url])>1 for url in row["urls"])
        row["file_url"]=row["urls"][0] if len(row["urls"])==1 and public_pdf(row["urls"][0]) and not row["shared_url"] else ""
    return rows,{"tabs":len(tabs),"date_labels":labels,"orphan_date_labels":orphans,
                 "rows":len(rows),"shared_url_rows":sum(r["shared_url"] for r in rows)}

def catalogue_leads(rows,source,today=None):
    today=today or datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).date()
    leads=[];unresolved=[];historical=0;seen=set()
    for row in rows:
        day=parse_date(row.get("issue_date"))
        if day and (today-day.date()).days>60:
            historical+=1
            continue # Only old labelled metadata; no claim that the PDF was verified.
        number,title,agency,url=(row.get(k,"") for k in ("doc_number","title","agency","file_url"))
        if not number or not agency or not url or row.get("date_conflict") or row.get("agency_conflict") or (day and day.date()>today):
            unresolved.append({"title":title[:180],"number":number,"status":"catalogue_unresolved",
                               "error":"NSO_AMBIGUOUS_NUMBER_DATE_AGENCY_OR_LINK"})
            continue
        if url in seen:
            continue
        seen.add(url)
        leads.append({"title":title,"link":url,"doc_number":number,"doc_type":row["doc_type"],"agency":agency,
                      "identity":document_identity(number,title,agency,url,issue_year=str(day.year) if day else ""),
                      "source_group":source.get("group","Văn Bản TW"),"discovery_article_url":source["url"],
                      "nso_catalogue":True,"catalogue_issue_date":row["issue_date"],"catalogue_agency":agency,
                      "review_lead":True,"deep_file":True,"require_original_header":True,
                      "verification_priority":75,"reason":"Danh mục Cục Thống kê: chờ khớp số hiệu, ngày và cơ quan trên PDF gốc."})
    return leads,unresolved,historical

def verified_header(row,header,url,kind):
    listed=parse_date(row.get("catalogue_issue_date"))
    actual=parse_date(header.get("issue_date"))
    return bool(kind=="pdf" and public_pdf(url) and url==row.get("link")
        and listing_scope(row.get("discovery_article_url","")) and row.get("nso_catalogue") is True
        and header.get("header_evidence") is True and header.get("issuer_masthead_evidence") is True
        and normalize_document_number(row.get("doc_number")) and normalize_document_number(header.get("doc_number"))==normalize_document_number(row.get("doc_number"))
        and header.get("doc_type")==row.get("doc_type") and actual
        and (not row.get("catalogue_issue_date") or (listed and listed.date()==actual.date()))
        and clean_title(header.get("agency")).casefold()==clean_title(row.get("catalogue_agency")).casefold()
        and clean_title(row.get("catalogue_agency")))
