# Received alias and historical coverage audit, 31 December 2026

Actual Google Sheets read: exactly one row (then row 572) matched 41/VBHN-BKHCN,
41/2026/VBHN-TT-BKHCN, or ministry detail URL among the first 1,200 rows.
It has the short number 41/VBHN-BKHCN, generic title, agency Bộ Khoa học và Công nghệ,
ministry detail https://mst.gov.vn/van-ban-phap-luat/35601.htm and exact fingerprint
73bff091624744199b101ddc828448880f88b29cc6d139f4b5b9e0ea89a1ce5f.
The persistent memory has the corresponding exact receipt under the legacy key.

The issued instrument is 41/2026/VBHN-TT-BKHCN, 24 December 2026, subject on
measurement in gold trading and quality of gold jewellery. The Government catalogue
https://vanban.chinhphu.vn/?pageid=27160&docid=220893 labels exactly that number,
issue date, agency and subject, and links the signed PDF below. Two official
publishers' public attachments were downloaded and independently read:

- https://datafiles.chinhphu.vn/cpp/files/vbpq/2026/12/41-vbhn-bkhcn.signed.pdf :
  2,253,331 bytes, 32 pages, SHA256 56d9bb1114395d18f28331bcffe812f16c5a82adb7bf510246bcff34b0d0dad1.
- https://mic.mediacdn.vn/document/2026/12/25/01-vbhn-tt22-2013-1798208815527326369704.pdf :
  linked by the ministry detail, 2,162,697 bytes, 32 pages,
  SHA256 70110ba3996fa77f6eef10b5d03837880bde3bedcd7c400729a572876137bb92.

Both first pages pass the existing strict header parser without OCR; both last pages
contain the ministry's formal certification, dated 24 December. The Government
upload stamp on 28 December is not the issue date. PyMuPDF sorted text matches 32/32
pages after whitespace normalization and removing only the Government upload
signature preamble on page 1. This is textual equality, not byte equality or
cryptographic signature validation. Do not conflate with underlying circular
22/2013/TT-BKHCN.

Coverage now annotates this stored exact legacy receipt as a scoped received alias
only if the current observation includes the correct Government docid and exact own
issue date, and the legacy row key, receipt tuple, issue date, fingerprint and title
remain unchanged. A conflicting date, URL or row prohibits the annotation. Report
the canonical number as accounted in memory, not an exact canonical receipt, and
explicitly flag metadata repair pending. No new Sheet row, receipt, mutation or
production repair. Existing dedup alias remains unchanged. Correcting the actual
short-number row needs guarded receiver repair; 15.17 is still live.

Two additional year-qualified old gap references are independently verified against
the official catalogue: 207/2026/NĐ-CP, 15 June 2026, Chính phủ, docid 218450; and
45/2013/QĐ-TTg, 25 July 2013, Thủ tướng Chính phủ, docid 168840. Both exact root
catalogue pages returned HTTP 200. This preserves raw gap records and classifies
only these exact historical references, not bare 336/QĐ-TTG or 1685/QĐ-TTG.
