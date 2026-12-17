# flexiEdge 6.6.7 final13 — production release record

**PRODUCTION MILESTONE — FINAL13 CANONICAL.** See the authoritative
[6.6.7 milestone](MILESTONE-6.6.7.md) for GitHub assets and current APT metadata.

This record captures the final13 ISO digest, the regenerated embedded manifest,
component source pins, fleet acceptance evidence and the STUN disposition.
It does not rewrite the historical `manifest.build.json` or `verification-at-build.md`.

## Artifact

- Path on jump host: `/home/boler/projects/flexiEdge-debian13/dist/flexiEdge.trixie.6.6.7.final13.iso`
- Size: `806619136` bytes
- SHA-256: `4535b6ba9a6c0a8d3652a677b75e02092b0520411e7b47ff52f27461d5e24d8f`
- Sidecar: `flexiEdge.trixie.6.6.7.final13.iso.sha256`

## Embedded manifest

The candidate fields below are immutable build provenance. The separate
GitHub Release `manifest.json` records this embedded digest and provenance
alongside `production_ready=true` and `release_status=production`.

- File: `final13-manifest.json` (copy of the build manifest embedded as
  `/flexi/manifest.json` and `/etc/flexiwan/build-info.json`)
- SHA-256: `2c3358648d282fb16f4c4cf8e0d7756fa40533bb1f0dcdb9d1afffb4ebd4c3a9`
- `flexiedge_version`: `6.6.7`
- `release_status`: `candidate`
- `production_ready`: `false`
- `build_status`: `final13 lab candidate built from aligned local component checkouts; fresh manifest snapshot`
- `build_root_matches_publish_worktree`: `false` (the build root is the
  dedicated jump-host build tree; source pins below are the exact component
  checkouts used for final13)

## Component source pins (final13)

| Repository | Commit |
|---|---|
| flexiagent | `764776e3c193514c1eac07304b4d78244e630d72` |
| flexiRouter | `a5097c1a09b914eaf5ee5a3c7d6c1b31b26df5f9` |
| flexiRouterVPP | `ab40f963af1ff0aaa513ecc62a9875becc8f07e8` |
| flexiRouterSB | `f794c7f5c1ed4cbc3e631f81e552d6338c207d24` |
| flexiWANCharts | `acc9f21abc1f09792f5a927254004de556f1e1d0` |

The final13 image contains the reviewed STUN fix in
`flexiagent/fwstun.py` with SHA-256
`4055d117303f88b5c204f4c1f14f6f241628a40978ff657eaa799c8b185f4541`.

## Fleet acceptance — 2026-12-15/16 UTC

All four devices were freshly installed from the final13 recovery payload.
The four recovery payload files matched final13 stage digests before install.

| Device | WAN | router/agent | OSPF Full | SA Protect | Overlay ping |
|---|---|---|---|---|---|
| X-1 | 192.168.100.157 | 6.6.7 / 6.6.7 | 3 | 3 | `.7/.13/.15/.17` 0% loss |
| X-2 | 192.168.100.113 | 6.6.7 / 6.6.7 | 3 | 3 | `.6/.9/.15` 0% loss |
| X-3 | 192.168.100.175 | 6.6.7 / 6.6.7 | 3 | 3 | `.8/.10/.12` 0% loss |
| X-4 | 192.168.100.171 | 6.6.7 / 6.6.7 | 3 | 3 | `.11/.14/.16` 0% loss |

- Management tunnel status: `2 up`, `3 up`, `4 up`, `5 up`, `6 up`, `7 up`.
- `flexiwan-router` and `vpp` were active on all four devices.
- Each device was rechecked after `systemctl restart flexiwan-router`; the
  same 3 OSPF Full neighbors, 3 Protect SAs, 0% loss probes and 6/6 management
  tunnel status persisted.
- X-3 serial recovery was used before its final13 reinstall; after install
  X-3 was restored to static WAN `192.168.100.175`.

## Production APT / GPG evidence (Gate 4)

Historical snapshot of the public production endpoint verified 2026-12-16 UTC:

- Endpoint: `https://deb.opensource-opennetworking.org/current`
- `InRelease` Date: `Sat, 12 Dec 2026 04:01:17 GMT`
- `InRelease` Valid-Until: `Sat, 19 Dec 2026 04:01:17 GMT`
- Signing key fingerprint recorded in production publication evidence:
  `9C855899E18B3020823AFDF1B0664CC7C45B00BD`
- `Packages` exposes `flexiwan-agent 6.6.7-2` and `flexiwan-router 6.6.7`
- `/info/flexiwan-router/latest` reports device `6.6.7`, agent `6.6.7-2`,
  router `6.6.7`, deadline `2026-12-17T01:50:09Z`
- Automatic device upgrade dispatch remains disabled by code-level freeze.

## STUN residual warning (Gate 5)

See `stun-disposition.md`. The residual STUN warning is documented as
non-blocking for final13; no dataplane failure was observed.

## Gate closure

[Gates 1–6 are closed](production-release.md#gate-closure). The independent
[Gate 2 rebuild](gate2-verification.md) passed payload equivalence without
a byte-identical rebuild claim. Gate 6 records the release owner's approval
of sealed final13. Automatic device upgrades remain disabled.
