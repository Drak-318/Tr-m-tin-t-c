"""Public An Giang Drupal instrument catalogue, not numbers cited in subjects."""
import re
import json
from pathlib import Path
from functools import lru_cache
from urllib.parse import urlsplit,urljoin,unquote,parse_qsl
from .normalizer import clean_title,normalize_document_number,parse_date,canonicalize_url,document_type_from_number,is_draft_title

HOST="snnmt.angiang.gov.vn"
BODY={"NQ-HĐND":("Nghị quyết","HĐND tỉnh An Giang"),"QĐ-UBND":("Quyết định","UBND tỉnh An Giang")}


def node_key(url):
    try:
        p=urlsplit(str(url or ""))
        if (p.scheme=="https" and p.hostname==HOST and not p.username and not p.password
                and p.port in (None,443) and not p.query and not p.fragment
                and re.fullmatch(r"/node/[1-9]\d*",p.path)):
            return "https://"+HOST+p.path
    except ValueError:
        pass
    return ""


# Only independently observed local SharePoint details with exact
# signed PDF own headers. Generic "Hội đồng nhân dân" is not a province.
SHAREPOINT={
 ("vpddbqh-hdnd.angiang.gov.vn","450"):("74/2026/NQ-HĐND","Văn bản Chỉ đạo điều hành","NQ BANG GIA DAT (1003).signed.signed.signed.signed.pdf"),
 ("vpddbqh-hdnd.angiang.gov.vn","471"):("81/2026/NQ-HĐND","Văn bản Quy phạm pháp luật","7) Hỗ trợ đóng bảo hiểm xã hội tự nguyện.signed.signed.signed.signed.pdf"),
 ("stc.angiang.gov.vn","642"):("68/2026/NQ-HĐND","Văn bản Chỉ đạo điều hành","NQ quy định mức hỗ trợ phát triển thủy lợi nhỏ, thủy lợi nội đồng và tưới tiên tiến.pdf"),
 ("vpddbqh-hdnd.angiang.gov.vn","484"):("91/2026/NQ-HĐND","Văn bản Quy phạm pháp luật","NQ CHI SU NGHIEP MOI TRUONG (1089).signed.signed.signed.signed.pdf"),
}


# The Drupal node says 30 Oct, but both independently downloaded main
# originals and the HĐND catalogue say 8 Dec. Keep this exception exact;
# neither a filename nor a different date in a cited instrument qualifies.
NQ91_NODE="https://snnmt.angiang.gov.vn/node/6065"
NQ91_REF="91/2026/NQ-HĐND"
NQ91_TITLE="Nghị quyết 91/2026/NQ-HĐND Quy định mức chi sự nghiệp bảo vệ môi trường trên địa bàn tỉnh An Giang."
NQ91_PDF="https://snnmt.angiang.gov.vn/sites/default/files/2026/12/van-ban/nq-chi-su-nghiep-moi-truong-1089signedsignedsignedsigned.pdf"
NQ91_BAD_DATE="2026-10-30"
NQ91_ISSUE_DATE="2026-12-08"
SHAREPOINT_DATES={("vpddbqh-hdnd.angiang.gov.vn","484"):"08/12/2026"}


def sharepoint_key(url):
    try:
        p=urlsplit(str(url or ""));pairs=parse_qsl(p.query,keep_blank_values=True);q=dict(pairs)
        key=(p.hostname,q.get("itemID"))
        proof=SHAREPOINT.get(key)
        if (proof and p.scheme=="https" and p.netloc==p.hostname and p.path=="/trang/VanBan/chitietvb.aspx"
                and not p.fragment and len(pairs)==len(q) and q.get("loaivb")==proof[1]
                and (set(q)=={"itemID","loaivb"} or (set(q)=={"itemID","loaivb","lname"} and q["lname"]=="QuanLyVanBan"))):
            return key
    except ValueError:
        pass
    return None


def source_key(url):
    return node_key(url) or sharepoint_key(url)


def sharepoint_primary_url(url,key):
    proof=SHAREPOINT.get(key)
    if not proof:return ""
    try:
        p=urlsplit(str(url or ""))
        if (p.scheme=="https" and p.netloc==key[0] and not p.query and not p.fragment
                and unquote(p.path)==f"/Lists/QuanLyVanBan/Attachments/{key[1]}/{proof[2]}"):
            return canonicalize_url(url)
    except ValueError:
        pass
    return ""


