"""Read-only source diagnostics, shared by manual workflows. No export to Sheets."""
import argparse

def bac_ninh():
    from concurrent.futures import ThreadPoolExecutor
    from scanner.source_registry import load_sources_from_csv
    from scanner.config import load_source_config,config_for_source
    from scanner.collectors import scan_source
    config=load_source_config()
    sources=[s for s in load_sources_from_csv() if "bacninh.gov.vn" in s["url"]]
    def check(source):
        cfg=config_for_source(source,config)
        cfg.update({"max_pages":1,"max_items":20,"timeout_connect":5,"timeout_read":8,
                    "browser_fallback":True,"browser_timeout_ms":12000,"optional_work_budget_seconds":25,"source_validation_only":True})
        result=scan_source(source,cfg)
        print("BN_PROBE",source["url"],"status",result.get("status"),"items",len(result.get("items",[])),"fallback",result.get("fallback_used"),"primary",result.get("primary_access_ok"),"browser",result.get("browser_status"),"leads",len(result.get("document_leads",[])),flush=True)
    with ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(check,sources))

def lam_dong():
    from scanner.config import load_source_config,config_for_source
    from scanner.collectors import scan_source
    from scanner.source_registry import load_sources_from_csv
    config=load_source_config()
    targets={"https://syt.lamdong.gov.vn/van-ban-quan-ly",
             "https://syt.lamdong.gov.vn/van-ban-chi-dao-dieu-hanh",
             "https://syt.lamdong.gov.vn/che-do-chinh-sach",
             "https://cchc.lamdong.gov.vn/links/DocFile.aspx?cat=0&cq=23&den=&keyworddoc=&loai=0&tu="}
    for source in load_sources_from_csv():
        if source["url"] not in targets:continue
        cfg=config_for_source(source,config)
        cfg.update({"max_pages":2,"max_items":40,"max_detail_enrichment":8,
                    "deep_max_articles":4,"optional_work_budget_seconds":35,"source_validation_only":True})
        result=scan_source(source,cfg)
        print("LD_PROBE",source["url"],"primary",result.get("primary_access_ok"),
              "items",len(result.get("items",[])),"leads",len(result.get("document_leads",[])),
              "browser",result.get("browser_status"),"listing",result.get("listing_metrics"),
              "error",str(result.get("error",""))[:180],flush=True)


def hue():
    from scanner.config import load_source_config,config_for_source
    from scanner.collectors import scan_source
    urls=["https://hdnd.hue.gov.vn/","https://hdnd.hue.gov.vn/Van-ban/Nghi-quyet/Nghi-quyet-H%C4%90ND/tid/Kho%CC%81a-IX-2026-2031-Ky-hop-lan-thu-nhat-ngay-3132026/cid/928"]
    for url in urls:
        source={"url":url,"name":"HĐND TP Huế","group":"Địa phương"}
        cfg=config_for_source(source,load_source_config())
        cfg.update({"max_pages":1,"max_items":30,"max_detail_enrichment":4,"optional_work_budget_seconds":25,"source_validation_only":True})
        result=scan_source(source,cfg)
        print("HUE_PROBE",url,"status",result.get("status"),"items",len(result.get("items",[])),"discovered",len(result.get("discovered_candidates",[])),"browser",result.get("browser_status"),"error",str(result.get("error",""))[:160])

def ninh_binh():
    import json
    from bs4 import BeautifulSoup
    from scanner.collectors import make_session, fetch_response, SourceFetchError, linked_document_references, parse_html_items
    from scanner.attachments import attachment_candidates
    url = "https://ninhbinh.gov.vn/thong-tin-chi-dao-dieu-hanh/trien-khai-quy-dinh-ve-xu-phat-vi-pham-hanh-chinh-trong-linh-vuc-bao-ve-moi-truong-401245"
    session=make_session()
    try:
        response=fetch_response(session,url,{"timeout_connect":6,"timeout_read":12})
        print("ARTICLE_HTTP",response.status_code)
        soup=BeautifulSoup(response.text,"html.parser")
        print("ARTICLE_TITLE",soup.title.get_text(" ",strip=True)[:250] if soup.title else "")
        domains=["ninhbinh.gov.vn","chinhphu.vn","cdnchinhphu.vn","vbpl.vn"]
        print("EXISTING_ATTACHMENT_PARSER",json.dumps(attachment_candidates(soup,response.url,domains),ensure_ascii=False))
        from scanner.deep_document_discovery import discover_candidates, inspect_article, PUBLIC_STORAGE
        import time
        deep_candidates=discover_candidates(soup,response.url,domains+list(PUBLIC_STORAGE))
        print("DEEP_CANDIDATES",json.dumps(deep_candidates,ensure_ascii=False))
        expected={"13701/BNNMT-MT","7449/VPUBND-VP3"}
        assert expected.issubset({c["number"] for c in deep_candidates}), "Expected two independent attachments not found"
        deadline=time.monotonic()+60
        deep_rows,deep_review,deep_count=inspect_article(session,soup,response.url,{"deep_attachment_domains":domains,"timeout_connect":6,"timeout_read":12},lambda:time.monotonic()>=deadline)
        print("DEEP_VERIFIED",json.dumps([{"number":x["doc_number"],"date":x["issue_date"],"agency":x.get("agency"),"url":x["link"]} for x in deep_rows],ensure_ascii=False))
        print("DEEP_PENDING",json.dumps(deep_review,ensure_ascii=False))
        print("DEEP_RESULT",deep_count,len(deep_rows),len(deep_review))
        print("EXISTING_LINKED_REFERENCES",json.dumps(linked_document_references(soup,response.url,domains),ensure_ascii=False))
        from scanner.normalizer import extract_doc_info
        items,_=parse_html_items(response.text,response.url,{})
        print("EXISTING_NUMBERED_LINKS",json.dumps([{"title":x["title"],"link":x["link"]} for x in items if extract_doc_info(x["title"])[1]][:15],ensure_ascii=False))
        from urllib.parse import urljoin,urlsplit
        for node in soup.find_all(["a","iframe","embed","object","button"]):
            for key in ["href","src","data","data-download-url","data-file-url","data-href","data-url","data-src"]:
                raw=node.get(key)
                if not raw or not any(s in str(raw).lower() for s in (".pdf",".docx",".doc","download","attachment")): continue
                link=urljoin(response.url,raw)
                p=urlsplit(link)
                if p.scheme not in {"http","https"} or p.username or p.password: continue
                if any(s in p.query.lower() for s in ("token=","signature=","key=","auth=","session=")): continue
                print("PUBLIC_FILE_MARKUP",node.name,key,link,node.get_text(" ",strip=True)[:180])
    except SourceFetchError as exc:
        print("ARTICLE_NOT_READ",exc.kind,exc.http_status)
        raise SystemExit("Live article access failed; discovery not verified") from exc
    finally:
        session.close()

