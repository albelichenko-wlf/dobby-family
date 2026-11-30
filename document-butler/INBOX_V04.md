# Family Inbox v0.4 — review-only implementation

**Status:** executable offline-first source in the review copy. Not installed, authorized, scheduled, migrated, committed, or merged. The working Butler, Gateway, Calendar integration and credentials are not changed. Live native-agent extraction, Google readbacks, and Telegram delivery remain separate acceptance steps.

## Architecture and safety

- `inbox_gmail.py` / `inbox_authorize.py`: separate exact Gmail read-only authorization (see `INBOX_AUTHORIZATION.md`). Drive/Sheets still use the existing isolated Butler authorization. Both expected identities come from private configuration; neither is inferred from a token.
- `inbox_intake.py`: a bounded durable queue in private files; receipts and progress hashes live in the **same** existing `state-photo-production/ledger.json` and lock. No second database.
- `inbox_parse.py`: stdlib MIME, PDF validation/text with existing pypdf, image validation with existing Pillow. No OCR engine or model dependency. Limits: 25 MiB raw email, 20 MiB per original, 100 MIME nodes, depth 8, 100 PDF pages, 20 originals per grouped document. Reject unsupported attachments, corrupt/encrypted PDFs, bad MIME and image decompression bombs. Rejection reasons are durable, not message-content logs.
- `archive_shared.py`: extracted existing resource and primary-row pending/readback operations, reused by unchanged synthetic photo behavior and the new intake. No copied archive engine.
- `inbox_archive.py`: existing production namespace/root/registry only; unique existing resources required. No silent root/registry creation. All uploads are exact-byte download-verified; primary 13-cell A:M rows and Sources provenance have exact readback.
- Upgraded Telegram receipt finalization selects shared content deduplication only when the future private pilot setting `inbox_v04_enabled: true` is explicitly approved. Synthetic mode ignores that flag. **Deploying only email without upgrading Telegram does not provide the future bidirectional behavior.** No runtime setting was changed.

## Admission and trust limits

An operator supplies exact private lower-case forwarder addresses and an explicit `start_after` UTC Unix timestamp. Poll query includes both the date boundary and allowlisted `from:` terms. Every fetched message is independently checked against its Gmail internal date and parsed outer From. Advertisements from an allowed sender are not sufficient: require structured `message/rfc822` or conservative inline `Forwarded message`/`Begin forwarded message` plus From and Subject header markers. Inline forms outside that narrow grammar require manual review, not guessed admission.

Reject multiple/malformed From headers and Sender mismatch. **This is not cryptographic sender authentication.** Display names do not grant admission. Gmail search is not authorization. Forwarded content and original-sender headers are untrusted provenance, never proof of business identity. Nested/multiple embedded senders are stored as a JSON list of asserted addresses rather than selecting one as the business identity. This version does not claim spoof resistance from unverified `Authentication-Results` headers. OAuth identifies the mailbox, not the true author of a forwarded document. Forwarder allowlisting and mailbox ownership are operational controls; stronger trusted authentication-chain validation is a future hardening gate if adversarial mail is in scope.

No URL fetching, email sends, labels, marking read, deletion, payments, sharing changes, instructions execution, or Calendar operations. HTML becomes meaningful text without loading images/URLs or script/style content. Small inline/signature images remain candidates with a review flag instead of silently dropping a real tiny receipt. The native agent may classify those as `logo_signature` with a durable reason.

## Preservation and extraction

The original raw `.eml` is preserved exactly in the private queue and uploaded with each archived document's provenance. All relevant PDF/JPEG/PNG originals are candidates, with deterministic IDs and sanitized filenames. Text body is separately preserved. Body-only messages become a text document. Multiple documents require explicit candidate groups; groups must account for every candidate once. Irrelevant candidates are durably skipped with an enumerated reason.

