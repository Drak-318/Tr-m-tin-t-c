"""Bounded watchlist queries: a title is a candidate, never a confirmed law."""
import re
import json
from functools import lru_cache
from pathlib import Path
from datetime import datetime,timezone
from urllib.parse import urlencode,urlsplit
from .normalizer import clean_title,normalize_document_number,is_draft_title,extract_doc_info
from .document_header import fold

LAW_DOMAINS=("quochoi.vn","chinhphu.vn","vbpl.vn","vbpl.moj.gov.vn","phapluat.gov.vn","luatvietnam.vn","thuvienphapluat.vn","bcy.gov.vn")

def _words(value):
    return " ".join(re.findall(r"[a-z0-9]+",fold(clean_title(value))))

@lru_cache(maxsize=1)
def session_catalog():
    return json.loads((Path(__file__).resolve().parents[1]/"session_law_watchlist.json").read_text(encoding="utf-8"))

def session_tracking_enabled():
    """The completed special session catalogue is retained for audit/explicit opt-in."""
    return session_catalog().get("tracking_enabled", True) is True


def active_law_scope(title, number, kind):
    """Normal delivery must not be restricted to the retired 38-law catalogue."""
    if session_tracking_enabled():
        return law_scope(title, number, kind)
    if kind not in {"Luật", "Bộ luật"} or is_draft_title(title):
        return "not_law"
    n = normalize_document_number(number)
    if not re.fullmatch(r"\d{1,7}/20\d{2}/QH\d+", n):
        return "unresolved"
    own_title = re.sub(r"^(?:Toàn văn|Đã có|Chính thức)\s*[:\-]?\s*", "", clean_title(title), flags=re.I)
    if not re.match(r"^(?:Bộ luật|Luật)\b", own_title, re.I):
        return "unresolved"
    own_kind, own_number = extract_doc_info(own_title)
    if own_kind not in {"Luật", "Bộ luật"} or normalize_document_number(own_number) != n:
        return "unresolved"
    # Other delivery guards still verify date, source, identity and age.
    return "allowed"


def law_aliases(row):
    values=[row.get("query_title",""),row.get("title","")]
    values.extend(re.findall(r"(?:Bộ luật|Luật)\s+.+?(?=,\s*(?:Bộ luật|Luật)\s|$)",row.get("title",""),re.I))
    if row.get("id")==7:
        values.extend(["Luật Ban hành văn bản quy phạm pháp luật","Luật VBQPPL","Luật ban hành VBQPPL"])
    if row.get("id")==30:
        values.extend(["Luật Phòng cháy, chữa cháy","Luật PCCC"])
    return tuple(dict.fromkeys(_words(v) for v in values if v))

def matching_session_ids(title,entries):
    plain=" "+_words(title)+" "
    return [row["id"] for row in entries if any(" "+v+" " in plain for v in law_aliases(row))]

def law_scope(title,number,kind,entries=None,year=None,now=None):
    """Only matching numbered session laws may enter main output."""
    if kind not in {"Luật","Bộ luật"} or is_draft_title(title):
        return "not_law"
    default_scope=entries is None and year is None
    catalog=session_catalog() if entries is None or year is None else {}
    entries=catalog.get("entries",[]) if entries is None else entries
    year=catalog.get("year") if year is None else year
    n=normalize_document_number(number)
    from zoneinfo import ZoneInfo
    now=now or datetime.now(ZoneInfo("Asia/Ho_Chi_Minh"))
    active_year=now.astimezone(ZoneInfo("Asia/Ho_Chi_Minh")).year if now.tzinfo else now.year
    if default_scope and active_year>int(year) and re.fullmatch(r"\d+/"+str(active_year)+r"/QH\d+",n):
        own_title=re.sub(r"^(?:Toàn văn|Đã có|Chính thức)\s*[:\-]?\s*","",title,flags=re.I)
        own_kind,own_number=extract_doc_info(own_title)
        return "allowed" if own_kind in {"Luật","Bộ luật"} and normalize_document_number(own_number)==n else "unresolved"
    if n and re.fullmatch(r"\d+/20\d{2}/QH\d+",n) and not re.fullmatch(r"\d+/"+str(year)+r"/QH16",n):
        return "outside"
    if not re.fullmatch(r"\d+/"+str(year)+r"/QH16",n):
        return "unresolved"
    plain=_words(title)
    if not re.match(r"^(?:(?:toan van|da co|chinh thuc)\s+)?(?:bo luat|luat|sua doi bo sung)\b",plain):
        return "unresolved"
    matched=[row for row in entries if row["id"] in matching_session_ids(title,entries)]
    if any(n in {normalize_document_number(x.get("number")) for x in row.get("historical_references",[])} for row in matched):
        return "outside"
    numbered=[row for row in entries if normalize_document_number(row.get("expected_number"))==n]
    if numbered:
        return "allowed" if len(numbered)==1 and numbered[0] in matched else "unresolved"
    if len(matched)!=1 or matched[0].get("expected_number"):
        return "unresolved"
    return "allowed"

