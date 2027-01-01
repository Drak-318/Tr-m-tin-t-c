"""Read only the observed public school law table; posting metadata is not issuance evidence."""
import re
from urllib.parse import urljoin, urlsplit
from .normalizer import clean_title, normalize_document_number, document_type_from_number, parse_date, extract_doc_info
from .source_urls import school_law_listing_page, school_law_detail_id

HEADERS=["Số ký hiệu · trích yếu · ngày đăng · cơ quan","Tệp đính kèm"]


def human_verification_page(soup,page_url):
    """Recognize the exact observed human-check page, not empty catalogues."""
    if school_law_listing_page(page_url) is None:
        return False
    text=clean_title(soup.get_text(" ",strip=True)).casefold()
    return all(marker in text for marker in (
        "your support id is:",
        "this question is for testing whether you are a human visitor and to prevent automated spam submission",
        "what code is in the image?",
    ))


REGIONAL_SCHOOLS = {"ththanhxuantrung.hanoi.edu.vn","thcsnguyenhuetanphu.hcm.edu.vn"}


def internal_school_plan(title,number,kind,evidence=None):
    """Exclude own school operation plans, not external documents hosted there.

    The Nguyen Hue school catalogue section 104518 contains school-issued
    KH-NH plans; the observed labelled detail pages identify the principal
    as signer. Scope the wider family to that exact host/section and suffix.
    Other regional school routes retain the narrower monthly-plan guard.
    """
    row=evidence or {}
    for value in (row.get("discovery_article_url"),row.get("source_url"),row.get("link")):
        p=urlsplit(value or "")
        if (p.scheme=="https" and p.netloc in REGIONAL_SCHOOLS
                and re.fullmatch(r"/ke-hoach-bao-cao-nha-truong/[^/]+/vbct/\d+/\d+/?",p.path)
                and kind=="Kế hoạch"
                and re.fullmatch(r"\d{1,7}/KH-NH",normalize_document_number(number))):
            # A school may host ministry or ward documents; require its own
            # KH-NH series and the school planning category, not host alone.
            if (p.netloc=="thcsnguyenhuetanphu.hcm.edu.vn"
                    and re.search(r"/vbct/104518/\d+/?$",p.path)
                    and re.match(r"^\s*Kế hoạch\b",clean_title(title),re.I)):
                return True
            if re.match(r"^\s*(?:Kế hoạch\s+\d{1,7}/KH-NH\s+)?(?:Kế hoạch\s+)?công tác tháng\s+\d{1,2}(?:\s*[,]\s*\d{1,2})?/20\d{2}\s*[-–—]\s*năm học\s*:\s*20\d{2}\s*[-–]\s*20\d{2}\s*$",clean_title(title),re.I):
                return True
    return False


def regional_listing(url):
    parsed = urlsplit(url)
    return (parsed.scheme == "https" and parsed.netloc in REGIONAL_SCHOOLS
            and bool(re.fullmatch(r"/[^/]+/vbplus/\d+/\d+/\d+/\d+/?", parsed.path)))


def implementation_subject_reference(page,title,kind):
    """A regional school's implementing dispatch title cites, not owns, a TT/NĐ.

    This only gates reverse-subject search. Independent attachment discovery
    and the normal review lane remain unchanged, including a genuine attached
    original. Never derive a local own number from the title.
    """
    target=urlsplit(page)
    if (target.scheme!="https" or target.netloc not in REGIONAL_SCHOOLS
            or not re.fullmatch(r"/[^/]+/[^/]+/vbct/\d+/\d+/?",target.path)
            or kind not in {"Thông tư","Nghị định"}):
        return ""
    match=re.match(r"^Triển khai thực hiện\s+"+re.escape(kind)+r"\s+(?:số\s*)?(\d{1,7}/20\d{2}/[A-ZĐ0-9-]+)(?![\w/])",clean_title(title),re.I)
    if not match:
        return ""
    ref=normalize_document_number(match[1])
    return ref if document_type_from_number(ref)==kind else ""


def catalogue_rows(soup,page_url):
    regional = regional_listing(page_url)
    if not regional and school_law_listing_page(page_url) is None:
        return None
    tables=[table for table in soup.find_all("table")
            if [clean_title(x.get_text(" ",strip=True)) for x in table.find_all("th")]==HEADERS]
    if len(tables)!=1:
        return None
    result=[]
    seen=set()
    for row in tables[0].find_all("tr"):
        cells=row.find_all("td",recursive=False)
        if not cells:
            continue
        if len(cells)!=2 or "qi-vb-trich" not in cells[0].get("class",[]) or "qi-vb-tep" not in cells[1].get("class",[]):
            return None
        title_node=cells[0].select_one("a.qi-vb-ten[href]")
        number_node=cells[0].select_one(".qi-vb-so")
        date_node=cells[0].select_one(".qi-vb-ngay[title='Ngày đăng']")
        if title_node is None or date_node is None:
            return None
        link=urljoin(page_url,title_node["href"])
        if regional:
            target = urlsplit(link)
            if (target.scheme!="https" or target.netloc!=urlsplit(page_url).netloc
                    or not re.search(r"/vbct/\d+/\d+/?$",target.path)):
                return None
            detail = target.path
        else:
            detail=school_law_detail_id(link)
        title=clean_title(title_node.get_text(" ",strip=True))
        if not detail or not title or detail in seen:
            return None
        seen.add(detail)
        # The CMS uses Icelandic eth Ð in the dedicated Vietnamese serial
        # cell (NÐ-CP, TT-BGDÐT, NQ-HÐND, QÐ-BGDÐT), not in the subject.
        # Older catalogue rows (and potentially newly published unnumbered
        # notices) omit the serial element entirely. This is equivalent to a
        # blank serial, not an invalid table. Do not discard numbered siblings
        # or infer the own number from a potentially cited title.
        raw=clean_title(number_node.get_text(" ",strip=True) if number_node is not None else "").replace("Ð","Đ").replace("ð","đ")
        number=normalize_document_number(raw)
        posted_raw=clean_title(date_node.get_text(" ",strip=True))
        day=parse_date(posted_raw) if re.fullmatch(r"\d{1,2}/\d{1,2}/20\d{2}",posted_raw) else None
        # The date is explicitly publication and the department is the poster,
        # not the issuing authority. The ordinary header/review pipeline
        # supplies the real issue date and original attachment.
        item={"title":title,"link":link,"published_date":None,
              "source_published_date":day.date().isoformat() if day else None,
              "school_law_catalogue":True}
        if regional:
            item["require_original_header"]=True
        title_kind,title_number=extract_doc_info(title)
        title_ref=normalize_document_number(title_number)
        explicit_title=bool(title_kind and re.match(r"^"+re.escape(title_kind)+r"\s+(?:số\s*)?\d",title,re.I))
        if number and raw.upper()==number and (not explicit_title or not title_ref or title_ref==number):
            item.update(doc_number=number,structured_number_evidence=True)
            kind=document_type_from_number(number)
            if kind:
                item["doc_type"]=kind
        else:
            # Preserve the detail for file discovery, not as a title-derived
            # original. It may cite another numbered instrument.
            item["_sitemap_attachment_only"]=True
        result.append(item)
    return result


def next_page(soup,page_url):
    current=school_law_listing_page(page_url)
    if current is None:
        return None
    for node in soup.select("a[title='Trang sau'][href]"):
        link=urljoin(page_url,node["href"])
        if school_law_listing_page(link)==current+1:
            return link
    return None
