"""Bounded secondary text extractor for observed split-overlay formal headers.

Only the same labelled digits, date glyphs, formal heading and independently
printed issuer from both extractors can be accepted. No filename or OCR guess.
The primary text supplies the subject (rotated watermarks in Poppler output
are not subject evidence). Start with observed provincial and Health routes.
"""
from datetime import date
import re
import shutil
import subprocess
import unicodedata

from .admin_routing import PROVINCES, fold

CODES = {
    "QĐ-BYT": "Quyết định",
    "QĐ-SNV": "Quyết định",
    "QĐ-SNNMT": "Quyết định",
    "BC-SNNMT": "Báo cáo",
    "QĐ-UBND": "Quyết định",
    "KH-UBND": "Kế hoạch",
}
HEADINGS = {fold(k):k for k in CODES.values()}
CODE = "(?:"+"|".join(CODES)+")"
PRIMARY_SERIAL = re.compile(r"(?im)^[ \t]*Số[ \t]*:[ \t]*(\d[\d \t…]*?)[ \t]*/[ \t]*("+CODE+r")(?=[ \t\n]|$)")
LAYOUT_SERIAL = re.compile(r"(?im)^[ \t]*Số[ \t]*:[ \t]*(\d{1,7})(?:[ \t]*|[ \t]*\n[ \t]*(?:…|\.\.\.)?[ \t]*)/[ \t]*("+CODE+r")(?=[ \t\n]|$)")
DATE_LAYOUT = re.compile(r"\bngay\s*(?:…|\.\.\.)?\s*(\d{1,2})\s*thang\s*(\d{1,2})\s*nam\s*(20\d{2})(?!\d)")
DATE_PRIMARY = re.compile(r"\bngay[ \t]*(\d(?:[ \t]*\d)?|…|\.\.\.)?[ \t]*thang[ \t]*(\d{1,2})[ \t]*nam[ \t]*(20\d{2})(?!\d)")
CITIES = {fold(p) for p in ("Hà Nội","TP.HCM","Hải Phòng","Huế","Đà Nẵng","Cần Thơ")}


def split_formal(text):
    # The first standalone formal heading is the document's OWN heading.
    # No fallback from a reference/annex or a heading found in the body.
    lines=unicodedata.normalize("NFC",text or "").splitlines()
    nonempty=0
    for i,line in enumerate(lines[:60]):
        if not line.strip():continue
        nonempty+=1
        if nonempty>20:break
        label=fold(line.strip()).strip(" .:;–—-")
        if re.match(r"^(?:ban nhan xet|phu luc|thong cao bao chi|giay chung nhan|can cu|kinh gui|dieu\s+\d+)\b",label):
            return None
        if label in HEADINGS:
            return "\n".join(lines[:i]),HEADINGS[label],lines[i+1:]
    return None


def serial(masthead, primary):
    p=PRIMARY_SERIAL if primary else LAYOUT_SERIAL
    matches=list(p.finditer(masthead))
    # An additional explicit Số line, even malformed, is conflicting proof.
    if len(matches)!=1 or len(re.findall(r"(?im)^\s*Số[ \t]*:",masthead))!=1:
        return None
    m=matches[0]
    digits=re.sub(r"[ \t…]","",m[1])
    code=m[2].upper()
    return (digits+"/"+code,m) if re.fullmatch(r"\d{1,7}",digits) and code in CODES else None


def printed_issuer(masthead,m,code):
    # Use only the left masthead before the labelled serial. Neither the
    # subject, URL, date locality nor signature block can establish an issuer.
    labels=[]
    for line in masthead[:m.start()].splitlines():
        f=fold(line).strip()
        f=re.split(r"\b(?:cong hoa xa hoi chu nghia viet nam|doc lap\s*[-–—]?\s*tu do)\b",f,maxsplit=1)[0].strip()
        if re.match(r"^(?:ubnd|uy ban nhan dan|tinh|thanh pho|so|bo)\b",f):
            labels.append(f)
    if code=="QĐ-BYT":
        return "Bộ Y tế" if labels==["bo y te"] else ""
    agency=""
    # Province is explicitly printed, either on the same left-side line or
    # immediately wrapped beneath the parent council.
    rest=labels[:]
    if not rest:return ""
    first=rest.pop(0)
    parent=re.fullmatch(r"(?:ubnd|uy ban nhan dan)(?:\s+(.*))?",first)
    if not parent:return ""
    region=parent[1] or (rest.pop(0) if rest else "")
    found=""
    for p in PROVINCES.values():
        name="Hồ Chí Minh" if p=="TP.HCM" else p
        level="thành phố" if fold(p) in CITIES else "tỉnh"
        aliases={fold(name),fold(p)}
        if region in {fold(level)+" "+n for n in aliases}:found=level+" "+name
    if not found:return ""
    if code in {"QĐ-UBND","KH-UBND"} and not rest:
        return "UBND "+found
    expected={"QĐ-SNV":"Sở Nội vụ","QĐ-SNNMT":"Sở Nông nghiệp và Môi trường","BC-SNNMT":"Sở Nông nghiệp và Môi trường"}.get(code)
    return expected+" "+found if expected and rest==[fold(expected)] else ""


