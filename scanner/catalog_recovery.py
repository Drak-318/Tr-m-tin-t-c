"""Join an exact catalogue entry to an explicit government signing statement."""
import re
from datetime import datetime
from urllib.parse import urlsplit
from .pdf_completion import document_delivery_link
from .normalizer import normalize_document_number

def corroborate(row,url,soup):
    host=urlsplit(url)
    if host.scheme!="https" or host.netloc!="baochinhphu.vn":return
    ref=normalize_document_number(row.get("doc_number"))
    match=re.fullmatch(r"(\d+)/(20\d\d)/NĐ-CP",ref)
    if not match or row.get("previous_link") or row.get("status")!="pending":return
    title=row.get("title","")
    if not re.match(r"^Nghị định (?:số )?"+re.escape(ref)+r"\b",title,re.I):return
    slug=f"/nghi-dinh-{match[1]}-{match[2]}-nd-cp-"
    links=[v for v in row.get("sources",[]) if urlsplit(v).netloc=="luatvietnam.vn"
           and slug in urlsplit(v).path and document_delivery_link({"link":v})]
    if not links:return
    dates=set()
    for part in soup.select("h2, .detail-sapo, .sapo, p"):
        text=" ".join(part.stripped_strings)
        for d in re.findall(r"\b(?:đã )?ký (?:ban hành )?Nghị định (?:số )?"+re.escape(ref)+r" ngày (\d{1,2}/\d{1,2}/20\d\d)\b",text,re.I):
            dates.add(datetime.strptime(d,"%d/%m/%Y").date().isoformat())
    if len(dates)!=1:return
    day=dates.pop()
    if day[:4]!=match[2] or row.get("issue_date") not in (None,"",day):return
    return dict(link=links[0],doc_number=ref,title=title,agency="Chính phủ",doc_type="Nghị định",
                issue_date=day,catalog_number_evidence=True,official_signing_statement=True,
                date_source="government_signing_statement",discovery_article_url=url)

def reported(queue):
    from .press_search import read,make_session,BeautifulSoup
    row=queue["items"].get("449/2026/NĐ-CP",{})
    if row.get("status")!="pending" or row.get("previous_link"):return
    url="https://baochinhphu.vn/quy-dinh-moi-ve-giay-chung-nhan-xuat-xu-hang-hoa-102261223093137804.htm"
    with make_session() as session:
        return corroborate(row,url,BeautifulSoup(read(session,url),"html.parser"))

def recover_reported(state,queue,health):
    import time
    from .fast_lane import FastDelivery,RunSeenIndex,load_sheets_export_queue
    from .press_search import send_catalog
    try:
        row=reported(queue)
        if not row:return
        seen=RunSeenIndex(state)
        for packet in load_sheets_export_queue():
            for doc in packet.get("new_docs",[]):
                seen.add(doc.get("identity"),doc.get("link",""),doc.get("source_url",""))
        writer=FastDelivery(state,seen,RunSeenIndex(),queue,time.monotonic(),max_batches=1)
        writer.receiver=health
        send_catalog(writer,queue,row)
        print("[CATALOG]",writer.stats)
    except Exception as exc:
        print("[CATALOG] deferred",type(exc).__name__)
