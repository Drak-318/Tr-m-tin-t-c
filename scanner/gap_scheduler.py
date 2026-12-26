"""Fair, bounded scheduling of central document-number lookups."""
from collections import defaultdict, deque

def select_gap_candidates(eligible, limit=18, per_series=6):
    """Take one candidate per issuing series per round.
    A large decree backlog must not starve health or other circulars.
    The existing per-series ordering (frontier before interior) is preserved.
    """
    queues=defaultdict(deque)
    for row in sorted(eligible):
        queues[row[3]].append(row)
    # Prefer recently close frontier items across series, not alphabetical
    # order of ministries. Explicitly observed missing references rank first.
    series=sorted(queues,key=lambda suffix:(queues[suffix][0][1],queues[suffix][0][2],suffix))
    selected=[]
    counts=defaultdict(int)
    # Operator-observed missing numbers are explicit evidence of a coverage
    # problem. Reserve capacity for them before speculative frontier lookups.
    for suffix in series:
        while queues[suffix] and queues[suffix][0][5]=="observed" and len(selected)<limit and counts[suffix]<per_series:
            _,_,distance,_,number,kind=queues[suffix].popleft()
            selected.append((distance,number,suffix,kind))
            counts[suffix]+=1
    series=[suffix for suffix in series if queues[suffix] and counts[suffix]<per_series]
    while series and len(selected)<limit:
        next_round=[]
        for suffix in series:
            if len(selected)>=limit: break
            row=queues[suffix].popleft()
            _,_,distance,_,number,kind=row
            selected.append((distance,number,suffix,kind))
            counts[suffix]+=1
            if queues[suffix] and counts[suffix]<per_series:
                next_round.append(suffix)
        series=next_round
    return selected

def gap_retry_due(previous,kind,distance,now):
    """A negative lookup is temporary; retry near-frontier or reported numbers sooner.

    Do not shorten errors/access failures or successful-match cooldowns.
    """
    from datetime import datetime,timedelta,timezone
    try:
        retry=datetime.fromisoformat(str(previous.get("retry_after","")).replace("Z","+00:00"))
        if retry.tzinfo is None: retry=retry.replace(tzinfo=timezone.utc)
    except (ValueError,TypeError):
        return True
    if retry<=now:
        return True
    if previous.get("status")!="no_result":
        return False
    if kind!="observed" and not (kind=="frontier" and distance<=2):
        return False
    try:
        checked=datetime.fromisoformat(str(previous.get("last_checked_at","")).replace("Z","+00:00"))
        if checked.tzinfo is None: checked=checked.replace(tzinfo=timezone.utc)
    except (ValueError,TypeError):
        return False
    return now-checked>=timedelta(minutes=15)


SECONDARY_DEFERRED="SECONDARY_SEARCH_DEFERRED"

class SecondarySearchGate:
    """Run-local circuit breaker for public-index transport failures.

    Never changes source access policy. Successful empty lookups reset the
    consecutive failure counter; a restricted/rate-limited provider or missing
    dependency stops further web-index attempts for this run. RSS and direct
    official leads continue using their own existing policies.
    """
    def __init__(self):
        self.consecutive_failures=0
        self.open=False
        self.calls=0
        self.errors=0
        self.deferred=0

    def search(self, search_fn, *args, allowed=True, **kwargs):
        if self.open or not allowed:
            self.deferred+=1
            return [],SECONDARY_DEFERRED
        self.calls+=1
        items,error=search_fn(*args,**kwargs)
        error=str(error or "")
        if error:
            self.errors+=1
        import re
        terminal=bool(re.search(r"DDGS_NOT_INSTALLED|rate.?limit|too many requests|(?:http|status)\s*[:=]?\s*(?:401|403|407|429)\b|\b(?:401|403|407|429)\s+(?:client error|forbidden|unauthorized|too many)",error,re.I))
        transport=bool(re.search(r"timeout|timed out|connection|network|dns|ssl|transport",error,re.I))
        if terminal:
            self.open=True
        elif transport:
            self.consecutive_failures+=1
            self.open=self.consecutive_failures>=2
        else:
            self.consecutive_failures=0
        return items,error

    def metrics(self):
        return {"calls":self.calls,"errors":self.errors,"deferred":self.deferred,"circuit_open":self.open}


def gap_search_outcome(matched, primary_error, secondary_error):
    """A failed/incomplete fallback is not a completed negative search."""
    if matched:
        return "found"
    if primary_error:
        return "error"
    if secondary_error==SECONDARY_DEFERRED:
        return "deferred"
    if secondary_error:
        return "error"
    return "no_result"
