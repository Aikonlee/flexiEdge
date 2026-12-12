# 6.6.7 VPP boot-order fix

Built 2026-12-12 after the physical X-1 full-image install exposed a first-boot
VPP/TAP defect.

## Change

The previous target rootfs deliberately disabled `vpp.service` and started the
agent without any VPP dependency. On a fresh appliance the agent could start
before VPP existed and never create the `vpp1`/`vpp2` host taps.

The image now:

- enables `vpp.service` in the target rootfs; and
- gives `flexiwan-router.service` an explicit `Wants=vpp.service` /
  `After=vpp.service` dependency.

The agent still owns router configuration and recovery; VPP is booted first so
the first-boot agent has a dataplane socket.

## Artifact

- ISO: `dist/flexiEdge.trixie.6.6.7.iso`
- SHA-256: `bc6bd5a8744bfa6cd6816320d8154671175b7c971c113f771360c69b7db31098`
- Size: 770M
- Previous ISO retained at
  `.backups/pre-vppfix-20261212T141224Z/flexiEdge.trixie.6.6.7.iso`

## Rootfs verification

- `etc/systemd/system/flexiwan-router.service` contains:
  `After=network-online.target vpp.service`
- `multi-user.target.wants/vpp.service` exists
- `multi-user.target.wants/flexiwan-router.service` exists
- `etc/flexiwan/agent/.versions.yaml` reports `device/router/agent: 6.6.7`,
  `vpp: 26.02-rc0`, `frr: 10.3`

## Remaining gates

- Full QEMU install + reboot and physical device install still required.
- X-1 currently runs the earlier ISO and needs the repaired image.
- `production_ready=false`; no final fleet acceptance yet.