def sharepoint_record(soup,page):
    key=sharepoint_key(page)
    if not key:return None
    number,_,_=SHAREPOINT[key]
    tables=soup.select("table.duthao_grid")
    matches=[]
    for table in tables:
        values={}
        for tr in table.find_all("tr"):
            cells=tr.find_all(["td","th"],recursive=False)
            if len(cells)!=2:continue
            label=clean_title(cells[0].get_text(" ",strip=True))
            if label in {"Số hiệu","Trích yếu nội dung","Ngày ban hành","Hình thức văn bản","Cơ quan ban hành","Download"}:
                if label in values:break
                values[label]=cells[1]
        else:
            if len(values)==6:matches.append(values)
    if len(matches)!=1:return None
    values=matches[0]
    def txt(label):return clean_title(values[label].get_text(" ",strip=True))
    expected_date=SHAREPOINT_DATES.get(key,"30/10/2026")
    if (normalize_document_number(txt("Số hiệu"))!=number or txt("Ngày ban hành")!=expected_date
            or txt("Hình thức văn bản")!="Nghị quyết" or txt("Cơ quan ban hành")!="Hội đồng nhân dân"):
        return None
    issue_date=parse_date(expected_date).date().isoformat()
    subject=txt("Trích yếu nội dung")
    if key==("vpddbqh-hdnd.angiang.gov.vn","484") and subject!="Nghị quyết quy định mức chi sự nghiệp bảo vệ môi trường trên địa bàn tỉnh An Giang":
        return None
    if "an giang" not in subject.casefold() or len(subject)<30:return None
    prefix=own_prefix(subject)
    if prefix and prefix!=number:return None
    title=subject if prefix else "Nghị quyết "+number+" "+re.sub(r"^Nghị quyết\s+","",subject,flags=re.I)
    candidates=[]
    for a in values["Download"].select("a[href]"):
        url=urljoin(page,a["href"])
        if main:=sharepoint_primary_url(url,key):
            candidates.append({"url":main,"number":number,"label":title,"number_basis":"angiang_own_detail",
                "angiang_catalogue":True,"catalogue_issue_date":issue_date,"catalogue_agency":"HĐND tỉnh An Giang",
                "article_url":page,"conflict":False,"draft_candidate":False})
        else:
            p=urlsplit(url)
            if (p.scheme=="https" and p.netloc==key[0] and not p.query and not p.fragment
                    and re.fullmatch(r"/Lists/QuanLyVanBan/Attachments/"+key[1]+r"/[^/]+\.(?:zip|rar)",unquote(p.path),re.I)):
                candidates.append({"url":canonicalize_url(url),"number":"","label":clean_title(a.get_text(" ",strip=True)),
                    "number_basis":"","article_url":page,"conflict":False,"draft_candidate":False})
    if len([c for c in candidates if c.get("angiang_catalogue")])!=1:return None
    return {"title":title,"doc_number":number,"doc_type":"Nghị quyết","agency":"HĐND tỉnh An Giang",
            "issue_date":issue_date,"published_date":None,"date_source":"issue_date_detail",
            "structured_number_evidence":True,"structured_issue_date_evidence":True,"structured_agency_evidence":True,
            "angiang_catalogue":True,"attachment_candidates":candidates}


def _field(body,name,label):
    nodes=body.select(":scope > .field--name-"+name)
    if len(nodes)!=1:
        return None
    labels=nodes[0].select(":scope > .field__label")
    items=nodes[0].select(":scope > .field__item")
    if len(labels)!=1 or clean_title(labels[0].get_text(" ",strip=True))!=label or len(items)!=1:
        return None
    return items[0]


def literal_file(url):
    try:
        p=urlsplit(str(url or ""))
        path=unquote(p.path)
        if (p.scheme=="https" and p.hostname==HOST and not p.username and not p.password
                and p.port in (None,443) and not p.query and not p.fragment
                and re.fullmatch(r"/sites/default/files/20\d{2}/(?:0[1-9]|1[0-2])/van-ban/[^/]+\.(?:pdf|docx?|rar|zip)",path,re.I)
                and not any(part in {".",".."} for part in path.split("/")) and "\\" not in path):
            return canonicalize_url(url)
    except ValueError:
        pass
    return ""


def own_prefix(title):
    """An explicit own heading is different from a number mentioned later."""
    m=re.match(r"^\s*(?:(?:Nghị quyết|Quyết định)\s+(?:số\s*)?)?(\d{1,7}/20\d{2}/(?:NQ-HĐND|QĐ-UBND))(?![\w/])",clean_title(title),re.I)
    return normalize_document_number(m[1]) if m else ""