`prepare` writes private text evidence and instructions, and returns `awaiting_metadata`, **not extracted/verified**. pypdf text is evidence only, not arbitrary invoice extraction. Images require Hermes native vision. Scanned PDFs carry an explicit render-with-existing-Hermes-PDF-skill instruction; the agent chooses a candidate and renders it before supplying metadata. Fixture oracle metadata in the demo is intentionally injected; it does not demonstrate real AI extraction.

## Non-overwriting migration

The existing headerless 13-cell primary sheet remains unchanged. A separately authorized migration creates **`Sources_v04` in that same spreadsheet**, with header:

`SourceKey, Source, OriginID, Forwarder, OriginalSenderUnverified, Hashes, EML, Body, PossibleMatches, Version, DocumentKey, Provenance`

Rows are append-only RAW values. `Source=Email` or `Telegram`; version `0.4`. No existing row is expanded or rewritten. `inbox.py migrate-plan` is fully offline and cannot migrate. The adapter's `migrate_sources(..., authorized=True)` is an operator-only seam to use under the existing state lock **after** unique resource/account adoption and separate explicit approval. A valid existing tab is a no-op; wrong headers or an uncertain empty tab stop for reconciliation. Do not call the seam in this review.

## Duplicates and retries

Drive `sha256` metadata locates candidates, including old Telegram photos. Downloaded bytes, original-file links in the complete existing row, and folder parents verify them. Exact document identity compares the **whole multiset of content hashes** (not one shared attachment), excluding `.eml`/provenance body resources not listed as primary originals. An exact match links the existing document and appends source provenance; no duplicate primary row or primary file. Ambiguous historical duplicates stop for review. Old rows are never rewritten. Partial overlap is a new document.

Issuer/reference normalization plus Decimal amount and currency detects conservative potential invoice duplicates. These are review flags only and never merge records. Missing metadata yields no speculative match. This does not promise broad OCR-tolerant fuzzy matching.

Every write is marked pending before the API call. If a timed-out write is found on readback, retry reconciles it. If absent or ambiguous, it blocks rather than blindly repeating. This includes `.eml`, primary rows and provenance. Receipt/decision changes, lost originals and changed primary rows block replay. Pagination stores current IDs and next tokens before processing; transient retrieval failures retain pending IDs. A bounded poll reports `has_more` and resumes on a later tick. It rescans only post-start allowlisted scope, avoiding a mailbox-history scan and avoiding watermark loss of late-visible messages.

## Notifications

No new Telegram bot credential or routing setting exists. `inbox_archive.notify(source_key, shared_state_dir, sender)` accepts an **injected existing Hermes sender**, and requires a verified archive result. It journals `pending`, then `sent` only when the integration returns a server-acknowledged message ID; a timeout becomes `uncertain` and cannot automatically resend. The integration must bind the existing authorized family destination and verify the actual send result. Only call it after the entire inbox finalizer reports verified. The offline demo uses a plainly labeled fake sender. The executable `inbox_delivery.py notify` adapter now uses the supported installed Hermes CLI with private stdin and existing pilot family routing; only mocked transport acceptance is verified. See INBOX_WORKFLOW.md for its whole-receipt and pending-notification gates.

## Offline verification

From this review directory, using the existing interpreter (not copying its environment):

```sh
/home/alexey_belichenko/dobby-family/document-butler/.venv/bin/python -m unittest discover -s tests -v
/home/alexey_belichenko/dobby-family/document-butler/.venv/bin/python scripts/inbox_demo.py
/home/alexey_belichenko/dobby-family/document-butler/.venv/bin/python scripts/inbox.py migrate-plan
```

The demo parses both fictional forwards, prepares native-agent evidence, injects independently authored expected metadata, archives originals/EML/body/rows/provenance into in-memory existing resources, repeats without writes, and verifies fake notification idempotency. No remote API calls.

Remaining deployment gates: native extraction acceptance, private OAuth, forwarder/start-date configuration, separate schema-migration approval, controlled Google readbacks, existing-family Telegram delivery integration/acceptance, simultaneous Telegram upgrade, and explicit scheduler/deployment approval. None are implied by offline tests.