def law_search_batches(entries,now=None,batch_size=4,max_batches=2):
    """Rotate by five-minute slots; cover the complete catalog without long bursts."""
    now=now or datetime.now(timezone.utc)
    entries=[row for row in entries if row.get("query_title")]
    groups=[entries[i:i+batch_size] for i in range(0,len(entries),batch_size)]
    if not groups: return []
    offset=(int(now.timestamp())//300)%len(groups)
    return [groups[(offset+i)%len(groups)] for i in range(min(max_batches,len(groups)))]

def numbered_law_targets(entries,now=None,limit=3):
    """Rotate exact references independently of the title-search catalogue."""
    now=now or datetime.now(timezone.utc)
    rows=[row for row in entries if re.fullmatch(r"\d+/20\d{2}/QH16",str(row.get("expected_number","")))]
    if not rows: return []
    offset=(int(now.timestamp())//300)%len(rows)
    urgent=[row for row in rows if row.get("id") in {10,12}]
    rotated=[rows[(offset+i)%len(rows)] for i in range(len(rows))]
    return (urgent+[row for row in rotated if row not in urgent])[:min(limit,len(rows))]

def law_search_url(batch):
    def term(row):
        title='"'+str(row["query_title"]).replace('"',"")+'"'
        number=str(row.get("expected_number") or "").replace('"',"")
        observed=str(row.get("observed_number") or "").replace('"',"")
        if number:
            return f'({title} "{number}")'
        if re.fullmatch(r"\d+/20\d{2}/QH\d+",observed):
            # The cited number improves discovery, but cannot constrain identity.
            return f'(({title} "{observed}") OR {title})'
        return title
    terms=" OR ".join(term(x) for x in batch)
    query="("+terms+") (\"QH16\" OR \"Luật số\") when:60d"
    return "https://news.google.com/rss/search?"+urlencode({"q":query,"hl":"vi","gl":"VN","ceid":"VN:vi"})

def law_candidate(item,batch,year):
    """Accept only a numbered law on an allowlisted public document page."""
    title=clean_title(item.get("title",""))
    if is_draft_title(title): return False
    link=item.get("source_url") or item.get("link","")
    host=(urlsplit(link).hostname or "").lower()
    if not any(host==d or host.endswith("."+d) for d in LAW_DOMAINS): return False
    # A search hit's metadata or snippet can describe a cited law rather than the
    # instrument itself. Require the law's own number in the title and reject a
    # contradictory supplied identifier.
    own_title=re.sub(r"^(?:Toàn văn|Đã có|Chính thức)\s*[:\-]?\s*","",title,flags=re.I)
    kind,own=extract_doc_info(own_title)
    n=normalize_document_number(own)
    supplied=normalize_document_number(item.get("doc_number"))
    if kind not in {"Luật","Bộ luật"} or (supplied and supplied!=n): return False
    if not re.fullmatch(r"\d{1,7}/"+str(year)+r"/QH16",n): return False
    plain=fold(title)
    if not re.match(r"^(?:(?:toan van|da co)\s*[:\-]?\s*)?(?:bo luat|luat|\d+/20\d{2}/qh16)\b",plain): return False
    if law_scope(title,n,kind,entries=batch,year=year)!="allowed": return False
    path=urlsplit(link).path.lower()
    return bool("/van-ban/" in path or re.search(r"-d[12]\.html$",path) or "docid=" in link.lower()
                or "itemid=" in link.lower() and host in {"vbpl.vn","www.vbpl.vn","vbpl.moj.gov.vn"}
                or (host=="bcy.gov.vn" and "p_steering=" in link.lower())
                or path.endswith(".pdf") and (host.endswith(".luatvietnam.vn") or host.endswith(".thuvienphapluat.vn") or host.endswith(".chinhphu.vn") or host=="media.bcy.gov.vn"))


def known_law_candidates(batch,year):
    """Catalogue links are discovery hints, not verified issuance or attachment evidence."""
    candidates=[]
    for row in batch:
        for lead in row.get("public_leads",[]):
            item={"title":lead.get("title",""),"link":lead.get("link",""),
                  "doc_number":row.get("expected_number",""),"doc_type":"Luật",
                  "agency":"Quốc hội","published_date":None,
                  "date_source":"session_watch_needs_verification"}
            if law_candidate(item,[row],year):
                candidates.append(item)
    return candidates


def search_session_law_web(batch, year, max_results=6):
    """Independent public-index fallback for missing numbers; no page-access bypass."""
    try:
        from ddgs import DDGS
    except ImportError:
        return [], "DDGS_NOT_INSTALLED"
    hits=[]
    seen=set()
    errors=[]
    for target in batch[:2]:
        title=str(target.get("query_title","")).replace('"',"").strip()
        if not title:
            continue
        number=str(target.get("expected_number","")).replace('"',"")
        if not number:
            observed=str(target.get("observed_number",""))
            if re.fullmatch(r"\d+/20\d{2}/QH\d+",observed):
                number=observed
        query=f'"{title}" "{number}"' if number else f'"{title}" "{year}" "QH16"'
        try:
            rows=DDGS(timeout=8).text(query,region="vn-vi",safesearch="moderate",max_results=max(1,min(8,int(max_results))),backend="auto")
            for row in rows or []:
                candidate={"title":clean_title(row.get("title","")),"link":str(row.get("href") or row.get("url") or ""),"published_date":None,"source_published_date":row.get("date") or "","date_source":"session_watch_needs_verification"}
                if candidate["link"] in seen or not law_candidate(candidate,[target],year):
                    continue
                kind,own=extract_doc_info(re.sub(r"^(?:Toàn văn|Đã có|Chính thức)\s*[:\-]?\s*","",candidate["title"],flags=re.I))
                candidate.update({"doc_number":normalize_document_number(own),"doc_type":kind,"agency":"Quốc hội"})
                hits.append(candidate)
                seen.add(candidate["link"])
        except Exception as exc:
            errors.append(type(exc).__name__)
    return hits, ";".join(errors)

def law_status_report(entries,state,reviews,year):
    """Compact GitHub summary; confirmed delivery and candidate URLs are distinct."""
    rows=["","### Theo dõi luật kỳ họp (chi tiết GitHub)","| Luật | Tình trạng | Số hiệu |","|---|---|---|"]
    confirmed=list(state.get("documents",{}).values())
    pending=list(reviews.values())
    for entry in entries:
        def matching(doc):
            number=normalize_document_number(doc.get("doc_number"))
            kind=doc.get("doc_type") or extract_doc_info(doc.get("title",""))[0]
            return (bool(doc.get("link")) and law_scope(doc.get("title",""),number,kind,entries=entries,year=year)=="allowed"
                    and entry["id"] in matching_session_ids(doc.get("title",""),entries)
                    and (not entry.get("expected_number") or number==normalize_document_number(entry.get("expected_number"))))
        delivered=next((d for d in confirmed if matching(d)),None)
        lead=next((d for d in pending if matching(d) and d.get("status") not in {"excluded_by_filter","excluded_old"}),None)
        hints=known_law_candidates([entry],year)
        row=delivered or lead or (hints[0] if hints else {})
        status="Đã đồng bộ" if delivered else "Đã có link - chờ xác minh" if row else "Chưa có link"
        rows.append(f"| {entry['title']} | {status} | {row.get('doc_number') or entry.get('expected_number') or '—'} |")
    return rows
