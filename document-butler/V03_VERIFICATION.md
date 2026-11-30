# v0.3 photo integration: verification and approved repair

No real documents, private account identifiers, cloud IDs/links or credentials
are included in this source report. Detailed API results are outside Git in
`${HERMES_HOME:-$HOME/.hermes}/document-butler/photo-v03-live-test-report.json`.

## Actual vision and archive checks

Hermes native `vision_analyze` loaded the three fictional JPEG/PNG images before
`expected.json` was opened. The observed metadata is recorded separately in
`fixtures/photos/vision_observed.json`. Sixteen scalar/uncertainty comparisons
matched expected results. Document types and summaries were reviewed semantically.
Absent invoice deadlines and school-letter amount/currency remained blank.
The initial fixture set is legible; unreadable-field handling is covered by
validation tests, not a real blurred-image vision acceptance test.

The live Google test used a one-photo invoice and a two-page school letter.
Every original image was uploaded separately and checked by downloaded SHA256,
MIME type, size, parent folder, ordered page name and original-image hash property.

## Detected defect and narrowly approved repair

Google Sheets `values.append` inferred a table starting after an empty field and
placed the school record in J2:V2 rather than A2:M2. Exact row verification caught
this; the run stopped without claiming success. The first invoice row was correct.

The adapter now reads and validates the full first tab under the existing local
archive lock, then writes RAW values to an explicit quoted-tab A{n}:M{n} range.
It refuses malformed, noncontiguous or duplicate-key registries. It does not
implicitly repair existing data. Existing PDF behavior remains separate.

With explicit user approval, the repair verified all of the following before its
single cloud write:
- Exact TEST spreadsheet ID against the durable ledger and Drive appProperties.
- Spreadsheet title, parent test archive, one tab, tab ID/index/title.
- Exactly two populated rows; invoice unchanged; unique school key at J2.
- All thirteen displaced school values equal the intended metadata and ordered
  API image links, with A2:I2 empty and no unexpected trailing cells.
- Submission fingerprint matching ordered original hashes plus vision metadata.
- Original images matching their stored IDs, parents and downloaded checksums.

The complete tab was reread immediately before writing. One RAW update of A2:V2
placed the school values at A2:M2 and emptied N2:V2. Full-tab readback proved every
school field correct and the invoice row unchanged. No rows/files were created
by the repair and no document was deleted. Pending archive state was reconciled
by the normal archive function, not manually erased or rewritten to force retry.

## Final verification

- Full offline suite: 57 tests passed.
- Both submissions were replayed twice after repair with cloud create/row-write
  attempts blocked. Zero such attempts occurred.
- Same ordered image IDs, downloaded checksums and complete rows on every replay.
- Final TEST registry: two document records; document folders: three originals
  total (one invoice photo and two letter pages), with no additional files.
- Calendar, credentials, current production configuration and installed skill
  matched a fresh pre-repair baseline throughout this repair/replay run.

The new exact-position adapter has offline regression coverage. The approved
repair exercised an explicit-range live update; a *new record creation* through
the revised adapter has not yet been live-tested because this approval allowed
only repair/replay of the existing school record.

## Remaining acceptance gates

No general Telegram intake was enabled, Gateway restart performed, installed
skill deployed, real document processed, or commit/merge/push performed.

Before ordinary Telegram-photo acceptance: review/approve the skill activation
and a narrow private admission path for Telegram-recompressed synthetic bytes;
verify trusted submission identity, explicit instruction and page order; then
exercise actual Telegram replies and a no-instruction negative case. Sending
as a file is only the byte-preserving control, not proof of ordinary photo intake.
Real-family privacy/retention and generalized OCR accuracy remain unverified.
