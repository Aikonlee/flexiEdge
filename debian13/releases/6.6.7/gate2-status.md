# flexiEdge 6.6.7 final13 — Gate 2 reproducibility status

> **Historical — superseded.** See the [6.6.7 milestone](MILESTONE-6.6.7.md) for the canonical artifact, gate decisions and production state.

Status: **OPEN — rebuild not executed; code/input reconciliation required.**

Hermes reviewed the external agent (codex) Gate 2 audit and the sealed final13
artifact. No rebuild was claimed and the final13 ISO was not rewritten.

## Codex review finding

The uncommitted build-script patch in the isolated release worktree does not
reconcile exactly with the final13 manifest pins:

| Component | Script pin | final13 sealed pin | Result |
|---|---|---|---|
| flexiagent | `764776e3c193514c1eac07304b4d78244e630d72` | `764776e3c193514c1eac07304b4d78244e630d72` | match |
| flexiRouter | `a5097c1a09b914eaf5ee5a3c7d6c1b31b26df5f9` | `a5097c1a09b914eaf5ee5a3c7d6c1b31b26df5f9` | match |
| flexiRouterVPP | `4b0a9eba…` (base) | `ab40f963af1ff0aaa513ecc62a9875becc8f07e8` | mismatch |
| flexiRouterSB | `a2104f32…` (base) | `f794c7f5c1ed4cbc3e631f81e552d6338c207d24` | mismatch |
| flexiWANCharts | `acc9f21abc1f09792f5a927254004de556f1e1d0` | `acc9f21abc1f09792f5a927254004de556f1e1d0` | match |

The script's `FINAL13_PINS` inherits the historical base commits for
flexiRouterVPP and flexiRouterSB, while final13 was built from the patched
heads `ab40f963` and `f794c7f5`. The script pin table must be corrected and
reviewed before any formal rebuild.

## Reproducibility decision

Hermes accepts **payload-equivalence verification** as the strongest
verifiable Gate 2 target for the current pipeline, because the build tooling
injects a fresh timestamp, uses live Debian package inputs, and creates
non-deterministic SquashFS/FAT/GPT metadata. Byte-identical ISO reconstruction
is not a claim made by this release.

The required Gate 2 evidence is an independent rebuild from a reviewed
publication commit that proves:

- exact five component HEADs and clean trees;
- exact eight cached VPP dependency package hashes;
- installer/target filesystem payload equivalence against final13;
- manifest comparison with an explicit allowlist for `generated_at` and other
  documented metadata fields;
- matching kernel, initramfs, boot configuration, build-info, and agent
  payload.

## Blocking prerequisites

1. Correct the `FINAL13_PINS` mismatch for flexiRouterVPP and flexiRouterSB and
   commit the reviewed publication inputs.
2. Provide the five clean component checkouts and the eight exact cached
   packages to the rebuild workspace.
3. Preserve both images and record the payload-equivalence comparison.
4. Keep `production_ready=false` until Gate 2 and the remaining gates close.

Gate 4 production APT/GPG was independently verified on 2026-12-16 UTC:
`gpgv` returned `Good signature from "flexiEdge Trixie APT Release
(deb.opensource-opennetworking.org)"` for key fingerprint
`9C855899E18B3020823AFDF1B0664CC7C45B00BD`; the signature is valid and the
public `Packages` index exposes `flexiwan-agent 6.6.7-2` and
`flexiwan-router 6.6.7`.
