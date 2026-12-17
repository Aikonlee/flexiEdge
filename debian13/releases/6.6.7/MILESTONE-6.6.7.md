# flexiEdge 6.6.7

**PRODUCTION MILESTONE — FINAL13 CANONICAL**

This is the authoritative publication record. [Gates 1–6 are closed](production-release.md#gate-closure).

## GitHub Release `v6.6.7`

The sealed final13 ISO
([`flexiEdge.trixie.6.6.7.final13.iso`](flexiEdge.trixie.6.6.7.final13.iso.sha256), 806619136 bytes) is published under
the standard asset name with unchanged bytes.

| Release asset | SHA-256 |
|---|---|
| `flexiEdge.trixie.6.6.7.iso` | `4535b6ba9a6c0a8d3652a677b75e02092b0520411e7b47ff52f27461d5e24d8f` |
| `flexiEdge.trixie.6.6.7.iso.sha256` | `77d62f28d1db416b0a4f65957faa7dd62c8f4a81ee1d90ba8843c2ae1b3f229b` |
| `manifest.json` | `e00008d80d504320fb37bfe6b1b9d8366502fb88e3fcf62317fa3f4b668e1b34` |

Use the release sidecar for verification. The same-named checksum file in
this directory and `manifest.build.json` describe an earlier build.

The release-channel `manifest.json` declares `production_ready=true` and
`release_status=production`. It records the provenance and SHA-256 of the
[embedded manifest](final13-manifest.json),
`2c3358648d282fb16f4c4cf8e0d7756fa40533bb1f0dcdb9d1afffb4ebd4c3a9`.
Its sealed candidate fields, including `production_ready=false`, remain unchanged.

Both `v6.6.7` and `6.6.7-production` are to point to the final publication
documentation commit. **Do not rebuild v6.6.7 for this milestone.** Tag
alignment must avoid triggering the [candidate workflow](../../../.github/workflows/release-candidate.yml)
for `v6.6.7`; the push filter explicitly excludes both `!v6.6.7` and
`!6.6.7-production`.

## Build and acceptance

The [component lock](../../../components.lock.json) records the
release source commit `a2e878d0fd11443c51ad65cdd582d34b21b4dc0c`
and the five [final13 component revisions](final13-release.md#component-source-pins-final13).
The [Gate 2 rebuild](gate2-verification.md) matched all five pins and eight
VPP package hashes. It established payload equivalence without claiming
byte-identical reproduction.

[Fresh final13 installs on X-1, X-2, X-3 and X-4](final13-release.md)
passed with 6/6 management tunnels up, three OSPF Full neighbors and three
IPsec Protect SAs per device, and 0% overlay loss. The same results held
after router restart. The [STUN warning](stun-disposition.md) was waived
as non-blocking.

## Production APT and rollout

- Release `release-6.6.7-6-20261217T064706Z`
- Date `2026-12-17T06:47:10Z`, Valid-Until `2026-12-24T06:47:10Z`
- `flexiwan-agent 6.6.7-2`, `flexiwan-router 6.6.7`, VPP `26.02-rc0`
- Automatic renewal: signing VM `apt-metadata-renew.timer` runs daily at
  `03:30 UTC` and republishes with 168-hour validity when <= 3 days remain
  (current check: `remaining_seconds=601837`, no immediate publish).
- [Automatic device upgrades](metadata-and-upgrade-freeze.md) remain disabled
  (`AUTOMATIC_DEVICE_UPGRADE_ENABLED=false`) pending milestone rollout policy.
