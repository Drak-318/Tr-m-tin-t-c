"""Bounded manual article recheck with the existing serialized delivery coordinator."""
import time
from datetime import datetime
from zoneinfo import ZoneInfo
from scanner.config import load_source_config,config_for_source
from scanner.collectors import make_session,fetch_response,BeautifulSoup
from scanner.deep_document_discovery import inspect_article,safe_public_url,is_article
from scanner.fast_lane import FastDelivery, prepare_fast_document
from scanner.persistent_memory import RunSeenIndex,load_sheets_export_queue

def read_article():
    source={"url":"https://daibieunhandan.vn/","group":"Văn Bản TW","name":"Báo Đại biểu Nhân dân"}
    config=config_for_source(source,load_source_config())
    today=datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).date().isoformat()
    for hint in config.get("article_backfill",[])[:1]:
        page=safe_public_url(hint["link"],source["url"],["daibieunhandan.vn"])
        if today>hint["until"] or not page or not is_article(page):
            continue
        end=time.monotonic()+40
        with make_session() as session:
            response=fetch_response(session,page,config)
            if not safe_public_url(response.url,page,["daibieunhandan.vn"]):
                raise ValueError("Article moved outside approved domain")
            rows,review,count=inspect_article(session,BeautifulSoup(response.text,"html.parser"),page,config,lambda:time.monotonic()>end)
            print("[PRESS] files",count,"verified",[(x["doc_number"],x["issue_date"]) for x in rows],"pending",[x.get("error") for x in review])
            return source,rows
    return source,[]

def deliver(state,queue,health):
    source,rows=read_article()
    if not rows:return
    seen=RunSeenIndex(state)
    for packet in load_sheets_export_queue():
        for doc in packet.get("new_docs",[]):
            seen.add(doc.get("identity"),doc.get("link",""),doc.get("source_url",""))
    writer=FastDelivery(state,seen,RunSeenIndex(),queue,time.monotonic(),max_batches=1)
    writer.receiver=health
    writer.offer(source,{"items":rows})
    print("[PRESS-DELIVERY]",writer.stats)

if __name__=="__main__":
    source,rows=read_article()
    docs=[prepare_fast_document(source,row,{}) for row in rows]
    print("eligible",[(d["doc_number"],d["category"]) for d in docs if d])
    assert any(d and d["doc_number"]=="9397/BGDĐT-GDPT" and d["category"]=="Công văn" for d in docs)
