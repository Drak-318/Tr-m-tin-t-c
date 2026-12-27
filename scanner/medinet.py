"""Parse the observed Medinet public document GridView, not page furniture."""
import re
from urllib.parse import urljoin
from .normalizer import clean_title, normalize_document_number, document_type_from_number, parse_date
from .source_urls import MEDINET_CATALOGUES, medinet_document_detail_pair


def medinet_number_cell(value):
    # Authority comes from the dedicated number field, never a cited subject.
    value=clean_title(value)
    value=re.sub(r"^(?:Nghị quyết|Quyết định|Chỉ thị|Thông tư|Công văn|Kế hoạch|Thông báo|Báo cáo)\s+(?:số\s*)?","",value,flags=re.I)
    return normalize_document_number(value)


def medinet_catalogue_rows(soup,page_url):
    """Return None on unknown layout (allow ordinary collector fallback)."""
    if page_url not in MEDINET_CATALOGUES:
        return None
    table=soup.select_one("table#plcall_Documents1_grvmn")
    if table is None:
        return None
    headers=[clean_title(th.get_text(" ",strip=True)) for th in table.find_all("th")]
    if headers!=["STT","Số văn bản","Tiêu đề","Loại tài liệu","Phòng ban","Ngày đăng"]:
        return None
    result=[]
    rows=list(table.find_all("tr",recursive=False))
    for body in table.find_all("tbody",recursive=False):
        rows.extend(body.find_all("tr",recursive=False))
    for row in rows:
        cells=row.find_all("td",recursive=False)
        # ASP.NET emits a nested pagination table in one colspan=6 cell.
        if len(cells)==1 and cells[0].get("colspan")=="6" and cells[0].find("table"):
            continue
        if not cells or not clean_title(cells[0].get_text(" ",strip=True)).isdigit():
            continue
        if len(cells)!=6:
            return None
        number_anchor=cells[1].select_one("a.timkiemtieude[href]")
        title_anchor=cells[2].select_one("a.timkiemtieude[href]")
        if number_anchor is None or title_anchor is None:
            return None
        link=urljoin(page_url,title_anchor["href"])
        title=clean_title(title_anchor.get_text(" ",strip=True))
        if (not title or not medinet_document_detail_pair(link)
                or urljoin(page_url,number_anchor["href"])!=link):
            return None
        number=medinet_number_cell(number_anchor.get_text(" ",strip=True))
        posted_raw=clean_title(cells[5].get_text(" ",strip=True))
        day=parse_date(posted_raw) if re.fullmatch(r"\d{1,2}[-/]\d{1,2}[-/]\d{4}",posted_raw) else None
        posted=day.strftime("%Y-%m-%d") if day else None
        item={"title":title,"link":link,"published_date":posted,"source_published_date":posted}
        if number:
            item.update(doc_number=number,structured_number_evidence=True)
            kind=document_type_from_number(number)
            if kind:
                item["doc_type"]=kind
        else:
            # A blank "Số văn bản" cell is not permission to turn a citation
            # in the subject into the document identity. Keep the file lead.
            item["_sitemap_attachment_only"]=True
        # "Ngày đăng" is publication, not issuance; "Phòng ban" is posting
        # department, not issuer. Never promote either to issue/agency proof.
        result.append(item)
    return result if result else None
