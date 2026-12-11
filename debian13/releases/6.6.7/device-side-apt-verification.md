# Device-side production APT verification (planned gate)

Status: **READ-ONLY PASS on X-1/X-2/X-3/X-4 — 2026-12-11; install/activation not run**

Goal: prove that an appliance can verify and consume the signed production
repository, not just that the management host can.

Production repository:

```text
https://deb.opensource-opennetworking.org/current
```

Expected package:

```text
flexiwan-agent 6.6.7-2 amd64
sha256 b0881bbe94f8eccd681c31fa1305d92a94ab11448e83d27aec8c2bfac55871d6
```

## Phase A — read-only preflight

Run on the selected lab device only:

1. Record `/etc/os-release`, `.versions.yaml`, current `flexiwan-agent`
   package state and `dpkg -l flexiwan-agent`.
2. Fetch `current/dists/trixie/InRelease`, `Release`, `Packages` and
   `signing-key.gpg` without adding an APT source.
3. Verify `InRelease` with the production public key; verify the package
   path, version, architecture and SHA-256 against `component-release.json`.
4. Confirm management WebSocket, OSPF neighbors, VPP interfaces and peer
   probes before any write.
5. Abort if the device is not the approved lab target or if any hash differs.

## Phase B — authorized install

This phase is not authorized by the repository change alone.

1. Back up source, package slots, service state and recovery path.
2. Add the production APT source using the production key; run `apt-get update`
   with signature checking enabled.
3. Install only the reviewed `flexiwan-agent 6.6.7-2` package.
4. Verify package payload hashes and preserved local `fwagent_api.py` /
   `fwglobals.py` files.
5. Restart only `flexiwan-router`; require active, `NRestarts=0`, management
   connection, OSPF Full and peer probes.
6. Execute the documented rollback, verify the baseline, then re-apply only
   after rollback passes.

## Result — read-only verification completed

On 2026-12-11, X-1/X-2/X-3/X-4 were checked with a temporary signed APT source
and temporary cache; no `/etc/apt` source, installed package, or service was
changed.

- Production key SHA256:
  `1f07a7c38fff1fd781c9be9ab07a2f0e61f69b0117e5fdbb87245d4992b786f3`
- APT update verified `InRelease` and `Packages` on all four devices.
- `flexiwan-agent 6.6.7-2 amd64` downloaded and hashed on all four:
  `b0881bbe94f8eccd681c31fa1305d92a94ab11448e83d27aec8c2bfac55871d6`.
- The devices do not have `gpg`/`gpgv` installed; APT's own signature
  verification was used.
- No package installation, service restart, or `.versions.yaml` update was
  performed.

## Prohibited

- No production device changes without per-device approval.
- Do not replace local API/globals variants without separate review.
- Do not update `.versions.yaml` to call a component-only change an image.
- Do not use the lab throwaway key as the production trust root.
