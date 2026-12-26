# Bounded Gemini audit cost gate (26 December 2026)

The existing three-hourly read-only audit now honors the authoritative
pending queue's timezone-aware retry_after (including hidden-file review
candidates). A malformed or timezone-less cooldown fails closed. Missing
cooldown preserves existing eligibility. The cap is still three candidates;
the schedule, model, secrets, public HTTPS/host constraints, and no-redirect
rule are unchanged. Text extraction precedes bounded Vietnamese Tesseract
OCR of the first-page header; a readable or conflicting own header never
uses Gemini. OCR is optional and uses the existing strict parser. Endpoint
HTTP 5xx, request timeout, model/access/quota and transport failures stop the
remaining AI calls in that batch. Neither OCR nor Gemini suggestions in this
read-only audit create a Sheet receipt or change the queue. No new paid
service, schedule, API key, or deployment.

The workflow first runs a no-download, no-AI plan and skips optional OCR installation and the audit itself when there are no eligible candidates. Only aggregate candidate counts are printed in the plan.
