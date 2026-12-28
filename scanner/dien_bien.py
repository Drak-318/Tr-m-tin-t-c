"""Parser for public Domino legal tables with attachment icons and separate cells."""
from bs4 import BeautifulSoup
from urllib.parse import urljoin,urlsplit
from .normalizer import clean_title,normalize_document_number,document_type_from_number,canonicalize_url
from .date_verifier import parse_date

def parse_dien_bien_table(html,page_url,config):
    soup=BeautifulSoup(html,"html.parser")
    records=[]
    for tr in soup.select("tr"):
        cells=tr.find_all("td",recursive=False)
        if len(cells)!=5: continue
        number=normalize_document_number(cells[1].get_text(" ",strip=True))
        issued=parse_date(cells[2].get_text(" ",strip=True))
        agency=clean_title(cells[3].get_text(" ",strip=True))
        title=clean_title(cells[4].get_text(" ",strip=True))
        if not number or not issued or not agency or not title: continue
        anchor=cells[0].find("a",href=True)
        if not anchor: continue
        raw=anchor["href"].strip()
        if not raw or raw.startswith(("#","javascript:","mailto:")): continue
        url=canonicalize_url(urljoin(page_url,raw))
        if urlsplit(url).hostname!=urlsplit(page_url).hostname: continue
        record={"title":title,"link":url,"doc_number":number,"doc_type":document_type_from_number(number),
                "agency":agency,"issue_date":issued.strftime("%Y-%m-%d"),"published_date":None}
        # The first column explicitly identifies a file, even if the anchor has only an icon.
        record["attachment_candidates"]=[{"url":url,"label":"Tài liệu đính kèm","number":number,"scan":False,"score":100}]
        records.append(record)
    return records,soup


def verified_collective_to_chair(item, header, verified_url, listed_number):
    """Correct a demonstrable UBND/CTUBND catalogue label, not arbitrary conflicts.

    Require the registered official Domino file, matching bare serial,
    same own issue date, same exact subject and positive chair masthead.
    A filename, an appendix's citation or a different province never qualifies.
    """
    import re
    from .admin_routing import fold
    if not (header.get("header_evidence") is True and header.get("doc_type")=="Quyết định"
            and header.get("chair_masthead_parser")==1
            and item.get("doc_number")==listed_number
            and re.fullmatch(r"\d{1,7}/QĐ-UBND",listed_number or "")
            and header.get("doc_number")==listed_number.replace("/QĐ-UBND","/QĐ-CTUBND")
            and header.get("agency")=="Chủ tịch UBND tỉnh Điện Biên"):
        return False
    if not re.fullmatch(r"(?:ubnd|uy ban nhan dan) tinh dien bien",fold(clean_title(item.get("agency")))):
        return False
    listed=parse_date(item.get("issue_date")); actual=parse_date(header.get("issue_date"))
    if not listed or not actual or listed.date()!=actual.date():
        return False
    def subject(s):
        t=" ".join(re.findall(r"[a-z0-9]+",fold(clean_title(s))))
        t=re.sub(r"^ve viec\s+","",t)
        return re.sub(r"\s+chu tich (?:uy ban nhan dan|ubnd) tinh dien bien$","",t).strip()
    expected=subject(item.get("title"))
    if len(expected)<24 or expected!=subject(header.get("title")):
        return False
    try:
        u=urlsplit(verified_url)
        if (u.scheme!="https" or u.hostname!="qppl.dienbien.gov.vn" or u.username or u.password
                or u.port not in (None,443) or u.query or u.fragment
                or not re.fullmatch(r"/qlvb/vbpq\.nsf/[0-9a-f]{32}/\$file/[^/]+\.pdf",u.path,re.I)):
            return False
        candidates=item.get("attachment_candidates") or []
        return bool(candidates and canonicalize_url(candidates[0].get("url"))==canonicalize_url(verified_url)
                    and canonicalize_url(item.get("link"))==canonicalize_url(verified_url)
                    and candidates[0].get("number")==listed_number)
    except (ValueError,TypeError):
        return False
