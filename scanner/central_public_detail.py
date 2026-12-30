"""Own-number metadata on two audited public central catalogue detail layouts."""
import re
from urllib.parse import parse_qsl,urlsplit,urljoin,unquote
from .normalizer import (clean_title,normalize_document_number,parse_date,extract_doc_info,
                         document_type_from_number,issuer_from_document_number,canonicalize_url)
from .pdf_file_roles import is_supplement_pdf


def detail_key(url):
    try:
        p=urlsplit(str(url or ""));pairs=parse_qsl(p.query,keep_blank_values=True);q=dict(pairs)
        if p.scheme!="https" or p.username or p.password or p.port not in (None,443) or p.fragment:return None
        if p.hostname=="bcy.gov.vn" and p.path=="/" and len(pairs)==2 and set(q)=={"pageid","p_steering"} and q["pageid"]=="27218" and re.fullmatch(r"[1-9]\d*",q["p_steering"]):
            return ("bcy",q["p_steering"])
        m=re.fullmatch(r"/van-ban-dieu-hanh-([1-9]\d*)\.htm",p.path)
        if p.hostname=="mae.gov.vn" and m and not p.query:return ("mae",m[1])
    except ValueError:pass
    return None


def supported(key,number,kind,title):
    n=normalize_document_number(number)
    if not key:return False
    if key[0]=="mae":
        return bool(re.fullmatch(r"\d{1,7}/QĐ-BNNMT",n) or (not n and kind=="Quyết định"))
    if n:
        return bool(re.fullmatch(r"\d{1,7}/(?:20\d{2}/(?:NĐ-CP|NQ-CP|TT-[A-ZĐ0-9]+)|QĐ-TTG)",n) and issuer_from_document_number(n))
    return kind in {"Nghị định","Thông tư","Nghị quyết"} or bool(re.match(r"^Quyết định của Thủ tướng Chính phủ\b",clean_title(title),re.I))


def _table_fields(table,labels,paired=False):
    fields={}
    for tr in table.find_all("tr"):
        if tr.find_parent("table") is not table:continue
        cells=tr.find_all("td",recursive=False)
        if len(cells) not in ({2,4} if paired else {2}):continue
        for label,value in zip(cells[::2],cells[1::2]):
            name=clean_title(label.get_text(" ",strip=True))
            if name in labels:
                if name in fields:return None
                fields[name]=value
    return fields


def _file_url(key,raw,page,number):
    try:
        u=canonicalize_url(urljoin(page,raw));p=urlsplit(u);name=unquote(p.path).rsplit("/",1)[-1]
        if (p.scheme!="https" or p.username or p.password or p.port not in (None,443) or p.query or p.fragment
                or not name.lower().endswith(".pdf") or is_supplement_pdf(u)):return ""
        if key[0]=="bcy":
            if p.hostname!="media.bcy.gov.vn" or not re.fullmatch(r"/tw-bancoyeu/1/FileVanBanChiDao/[^/]+\.pdf",p.path,re.I):return ""
            if not re.match(r"^"+re.escape(number.split("/")[0])+r"[_-]",name):return ""
        else:
            if p.hostname!="mae.gov.vn" or not p.path.startswith("/noidung/Lists/VanBanDieuHanh/Attachments/"+key[1]+"/"):return ""
            if not re.fullmatch(r"Quyết định "+re.escape(number.replace("/","-"))+r"\.pdf",name,re.I):return ""
        return u
    except ValueError:return ""


