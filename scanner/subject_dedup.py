"""Secondary subject matching; a similar title alone never proves identity."""
import re
import unicodedata
from collections import defaultdict
from difflib import SequenceMatcher
from .normalizer import normalize_document_number, is_draft_title, is_legal_news_article, has_verified_original_attachment
from .date_verifier import parse_date

def subject_text(title,number="",kind=""):
    value=unicodedata.normalize("NFC",str(title or "")).casefold()
    # Strip only the record's own leading document label and number.
    if kind and not is_draft_title(value):
        value=re.sub(r"^\s*"+re.escape(kind.casefold())+r"\b\s*","",value,count=1)
    if number:
        value=re.sub(r"^\s*(?:số\s*)?"+re.escape(number.casefold())+r"(?![\w/])\s*","",value,count=1)
    value=re.sub(r"^\s*v\s*/\s*v\s*","về việc ",value)
    return " ".join(re.findall(r"[^\W_]+",value,flags=re.UNICODE))

def agency_key(value):
    value=" ".join(re.findall(r"[^\W_]+",unicodedata.normalize("NFC",str(value or "")).casefold()))
    value=re.sub(r"^(ubnd|hđnd|ủy ban nhân dân|hội đồng nhân dân) tp (?=\w)",r"\1 thành phố ",value)
    value=re.sub(r"^ubnd\b","ủy ban nhân dân",value)
    value=re.sub(r"^hđnd\b","hội đồng nhân dân",value)
    # Registry names and aggregator names are not proof of issuing authority.
    if re.fullmatch(r"chính phủ|quốc hội|thủ tướng chính phủ|ngân hàng nhà nước(?: việt nam)?|bộ [\w ]+|(?:ủy ban nhân dân|hội đồng nhân dân|sở [\w ]+) (?:tỉnh|thành phố) [\w ]+",value):
        if not re.search(r"cổng thông tin|trang web|văn bản của|nguồn",value):
            return value
    return ""

def issue_day(row):
    if not str(row.get("date_basis","")).startswith("issue_date"):
        return ""
    d=parse_date(row.get("document_date") or row.get("verified_date"))
    return d.date().isoformat() if d else ""

def number_key(row):
    raw=str(row.get("doc_number") or "").strip()
    # Some feeds append a date to the number. Strip only a matching issue day.
    suffix=re.fullmatch(r"(\d+/20\d{2}/[A-ZĐ-]+)\s+(\d{1,2}/\d{1,2}/20\d{2})",raw)
    if suffix and parse_date(suffix[2]) and parse_date(suffix[2]).date().isoformat()==issue_day(row):
        raw=suffix[1]
    n=normalize_document_number(raw)
    return re.sub(r"/TT-BGDDT$","/TT-BGDĐT",n)

class SubjectIndex:
    def __init__(self,rows=()):
        self.groups=defaultdict(list)
        self.words=defaultdict(set)
        for row in rows:
            self.add(row)

    def _record(self,row):
        if is_legal_news_article(row.get("source_url") or row.get("link","")) and not has_verified_original_attachment(row):
            return None
        kind=row.get("doc_type","")
        draft=kind=="Dự thảo" or is_draft_title(row.get("title",""))
        agency=agency_key(row.get("agency"))
        if not agency or not kind:
            return None
        title=subject_text(row.get("title",""),row.get("doc_number",""),kind)
        if len(title)<45 or len(title.split())<9:
            return None
        return (agency,kind,draft),title,number_key(row),issue_day(row),row.get("source_url") or row.get("link","")

    def add(self,row):
        record=self._record(row)
        if not record:
            return
        group,title,number,day,url=record
        pos=len(self.groups[group])
        self.groups[group].append(record)
        for word in set(title.split()):
            if len(word)>=4:
                self.words[(group,word)].add(pos)

    def match(self,row):
        record=self._record(row)
        if not record:
            return None
        group,title,number,day,url=record
        # Compare only same authority/type/draft status, with bounded candidate work.
        tokens=set(title.split())
        candidates=defaultdict(int)
        for word in tokens:
            if len(word)>=4:
                for pos in self.words.get((group,word),()):
                    candidates[pos]+=1
        best=None
        for pos,_ in sorted(candidates.items(),key=lambda x:(-x[1],-x[0]))[:60]:
            _,other,n,d,link=self.groups[group][pos]
            if url==link or (number and n and number!=n) or (day and d and day!=d):
                continue
            if title==other:
                score=1.0
            else:
                a,b=set(title.split()),set(other.split())
                if len(a&b)/max(1,len(a|b))<0.82:
                    continue
                score=SequenceMatcher(None,title,other,autojunk=False).ratio()
                if score<0.92:
                    continue
            # Automatic suppression only when the same normalized official
            # number and explicit issuer agree. Missing numbers remain reviewable.
            confirmed=bool(number and n and number==n and not group[2] and ((day and d and day==d) or (not day and not d and title==other and re.search(r"/20\d{2}/",number))))
            match={"status":"confirmed" if confirmed else "suspected","similarity":round(score,3),"matched_url":link}
            if confirmed:
                return match
            if best is None or score>best["similarity"]:
                best=match
        return best
