"""Read-only probe of the Dec 10 cohort; never writes Sheets or durable memory."""
import json
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from scanner.config import load_source_config, config_for_source
from scanner.collectors import scan_source
from scanner.admin_routing import source_route
from scanner.normalizer import extract_doc_info, is_personal_or_one_off_document

def main():
    rows=json.loads(Path("data/new_sources_20261210.json").read_text())
    cfg=load_source_config()
    def probe(row):
        config=config_for_source(row,cfg)
        config.update(max_pages=1,max_items=25,timeout_connect=5,timeout_read=8,
            browser_fallback=False,detail_metadata_enrichment=False,deep_document_discovery=False,
            collect_linked_references=False,optional_work_budget_seconds=5,follow_pagination=False)
        try:
            result=scan_source(row,config)
            items=result.get("items",[])
            count=len(items)
            recognized=sum(bool(x.get("doc_type") or extract_doc_info(x.get("title",""))[0]) and not is_personal_or_one_off_document(x.get("title",""),x.get("doc_type",""),x.get("doc_number","")) for x in items)
            error=str(result.get("error") or result.get("status") or "")
            code=result.get("http_status")
            if code in (401,403,429) or any(x in error.casefold() for x in ("403","captcha","401","429","forbidden")):
                recommendation="Manual review - access restricted"
            elif recognized: recommendation="GitHub HTTP"
            elif not code or code>=500: recommendation="Retry HTTP or diagnostic"
            else: recommendation="Chromium public rendering diagnostic"
            report={"name":row["name"],"url":row["url"],"owner":source_route(row),"items":count,"recognized":recognized,"http_status":code,"status":error,"recommended":recommendation}
        except Exception as exc:
            report={"name":row["name"],"url":row["url"],"owner":source_route(row),"items":0,"status":type(exc).__name__,"recommended":"Retry/diagnostic"}
        print(json.dumps(report,ensure_ascii=False),flush=True)
        return report
    with ThreadPoolExecutor(max_workers=5) as pool:
        report=list(pool.map(probe,rows))
    Path("new_source_probe.json").write_text(json.dumps(report,ensure_ascii=False,indent=2))
if __name__=="__main__":main()