def record(soup,page):
    key=detail_key(page)
    if not key:return None
    is_bcy=key[0]=="bcy"
    num_label,subject_label,kind_label,file_label=("Số ký hiệu văn bản","Trích yếu nội dung","Hình thức văn bản","Tài liệu đính kèm") if is_bcy else ("Số ký hiệu","Trích yếu","Loại văn bản","File đính kèm")
    required={num_label,subject_label,kind_label,"Ngày ban hành",file_label}
    if not is_bcy:required.add("Cơ quan ban hành")
    matches=[]
    for table in (soup.find_all("table") if is_bcy else soup.select("table.contentvbdh")):
        f=_table_fields(table,required,paired=not is_bcy)
        if f and set(f)==required:matches.append(f)
    if len(matches)!=1:return None
    fields=matches[0]
    def get(label):return clean_title(fields[label].get_text(" ",strip=True))
    raw=get(num_label);number=normalize_document_number(raw);kind=get(kind_label)
    raw_day=get("Ngày ban hành");day=parse_date(raw_day);subject=get(subject_label)
    agency=issuer_from_document_number(number)
    if (not number or normalize_document_number(raw)!=raw.upper() or not agency
            or not supported(key,number,kind,subject) or kind!=document_type_from_number(number)
            or not day or not re.fullmatch(r"\d{1,2}/\d{1,2}/20\d{2}",raw_day)
            or (re.search(r"/20\d{2}/",number) and day.year!=int(number.split("/")[1]))
            or len(subject)<15 or subject.casefold().startswith("dự thảo")):return None
    # The portal may host material from several issuing bodies. A bare
    # decision needs the exact own TTg subject; MAE has a separate issuer cell.
    if is_bcy and number.endswith("/QĐ-TTG") and not re.match(r"Quyết định của Thủ tướng Chính phủ\b",subject,re.I):return None
    if not is_bcy and get("Cơ quan ban hành").casefold()!=agency.casefold():return None
    candidates=[]
    for a in fields[file_label].select("a[href]"):
        link=_file_url(key,a["href"],page,number)
        if link and link not in candidates:candidates.append(link)
    # Only the own table's sole primary file is a candidate, never sidebar
    # downloads or attachments/appendices. Keep catalogue metadata separate.
    if len(candidates)!=1:return None
    prefix=kind+" số "+number
    title=subject if normalize_document_number(extract_doc_info(subject)[1])==number else prefix+" "+subject
    return {"title":title,"doc_number":number,"doc_type":kind,"agency":agency,"issue_date":day.date().isoformat(),
            "structured_number_evidence":True,"structured_issue_date_evidence":True,"structured_agency_evidence":True,
            "date_source":"issue_date_detail","central_public_detail_evidence":True,
            "attachment_candidates":[{"url":candidates[0],"label":title,"number":number,"scan":False,"score":100}]}


def contradicts(item,exact):
    title=clean_title(item.get("title",""))
    n=normalize_document_number(item.get("doc_number")) if (item.get("structured_number_evidence") or item.get("catalog_number_evidence") or item.get("header_evidence")) else ""
    kind,own=extract_doc_info(title)
    if not n and kind==exact["doc_type"] and re.match(r"^"+re.escape(kind)+r"\s+(?:số\s*)?\d",title,re.I):
        n=normalize_document_number(own)
    day=parse_date(item.get("issue_date"))
    return bool((n and n!=exact["doc_number"]) or (day and day.date().isoformat()!=exact["issue_date"])
                or (item.get("structured_agency_evidence") and clean_title(item.get("agency","")).casefold()!=exact["agency"].casefold()))


def pending(title,number,kind,item):
    key=detail_key(item.get("source_url") or item.get("link"))
    if not supported(key,number,kind,title):return False
    n=normalize_document_number(number)
    agency=issuer_from_document_number(n)
    return not (n and agency and clean_title(item.get("agency","")).casefold()==agency.casefold()
                and item.get("doc_number")==n and parse_date(item.get("issue_date") or item.get("verified_date"))
                and not item.get("detail_identity_conflict") and not item.get("date_conflict")
                and (item.get("central_public_detail_evidence") is True
                     or (item.get("header_evidence") and item.get("date_source")=="document_first_page")))


def matching_header(exact,header):
    day=parse_date(header.get("issue_date"))
    return bool(header.get("header_evidence") and normalize_document_number(header.get("doc_number"))==exact["doc_number"]
                and header.get("doc_type")==exact["doc_type"] and day and day.date().isoformat()==exact["issue_date"]
                and clean_title(header.get("agency","")).casefold()==exact["agency"].casefold())


