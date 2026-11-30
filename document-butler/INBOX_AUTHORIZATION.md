# Inbox v0.4: isolated, private Gmail authorization

This is an **offline-tested review implementation**, not completed authorization,
API enablement verification, deployment, or permission to start automatic intake.
No live Google requests are needed to run the tests. No Calendar or Butler
credentials are expanded, rewritten, revoked, or used to access Gmail.

## Required private setup (operator, not chat/agent tools)

1. Create a **separate Desktop OAuth client**, distinct from both Butler and
   Calendar clients. Save its downloaded JSON outside Git at
   `~/.config/dobby/family-inbox/oauth-client.json`, in a private directory, with
   file mode `0600`. Do not paste client JSON or secrets into chat. The client was
   reported absent at task handoff; this implementation has not checked private
   credential contents or changed them.
2. Enable **Gmail API** in that client's Google Cloud project. API enablement has
   **not been checked** by this work. If the consent application is in Testing,
   configure the intended account as a test user. If an administrator/security
   policy requires client allowlisting, arrange it privately before consent.
3. Keep `~/.hermes` present as a real directory. The authorizer creates only its
   new `family-inbox` child, with mode `0700`, and exclusively creates
   `~/.hermes/family-inbox/token.json` with mode `0600`. It refuses existing tokens,
   symlinked files/ancestors, non-private token directories, non-private credential
   files, and hardlinked credential files. It does not repair existing permissions
   or overwrite anything. Investigate a failure privately rather than deleting or
   revoking other integrations' tokens.
4. Set the intended account explicitly using the hidden prompt below. There is
   no default account, account discovery, account CLI argument, generic token
   fallback, or implicit `.env` loading. The Python API also accepts an explicit
   `expected_account` argument supplied from private configuration.

## Exact private-terminal command

Run this yourself in a **private Bash terminal** with no recording, shell tracing,
agent PTY, transcript forwarding, or HTTP debug logging. All three standard streams
must be TTYs. Do not run the actual consent command through an assistant tool.
The existing interpreter is used without modifying its environment or installing
packages; the script path below is the review copy, not the live implementation.

```bash
set +x
umask 077
read -r -s -p 'Intended Gmail account (hidden): ' DOBBY_INBOX_ACCOUNT
printf '\n'
export DOBBY_INBOX_ACCOUNT
PYTHONDONTWRITEBYTECODE=1 /home/alexey_belichenko/dobby-family/document-butler/.venv/bin/python \
  /home/alexey_belichenko/dobby-family-inbox-v04-review/document-butler/scripts/inbox_authorize.py \
  --manual-redirect
unset DOBBY_INBOX_ACCOUNT
```

Open the consent URL displayed **only in that private terminal**. Approve only
`https://www.googleapis.com/auth/gmail.readonly`. The loopback redirect uses
`http://127.0.0.1:8765/` by default (`--port` can change it). No listener/tunnel is
started. A browser connection failure at the redirect is expected; copy its entire
address into the waiting **hidden terminal prompt**, never chat, command arguments,
a file, or agent output. Clear the clipboard and relevant browser history afterward.
Hidden input does not protect clipboard/history, terminal recording, or a compromised
host. If anything fails, restart with fresh consent; do not reuse a callback.

## Security and grant boundaries

- Reuses the existing `authorize.py` `ManualRedirect` and `run_manual_redirect`
  helpers without changing that file, its scopes, paths, or globals. Requests fresh
  state and S256 PKCE through the SDK. The consumed-once callback validator checks
  exact loopback URI/state and rejects duplicate parameters, fragments, OAuth
  errors, malformed percent escapes, controls, and missing code/state.
- `getpass` fallback warnings are fatal; callback input must never be echoed.
- Requests **only gmail.readonly**, with `include_granted_scopes=false`, offline
  access and consent. Rejects unexpected requested or explicitly returned granted
  scopes and missing refresh tokens. If Google omits granted-scope reporting, the
  exact requested scope remains mandatory. Refreshes also reject expanded grants.
- A login hint is not identity verification. Gmail `users.getProfile(userId='me')`
  must return the exact explicitly expected account **before a token is saved**.
- Compares client IDs against present known protected private paths:
  `~/.config/dobby/document-butler/oauth-client.json`,
  `~/.hermes/document-butler-client.json`,
  `~/.hermes/google_client_secret.json`,
  `~/.hermes/document-butler/token.json`, and `~/.hermes/google_token.json`.
  These are read only for separation checks, never selected as Inbox credentials;
  unreadable/malformed present references fail closed. Nothing prints their values.
  An operator must separately check any installation-specific credential locations
  outside those references. Separate clients do not isolate shared Cloud-project
  administration.
- Runtime reads only the isolated Inbox token as its authorization source, matches
  it to the isolated client, checks exact scopes and verifies the account. Refreshed
  credentials stay in memory; no token file is rewritten.
- The adapter exposes only profile, message listing, and raw message reads. It
  cannot send, modify labels, mark read, delete, or archive mail. The OAuth grant
  nevertheless permits reading the mailbox: an intake sender/query allowlist is
  **an application control, not a reduced Google OAuth permission**. Configure the
  user's private allowlist separately before later approved intake. Authorization
  alone does not enable a scheduler or permit processing real documents.
- Errors are fixed stage/status messages; no raw provider exception, request body,
  credential, callback, query, or message content is logged by this implementation.
  Do not enable SDK HTTP debug logs or dump exception locals in surrounding code.

## Adapter contract

`inbox_gmail.build_gmail_client(expected_account)` lazily imports Google SDKs and
returns an account-verified adapter:

- `.account()` performs Gmail getProfile and returns the expected address only
  when identity matches.
- `.list_messages(query, page_token=None, max_results=50)` returns
  `{'messages': [{'id': ...}], 'nextPageToken': ...}`; the token key is omitted on
  the final page. Queries are nonempty, control-free and at most 4096 characters;
  page size is 1–500. Spam/trash inclusion is explicitly false.
- `.get_raw(message_id)` returns `{'id': ..., 'raw': ..., 'internalDate': ...}`
  with base64url text and integer epoch milliseconds. IDs are bounded to 128
  ASCII identifier characters. Raw text is bounded to 70,000,000 characters;
  malformed response shapes/IDs/encoding/date fail safely.

## Offline verification

From the review `document-butler` directory:

```bash
PYTHONDONTWRITEBYTECODE=1 /home/alexey_belichenko/dobby-family/document-butler/.venv/bin/python \
  -m unittest discover -s tests -p test_inbox_auth.py -v
PYTHONDONTWRITEBYTECODE=1 /home/alexey_belichenko/dobby-family/document-butler/.venv/bin/python \
  scripts/inbox_authorize.py --help
```

Tests use synthetic temporary homes and mocked SDK requests. They exercise the
actual shared callback validators and an actual SDK PKCE flow with the HTTP
exchange mocked, plus identity/scopes/storage/separation/refresh/pagination and
safe failure checks. They establish offline behavior, not live consent, API
readiness, successful real mailbox access, or deployment readiness.
