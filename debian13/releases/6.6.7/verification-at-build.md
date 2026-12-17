# flexiEdge 6.6.7 build verification

> **Historical — superseded.** See the [6.6.7 milestone](MILESTONE-6.6.7.md) for the canonical artifact, gate decisions and production state.

Status: **candidate / NOT PRODUCTION READY**

## Artifact

- Release ISO: `dist/flexiEdge.trixie.6.6.7.iso`
- Size: 806,473,728 bytes
- SHA-256: `0c77406fa7008c3391caf47f2aba59d93b09a8fc62aebe5b401ff101eda3c380`
- Sidecar: `flexiEdge.trixie.6.6.7.iso.sha256` (same digest)

## Manifest

- Embedded `/flexi/manifest.json` and `/etc/flexiwan/build-info.json`
- SHA-256: `f2569297271937defeb7f6937e8671bafce794394d30ef82dae49939745c2f04`
- Byte-identical copy: `manifest.build.json`
- `flexiedge_version`: 6.6.7
- `release_status`: candidate
- `production_ready`: false
- `build_status`: component versions and source deltas recorded; production build not authorized
- `watchdog_policy`: forward_only_implemented_in_flexiagent_de770c8; release approval pending
- Recorded source deltas:
  - `flexiagent/fwagent.py` SHA-256 `181a1e3c2f54d215964498b80bcce3b6d6bdfae3ffd5f6d1dc825a73cc5c581c`
  - runtime server `https://manage.miwide.com:443`

## Root filesystem

- `target-rootfs.squashfs` SHA-256: `977f2deb76bf24f4e245b4980896b72f3bab3f1adcbcb552f63256d922901cb3`
- Embedded build-info SHA-256 matches the manifest digest above.
- Installed `fwwatchdog.py` SHA-256: `2d3f56f18d95ee73470f1f5145630412d48f273a73cfe3662a782c6e8bb5d138` (flexiagent `de770c8`)
- Installed `fwagent.py` SHA-256: `181a1e3c2f54d215964498b80bcce3b6d6bdfae3ffd5f6d1dc825a73cc5c581c`

## QEMU install verification

The release ISO itself was not modified. A disposable copy was made to select the serial installer and set:

`flexi_unattended=1 flexi_same_disk=1`

on the kernel command line.

- Test ISO: `/tmp/flexiEdge-667-unattended7.iso`
- Test ISO SHA-256: `6777471f54fce530e548757acae8dcb91d72decc1ee50e21f56efc3a1ab2c6d3`
- Install run: `/tmp/iso667-unattended-20261209T043359Z/`
- Install log SHA-256: `86ab6def174b13b4775955a9ccf53a48b2c516884117567618170356175d18fb`
- Installer: UEFI, serial, unattended, 20 GiB virtio disk, 4 GiB RAM, two virtio NICs
- Installer completed and rebooted: `QEMU_RC=0`; disk contains 2.43 GiB allocated
- Installed-system boot log SHA-256: `16bd9679f7a4c5ceb1ad9a7eb4358f0a777c083aa471881b42559c91b5a5f6de`
- Installed GRUB menu: `flexiEdge (Debian 13) GNU/Linux`, kernel `6.12.118+deb13-amd64`
- Installed root filesystem mounted read-only with qemu-nbd and inspected:
  - `.versions.yaml`: device 6.6.7, router 6.6.7, agent 6.6.7, vpp 26.02-rc0, frr 10.3
  - `/etc/flexiwan/build-info.json` SHA-256 `f2569297...` (matches manifest)
  - `fwwatchdog.py` and `fwagent.py` hashes match the values above
  - Boot reached `flexiwan-router login:`

## Not done / blockers

- `production_ready` remains **false**
- No physical appliance installation has been performed from this ISO
- X-1/X-2 component rollback rehearsals passed; X-2 restored the 642-file source tree and covered package reinstall
- Long soak, device-side signature verification, clean-device production APT installation/migration, and production rollout remain pending
- X-1 remains an existing source installation; no destructive ISO install was performed
