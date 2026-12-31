"""Own-source metadata and original file gate for two observed public layouts.

The ministry's slash-separated catalogue number and a province's subject-only
announcement are not delivery identities. Verify the sole public original.
"""
import re
from urllib.parse import urlsplit,urljoin
from .normalizer import clean_title,normalize_document_number,parse_date,document_identity,canonicalize_url

MOIT_PAGE="https://moit.gov.vn/van-ban-phap-luat/van-ban-phap-quy/thong-tu-ban-hanh-quy-chuan-ky-thuat-quoc-gia-ve-cua-hang-xang-dau.html"
MOIT_PDF="https://moit.gov.vn/upload/2005517/20261231/92_2026_TT_BCT_ngay_30_12_2026_adeff.pdf"
MOIT_SHA="f74344e48d48a8821bfa2f3db8517db58650bc83737aed51131d9a6438fb9531"
DN_PAGE="https://dongnai.gov.vn/vi/news/Tin-chi-dao-dieu-hanh/quyet-dinh-quy-dinh-muc-chi-dam-bao-cho-viec-to-chuc-thuc-hien-boi-thuong-ho-tro-tai-dinh-cu-khi-nha-nuoc-thu-hoi-dat-tren-dia-ban-thanh-pho-dong-nai-65582.html"
DN_PDF="https://dongnai.gov.vn/uploads/binhphuoc/news/2026_12/150_qdqppl_qppl_2026.pdf"
DN_SHA="c9055749243b6ccc1cca70e93263a40d554059dfb0b7fa5455bdef4106f7f5b2"
DN_SUBJECT="Quy định mức chi đảm bảo cho việc tổ chức thực hiện bồi thường, hỗ trợ, tái định cư khi Nhà nước thu hồi đất trên địa bàn thành phố Đồng Nai"
MOIT_SUBJECT="Ban hành Quy chuẩn kỹ thuật quốc gia về cửa hàng xăng dầu"
AUDITS={
    MOIT_SHA:{"doc_number":"92/2026/TT-BCT","doc_type":"Thông tư","agency":"Bộ Công Thương","issue_date":"2026-12-30","title":MOIT_SUBJECT},
    DN_SHA:{"doc_number":"150/2026/QĐ-UBND","doc_type":"Quyết định","agency":"UBND thành phố Đồng Nai","issue_date":"2026-12-30","title":DN_SUBJECT},
}


def reviewed_bytes(digest):
    row=AUDITS.get(digest)
    return {**row,"header_evidence":True,"issuer_masthead_parser":2,"issuer_masthead_evidence":True,
            "verification_method":"reviewed_scan_sha256"} if row else {}


def exact_refresh(url,row,digest):
    return bool({MOIT_PDF:MOIT_SHA,DN_PDF:DN_SHA}.get(url)==digest and digest in AUDITS
                and any(row.get(k)!=v for k,v in reviewed_bytes(digest).items()))


def route(url):
    try:
        p=urlsplit(str(url or ""))
        if p.scheme!="https" or p.username or p.password or p.port not in (None,443) or p.query or p.fragment:
            return ""
        if p.netloc=="moit.gov.vn" and re.fullmatch(r"/van-ban-phap-luat/van-ban-phap-quy/thong-tu-[^/]+\.html",p.path,re.I):
            return "moit"
        if p.netloc=="dongnai.gov.vn" and re.fullmatch(r"/vi/news/Tin-chi-dao-dieu-hanh/quyet-dinh-[^/]+-\d+\.html",p.path,re.I):
            return "dongnai"
    except ValueError:pass
    return ""


def pending(row):
    key=route(row.get("source_url") or row.get("link"))
    if not key:return False
    expected_kind="Thông tư" if key=="moit" else "Quyết định"
    title=clean_title(row.get("title"))
    if not (row.get("doc_type")==expected_kind or re.match(r"^"+re.escape(expected_kind)+r"\b",title,re.I)):
        return False
    if row.get("header_evidence") and row.get("date_source")=="document_first_page":
        number=normalize_document_number(row.get("doc_number"))
        return not (row.get("agency") in ({"Bộ Công Thương"} if key=="moit" else {"UBND tỉnh Đồng Nai","UBND thành phố Đồng Nai"})
                    and re.fullmatch(r"\d{1,7}/20\d{2}/"+("TT-BCT" if key=="moit" else "QĐ-UBND"),number)
                    and row.get("attachment_kind")=="pdf")
    return True