def kcb_announcement(soup,page):
    """Explicit issuing statement on an exact KCB public article.

    A ministry news post is a lead only, not the signed legal instrument.
    Its navigation labels must not set the document type/issuer.
    """
    try:
        p=urlsplit(page)
        if (p.scheme!="https" or p.hostname!="kcb.vn" or p.username or p.password or p.port not in (None,443)
                or p.query or p.fragment or not re.fullmatch(r"/tin-tuc/[^/]+\.html",p.path)):return None
    except ValueError:return None
    articles=[a for a in soup.select("article") if a.find("h1")]
    if len(articles)!=1:return None
    h=articles[0].find("h1");headline=clean_title(h.get_text(" ",strip=True))
    first=articles[0].find("p")
    if not first or len(headline)<12:return None
    text=clean_title(first.get_text(" ",strip=True))
    matches=list(re.finditer(r"(?<!\w)Bộ Y tế\s+(?:đã\s+|vừa\s+)?ban hành Quyết định số (\d{1,7}/QĐ-BYT) ngày (\d{1,2}/\d{1,2}/20\d{2})\s+về việc ban hành tài liệu chuyên môn\s+[“\"]([^”\"]+)[”\"]",text,re.I))
    if len(matches)==1:
        m=matches[0];day=parse_date(m[2]);subject=clean_title(m[3])
        if not day or subject.casefold()!=headline.casefold():return None
        n=normalize_document_number(m[1])
    else:
        # KCB's 25/12/2026 announcement of 4031 uses the actual number in
        # the headline and slug, but the issuing statement omits the year.
        # The explicit day/month must equal the unique article timestamp;
        # this is only a dated discovery lead, never first-page proof.
        head=re.fullmatch(r'Quyết định\s+(\d{1,7}/QĐ-BYT)\s+ban hành tài liệu chuyên môn\s+[“"]([^”"]+)[”"]',headline,re.I)
        slug=re.fullmatch(r"/tin-tuc/quyet-dinh-(\d{1,7})-qd-byt-[^/]+\.html",p.path)
        if not head or not slug or head[1].split("/")[0]!=slug[1]:return None
        body=articles[0]
        stamps=set(re.findall(r"(?<!\d)(\d{1,2}/\d{1,2}/20\d{2})\s*\|\s*\d{1,2}:\d{2}(?!\d)",clean_title(body.get_text(" ",strip=True))))
        if len(stamps)!=1:return None
        day=parse_date(next(iter(stamps)))
        if not day:return None
        n=normalize_document_number(head[1]);subject=clean_title(head[2])
        prefix=re.compile(r"^Ngày\s+(\d{1,2})/(\d{1,2})(?:/(20\d{2}))?,\s+Bộ Y tế\s+đã có Quyết định\s+(\d{1,7}/QĐ-BYT)\s+ban hành Tài liệu chuyên môn\s+",re.I)
        found=[]
        for para in body.find_all("p",limit=3):
            para_text=clean_title(para.get_text(" ",strip=True))
            match=prefix.match(para_text)
            if not match:continue
            tail=para_text[match.end():].strip('“"')
            if (int(match[1])==day.day and int(match[2])==day.month
                    and (not match[3] or int(match[3])==day.year)
                    and normalize_document_number(match[4])==n
                    and re.match(re.escape(subject)+r'(?:[”"])?(?:\s+được áp dụng\b|[.,;]|$)',tail,re.I)):
                found.append(match)
        if len(found)!=1:return None
    title="Quyết định số "+n+" ban hành tài liệu chuyên môn "+subject
    from .deduplication import document_identity
    return {"title":title,"link":page,"doc_number":n,"doc_type":"Quyết định","agency":"Bộ Y tế",
            "issue_date":day.date().isoformat(),"kcb_announcement":True,
            "identity":document_identity(n,title,"Bộ Y tế",page,issue_year=str(day.year)),
            "source_group":"Văn Bản TW","review_lead":True,"require_original_header":True,"verification_priority":45,
            "reason":"Thông báo ban hành trên Cục Quản lý Khám, chữa bệnh; chờ tệp gốc đúng số hiệu, ngày và cơ quan."}
