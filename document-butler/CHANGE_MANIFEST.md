# Source preparation manifest

All source preparation is confined to `document-butler/` in this repository.
The bundle is manual-only and accepts fixed synthetic PDF and JPEG/PNG fixtures.
It does not imply authorization to upload, deploy, or process real family documents.

## v0.3 photo additions and follow-up changes

- `scripts/photo_archive.py`: explicit ordered photo submission, metadata and
  synthetic admission checks, document folder, byte verification and one row.
- `scripts/google_clients.py`: image API links, actual-byte SHA256 properties,
  photo A:M adapter with exact-position RAW writes and malformed-row refusal.
- `tests/test_photo_archive.py`, `tests/test_photo_fixtures.py`,
  `tests/test_photo_sheet_position.py`: photo workflow, fixtures and sparse-row
  positioning regression tests. The full current suite passes 57 tests.
- `fixtures/photos/generate.py`, `manifest.json`, `expected.json`,
  `single_invoice.jpg`, `school_page_1.jpg`, `school_page_2.png`: fictional raster
  inputs, deterministic generator and independent ground truth.
- `fixtures/photos/vision_observed.json`: actual native-vision interpretation of
  synthetic pixels, recorded before opening expected answers; not private data.
- `requirements.txt`: Pillow pinned in the isolated environment only.
- `SKILL.md`, `V03.md`, `V03_VERIFICATION.md`: repository workflow, exact contract,
  live results, approved repair, and remaining Telegram acceptance gates.
- Detailed repair snapshot, intent, API IDs/links and runtime ledger remain
  private outside Git. Repair changed only the approved existing synthetic row.

## Production single-photo switch

- `integration/pilot_intake.py`: opt-in real single-photo receipt mode; existing
  access/command checks retained; no automatic synthetic enrollment or real albums.
- `scripts/photo_archive.py`: separate production resource namespace and exact
  Dobby Family Archive / Dobby Document Registry names; TEST defaults retained.
- `scripts/telegram_photo_finalize.py`: production gate, image validation,
  separate state and private verified-result file; no metadata in command stdout.
- `tests/test_photo_production.py`: five new regressions; all 76 tests pass.
- `PILOT_SKILL.md`, `PRODUCTION_PHOTO.md`: production workflow and limits.
- The user authorized deployment; activation and first actual document save are
  separate statuses. No real document was supplied during these offline checks.

## Telegram synthetic pilot integration

- `integration/plugin.yaml`, `integration/__init__.py`, `integration/pilot_intake.py`:
  two native Gateway hooks, existing family access limits, explicit addressed
  archive instruction, exact approved synthetic bytes, complete ordered pages,
  private immutable copies, staged request and post-authorization admission.
- `scripts/telegram_photo_finalize.py`: originating-turn identity checks,
  frozen vision metadata, isolated TEST clients, existing archive/readback logic,
  and verified-only confirmation. Does not invoke vision or modify Calendar.
- `tests/test_telegram_pilot.py`: 14 additional gate, admission, ordering,
  finalization and retry tests; the parent independently ran all 71 tests.
- `PILOT.md`, `PILOT_SKILL.md`: deployment contract and current-turn vision workflow.
- `PILOT_ACTIVATION.md`: verified hot activation, unchanged protected components,
  rollback boundary and the still-pending real inbound acceptance test.
- Runtime deployment is a separately approved operation. Its private backups,
  config, admitted image hashes, transport IDs, receipts and OAuth stay outside
  Git. Installed plugin and Butler skill changes are recorded in the private
  deployment report; they are not source-repository configuration.
- The new hooks passed the actual Hermes plugin loader/registration doctor.
  Offline checks do not establish a completed inbound Telegram acceptance test.
- Follow-up source remains unstaged; no commit, push or merge is authorized.

The historical sections below describe earlier PDF/OAuth milestones.

## Bundle

- `scripts/butler.py`: synthetic gate, account gate, durable archive orchestration.
- `scripts/settings.py`: mandatory private `DOBBY_DOCUMENT_ACCOUNT`; no fallback.
- `scripts/authorize.py`: separate private-terminal OAuth helper and account check.
  Added optional `--manual-redirect` without changing default tunnel mode:
  hidden getpass (no echo fallback), strict exact loopback/state validation,
  in-memory S256 PKCE, and single-use attempts including uncertain failure.
  Existing separate-client, drive.file/account and exclusive 0600-save gates
  remain shared. No credentials or pending callback material are bundled.
- `scripts/google_clients.py`: narrow Drive/Sheets adapters and isolated token reader.
- `scripts/extract.py`, `scripts/pilot.py`: fixed-fixture extraction and explicit CLI gates.
- `tests/`: offline unit tests and Google SDK HTTP mocks; fake accounts use
  `example.invalid`, with explicit settings injection where required.
  `tests/test_manual_redirect.py` adds offline validation, replay, TTY/getpass,
  CLI account/scope/save gates and real SDK PKCE/token-request coverage with
  mocked transport (no live OAuth). Observed RED→GREEN cycles; 39 tests pass.
- `fixtures/synthetic-invoice.pdf`: synthetic-only text and metadata inspected;
  original SHA256 preserved (see README).
- `metadata.schema.json`, `requirements.txt`: metadata contract and dependencies.
- `.env.example`: deliberately unusable safe template, not runtime configuration.
- `.gitignore`: excludes private settings, credentials, state, logs and caches.
- `.gitattributes`: treats the synthetic PDF as binary and preserves its exact bytes.
- `README.md`, `AUTHORIZATION.md`, `SKILL.md`: portable standalone instructions.

## Verification boundary

See `LIVE_TEST.md` for the subsequent API-verified synthetic integration test.
The isolated credential was verified against the expected account; test Drive
upload, exact Sheet-row readback and second-pass duplicate prevention passed.
`tests/test_test_targets.py` adds test-resource namespace/name isolation coverage;
the full suite now passes 40 tests. `scripts/butler.py` adds opt-in `test_mode`
without changing the normal CLI defaults. Test runtime state and API links remain
outside Git. Telegram end-to-end delivery, real-document extraction and privacy/
log-retention behavior remain unverified. No private credentials are bundled.

Existing Calendar code and credentials, production settings, active skill
installations, plugins and cron are outside this change. The reviewed bundle is
staged on `feature/document-butler` for operator approval; no commit, push, merge
or deployment is part of this preparation.
The manual-redirect follow-up edits and its new test file are intentionally
unstaged for review; the pre-existing index has not been changed.