def _subject(title,kind,number=""):
    text=clean_title(title)
    return re.sub(r"^"+re.escape(kind)+r"\s+(?:(?:số\s*)?"+re.escape(number)+r"\s+)?","",text,flags=re.I) if number else re.sub(r"^"+re.escape(kind)+r"\s+","",text,flags=re.I)


def _file(page,raw,pattern):
    try:
        target=urlsplit(urljoin(page,raw))
        if (target.scheme=="https" and target.netloc==urlsplit(page).netloc and not target.query
                and target.fragment in {"","zoom=100"} and re.fullmatch(pattern,target.path,re.I)):
            return canonicalize_url(target._replace(fragment="").geturl())
    except ValueError:pass
    return ""


def candidate(soup,page):
    key=route(page)
    if key=="moit":
        blocks=soup.select(".legal-document-detailLayout-default")
        if len(blocks)!=1:return {}
        fields={}
        for tr in blocks[0].select(".table-responsive table tr"):
            cells=tr.find_all("td",recursive=False)
            for a,b in zip(cells,cells[1:]):
                if "td-title" not in a.get("class",[]):continue
                label=clean_title(a.get_text(" ",strip=True))
                if label in fields:return {}
                fields[label]=clean_title(b.get_text(" ",strip=True))
        raw=fields.get("Số hiệu","")
        m=re.fullmatch(r"(?:Số:\s*)?(\d{1,7})/(20\d{2})/TT[-/]BCT",raw,re.I)
        day=parse_date(fields.get("Ngày ban hành"))
        if not m or not day or day.year!=int(m[2]) or fields.get("Cơ quan ban hành")!="Bộ Công Thương" or fields.get("Loại tài liệu")!="Thông tư":return {}
        number=f"{m[1]}/{m[2]}/TT-BCT"
        subject=_subject(fields.get("Tiêu đề văn bản",""),"Thông tư",number)
        frames=blocks[0].select(".detail-content iframe[src]")
        if len(frames)!=1 or len(subject)<12:return {}
        file=_file(page,frames[0]["src"],r"/upload/2005517/20\d{6}/[^/]+\.pdf")
        if not file:return {}
        return {"doc_number":number,"issue_date":day.date().isoformat(),"doc_type":"Thông tư","agency":"Bộ Công Thương","title":subject,"url":file}
    if key=="dongnai":
        heads=soup.select("h1.title");bodies=soup.select("#news-bodyhtml")
        if len(heads)!=1 or len(bodies)!=1:return {}
        title=_subject(heads[0].get_text(" ",strip=True),"Quyết định")
        matches=[]
        for p in bodies[0].find_all("p",limit=6):
            text=clean_title(p.get_text(" ",strip=True))
            m=re.match(r"^Ngày (\d{1,2}/\d{1,2}/20\d{2}),\s*Ủy ban nhân dân (tỉnh|thành phố) Đồng Nai ban hành Quyết định số (\d{1,7}/20\d{2}/QĐ-UBND)\s+(.+?)(?:\s*\(\s*Đính kèm:.*)?$",text,re.I)
            if not m:continue
            day=parse_date(m[1]);num=normalize_document_number(m[3]);subject=clean_title(m[4]).rstrip(" .")
            if not day or day.year!=int(num.split("/")[1]) or subject.casefold()!=title.rstrip(" .").casefold():continue
            urls=set()
            for a in p.select("a[href]"):
                label=clean_title(a.get_text(" ",strip=True))
                if label.casefold()!=("Quyết định số "+num).casefold():continue
                file=_file(page,a["href"],r"/uploads/(?:binhphuoc|dongnai)/news/20\d{2}_\d{2}/[^/]+\.pdf")
                if file:urls.add(file)
            if len(urls)==1:
                matches.append({"doc_number":num,"issue_date":day.date().isoformat(),"doc_type":"Quyết định","agency":"UBND "+m[2].casefold()+" Đồng Nai","title":title,"url":next(iter(urls))})
        return matches[0] if len(matches)==1 else {}
    return {}