def nhan_dan():
    import json,time
    from bs4 import BeautifulSoup
    from scanner.collectors import make_session,fetch_response
    from scanner.deep_document_discovery import discover_candidates,inspect_article
    url="https://nhandan.vn/cong-bo-nghi-quyet-cua-quoc-hoi-va-uy-ban-thuong-vu-quoc-hoi-khoa-xvi-post1007495.html"
    expected={"54/2026/QH16","63/2026/QH16","24/2026/UBTVQH16","25/2026/UBTVQH16"}
    with make_session() as session:
        response=fetch_response(session,url,{"timeout_connect":6,"timeout_read":12})
        soup=BeautifulSoup(response.text,"html.parser")
        candidates=discover_candidates(soup,response.url,["nhandan.vn"])
        print("NHANDAN_HTTP",response.status_code)
        print("NHANDAN_CANDIDATES",json.dumps(candidates,ensure_ascii=False))
        assert expected.issubset({c["number"] for c in candidates}),"Missing published document links"
        deadline=time.monotonic()+55
        rows,review,count=inspect_article(session,soup,response.url,{"deep_attachment_domains":["cdn.nhandan.vn"],"timeout_connect":6,"timeout_read":12},lambda:time.monotonic()>=deadline)
        print("NHANDAN_VERIFIED",json.dumps([{"number":r["doc_number"],"date":r["issue_date"],"agency":r.get("agency","")} for r in rows],ensure_ascii=False))
        print("NHANDAN_PENDING",json.dumps(review,ensure_ascii=False))
        print("NHANDAN_RESULT",count,len(rows),len(review))

def giao_duc():
    import json,time
    from bs4 import BeautifulSoup
    from scanner.collectors import make_session,fetch_response
    from scanner.deep_document_discovery import is_article,discover_candidates,inspect_article
    pages=[
      ("08/2026/TT-BGDĐT","https://giaoducthoidai.vn/quy-dinh-ve-danh-gia-dien-rong-cap-quoc-gia-chat-luong-giao-duc-pho-thong-post768950.html"),
      ("22/2026/TT-BGDĐT","https://giaoducthoidai.vn/ban-hanh-quy-dinh-tieu-chuan-chuyen-the-sgk-ban-in-sang-sgk-dien-tu-post773412.html"),
      ("Dự thảo bữa ăn học đường","https://giaoducthoidai.vn/chuan-hoa-quy-trinh-to-chuc-bua-an-hoc-duong-post797582.html")
    ]
    failures=[]
    with make_session() as session:
        for label,url in pages:
            try:
                cfg={"timeout_connect":5,"timeout_read":8,"deep_attachment_domains":["cdn.giaoducthoidai.vn"],"enable_header_ocr":True}
                response=fetch_response(session,url,cfg)
                soup=BeautifulSoup(response.text,"html.parser")
                candidates=discover_candidates(soup,response.url,["giaoducthoidai.vn"])
                print("GDTD_ARTICLE",json.dumps({"label":label,"http":response.status_code,"recognized_route":is_article(url),"candidates":candidates},ensure_ascii=False))
                if not is_article(url) or not candidates or (label.startswith(("08/","22/")) and label not in {x["number"] for x in candidates}) or (label.startswith("Dự thảo") and not any(x.get("draft_candidate") for x in candidates)):
                    failures.append(label)
                deadline=time.monotonic()+40
                rows,review,count=inspect_article(session,soup,response.url,cfg,lambda:time.monotonic()>=deadline)
                print("GDTD_RESULT",json.dumps({"label":label,"count":count,"verified":[{"number":r["doc_number"],"date":r["issue_date"]} for r in rows],"pending":review},ensure_ascii=False))
            except Exception as exc:
                print("GDTD_ERROR",label,type(exc).__name__,str(exc)[:160])
                failures.append(label)
    assert not failures, "Discovery regression failed: "+str(failures)

PROBES = {"bac_ninh": bac_ninh, "lam_dong": lam_dong, "hue": hue, "ninh_binh": ninh_binh, "nhan_dan": nhan_dan, "giao_duc": giao_duc}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', choices=PROBES)
    args = parser.parse_args()
    PROBES[args.source]()


if __name__ == '__main__':
    main()
