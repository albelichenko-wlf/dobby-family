# Manual release and recovery on Compute Engine

An authorized operator performs these steps after the owner approves the release. GitHub Actions only runs checks. Use the organization's approved VM access, backup storage, and credential recovery procedures. Record release metadata privately and omit credential values, logs containing family data, and OAuth material.

For PR #1, complete the [Calendar migration checklist](calendar-migration.md) alongside this runbook.

## Prepare a release

1. Select a reviewed commit on `main` with passing checks and record its full SHA. Review the diff against the live release and identify which runtime files change. Changes to Hermes itself, its dependencies, permissions, or persistent state need their own reviewed compatibility and recovery plan.
2. Verify the running service identity, service manager, Hermes version and Python environment, skill installation path, and persistent state locations in the private operator inventory. Confirm project, zone, VM, boot disk, and data disks before acting. Check the maintenance window and prevent concurrent releases.
3. Stage only the reviewed skill and CLI files in a separate local release directory on the VM. Preserve the installed skill layout with `SKILL.md` at the root and Python entry points under `scripts/`. Keep Hermes' installed `setup.py` and other dependencies in place. Verify staged hashes, permissions, and intended diff. Record a checksum manifest and retain a protected copy of every previously deployed file to be replaced.
4. Verify the approved shared calendar ID and account against the private inventory. Make them available as `DOBBY_CALENDAR_ID` and `DOBBY_GOOGLE_ACCOUNT` in the Hermes process environment and in the operator environment used for direct CLI checks. Keep a protected copy of the previous environment configuration for rollback. Confirm the configured account has only the intended calendar access.
5. Rehearse with an isolated Hermes installation and synthetic inputs. Verify script entry points, expected dependencies, Calendar behavior through mocks, and the rollback sequence.

## Back up and release

1. Stop the gateway, verify it is stopped, and suspend service watchdogs and scheduled jobs that could restart it or write state. Flush pending writes and confirm other writers are stopped before capturing state. Create a Compute Engine machine image and snapshot any required persistent disks as documented in the inventory. Back up required state that resides outside the captured disks using approved encrypted storage. Preserve file ownership and permissions. Treat backups as production-sensitive and limit access to the recovery operators.
2. Wait for the backup operations to succeed. Verify the image and snapshot inventory covers required disks and runtime state. Record IDs, creation time, retention, and the previous release SHA. Resume the previous service and abort the release if backup creation or verification fails.
3. While the gateway is stopped, install the staged files using atomic same-filesystem renames and verify them against the manifest. For multiple files, restart only after all replacements and checks succeed. If any step fails, keep the gateway stopped and apply the rollback steps before restarting it.
4. Start one gateway instance. Confirm it stays healthy, inspect private logs for startup errors, and have the operator send a benign message from the approved Telegram account. If approved for this release, verify Calendar access using a read-only CLI operation from the installed Hermes environment. Keep results private. Record the installed SHA and outcome. Roll back promptly on startup failure, auth errors, wrong calendar targeting, or unexpected external effects.

## Roll back a release

1. Stop the gateway. Restore all replaced files from the previous protected release copy, remove files introduced by the failed release, and verify hashes, ownership, and permissions. Restore the previous environment configuration if it changed. Preserve current runtime state for a code-only rollback. Keep the gateway stopped and escalate if any file or configuration verification fails.
2. Start one gateway and repeat the release health checks. Record the rollback and any external effects. Calendar writes require separate owner-approved remediation in Google. After an ambiguous create failure, verify whether the event exists before retrying.
3. Escalate to VM recovery if the service remains unhealthy or its host or local state is damaged. Preserve evidence before overwriting or deleting state.

## Recover a damaged VM or disk

1. Choose the newest verified recovery point from before the incident. Record expected data loss since that point. Attach the restored disk to an isolated helper VM for offline inspection before booting the recovered OS. Before its first boot, disable the gateway, restart mechanisms and startup scripts. Use an isolated network that blocks external traffic and omit the production service account. Verify these controls in the recovery plan before starting the VM.
2. Verify disk mounts, service configuration, permissions, Hermes version, deployed SHA, and required state with the operator inventory. Verify runtime behavior with mocks while isolated. Schedule any required credential reauthorization for the controlled cutover.
3. Fence the original VM and gateway before enabling the replacement. Restore only required access, reauthorize damaged or revoked credentials through the approved private process if needed, start one gateway, and repeat the approved release health checks. Keep the original resources protected until the owner approves cleanup.
4. Record observed recovery time, the actual restore point, unresolved data loss, and any follow-up. Rehearse isolated restores periodically and update the private inventory as production changes.
