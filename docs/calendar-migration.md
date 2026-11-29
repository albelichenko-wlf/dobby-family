# Calendar migration for the existing Hermes VM

This is an in-place skill update. Keep the existing VM, service user, Hermes
installation and Python environment, active profile, effective Hermes home,
and persistent storage. Leave Telegram, the model provider, and Google OAuth
registration in their existing configuration.

| Runtime variable | Before PR #1 | After PR #1 |
| --- | --- | --- |
| `DOBBY_CALENDAR_ID` | The scripts used a hardcoded shared calendar ID. | Required for every Calendar operation, including OAuth `begin` and `finish`. Use the exact ID of the same approved shared calendar. |
| `DOBBY_GOOGLE_ACCOUNT` | OAuth `begin` used a hardcoded Google account as its login hint. | Required for OAuth `begin` and release preflight. Existing-token reads and writes and an in-progress OAuth `finish` do not use the hint. It is not an identity check. |

These are the only new runtime variables. Keep both values in the existing
service manager's private environment configuration and verify they reach the
Hermes process **and its skill subprocess**, including after restart. An
interactive shell export alone does not configure a managed service. Obtain
the values from the approved private inventory or the existing installed
configuration. Keep values out of Git, terminal transcripts, shared logs, and
release notes.

The existing token path, Calendar scope, OAuth client and storage format have
no migration. Keep the installed `setup.py` and its helpers. The reference
setup resolves `google_token.json` and `google_client_secret.json` under the
effective Hermes home. Verify the installed version's actual paths privately
before release. Preserve the complete active profile and other state
locations from the operator inventory, including memory, session databases,
and any state on separate disks or outside Hermes home. Preserve ownership
and permissions. Do not run OAuth `begin`, `finish`, or revoke as part of
this release. A normal Calendar read check can refresh the existing token
through Hermes. Finish any pending authorization before the release window.

## Deployment checklist

1. **Confirm baseline and target.** Record the reviewed release SHA, current service and profile, effective state paths, and approved Calendar target privately. Have the operator confirm working Calendar access and a known memory/session check with the existing release. Rehearse with synthetic values in an isolated environment.
2. **Stop and protect state.** Follow the [manual release runbook](operations.md) to stop the gateway and other writers, take and verify protected backups of all state, and save the previous skill files and service environment configuration. Abort if any required backup or baseline check is missing.
3. **Stage and preflight.** Configure both variables for the real gateway launch context. Run the staged `family_calendar.py validate-config` with the installed Hermes interpreter in the same service-user and environment context the skill will inherit. It checks for a shared calendar ID and a nonempty login hint without importing Hermes setup, reading OAuth files, or calling Google. It cannot prove the selected calendar or token is correct. Abort before cutover if validation fails or the configured values cannot be matched to the private baseline.
4. **Activate and verify.** Install the staged skill and both CLI scripts as one release while the gateway is stopped. Start one gateway. Confirm the same profile and state paths, repeat the private memory/session check, and run `family_calendar.py check` from the installed Hermes environment. Verify the expected calendar and access role privately. Keep write operations out of the smoke test and avoid exposing output.
5. **Roll back on failure.** Stop the gateway, restore the complete previous skill and service configuration, and verify them before restarting. Keep the current Hermes state and OAuth files for a code/config-only rollback. Use the protected state backup only if state is lost or damaged, following the recovery runbook. Repeat the baseline checks.

With a missing calendar ID, Calendar and OAuth commands exit unsuccessfully
before loading Hermes setup or creating a Google client. With a missing
account hint, OAuth initiation and release preflight fail before opening
OAuth state. Hermes' gateway may still start, so gate cutover on the
preflight result instead of assuming that a healthy gateway validates
Calendar configuration.

## Git history review

The locally available commit trees include a historical family Google
account address, shared Calendar ID, and calendar label. Review of the
tracked content and a scan for common provider-token formats, private keys,
and literal credential assignments found no evidence of actual credentials
in those trees. This review covers the local refs, including `main` and
the PR branch. History was left intact.
