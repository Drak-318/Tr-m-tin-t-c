"""Public read-only legal catalogue used by the national procurement portal.

The Vue page has no unique detail URLs; never use the shared listing URL as
the identity of multiple documents. Discover exact central references and
let PDF completion verify an original before delivery.
"""
from datetime import datetime
from zoneinfo import ZoneInfo
from .normalizer import (clean_title, extract_doc_info, normalize_document_number,
    document_type_from_number, issuer_from_document_number)
from .date_verifier import parse_date
from .pdf_completion import pdf_reference

LIST_URL="https://muasamcong.mof.gov.vn/vi/legal-documents"
API="https://muasamcong.mof.gov.vn/o/egp-portal-legal-doc-v2/services/legal-doc/get-all"

def parse_rows(rows,today=None):
    today=today or datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).date()
    leads={}
    for row in rows:
        if not isinstance(row,dict):continue
        title=clean_title(row.get("title"))
        number=normalize_document_number(row.get("docNo"))
        kind,own=extract_doc_info(title)
        if not number or normalize_document_number(own)!=number or kind!=document_type_from_number(number):continue
        # Only the actual catalogue issueDate; never effectFrom or createdDate.
        day=parse_date(str(row.get("issueDate") or "")[:10])
        if not day or not 0<=(today-day.date()).days<=60:continue
        lead={"title":title,"doc_number":number,"doc_type":kind,
              "agency":issuer_from_document_number(number) or clean_title(row.get("issuer")),
              "issue_date":day.date().isoformat(),"catalog_number_evidence":True,
              "structured_number_evidence":True,"structured_issue_date_evidence":True,
              "discovery_catalog":LIST_URL}
        if pdf_reference(lead):leads[number]=lead
    return list(leads.values())

def scan_catalog(session,config):
    import requests
    import time
    started=time.monotonic(); rows=[]; pages=0; code=None; error=""
    try:
        for page in range(1,max(1,min(int(config.get("max_pages",2)),3))+1):
            # One bounded retry for transient transport errors; never retry
            # authorization/rate-limit responses or change the public endpoint.
            payload={"pageSize":10,"pageNumber":page,
              "legalDoc":{"title":"","effectStatus":"","docType":""}}
            for attempt in range(2):
                try:
                    response=session.post(API,json=payload,
                        timeout=(int(config.get("timeout_connect",6)),int(config.get("timeout_read",12))),allow_redirects=False)
                    break
                except (requests.Timeout,requests.ConnectionError):
                    if attempt:raise

            code=response.status_code
            if code!=200:
                error=f"HTTP {code}";break
            data=response.json().get("page",{}).get("content")
            if not isinstance(data,list):
                error="PARSER: response missing page.content";break
            pages+=1;rows.extend(data)
            if len(data)<10:break
    except (requests.RequestException,ValueError,TypeError,AttributeError) as exc:
        error=type(exc).__name__
    leads=parse_rows(rows)
    return {"items":[],"document_leads":leads,"status":f"API công khai: {len(rows)} hồ sơ; {len(leads)} số hiệu chờ bản gốc" if pages else "Lỗi API: "+error,
        "http_status":code,"pages":pages,"duration":round(time.monotonic()-started,2),"error":error,
        "primary_access_ok":pages>0 and not error,"primary_error":error,
        "primary_item_count":len(rows),"fallback_used":False,"retrieval_method":"egp_public_api",
        "browser_attempted":False,"browser_status":"not_needed"}