def verified_record(row,lead,header,page):
    if not lead:return {}
    number=lead["doc_number"];kind=lead["doc_type"]
    known=normalize_document_number(row.get("doc_number"))
    # MOIT slash typo belongs only to the labelled own table, not a generic
    # rewrite of another source's reference.
    if known and known!=number and not (route(page)=="moit" and known.replace("/TT/BCT","/TT-BCT")==number):
        return {}
    if row.get("structured_issue_date_evidence"):
        old=parse_date(row.get("issue_date"))
        if not old or old.date().isoformat()!=lead["issue_date"]:return {}
    if row.get("structured_agency_evidence") and clean_title(row.get("agency")).casefold()!=lead["agency"].casefold():return {}
    if not (header.get("header_evidence") and normalize_document_number(header.get("doc_number"))==number
            and header.get("doc_type")==kind and header.get("issue_date")==lead["issue_date"]
            and clean_title(header.get("agency")).casefold()==lead["agency"].casefold()
            and _subject(header.get("title"),kind,number).casefold()==lead["title"].casefold()):
        return {}
    return {**header,"agency":lead["agency"],"title":lead["title"],"source_url":page,
            "link":lead["url"],"attachment_url":lead["url"],"pdf_url":lead["url"],
            "attachment_kind":"pdf","date_source":"document_first_page","official_subject_original":True}


def fetch_verified(session,soup,page,row,config):
    from .document_header import fetch_document_header
    if canonicalize_url(row.get("source_url") or row.get("link"))!=canonicalize_url(page) or not route(page):
        return {},"OFFICIAL_SUBJECT_ROUTE_MISMATCH"
    lead=candidate(soup,page)
    if not lead:return {},"OFFICIAL_SUBJECT_METADATA_UNVERIFIED"
    settings={**config,"require_issuer_masthead":True}
    header=fetch_document_header(session,lead["url"],"pdf",[urlsplit(page).hostname],settings)
    exact=verified_record(row,lead,header,page)
    return exact, "" if exact else (settings.get("_header_error") or "OFFICIAL_SUBJECT_HEADER_UNVERIFIED")


def review_lead(row,source):
    if not pending(row):return None
    page=row.get("source_url") or row.get("link")
    return {"title":row.get("title",""),"link":page,"doc_number":normalize_document_number(row.get("doc_number")),
            "doc_type":"Thông tư" if route(page)=="moit" else "Quyết định",
            "identity":document_identity("","","",page),"source_group":source.get("group",""),
            "review_lead":True,"require_original_header":True,"verification_priority":44,
            "reason":"Trang chính thức có trích yếu; cần xác minh số hiệu, ngày, cơ quan trên bản gốc."}


def dongnai_received_alias(row,identity):
    """Only exact previously received numberless row; do not globally equate local serials."""
    if (identity=="url:"+DN_PAGE and row.get("doc_number")=="" and row.get("link")==DN_PAGE
            and row.get("agency")=="UBND tỉnh Đồng Nai - Chỉ đạo điều hành"
            and row.get("title")=="Quyết định "+DN_SUBJECT[:1].lower()+DN_SUBJECT[1:]
            and row.get("document_date")=="2026-12-31"
            and row.get("fingerprint")=="b673cebb7bcb9d6cd300da7a0bd77a1e1273cb5e4307e3e27643936e49e474c6"
            and row.get("sheets_receipt")==["","UBND tỉnh Đồng Nai - Chỉ đạo điều hành",DN_PAGE]):
        return document_identity("150/2026/QĐ-UBND",DN_SUBJECT,"UBND thành phố Đồng Nai",DN_PAGE,"2026")
    return ""
