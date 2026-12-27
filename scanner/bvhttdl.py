"""Observed public BVHTTDL numbered table and literal detail JSON (no JS execution)."""
import json
import re
import unicodedata
from urllib.parse import urljoin, urlsplit, urlencode, unquote
from .normalizer import (clean_title, normalize_document_number, document_type_from_number,
                         extract_doc_info, issuer_from_document_number, parse_date)
from .source_urls import BVHTTDL_ROOT, bvhttdl_listing_query, bvhttdl_detail_id


def _fold(v):
    return " ".join(re.sub(r"[^a-z0-9]+"," ",
        unicodedata.normalize("NFKD",clean_title(v).casefold().replace("đ","d")).encode("ascii","ignore").decode()).split())


def _file_url(raw,page):
    if not isinstance(raw,str) or not raw.strip() or "\\" in raw:
        return ""
    try:
        p=urlsplit(urljoin(page,raw))
        path=unquote(p.path)
        if (p.scheme!="https" or p.hostname!="bvhttdl.gov.vn" or p.port not in (None,443)
                or p.username or p.password or p.query or p.fragment
                or not re.fullmatch(r"/uploads/pdf/20\d{2}/\d{2}/\d{2}/[^/]+\.(?:pdf|docx?)",path,re.I)
                or any(part in {".",".."} for part in path.split("/"))):
            return ""
        return p.geturl()
    except (ValueError,TypeError):
        return ""


def _candidate(raw,label,page):
    link=_file_url(raw,page)
    return {"url":link,"label":clean_title(label),"number":"","scan":False,"score":10} if link else None


def _record(number,title,agency,day,link,candidates):
    raw=clean_title(number)
    number=normalize_document_number(raw)
    if not number or not day or not clean_title(title):
        return None
    # Dedicated number cell controls identity. Title's first label supplies
    # type only if no number-derived kind exists, never the cited number.
    title=clean_title(title)
    kind=document_type_from_number(number) or extract_doc_info(title)[0] or ""
    prefix=re.match(r"^"+re.escape(kind)+r"\s+(?:số\s*)?"+re.escape(number)+r"(?![\w/-])",title,re.I) if kind else None
    if kind and not prefix:
        subject=re.sub(r"^"+re.escape(kind)+r"\s+","",title,flags=re.I)
        title=f"{kind} {number} {subject}"
    agency=clean_title(agency)
    inferred=issuer_from_document_number(number)
    item={"doc_number":number,"doc_type":kind,"title":title,"link":link,
          "issue_date":day.date().isoformat(),"published_date":None,
          "structured_number_evidence":True,"structured_issue_date_evidence":True,
          "attachment_candidates":list({x["url"]:x for x in candidates if x}.values())[:8],
          "bvhttdl_catalogue":True,"catalogue_agency":agency}
    # A known ministry code must agree with the labelled body. For an obsolete
    # or inconsistent label, preserve discovery, require original-header proof.
    if agency and (not inferred or _fold(agency)==_fold(inferred)):
        item.update(agency=agency,structured_agency_evidence=True)
    else:
        item["bvhttdl_agency_review"]=True
    return item


def catalogue_rows(soup,page_url):
    if bvhttdl_listing_query(page_url) is None:
        return None
    table=soup.select_one("table.vb-table")
    if not table:
        return None
    headers=[clean_title(x.get_text(" ",strip=True)) for x in table.find_all("th")]
    if headers!=["STT","Số/Ký hiệu","Trích yếu","Đơn vị ban hành","Ngày ban hành","Tài liệu đính kèm"]:
        return None
    result=[]
    for row in table.find_all("tr"):
        cells=row.find_all("td",recursive=False)
        if not cells:
            continue
        if len(cells)!=6 or not clean_title(cells[0].get_text(" ",strip=True)).isdigit():
            return None
        number_anchor=cells[1].find("a",href=True)
        title_anchor=cells[2].find("a",href=True)
        if not number_anchor or not title_anchor:
            return None
        link=urljoin(page_url,title_anchor["href"])
        if not bvhttdl_detail_id(link) or bvhttdl_detail_id(urljoin(page_url,number_anchor["href"]))!=bvhttdl_detail_id(link):
            return None
        raw_date=clean_title(cells[4].get_text(" ",strip=True))
        day=parse_date(raw_date) if re.fullmatch(r"\d{1,2}/\d{1,2}/20\d{2}",raw_date) else None
        candidates=[_candidate(a["href"],a.get_text(" ",strip=True),page_url) for a in cells[5].find_all("a",href=True)]
        item=_record(number_anchor.get_text(" ",strip=True),title_anchor.get_text(" ",strip=True),
                     cells[3].get_text(" ",strip=True),day,link,candidates)
        if item:
            result.append(item)
        else:
            # No own number/date means discovery only; never fall back to title
            # citations or a neighbouring row's label.
            result.append({"title":clean_title(title_anchor.get_text(" ",strip=True)),"link":link,
                           "published_date":None,"bvhttdl_catalogue":True,
                           "_sitemap_attachment_only":True,"attachment_candidates":[x for x in candidates if x]})
    return result


