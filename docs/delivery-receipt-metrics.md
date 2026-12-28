# Delivery receipt accounting

On 28 December 2026 a scanner run (52196717650) reported seven fresh candidates, then a retained package after an unsuccessful response; the subsequent receiver reply reported zero inserted and seven skipped. The actual visible table contained seven new rows with the 08:17:10 Vietnam timestamp. A skipped retry alone cannot prove that the first request inserted a row. Do not infer new insert counts from the candidate count, an archive receipt, or even exact visible readback.

The scanner continues to publish `new_to_sheets` / `saved` as the explicit receiver insert count. After durable package acknowledgement it now also reports, in `[DELIVERY-RECEIPT-METRICS]`, scan history, pipeline ledger and the operations-summary request:

- `acknowledged_docs`: document inputs covered by accepted replies and existing receipt gate (not unique visible rows).
- `visible_docs`: exact normalized-link readback receipt count.
- `alias_visible_docs`: receiver readback via an equivalent link or identity; not an additional row.
- `archived_docs`: archive receipts; NOT visible new rows, no resurrection.
- `unaudited_docs`: accepted reply count where the deployed receiver lacks readback support.
- `visible_without_added_min`: sum of per-batch lower bounds max(0, exact-visible count minus explicit added count). This quantifies exact visible records unaccounted for by reported inserts, but does not prove whether they were inserted by a lost response, a previous scan, or another approved scanner.

These counts are acknowledged inputs during the scan, not unique rows across scans. Separate urgent/standalone delivery reports retain their own counters; no summation across independent runs. A missing/malformed readback still retains the package, a failed or incomplete send cannot inflate acknowledged metrics, and no extra receiver query is introduced. The dashboard source adds receipt fields at the end; the old deployed receiver ignores them until the authorized Apps Script update. Logs and scan history provide evidence in the meantime. Existing result rows, delivery keys, archives and historical metrics are not rewritten.

A failed save response and a failed readback now have distinct sanitized `[DELIVERY-RECEIPT-FAILURE]` phase and elapsed-time diagnostics. This does not assume either failure prevented insertion. No payload, error body, URL or token is printed in the new diagnostic.
