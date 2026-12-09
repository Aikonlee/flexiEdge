# X-1 component canary — flexiwan-agent 6.6.7-2

Status: **PASS (component-only, no image reinstall)**

Target: X-1
- UUID: `48142760-71F5-43EB-878B-7580B306E74A`
- Management SSH: `10.0.0.1` from the jump host
- Image version: `6.6.2`
- Pre-change package: `flexiwan-agent 6.6.7-1`
- Pre-change source: `fwagent.py=8776e2a6...`, `fwwatchdog.py=2d3f56f1...`
- Pre-change services: `flexiwan-router`, `vpp`, `frr` active
- Pre-change OSPF: three neighbors Full
- Pre-change peer probes: 10.100.0.7 / .13 / .17, 0% loss

This is not a 6.6.7 image installation. X-1 remains a 6.6.2 image with the agent component updated.

## Backup

Root-owned staging on the device:

`/root/x1-667-2-canary-20261209T153156Z/`

- Full source tar: `source-before.tar.gz`
  - SHA-256: `cff0175ee85786ae27517171d3585b5443253c4bc79c48e287128cf4964bb935`
  - 644 files, 97 directories
- Old package slot archive: `old-slot-before.tar.gz`
  - SHA-256: `cfe05db781c9e0e549f3944d165b1c2f9124906a6bbeda32802f2ded75251381`
- Old package: `flexiwan-agent_6.6.7-1_amd64.deb`
  - SHA-256: `583d0d001371a80de4067b416b97160a976d4a826b12ca1c41c0ea7736eb095e`
- New package: `flexiwan-agent_6.6.7-2_amd64.deb`
  - SHA-256: `b0881bbe94f8eccd681c31fa1305d92a94ab11448e83d27aec8c2bfac55871d6`

## Apply

- Installed `flexiwan-agent 6.6.7-2`; package slot `/usr/lib/flexiwan-agent-6.6.7-2`.
- Activated only `fwagent.py` from the new slot.
- Preserved local `fwagent_api.py` (`b9ab011f...`) and `fwglobals.py` (`0d49e0df...`).
- `fwwatchdog.py` remained `2d3f56f1...`.
- Final `fwagent.py`: `181a1e3c2f54d215964498b80bcce3b6d6bdfae3ffd5f6d1dc825a73cc5c581c`.
- `flexiwan-router`, `vpp`, `frr`: active.
- `MainPID=1455719`, `NRestarts=0`.
- OSPF: three neighbors Full.
- Peer probes to `10.100.0.7`, `10.100.0.13`, `10.100.0.17`: 0% loss.
- Management WebSocket established to `104.21.16.1:443`; log: `FwAgent: connected to flexiManage` at 15:40:17 UTC.
- `.versions.yaml` still reports `6.6.2`; no image-version rewrite.

## Rollback rehearsal

Executed before the final reapply:

- Full source restored from `source-before.tar.gz`; 644 files.
- Package reinstalled as `flexiwan-agent 6.6.7-1`.
- `fwagent.py` restored to `8776e2a6...`; `fwwatchdog.py` remained `2d3f56f1...`.
- Services active; three OSPF neighbors Full.
- Management reconnected; log `FwAgent: connected to flexiManage` at 15:39:18 UTC.
- The canary was then reapplied and verified again at 15:39:42 UTC.

A transient DNS resolution failure occurred during the first post-restart reconnect; it resolved without configuration changes and was not caused by the source file replacement.

## Evidence

Jump-host retained reports:

`/home/boler/projects/flexiEdge-debian13/.work/x1-667-2-canary-20261209T153156Z/`

- `preflight-dataplane.txt`
- `apply-ok.txt`
- `rollback-ok.txt`
- `post-apply-connectivity.txt`
- `final-acceptance.txt`
- package logs, source hashes, baseline metadata

A 24-hour read-only soak job (`x1-soak-24h`, every 30 minutes, 48 runs) probed the device and emitted only state changes or unhealthy results; it does not write to X-1. The window was **interrupted after 10/48 checks** when the management cable was moved to X-2; both X-1 soak jobs were paused. No completed 24-hour observation is claimed for X-1.

## Scope

- No full-OS reinstall.
- No production database/Redis change.
- No other device was touched.
- The production `production_ready` gate remains false; this is a component canary on a 6.6.2 image.
