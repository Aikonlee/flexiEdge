# Wave-2 component canary runbook

Status: **HOLD — X-2 component canary complete; wave-2 target not authorized**

Use only after the X-1/X-2 24-hour soak completes and a wave-2 target is explicitly selected and approved.

## Inputs

Set and record these before any write:

- `DEVICE_UUID` — must match `/etc/flexiwan/agent/fwagent.conf` and the management record
- `DEVICE_MGMT` — verified management SSH address
- `DEVICE_IMAGE_VERSION` — must be read from `.versions.yaml`, not inferred from a prior device
- `PACKAGE_VERSION` — expected `6.6.7-2`
- `PACKAGE_SHA256` — `b0881bbe94f8eccd681c31fa1305d92a94ab11448e83d27aec8c2bfac55871d6`
- `EXPECTED_NEW_FWAGENT` — `181a1e3c2f54d215964498b80bcce3b6d6bdfae3ffd5f6d1dc825a73cc5c581c`
- `EXPECTED_FWWATCHDOG` — `2d3f56f18d95ee73470f1f5145630412d48f273a73cfe3662a782c6e8bb5d138`

The existing X-1 scripts are evidence, not a generic installer. Copy the logic only after re-reading the target's actual package, source hashes, service layout and base version.

## Prerequisites

- X-1/X-2 24-hour soak passed or any failure was resolved.
- Target device is connected and independently reachable over management SSH.
- A fresh per-device approval exists for the selected wave-2 target.
- Root/elevation and out-of-band recovery paths verified for that exact device.
- Pre-change OSPF/peer/tunnel and management records captured.
- Full source backup and old package slot/artifact backup written to a root-only staging directory.
- New and old package hashes verified on the target.
- Confirm whether `fwagent_api.py` and `fwglobals.py` are local variants; preserve them unless a separate review approves replacement.

## Apply sequence

1. Re-read UUID and image version on the device.
2. Snapshot:
   - full `flexiagent` source tar with modes/ownership
   - old package slot/package
   - service `MainPID`/`NRestarts`, OSPF, peer probes, management socket
3. Install `flexiwan-agent 6.6.7-2` as a staged package.
4. Activate only the reviewed changed files. On the X-1 base this was `fwagent.py` only.
5. Verify the target hashes and that preserved local files are unchanged.
6. Restart only `flexiwan-router`.
7. Require:
   - service active, `NRestarts=0`
   - management WebSocket re-established
   - OSPF neighbors unchanged/Full
   - peer probes 0% loss
   - no new fatal journal errors
8. Record the applied state.

## Rollback sequence

1. Stop `flexiwan-router`.
2. Restore the exact full source backup.
3. Remove the temporary package/slots and reinstall the captured old package version.
4. Start `flexiwan-router`.
5. Require the baseline source hash, package version, service state, OSPF and peer probes.
6. Record rollback evidence before re-applying.

## Re-apply and close

- Re-apply the same reviewed package/files after rollback passes.
- Re-run the complete acceptance set.
- Keep the prior package/source backup until the observation window closes.
- Do not update `.versions.yaml` or call the image a 6.6.7 image for a component-only update.
- `production_ready` remains false until the production APT and full release gates are separately approved.

## Abort

Abort before writing if UUID, base version, package hash, ownership, backup integrity or recovery path does not match. A working service after a change is not rollback acceptance unless the rollback was actually executed and verified.
