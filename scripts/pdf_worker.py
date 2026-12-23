"""Verify an isolated snapshot. Only the serialized publisher touches shared state."""
import json, sys, time
from pathlib import Path
from scanner.pdf_completion import load_queue, save_queue, process_queue

def merge(queue, changes):
    accepted=0
    stamps={"updated_at","last_discovered_at"}
    def evidence(record):
        return {k:v for k,v in record.items() if k not in stamps}
    for ref, (before, after) in changes.items():
        current=queue["items"].get(ref)
        if not current or before.get("status")!="pending" or after.get("status") not in ("ready","pending"):
            continue
        if evidence(current)!=evidence(before):
            continue
        merged=dict(after)
        for key in stamps:
            if current.get(key) and current[key]>(merged.get(key) or ""):
                merged[key]=current[key]
        queue["items"][ref]=merged
        accepted+=1
    return accepted

def bounded_lookup(row,timeout=45):
    import subprocess
    result=subprocess.run([sys.executable,"-m","scripts.pdf_worker","one"],
        input=json.dumps(row),capture_output=True,text=True,timeout=timeout,check=True)
    updated,proof=json.loads(result.stdout)
    if updated.get("doc_number")!=row.get("doc_number"):
        raise ValueError("reference changed")
    row.update(updated)
    return proof

def main():
    if sys.argv[1]=="one":
        from contextlib import redirect_stdout
        from scanner.pdf_completion import find_pdf
        row=json.load(sys.stdin)
        with redirect_stdout(sys.stderr):
            proof=find_pdf(row)
        json.dump([row,proof],sys.stdout)
        return
    path=Path("changes.json")
    queue=load_queue()
    if sys.argv[1]=="verify":
        from copy import deepcopy
        before=deepcopy(queue["items"])
        queue["subjects"]={}
        stats=process_queue(queue,{},limit=12,delivery_limit=0,deadline=time.monotonic()+150,lane="backlog",verify_only=True,lookup=bounded_lookup)
        changes={k:[before[k],v] for k,v in queue["items"].items() if k in before and v!=before[k] and before[k].get("status")=="pending" and v.get("status") in ("pending","ready")}
        path.write_text(json.dumps(changes))
        print("checked",stats["checked"],"changes",len(changes),"timeouts",sum(v.get("last_error")=="TimeoutExpired" for _,v in changes.values()),"ready",sum(v.get("status")=="ready" for _,v in changes.values()))
    else:
        changes=json.loads(path.read_text())
        count=merge(queue,changes)
        if count: save_queue(queue)
        print("accepted",count,"stale",len(changes)-count)

if __name__=="__main__": main()
