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

Commit on flexiManage `dev`:

`208d9dc4 fix(device-upgrade): accept component-only repository releases`

Changes:

- Same-device repository releases now update component versions and the release deadline.
- Component-only updates do not emit a device-upgrade notification.
- Device-version downgrades still return without writing.
- New regression test covers an agent-only change at the same device version.

Tests:

- `backend/deviceLogic/tests/DevSwVersionUpdateManager.test.js`: 28 passed
- `backend/periodic/tests/deviceperiodicUpgradeSafety.test.js`: 3 passed

## 4. Production deployment

Deployed to the running production management tree:

- Service: `fleximanage-staging` (this is the service behind `manage.miwide.com`)
- Tree: `/opt/fleximanage-stage`
- Runtime file: `backend/deviceLogic/DevSwVersionUpdateManager.js`
- Deployed file SHA-256: `1bded3579e3a0b5332f4dfbf0930cbd619dc8f164a849682f3e72d2dade48941`
- Production deployment was made from the pre-rewrite commit `f0cd0022`; its content is byte-identical to the cleaned commit `208d9dc4`.
- Deployment snapshot: `/var/lib/fleximanage/deploy-f0cd0022-20261210T021440Z` (historical name)
- Service: active, `MainPID=1904009`, `NRestarts=0`, restarted `2026-12-10T02:14:40Z`
- No nginx change and no frontend build change
- Restart briefly dropped device management WebSockets; all four devices reconnected

After restart, the application poller updated the production metadata:

```text
versions.agent = 6.6.7-2
versions.device = 6.6.7
versionDeadline = 2026-12-17T01:50:09Z
```

`https://manage.miwide.com/api/version` now returns:

```json
{"version":"6.5.1","device":"6.6.7","upgradeDeadline":"2026-12-17T01:50:09.000Z"}
```

## Residual

- Automatic upgrades remain disabled at the code level; no device upgrade was queued.
- The management product version remains `6.5.1`; this was a backend fix, not a version bump.
- X-1/X-2 remain component-only on 6.6.2 images; X-3/X-4 were only read-only controls.
- The release remains not `production_ready` until the remaining device/fleet gates are closed.
