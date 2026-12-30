"""Own-document authority on the public Đồng Tháp and Phú Thọ detail routes.

A hosting Party portal is not an issuing body. Use only exact own fields or
an independently read first-page header, never a province in the subject.
"""
import re
from urllib.parse import parse_qsl,urlsplit,urljoin
from .normalizer import clean_title,normalize_document_number,parse_date,extract_doc_info

UUID=r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}"


def detail_key(url):
    try:
        p=urlsplit(str(url or "")); pairs=parse_qsl(p.query,keep_blank_values=True)
        if p.scheme!="https" or p.username or p.password or p.port not in (None,443) or p.fragment or len(pairs)!=1:
            return None
        k,v=pairs[0]
        if p.hostname in {"www.dongthap.gov.vn","dongthap.gov.vn"} and p.path=="/web/cong-thong-tin-dtp/chi-tiet" and k=="id" and re.fullmatch(r"[1-9]\d*",v):
            return ("dongthap",v)
        if p.hostname=="phutho.dcs.vn" and p.path=="/ContentDetail/FileInforView" and k=="FileInforId" and re.fullmatch(UUID,v):
            return ("phutho",v.lower())
    except ValueError:
        pass
    return None


def own_decision(number):
    return bool(re.fullmatch(r"[1-9]\d{0,6}/QĐ-UBND",normalize_document_number(number)))


def metadata(number,date,agency,title,header=False):
    return {"doc_number":number,"doc_type":"Quyết định","issue_date":date,"agency":agency,
            "title":title,"structured_number_evidence":True,"structured_issue_date_evidence":True,
            "structured_agency_evidence":True,"date_source":"document_first_page" if header else "issue_date_detail",
            **({"header_evidence":True} if header else {})}


def dongthap_record(soup,page):
    if not detail_key(page) or detail_key(page)[0]!="dongthap":
        return None
    tables=soup.select("table#tblDatatable")
    if len(tables)!=1:return None
    fields={}
    for tr in tables[0].select("tr"):
        cells=tr.find_all("td",recursive=False)
        if len(cells)!=2 or "column-title" not in cells[0].get("class",[]) or "column-content" not in cells[1].get("class",[]):continue
        key=clean_title(cells[0].get_text(" ",strip=True))
        if key in fields:return None
        fields[key]=clean_title(cells[1].get_text(" ",strip=True))
    number=fields.get("Số văn bản","")
    date=fields.get("Ngày ban hành",""); day=parse_date(date)
    subject=fields.get("Trích yếu","")
    if (not own_decision(number) or number!=normalize_document_number(number)
            or not day or not re.fullmatch(r"\d{1,2}-\d{1,2}-20\d{2}",date)
            or fields.get("Cơ quan ban hành")!="Ủy ban nhân dân tỉnh Đồng Tháp"
            or fields.get("Phân loại")!="Quyết định" or len(subject)<15 or subject.casefold().startswith("dự thảo")):
        return None
    return metadata(number,day.date().isoformat(),"UBND tỉnh Đồng Tháp","Quyết định số "+number+" "+subject)


def phutho_lead(soup,page):
    if not detail_key(page) or detail_key(page)[0]!="phutho":return None
    cards=[node for node in soup.select(".card > .card-header > h6.card-title")
           if re.match(r"Quyết định số [1-9]\d{0,6}/QĐ-UBND\b",clean_title(node.get_text(" ",strip=True)),re.I)]
    if len(cards)!=1:return None
    title=clean_title(cards[0].get_text(" ",strip=True))
    m=re.fullmatch(r"Quyết định số ([1-9]\d{0,6}/QĐ-UBND) ngày (\d{1,2}/\d{1,2}/20\d{2}) của UBND tỉnh\s+(.{15,})",title,re.I)
    if not m:return None
    number=normalize_document_number(m[1]); day=parse_date(m[2])
    if not day:return None
    body=cards[0].parent.parent.select_one(":scope > .card-body")
    if not body:return None
    paths=[]
    for node in body.select("script"):
        script=node.get_text()
        if ".kendoPDFViewer(" not in script:continue
        paths.extend(re.findall(r'pdfjsProcessing\s*:\s*\{\s*file\s*:\s*["\']([^"\']+)["\']',script))
    if len(paths)!=1 or not re.fullmatch(r"/AllUpload/FCKUploads/"+UUID+r"/[^/?#]+\.pdf",paths[0],re.I):
        return None
    return {"number":number,"date":day.date().isoformat(),"title":title,"url":urljoin(page,paths[0])}


def phutho_record(lead,header):
    if not lead or not header.get("header_evidence"):return None
    date=parse_date(header.get("issue_date"))
    if (normalize_document_number(header.get("doc_number"))!=lead["number"]
            or header.get("doc_type")!="Quyết định" or not date or date.date().isoformat()!=lead["date"]
            or not re.fullmatch(r"(?:UBND|ỦY BAN NHÂN DÂN) TỈNH PHÚ THỌ",clean_title(header.get("agency")),re.I)):
        return None
    # Keep the catalogue URL for existing source-URL deduplication; verified
    # direct file can be handled independently by the normal PDF queue.
    return metadata(lead["number"],lead["date"],"UBND tỉnh Phú Thọ",lead["title"],header=True)


def contradicts(item,record):
    own=normalize_document_number(item.get("doc_number")) or normalize_document_number(extract_doc_info(item.get("title",""))[1])
    if own and own!=record["doc_number"]:return True
    day=parse_date(item.get("issue_date"))
    if day and day.date().isoformat()!=record["issue_date"]:return True
    if item.get("structured_agency_evidence"):
        raw=clean_title(item.get("agency")).casefold().replace("ủy ban nhân dân","ubnd")
        if raw!=record["agency"].casefold():return True
    return False


def issuer_pending(number,item):
    key=detail_key(item.get("source_url") or item.get("link"))
    if not key or not own_decision(number):return False
    row_number=normalize_document_number(item.get("doc_number"))
    agency=clean_title(item.get("agency")).casefold().replace("ủy ban nhân dân","ubnd")
    wanted={"dongthap":"ubnd tỉnh đồng tháp","phutho":"ubnd tỉnh phú thọ"}[key[0]]
    return not (row_number==normalize_document_number(number) and agency==wanted
                and parse_date(item.get("issue_date") or item.get("verified_date"))
                and not item.get("detail_identity_conflict") and not item.get("date_conflict")
                and item.get("structured_number_evidence") and item.get("structured_issue_date_evidence")
                and item.get("structured_agency_evidence")
                and (key[0]=="dongthap" or (item.get("header_evidence") and item.get("date_source")=="document_first_page")))
