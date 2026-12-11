# flexiEdge 6.6.7 release gates

As of 2026-12-11 01:22 UTC.

`production_ready` is still `false`. This file is the release checklist; it
does not authorize any device, database, signing or fleet change.

## P0 — production acceptance

- [ ] X-1/X-2 continuous 24-hour soak reaches 48/48 and the final checks pass.
- [ ] Explain the single transient SSH probe gap before closing the soak.
- [ ] Device-side GPG verification of the signed production APT repository.
- [ ] A clean-device installation from the production APT repository, with rollback.
- [ ] Physical appliance full-image ISO install, boot, dataplane and rollback.
- [ ] Wave-2 target selection and approval; X-3/X-4 not yet accepted.
- [ ] Final release acceptance; only then may `production_ready` change.

Current soak state:

- Window started `2026-12-10T01:16Z`.
- `x1-lan-soak-24h` and `x2-lan-soak-24h`: 48/48 scheduled checks completed.
- Final closeout ran at `2026-12-11T02:11Z`; the 48/48 logs and final
  read-only state are HEALTHY.
- X-1: `pid=1455719`, `nrestarts=0`, OSPF Full 3, management socket 1.
- X-2: `pid=3146956`, `nrestarts=0`, OSPF Full 3, management socket 1.
- One transient `UNAVAILABLE` SSH probe was recorded at
  `2026-12-10T23:29Z`; the next probe at `2026-12-11T00:00Z` was HEALTHY.
  This is the only gap; it must be explained before final acceptance.

## P1 — release automation

- [x] Install/register self-hosted runner `flexiedge-build` (x86_64, sudo,
      Debian build dependencies).
- [x] Install/register self-hosted runner `flexiedge-signing` (arm64 signing VM,
      local keyring; no GitHub key secret).
- [x] Install/register self-hosted runner `flexiedge-lab` (jump host, SSH
      allowlist, no embedded credentials).
- [x] Create GitHub Environments `flexiedge-candidate`,
      `flexiedge-signing`, `flexiedge-lab-canary` with required reviewers.
- [ ] Run `release-candidate.yml` and retain its artifact digest.
- [ ] Run `sign-and-publish.yml` against a non-production release first.
- [ ] Decide whether device apply/rollback stays manual or is implemented behind
      the existing fail-closed gate.

## P1 — CI and policy

- [ ] Resolve the flexiManage backend dependency-audit failure
      (`37 vulnerabilities: 1 low, 32 moderate, 4 critical`).
- [ ] Approve or reject the 6.6.5 global `no-tx-checksum-offload` policy.
- [ ] Approve or reject the watchdog disconnect-bypass policy.

## P2 — release record

- [ ] Confirm `component-release.json` pending fields match the final evidence.
- [ ] Reconcile stale references to `6.6.7-1` and old canary status.
- [ ] Record final ISO, package, APT `InRelease`, manifest and artifact hashes.
- [ ] Keep the sealed ISO files unchanged; test only disposable copies.
