"""The ministry's short consolidated and dispatch labels are discovery, not identity.

A complete original must prove the year-qualified own number, date, issuer and
subject. Do not infer year from a publication date or construct a download URL.
"""
import re
from urllib.parse import urlsplit
from .normalizer import clean_title, normalize_document_number, parse_date, document_identity

AGENCY = "Bộ Khoa học và Công nghệ"
SHORT = re.compile(r"\d{1,7}/VBHN-BKHCN")
DISPATCH = re.compile(r"(\d{1,7})/BKHCN-[A-ZĐ0-9-]+")
FULL = re.compile(r"(\d{1,7})/(20\d{2})/VBHN-TT-BKHCN")
HOST = "mic.mediacdn.vn"


def detail_key(url):
    try:
        p=urlsplit(str(url or ""))
        if (p.scheme=="https" and p.netloc=="mst.gov.vn" and not p.query and not p.fragment
                and re.fullmatch(r"/van-ban-phap-luat/\d+\.htm", p.path)):
            return p.path
    except ValueError:
        pass
    return ""


def short_reference(row):
    if not detail_key(row.get("source_url") or row.get("link")):
        return ""
    supplied=normalize_document_number(row.get("doc_number"))
    if SHORT.fullmatch(supplied):
        return supplied
    if supplied and row.get("header_evidence") and row.get("date_source")=="document_first_page":
        return ""
    title=clean_title(row.get("title"))
    m=re.match(r"^(?:Xem chi tiết văn bản|Văn bản hợp nhất(?: số)?)\s+(\d{1,7}/VBHN-BKHCN)(?![\w/&-])",title,re.I)
    return m[1].upper() if m else ""


def unverified_reference(row):
    short=short_reference(row)
    if short:
        return short
    if not detail_key(row.get("source_url") or row.get("link")):
        return ""
    if (row.get("header_evidence") and row.get("date_source")=="document_first_page"
            and DISPATCH.fullmatch(normalize_document_number(row.get("doc_number")))):
        return ""
    supplied=normalize_document_number(row.get("doc_number"))
    if DISPATCH.fullmatch(supplied):
        return supplied
    title=clean_title(row.get("title"))
    m=re.match(r"^(?:Xem chi tiết văn bản|Công văn(?: điều hành)?(?: số)?)\s+(\d{1,7}/BKHCN-[A-ZĐ0-9-]+)(?![\w/&-])",title,re.I)
    return m[1].upper() if m else ""


def candidate(soup, page, short):
    if not detail_key(page) or not (SHORT.fullmatch(short) or DISPATCH.fullmatch(short)):
        return {}
    heads=soup.select("h1 > span.title-page-link")
    links=soup.select("a.doc-download[href]")
    if len(heads)!=1 or len(links)!=1:
        return {}
    heading=clean_title(heads[0].get_text(" ",strip=True))
    label=r"Công văn(?: điều hành)? số " if DISPATCH.fullmatch(short) else r"Văn bản hợp nhất số "
    m=re.fullmatch(label+re.escape(short)+r" của Bộ Khoa học và Công nghệ:\s*(.{12,600})",heading,re.I)
    if not m:
        return {}
    url=links[0]["href"]
    try:
        up=urlsplit(url)
        if (up.scheme!="https" or up.netloc!=HOST or up.query or up.fragment
                or not re.fullmatch(r"/document/20\d{2}/\d{1,2}/\d{1,2}/[^/]+\.pdf",up.path,re.I)):
            return {}
    except ValueError:
        return {}
    return {"url":url,"subject":m[1]}


def verified_record(row, short, lead, header, page):
    dispatch=bool(DISPATCH.fullmatch(short))
    full=(DISPATCH if dispatch else FULL).fullmatch(str(header.get("doc_number","")))
    kind="Công văn" if dispatch else "Văn bản hợp nhất"
    day=parse_date(header.get("issue_date"))
    listed=parse_date(row.get("issue_date")) if row.get("structured_issue_date_evidence") else None
    if (not full or full[1]!=short.split("/")[0] or not day or (not dispatch and int(full[2])!=day.year)
            or (listed and listed.date()!=day.date())
            or (row.get("structured_issue_date_evidence") and not listed)
            or (row.get("structured_agency_evidence") and row.get("agency")!=AGENCY)
            or not header.get("header_evidence") or header.get("doc_type")!=kind
            or header.get("agency")!=AGENCY or header.get("issuer_masthead_parser")!=2
            or (dispatch and header.get("issuer_masthead_evidence") is not True)
            or clean_title(header.get("title")).casefold()!=clean_title(lead.get("subject")).casefold()):
        return {}
    return {**header,"source_url":page,"link":lead["url"],"attachment_url":lead["url"],
            "pdf_url":lead["url"],"attachment_kind":"pdf","date_source":"document_first_page",
            "catalogue_number":short,
            **({"mst_dispatch_verified":True} if dispatch else {"mst_consolidated_verified":True})}


