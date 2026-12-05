"""Bounded public attachment recheck for the existing durable date-review queue."""
from urllib.parse import urlsplit
from datetime import datetime
from zoneinfo import ZoneInfo
from bs4 import BeautifulSoup
from .attachments import allowed_host, attachment_candidates, verify_document_attachment, FILE_SUFFIXES
from .collectors import make_session, fetch_response, extract_detail_date, SourceFetchError
from .document_header import fetch_document_header, canonical_number
from .normalizer import is_legal_news_article, canonicalize_url, clean_title, extract_doc_info, document_type_from_number
from .date_verifier import parse_date


def matching_detail_title(soup,expected,original):
    """Use only a matching own-number heading or explicitly labelled subject."""
    if not expected:
        return ""
    original=clean_title(original)
    for node in soup.select("h1, h2"):
        heading=clean_title(node.get_text(" ",strip=True))
        _,number=extract_doc_info(heading)
        if canonical_number(number)==expected and len(heading)>max(len(original),len(expected)+12):
            return heading[:500]
    pairs={}
    for tr in soup.find_all("tr"):
        cells=tr.find_all(["th","td"],recursive=False)
        if len(cells)==2:
            label=clean_title(cells[0].get_text(" ",strip=True)).casefold().rstrip(":：")
            if label in {"số ký hiệu","số hiệu","số, ký hiệu","trích yếu","trích yếu nội dung"}:
                pairs.setdefault(label,set()).add(clean_title(cells[1].get_text(" ",strip=True)))
    numbers={canonical_number(v) for k,vs in pairs.items() if k.startswith("số") for v in vs}
    subjects={v for k,vs in pairs.items() if k.startswith("trích yếu") for v in vs if v}
    if numbers=={expected} and len(subjects)==1:
        subject=next(iter(subjects))
        kind=document_type_from_number(expected)
        if kind and len(subject)>8:
            candidate=f"{kind} {expected} {subject}"
            if len(candidate)>len(original):
                return candidate[:500]
    return ""


def verify_review_evidence(row,check_attachments=True,allowed_domains=None):
    page=str(row.get("link") or "")
    host=(urlsplit(page).hostname or "").lower().removeprefix("www.")
    if not host or host in {"news.google.com","news.googleusercontent.com"} or urlsplit(page).scheme not in {"http","https"}:
        return {"date":"","basis":"fetch_error","error":"Chưa có trang nguồn công khai hợp lệ."}
    domains=list(allowed_domains or [host])
    if not allowed_host(page,domains):
        return {"date":"","basis":"fetch_error","error":"Nguồn ngoài phạm vi được duyệt."}
    expected=canonical_number(row.get("doc_number",""))
    settings={"timeout_connect":5,"timeout_read":8,"enable_header_ocr":True}
    if row.get("deep_file"):
        # Discovery hints are not issuance evidence. A direct file must pass the
        # same first-page checks even when the browser could not read its number.
        if row.get("deep_number_conflict"):
            return {"date":"","basis":"unknown","error":"Số hiệu gợi ý xung đột; cần đối chiếu thủ công."}
        if urlsplit(page).path.lower().endswith((".zip",".rar")) or str(row.get("doc_type"))=="Dự thảo":
            return {"date":"","basis":"unknown","error":"Tệp nén hoặc dự thảo cần hậu kiểm riêng."}
        if not check_attachments:
            return {"date":"","basis":"unknown","error":"Chờ lượt xác minh tệp gốc."}
        with make_session() as session:
            verified,kind,error=verify_document_attachment(session,page,domains,settings)
            if not verified:
                return {"date":"","basis":"unknown","error":error}
            header=fetch_document_header(session,verified,kind,domains,settings)
            actual=canonical_number(header.get("doc_number"))
            date=parse_date(header.get("issue_date"))
            if not header.get("header_evidence") or not actual or (expected and actual!=expected) or not date or date.date()>datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).date():
                return {"date":"","basis":"unknown","error":"Chưa xác minh được số hiệu và ngày trên trang đầu."}
            doc_type=header.get("doc_type") or document_type_from_number(actual)
            if not doc_type:
                return {"date":"","basis":"unknown","error":"Chưa xác minh loại văn bản."}
            return {"date":date.strftime("%Y-%m-%d"),"basis":"issue_date_attachment","evidence":"Trang đầu tệp công khai do Chrome B phát hiện","attachment_url":verified,"attachment_kind":kind,"date_source":"document_first_page","doc_number":actual,"doc_type":doc_type,"title":header.get("title") or doc_type+" số "+actual,**({"agency":header["agency"]} if header.get("agency") else {})}
    candidates=[]
    result={"date":"","basis":"unknown","evidence":""}
    session=make_session()
    try:
        for value in (row.get("attachment_url"),row.get("pdf_url")):
            if value and allowed_host(value,domains):
                candidates.append({"url":value,"scan":False})
        if urlsplit(page).path.lower().endswith(FILE_SUFFIXES):
            candidates.append({"url":page,"scan":False})
        else:
            try:
                response=fetch_response(session,page,settings)
                final=canonicalize_url(response.url)
                if not allowed_host(final,domains):
                    return {"date":"","basis":"fetch_error","error":"Trang chuyển hướng ngoài phạm vi nguồn."}
                result=extract_detail_date(response.text)
                result["final_url"]=final
                soup=BeautifulSoup(response.text,"html.parser")
                if row.get("worker_origin") in {"Browser B","Apps Script A"} or expected.endswith("/QH16"):
                    title=matching_detail_title(soup,expected,row.get("title",""))
                    if title:
                        result["title"]=title
                if expected and check_attachments:
                    candidates.extend(attachment_candidates(soup,final,domains,expected))
            except SourceFetchError as exc:
                result={"date":"","basis":"fetch_error","error":f"{exc.kind}: {exc}"[:240]}
        # Prefer a matching original file over any HTML date. Never trust an
        # unrelated file, a citation, or the mere presence of a download link.
        if expected and check_attachments:
            checked=set()
            for candidate in candidates:
                url=candidate.get("url")
                if not url or url in checked or not allowed_host(url,domains):
                    continue
                if len(checked)>=2:
                    break
                checked.add(url)
                verified,kind,error=verify_document_attachment(session,url,domains,settings,allow_scan=bool(candidate.get("scan")))
                if not verified:
                    if error in {"ATTACHMENT_HTTP_401","ATTACHMENT_HTTP_403","ATTACHMENT_HTTP_407","ATTACHMENT_HTTP_429"}:
                        break
                    continue
                header=fetch_document_header(session,verified,kind,domains,settings)
                date=parse_date(header.get("issue_date"))
                if not header.get("header_evidence") or canonical_number(header.get("doc_number"))!=expected or not date or date.date()>datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).date():
                    continue
                return {"date":date.strftime("%Y-%m-%d"),"basis":"issue_date_attachment",
                        "evidence":"Trang đầu tệp công khai: số hiệu trùng khớp",
                        "attachment_url":verified,"attachment_kind":kind,
                        "date_source":"document_first_page","doc_number":expected,
                        **{k:header[k] for k in ("doc_type","agency","title") if header.get(k)}}
        if is_legal_news_article(page):
            return {"date":"","basis":"unknown","evidence":"Bài tin chưa có bản gốc khớp số hiệu.","attachment_pending":True}
        date=parse_date(result.get("date"))
        if not date or date.date()>datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).date():
            result["date"]=""
        return result
    finally:
        session.close()
