"""Bounded watchlist queries: a title is a candidate, never a confirmed law."""
import re
import json
from functools import lru_cache
from pathlib import Path
from datetime import datetime,timezone
from urllib.parse import urlencode,urlsplit
from .normalizer import clean_title,normalize_document_number,is_draft_title,extract_doc_info
from .document_header import fold

LAW_DOMAINS=("quochoi.vn","chinhphu.vn","vbpl.vn","phapluat.gov.vn","luatvietnam.vn","thuvienphapluat.vn")

def _words(value):
    return " ".join(re.findall(r"[a-z0-9]+",fold(clean_title(value))))

@lru_cache(maxsize=1)
def session_catalog():
    return json.loads((Path(__file__).resolve().parents[1]/"session_law_watchlist.json").read_text(encoding="utf-8"))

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

def law_scope(title,number,kind,entries=None,year=None):
    """Only matching numbered session laws may enter main output."""
    if kind not in {"Luật","Bộ luật"} or is_draft_title(title):
        return "not_law"
    catalog=session_catalog() if entries is None or year is None else {}
    entries=catalog.get("entries",[]) if entries is None else entries
    year=catalog.get("year") if year is None else year
    n=normalize_document_number(number)
    if n and re.fullmatch(r"\d+/20\d{2}/QH\d+",n) and not re.fullmatch(r"\d+/"+str(year)+r"/QH16",n):
        return "outside"
    if not re.fullmatch(r"\d+/"+str(year)+r"/QH16",n):
        return "unresolved"
    plain=_words(title)
    if not re.match(r"^(?:(?:toan van|da co|chinh thuc)\s+)?(?:bo luat|luat|sua doi bo sung)\b",plain):
        return "unresolved"
    return "allowed" if len(matching_session_ids(title,entries))==1 else "unresolved"

def law_search_batches(entries,now=None,batch_size=4,max_batches=2):
    """Rotate by 30-minute slots; cover the complete catalog without long bursts."""
    now=now or datetime.now(timezone.utc)
    entries=[row for row in entries if row.get("query_title")]
    groups=[entries[i:i+batch_size] for i in range(0,len(entries),batch_size)]
    if not groups: return []
    offset=(int(now.timestamp())//1800)%len(groups)
    return [groups[(offset+i)%len(groups)] for i in range(min(max_batches,len(groups)))]

def law_search_url(batch):
    terms=" OR ".join('"'+str(x["query_title"]).replace('"',"")+'"' for x in batch)
    query="("+terms+") (\"QH16\" OR \"Luật số\") when:60d"
    return "https://news.google.com/rss/search?"+urlencode({"q":query,"hl":"vi","gl":"VN","ceid":"VN:vi"})

def law_candidate(item,batch,year):
    """Accept only a numbered law on an allowlisted public document page."""
    title=clean_title(item.get("title",""))
    if is_draft_title(title): return False
    link=item.get("source_url") or item.get("link","")
    host=(urlsplit(link).hostname or "").lower()
    if not any(host==d or host.endswith("."+d) for d in LAW_DOMAINS): return False
    n=normalize_document_number(item.get("doc_number") or extract_doc_info(title)[1])
    if not re.fullmatch(r"\d{1,7}/"+str(year)+r"/QH16",n): return False
    plain=fold(title)
    if not re.match(r"^(?:(?:toan van|da co)\s*[:\-]?\s*)?(?:bo luat|luat|\d+/20\d{2}/qh16)\b",plain): return False
    if not matching_session_ids(title,batch): return False
    path=urlsplit(link).path.lower()
    return bool("/van-ban/" in path or "-d1.html" in path or "docid=" in link.lower()
                or "itemid=" in link.lower() and host.endswith("vbpl.vn"))
