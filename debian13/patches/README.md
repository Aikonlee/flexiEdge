# Debian 13 component patch set for flexiEdge 6.6.5

This patch set is for the 6.6.5 candidate. Watchdog policy is pending and
production use is blocked. See [the watchdog policy report](../watchdog-policy.md).

| Component | Base commit | Patch head | Source branch |
| --- | --- | --- | --- |
| flexiagent | `0f20bbef29c7ff285b1e787ad605fc2926c6cefc` | `0854a1947cb6018cc3ded7c2c894955f3098998b` | `debian-13/6.6.4` |
| flexiRouterSB | `a2104f327ad78af3fc40aee1388cf259d94b8677` | `f794c7f5c1ed4cbc3e631f81e552d6338c207d24` | `debian-13/6.6.3` |
| flexiRouterVPP | `4b0a9eba63cdf3216c2721d3bfbdb69ec292acf1` | `ab40f963af1ff0aaa513ecc62a9875becc8f07e8` | `fix/i211-uio-software-crypto-6.6.2` |

Each export is the cumulative Git diff from the pinned base to the listed
head. Applying each export to its base reproduces the corresponding head tree.
The 6.6.5 sideband and VPP exports are byte-identical to their 6.6.4 exports.
`apply-component-patch.sh` uses `FLEXI_PATCH_VERSION`, defaulting to `6.6.5`.

The agent export adds the A08 DPDK netdev guard, A06 handling of absent
start-router parameters, C04 atomic mode-0600 netplan writers, and C06 Kea
configuration object handling. It also includes A10 watchdog characterization
tests. The publishing rootfs uses Kea DHCPv4 with the unit disabled by default
so the agent manages its lifecycle.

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
