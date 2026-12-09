# X-2 component canary — flexiwan-agent 6.6.7-2

Status: **PASS (component-only, no image reinstall)**

Target: X-2
- UUID: `52F5EDBE-E6D5-4AE0-AE9D-B294205A483A`
- Management SSH: `10.0.0.1` from the jump host
- Image version: `6.6.2`
- Pre-change package: `flexiwan-agent 6.6.7-1`
- Pre-change source: `fwagent.py=8776e2a6...`, `fwwatchdog.py=2d3f56f1...`
- Pre-change local APIs: `fwagent_api.py=6643fa61...`, `fwglobals.py=babf9291...`
- Pre-change services: `flexiwan-router`, `vpp`, `frr` active
- Pre-change OSPF: three neighbors Full
- Pre-change peer probes: `10.100.0.7/.9/.15`, 0% loss

This is not a 6.6.7 image installation. X-2 remains a 6.6.2 image with the agent component updated.

## Backup

Root-owned staging on the device:

`/root/x2-667-2-canary-20261209T211500Z/`

- Full source tar: `source-before.tar.gz`
  - SHA-256: `ece66eea31e2bd60c982c6eea80a97b1ebb5431cfa82ef52d40877b7ae4dd577`
  - 642 files
- Old package slot: `old-slot-before.tar.gz`
  - SHA-256: `4412f1bdc0947e4019ebf005fabede7c37b4ec2062264d092b5826ab24ec522c`
- Old package: `flexiwan-agent_6.6.7-1_amd64.deb`
  - SHA-256: `583d0d001371a80de4067b416b97160a976d4a826b12ca1c41c0ea7736eb095e`
- New package: `flexiwan-agent_6.6.7-2_amd64.deb`
  - SHA-256: `b0881bbe94f8eccd681c31fa1305d92a94ab11448e83d27aec8c2bfac55871d6`

## Apply

- Installed `flexiwan-agent 6.6.7-2`; package slot `/usr/lib/flexiwan-agent-6.6.7-2`.
- Activated only `fwagent.py`; preserved `fwagent_api.py` (`6643fa61...`), `fwglobals.py` (`babf9291...`) and `fwwatchdog.py` (`2d3f56f1...`).
- Final `fwagent.py`: `181a1e3c2f54d215964498b80bcce3b6d6bdfae3ffd5f6d1dc825a73cc5c581c`.
- `flexiwan-router`, `vpp`, `frr`: active.
- `MainPID=3146956`, `NRestarts=0`.
- OSPF: three neighbors Full.
- Peer probes to `10.100.0.7`, `10.100.0.9`, `10.100.0.15`: 0% loss.
- Management WebSocket established to `104.21.32.1:443`.
- `.versions.yaml` still reports `6.6.2`; no image-version rewrite.

## Rollback rehearsal

Executed between the apply and final reapply:

- Package returned to `flexiwan-agent 6.6.7-1`.
- Full source restored; 642 files; `fwagent.py` `8776e2a6...`.
- Local APIs restored to `6643fa61...` / `babf9291...`; watchdog remained `2d3f56f1...`.
- Services active; three OSPF neighbors Full; management reconnected.

The first rollback harness run reported a failure because the source tar was created with a `flexiagent/` top-level directory and the harness also lacked a `wait_mgmt` helper. The source was restored using `--strip-components=1`, the baseline package was reinstalled, and the follow-up management check confirmed reconnect. The harness has been corrected; this is recorded in `rollback-verification-notes.txt` rather than being hidden as a clean first pass.

## Final state

Final apply and acceptance: `2026-12-09T21:10:41Z`

- UUID verified
- `flexiwan-agent 6.6.7-2`
- `fwagent.py=181a1e3c...`
- `fwglobals.py=babf9291...` unchanged
- `flexiwan-router`, `vpp`, `frr` active
- OSPF Full: 3
- Management socket: established
- Peer probes: 0% loss

## Evidence

Jump-host retained reports:

`/home/boler/projects/flexiEdge-debian13/.work/x2-667-2-canary-20261209T211500Z/`

- `baseline.txt`
- `apply-ok.txt`
- `rollback-failed.txt` (first rollback harness result)
- `rollback-verification-notes.txt`
- `final-acceptance.txt`
- package logs, source hashes, artifact hashes

## Scope

- No full-OS reinstall.
- No production database/Redis change.
- No other device was touched.
- The 24-hour soak for X-2 is separate from this change and does not by itself make the image production-ready.
- `production_ready` remains false.
