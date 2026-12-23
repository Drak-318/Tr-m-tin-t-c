"""Verify an isolated snapshot. Only the serialized publisher touches shared state."""
import json, sys, time
from pathlib import Path
from scanner.pdf_completion import load_queue, save_queue, process_queue

def merge(queue, changes):
    accepted=0
    for ref, (before, after) in changes.items():
        if queue["items"].get(ref)==before and before.get("status")=="pending" and after.get("status") in ("ready","pending"):
            queue["items"][ref]=after
            accepted+=1
    return accepted

def main():
    path=Path("changes.json")
    queue=load_queue()
    if sys.argv[1]=="verify":
        from copy import deepcopy
        before=deepcopy(queue["items"])
        queue["subjects"]={}
        stats=process_queue(queue,{},limit=12,delivery_limit=0,deadline=time.monotonic()+150,lane="backlog",verify_only=True)
        changes={k:[before[k],v] for k,v in queue["items"].items() if k in before and v!=before[k] and before[k].get("status")=="pending" and v.get("status") in ("pending","ready")}
        path.write_text(json.dumps(changes))
        print("checked",stats["checked"],"changes",len(changes))
    else:
        changes=json.loads(path.read_text())
        count=merge(queue,changes)
        if count: save_queue(queue)
        print("accepted",count,"stale",len(changes)-count)

if __name__=="__main__": main()
