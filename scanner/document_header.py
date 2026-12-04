"""Extract conservative identity evidence from a document's first page."""
from datetime import date
import io
import json
import os
import hashlib
from pathlib import Path
from threading import RLock
import re
import shutil
import subprocess
import unicodedata
import zipfile
from xml.etree import ElementTree as ET
from urllib.parse import urljoin

import requests
from .normalizer import normalize_document_number, document_type_from_number, issuer_from_document_number

def fold(value):
    return "".join(c for c in unicodedata.normalize("NFD",value.lower().replace("đ","d")) if unicodedata.category(c)!="Mn")

def canonical_number(value):
    n=normalize_document_number(value)
    # Only normalize known instrument codes, not arbitrary issuer abbreviations.
    return re.sub(r"(?<=/)ND-CP$", "NĐ-CP", re.sub(r"(?<=/)QD-", "QĐ-", re.sub(r"(?<=/)NQ-HDND$", "NQ-HĐND", n)))

def parse_header(text):
    lines=[" ".join(x.split()) for x in unicodedata.normalize("NFC",text or "").splitlines() if x.strip()]
    head=[]
    for line in lines[:65]:
        if re.match(r"^(can cu|theo de nghi|dieu\s+\d+|kinh gui|noi nhan)\b",fold(line)):
            break
        head.append(line)
    if not head: return {}
    # Avoid extracting numbers from the legal bases, footnotes or effective dates.
    header="\n".join(head)
    if not re.search(r"cong hoa xa hoi chu nghia viet nam|doc lap.{0,8}tu do",fold(header)):
        return {}
    numbers=[]
    for m in re.finditer(r"(?im)(?:^|(?<=\s))(?:số|so|luật\s+số)\s*[:：]?\s*(\d[^\n]{0,65})", "\n".join(head[:12])):
        n=canonical_number(m.group(1))
        if n: numbers.append(n)
    numbers=list(dict.fromkeys(numbers))
    if len(numbers)!=1: return {}
    number=numbers[0]
    dates=[]
    for m in re.finditer(r"(?i)\bngày\s*(\d{1,2})\s*tháng\s*(\d{1,2})\s*năm\s*(\d{4})",header):
        try: dates.append(date(int(m[3]),int(m[2]),int(m[1])).isoformat())
        except ValueError: pass
    dates=list(dict.fromkeys(dates))
    if len(dates)!=1: return {}
    kind=document_type_from_number(number)
    if number.endswith("/NĐ-CP"): kind="Nghị định"
    if re.fullmatch(r"\d+/20\d{2}/QH\d+",number):
        labels=[fold(line).strip() for line in head]
        if "nghi quyet" in labels: kind="Nghị quyết"
        elif "luat" in labels or "bo luat" in labels: kind="Luật"
    # A local document must retain its real authority, not the name of a website.
    agencies=[]
    for line in head[:10]:
        match=re.match(r"^(BỘ\s+[^,]+?|CHÍNH PHỦ|QUỐC HỘI|ỦY BAN NHÂN DÂN(?:\s+.*)?|HỘI ĐỒNG NHÂN DÂN(?:\s+.*)?|SỞ\s+[^,]+|UBND(?:\s+.*)?|HĐND(?:\s+.*)?)(?=\s+CỘNG H[ÒO]A|$)",line,re.I)
        if match: agencies.append(match[1].strip())
    issuer=issuer_from_document_number(number)
    agency=issuer or (agencies[-1] if agencies else "")
    if not agency and agencies: agency=agencies[-1]
    if agencies and not issuer:
        # Header may wrap the province onto the next line.
        local=agencies[-1]
        at=next((i for i,x in enumerate(head) if x.startswith(local)),-1)
        if at>=0 and at+1<len(head) and re.match(r"^(TỈNH|THÀNH PHỐ)\b",head[at+1],re.I):
            local+=" "+head[at+1]
        agency=local
    title=""
    for i,line in enumerate(head):
        if re.match(r"^v\s*/\s*v\b",line,re.I):
            kind="Công văn"
            title=" ".join(head[i:]).split("Hà Nội, ngày")[0].strip()
            break
        if kind and (fold(line).strip()==fold(kind) or (kind=="Luật" and fold(line).strip()=="bo luat")):
            title=" ".join(head[i+1:]).strip()
            if kind=="Luật" and title and not fold(title).startswith(("luat ","bo luat ")):
                title=("Bộ luật " if fold(line).strip()=="bo luat" else "Luật ")+title
            break
    result={"doc_number":number,"issue_date":dates[0],"header_evidence":True}
    if agency: result["agency"]=agency
    if kind: result["doc_type"]=kind
    if title and len(title)<=800: result["title"]=title
    return result

def _ocr(data):
    if not shutil.which("tesseract"): return ""
    try:
        return subprocess.run(["tesseract","stdin","stdout","-l","vie+eng","--psm","6"],
            input=data,capture_output=True,timeout=15,check=True).stdout.decode("utf-8",errors="replace")
    except (OSError,subprocess.SubprocessError): return ""

