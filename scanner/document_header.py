"""Extract conservative identity evidence from a document's first page."""
from datetime import date
import io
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
        if kind and fold(line).strip()==fold(kind):
            title=" ".join(head[i+1:]).strip()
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

def fetch_document_header(session,url,kind,domains,config):
    """Bound downloads and redirects; only inspect public allowlisted files."""
    from .attachments import allowed_host
    if kind not in {"pdf","docx","jpeg","png","tiff"}: return {}
    cap=12*1024*1024
    try:
        for _ in range(4):
            if not allowed_host(url,domains): return {}
            with session.get(url,stream=True,allow_redirects=False,timeout=(5,12)) as r:
                if r.status_code in {301,302,303,307,308}:
                    if not r.headers.get("Location"): return {}
                    url=urljoin(url,r.headers["Location"])
                    continue
                if r.status_code!=200: return {}
                data=bytearray()
                for chunk in r.iter_content(65536):
                    if len(data)+len(chunk)>cap: return {}
                    data.extend(chunk)
                return extract_header_bytes(bytes(data),kind,enable_ocr=config.get("enable_header_ocr",True))
    except requests.RequestException:
        return {}
    return {}
