# First live synthetic integration verification

This report contains no account identifiers, Google resource IDs/links, tokens,
client secrets, or real documents. The private API result is retained outside
Git at `${HERMES_HOME:-$HOME/.hermes}/document-butler/live-test-report.json`.

## What was exercised

- Loaded only the isolated Butler token with private file/directory permissions
  and exact `https://www.googleapis.com/auth/drive.file` scope.
- Verified the expected, operator-supplied account through live Drive `about`.
- Called the existing archive orchestration with `synthetic=True, test_mode=True`
  and separate durable state at `document-butler/state-test` under Hermes home.
- Test mode prefixes every remote resource key with `test:` and uses the names
  `Dobby Document Butler TEST Archive` and `Dobby Document Butler TEST Registry`.
  The normal CLI defaults are unchanged: do not use its unmodified upload command
  to reproduce a dedicated-test run.
- Extracted the existing, byte-allowlisted `fixtures/synthetic-invoice.pdf`.
- Created the test root, year/category subfolders, test spreadsheet and PDF:
  five Drive resource creations and one Sheets RAW row append on the first pass.
- Read back exact Drive IDs, names, MIME types, parent relationships, PDF size,
  server MD5 and downloaded PDF SHA256; compared the Sheet row to all intended
  metadata fields. Read spreadsheet title and URL through the Sheets API.
- Ran the same archive call again against the same test ledger. It returned the
  same IDs and performed zero additional Drive creates or Sheet appends.
- Queried again: exactly one matching PDF and exactly one row. Downloaded and
  hashed the PDF again. Both passes matched the fixed fixture SHA256.
- The existing Butler token file remained byte-identical.

## Results

Live Drive upload, Sheets registration and duplicate prevention passed.
The source suite passed all 40 offline tests, including a new test-target
isolation/idempotency regression. No required Google operation failed.

Synthetic fields: Invoice; Example Test Vendor; 2026-11-29; USD 12.34;
reference SYNTHETIC-001. Deadline and summary remain blank. Category and
submitter are workflow annotations, not extracted facts.

## Boundaries

The user completed OAuth privately; this run verified the resulting credential
against the live APIs without exposing or rewriting it. Successful Drive/Sheets
operations verify service availability, not broader Cloud project IAM access.
No Calendar/Gmail/payment operations, production Gateway changes, real-document
processing, sharing changes, commit, merge, or deployment were performed.

Telegram end-to-end intake/reply, real photos/scans/OCR, general document
classification, model/privacy retention and multi-host deduplication remain
unverified or unimplemented. The registry still has no header row. Test files
were retained, with no deletion or sharing changes.