def record(soup,page):
    if sharepoint_key(page):
        return sharepoint_record(soup,page)
    if not node_key(page):
        return None
    bodies=soup.select(".node__content")
    headings=soup.select("h1.post-title")
    if len(bodies)!=1 or len(headings)!=1:
        return None
    body=bodies[0]
    values={}
    for name,label in (("field-trich-yeu","Số ký hiệu"),("field-ngay-ban-hanh","Ngày ban hành"),
                       ("field-loai-van-ban","Loại văn bản"),("field-co-quan-ban-hanh","Cơ quan ban hành")):
        item=_field(body,name,label)
        if item is None:return None
        values[name]=clean_title(item.get_text(" ",strip=True))
        if name=="field-ngay-ban-hanh":
            times=item.select(":scope > time[datetime]")
            if len(times)!=1:return None
            stamped=parse_date(times[0]["datetime"])
    raw=values["field-trich-yeu"]
    number=normalize_document_number(raw)
    m=re.fullmatch(r"([1-9]\d{0,6})/(20\d{2})/(NQ-HĐND|QĐ-UBND)",number)
    date=values["field-ngay-ban-hanh"]
    day=parse_date(date)
    if (not m or re.sub(r"\s*/\s*","/",raw).upper()!=number or not day or not stamped
            or not re.fullmatch(r"\d{1,2}/\d{1,2}/20\d{2}",date)
            or day.date()!=stamped.date() or day.year!=int(m[2])):
        return None
    kind,agency=BODY[m[3]]
    if values["field-loai-van-ban"]!=kind or values["field-co-quan-ban-hanh"]!=agency:
        return None
    subject=clean_title(headings[0].get_text(" ",strip=True))
    leading=own_prefix(subject)
    if len(subject)<18 or is_draft_title(subject) or (leading and leading!=number):
        return None
    title=subject if leading else f"{kind} {number} {subject}"
    files=body.select(":scope > .field--name-field-van-ban")
    candidates=[]
    if len(files)==1 and [clean_title(x.get_text(" ",strip=True)) for x in files[0].select(":scope > .field__label")]==["Tập tin"]:
        for node in files[0].select(".field__item a[href]"):
            url=literal_file(urljoin(page,node["href"]))
            if url and url not in {x["url"] for x in candidates}:
                candidates.append({"url":url,"label":clean_title(node.get_text(" ",strip=True)),
                                   "number":"","article_url":page,"number_basis":"","conflict":False,"draft_candidate":False})
    pdfs=[x for x in candidates if urlsplit(x["url"]).path.lower().endswith(".pdf")]
    if len(pdfs)==1:
        proof=pdfs[0]
        proof.update(number=number,label=title,number_basis="angiang_own_detail",
                     angiang_catalogue=True,catalogue_issue_date=day.date().isoformat(),catalogue_agency=agency)
    issue_day=day.date().isoformat()
    conflict=False
    if node_key(page)==NQ91_NODE:
        if (number!=NQ91_REF or title!=NQ91_TITLE or len(pdfs)!=1 or pdfs[0]["url"]!=NQ91_PDF
                or issue_day not in (NQ91_BAD_DATE,NQ91_ISSUE_DATE)):
            return None
        conflict=issue_day==NQ91_BAD_DATE
    result={"title":title,"doc_number":number,"doc_type":kind,"agency":agency,
            "issue_date":"" if conflict else issue_day,"published_date":None,"date_source":"" if conflict else "issue_date_detail",
            "structured_number_evidence":True,"structured_issue_date_evidence":not conflict,"structured_agency_evidence":True,
            "angiang_catalogue":True,"attachment_candidates":candidates}
    if conflict:
        result.update(angiang_catalogue_date_conflict=True,catalogue_reported_date=issue_day)
    return result


def contradicts(row,detail):
    """Never override a previous explicit own number/header or structured proof."""
    supplied=normalize_document_number(row.get("doc_number"))
    leading=own_prefix(row.get("title",""))
    number=detail["doc_number"]
    if leading and leading!=number:
        return True
    if supplied and supplied!=number and (row.get("structured_number_evidence")
            or row.get("catalog_number_evidence") or row.get("header_evidence")
            or row.get("date_source")=="document_first_page"):
        return True
    return False