def fetch_verified(session, soup, page, row, config):
    from .document_header import fetch_document_header
    short=unverified_reference(row)
    if not short or detail_key(row.get("source_url") or row.get("link"))!=detail_key(page):
        return {}, "MST_DETAIL_IDENTITY_UNVERIFIED"
    lead=candidate(soup,page,short)
    if not lead:
        return {}, "MST_MAIN_FILE_UNVERIFIED"
    settings={**config,"require_issuer_masthead":True,"enable_header_ocr":False}
    header=fetch_document_header(session,lead["url"],"pdf",[HOST],settings)
    exact=verified_record(row,short,lead,header,page)
    return exact, "" if exact else (settings.get("_header_error") or "MST_HEADER_IDENTITY_UNVERIFIED")


def review_lead(row, source):
    short=unverified_reference(row)
    if not short:
        return None
    page=row.get("source_url") or row.get("link")
    kind="Công văn" if DISPATCH.fullmatch(short) else "Văn bản hợp nhất"
    return {"title":kind+" số "+short,"link":page,"doc_number":short,
            "doc_type":kind,"agency":AGENCY,
            "identity":document_identity("", "", "", page),
            "source_group":source.get("group",""),"require_original_header":True,
            "review_lead":True,"verification_priority":42,
            "reason":"Danh mục Bộ KH&CN có thể ghi rút gọn hoặc sai số hiệu; cần đối chiếu bản gốc trước khi ghi.",
            **({"issue_date":row["issue_date"],"structured_issue_date_evidence":True}
               if row.get("structured_issue_date_evidence") and row.get("issue_date") else {})}

def numbered_circular_reference(row):
    page=row.get("link") or ""
    ref=normalize_document_number(row.get("doc_number"))
    return ref if detail_key(page) and re.fullmatch(r"\d{1,7}/20\d{2}/TT-BKHCN",ref) else ""


def _circular_subject(text):
    # The catalogue prefixes its subject with the form name and uses ASCII
    # quotation marks; the PDF prints typographic marks.
    text=re.sub(r"^Thông tư\s+","",clean_title(text),flags=re.I)
    return text.replace("“",'"').replace("”",'"').casefold()


def numbered_circular_candidate(soup,page,ref):
    """Exact official detail record, never a general CDN allowlist."""
    from .pdf_completion import official_audit_origin
    if not detail_key(page) or not re.fullmatch(r"\d{1,7}/20\d{2}/TT-BKHCN",ref):
        return {}
    tables=soup.select("#vbct1 .vb__dtable")
    links=soup.select("a.doc-download[href]")
    if len(tables)!=1 or len(links)!=1:
        return {}
    fields={}
    for node in tables[0].select(".row"):
        labels=node.select(":scope > .label")
        values=node.select(":scope > .value")
        if len(labels)!=1 or len(values)!=1:
            return {}
        name=clean_title(labels[0].get_text(" ",strip=True)).casefold()
        value=clean_title(values[0].get_text(" ",strip=True))
        fields.setdefault(name,set()).add(value)
    def field(name):
        values=fields.get(name,set())
        return next(iter(values)) if len(values)==1 else ""
    day=parse_date(field("ngày ban hành"))
    url=links[0]["href"]
    title=field("trích yếu nội dung")
    if (field("số hiệu")!=ref or field("cơ quan ban hành")!=AGENCY
            or field("hình thức văn bản")!="Thông tư" or not day
            or day.year!=int(ref.split("/")[1]) or len(title)<12
            or urlsplit(url).netloc!=HOST or not official_audit_origin(ref,url,page)):
        return {}
    return {"url":url,"subject":title,"issue_date":day.date().isoformat()}


def fetch_numbered_circular(session,soup,page,row,config):
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from .document_header import fetch_document_header
    ref=numbered_circular_reference(row)
    if not ref or detail_key(row["link"])!=detail_key(page):
        return {}, "MST_DETAIL_IDENTITY_UNVERIFIED"
    lead=numbered_circular_candidate(soup,page,ref)
    listed=parse_date(row.get("issue_date")) if row.get("structured_issue_date_evidence") else None
    if (not lead or (row.get("structured_issue_date_evidence") and (not listed or listed.date().isoformat()!=lead["issue_date"]))
            or (row.get("structured_agency_evidence") and row.get("agency")!=AGENCY)):
        return {}, "MST_MAIN_FILE_UNVERIFIED"
    settings={**config,"require_issuer_masthead":True}
    header=fetch_document_header(session,lead["url"],"pdf",[HOST],settings)
    day=parse_date(header.get("issue_date"))
    if (not header.get("header_evidence") or header.get("doc_number")!=ref
            or header.get("doc_type")!="Thông tư" or header.get("agency")!=AGENCY
            or header.get("issuer_masthead_evidence") is not True
            or header.get("issuer_masthead_parser")!=2 or not day
            or day.date().isoformat()!=lead["issue_date"]
            or day.date()>datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).date()
            or _circular_subject(header.get("title",""))!=_circular_subject(lead["subject"])):
        return {},settings.get("_header_error") or "MST_HEADER_IDENTITY_UNVERIFIED"
    return {**header,"issue_date":lead["issue_date"],"source_url":page,"link":lead["url"],
            "attachment_url":lead["url"],"attachment_kind":"pdf","date_source":"document_first_page",
            "catalog_issue_date":lead["issue_date"],"catalog_url":page}, ""
