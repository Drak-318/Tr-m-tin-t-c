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