def catalogue_status(title,number,kind,evidence,issue_date=None):
    row=evidence or {}
    if (not source_key(row.get("source_url") or row.get("link")) or kind not in {"Nghị quyết","Quyết định"}
            or is_draft_title(title)):
        return ""
    n=normalize_document_number(number)
    m=re.fullmatch(r"[1-9]\d{0,6}/(20\d{2})/(NQ-HĐND|QĐ-UBND)",n)
    day=parse_date(issue_date or row.get("issue_date") or row.get("verified_date"))
    if node_key(row.get("source_url") or row.get("link"))==NQ91_NODE and (
            n!=NQ91_REF or not day or day.date().isoformat()!=NQ91_ISSUE_DATE
            or (row.get("angiang_catalogue_date_conflict") and not (
                row.get("header_evidence") and row.get("date_source")=="document_first_page"))):
        return "pending"
    if (not m or not day or day.year!=int(m[1]) or normalize_document_number(row.get("doc_number"))!=n
            or row.get("detail_identity_conflict") or row.get("date_conflict")
            or not all(row.get(k) is True for k in ("angiang_catalogue","structured_number_evidence","structured_issue_date_evidence","structured_agency_evidence"))
            or (kind,clean_title(row.get("agency")))!=BODY[m[2]]):
        return "pending"
    return "verified"


def verified_file(row,header,url,kind):
    """A PDF leaf must agree with the own labelled node's issuer, number/day."""
    n=normalize_document_number(row.get("number") or row.get("doc_number"))
    m=re.fullmatch(r"[1-9]\d{0,6}/20\d{2}/(NQ-HĐND|QĐ-UBND)",n)
    day=parse_date(row.get("catalogue_issue_date"));issued=parse_date(header.get("issue_date"))
    if not m or not day or not issued:
        return False
    expected_kind,agency=BODY[m[1]]
    hdr=clean_title(header.get("agency"))
    pattern=r"(?:HĐND|Hội đồng nhân dân) tỉnh An Giang" if m[1]=="NQ-HĐND" else r"(?:UBND|Ủy ban nhân dân) tỉnh An Giang"
    page=row.get("article_url") or row.get("discovery_article_url")
    if node_key(page):
        a,b=literal_file(row.get("url") or row.get("link")),literal_file(url)
    elif key:=sharepoint_key(page):
        a,b=sharepoint_primary_url(row.get("url") or row.get("link"),key),sharepoint_primary_url(url,key)
    else:
        return False
    date_ok=day.date()==issued.date()
    if node_key(page)==NQ91_NODE:
        date_ok=(n==NQ91_REF and a==NQ91_PDF and b==NQ91_PDF
                 and day.date().isoformat() in (NQ91_BAD_DATE,NQ91_ISSUE_DATE)
                 and issued.date().isoformat()==NQ91_ISSUE_DATE)
    return bool(date_ok and kind=="pdf" and row.get("catalogue_agency")==agency and re.fullmatch(pattern,hdr,re.I)
                and header.get("header_evidence") and normalize_document_number(header.get("doc_number"))==n
                and header.get("doc_type")==expected_kind and a and b and unquote(a)==unquote(b))


# Exact acknowledged historical rows independently checked against original
# 74 and 81 signed PDFs (30 Oct). These read-time aliases only prevent a
# second delivery; the bad visible row remains for guarded reconciliation.
HISTORIC={
 "https://snnmt.angiang.gov.vn/node/6059":("16/2025/NQ-HĐND","74/2026/NQ-HĐND","216de14faabcab3b0e27fbb9b86bafa0d4f40370838671b708742e2ac37f6ae5"),
 "https://snnmt.angiang.gov.vn/node/6013":("81/2026/NQ-HĐND","81/2026/NQ-HĐND","c51cd857e47473afe3842024014d8879a4eb2eee94f114b9bd7101cb20e0c1c5")
}
OLD_AGENCY="Sở Tư pháp An Giang - Sở Nông nghiệp và Môi trường - Văn bản quy phạm pháp luật"
HISTORIC_TITLES={
  "https://snnmt.angiang.gov.vn/node/6013": "Nghị quyết số 81/2026/NQ-HĐND Quy định hỗ trợ tiền đóng bảo hiểm xã hội cho người tham gia bảo hiểm xã hội tự nguyện trên địa bàn tỉnh An Giang",
  "https://snnmt.angiang.gov.vn/node/6059": "Sửa đổi, bổ sung Bảng giá đất lần đầu tỉnh An Giang áp dụng từ ngày 01 tháng 01 năm 2026 ban hành kèm theo Nghị quyết số 16/2025/NQ-HĐND ngày 30 tháng 12 năm 2025 được sửa đổi, bổ sung tại Nghị quyết số 01/2026/NQ-HĐND ngày 14 tháng 3 năm 2026 của Hội đồn"
}


