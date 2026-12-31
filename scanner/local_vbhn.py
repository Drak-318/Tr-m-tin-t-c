"""Cross-check a provincial consolidated decision's own masthead and certification.

Only the observed year-qualified VBHN-QĐ-UBND form is in scope. The first page
has a consolidated-document label, not the issuing authority. The last page's
formal certification, not a cited original or upload signature, supplies the
authority. Both text extractors must agree on the labelled number, date,
province and subject; no OCR guess or filename inference.
"""
from datetime import date
import re
import shutil
import subprocess
import unicodedata
from .admin_routing import PROVINCES, fold

CITIES = {"Hà Nội","TP.HCM","Hải Phòng","Huế","Đà Nẵng","Cần Thơ"}
REGIONS = {fold("Hồ Chí Minh" if p=="TP.HCM" else p):
           ("thành phố" if p in CITIES else "tỉnh")+" "+("Hồ Chí Minh" if p=="TP.HCM" else p)
           for p in PROVINCES.values()}
SERIAL = re.compile(r"(?im)^[ \t]*Số[ \t]*:[ \t]*(\d(?:[ \t]*\d){0,6})[ \t]*/[ \t]*(20\d{2})/VBHN-QĐ-UBND[ \t]+([^\n]+)$")
NUMBER = re.compile(r"\d{1,7}/20\d{2}/VBHN-QĐ-UBND")
TITLE_STOP = re.compile(r"^(?:quyet dinh\s+so\s+\d+\s*/|can cu\b|dieu\s+\d+\b|noi nhan\b|phu luc\b)")


def compact_date(text):
    m=re.fullmatch(r"([a-z ]+),\s*(ngay[\s\d]+t[\s]*h[\s]*a[\s]*n[\s]*g[\s\d]+n[\s]*a[\s]*m[\s\d]+)",fold(text).strip())
    if not m:return None
    region=" ".join(m[1].split())
    if region not in REGIONS:return None
    value=re.fullmatch(r"ngay(\d{1,2})thang(\d{1,2})nam(20\d{2})",re.sub(r"\s+","",m[2]))
    if not value:return None
    try:return region,date(int(value[3]),int(value[2]),int(value[1])).isoformat()
    except ValueError:return None


def first_page(text):
    lines=unicodedata.normalize("NFC",text or "").splitlines()
    formal=[i for i,line in enumerate(lines[:45]) if fold(line.strip())=="quyet dinh"]
    if len(formal)!=1:return None
    boundary=formal[0]
    masthead="\n".join(lines[:boundary])
    f=fold(masthead)
    if not (re.search(r"(?m)^[ \t]*van ban hop nhat(?:[ \t]{2,}(?:cong hoa xa hoi chu nghia viet nam|doc lap[^\n]*))?[ \t]*$",f)
            and re.search(r"cong hoa xa hoi chu nghia viet nam",f)
            and re.search(r"doc lap\s*[-–—]?\s*tu do\s*[-–—]?\s*hanh phuc",f)):
        return None
    # A separate or conflicting own serial cannot be silently ignored.
    matches=list(SERIAL.finditer(masthead))
    if len(matches)!=1 or len(re.findall(r"(?im)^\s*Số\s*:",masthead))!=1:return None
    m=matches[0]
    n=re.sub(r"\s+","",m[1])+"/"+m[2]+"/VBHN-QĐ-UBND"
    stamp=compact_date(m[3])
    if not stamp or stamp[1][:4]!=m[2]:return None
    bits=[]
    for raw in lines[boundary+1:boundary+18]:
        line=" ".join(raw.split())
        if not line:
            if bits:break
            continue
        if TITLE_STOP.match(fold(line)):break
        bits.append(line)
    subject=" ".join(bits)
    if not 12<=len(subject)<=800:return None
    # A real consolidated decision starts its body with a cited original.
    # Do not mistake the underlying decision's own number for the VBHN number.
    if not any(re.match(r"^quyet dinh\s+so\s+\d+\s*/",fold(line.strip()))
               for line in lines[boundary+1:boundary+24]):
        return None
    return n,*stamp,subject


def certification(text):
    lines=unicodedata.normalize("NFC",text or "").splitlines()
    # The left recipient list may share a line with this right-hand heading.
    hits=[i for i,line in enumerate(lines[:45])
          if re.search(r"(?:^|[ \t]{2,})xac thuc van ban hop nhat\s*$",fold(line.strip()))]
    if len(hits)!=1:return None
    i=hits[0]
    earlier=[fold(line.strip()) for line in lines[max(0,i-10):i] if line.strip()]
    authorities=[]
    for pos,label in enumerate(earlier):
        if label=="uy ban nhan dan" and pos+1<len(earlier):
            label+=" "+earlier[pos+1]
        if label.startswith("uy ban nhan dan "):
            authorities.append(label[len("uy ban nhan dan "):])
    candidates=[key for key,agency in REGIONS.items() if authorities==[fold(agency)]]
    if len(candidates)!=1:return None
    dates=[d for line in lines[i+1:i+12]
           if (d:=compact_date(re.split(r"[ \t]{3,}",line.strip())[-1]))]
    if len(dates)!=1 or dates[0][0]!=candidates[0]:return None
    if not any(re.search(r"(?:^|[ \t]{2,})(?:kt\.\s*|pho\s+)?chu tich\s*$",fold(line.strip()))
               for line in lines[i+1:i+18]):
        return None
    return dates[0]


def crosscheck(first, tail, layout_first, layout_tail):
    a=first_page(first); b=first_page(layout_first)
    if not a or a!=b:return {}
    n,region,day,title=a
    if certification(tail)!=(region,day) or certification(layout_tail)!=(region,day):return {}
    return {"doc_number":n,"doc_type":"Văn bản hợp nhất","agency":"UBND "+REGIONS[region],
            "issue_date":day,"title":title,"header_evidence":True,
            "issuer_certification_evidence":True,"local_vbhn_parser":1,
            "verification_method":"local_vbhn_certification_crosscheck"}


def generic_subject(title):
    title=str(title or "").strip()
    return not title or title=="Văn bản hợp nhất" or title.startswith("Văn bản hợp nhất số ")


def needs_review(result):
    return bool(result.get("header_evidence") and NUMBER.fullmatch(str(result.get("doc_number","")))
                and result.get("local_vbhn_parser")!=1 and result.get("local_vbhn_checked")!=1
                and (not result.get("agency") or generic_subject(result.get("title")))
                and shutil.which("pdftotext"))


def recover(data, primary_text, doc):
    if not first_page(primary_text) or not 2<=len(doc)<=300 or len(data)>32*1024*1024 or not shutil.which("pdftotext"):
        return {}
    try:
        primary_tail=doc[-1].get_text("text",sort=True)
        if not certification(primary_tail):return {}
        layouts=[]
        for page in (1,len(doc)):
            r=subprocess.run(["pdftotext","-f",str(page),"-l",str(page),"-layout","-enc","UTF-8","-","-"],
                             input=data,capture_output=True,timeout=5,check=True)
            if len(r.stdout)>128*1024:return {}
            layouts.append(r.stdout.decode("utf-8",errors="strict"))
        return crosscheck(primary_text,primary_tail,*layouts)
    except (OSError,subprocess.SubprocessError,UnicodeError,RuntimeError):
        return {}
