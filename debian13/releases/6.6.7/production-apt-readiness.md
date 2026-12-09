# Production APT readiness — 6.6.7-2

Status: **PREPARED / BLOCKED on production signing and release authorization**

Audit time: 2026-12-09 UTC

## Current production endpoint

- URL: `https://deb.opensource-opennetworking.org/current`
- DNS: Cloudflare addresses (`172.67.145.252`, `104.21.47.87`)
- `InRelease`: HTTP 200, `cf-cache-status: DYNAMIC`
- `InRelease` SHA-256: `83b0dcd5db2af8ee09e3ef86a645e7aab0fa1e442fd93b563cd50bc5eccd2e27`
- Signing key: `9C85 5899 E18B 3020 823A FDF1 B066 4CC7 C45B 00BD`
- Public key SHA-256: `1f07a7c38fff1fd781c9be9ab07a2f0e61f69b0117e5fdbb87245d4992b786f3`
- `gpgv`: `Good signature from "flexiEdge Trixie APT Release (deb.opensource-opennetworking.org)"`
- Release `Date`: `2026-12-04T07:19:33Z`
- Release `Valid-Until`: `2026-12-11T07:19:33Z` — renewal is time-critical

Current production `Packages` serves:

- `flexiwan-agent 6.6.7-1`
- SHA-256: `583d0d001371a80de4067b416b97160a976d4a826b12ca1c41c0ea7736eb095e`

It does **not** serve `6.6.7-2`.

## X-1 observation

X-1 has no flexiwan APT source configured. Its current `flexiwan-agent 6.6.7-2` was installed from the reviewed staging package, so the production repository is not an X-1 update path yet.

## Missing inputs

1. Production signing private key for fingerprint `9C855899E18B3020823AFDF1B0664CC7C45B00BD`, in a dedicated owner-only GNUPGHOME outside the webroot.
2. Authorized production webroot/publishing account and exact target path.
3. Explicit approval for a production release ID and `current` cutover.
4. Confirmation of the release `Valid-Until` window and Cloudflare `/current/*` cache bypass.
5. A disposable APT client test using the production-signed index, not the lab key.

## Required publication sequence after authorization

1. Copy the exact `6.6.7-2` package and record its SHA-256.
2. Publish under a new release ID with `publish-apt-repo.py` and the production signer.
3. Validate `InRelease`/`Release.gpg`, signed `Packages`, exact package filename/size/hash, and architecture.
4. Run `apt-get update` and a package-only install in a disposable root; verify live service activation separately.
5. Atomically select `current`; verify from a second client and read back the exact release ID.
6. Keep the old release available for rollback until the accepted canary window ends.

This is not done by the current step. The signed `6.6.7-2` lab repository under `.work/apt-lab-6.6.7-2/` is isolated and is not a production trust root.