def detail_record(soup,page_url):
    key=bvhttdl_detail_id(page_url)
    if not key:
        return None
    values=[]
    for node in soup.find_all("script"):
        raw=node.string or ""
        if len(raw)>2*1024*1024:
            continue
        for m in re.finditer(r"(?:^|[;\n])\s*window\.__VB_DETAIL__\s*=\s*",raw):
            try:
                value,_=json.JSONDecoder().raw_decode(raw[m.end():])
            except (ValueError,TypeError):
                return None
            values.append(value)
    if len(values)!=1 or not isinstance(values[0],dict):
        return None
    value=values[0]
    if str(value.get("ID"))!=key:
        return None
    day_raw=value.get("NgayBanHanh")
    day=parse_date(day_raw[:10]) if isinstance(day_raw,str) and re.fullmatch(r"20\d{2}-\d{2}-\d{2}(?:T00:00:00)?",day_raw) else None
    candidates=[]
    try:
        attached=value.get("TaiLieuDinhKem") or []
        if isinstance(attached,str):
            if len(attached)>128*1024:
                return None
            attached=json.loads(attached)
        if isinstance(attached,list):
            for f in attached[:12]:
                if not isinstance(f,dict):
                    continue
                raw=f.get("RelativeUrl") or f.get("FileUrl")
                if f.get("RelativeUrl") and f.get("FileUrl") and _file_url(f["RelativeUrl"],page_url)!=_file_url(f["FileUrl"],page_url):
                    continue
                candidates.append(_candidate(raw,f.get("StoredName") or f.get("OriginalName"),page_url))
    except (ValueError,TypeError):
        return None
    # Do not expose internal uploader fields or the separate related rows.
    return _record(value.get("SoKyHieu"),value.get("TrichYeu"),value.get("TenCoQuanBanHanh"),day,page_url,candidates)


def next_page(soup,page_url):
    q=bvhttdl_listing_query(page_url)
    if q is None:
        return None
    matches=[]
    for node in soup.find_all("script"):
        raw=node.string or ""
        matches.extend(re.findall(r"window\.__PAGING__\s*=\s*\{\s*currentPage:\s*(\d+),\s*totalPages:\s*(\d+)\s*\}",raw))
    if len(matches)!=1:
        return None
    current,total=map(int,matches[0])
    if current!=int(q.get("page",["1"])[0]) or not 1<=current<total<=10000:
        return None
    return BVHTTDL_ROOT+"?"+urlencode({**{k:v[0] for k,v in q.items()},"page":current+1})


def header_agrees(item,header):
    """A catalogue attachment is not the original until its own header agrees."""
    number=normalize_document_number(item.get("doc_number"))
    listed=parse_date(item.get("issue_date"))
    actual=parse_date(header.get("issue_date"))
    agency=header.get("agency")
    expected=issuer_from_document_number(number) or item.get("agency")
    return bool(header.get("header_evidence") and number and normalize_document_number(header.get("doc_number"))==number
                and listed and actual and listed.date()==actual.date()
                and agency and expected and _fold(agency)==_fold(expected)
                and (not item.get("bvhttdl_agency_review") or header.get("issuer_masthead_evidence")))
