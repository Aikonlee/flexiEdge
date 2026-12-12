# flexiwan-router 6.6.7 application package

Status: **BUILT, PUBLISHED TO PRODUCTION APT, INSTALLED ON FOUR TEST DEVICES**

This is the flexiWAN router application-layer package, not a full Debian OS
image. It updates the flexiWAN agent source, Edge UI, service units and version
manifest while preserving the appliance's Debian base, network identity,
management certificate, tokens and per-device configuration.

## Package

- File: `flexiwan-router_6.6.7_amd64.deb`
- Size: `1509988` bytes
- SHA-256: `8f67825c18c14426856ebbcf34d848f9cb37b9540d296c721917081a2419fa59`
- Package/control: `flexiwan-router 6.6.7 amd64`
- Payload:
  - `opt/flexiwan/src/flexiagent/` (full 6.6.7 agent source)
  - `usr/share/flexiwan/` (Edge UI and static assets)
  - `etc/systemd/system/flexiwan-router.service`
  - `etc/systemd/system/flexiwan-agent.service`
  - `etc/systemd/system/flexiwan-router-ui.service`
  - `etc/flexiwan/agent/.versions.yaml` (6.6.7)
  - `usr/local/sbin/flexiwan-readonly-diagnostics`
- Excluded: `fwagent_conf.yaml`, management token, device database and
  per-device identity.
- Post-install: daemon reload, enable and restart `flexiwan-router`.

The package was first tested on X-4 (image 6.6.7), then X-1 (image 6.6.2),
X-2 (image 6.6.2) and X-3 (image 6.6.3). All four reported `device 6.6.7`,
`router 6.6.7`, `agent 6.6.7`, `vpp 26.02-rc0`, `frr 10.3`; all services were
active and all four retained three OSPF Full neighbors and six management
tunnels up.

## Production APT

- Release ID: `release-6.6.7-5-20261212T0410Z`
- Public current: `https://deb.opensource-opennetworking.org/current`
- Signed `InRelease` Date: `2026-12-12T04:01:17Z`
- `Valid-Until`: `2026-12-19T04:01:17Z`
- Packages index contains:
  - `flexiwan-router 6.6.7` with the exact SHA-256 above
  - `flexiwan-agent 6.6.7-2` (`b0881bbe...`)
  - the existing VPP 26.02-rc0 package set
- Legacy key path:
  `https://deb.opensource-opennetworking.org/current/gpgkey/flexiwan.ng.source.gpg.key`
  (public key SHA-256 `1f07a7c38fff1fd781c9be9ab07a2f0e61f69b0117e5fdbb87245d4992b786f3`)
- APT client on X-1 downloaded both router and agent packages from the signed
  current repository and verified their SHA-256.

The 6.6.7-4 release was the first publication of the router package. The
6.6.7-5 release replaced it with a package whose `fwupgrade.sh` handles
Debian 13 systems without `apt-key`: it writes the signed binary key to
`/etc/apt/trusted.gpg.d/flexiwan.gpg` when `apt-key` is absent.

## Device APT source

All four devices now have:

```text
/etc/apt/sources.list.d/flexiwan.list
deb [arch=amd64] https://deb.opensource-opennetworking.org/current trixie main
```

and the binary key at `/etc/apt/trusted.gpg.d/flexiwan.gpg`.

X-2 and X-3 clocks were corrected before the final `apt-get update`; the X-2
clock was ten minutes behind and `sqv` correctly rejected the new signature
until the clock was fixed.

## Platform control

The management-side explicit manual scheduler is deployed as
`fd8a4d1a` (`origin/dev`) with `automaticDeviceUpgradeEnabled=false` remaining
unchanged. Because all four devices now report 6.6.7, the scheduler correctly
does not queue another upgrade for them; the router/agent APT path is ready for
the next target version.

## Remaining gates

- This is not a full OS image installation or migration.
- Physical full-image ISO install/rollback and a clean-device APT test remain
  open.
- `production_ready` remains `false`.