@lru_cache(maxsize=1)
def observed_legacy_audits():
    """Pinned public evidence; never fetch a Sheet or registry during indexing."""
    try:
        data=json.loads((Path(__file__).resolve().parents[1]/"angiang_legacy_identity_audits.json").read_text(encoding="utf-8"))
        return data if (data.get("schema_version")==1
                        and isinstance(data.get("legacy_rows"),dict)
                        and isinstance(data.get("proofs"),dict)) else {}
    except (OSError,ValueError,AttributeError):
        return {}


def observed_legacy_alias(row,identity):
    """Only exact legacy rows seen in *both* Sheet tables and immutable memory.

    Old imports may lack a receipt/fingerprint in runtime. The visible/hidden
    fingerprint and stored key were independently matched for these ten rows;
    the public primary signed PDF establishes locality/own number. Do not
    synthesize a receipt or use a similar headline to map another document.
    """
    from .normalizer import make_fingerprint
    from .deduplication import document_identity,collective_comparison_key
    audits=observed_legacy_audits()
    e=audits.get("legacy_rows",{}).get(row.get("link",""))
    required={"legacy_key","link","doc_number","title","agency","fingerprint","stored_fingerprint",
              "stored_doc_type","stored_document_date","stored_date_basis","canonical_identity"}
    if (not isinstance(e,dict) or not required.issubset(e) or identity!=e["legacy_key"]
            or any(row.get(k)!=e[k] for k in ("link","doc_number","title","agency"))):
        return ""
    n=e["doc_number"];p=audits.get("proofs",{}).get(n,{})
    if not isinstance(p,dict):return ""
    day=parse_date(p.get("issue_date"))
    if (not day or p.get("doc_number")!=n or not re.fullmatch(r"[a-f0-9]{64}",p.get("sha256",""))
            or not re.fullmatch(r"\d+/20\d{2}/(?:QĐ-UBND|NQ-HĐND)",n)
            or make_fingerprint(n,e["title"])!=e["fingerprint"]
            or row.get("fingerprint") not in (e["stored_fingerprint"],e["fingerprint"])
            or row.get("doc_type") not in (e["stored_doc_type"],document_type_from_number(n))
            or row.get("document_date") not in (e["stored_document_date"],p["issue_date"])
            or row.get("date_basis") not in (e["stored_date_basis"],"issue_date","issue_date_detail","issue_date_attachment")
            or row.get("sheets_receipt") not in (None,[n,e["agency"],canonicalize_url(e["link"])])):
        return ""
    agency=BODY[n.split("/")[-1]][1]
    if p.get("agency")!=agency or str(day.year)!=n.split("/")[1]:
        return ""
    alias=document_identity(n,e["title"],agency,e["link"],str(day.year))
    return alias if alias==e["canonical_identity"] and collective_comparison_key(alias) else ""


def audited_date_conflict_row(row):
    """Hold the exact already received wrong-date duplicate, never replay it."""
    from .normalizer import make_fingerprint
    return bool(row.get("link")==NQ91_NODE and row.get("doc_number")==NQ91_REF
                and row.get("agency")==BODY["NQ-HĐND"][1] and row.get("title")==NQ91_TITLE
                and row.get("doc_type")=="Nghị quyết" and row.get("document_date")==NQ91_BAD_DATE
                and row.get("fingerprint")==make_fingerprint(NQ91_REF,NQ91_TITLE)
                and row.get("sheets_receipt")==[NQ91_REF,BODY["NQ-HĐND"][1],NQ91_NODE])


def audited_legacy_alias(row,identity=None):
    from .normalizer import make_fingerprint
    from .deduplication import document_identity
    url=row.get("link","")
    proof=HISTORIC.get(url)
    if not proof:return observed_legacy_alias(row,identity or row.get("identity"))
    old,correct,fingerprint=proof
    title=row.get("title","")
    if (row.get("doc_number")!=old or row.get("agency")!=OLD_AGENCY or row.get("doc_type")!="Nghị quyết"
            or title!=HISTORIC_TITLES[url] or row.get("fingerprint")!=fingerprint or make_fingerprint(old,title)!=fingerprint
            or row.get("document_date")!="2026-10-30" or row.get("date_basis")!="source_posted_date"
            or row.get("sheets_receipt")!=[old,OLD_AGENCY,url]):
        return ""
    return document_identity(correct,title,"HĐND tỉnh An Giang",url,"2026")