def extract_header_bytes(data,kind,enable_ocr=True):
    text=""
    try:
        if kind=="pdf":
            import pymupdf
            with pymupdf.open(stream=data,filetype="pdf") as doc:
                if not len(doc): return {}
                page=doc[0]
                # Reading the first page is sufficient; no need to parse the whole law.
                text=page.get_text("text",sort=True)
                result=parse_header(text)
                if result: return result
                if enable_ocr:
                    # Limit render resolution to keep memory bounded.
                    scale=min(2.0,1800/max(page.rect.width,page.rect.height,1))
                    text=_ocr(page.get_pixmap(matrix=pymupdf.Matrix(scale,scale),alpha=False).tobytes("png"))
        elif kind=="docx":
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                info=z.getinfo("word/document.xml")
                if info.file_size>4*1024*1024: return {}
                root=ET.fromstring(z.read(info))
                ns={"w":"http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
                text="\n".join("".join(t.text or "" for t in p.findall(".//w:t",ns)) for p in root.findall(".//w:p",ns))
        elif kind in {"jpeg","png","tiff"} and enable_ocr:
            text=_ocr(data)
    except Exception:
        return {}
    return parse_header(text)

# The cache stores only parsed public-document metadata. Never store file
# bodies, authentication tokens or failed validations.
_CACHE_LOCK=RLock()
_CONTENT_CACHE={}
_VALIDATOR_CACHE={}
_CACHE_VERSION=1
_CACHE_LOADED=False

def _load_header_cache():
    global _CACHE_LOADED
    if _CACHE_LOADED: return
    _CACHE_LOADED=True
    path=os.getenv("DOCUMENT_HEADER_CACHE_PATH")
    if not path: return
    try:
        payload=json.loads(Path(path).read_text(encoding="utf-8"))
        if payload.get("version")==_CACHE_VERSION:
            _CONTENT_CACHE.update(payload.get("content",{}))
            _VALIDATOR_CACHE.update(payload.get("validators",{}))
    except (OSError,ValueError,TypeError): pass

def _persist_header_cache():
    path=os.getenv("DOCUMENT_HEADER_CACHE_PATH")
    if not path: return
    try:
        p=Path(path)
        p.parent.mkdir(parents=True,exist_ok=True)
        temp=p.with_suffix(".tmp")
        temp.write_text(json.dumps({"version":_CACHE_VERSION,
            "content":dict(list(_CONTENT_CACHE.items())[-1500:]),
            "validators":dict(list(_VALIDATOR_CACHE.items())[-1500:])},ensure_ascii=False),encoding="utf-8")
        temp.replace(p)
    except OSError: pass

def cached_header_bytes(data,kind,enable_ocr=True):
    key=kind+":"+str(bool(enable_ocr))+":"+hashlib.sha256(data).hexdigest()
    with _CACHE_LOCK:
        _load_header_cache()
        cached=_CONTENT_CACHE.get(key)
        if cached: return dict(cached)
    result=extract_header_bytes(data,kind,enable_ocr)
    if result and result.get("header_evidence"):
        with _CACHE_LOCK:
            _CONTENT_CACHE[key]=dict(result)
            if len(_CONTENT_CACHE)>1500: _CONTENT_CACHE.pop(next(iter(_CONTENT_CACHE)))
            _persist_header_cache()
    return result


def fetch_document_header(session,url,kind,domains,config):
    """Bound downloads and redirects; only inspect public allowlisted files."""
    from .attachments import allowed_host
    if kind not in {"pdf","docx","jpeg","png","tiff"}: return {}
    cap=12*1024*1024
    try:
        for _ in range(4):
            if not allowed_host(url,domains): return {}
            # Revalidate before reuse; a cache hit without HTTP validators
            # never substitutes for reading the latest response.
            key=kind+":"+hashlib.sha256(url.encode("utf-8")).hexdigest()
            with _CACHE_LOCK:
                _load_header_cache()
                previous=dict(_VALIDATOR_CACHE.get(key,{}))
            headers={}
            if previous.get("etag"): headers["If-None-Match"]=previous["etag"]
            elif previous.get("last_modified"): headers["If-Modified-Since"]=previous["last_modified"]
            with session.get(url,stream=True,allow_redirects=False,timeout=(5,12),headers=headers) as r:
                if r.status_code==304 and headers and previous.get("result",{}).get("header_evidence"):
                    return dict(previous["result"])
                if r.status_code in {301,302,303,307,308}:
                    if not r.headers.get("Location"): return {}
                    url=urljoin(url,r.headers["Location"])
                    continue
                if r.status_code!=200: return {}
                data=bytearray()
                for chunk in r.iter_content(65536):
                    if len(data)+len(chunk)>cap: return {}
                    data.extend(chunk)
                result=cached_header_bytes(bytes(data),kind,enable_ocr=config.get("enable_header_ocr",True))
                if result.get("header_evidence"):
                    etag=r.headers.get("ETag","")
                    modified=r.headers.get("Last-Modified","")
                    with _CACHE_LOCK:
                        if etag or modified:
                            _VALIDATOR_CACHE[key]={"etag":etag,"last_modified":modified,"result":dict(result)}
                            if len(_VALIDATOR_CACHE)>1500: _VALIDATOR_CACHE.pop(next(iter(_VALIDATOR_CACHE)))
                        else:
                            _VALIDATOR_CACHE.pop(key,None)
                        _persist_header_cache()
                return result
    except requests.RequestException:
        return {}
    return {}
