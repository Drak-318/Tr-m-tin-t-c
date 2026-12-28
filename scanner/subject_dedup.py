"""Secondary subject matching; a similar title alone never proves identity."""
import re
import unicodedata
from collections import defaultdict
from difflib import SequenceMatcher
from urllib.parse import urlsplit
from .deduplication import document_url_key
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
    value=re.sub(r"^chủ tịch ubnd\b","chủ tịch ủy ban nhân dân",value)
    if value=="cục thuế": return value
    chair=re.fullmatch(r"chủ tịch ủy ban nhân dân (tỉnh|thành phố) ([\w ]+)",value)
    if chair:
        from .admin_routing import PROVINCES
        cities={"Hà Nội","TP.HCM","Hải Phòng","Huế","Đà Nẵng","Cần Thơ"}
        for province in PROVINCES.values():
            locality="Hồ Chí Minh" if province=="TP.HCM" else province
            if chair[1]==("thành phố" if province in cities else "tỉnh") and chair[2]==locality.casefold():
                return value
        return ""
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


def proven_detail_parent_matches(rows, known_rows=()):
    """Identify scoped unnumbered official wrappers of a verified own PDF.

    A detail page may be collected independently of its signed original.
    Only audited portal routes, exact same parent association, issuer/type,
    normalized full subject and a single unambiguous PDF qualify. Never
    suppress different attachments, numbered documents, or arbitrary news.
    Existing delivery rows and article discovery/recheck memory stay intact.
    """
    def detail_key(url):
        from .daklak_detail import detail_key as daklak_key
        if key:=daklak_key(url):
            return ("daklak",key)
        try:
            p=urlsplit(str(url or ""))
            if (p.scheme!="https" or p.username or p.password
                    or p.port not in (None,443) or p.query):
                return None
            if (p.hostname=="dongnai.gov.vn" and not p.fragment
                    and re.fullmatch(r"/vi/news/Tin-chi-dao-dieu-hanh/[a-z0-9-]+-[1-9]\d*\.html",p.path)):
                return ("dongnai",document_url_key(url))
        except ValueError:
            pass
        return None
    children=defaultdict(dict)
    conflicting=set()
    verified_urls=defaultdict(set)
    for row in (*known_rows,*rows):
        key=detail_key(row.get("discovery_article_url"))
        if not key or not has_verified_original_attachment(row) or not issue_day(row):
            continue
        if row.get("date_source")!="document_first_page" or row.get("attachment_kind")!="pdf":
            continue
        if is_draft_title(row.get("title","")):
            continue
        scope=key[0]
        verified_urls[key].add(document_url_key(row["attachment_url"]))
        issuer=agency_key(row.get("agency"))
        kind=row.get("doc_type","")
        number=number_key(row)
        try:
            file=urlsplit(row.get("attachment_url",""))
            if (file.scheme!="https" or file.username or file.password
                    or file.port not in (None,443)
                    or not file.path.lower().endswith(".pdf")):
                continue
            if scope=="daklak":
                if (file.hostname!="vpubnd.daklak.gov.vn"
                        or file.query or file.fragment
                        or not file.path.startswith("/CMS/Content/VanBan/")
                        or issuer!="ủy ban nhân dân tỉnh đắk lắk" or not number
                        or document_url_key(row.get("link",""))!=document_url_key(row["attachment_url"])):
                    continue
            elif (file.hostname!="dongnai.gov.vn" or file.query or file.fragment
                    or not re.fullmatch(r"/uploads/binhphuoc/news/20\d{2}_(?:0[1-9]|1[0-2])/[^/]+\.pdf",file.path,re.I)
                    or issuer!="ủy ban nhân dân thành phố đồng nai"
                    or kind!="Quyết định"
                    or not re.fullmatch(r"[1-9]\d*/QĐ-UBND",number)
                    or document_url_key(row.get("link",""))!=document_url_key(row["attachment_url"])):
                continue
        except ValueError:
            continue
        title=subject_text(row.get("title",""),row.get("doc_number",""),kind)
        # PDF text extraction can include an exact repeated printed masthead.
        suffixes=("chủ tịch "+issuer,issuer)
        for suffix in suffixes:
            if title.endswith(" "+suffix):
                title=title[:-len(suffix)-1]
                break
        if len(title)<45 or len(title.split())<9:
            continue
        attachment=document_url_key(row["attachment_url"])
        previous=children[key].get(attachment)
        if previous and (previous[0],previous[1],number_key(previous[2]),issue_day(previous[2]))!=(kind,title,number,issue_day(row)):
            conflicting.add(key)
        children[key][attachment]=(kind,title,row)
    matches={}
    for i,row in enumerate(rows):
        key=detail_key(row.get("source_url") or row.get("link"))
        if (not key or detail_key(row.get("link"))!=key or key in conflicting
                or row.get("doc_number") or row.get("attachment_url")
                or row.get("structured_number_evidence") or row.get("catalog_number_evidence")
                or is_draft_title(row.get("title",""))):
            continue
        issuer=str(row.get("agency") or "").strip()
        if key[0]=="daklak":
            # The actual source registry label “Văn phòng UBND tỉnh Đắk Lắk - 4”
            # is not a distinct issuer. Only inside this exact detail route,
            # remove the observed numeric source suffix before comparison.
            issuer=re.sub(r"^văn phòng\s+","",issuer,flags=re.I)
            issuer=re.sub(r"\s+- 4$","",issuer)
            if agency_key(issuer)!="ủy ban nhân dân tỉnh đắk lắk":
                continue
        elif (issuer.casefold()!="ubnd tỉnh đồng nai - chỉ đạo điều hành"
                or row.get("doc_type")!="Quyết định"):
            continue
        options=children.get(key,{})
        if len(options)!=1 or len(verified_urls[key])!=1:
            continue
        kind,title,child=next(iter(options.values()))
        if (row.get("doc_type")==kind
                and subject_text(row.get("title",""),"",kind)==title
                and (not issue_day(row) or issue_day(row)==issue_day(child))):
            matches[i]={"matched_url":child["attachment_url"],"matched_number":child["doc_number"],
                        "status":"verified_detail_wrapper"}
    return matches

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
