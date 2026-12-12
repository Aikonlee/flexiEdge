# flexiwan-agent 6.6.7-2 component package

Status: **PUBLISHED TO PRODUCTION APT — component canary PASS; whole-device release NOT ACCEPTED**

This record closes the stale-package finding in `migration-rehearsal-blocked.md`. The package was rebuilt from the exact Phase 02 `target-rootfs`; it is not an image migration and does not activate itself.

## Build input

- Target rootfs: `.work/target-rootfs` on the jump host
- Phase 02 package-input SHA-256: `30cae3c8eed34de5c235f4077a04fbba61a6fe9fff28e586111d278c702513f7`
- Builder: `debian13/scripts/build-agent-deb.py`
- Package version: `6.6.7-2`

The source was not copied from the stale `6.6.7-1` package and the builder rejected any digest mismatch.

## Package

- File: `flexiwan-agent_6.6.7-2_amd64.deb`
- Size: `345300` bytes
- SHA-256: `b0881bbe94f8eccd681c31fa1305d92a94ab11448e83d27aec8c2bfac55871d6`
- Control: `Package: flexiwan-agent`, `Version: 6.6.7-2`, `Architecture: amd64`

Payload hashes:

- `usr/lib/flexiwan-agent-6.6.7-2/fwagent.py`:
  `181a1e3c2f54d215964498b80bcce3b6d6bdfae3ffd5f6d1dc825a73cc5c581c`
- `usr/lib/flexiwan-agent-6.6.7-2/fwwatchdog.py`:
  `2d3f56f18d95ee73470f1f5145630412d48f273a73cfe3662a782c6e8bb5d138`

`fwagent.py` now matches the 6.6.7 ISO source. The previous `6.6.7-1` package carried `8776e2a6...`, the 6.6.6 file.

## component.json

```json
{
  "architecture": "amd64",
  "package_version": "6.6.7-2",
  "phase_01_agent_commit": "de770c8f7071b4310ce06f9b880aad3b0f33ea44",
  "phase_02_input_sha256": "30cae3c8eed34de5c235f4077a04fbba61a6fe9fff28e586111d278c702513f7",
  "reference_embedded_agent": "de770c8f7071b4310ce06f9b880aad3b0f33ea44",
  "reference_release": "cfd260c3850b428269823c7f72eaa4c416573700"
}
```

## APT metadata (unsigned local staging only)

Generated with `dpkg-scanpackages` from the exact package; no signed repository was published.

`Packages` stanza:

```text
Package: flexiwan-agent
Version: 6.6.7-2
Architecture: amd64
Filename: pool/main/f/flexiwan-agent/flexiwan-agent_6.6.7-2_amd64.deb
Size: 345300
SHA256: b0881bbe94f8eccd681c31fa1305d92a94ab11448e83d27aec8c2bfac55871d6
Section: admin
Priority: optional
```

- `Packages` SHA-256: `407a7f5c1997a3753c47f8f3a9b6ef1d0fa95775bf27fe35fae6397c01767fe2`
- `Packages.gz` SHA-256: `1e91e76ebc2e4d07552dca0b87af02b0425aa8fba01abd0a3b59b5324d3482f9`

This metadata is not a signed APT release and must not be given to a device until a separately authorized repository publication exists.

## Signed APT lab publication (isolated, not production)

A disposable lab repository was published with a throwaway GPG key and
`publish-apt-repo.py`; this is not the production `deb.opensource-opennetworking.org`
repository and is not a device trust root.

- Webroot: `.work/apt-lab-6.6.7-2/webroot`
- Signing fingerprint: `0B0E941EF9425E5B83258B8A5DB1E25E289CBF3C`
- Release ID: `lab-667-2-20261209T144659Z`
- `InRelease` SHA-256: `7cddb720f3bc0db432e8a6e1278eb065b03c4fa3365accfe09b87d68cd101bd8`
- `Release` SHA-256: `80c7110891b541d3693306f061b3727cf7105bc9318719daed0c4aa403fffb87`
- `Release.gpg` SHA-256: `96e6a10df34ee3bfc9b40f5246465b377b98e7b7b60a63102abb31e2a3f45933`
- `Packages` SHA-256: `e300e8927f9764bb79ca5348733c59da9cfea4b89c5793b3fa9f75b6c7a34096`
- `gpgv` result: `Good signature from "flexiEdge Lab APT 6.6.7-2"`

The signed lab index points to the exact `6.6.7-2` package SHA-256 and was
successfully verified by `gpgv`. Production APT publication and production
device trust remain separate, unauthorized gates.

## Offline activation/rollback evidence

Using `debian13/scripts/component-activation.py` with the real package and a disposable `/tmp` root:

- `activate`: `activated`
- active `fwagent.py` SHA-256: `181a1e3c...`
- `rollback`: `rolled back`
- baseline after rollback: activated files absent

This proves the file transaction mechanics only. It is not device-side GPG verification, a service restart, a device rollout, or hardware acceptance.

The same activation/rollback was also run against a copy of the actual source tree extracted from the verified 6.6.6 installed qcow2 (owner `boler`, directory modes normalized to 755, disposable root mode 700):

- baseline `fwagent.py`: `8776e2a6b9b97d74a3f5bc22bc4a1225bc795e8058bfe0a3d5858a0d8bae4f64`
- after activation: `181a1e3c2f54d215964498b80bcce3b6d6bdfae3ffd5f6d1dc825a73cc5c581c`
- after rollback: `8776e2a6b9b97d74a3f5bc22bc4a1225bc795e8058bfe0a3d5858a0d8bae4f64`

This still does not prove a running service restart or a live device migration.

## Gate status

- Package payload provenance: PASS
- Offline activation/rollback mechanics: PASS
- Actual 6.6.6 source-tree copy activation/rollback: PASS
- Signed APT lab publication: PASS (throwaway key; not production)
- Production signed APT publication: PASS (`release-6.6.7-2-20261210T015005Z`; public endpoint verified)
- Production management metadata: PASS (`deviceSwVersions` reports agent `6.6.7-2`; `/api/version` deadline `2026-12-17T01:50:09Z`)
- Device-side package installation/activation: PASS on X-1, X-2 and X-3 (component-only: X-1/X-2 6.6.2 images, X-3 6.6.3 image)
- Real-device rollback: PASS on X-1 and X-2 (full source restore + `6.6.7-1` package reinstall); X-3 source backup retained but package rollback not executed
- Dataplane during X-1 canary: PASS (three OSPF Full, peer probes 0% loss, management WebSocket connected)
- Dataplane during X-2 canary: PASS (three OSPF Full, peer probes 0% loss, management WebSocket connected)
- Dataplane during X-3 canary: PASS (three OSPF Full, all peer probes 0% loss, all six management tunnels up)
- Other devices: X-4 is an image-level 6.6.7 device with the matching agent source; no component package install was needed
- `production_ready`: unchanged (`false`)

## Still open

- 24-hour continuous soak: in progress on X-1/X-2 via LAN observation
- Device-side verification of the signed production APT repository: pending
- Production APT installation on a device with a clean package source: pending
- Physical full-image ISO install/migration/rollback: pending
- Wave-2/fleet rollout: not authorized
- Final release acceptance and `production_ready=true`: pending
