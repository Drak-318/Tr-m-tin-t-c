# Receiver 15.18: deployment readiness and acceptance

The existing live Web App URL must remain unchanged. A passing GitHub CI or
the baseline `delivery_audit` probe is **not** evidence that newer Apps Script
source is deployed. The current source advertises `pdf_identity_repair`,
`party_menu_alias`, `central_issuer_repair`, `central_issuer_repair_batches` and `local_identity_repair`; the read-only Delivery receiver health workflow reports
these separately from the baseline delivery protocol. A pending upgrade is
not an outage of the old receiver.

## Before changing the existing project

- Use an authorized clasp account and the existing Apps Script project and
  deployment, not a new project. Check identity, deployment version, project
  permissions and the existing deployment ID without publishing credentials.
- Keep a private backup of the complete authorized clone, manifest, all
  scripts and deployment information. Run
  `python -m scripts.apps_script_preflight /path/to/authorized/clone`
  to compare receiver and monitor roles. Preserve other project files,
  manifest, triggers, script properties and deployment access.
- Review the exact changes against the remote clone; do not use an
  indiscriminate force push. Verify tests, ensure no scan/publisher is active,
  and keep the existing deployed version available for rollback.
- If authentication or project identity is not verified, stop at preflight.
  Do not copy secrets into Git or attempt to deploy through the Sheets API.

## After authorized deployment

1. Run the existing Delivery receiver health workflow: baseline authenticated
   empty readback must succeed, version must be at least 15.18, and all five
   new capability flags must be present. Capability flags alone are not
   acceptance.
2. Read actual existing Sheets rows for known Party URL variants; check
   exact/alias-visible readback while preserving raw URLs and historic rows.
   No retroactive row removal based on fingerprint or title.
3. Run `python -m scripts.pdf_identity_repair` without `--apply` for
   the audited manifest. Verify exact main/memory URLs, fingerprints,
   old numbers, backup and preview count; a stale or conflicting snapshot
   must stop. A preview is not a repair or a PDF delivery receipt.
4. Only after the guarded repair is executed under the existing authorization
   with a current preview, read back the exact affected rows and journal.
   Require separate confirmed PDF delivery receipts. If deployment health
   fails, revert the existing deployment to its retained version before
   resuming normal writers.

5. The audited central issuer manifests contain 26 exact rows in three bounded
   batches (12 original, 4 additional ministry, 10 additional VPQH), confirmed
   against actual official metadata/PDF evidence, results, hidden memory and
   GitHub runtime state. Run the manual-only Audited Central Issuer Repair
   workflow in preview mode for each batch separately. The additional batches
   require the separate batch capability. Three exact VPQH rows have a historical
   source-posted date basis equal to the verified own date; that field remains
   unchanged by this issuer-only repair. It fails closed if the
   new capability is unavailable or any exact row has changed. With authorization
   and a fresh preview, apply mode journals both preimages and updates only the
   existing C agency cell. Readback verifies the complete row and unchanged
   hidden memory before the existing central memory key/receipt is reconciled
   through the serialized writer CAS. An interrupted apply needs actual readback
   and a fresh idempotent preview; never blindly retry the mutation. No new PDF
   receipt or data deletion results from this metadata correction.

6. Run the manual-only Audited Local Identity Repair workflow separately
   for the one independently verified An Giang 74/2026/NQ-HĐND existing
   row. Its own capability, exact state and public PDF SHA-256 revalidation
   are required before preview. Confirm the unique result and original
   memory alias, journal, fresh digest, corrected existing row C:G and
   both old/source and PDF aliases; keep other provinces' same numbers.
   Full readback precedes serialized state identity migration. See
   docs/angiang-local-identity-repair-20261228.md.

No deployment or data mutation is performed by this document or the health
workflow. No additional schedule or external API is required.
