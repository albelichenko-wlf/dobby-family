# Family Document Butler MVP

Latest verification: the dedicated synthetic live Google test passed, including
exact file/row readback and a duplicate-free second pass. See `LIVE_TEST.md` for
scope and evidence. Historical offline-only results below describe the earlier
prototype stage; they do not override that subsequent live result. Real intake
and Telegram end-to-end operation remain unverified.

Isolated, manual-only, **one synthetic PDF** pilot. No production configuration,
calendar code, calendar credentials, Telegram plugin, or cron changes. This
source directory is a standalone source bundle. It does not require or modify
an active Hermes skill installation.

## Run locally (no Google access)

```bash
cd document-butler  # from the repository root
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python scripts/pilot.py --synthetic-pilot
```

Create an isolated `.venv` inside this directory. Dependencies are pinned in
`requirements.txt`; stdlib unit tests need no Google SDK imports.
`python3 -m unittest discover -s tests -v` also works, skipping extraction when
pypdf is absent. SDK HTTP tests skip when the Google client is absent.

Actual local extraction returns issuer **Example Test Vendor**, date
**2026-11-29**, amount **12.34**, currency **USD**, reference **SYNTHETIC-001**.
Deadline and summary are blank. Category `Invoice` and submitter
`synthetic-pilot` are explicit workflow annotations, not extracted facts.
The PDF text says it is synthetic and not a real invoice. No OCR or arbitrary
invoice parsing is implemented. This is real pypdf text extraction, not a fake
extraction response.

Fixture SHA256:
`7eb3976aa8d8bff6646b39c46dbbc5eebffa8cd0a431d0f402621083195989f7`.

## Permission and privacy gates

No command accepts a real-document path. The orchestration function also rejects
all bytes except the fixed fixture hash and requires `synthetic=True`. There is
no flag to bypass the real-document gate. Real intake requires a future reviewed
change after verifying agent/tool/Telegram/model/provider log and retention
behavior. Current real-document privacy/logging is **not verified**.

`--synthetic-pilot` defaults to **local-only**. Bare execution refuses. Upload
requires BOTH `--upload --confirm-upload`, plus a separate narrowly authorized
Butler token. These flags are not a substitute for the user's actual permission.
No live Google authorization or upload is verified by this source bundle.
Obtain explicit permission before any later live pilot.

See `AUTHORIZATION.md` for the separate OAuth helper. Credentials and runtime
account settings are private operator inputs, not included in Git.
Without an SSH tunnel, `scripts/authorize.py --manual-redirect` offers a hidden
full-loopback-URL paste in a private real TTY. It uses in-memory S256 PKCE,
exact redirect/state validation and single-use attempts, not deprecated OOB.
Follow the privacy/clipboard procedure in `AUTHORIZATION.md`; no callbacks in
chat, agent tools, shell arguments or logs. Default tunnel mode is unchanged.
The only runtime token path is
`${HERMES_HOME:-$HOME/.hermes}/document-butler/token.json`, with private directory
and file permissions. Exact scope: `drive.file`, sufficient for app-owned Drive
and Sheets operations. The runtime checks Drive's account response before any
writes and requires an exact match with `DOBBY_DOCUMENT_ACCOUNT`. Both the
authorizer and archive load this mandatory private environment setting through
`scripts/settings.py`; there is no default or inference from a token. Missing,
malformed, or placeholder values (including `.invalid` and reserved example
domains) stop before local state/token writes or remote writes. No account value
is normalized: use the exact address returned by Google. The local-only
extraction needs no account setting.

`.env.example` is a deliberately unusable template using `example.invalid`.
The scripts do not automatically load `.env` files. Supply the real environment
value only in a private terminal or private runtime configuration outside Git;
never put it in source, tests, chat, tool logs, or the committed example. Offline
tests explicitly inject fake settings and use only `example.invalid` accounts.
No generic token fallback or calendar/Gmail access exists. Credential refresh
can happen in the SDK in memory; this MVP does not rewrite token files.

## Archive and registry contract

The injected Drive client has only `account`, `find`, `create`, and `download`;
the Sheets client has only `read` and `append`. Google adapters use standard
Python discovery APIs and lazy SDK imports, following existing Drive upload,
folder and Sheets read/append patterns without importing the existing wrapper.

Drive resources are scoped by `appProperties.butlerApp=family-document-butler-v1`
and stable `butlerKey` values. Files additionally carry `appProperties.sha256`.
The registry is created as a Google spreadsheet via Drive so its identity key
is atomic with creation, avoiding a separate unkeyed Sheets-create uncertainty
window. No files/folders are adopted solely because their names match.

