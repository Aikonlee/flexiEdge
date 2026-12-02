# Debian 13 component patch set for flexiEdge 6.6.3

Apply these patches only to the pinned upstream component commits:

| Component | Base commit | Patch head | Source branch |
| --- | --- | --- | --- |
| flexiagent | `0f20bbef29c7ff285b1e787ad605fc2926c6cefc` | `03a98f1711f953bb179f206f40184b57c12040d1` | `Aikonlee/flexiagent` `debian-13/6.6.3` |
| flexiRouterSB | `a2104f327ad78af3fc40aee1388cf259d94b8677` | `f794c7f5c1ed4cbc3e631f81e552d6338c207d24` | `Aikonlee/flexiRouterSB` `debian-13/6.6.3` |
| flexiRouterVPP | `4b0a9eba63cdf3216c2721d3bfbdb69ec292acf1` | `ab40f963af1ff0aaa513ecc62a9875becc8f07e8` | `Aikonlee/flexiRouterVPP` `fix/i211-uio-software-crypto-6.6.2` |

Each patch is the cumulative diff `base..head`; `git apply --check` was verified
against a clean checkout of the base commit for all three components.

`01-fetch-components.sh` checks out the bases and applies the patches. The VPP
build and rootfs scripts re-check the appropriate patches before packaging;
they fail on an unrecognized or dirty checkout instead of silently replacing
changes. Do not run a fetch against a locally modified checkout. The patch file
name carries the release version; `apply-component-patch.sh` reads
`FLEXI_PATCH_VERSION` (default `6.6.3`).

## What the 6.6.3 patch set carries

flexiagent (head `03a98f1`, 5 commits over base `0f20bbe`, 8 files):
- Rejects an `unknown input` reply (and other known unsuccessful, case-insensitive
  or `None` CLI output) from the VPP CLI instead of reporting the DHCP-detect
  write as success, and keeps a DHCP WAN IPv4-enabled inside VPP so DHCP
  OFFER/ACK are not dropped before tap-inject on VPP 26.02.
- `vpp_set_dhcp_detect` validates the VPP `sw_if_index` without rejecting index
  zero: 0 is `local0`, a valid unsigned VPP index, so the check is
  `0 <= index < 254*254` on a real `int` (not `bool`) instead of a falsy test.
  `None` fails with a missing-index message; `-1`, `0xffffffff`, values
  `>= 64516` and wrong types (str, bytes, float, list, bool, ...) fail safely
  with `invalid VPP WAN interface index` and no `TypeError`. Index 0 derives
  link-local `169.254.1.1/32`. Interface names that are `None`, non-str, empty,
  or contain whitespace/control characters are rejected; no alphanumeric policy.
  Regression tests: `tests/test_vpp_set_dhcp_detect.py`.
- Accepted agent file hash: `fwutils.py` sha256
  `7413445dc3080c31e012a613dd5419e8894105a9539164df9a8f5f050eea5e93`.

flexiRouterSB:
- Resolves the tap-inject TAP/link identity through the OSI netlink link lookup
  so PCI-to-TAP mapping survives VPP 26.02 changes, replacing the previous
  mapping path.

flexiRouterVPP:
- Exports the sideband symbols and adds the flexiWAN loopback API flags.
- Skips DPDK TX checksum offload for I211 when the interface has it disabled.
- Raises VPP and DPDK buffer headroom to 256 bytes.
- Skips the polling fallback for the generic UIO handle on I211.
- Fixes IPsec tunnel-protect RX for encapsulated L2 tunnels, with a GRE/TEB
  regression script under `test/`.
- Commits `src/scripts/.version` because the flexiEdge fetch scripts use
  tagless shallow checkouts where `git describe` cannot produce the hyphenated
  `26.02-rc0` version.

Earlier 6.6.1/6.6.2 fixes (recursive FIB cover resolution after a connected
path removal, sideband GRE device-class lookup, VPP 26.02 SA-add API) are
included in these diffs.

The Edge UI source is licensed and supplied separately through
`EDGEUI_SOURCE`. No credentials, tokens, or per-device Wi-Fi settings belong
in the patches, repository, or ISO.
