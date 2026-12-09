# 6.6.6 → 6.6.7 migration rehearsal

Status: **BLOCKED / NOT ACCEPTED**

No physical device, production database, or sealed release ISO was modified.

## Artifacts

- 6.6.6 release ISO SHA-256: `9b2428133bb6752fd3bcf0405203b19ac8e7e565f21c1d8bbe2bab72bfefdf04`
- 6.6.7 release ISO SHA-256: `0c77406fa7008c3391caf47f2aba59d93b09a8fc62aebe5b401ff101eda3c380`
- Staged agent package: `flexiwan-agent_6.6.7-1_amd64.deb`
- Package SHA-256: `583d0d001371a80de4067b416b97160a976d4a826b12ca1c41c0ea7736eb095e`

## 1. Staged package test — PASS (offline, no device)

Using the extracted 6.6.6 target rootfs in a disposable chroot:

- Baseline `.versions.yaml`: device/router/agent `6.6.6`, VPP `26.02-rc0`, FRR `10.3`
- Baseline `fwagent.py` SHA-256: `8776e2a6b9b97d74a3f5bc22bc4a1225bc795e8058bfe0a3d5858a0d8bae4f64`
- Baseline `fwwatchdog.py` SHA-256: `95a5a03b23625a153d5aff6b45cb671018568a09ab7055bd3017e73915f40938`
- `dpkg -i flexiwan-agent_6.6.7-1_amd64.deb` succeeded and registered `flexiwan-agent 6.6.7-1`
- After install, `.versions.yaml` still reported `6.6.6`; `fwagent.py` remained `8776e2a6...`
- `dpkg -r flexiwan-agent` succeeded; package is no longer registered and the source hashes remained the same.

Conclusion: the package is **staged/non-activating**. Installing it does not migrate the source-installed agent.

## 2. Package payload mismatch — BLOCKER

The staged 6.6.7-1 package payload does **not** match the 6.6.7 ISO source:

- Package payload `usr/lib/flexiwan-agent-6.6.7-1/fwagent.py`: `8776e2a6b9b97d74a3f5bc22bc4a1225bc795e8058bfe0a3d5858a0d8bae4f64`
- 6.6.6 source `fwagent.py`: same `8776e2a6...`
- 6.6.7 ISO source `fwagent.py`: `181a1e3c2f54d215964498b80bcce3b6d6bdfae3ffd5f6d1dc825a73cc5c581c`
- `fwwatchdog.py`: package payload and 6.6.7 ISO both `2d3f56f18d95ee73470f1f5145630412d48f273a73cfe3662a782c6e8bb5d138`

The package is therefore stale for `fwagent.py` even though its `Version` field is `6.6.7-1`. A future activation step based on this package would install the older agent file.

## 3. QEMU 6.6.6 install — BLOCKED

An unattended 6.6.6 QEMU install was attempted with disposable test ISOs and a 20 GiB qcow2.

Result:

- QEMU reached the live system serial console.
- The target qcow2 remained header-only (~196 KiB).
- The installer did not write a root filesystem.
- The test-ISO boot path is not accepted; the 6.6.6 image has a different hidden El Torito/launcher behavior than the previously verified 6.6.7 test path.

This is a test-harness blocker, not evidence that the 6.6.6 ISO is bad or that an upgrade works. No full-ISO reinstall or rollback is claimed.

## 4. What remains

1. Rebuild `flexiwan-agent_6.6.7-1` from the exact current 6.6.7 rootfs, verify payload hashes and package metadata, and publish/sign it separately.
2. Define and review the activation path from a staged slot into `/opt/flexiwan/src/flexiagent`, including backup, rollback, version-file update, service restart and failure recovery.
3. Provide a known-good 6.6.6 QEMU disk or fix the 6.6.6 unattended test-ISO boot/launcher path.
4. Then repeat: 6.6.6 baseline → package staging → activation → rollback → 6.6.7 boot verification, followed by destructive full-ISO reinstall and rollback if that is the supported deployment path.
5. Keep `production_ready=false` until the package provenance, activation, rollback and device-side acceptance are complete.

## Prior valid evidence

The 6.6.7 release ISO was separately installed to a blank qcow2 and booted to `flexiwan-router login:` with the expected 6.6.7 versions; see `verification-at-build.md`. That does not establish an in-place 6.6.6 migration.
