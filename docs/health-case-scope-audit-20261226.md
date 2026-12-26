# Health case-scope audit (26 December 2026)

Read-only audit of the actual main Sheet (6,604 data rows) found seven
headings in the observed clinical practice verification or clinic technical
approval families. Five explicitly name an individual (SYT-NVY), one exact
QĐ-SYT approval identifies a single private clinic and its company, one
verification heading (11009/SYT-NVY) is opaque. The filter now rejects the
six explicit cases on future ingestion, with a matching own-number family,
type, leading action, and recipient; the opaque heading is not automatically
classified as a case. General technical catalogues, public health policies,
and clinical practice procedures are not suppressed by these new rules.
Tests use synthetic names. No historical Sheet row is edited/deleted, no
identity key or existing receiver changed, no claim of a newly observed
live rejection until a subsequent scan provides evidence.
