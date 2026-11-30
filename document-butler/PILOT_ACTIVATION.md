# Synthetic Telegram pilot activation

The operator-approved pilot was enabled using the existing Hermes Gateway's
supported plugin CLI. The running Gateway acknowledged live hook activation;
no restart was required or performed. The private runtime gate was then enabled.
This is an activation report, not a claim of completed inbound acceptance.

## Independently verified

- 71 offline tests passed without skips.
- Actual Hermes plugin doctor passed discovery, import and registration of two
  hooks and zero new tools, for both repository and installed plugin paths.
- Independent code review found no deployment-blocking defects.
- Installed plugin source bytes matched the reviewed repository files.
- Gateway enablement changed only the plugin enabled list and CLI normalization
  of the previously absent disabled list to an empty list.
- Existing model settings and protected Calendar/OAuth/memory files were unchanged
  relative to the private activation backup. This does not erase earlier,
  separately reported pre-activation drift.
- Shared Calendar access passed a read-only API check after activation; no event
  contents were requested and its token file remained unchanged.
- Gateway remained active with the same process; Telegram bot/group API checks
  passed and Telegram accepted the activation instructions in the existing group.
- Synthetic source samples were sent through Telegram and their downloaded
  Telegram-processed bytes were explicitly admitted alongside original fixtures.

## First inbound acceptance test

Forward the synthetic invoice photo already supplied by the bot back into the
same family group, retaining its addressed archive caption. For the school
letter, forward both pages together as one album with its archive caption.
Do not edit, screenshot or rephotograph the samples: unknown byte hashes are
rejected. Only existing authorized users can invoke the pilot.

Successful handling must include native vision on the received pages, immutable
original uploads, exact-byte Drive readback, a complete one-record Sheet
readback, and the verified reply with metadata and links. The actual inbound
Telegram vision/archive/reply acceptance remains pending the user's submission.
Sending a new message is a new submission; retry deduplication is scoped to the
same trusted submission, not visually similar documents or reposts.

## Changed deployment surfaces

- User plugin directory: `plugins/dobby-document-butler-pilot/` under Hermes home.
- `plugins.enabled` and normalized `plugins.disabled` in Gateway configuration.
- Installed `skills/family-document-butler/SKILL.md` only; existing references kept.
- Private `document-butler/telegram-pilot/` configuration, admitted synthetic
  hashes, and synthetic Telegram message references. Requests and receipts are
  created only when eligible images arrive.
- Private activation backup directory contains original Gateway configuration,
  prior Butler skill, protected-file baseline and a dry-run-checked rollback
  script. Rollback disables the private gate/plugin and restores the old skill;
  restart is optional, not automatic.

These runtime files, identities, resource links and credentials are not bundled
in Git. No Calendar/Gmail writes, real documents, payments, commits, merges or
pushes were performed. Follow-up source remains unstaged; pre-existing staging
was preserved. General automatic family-photo processing remains disabled.
