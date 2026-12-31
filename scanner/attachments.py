"""Discover and verify publicly available document attachments without access bypass."""
import io
import re
import zipfile
from urllib.parse import urljoin, urlsplit, unquote

import requests
from .normalizer import canonicalize_url, clean_title, extract_doc_info, normalize_document_number

FILE_SUFFIXES=(".pdf",".doc",".docx",".jpg",".jpeg",".png",".tif",".tiff")
IMAGE_SUFFIXES=(".jpg",".jpeg",".png",".tif",".tiff")
SCAN_LABEL=re.compile(r"bản\s*(?:scan|chụp|ký)|ảnh\s*(?:văn bản|bản ký)|scan\s*(?:văn bản|bản ký)|văn bản gốc",re.I)
DOWNLOAD_LABEL=re.compile(r"tài liệu đính kèm|tệp đính kèm|file đính kèm|tải\s*(?:về|file|văn bản|bản word|pdf)|download|bản gốc",re.I)

def allowed_host(url, domains):
    p=urlsplit(url)
    host=(p.hostname or "").lower()
    return p.scheme in {"http","https"} and not p.username and not p.password and any(host==d.lower().strip(".") or host.endswith("."+d.lower().strip(".")) for d in domains if d)

def attachment_candidates(container, page_url, domains, own_number=""):
    own=normalize_document_number(own_number)
    result={}
    for node in container.find_all(["a","iframe","embed","object","img","button"]):
        # Public markup sometimes exposes a download URL in a data attribute.
        # Never execute inline JavaScript or construct a protected endpoint.
        raw_urls=list(dict.fromkeys(str(node.get(key) or "").strip()
            for key in ("href","src","data","data-download-url","data-file-url","data-href","data-url","data-src")
            if str(node.get(key) or "").strip() and not str(node.get(key) or "").strip().lower().startswith(("#","javascript:","mailto:"))))
        for raw in raw_urls:
            try:
                url=canonicalize_url(urljoin(page_url,raw))
                if not allowed_host(url,domains): continue
            except ValueError:
                continue
            label=clean_title(node.get_text(" ",strip=True) or node.get("title") or node.get("aria-label") or node.get("alt") or "")
            path=unquote(urlsplit(url).path).lower()
            hint=unquote(urlsplit(url).query).lower()
            mime=str(node.get("type") or "").lower()
            name=str(node.get("download") or "").lower()
            suffix=next((s for s in FILE_SUFFIXES if re.search(re.escape(s)+r"(?:/|$)",path) or name.endswith(s) or re.search(re.escape(s)+r"(?:[&#;]|$)",hint)),"")
            scan=bool(SCAN_LABEL.search(label))
            if (node.name=="img" or suffix in IMAGE_SUFFIXES or mime.startswith("image/")) and not scan: continue
            if not (suffix or "application/pdf" in mime or "msword" in mime or "wordprocessingml" in mime or DOWNLOAD_LABEL.search(label) or scan): continue
            _,number=extract_doc_info(re.sub(r"^(?:toàn văn|tải về|download)\s*[:：\-–]?\s*","",label,flags=re.I))
            number=normalize_document_number(number)
            if own and number and own!=number: continue
            score=(100 if own and number==own else 0)+(20 if number else 0)+(10 if suffix==".pdf" else 5 if suffix in {".doc",".docx"} else 0)
            candidate={"url":url,"label":label,"number":number,"scan":scan,"score":score}
            if url not in result or score>result[url]["score"]: result[url]=candidate
    # A literal standalone PDF link and a PDF.js viewer query may have
    # identical labels/scores. Prefer the published file path before an
    # HTML wrapper so the two-attempt verifier does not spend a slot
    # downloading a viewer. Retain legitimate query-based downloads and
    # preserve explicit instrument-number ranking and access restrictions.
    candidates=sorted(result.values(),key=lambda x:(
        -x["score"],not unquote(urlsplit(x["url"]).path).lower().endswith(".pdf")))
    # Different explicitly named instruments in a news article are ambiguous.
    if not own and len({x["number"] for x in candidates if x["number"]})>1: return []
    return candidates[:5]

def verify_document_attachment(session,url,domains,config=None,allow_scan=False):
    """Return (URL, kind, error). Check bytes, not file extension alone.
    DOCX is capped at 8 MiB and its ZIP directory checked without extraction.
    """
    config=config or {}
    current=url
    try:
        for _ in range(4):
            if not allowed_host(current,domains): return "","","ATTACHMENT_HOST_NOT_ALLOWED"
            response=session.get(current,stream=True,allow_redirects=False,
                headers={"Accept":"*/*"},
                timeout=(min(8,int(config.get("timeout_connect",8))),min(12,int(config.get("timeout_read",12)))))
            try:
                if response.status_code in {301,302,303,307,308}:
                    location=response.headers.get("Location")
                    if not location: return "","","ATTACHMENT_REDIRECT_WITHOUT_LOCATION"
                    current=urljoin(current,location)
                    continue
                if response.status_code not in {200,206}: return "","",f"ATTACHMENT_HTTP_{response.status_code}"
                chunks=response.iter_content(chunk_size=8192)
                prefix=next(chunks,b"")
                mime=response.headers.get("Content-Type","").lower()
                filename=unquote(urlsplit(current).path).lower()+" "+response.headers.get("Content-Disposition","").lower()
                kind=""
                if prefix.lstrip().startswith(b"%PDF-"): kind="pdf"
                elif prefix.startswith(bytes.fromhex("D0CF11E0A1B11AE1")) and (".doc" in filename or "msword" in mime):
                    kind="doc"
                elif prefix.startswith(b"PK\x03\x04"):
                    limit=8*1024*1024
                    content=bytearray(prefix)
                    for chunk in chunks:
                        if len(content)+len(chunk)>limit: return "","","DOCX_SIZE_LIMIT"
                        content.extend(chunk)
                    try:
                        with zipfile.ZipFile(io.BytesIO(content)) as z:
                            names=set(z.namelist())
                            if {"[Content_Types].xml","word/document.xml"}.issubset(names): kind="docx"
                    except (zipfile.BadZipFile,ValueError): pass
                elif allow_scan:
                    if prefix.startswith(b"\xff\xd8\xff"): kind="jpeg"
                    elif prefix.startswith(b"\x89PNG\r\n\x1a\n"): kind="png"
                    elif prefix.startswith((b"II*\x00",b"MM\x00*")): kind="tiff"
                return (canonicalize_url(current),kind,"") if kind else ("","","ATTACHMENT_SIGNATURE_MISSING")
            finally: response.close()
        return "","","ATTACHMENT_REDIRECT_LIMIT"
    except requests.RequestException as exc:
        return "","",f"ATTACHMENT_{type(exc).__name__}"

