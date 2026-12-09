# Fleet read-only screening — wave-2 candidate

Read-only, 2026-12-09. No device writes.

Source: flexiManage `devices` and active `tunnels` collections, projected safe fields only.

## Devices

- **X-1** — `48142760-71F5-43EB-878B-7580B306E74A`
  - image/agent/router `6.6.2`
  - `isConnected=true`, management update `2026-12-09T16:34:58Z`
  - WAN `192.168.100.155`
  - Current component canary: `flexiwan-agent 6.6.7-2`; management `versions` still correctly shows image/agent `6.6.2`
- **X-2** — `52F5EDBE-E6D5-4AE0-AE9D-B294205A483A`
  - image/agent/router `6.6.2`
  - `isConnected=false`; last document update `2026-12-09T11:15:04Z`
  - WAN `192.168.100.113`
  - Not eligible for a canary until connectivity is independently restored and verified.
- **X-3** — `65E0F9EA-A570-4E3D-AB97-A1CAF1909123`
  - image/agent/router `6.6.3`
  - `isConnected=true`; document update `2026-12-09T05:17:17Z`
  - WAN `192.168.100.175`
  - Potential wave-2 candidate only after a base-specific 6.6.3 source/package review. Direct WAN SSH from the jump host timed out during this screening, so no device-side baseline was collected; management state alone is not sufficient.
- **X-4** — `FF8E1DBE-93BE-4EBA-926B-7002A6C4CF75`
  - image/agent/router `6.6.7`
  - `isConnected=true`; WAN `192.168.100.171`
  - Already on a 6.6.7 image; not a component-update wave-2 candidate for this task.

## Tunnels

All six active tunnels reported `status=up` at screening time:

- 2, 3, 4, 5, 6, 7
- Encryption: `psk`
- No tunnel keys or credential material read or recorded.

## Recommendation

- Do not touch a second device during the X-1 soak.
- Preferred wave-2 candidate is **X-3**, conditional on a separate 6.6.3 base review.
- **X-2** is a 6.6.2 match but currently disconnected; first recover and verify management/dataplane connectivity.
- **X-4** is already on 6.6.7 and is not a component canary target.
- Re-read the device document and actual device-side hashes immediately before any wave-2 write; this screening is a selection input, not an authorization.
