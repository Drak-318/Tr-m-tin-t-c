"""Capture central dispatches and opaque PDFs that failed strict attachment checks."""
import re
from urllib.parse import urlsplit, unquote
from .normalizer import (normalize_document_number, reconcile_listing_number, extract_doc_info,
    document_type_from_number, issuer_from_document_number, document_identity,
    is_local_scope, is_draft_title, is_personal_or_one_off_document, is_too_old)
from .pdf_completion import public_url


def dispatch_review_lead(item, source):
    title=str(item.get("title") or "").strip()
    page=public_url(item.get("source_url") or item.get("link"))
    group=source.get("group","")
    if not page or not title or is_local_scope(group,source.get("name",""),page) or is_draft_title(title):
        return None
    kind,own=extract_doc_info(title)
    supplied=reconcile_listing_number(title,item.get("doc_number"))
    number=normalize_document_number(supplied or own)
    agency=issuer_from_document_number(number)
    # A cited dispatch in a news headline or a local implementation notice is not its own number.
    explicit=bool(kind=="Công văn" and normalize_document_number(own)==number and
                  re.match(r"^\s*Công văn\s+(?:số\s*)?"+re.escape(number)+r"(?![\w/&-])",title,re.I))
    structured=bool(item.get("structured_number_evidence") and supplied==number)
    if not number or not agency or document_type_from_number(number)!="Công văn" or not (explicit or structured):
        return None
    if is_personal_or_one_off_document(title,"Công văn",number) or is_too_old(title,number,60,item.get("published_date"),issue_date=item.get("issue_date")):
        return None
    return {"title":title[:500],"link":page,"doc_number":number,"doc_type":"Công văn","agency":agency,
            "identity":document_identity(number,title,agency,page),"source_group":group,
            "reason":"Công văn phát hiện từ nguồn công khai; chờ xác minh bản gốc và ngày ban hành.",
            "review_lead":True,"require_original_header":True,"verification_priority":42,
            "source_published_date":item.get("source_published_date") or item.get("published_date") or ""}


def opaque_pdf_review_lead(item,verified_url,source):
    url=public_url(verified_url)
    if not url or not item.get("_direct_attachment_lead") or is_local_scope(source.get("group",""),source.get("name",""),url):
        return None
    # The attachment signature was verified but the header was not. Avoid deriving a number from filename.
    name=unquote(urlsplit(url).path).split("/")[-1]
    title="Tệp PDF cần đọc trang đầu: "+name[:140]
    expected=reconcile_listing_number(item.get("title",""),item.get("doc_number"))
    return {"title":title,"link":url,"doc_number":expected,"doc_type":document_type_from_number(expected),"agency":issuer_from_document_number(expected),
            "identity":document_identity(expected,title,issuer_from_document_number(expected),url),"source_group":source.get("group",""),
            "review_lead":True,"deep_file":True,"require_original_header":True,
            "reason":"Đã phát hiện tệp PDF công khai; cần OCR số hiệu, ngày và cơ quan ban hành.",
            "verification_priority":35}
