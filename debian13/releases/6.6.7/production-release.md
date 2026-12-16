# flexiEdge 6.6.7 final13 — production release switch

**Release decision: final13 is selected as the 6.6.7 production release artifact.**

This release record closes the Gate 1–6 flow for the sealed final13 ISO. The
sealed ISO and its embedded manifest are immutable; the embedded manifest
retains `production_ready=false` for provenance. This production release
record is the release-channel decision and does not rewrite the sealed ISO.

## Artifact

- ISO: `flexiEdge.trixie.6.6.7.final13.iso`
- Size: `806619136` bytes
- SHA-256: `4535b6ba9a6c0a8d3652a677b75e02092b0520411e7b47ff52f27461d5e24d8f`
- Embedded manifest SHA-256: `2c3358648d282fb16f4c4cf8e0d7756fa40533bb1f0dcdb9d1afffb4ebd4c3a9`
- Release tag: `6.6.7-production`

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
- **Gate 6** — production release switch executed by release-owner decision
  recorded here and by tag `6.6.7-production`.

## Production state

- Automatic device upgrade dispatch remains disabled by code-level freeze.
- The APT production release currently serves `flexiwan-agent 6.6.7-2` and
  `flexiwan-router 6.6.7`; its next metadata validity renewal is a separate
  routine signing task before the current `Valid-Until` window expires.
- No device data migration or production database change was performed in
  this release switch.
