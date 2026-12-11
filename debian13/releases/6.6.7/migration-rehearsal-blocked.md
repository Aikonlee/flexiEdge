# 6.6.6 → 6.6.7 migration rehearsal

Status: **QEMU FULL-OS PATH PASS — production NOT ACCEPTED**

No physical device, production database, or sealed release ISO was modified.

The stale-package payload was fixed by a fresh `6.6.7-2` build; the 6.6.6 QEMU baseline installs, and the destructive 6.6.7 full-OS migration plus 6.6.6 reinstall rollback both boot to the appliance login. Production signed APT publication and X-1/X-2 component canaries are complete. Clean-device APT verification, physical full-image acceptance and fleet rollout remain open.

## Artifacts

- 6.6.6 release ISO SHA-256: `9b2428133bb6752fd3bcf0405203b19ac8e7e565f21c1d8bbe2bab72bfefdf04`
- 6.6.7 release ISO SHA-256: `0c77406fa7008c3391caf47f2aba59d93b09a8fc62aebe5b401ff101eda3c380`
- Staged agent package (historical): `flexiwan-agent_6.6.7-1_amd64.deb`
- Historical package SHA-256: `583d0d001371a80de4067b416b97160a976d4a826b12ca1c41c0ea7736eb095e`
- Rebuilt package: `flexiwan-agent_6.6.7-2_amd64.deb`
- Rebuilt package SHA-256: `b0881bbe94f8eccd681c31fa1305d92a94ab11448e83d27aec8c2bfac55871d6`

## 1. Staged package test — PASS (offline, no device)

Using the extracted 6.6.6 target rootfs in a disposable chroot:

- Baseline `.versions.yaml`: device/router/agent `6.6.6`, VPP `26.02-rc0`, FRR `10.3`
- Baseline `fwagent.py` SHA-256: `8776e2a6b9b97d74a3f5bc22bc4a1225bc795e8058bfe0a3d5858a0d8bae4f64`
- Baseline `fwwatchdog.py` SHA-256: `95a5a03b23625a153d5aff6b45cb671018568a09ab7055bd3017e73915f40938`
- `dpkg -i flexiwan-agent_6.6.7-1_amd64.deb` succeeded and registered `flexiwan-agent 6.6.7-1`
- After install, `.versions.yaml` still reported `6.6.6`; `fwagent.py` remained `8776e2a6...`
- `dpkg -r flexiwan-agent` succeeded; package is no longer registered and the source hashes remained the same.

Conclusion: the package is **staged/non-activating**. Installing it does not migrate the source-installed agent.

## 2. Package payload mismatch — HISTORICAL BLOCKER (fixed by 6.6.7-2)

The staged 6.6.7-1 package payload did **not** match the 6.6.7 ISO source:

- Package payload `usr/lib/flexiwan-agent-6.6.7-1/fwagent.py`: `8776e2a6b9b97d74a3f5bc22bc4a1225bc795e8058bfe0a3d5858a0d8bae4f64`
- 6.6.6 source `fwagent.py`: same `8776e2a6...`
- 6.6.7 ISO source `fwagent.py`: `181a1e3c2f54d215964498b80bcce3b6d6bdfae3ffd5f6d1dc825a73cc5c581c`
- `fwwatchdog.py`: package payload and 6.6.7 ISO both `2d3f56f18d95ee73470f1f5145630412d48f273a73cfe3662a782c6e8bb5d138`

The package is therefore stale for `fwagent.py` even though its `Version` field is `6.6.7-1`. A future activation step based on this package would install the older agent file.

## 3. QEMU 6.6.6 baseline — PASS

The 6.6.6 release ISO installed unattended to a 20 GiB qcow2 and the installed disk booted to the appliance login.

- Harness: `debian13/scripts/test-iso-qemu-unattended.sh`
- Release ISO SHA-256: `9b2428133bb6752fd3bcf0405203b19ac8e7e565f21c1d8bbe2bab72bfefdf04`
- Test ISO SHA-256: `cb727eb0d8d65756c654836d55fb77e0424ed0a118639623c7856cfe50d901a6`
- Disposable work dir: `/tmp/qemu666-unattended-20261209`
- Installed qcow2 grew to `2606891008` bytes
- Install serial marker: `Rebooting`
- Installed-boot marker: `flexiwan-router login:`
- Installed system `GNU GRUB  version 2.12-9+deb13u4`, kernel `6.12.118+deb13-amd64`

