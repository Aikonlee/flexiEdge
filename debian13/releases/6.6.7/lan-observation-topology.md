# LAN observation topology — four-device access

Status: **ACTIVE (jump-host network change only)**

Date: 2026-12-10

## Jump host

- Host: `boler@100.96.0.16`
- Wired interface: `enp4s0`
- Persistent NetworkManager profile: `netplan-enp4s0`
- Addresses:
  - `192.168.1.2/24`
  - `192.168.2.2/24`
  - `192.168.3.2/24`
  - `192.168.4.2/24`
- Default route unchanged: via the wireless interface, not `enp4s0`
- No gateway is configured on the four LAN addresses
- Configuration persisted with:
  - `nmcli con mod netplan-enp4s0 +ipv4.addresses ...`
  - `nmcli con up netplan-enp4s0`
  - `netplan get ethernets.enp4s0.addresses` confirms all four

The previous `10.0.0.0/30` management-direct link is no longer the observation path.

## Devices

All four LAN addresses were pinged from the jump host with 0% loss and accepted SSH using `/home/boler/.ssh/id_ed25519`.

- **X-1** — `192.168.1.1`
  - UUID `48142760-71F5-43EB-878B-7580B306E74A`
  - Image `6.6.2`
  - Package `flexiwan-agent 6.6.7-2`
- **X-2** — `192.168.2.1`
  - UUID `52F5EDBE-E6D5-4AE0-AE9D-B294205A483A`
  - Image `6.6.2`
  - Package `flexiwan-agent 6.6.7-2`
- **X-3** — `192.168.3.1`
  - UUID `65E0F9EA-A570-4E3D-AB97-A1CAF1909123`
  - Image `6.6.3`
  - Package `flexiwan-agent 6.6.7-1`
  - Not a 6.6.7-2 canary target
- **X-4** — `192.168.4.1`
  - UUID `FF8E1DBE-93BE-4EBA-926B-7002A6C4CF75`
  - Image `6.6.7`
  - No `flexiwan-agent` package query result; this is an image-level 6.6.7 device, not a component canary target

## Observation jobs

- X-1: `x1-lan-soak-24h` (every 30 minutes, 48 runs)
- X-2: `x2-lan-soak-24h` (every 30 minutes, 48 runs)
- X-1 final: `x1-lan-soak-final-24h`
- X-2 final: `x2-lan-soak-final-24h`

Initial LAN probes:

- X-1: active, `NRestarts=0`, package `6.6.7-2`, OSPF Full 3, management socket 1
- X-2: active, `NRestarts=0`, package `6.6.7-2`, OSPF Full 3, management socket 1

The previous X-1 soak jobs remain paused after the interrupted 10/48 window. The previous X-2 management-link jobs are paused; the fresh 24-hour windows use LAN access.

## Scope

- No device configuration changed in this step.
- No device reboot or service restart.
- No production APT publication.
- `production_ready` remains `false`.
