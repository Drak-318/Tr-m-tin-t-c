"""Optional Chromium fallback for public pages requiring JavaScript.

This module never bypasses CAPTCHA, authentication, paywalls, or access controls.
It is invoked after retryable HTTP failures or when an HTTP 200 page is detected
as a likely JavaScript shell; explicit access denials and rate limits are excluded.
"""
from __future__ import annotations

from threading import BoundedSemaphore
from urllib.parse import urlsplit

# Shared runner-wide cap: at most three concurrent Chromium sessions.
_BROWSER_SLOTS = BoundedSemaphore(3)


def public_links(payload, origin):
    """Only public same-host files. Never execute instructions from JSON."""
    from html import escape
    from urllib.parse import urljoin
    import re
    stack = [payload]
    found = {}
    for _ in range(1200):
        if not stack or len(found) >= 40:
            break
        row = stack.pop()
        if isinstance(row, list):
            stack.extend(reversed(row[:100]))
        elif isinstance(row, dict):
            fields = {str(k).lower(): v for k,v in row.items() if isinstance(v,str)}
            stack.extend(v for v in row.values() if isinstance(v,(list,dict)))
            title = next((fields[k] for k in ("trichyeu","tieu_de","tieude","title","name","filename") if fields.get(k)), "")
            for raw in fields.values():
                if not re.search(r"\.(pdf|docx?)(?:\?|$)", raw, re.I) or len(raw)>1024 or "\\" in raw:
                    continue
                url = urljoin(origin,raw)
                u = urlsplit(url)
                if (u.scheme,u.netloc) != (urlsplit(origin).scheme,urlsplit(origin).netloc) or u.query or u.fragment:
                    continue
                found[url] = title[:400] or u.path.split("/")[-1]
    return "".join(f'<p><a href="{escape(k)}">{escape(v)}</a></p>' for k,v in found.items())


def fetch_rendered_html(url: str, config: dict | None = None) -> tuple[str, str]:
    settings = dict(config or {})
    parsed = urlsplit(str(url or ""))
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError("URL không hợp lệ cho Chromium")
    timeout_ms = max(5000, min(int(settings.get("browser_timeout_ms", 20000)), 45000))
    wait_until = str(settings.get("browser_wait_until", "domcontentloaded"))
    if wait_until not in {"domcontentloaded", "load", "networkidle"}:
        wait_until = "domcontentloaded"

    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise RuntimeError("Playwright chưa được cài đặt") from exc

    with _BROWSER_SLOTS:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True, args=["--no-sandbox"])
            try:
                page = browser.new_page(
                    user_agent=("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                                "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"),
                    locale="vi-VN",
                )
                responses = []
                def capture(res):
                    if (len(responses)<6 and res.status==200 and res.request.resource_type in ("xhr","fetch")
                            and urlsplit(res.url).netloc==parsed.netloc
                            and "application/json" in res.headers.get("content-type","").lower()):
                        size=res.headers.get("content-length","")
                        if size.isdigit() and 0<int(size)<=524288 and not res.headers.get("content-encoding"):
                            responses.append(res)
                if settings.get("network_documents"):
                    page.on("response",capture)
                response = page.goto(str(url), wait_until=wait_until, timeout=timeout_ms)
                status = response.status if response else 0
                if status in {401, 403, 407, 429, 503}:
                    raise RuntimeError(f"Website từ chối truy cập qua Chromium (HTTP {status})")
                if status >= 400:
                    raise RuntimeError(f"Chromium nhận HTTP {status}")
                # Wait for a configured document selector when available, bounded by the navigation timeout.
                selector = str(settings.get("browser_ready_selector") or settings.get("item_selector") or "").strip()
                ready_text=str(settings.get("browser_ready_text") or "").strip()
                if ready_text:
                    from playwright.sync_api import TimeoutError as PlaywrightTimeout
                    try:
                        page.get_by_text(ready_text,exact=False).first.wait_for(state="visible",timeout=min(timeout_ms,10000))
                    except PlaywrightTimeout:
                        pass
                elif selector and not settings.get("browser_year_label"):
                    from playwright.sync_api import TimeoutError as PlaywrightTimeout
                    try:
                        page.locator(selector).first.wait_for(state="attached", timeout=min(timeout_ms, 6000))
                    except PlaywrightTimeout:
                        pass  # Preserve rendered HTML for diagnostics and parser handling.
                else:
                    page.wait_for_timeout(max(0,min(int(settings.get("browser_settle_ms", 1200)), 4000)))
                year_text=str(settings.get("browser_year_label") or "").strip()
                if year_text:
                    # Choose the public year navigation, not a guessed URL.
                    year_links=[]
                    for frame in page.frames:
                        if urlsplit(frame.url).hostname != parsed.hostname: continue
                        links=frame.get_by_role("link",name=year_text,exact=True)
                        for i in range(min(links.count(),10)):
                            if links.nth(i).is_visible(): year_links.append(links.nth(i))
                    if len(year_links)!=1:
                        raise RuntimeError("Không xác định được duy nhất liên kết năm "+year_text)
                    year_links[0].click(timeout=timeout_ms)
                    page.wait_for_timeout(min(int(settings.get("browser_settle_ms",1200)),4000))
                html = page.content()
                final_url = page.url
                if year_text:
                    # Domino uses frames/iframes. Pick the actual document table,
                    # preserving that frame's base URL for relative downloads.
                    from .dien_bien import parse_dien_bien_table
                    candidates=[]
                    for frame in page.frames:
                        if urlsplit(frame.url).hostname != parsed.hostname: continue
                        rendered=frame.content()
                        rows,_=parse_dien_bien_table(rendered,frame.url,settings)
                        candidates.append((len(rows),rendered,frame.url))
                    if candidates:
                        _,html,final_url=max(candidates,key=lambda row:row[0])
                final_host = urlsplit(final_url).hostname
                if final_host != parsed.hostname and not settings.get("allow_browser_cross_host", False):
                    raise RuntimeError("Trang chuyển sang tên miền khác; dừng để tránh lấy nhầm nguồn")
                for res in responses:
                    try:
                        html += public_links(res.json(),res.url)
                    except Exception as exc:
                        print("[NETWORK-DOCUMENTS] "+type(exc).__name__)
                return html, final_url
            finally:
                browser.close()
