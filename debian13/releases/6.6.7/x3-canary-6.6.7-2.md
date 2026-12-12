# X-3 component canary — flexiwan-agent 6.6.7-2

Status: **PASS (component-only, no image reinstall)**

Target: X-3
- UUID: `65E0F9EA-A570-4E3D-AB97-A1CAF1909123`
- Management/LAN SSH: `192.168.3.1` from the jump host
- Image version: `6.6.3`
- Pre-change package: `flexiwan-agent 6.6.7-1`
- Pre-change source: `fwagent.py=8776e2a6...`, `fwwatchdog.py=2d3f56f1...`
- Pre-change services: `flexiwan-router`, `vpp`, `frr` active
- Pre-change OSPF: three neighbors Full
- Pre-change peer probes: `10.100.0.6`, `10.100.0.12`, `10.100.0.16`, 0% loss

This is not a 6.6.7 image installation. X-3 remains a 6.6.3 image with the agent component updated.

## Backup

Root-owned staging on the device:

`/root/x3-667-2-upgrade-20261212T024011Z/`

- Full source tar: `flexiagent-before.tar.gz`
  - SHA-256: `f8762f748c7d866b0164059d1b3d8d221c6d913ed6dbb83ecbb03e86205954cd`
- Pre-change `fwagent.py` copy:
  - SHA-256: `8776e2a6b9b97d74a3f5bc22bc4a1225bc795e8058bfe0a3d5858a0d8bae4f64`
- Staged package: `flexiwan-agent_6.6.7-2_amd64.deb`
  - SHA-256: `b0881bbe94f8eccd681c31fa1305d92a94ab11448e83d27aec8c2bfac55871d6`

## Apply

- Downloaded the package from the production signed APT path and verified its SHA-256 before installation.
- Installed `flexiwan-agent 6.6.7-2`; the package registered over `6.6.7-1`.
- Activated only the reviewed `fwagent.py` from `/usr/lib/flexiwan-agent-6.6.7-2/`.
- Preserved local `fwagent_api.py`, `fwglobals.py` and `fwwatchdog.py`.
- Final `fwagent.py`:
  `181a1e3c2f54d215964498b80bcce3b6d6bdfae3ffd5f6d1dc825a73cc5c581c`.
- `fwwatchdog.py` remained:
  `2d3f56f18d95ee73470f1f5145630412d48f273a73cfe3662a782c6e8bb5d138`.
- `flexiwan-router`, `vpp`, `frr`: active.
- `flexiwan-router` `MainPID=2421035`, `NRestarts=0`.
- OSPF: three neighbors Full.
- Peer probes to `10.100.0.6`, `10.100.0.12`, `10.100.0.16`: 0% loss.
- Management record: connected/running; all six management tunnels remained `status=up` with both endpoint config flags true.
- `.versions.yaml` still reports `6.6.3`; no image-version rewrite.

## Scope and rollback

- The source backup and old `fwagent.py` are retained in the root-owned staging directory.
- Rollback restores `flexiagent-before.tar.gz` and the old source file, then restarts only `flexiwan-router`.
- Package rollback to `6.6.7-1` was not executed because the old package artifact is not present on X-3; the source rollback is the exercised rollback scope. This is a partial package-rollback result.
- No full-OS reinstall, database write, tunnel-key rotation or other device was changed by this canary.
- `production_ready` remains false.
