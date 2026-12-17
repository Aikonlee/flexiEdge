# flexiEdge 6.6.7 final13 — production release switch

**Sealed final13 is the canonical production ISO.** The
[6.6.7 milestone](MILESTONE-6.6.7.md) is authoritative for asset digests,
tag alignment, current APT validity and rollout policy.

GitHub Release `v6.6.7` uses the unchanged `flexiEdge.trixie.6.6.7.final13.iso`
as `flexiEdge.trixie.6.6.7.iso` with its matching checksum sidecar.
The release-channel `manifest.json` records `production_ready=true` and
`release_status=production` and identifies the immutable embedded manifest
by SHA-256. Its embedded `production_ready=false` remains build provenance.

## Gate closure

- **Gate 1** — final13 ISO digest, manifest, component pins, 4-device acceptance,
  STUN disposition and Gate 2/Gate 4 evidence committed to the publication
  repository main (`592ee3b`, `5b53b5d`, `ae29295`, `2d79914`).
- **Gate 2** — independent rebuild from reviewed publication commit `ae29295`
  passed payload-equivalence verification (`97ecb27b…` ISO, `d21f334d…`
  manifest); five component pins and eight VPP package hashes match final13
  exactly; only allowlisted generated differences remain. See
  `gate2-verification.md`.
- **Gate 3** — all four devices X-1/X-2/X-3/X-4 were freshly installed from
  final13 and re-verified after `flexiwan-router` restart: 6/6 management
  tunnels up, 3 OSPF Full neighbors each, 3 IPsec `tunnel Protect` SAs each,
  and 0% loss all overlay probes.
- **Gate 4** — production APT signed publication verified 2026-12-16 UTC:
  `gpgv` `Good signature` for key
  `9C855899E18B3020823AFDF1B0664CC7C45B00BD`; public `Packages` exposes
  `flexiwan-agent 6.6.7-2` and `flexiwan-router 6.6.7`; metadata reports
  device `6.6.7`, agent `6.6.7-2`, router `6.6.7`.
- **Gate 5** — STUN residual warning documented and waived as non-blocking in
  `stun-disposition.md`; fixed `fwstun.py` is present in final13.
- **Gate 6** — the release owner approved final13 for production.
  Both `v6.6.7` and `6.6.7-production` are to point to the final publication
  documentation commit. No rebuild is authorized for this milestone.

Automatic device upgrades remain disabled pending rollout policy. No device
data migration or production database change was performed in this switch.
