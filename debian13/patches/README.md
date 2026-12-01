# Debian 13 component patch set for flexiEdge 6.6.2

Apply these patches only to the pinned upstream component commits:

| Component | Base commit |
| --- | --- |
| flexiagent | `0f20bbef29c7ff285b1e787ad605fc2926c6cefc` |
| flexiRouterSB | `a2104f327ad78af3fc40aee1388cf259d94b8677` |
| flexiRouterVPP | `4b0a9eba63cdf3216c2721d3bfbdb69ec292acf1` |

`01-fetch-components.sh` checks out the bases and applies the patches. The VPP
build and rootfs scripts re-check the appropriate patches before packaging;
they fail on an unrecognized or dirty checkout instead of silently replacing
changes. Do not run a fetch against a locally modified checkout.

The Agent patch fixes the unsupported VPP 26.02 DHCP-detect CLI. It assigns a
unique link-local /32 to each DHCP WAN inside VPP so an unnumbered WAN can
receive DHCP responses through tap-inject. It rejects unknown CLI commands.
The target rootfs also requests broadcast DHCP replies until Linux gets a
lease. X-1 was validated through a full Agent stop/start, DHCP lease, route,
management WebSocket and stable VPP. A LAN forwarding or tunnel test still
requires separate end-to-end validation.

The Edge UI source is licensed and supplied separately through
`EDGEUI_SOURCE`. No credentials, tokens, or per-device Wi-Fi settings belong
in the patches, repository, or ISO.
