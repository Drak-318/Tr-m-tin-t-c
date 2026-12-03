"""Sequence hints are scheduling signals, NEVER dates or exclusion rules."""
import re
from datetime import datetime
from zoneinfo import ZoneInfo
from .normalizer import (normalize_document_number, is_draft_title, is_local_scope,
                         is_local_central_rollout, is_legal_news_article,
                         has_verified_original_attachment)
from .date_verifier import parse_date

WINDOW=20

def sequence_key(number,year):
    number=normalize_document_number(number)
    number=re.sub(r"/TT-BGDDT$", "/TT-BGDĐT", number)
    m=re.fullmatch(r"(\d+)/(20\d{2})/(NĐ-CP|TT-[A-ZĐƯƠĂÂÊÔ0-9-]+)",number)
    if not m or m[2]!=str(year):
        return None
    return m[3],int(m[1])

def candidate_key(row,year):
    if is_draft_title(row.get("title","")) or is_local_scope("",row.get("agency","")):
        return None
    if is_local_central_rollout(row.get("title",""),row.get("doc_type",""),row.get("doc_number","")):
        return None
    key=sequence_key(row.get("doc_number",""),year)
    if not key:
        return None
    expected="Nghị định" if key[0]=="NĐ-CP" else "Thông tư"
    if row.get("doc_type") and row["doc_type"]!=expected:
        return None
    return key

def build_sequence_index(documents,year,today=None):
    """Use only dated original records, not imported/posted-only dates."""
    today=today or datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).date()
    groups={}
    for row in documents:
        key=candidate_key(row,year)
        if not key or not str(row.get("date_basis","")).startswith("issue_date"):
            continue
        if is_legal_news_article(row.get("source_url") or row.get("link","")) and not has_verified_original_attachment(row):
            continue
        parsed=parse_date(row.get("document_date") or row.get("verified_date"))
        if not parsed or parsed.date()>today or str(parsed.year)!=str(year):
            continue
        suffix,num=key
        dates=groups.setdefault(suffix,{}).setdefault(num,set())
        dates.add(parsed.date().isoformat())
    return {suffix:{n:next(iter(dates)) for n,dates in values.items() if len(dates)==1}
            for suffix,values in groups.items()}

def review_hint(row,index,year):
    key=candidate_key(row,year)
    if not key:
        return {"kind":"unclassified","priority":0}
    suffix,n=key
    dates=index.get(suffix,{})
    if not dates:
        return {"kind":"no_anchor","priority":0}
    frontier=max(dates)
    lower=max((v for v in dates if v<n),default=None)
    upper=min((v for v in dates if v>n),default=None)
    kind=("known" if n in dates else "frontier" if n>frontier else
          "near_gap" if frontier-n<=WINDOW else "older_sequence")
    # A lower number may be published late. No priority penalty, expiry
    # or date inference is permitted for old-looking or unknown numbers.
    result={"kind":kind,"priority":{"frontier":40,"near_gap":30}.get(kind,0),
            "series":suffix,"anchor_number":frontier,"anchor_issue_date":dates[frontier]}
    if lower is not None and n-lower<=WINDOW:
        result["lower_neighbor"]={"number":lower,"issue_date":dates[lower]}
    if upper is not None and upper-n<=WINDOW:
        result["upper_neighbor"]={"number":upper,"issue_date":dates[upper]}
    return result

def review_order(rows,index,year,limit,watchlist=()):
    """Reserve a quarter for ordinary/older records so they cannot starve."""
    limit=max(0,int(limit))
    if not limit:
        return []
    watched={sequence_key(n,year) for n in watchlist}
    def score(row):
        hint=review_hint(row,index,year)
        return max(int(row.get("verification_priority",0)),100 if candidate_key(row,year) in watched and candidate_key(row,year) is not None else hint["priority"])
    ranked=sorted(rows,key=lambda r:(-score(r),int(r.get("attempts",0)),str(r.get("first_seen",""))))
    ordinary=sorted(rows,key=lambda r:(int(r.get("attempts",0)),str(r.get("first_seen",""))))
    reserved=min(limit,max(1,limit//4)) if limit>1 else 0
    first=ranked[:limit-reserved]
    used={r.get("link") for r in first}
    return first+[r for r in ordinary if r.get("link") not in used][:reserved]
