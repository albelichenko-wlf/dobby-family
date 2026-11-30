# Telegram synthetic photo pilot v0.3.0

Source-only integration. Deployment, backups, activation and Gateway restart are owner-controlled. No Calendar, Gmail, general Drive credentials, production PDF flow, or public `archive_photos` allowlist changes.

## Installation boundary

Copy `integration/{plugin.yaml,__init__.py,pilot_intake.py}` together into the plugin directory named `dobby-document-butler-pilot`. Actual Hermes directory loading calls **`register(ctx)`**; this package also exports `setup(ctx)` as the same function. Exactly two hooks, zero tools, stdlib-only imports. Validate the source without touching the active profile:

```sh
hermes plugins doctor /absolute/repository/integration --ci
```

Doctor uses its own temporary HERMES_HOME, blocks outbound sockets, invokes the real loader and verifies hook registrations. Expected: `0 tool(s), 2 hook(s)`. No readiness files or production configuration are written by setup.

## Private runtime contract

`$HERMES_HOME/document-butler/telegram-pilot` (default `~/.hermes/document-butler/telegram-pilot`) must be owned by the running user, mode 0700. JSON files must be regular, owned files with no group/other permissions (0600); symlink paths, including ancestor symlinks, are refused. Do not commit these files.

`config.json`:

```json
{"enabled":false,"group_id":"<negative numeric Telegram group>","allowed_user_ids":["<positive numeric sender>"],"account":"<privately configured account>","repository_root":"/absolute/repository","bot_username":"<bot_username_without_at>"}
```

IDs may be JSON integers or canonical numeric strings, never usernames. `enabled` must be literal true. All finalizer runs recheck the current config. Disabled or invalid config is an intake no-op; finalization is blocked.

`admitted.json`:

```json
{"images":{"<exact sha256 of cached bytes>":{"group":"single_invoice","page_index":1,"page_count":1,"mime":"image/jpeg"}}}
```

`school_album` requires two distinct pages with page_index 1 and 2, both page_count 2. JPEG/PNG only. Multiple exact original/Telegram-transcoded variants may be admitted for the same page. Each submission must contain one complete group, without duplicate pages. Hashes are never inferred from filename, text, OCR, appearance or similarity. Parent provisions the exact received-byte hashes; intake never expands the list.

## Hooks and receipts

`pre_gateway_dispatch(event, **kwargs)` is before Gateway authorization. It independently requires Telegram, configured group, numeric authorized **current sender**, explicit leading `Добби сохрани/сохранить/заархивируй`, `Dobby save/archive`, or `@configured_username save/archive` (Russian verbs also work), and local media paths. Comma after name is accepted. Forwarded author's identity is irrelevant; forwarding user is the sender. No caption instruction or no media means no interception. Ordinary chat, Calendar, bare photos and unrelated groups/users remain unchanged.

For admitted bytes it copies untouched originals into private `requests/<request-id>/page-001.jpg|png` etc., ordered by the trusted page_index. The request ID is SHA-256 over canonical JSON identity `{platform,chat_id,sender_id,thread_id,kind,id}`, where kind/id selects native media_group_id, otherwise message_id. Same event/bytes replays; different membership for the same identity is refused.

Files:
- `request.json`: immutable version 1, request_id, identity, account, explicit_instruction=true, and ordered pages with sha256/group/page_index/page_count/mime/file.
- `staged.json`: rewritten-text SHA-256 plus transport message_id. Pre-hook staging is **not** cloud admission.
- `admission.json`: only post-admission hook writes this, with session_key, platform/chat/sender/message, source_actor snapshot, rewrite digest, and request digest. It matches exact staged text, chat/thread/message. Shared routing user_id is not mistaken for the current sender.
- `metadata.json`: first validated vision extraction, immutable on subsequent attempts.
- `finalize.lock`: serializes first metadata persistence and execution for this receipt.

Successful rewrite includes `PILOT_REQUEST=<64hex>` and explicit `skill_view(name="family-document-butler")` instruction, including existing sessions where auto_skill is insufficient. Media is replaced with ordered private copies. `auto_skill` is set to family-document-butler. Unknown, mixed, incomplete, duplicate or malformed images produce static `DOBBY_PILOT_REJECT_V1` and clear media; the post hook returns a deterministic Russian handled reply without an agent/vision turn or cloud call.

## Finalization

Hermes itself reads the original image pages using native vision, following `PILOT_SKILL.md`. The script **does not invoke vision** and must never use expected fixture JSON to supply metadata.

From the admitted Telegram turn, using the repository's isolated Python:

```sh
/absolute/repository/.venv/bin/python /absolute/repository/scripts/telegram_photo_finalize.py --request <64hex> --metadata /private/0700-directory/extracted.json
# Same originating turn, saved metadata replay:
/absolute/repository/.venv/bin/python /absolute/repository/scripts/telegram_photo_finalize.py --request <64hex>
```

The CLI has no runtime/account/sender/session override flags. It requires admission plus matching terminal-exported HERMES_SESSION_PLATFORM, CHAT_ID, ACTOR_ID, KEY and MESSAGE_ID. Local Hermes terminal implementation (`tools/environments/local.py::_inject_session_context_env`) bridges these from authoritative task ContextVars and removes stale process values. Do not set or forge these variables in commands; missing/foreign context blocks before client construction. No in-process plugin reads os.environ for actor identity. This guards accidental cross-session replay, not hostile code running as the same Unix user with write access to private files/environment.

Account is set from private config in the finalizer process only and restored afterward. It reuses isolated `build_clients`, wraps Sheets with `GooglePhotoSheets`, calls internal `_archive_photos` only with receipt/current-allowlist hashes, and uses existing `$HERMES_HOME/document-butler/state-photo-test`. Public fixed-original gate is unchanged.

Only `status=verified` (exit 0) follows original-byte Drive download verification and exact Sheet row readback; output includes metadata, uncertainties, API-returned folder/image/Sheet links and concise Russian reply. Any other outcome is safe generic `status=blocked` JSON (exit 1), with no raw exception/provider dump. Failures may leave previously attempted cloud writes requiring ledger reconciliation; never blindly repeat via other tools. Metadata edits require operator reconciliation, not an override.

## Offline verification

```sh
.venv/bin/python -m unittest discover -s tests -q
hermes plugins doctor /absolute/repository/integration --ci
```

Tests use actual local receipts, synthetic pixels, subprocess CLI and fake cloud adapters; no credentials or network. Production activation and a real Telegram-forward test remain deployment responsibilities. Preserve the private runtime and state ledger for rollback/reconciliation rather than deleting receipts after an uncertain write.
