# PDF access restriction audit — 31 December 2026

Fresh PDF queue references 69 and 70/2026/TT-BYT are already represented by
exact LuatVietnam-page receipts on Sheets, but original PDF replacements
are not verified. Public detail requests to those two exact pages returned
HTTP 403. The public Ministry of Health and Drug Administration catalogue
requests returned HTTP 503; the public national legal portal list returned
HTTP 403. No alternate protected endpoint, entitlement or CAPTCHA bypass
was attempted. Public search did not establish an official original for
these two circulars.

For 65/2026/TT-NHNN the exact public SBV article returned HTTP 200 and visibly
linked its own-number attachment:

https://sbv.gov.vn/documents/20117/0/TT_65_3d02.pdf/feaf50ad-6634-6ab1-5461-99036ab7dd61?t=1798679657261

The download returned HTTP 403. Title and attachment label both say
65/2026/TT-NHNN, but the displayed article date is 30 December and the
URL includes a possible 29 December date. Neither is accepted as proof of
the issue date. No live PDF, hash, header or receipt claimed.

Root cause: the generic attached-file review discarded the actual 403/429
when the source was not an exact Government catalogue. News/unknown-date
fallback could also discard the restriction. A denial discovered after
external search did not always stop the next candidate.

Fix: propagate access restrictions (401/403/407/429/451, explicit access
restriction) through page fetch, public detail, file verification and
header read; end that candidate batch; keep separately proven catalogue
metadata when permitted but never claim denied original-file evidence.
Record the error as source error, retain the pending queue, enforce the
existing conservative 2h/6h/24h cooldown, including when a raw-source
error was absent. Regression tests reconstruct the actual visible SBV
article attachment route and HTTP denial, not a guessed download path.
No production data or credentials changed. Access restrictions remain
restrictions, not a request to bypass them.
