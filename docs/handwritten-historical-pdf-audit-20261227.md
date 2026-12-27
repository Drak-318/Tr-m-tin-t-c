# 27 December 2026 — handwritten historical PDF audit

Three exact public Government catalogues returned HTTP 200 and linked the full signed PDF. Text extraction exposed only the signature overlay. Rendered the first page and visually verified the handwritten number/date, issuer and subject; OCR corroborated the surrounding masthead, subject and document-number suffix; visual digits match the catalogue date and number.

- 10/2026/TT-BNG: own issue date 2026-07-17; [catalogue](https://chinhphu.vn/?pageid=27160&docid=219003&classid=1); [PDF](https://datafiles.chinhphu.vn/cpp/files/vbpq/2026/7/10-bng.signed.pdf); 2498729 bytes, 25 pages, SHA-256 `407ef85f753d404e8a4f841911dd2196f393553e71acfa38f46910e26183c427`.
- 42/2026/TT-NHNN: own issue date 2026-08-26; [catalogue](https://vanban.chinhphu.vn/?pageid=27160&docid=219296&classid=1); [PDF](https://datafiles.chinhphu.vn/cpp/files/vbpq/2026/8/42-nhnn.signed.pdf); 2689921 bytes, 5 pages, SHA-256 `53c61e2f0a18ff92236eecac528e92006130a45954622190bbab9344a351cb6f`.
- 43/2026/TT-NHNN: own issue date 2026-08-27; [catalogue](https://vanban.chinhphu.vn/?pageid=27160&docid=219319); [PDF](https://datafiles.chinhphu.vn/cpp/files/vbpq/2026/8/43-nhnn.signed.pdf); 475714 bytes, 3 pages, SHA-256 `2ce8819066caaa5d6f56f4e8b958ea7fe6f43818027b84cd85f8c3ff0d0ccf79`.

All three dates are more than 60 days before the current Vietnam calendar date. Reuse the existing historical triage-only audit gate. This is not a Sheets delivery or deletion, and does not weaken OCR identity checks for any other file. Preserve every prior registry entry, queue record, and source.