Layout: `Dobby Family Archive/<document year>/<category>/original filename`.
Missing document date uses `Unknown`; missing category routes to `Other`, while
metadata remains blank. The single spreadsheet `Dobby Document Registry` is in
the archive root. It has no header row in this MVP; columns A–K are:

1. original SHA256
2. Drive file ID
3. category
4. issuer
5. date
6. amount
7. currency
8. deadline
9. reference
10. summary
11. submitter

All values are strings. Unknown values are empty strings, never fabricated.
See `metadata.schema.json`; runtime additionally validates actual dates. Amount
accepts signed decimals with up to two fractional digits; currency validates
uppercase three-letter syntax, not ISO membership. Sheets appends explicitly
use `RAW` and `INSERT_ROWS`, preserving formula-like text as text. Readback pads
trailing omitted empty cells and must equal the full intended row.

## Safety and recovery

The original is read once into bytes, hashed, uploaded without conversion, then
downloaded and hashed again. Success requires matching bytes and exactly one
matching registry row. Creates are followed by exact-ID reads via Drive search
results; the returned create ID must match. Resource type/parent are checked.

State is `${HERMES_HOME:-$HOME/.hermes}/document-butler/state/`. The directory is
0700, lock and ledger are 0600. A Linux `flock` covers all remote writes and
verification. Durable atomic JSON replacement plus file/directory fsync stores
pending intent before each side effect. Ledger contains hashes, resource IDs,
request fingerprints and statuses—not document text or extracted metadata.

Timeout-after-commit: next manual run searches/reads, verifies, and resumes
without repeating that write. Timeout-before-commit: absent evidence leaves the
pending operation blocked. No automatic retries, no blanket retry on 429/5xx,
no clearing pending state. SDK execute retry count is zero. A read failure also
stops, never masquerades as an empty result. Conflicts, duplicate matches,
changed metadata, missing prior objects, identity changes, and checksum/row
mismatches fail closed. Generic CLI errors suppress exception bodies.

**Limits:** this is not a distributed transaction or multi-host exactly-once
service. Use one host and one durable ledger; losing/restoring an older ledger,
changing OAuth app identity, concurrent external writers, or bypassing this CLI
can defeat local deduplication assumptions. Do not erase state or restore stale
backups to retry. Resolve uncertainty manually with read-only inspection and
explicitly approved repair; this MVP offers no remote delete/repair methods.

## Verification performed

Offline tests cover metadata, archive/idempotency, privacy/account gates,
uncertainty, metadata conflicts, Drive/Sheets adapters, credential guards,
extraction, CLI gates, exact identity, missing rows, symlinks, resource location
and type, checksum/row corruption, duplicates, and cross-process locking.
Private settings and authorizer integration were developed through observed
RED→GREEN cycles. Google SDK request construction uses offline HTTP mocks.

- `.venv/bin/python -m unittest discover -s tests -v`: **39 tests passed**.
- `python3 -S -m unittest discover -s tests -v`: **39 discovered, 4 optional
  dependency tests skipped, all remaining tests passed** (site packages disabled).
- Fixture text and PDF metadata were inspected: synthetic fields only, producer
  `pypdf`, no XMP metadata, annotations or attachments; the SHA256 is unchanged.
- These offline checks are not a substitute for independent security review.
- `.venv/bin/python scripts/pilot.py --synthetic-pilot`: actual local extraction,
  exit 0, `local-only`, expected fixture values.
- Real Google SDK exercised against `HttpMockSequence`, **not Google servers**.
- OAuth safety tests use offline SDK mocks; no live OAuth flow was executed.
  Manual-redirect tests also exercise the installed OAuth SDK through a mocked
  HTTP transport: S256 challenge/verifier and exact redirect in the token POST,
  hidden-prompt fallback refusal, malformed/state/duplicate/replay rejection,
  and existing account/scope/private-token gates. Tests block real sockets.

**Not tested / blocked:** live OAuth, actual Drive/Sheets writes, live API
read-after-write behavior, account authorization, real-document privacy, OCR,
real-document extraction, distributed writers. Separate OAuth client/token and
explicit upload authorization are prerequisites for the later live pilot.

## Deployable source and change scope

`SKILL.md` plus `scripts/`, `fixtures/`, requirements, schema and documentation
form the standalone skill. If approved later, copy the bundle to a new skill
folder, not over `google-workspace`; recreate its own `.venv` there. Deployment
is not part of this source preparation. Existing installations are untouched.
See `CHANGE_MANIFEST.md`.
