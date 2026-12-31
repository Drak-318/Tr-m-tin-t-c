"""Read-only probe of registered and historical source cohorts; never writes Sheets or durable memory."""
import json
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from scanner.config import load_source_config, config_for_source
from scanner.collectors import scan_source
from scanner.admin_routing import source_route
from scanner.normalizer import extract_doc_info, is_personal_or_one_off_document

def main():
    import csv
    import os
    from urllib.parse import urlsplit
    if os.getenv("GITHUB_EVENT_NAME")=="push":
        hosts = set(["myquy.tayninh.gov.vn","quyhop.nghean.gov.vn","hcc.danang.gov.vn","quynhtam.nghean.gov.vn","snv.dienbien.gov.vn","congkhaivanban.angiang.gov.vn","ththanhxuantrung.hanoi.edu.vn","tochuc.hungyen.dcs.vn","tuyengiao.hungyen.dcs.vn","quanthanh.nghean.gov.vn","thcsnguyenhuetanphu.hcm.edu.vn","sonla.gdt.gov.vn"])
        with open("danh_sach_nguon.csv",encoding="utf-8-sig") as f:
            rows = [r for r in csv.DictReader(f) if r["enabled"]=="true"
                    and urlsplit(r["url"]).hostname in hosts]
    else:
        rows=[]
    seen = {r["url"] for r in rows}
    rows.extend(r for r in json.loads(Path("data/new_sources_20261210.json").read_text()) if r["url"] not in seen)
    cfg=load_source_config()
    def probe(row):
        config=config_for_source(row,cfg)
        config.update(max_pages=1,max_items=25,timeout_connect=5,timeout_read=8,
            source_validation_only=True,quality_recovery=False,fallback_feed_urls=[],
            browser_fallback_auto=False,browser_fallback=False,detail_metadata_enrichment=False,deep_document_discovery=False,
            collect_linked_references=False,optional_work_budget_seconds=5,follow_pagination=False)
        if row["url"]=="https://hcc.danang.gov.vn/":
            config.update(timeout_connect=12,timeout_read=18)
        try:
            result=scan_source(row,config)
            items=result.get("items",[])
            count=len(items)
            recognized=sum(bool(x.get("doc_type") or extract_doc_info(x.get("title",""))[0]) and not is_personal_or_one_off_document(x.get("title",""),x.get("doc_type",""),x.get("doc_number","")) for x in items)
            error=str(result.get("error") or result.get("status") or "")
            code=result.get("http_status")
            if code in (401,403,429) or "access_restricted" in error.casefold() or any(x in error.casefold() for x in ("403","captcha","401","429","forbidden")):
                recommendation="Manual review - access restricted"
            elif recognized: recommendation="GitHub HTTP"
            elif not code or code>=500: recommendation="Retry HTTP or diagnostic"
            else: recommendation="Chromium public rendering diagnostic"
            report={"name":row["name"],"url":row["url"],"owner":source_route(row),"items":count,"recognized":recognized,"structured":sum(bool(x.get("structured_number_evidence")) for x in items),"http_status":code,"status":error,"recommended":recommendation}
        except Exception as exc:
            report={"name":row["name"],"url":row["url"],"owner":source_route(row),"items":0,"status":type(exc).__name__,"recommended":"Retry/diagnostic"}
        print(json.dumps(report,ensure_ascii=False),flush=True)
        return report
    with ThreadPoolExecutor(max_workers=5) as pool:
        report=list(pool.map(probe,rows))
    Path("new_source_probe.json").write_text(json.dumps(report,ensure_ascii=False,indent=2))
if __name__=="__main__":main()
