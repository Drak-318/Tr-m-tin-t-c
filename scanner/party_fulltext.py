"""Strict first-party publication of complete Party conclusion text (not PDF proof)."""
import re
from urllib.parse import urlsplit, urljoin, parse_qsl
from .normalizer import clean_title, normalize_document_number, parse_date

ROOT="https://dangcongsan.vn/tin-tuc/huong-dan-cong-tac-dang?menuId=6825579653d58aefae04bfb5"
MENU=("menuId","6825579653d58aefae04bfb5")
CATEGORY=("categoryId","3000065")


def article_key(value):
    try:
        p=urlsplit(str(value or ""))
        if (p.scheme!="https" or p.netloc!="dangcongsan.vn" or p.fragment
                or not re.fullmatch(r"/(?:tin-hoat-dong|tin-tuc/huong-dan-cong-tac-dang)/[a-z0-9-]+\.html",p.path)):
            return ""
        q=parse_qsl(p.query,keep_blank_values=True)
        if not q or q==[MENU] or (len(q)==2 and set(q)=={MENU,CATEGORY}):
            return "https://dangcongsan.vn"+p.path
    except ValueError:
        pass
    return ""


def listing_rows(soup,page_url):
    if page_url!=ROOT:
        return None
    cards=soup.select(".top-hightlight .title-lg a[href], section.section-list .article-title a[href]")
    if not cards:
        return None
    rows={}
    for anchor in cards:
        title=clean_title(anchor.get_text(" ",strip=True))
        key=article_key(urljoin(page_url,anchor["href"]))
        if not key or not re.match(r"^(?:(?:Bộ Chính trị|Ban Bí thư)\s+(?:ban hành|ký ban hành)\s+kết luận\b|Kết luận\s+của\s+(?:Bộ Chính trị|Ban Bí thư)\b)",title,re.I):
            continue
        rows.setdefault(key,{"title":title,"link":key,"published_date":None})
    return list(rows.values())


# An exact official introductory paragraph identifies the signed conclusion,
# separately from the document text. Do not match a cited number in an
# unrelated paragraph or a generic headline about a meeting.
LEAD=re.compile(
    r"^\(ĐCSVN\)\s*[-–]\s*Ngày\s+(\d{1,2}/\d{1,2}/20\d{2}),\s+"
    r"đồng chí\s+[A-Za-zÀ-ỹĐđ]+(?:\s+[A-Za-zÀ-ỹĐđ]+){1,5},\s+Ủy viên Bộ Chính trị,\s+"
    r"Thường trực Ban Bí thư\s+thay mặt\s+(Bộ Chính trị|Ban Bí thư)\s+"
    r"(?:đã\s+)?ký ban hành Kết luận số\s+(\d+-KL/TW)\s+về\s+(.+?)\.?$",re.I
)
MARKER=re.compile(r"^Nội dung Kết luận số\s+(\d+-KL/TW)\s+như sau\s*:\s*$",re.I)


def metadata(soup,page_url):
    key=article_key(page_url)
    if not key:
        return {}
    articles=soup.select("article.article-new")
    if len(articles)!=1:
        return {}
    briefs=articles[0].select(".article-brief p")
    bodies=articles[0].select(".content-detail")
    if len(briefs)!=1 or len(bodies)!=1:
        return {}
    lead=LEAD.fullmatch(clean_title(briefs[0].get_text(" ",strip=True)))
    if not lead:
        return {}
    day=parse_date(lead[1])
    number=normalize_document_number(lead[3])
    issuer={"bộ chính trị":"Bộ Chính trị","ban bí thư":"Ban Bí thư"}.get(lead[2].casefold())
    subject=clean_title(lead[4]).rstrip(".")
    if not day or not issuer or not re.fullmatch(r"\d+-KL/TW",number) or len(subject)<40:
        return {}
    paras=[clean_title(p.get_text(" ",strip=True)) for p in bodies[0].find_all("p")]
    markers=[(i,MARKER.fullmatch(t)) for i,t in enumerate(paras) if MARKER.fullmatch(t)]
    if len(markers)!=1 or markers[0][0]>3 or normalize_document_number(markers[0][1][1])!=number:
        return {}
    remaining=[t for t in paras[markers[0][0]+1:] if len(t)>=40]
    if len(remaining)<3 or sum(map(len,remaining))<600:
        return {}
    return {"link":key,"source_url":key,"title":f"Kết luận số {number} ngày {day.strftime('%d/%m/%Y')} của {issuer} về {subject}",
            "doc_type":"Kết luận","doc_number":number,"agency":issuer,"issue_date":day.date().isoformat(),
            "published_date":None,"structured_number_evidence":True,"structured_issue_date_evidence":True,
            "structured_agency_evidence":True,"metadata_extracted_from":"official_party_fulltext",
            "date_source":"official_party_fulltext","attachment_status":"Toàn văn trên cổng Đảng; chưa xác minh PDF"}
