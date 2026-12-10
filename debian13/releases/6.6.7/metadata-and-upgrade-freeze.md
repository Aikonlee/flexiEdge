# Metadata update and automatic-upgrade freeze

Date: 2026-12-10 UTC

## 1. Freeze status

The current flexiManage source has automatic device upgrades disabled:

- `backend/configs.js`: `automaticDeviceUpgradeEnabled = false`
- `backend/periodic/deviceperiodicUpgrade.js`: the periodic task returns before any upgrade work unless the flag is exactly `true`
- `backend/periodic/tests/deviceperiodicUpgradeSafety.test.js`: 3 safety tests pass

No production upgrade scheduler was enabled by this change. This is a code-level freeze, not a new runtime toggle.

## 2. Repository metadata update

Production file:

`/var/www/flexiwan-apt/info/flexiwan-router/latest`

Updated on the signing VM (`ubuntu@100.96.0.6`):

- `components.agent.version`: `6.6.7-1` → `6.6.7-2`
- `distributionDueDate`: `2026-12-11T07:19:33Z` → `2026-12-17T01:50:09Z`
- `device`: unchanged `6.6.7`
- Other component versions unchanged

Safety:

- Previous file backed up to `/var/backups/flexiwan-apt/latest-20261210T020134Z.json`
- New file validated as JSON before atomic replacement
- New file SHA-256: `53060081ca6a463d31e8a85e42dec3d05c23e2d7e86cbf551f4cf876d63d5d43`
- Public endpoint confirms the new agent version and deadline

Public metadata now reports:

```text
agent 6.6.7-2
device 6.6.7
distributionDueDate 2026-12-17T01:50:09Z
```

## 3. Management code fix

The management API still showed the old agent/deadline because `DevSwVersionUpdateManager.pollDevSwRepo()` ignored component-only repository changes when the device version was unchanged.

Candidate commit on flexiManage `dev`:

`f0cd0022 fix(device-upgrade): accept component-only repository releases`

Changes:

- Same-device repository releases now update component versions and the release deadline.
- Component-only updates do not emit a device-upgrade notification.
- Device-version downgrades still return without writing.
- New regression test covers an agent-only change at the same device version.

Tests:

- `backend/deviceLogic/tests/DevSwVersionUpdateManager.test.js`: 28 passed
- `backend/periodic/tests/deviceperiodicUpgradeSafety.test.js`: 3 passed

The code is pushed to `origin/dev`; it is **not deployed to production management**.

## Residual

- `https://manage.miwide.com/api/version` still reports `upgradeDeadline=2026-12-11T07:19:33Z` until the fixed management build is deployed and the repository is polled.
- Automatic upgrades remain disabled at the code level; no device upgrade was queued.
- Production deployment of the management fix requires a separate authorized release.