Read-only installed filesystem:

- `.versions.yaml`: device/router/agent `6.6.6`, VPP `26.02-rc0`, FRR `10.3`
- build-info: `flexiedge_version=6.6.6`, `production_ready=false`, `build_status=pre-build input inventory`
- `fwagent.py`: `8776e2a6b9b97d74a3f5bc22bc4a1225bc795e8058bfe0a3d5858a0d8bae4f64`
- `fwwatchdog.py`: `95a5a03b23625a153d5aff6b45cb671018568a09ab7055bd3017e73915f40938`

The earlier header-only QEMU failure was a test-ISO/GRUB-root issue, not a defective 6.6.6 release ISO. No migration step was executed on this baseline.

## 3a. QEMU full-OS migration and rollback — PASS

Harness: `debian13/scripts/qemu-full-os-migration.sh`

This is the destructive full-OS path on disposable clones, not package activation and not a real appliance.

- Original 6.6.6 baseline qcow2 SHA-256:
  `85e2a1304ce6eb205b1b7ecaca07ca1ff2e62bb1f29c86b6f728e3d2e79e9e6e`
- Baseline remained byte-for-byte unchanged.
- 6.6.6 test ISO SHA-256:
  `09d054497742af300f0e00aa4bc21bf585bcef3755e1608b91583d2064309d17`
- 6.6.7 test ISO SHA-256:
  `91d0822adc536527afa1cb56225338cebaaecd0400be372dbbaf175142db8b92`

Full-OS upgrade:

- Upgrade qcow2: `upgrade-6.6.7.qcow2`, 2,790,260,736 bytes
- Install marker: `Rebooting`
- Installed-disk marker: `flexiwan-router login:`
- `.versions.yaml`: device/router/agent `6.6.7`, VPP `26.02-rc0`, FRR `10.3`
- build-info: `flexiedge_version=6.6.7`, `production_ready=false`
- `fwagent.py`: `181a1e3c...`

Full-OS rollback:

- Rollback qcow2: `rollback-6.6.6.qcow2`, 2,805,137,408 bytes
- Install marker: `Rebooting`
- Installed-disk marker: `flexiwan-router login:`
- `.versions.yaml`: device/router/agent `6.6.6`, VPP `26.02-rc0`, FRR `10.3`
- `fwagent.py`: `8776e2a6...`

Evidence preserved at `.work/qemu-full-os-migration-20261209/` (including both qcow2 images, logs, test ISOs and `report.txt`). This proves the destructive full-ISO path and rollback by reinstall; it does not prove the staged-package activation path or real-device acceptance.

## 4. What remains

1. Rebuild `flexiwan-agent_6.6.7-1` from the exact current 6.6.7 rootfs, verify payload hashes and package metadata, and publish/sign it separately. **Package rebuild done as `6.6.7-2`; signed lab repository PASS; production publication remains.**
2. Define and review the activation path from a staged slot into `/opt/flexiwan/src/flexiagent`, including backup, rollback, version-file update, service restart and failure recovery. **Offline file-transaction prototype is pinned to `6.6.7-2` and tested against the actual 6.6.6 source tree; live service activation remains.**
3. Provide a known-good 6.6.6 QEMU disk or fix the 6.6.6 unattended test-ISO boot/launcher path. **Done — 6.6.6 install and installed-disk login verified.**
4. Then repeat: 6.6.6 baseline → package staging → activation → rollback → 6.6.7 boot verification, followed by destructive full-ISO reinstall and rollback if that is the supported deployment path. **Full-ISO migration and reinstall rollback PASS; live staged-package activation remains.**
5. Keep `production_ready=false` until the package provenance, activation, rollback and device-side acceptance are complete.

## Prior valid evidence

The 6.6.7 release ISO was separately installed to a blank qcow2 and booted to `flexiwan-router login:` with the expected 6.6.7 versions; see `verification-at-build.md`. That does not establish an in-place 6.6.6 migration.