def date_value(masthead, match, primary):
    pat=DATE_PRIMARY if primary else DATE_LAYOUT
    f=fold(masthead)
    matches=list(pat.finditer(f))
    # Multiple issue-date labels are ambiguous. A date after the formal
    # heading is never consulted.
    if len(matches)!=1 or len(re.findall(r"\bngay\b",f))!=1:return ""
    m=matches[0];day=re.sub(r"[ \t]","",m[1] or "")
    if primary and day in {"","…","..."}:
        # Actual two-column PDFs may put the day overlay on the serial's
        # line, to its right. Require the exact isolated digits on that
        # same line, not a nearby year, timestamp, or another source.
        tail=masthead[match.end():].split("\n",1)[0]
        detached=re.fullmatch(r"[ \t]{2,}(\d{1,2})[ \t]*",tail)
        if not detached:return ""
        day=detached[1]
    try:return date(int(m[3]),int(m[2]),int(day)).isoformat()
    except ValueError:return ""


def primary_subject(lines,agency):
    # The primary extractor preserves horizontal reading order and omits
    # rotated watermark fragments that Poppler emits as separate lines.
    bits=[]
    expected=fold(agency)
    for raw in lines[:18]:
        line=" ".join(raw.translate(str.maketrans("ƣƢ","ưƯ")).split())
        if not line:
            if bits:break
            continue
        label=fold(line)
        if (re.match(r"^(?:can cu|theo de nghi|kinh gui|noi nhan|dieu\s+\d+|[ivxlcdm]+[.)]\s+)",label)
                or label in {expected,expected.replace("ubnd","uy ban nhan dan")}
                or (bits and re.match(r"^(?:giam doc so|bo truong bo)\b",label))):
            break
        if re.fullmatch(r"[\d\W_]+",label):return ""
        bits.append(line)
    title=" ".join(bits)
    return title if 12<=len(title)<=600 else ""


def verify_layout_header(primary_text,layout_text):
    p=split_formal(primary_text);q=split_formal(layout_text)
    if not p or not q or p[1]!=q[1]:return {}
    # The national motto must be present in BOTH pre-heading mastheads.
    if any(not re.search(r"cong hoa xa hoi chu nghia viet nam",fold(h),re.I)
           or not re.search(r"doc lap\s*[-–—]?\s*tu do\s*[-–—]?\s*hanh phuc",fold(h),re.I)
           for h in (p[0],q[0])):return {}
    a=serial(p[0],True);b=serial(q[0],False)
    if not a or not b or a[0]!=b[0]:return {}
    number=a[0];code=number.split("/")[1]
    if CODES[code]!=p[1]:return {}
    # Independently recover all date components and the printed authority.
    # Both engines read the same original PDF; this is a cross-extractor
    # check, NOT two independent source documents.
    da=date_value(p[0],a[1],True);db=date_value(q[0],b[1],False)
    if not da or da!=db:return {}
    aa=printed_issuer(p[0],a[1],code);ab=printed_issuer(q[0],b[1],code)
    if not aa or aa!=ab:return {}
    subject=primary_subject(p[2],aa)
    if p[1]=="Kế hoạch":
        from .document_header import plan_subject
        subject=plan_subject(primary_text)
    if not subject:return {}
    return {"doc_number":number,"doc_type":p[1],"agency":aa,"issue_date":da,"title":subject,
            **({"plan_subject_parser":2} if p[1]=="Kế hoạch" else {}),
            "header_evidence":True,"issuer_masthead_parser":2,"issuer_masthead_evidence":True,
            "verification_method":"poppler_layout_crosscheck"}


def recover_layout_header(data,primary_text):
    # Only run the optional second engine on the observed narrow candidate
    # set, before expensive image OCR; never on unnumbered image-only PDFs.
    p=split_formal(primary_text)
    if not p or not serial(p[0],True) or not shutil.which("pdftotext") or len(data)>32*1024*1024:
        return {}
    try:
        completed=subprocess.run(["pdftotext","-f","1","-l","1","-layout","-enc","UTF-8","-","-"],
                    input=data,capture_output=True,timeout=5,check=True)
        if len(completed.stdout)>128*1024:return {}
        return verify_layout_header(primary_text,completed.stdout.decode("utf-8",errors="strict"))
    except (OSError,subprocess.SubprocessError,UnicodeError):
        return {}


def missing_printed_agency(result):
    """Only old incomplete formal headers in the exercised scope."""
    return bool(result.get("header_evidence") and not result.get("agency")
                and re.fullmatch(r"\d{1,7}/"+CODE,str(result.get("doc_number",""))))
