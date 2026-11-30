"""Policy for choosing a safe secondary retrieval method."""


def should_try_browser_fallback(config, error_kind, http_status=None):
    """Use Chromium for browser-recoverable failures, not generic network outages.

    Explicit per-source browser fallback remains authoritative. Automatic
    fallback is limited to TLS, timeout and parser failures. HTTP denials,
    rate limits and connection failures are not bypassed automatically.
    """
    settings = dict(config or {})
    if http_status in {401, 403, 404, 429}:
        return False
    if http_status is not None and http_status not in {408, 500, 502, 504}:
        return False
    if settings.get("browser_fallback", False):
        return True
    return bool(settings.get("browser_fallback_auto", True) and error_kind in {"SSL", "TIMEOUT", "PARSER"})
