# Production APT publication — 6.6.7-2

> **Historical — superseded.** See the [6.6.7 milestone](MILESTONE-6.6.7.md) for the canonical artifact, gate decisions and production state.

Status: **PUBLISHED to production origin and public endpoint (2026-12-10)**

This proves the signed repository publication and a client-side download test. It does not make the image or component `production_ready`; device-side installation and the full release gates remain separate.

## Endpoint

- Public URL: `https://deb.opensource-opennetworking.org/current`
- Origin: `10.0.0.63` (`deb.opensource-opennetworking.org` in the management host's `/etc/hosts`)
- Signing VM: `instance-20261120-2119`, `aarch64`, `ubuntu@100.96.0.6`
- Webroot: `/var/www/flexiwan-apt`
- Signing key fingerprint: `9C855899E18B3020823AFDF1B0664CC7C45B00BD`
- GNUPGHOME: `/etc/flexiwan-apt/gnupg` (private, outside webroot; key material was not copied or exported)

## Release

- New release ID: `release-6.6.7-2-20261210T015005Z`
- Previous pointer: `releases/release-6.6.7-1-20261204T0720Z`
- `current` now points to `releases/release-6.6.7-2-20261210T015005Z`
- `InRelease` Date: `2026-12-10T01:50:09Z`
- `InRelease` Valid-Until: `2026-12-17T01:50:09Z`
- Public `InRelease` SHA-256: `7c809364619447a76666600865a12b10417dad674727dd485b74db79bd47aa58`
- Production `Packages` serves `flexiwan-agent 6.6.7-2`
- Package SHA-256: `b0881bbe94f8eccd681c31fa1305d92a94ab11448e83d27aec8c2bfac55871d6`
- Package payload `fwagent.py`: `181a1e3c2f54d215964498b80bcce3b6d6bdfae3ffd5f6d1dc825a73cc5c581c`
- The release includes the existing eight VPP dependency packages plus the new agent; the old agent entry is not in the new `Packages` index.

## Verification

- The publisher validated the package set and signatures with its internal checks.
- `gpgv` against the exported production public key: `Good signature from "flexiEdge Trixie APT Release (deb.opensource-opennetworking.org)"`.
- Public `curl` of `current/dists/trixie/InRelease` returned the new Date/Valid-Until.
- Public `Packages` returned `flexiwan-agent 6.6.7-2`.
- A disposable amd64 APT client, using only the temporary APT state and the production `signed-by` key, completed:
  - `apt-get update`
  - `apt-get download flexiwan-agent=6.6.7-2`
  - SHA256 check `b0881bbe...`
- No package was installed on that client.

## Rollback

- Recorded previous pointer: `releases/release-6.6.7-1-20261204T0720Z`
- Rollback command shape:
  ```bash
  python3 publish-apt-repo.py \
    --webroot /var/www/flexiwan-apt \
    --fingerprint 9C855899E18B3020823AFDF1B0664CC7C45B00BD \
    rollback release-6.6.7-1-20261204T0720Z
  ```
- The previous release expires `2026-12-11T07:19:33Z`. After that, rollback must republish the verified previous package set under a fresh release ID rather than selecting the expired metadata.
- Old release and pool objects are retained.

## Evidence

On the signing VM:

`/home/ubuntu/apt-release-staging/evidence-release-6.6.7-2-20261210T015005Z/`

Contains the pre-publication pointer, prior `InRelease`/`Packages`, publish log, `gpgv` result, agent entry and validity window.

## Residual gates

- Device-side APT installation/migration is not performed by this publication.
- The `/info/flexiwan-router/latest` metadata was updated to `6.6.7-2` / `2026-12-17T01:50:09Z`; production management now reports that deadline after the deployed poller fix.
- X-1/X-2 are still component-only on 6.6.2 images.
- `production_ready` remains `false`.
- The full-image physical-device install, fleet rollout and final release acceptance remain open.
