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
