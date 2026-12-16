# GitHub release orchestration

GitHub-hosted `ubuntu-latest` runners run syntax checks and Python unit tests only.
The release-candidate workflow runs on the dedicated self-hosted build runner;
ordinary pushes and pull requests do not invoke it. Pushing a release tag
(`v<version>` or a bare `<version>` such as `6.6.7`) runs the candidate build and
publishes the verified ISO assets to a GitHub Release for that tag. Manual
`workflow_dispatch` builds remain build-only and do not publish a release.

## Tag-triggered release

- Tag `v6.6.7` (or `6.6.7`) builds version `6.6.7`; the leading `v` is stripped.
- The build job materializes `components.lock.json` pins for 6.6.7 and verifies
  the final13 manifest before phase 02.
- The publish job downloads the `flexiedge-candidate-<version>` artifact, verifies
  `SHA256SUMS`, and creates/updates the GitHub Release for the tag with the ISO,
  ISO `.sha256`, manifest and `SHA256SUMS`.
- This publishes the ISO release assets only; APT signing and production APT
  pointer changes remain on the separate signing workflow.

## Required runner labels and environments

- Build runner: `linux`, `x64`, `flexiedge-build` (tag-triggered ISO builds run
  automatically on this runner; no GitHub Environment approval gate is used for
  the ISO artifact build/publish job).
- Signing runner: `linux`, `arm64`, `flexiedge-signing`, environment
  `flexiedge-signing` with required reviewers.
- Lab runner: `linux`, `x64`, `flexiedge-lab`, environment
  `flexiedge-lab-canary` with required reviewers.

Configure required reviewers on each GitHub Environment. GitHub should not be
given a private GPG key, passphrase, signing token, or device credential.

## Signing and production boundaries

The signing runner must configure these local variables without placing values
in workflow inputs or GitHub secrets:

- `FLEXIEDGE_APT_GNUPGHOME`: dedicated private local GPG home.
- `FLEXIEDGE_APT_FINGERPRINT`: independently verified full signing fingerprint.
- `FLEXIEDGE_APT_WEBROOT`: local publisher-owned APT webroot.

The private key stays on the signing VM. The signing workflow publishes only
the `.deb` files explicitly found in the downloaded candidate artifact and
verifies the APT `InRelease` plus `current` pointer afterward.

## Candidate artifacts

The candidate artifact is
`flexiedge-candidate-<version>` and contains the Trixie ISO, ISO `.sha256`,
`.work/manifest.json` as `manifest.json`, the verified agent and VPP package
set under `packages/`, and a snapshot `SHA256SUMS`.
Versions are immutable and must match the Debian-safe syntax enforced by the
workflows. Checksums are verified by `sha256sum --strict` before publication.

## Lab canary

The lab runner must configure `FLEXIEDGE_LAB_SSH_CONFIG` for a local, credential-
free SSH configuration and `FLEXIEDGE_LAB_ALLOWLIST` with exact named lab targets.
The script expects an SSH alias `flexiedge-lab-<device>`. Preflight is read-only.
Apply requires `confirm: APPLY` and rollback requires `confirm: ROLLBACK`;
this implementation deliberately refuses all actual device writes.

## Manual prerequisites and limitations

- The build runner needs privileged `sudo -n` access and the full Debian 13 build
  inputs required by `debian13/scripts/build-all.sh`.
- The full candidate build also requires `EDGEUI_SOURCE`; the workflow has a
  lab-runner default and accepts an explicit `edgeui_source` input. Production
  builds must pin an immutable source path, not a mutable working directory.
- The candidate build requires a reviewed VPP `.deb` cache; the workflow stages
  it from `vpp_package_cache` (default: the lab runner's
  `cache/packages`). The cache is not built by this workflow.
- Package-only candidates are not automatically supported; the agent package builder
  requires a reviewed Phase 02 rootfs and independently recorded source digest. The
  candidate workflow derives a build-local digest for the package it creates; that is
  not a substitute for the independently recorded digest required at release acceptance.
- Production APT publication and ISO signing require the signing runner and the
  approved GitHub Environment.
- Device apply/rollback is not implemented by this repository orchestration and
  must remain a separate manually reviewed console or automation change.
- Ordinary push and pull-request workflows never publish APT packages or write to
  devices.
