# Approved single-photo production switch

After source review/tests and plugin deployment, the operator may set `"real_documents_enabled": true` in the existing private `~/.hermes/document-butler/telegram-pilot/config.json`. Missing/false means synthetic-only. Keep existing enabled/group/sender/account settings; no token, Calendar, or other configuration changes. Deploy the matching PILOT_SKILL.md guidance. This source change does not activate runtime configuration.

The user has explicitly approved real production documents. Each submission still requires the exact authorized family group/sender and addressed archive caption. Only one JPEG/PNG, at most 20 MiB; no real albums or multiple pages. MIME/signature checks happen at intake; existing Pillow verifies and fully decodes before cloud clients/writes. Preserve received bytes unchanged. Never enroll real hashes into admitted.json. Known synthetic fixtures, including complete albums, remain TEST.

Production uses `state-photo-production`, keys `photo-v03-production:`, folder **Dobby Family Archive**, and spreadsheet **Dobby Document Registry**, created on first verified-path submission as needed. Existing TEST resources/defaults are unchanged. The isolated account client, receipt/admission/session checks, original-byte readback, full registry-row verification, and pending-write reconciliation remain mandatory.

A retry of the same file in the same admitted submission deduplicates; a new Telegram message is a new submission. Do not forge session variables or replay another turn's receipt.

Production finalizer stdout contains only `status` and a local private `result_path` on success. Its 0600 verified-result JSON includes the concise intended Telegram `reply`; read only what is needed for that reply, without dumping metadata/OCR into diagnostics. Failure output stays generic. No payments, Calendar, automatic processing, or unrelated cloud tools are authorized.

Offline verification: `.venv/bin/python -m unittest discover -s tests -q`. Generated test pixels are not user documents. No live document or cloud validation was performed by this source-only change.
