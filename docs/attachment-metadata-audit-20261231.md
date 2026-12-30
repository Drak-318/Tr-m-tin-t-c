# Public attachment and live Sheet comparison, 31 Dec 2026, 00:00 ICT

Read-only audit of the actual PDF bytes, first page rendered with Poppler,
and exact URL/number from the live results tab. The three Lâm Đồng originals
contain printed number/date overlays that PyMuPDF's sorted text fragmented.
No production writes, deletions, receipt claims or deployment were performed.

| File | First-page result | Live row issue |
|---|---|---|
| QĐ 27814/QĐ-SNV | 13/12/2026, Sở Nội vụ tỉnh Lâm Đồng, bổ sung dự toán kinh phí thực hiện chế độ ưu đãi người có công | Parent UBND shown as issuer, generic title |
| QĐ 2583/QĐ-SNNMT | 23/11/2026, Sở NNMT tỉnh Lâm Đồng, thành lập hội đồng thẩm định for a specific hospital project | Own decision exists (separate original URL) |
| BNX attachment referencing QĐ 2583 | Bản nhận xét by a council member, cites QĐ 2583; not a separate signed decision | Existing generic duplicate attribution |
| BC 1560/BC-SNNMT | 30/12/2026, Sở NNMT tỉnh Lâm Đồng, thẩm định hồ sơ giấy phép môi trường for same project | Issuer blank, distinct own report |
| QĐ 4031/QĐ-BYT | 25/12/2026, Bộ Y tế, tài liệu chẩn đoán điều trị đái tháo đường típ 2. Rendering actual PDF with Poppler shows the number and date clearly; SHA unchanged from prior reviewed proof | Existing PDF row has OCR-contaminated number 4031/QĐ-BYT11 and title with watermark. Trace shows correct discovery suppressed by exact URL. No new delivery required; metadata repair and readback needed. |

The exact URLs, byte hashes, old fingerprints and canonical values are in
scanner/lamdong_attachment_audit.py. Old incorrect records are preserved and
replay is held only for exact URL + old number + fingerprint. Distinct files
with the same reference are not merged; changed bytes must be validated normally.
4031 remains an unresolved exact-number coverage gap until guarded correction
and actual Sheet/hidden-memory reconciliation (receiver deployment not verified).

## Guarded same-URL repair for KCB 4031

The authored receiver now has a separate exact KCB capability and immutable
audit allowlist, not a general spreadsheet editing endpoint. The existing
manual audited identity workflow offers target `kcb4031` (preview by default,
An Giang remains default). Its common concurrency group prevents overlapping
production writers. An explicit apply is needed, the live receiver must
advertise the capability, the exact public PDF SHA and first page must match,
and the preview digest binds both fresh full-table rows. The receiver journals
both pre-images before any mutation, verifies both after-images, and the Python
client only rekeys its locally persisted state after that readback. No new
visible row or URL, no archive, no deletion. A timed-out or partly applied
repair is not blindly retried; inspect the journal and both tables. If Sheets
was corrected but GitHub state was not published, a fresh count-zero readback
can recover the state. Quiet hours prevent apply; there is no new scheduler.
The legacy 15.17 live receiver remains a blocker, not evidence of deployment.
