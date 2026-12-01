"""Bounded watchlist queries: a title is a candidate, never a confirmed law."""
import re
from datetime import datetime,timezone
from urllib.parse import urlencode,urlsplit
from .normalizer import clean_title,normalize_document_number,is_draft_title,extract_doc_info
from .document_header import fold

LAW_DOMAINS=("quochoi.vn","chinhphu.vn","vbpl.vn","phapluat.gov.vn","luatvietnam.vn","thuvienphapluat.vn")

def law_search_batches(entries,now=None,batch_size=4,max_batches=2):
    """Rotate by 30-minute slots; cover the complete catalog without long bursts."""
    now=now or datetime.now(timezone.utc)
    entries=[row for row in entries if row.get("query_title")]
    groups=[entries[i:i+batch_size] for i in range(0,len(entries),batch_size)]
    if not groups: return []
    offset=(int(now.timestamp())//1800*max_batches)%len(groups)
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
    if not re.match(r"^(?:bo luat|luat|\d+/20\d{2}/qh16)\b",plain): return False
    if not any(fold(row["query_title"]) in plain for row in batch): return False
    path=urlsplit(link).path.lower()
    return bool("/van-ban/" in path or "-d1.html" in path or "docid=" in link.lower()
                or "itemid=" in link.lower() and host.endswith("vbpl.vn"))
