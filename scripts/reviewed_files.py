"""Backfill a bounded list of reviewed public files via the existing writer."""
import hashlib,time
from datetime import datetime
from zoneinfo import ZoneInfo
from scanner.pdf_completion import public_url
from scanner.document_header import extract_header_bytes,canonical_number
from scanner.normalizer import canonicalize_url
from scanner.fast_lane import FastDelivery,prepare_fast_document
from scanner.persistent_memory import RunSeenIndex,load_sheets_export_queue
import requests

REVIEWED=[{"link":"https://media.vietnamplus.vn/files/V-ZOuEWJhd7ewdS9h6JJQbr_dWmlR5XVmNMEiKdGGH2honNUQOeOo3H6QxDGOvVhpAQs7e6CX4ugOFkTS__Elw/thong-tu-ve-tuyen-sinh-lop.pdf",
    "sha256":"656f32609d1f9dcfa036f45cb916c7b2e03d3c16ffa2b189e09cc966e9a1837b",
    "doc_number":"113/2026/TT-BGDĐT","issue_date":"2026-12-22",
    "agency":"Bộ Giáo dục và Đào tạo","doc_type":"Thông tư",
    "title":"Thông tư 113/2026/TT-BGDĐT ban hành Quy chế tiếp nhận học sinh đầu cấp giáo dục phổ thông"}]
SOURCE={"name":"Hồ sơ đã đối chiếu","group":"Văn Bản TW"}

def verified(row):
    url=public_url(row["link"])
    if not url or url!=canonicalize_url(row["link"]):raise ValueError("host")
    data=bytearray()
    with requests.get(url,stream=True,allow_redirects=False,timeout=(6,20)) as response:
        print("[PUBLIC-PDF] HTTP",response.status_code)
        if response.status_code!=200: raise ValueError("unavailable")
        for chunk in response.iter_content(65536):
            data.extend(chunk)
            if len(data)>32*1024*1024:raise ValueError("size")
    if not data.startswith(b"%PDF-") or hashlib.sha256(data).hexdigest()!=row["sha256"]:
        raise ValueError("File changed; review required")
    header=extract_header_bytes(bytes(data),"pdf",True)
    print("[OCR]",header.get("doc_number"),header.get("issue_date"))
    if header.get("header_evidence") and (canonical_number(header.get("doc_number"))!=row["doc_number"] or header.get("issue_date")!=row["issue_date"]):
        raise ValueError("conflict")
    return {**row,"attachment_kind":"pdf","source_url":url,"attachment_url":url,
            "header_evidence":True,"date_source":"document_first_page"}

def deliver(state,queue,health):
    seen=RunSeenIndex(state)
    for packet in load_sheets_export_queue():
        for doc in packet.get("new_docs",[]):
            seen.add(doc.get("identity"),doc.get("link",""),doc.get("source_url",""))
    writer=FastDelivery(state,seen,RunSeenIndex(),queue,time.monotonic(),max_batches=1)
    writer.receiver=health
    for row in REVIEWED[:3]:
        if seen.contains("",row["link"]): continue
        age=(datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).date()-datetime.fromisoformat(row["issue_date"]).date()).days
        if not 0<=age<=60:continue
        try:
            item=verified(row)
        except Exception as exc:
            print("[PUBLIC-PDF] deferred",type(exc).__name__)
            continue
        writer.offer(SOURCE,{"items":[item]})
        print("[PUBLIC-PDF]",writer.stats)

if __name__=="__main__":
    for row in REVIEWED:
        doc=prepare_fast_document(SOURCE,verified(row),{})
        assert doc and doc["doc_number"]==row["doc_number"]
        print("eligible",doc["doc_number"],doc["document_date"])
