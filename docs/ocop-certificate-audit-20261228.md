# Quảng Ngãi attachment audit, 28 December 2026

Public source: https://snn.quangngai.gov.vn/chi-dao-dieu-hanh/van-ban-ubnd-tinh/cong-nhan-ket-qua-danh-gia-cap-giay-chung-nhan-san-pham-ocop-dat-3-sao-4-sao-dot-2-nam-2026-tren-dia-ban-tinh-quang-ngai.html

Actual HTTP 200, 55,104 bytes. Eleven published PDF links were independently downloaded and first-page text inspected. Ten are one-page product certificates; each has separate product/entity/address, OCOP grade, decision citation and expiry. **None** is the issued decision. Their SHA-256 values and literal URLs are recorded in `scanner/document_header.py`. All ten returned the wrong positive decision header with the previous parser. The actual 3-page, 964,920-byte decision is:

https://snn.quangngai.gov.vn/upload/2006768/20261228/QDUB_18_12_2026_cong_nhan_sp_OCOP_3_sao__4_sao_dot_2_nam_2026__7bdbf.pdf

SHA-256 `a82acc1f03d5c0702a4b8b44b44f54ebafba129a9d2f055ba408c2b19be15f13`. The first-page own number is 3026/QĐ-UBND; issuing authority is UBND tỉnh Quảng Ngãi, issue date 22 December 2026, not the filename date. The normal classifier retains its authority to decide local policy relevance. No inference from the filename or the publication timestamp.

The new positive non-instrument classifier requires ordered form labels, standalone OCOP grade, decision citation and certificate validity before accepting a reference certificate. Its own jurisdiction/date/number are never fabricated. Preserve these files as reference evidence, not delivery candidates. Bounded article replay across two batches using the actual captured HTML + 11 PDF contents yields 1 actual original, 10 non-instrument references, 11 file checks (no repeated checks while draining the deferred batch). Periodic completed-article revisits still inspect current files. Cached stale false rows are excluded only by the exact audited article, number and file URL; old content validators are refreshed on the exact SHA, and a new file at the URL is re-evaluated.

Four already delivered false rows at 09:29:37 have the same Sheet fingerprint `2c36f9cd8249f37c0af1717b36d4b0fe9d18f278f344c1ee48b5dbec0d71e9fb`. They remain visible until authorized exact row reconciliation; don't delete by fingerprint or number. Historical delivery replay will not resurrect these exact stale misattributions; all existing memory and rows remain intact. The actual parent decision is not blocked by this correction. No change to the Apps Script deployment.
