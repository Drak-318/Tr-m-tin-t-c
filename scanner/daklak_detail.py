"""Audited public Đắk Lắk document detail route and its primary file.

The portal's generic agency label "Văn bản của tỉnh" is not issuance proof.
Extract the separately labelled own number/day and literal primary download;
the signed header still has to establish the issuer and matching identity.
"""
import re
from urllib.parse import urlsplit,parse_qsl,urljoin,unquote
from .normalizer import clean_title,normalize_document_number,parse_date,canonicalize_url

HOST="vpubnd.daklak.gov.vn"


def detail_key(url):
    """Comparison only: four live base/alias pairs were byte-identical.

    Keep the original URL for fetching. Never normalize another query key or
    a file/article path, and do not compare subjects across different IDs.
    """
    try:
        p=urlsplit(str(url or ""))
        if (p.scheme!="https" or p.hostname!=HOST or p.username or p.password
                or p.port not in (None,443) or p.fragment
                or not re.fullmatch(r"/Documents/Detail/[1-9]\d*",p.path)):
            return ""
        pairs=parse_qsl(p.query,keep_blank_values=True)
        if pairs and (len(pairs)!=1 or pairs[0][0]!="alias"
                      or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*",pairs[0][1])):
            return ""
        return "https://"+HOST+p.path
    except ValueError:
        return ""


def primary_url_matches(url,number,issue_date):
    day=parse_date(issue_date)
    m=re.fullmatch(r"([1-9]\d{0,6})/(QĐ|KH|TTR)-UBND",normalize_document_number(number))
    if not m or not day:
        return False
    try:
        p=urlsplit(str(url or ""))
        code="TTr" if m[2]=="TTR" else m[2]
        path=f"/CMS/Content/VanBan/{day.year}/{day.month:02d}.{day.year}/{m[1]}_{code}_UBND.pdf"
        return bool(p.scheme=="https" and p.hostname==HOST and not p.username and not p.password
                    and p.port in (None,443) and not p.query and not p.fragment
                    and unquote(p.path)==path)
    except ValueError:
        return False


def primary_candidate(soup,page):
    if not detail_key(page):
        return None
    tables=soup.select(".ContentDocument > table.table-bordered")
    if len(tables)!=1:
        return None
    fields={}
    for tr in tables[0].find_all("tr"):
        cells=tr.find_all(["td","th"],recursive=False)
        if len(cells)==2:
            label=clean_title(cells[0].get_text(" ",strip=True)).rstrip(":")
            if label in {"Số / ký hiệu","Trích yếu","Ngày ban hành","Loại văn bản","Cơ quan ban hành","File đính kèm"}:
                if label in fields:
                    return None
                fields[label]=cells[1]
    def text(label):
        node=fields.get(label)
        return clean_title(node.get_text(" ",strip=True)) if node else ""
    number=normalize_document_number(text("Số / ký hiệu"))
    date=text("Ngày ban hành")
    day=parse_date(date)
    m=re.fullmatch(r"([1-9]\d{0,6})/(QĐ|KH|TTR)-UBND",number)
    if (not m or not day
            or not re.fullmatch(r"\d{1,2}/\d{1,2}/20\d{2}",date)
            or text("Cơ quan ban hành")!="Văn bản của tỉnh"):
        return None
    raw=text("Số / ký hiệu")
    # The observed Tờ trình uses a mixed-case TTr serial and the portal's
    # generic Công văn category. Neither category alone establishes identity.
    kind={"QĐ":"Quyết định","KH":"Kế hoạch","TTR":"Tờ trình"}[m[2]]
    if (raw!=number and not (m[2]=="TTR" and raw==m[1]+"/TTr-UBND")):
        return None
    catalogue_kind=text("Loại văn bản")
    title=text("Trích yếu")
    prefixed=title.casefold().startswith(kind.casefold()+" ")
    # The 3957 detail uses a separate document type and a subject beginning
    # "Về việc", not a repeated "Quyết định" prefix. The literal file and
    # first-page checks below remain mandatory.
    own_subject=prefixed or (kind=="Quyết định" and title.casefold().startswith("về việc "))
    if ((catalogue_kind!=kind and not (kind=="Tờ trình" and catalogue_kind=="Công văn"))
            or not own_subject
            or len(title)<25 or title.casefold().startswith("dự thảo")):
        return None
    attachment=fields.get("File đính kèm")
    nodes=attachment.select(":scope > div > a[href]") if attachment else []
    if len(nodes)!=1 or clean_title(nodes[0].get_text(" ",strip=True)).casefold()!="tải file":
        return None
    target=canonicalize_url(urljoin(page,nodes[0]["href"]))
    if not primary_url_matches(target,number,date):
        return None
    return {"url":target,"number":number,"label":kind+" "+number+" "+(title[len(kind):].strip() if prefixed else title),
            "number_basis":"daklak_own_detail","daklak_catalogue":True,
            "catalogue_issue_date":day.date().isoformat(),"article_url":page,
            "conflict":False,"draft_candidate":False}


def verified_primary(row,header,verified,kind):
    """Match each independently parsed header to this exact own-file lead."""
    number=normalize_document_number(row.get("number") or row.get("doc_number"))
    date=parse_date(row.get("catalogue_issue_date"))
    issued=parse_date(header.get("issue_date"))
    expected={"QĐ-UBND":"Quyết định","KH-UBND":"Kế hoạch","TTR-UBND":"Tờ trình"}.get(number.rsplit("/",1)[-1])
    lead_url=row.get("url") or row.get("link")
    return bool(expected and kind=="pdf" and detail_key(row.get("article_url") or row.get("discovery_article_url"))
        and primary_url_matches(lead_url,number,date) and primary_url_matches(verified,number,date)
        and header.get("header_evidence") and normalize_document_number(header.get("doc_number"))==number
        and header.get("doc_type")==expected and date and issued and date.date()==issued.date()
        and re.fullmatch(r"(?:UBND|Ủy ban nhân dân) tỉnh Đắk Lắk",clean_title(header.get("agency")),re.I))


def received_3957_alias(row):
    """Exact acknowledged legacy metadata, audited against the 2-page original.

    Comparison only. Does not repair the old Sheet row or create a receipt for
    the PDF. Never merge a same-number decision from another province.
    """
    from .deduplication import document_identity
    link=row.get("link","")
    if (detail_key(link)!="https://vpubnd.daklak.gov.vn/Documents/Detail/12988"
            or row.get("fingerprint")!="940a259f7d1cb622e7576f2ac4a885b881294315dc5fa2843bd1b8978b42e89f"
            or row.get("doc_number")!="3957/QĐ-UBND" or row.get("agency")!="Văn bản của tỉnh"
            or row.get("title")!="3957/QĐ-UBND" or row.get("document_date")!="2026-12-13"
            or row.get("date_basis")!="issue_date"
            or row.get("sheets_receipt")!=["3957/QĐ-UBND","Văn bản của tỉnh",canonicalize_url(link)]):
        return ""
    return document_identity("3957/QĐ-UBND","Về việc phê duyệt quy trình nội bộ",
                             "UBND tỉnh Đắk Lắk",
                             "https://vpubnd.daklak.gov.vn/CMS/Content/VanBan/2026/12.2026/3957_QĐ_UBND.pdf","2026")
