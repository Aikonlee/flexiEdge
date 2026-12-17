# flexiEdge 6.6.7 release gates

> **Historical — superseded.** See the [6.6.7 milestone](MILESTONE-6.6.7.md) for the canonical artifact, gate decisions and production state.

As of 2026-12-12 04:05 UTC.

`production_ready` is still `false`. This file is the release checklist; it
does not authorize any device, database, signing or fleet change.

## P0 — production acceptance

- [ ] X-1/X-2 continuous 24-hour soak reaches 48/48 and the final checks pass.
- [ ] Explain the single transient SSH probe gap before closing the soak.
- [x] Device-side GPG verification of the signed production APT repository.
- [ ] A clean-device installation from the production APT repository, with rollback.
- [ ] Physical appliance full-image ISO install, boot, dataplane and rollback.
  - 2026-12-12T04:15Z: X-1 was armed for the 6.6.7 recovery install with
    staged live/target files verified. After reboot X-1 stopped answering on
    LAN/WAN; the jump-host serial adapter is attached to X-2, so X-1 needs a
    physical serial console or power-cycle before this can be completed.
  - 2026-12-12T14:12Z: rebuilt target rootfs to enable `vpp.service` and make
    `flexiwan-router.service` depend on it; new ISO
    `bc6bd5a8744bfa6cd6816320d8154671175b7c971c113f771360c69b7db31098`
    still requires a fresh install/reboot and dataplane test.
- [x] X-3 component canary to `flexiwan-agent 6.6.7-2` (component-only; image remains 6.6.3).
- [x] `flexiwan-router 6.6.7` application package built, published to production APT and installed on all four test devices.
- [ ] Wave-2 target selection and approval; X-3/X-4 full-image acceptance not done.
- [ ] Final release acceptance; only then may `production_ready` change.

## 2026-12-12 router package and APT source

- `flexiwan-router_6.6.7_amd64.deb`
  SHA-256 `8f67825c18c14426856ebbcf34d848f9cb37b9540d296c721917081a2419fa59`
  was published in release `release-6.6.7-5-20261212T0410Z`.
- Public signed `InRelease` Date `2026-12-12T04:01:17Z`,
  `Valid-Until 2026-12-19T04:01:17Z`.
- Public `Packages` contains `flexiwan-router 6.6.7`,
  `flexiwan-agent 6.6.7-2` and the VPP 26.02-rc0 set.
- Four devices now have the flexiWAN APT source and binary key:
  `deb [arch=amd64] https://deb.opensource-opennetworking.org/current trixie main`
  and `/etc/apt/trusted.gpg.d/flexiwan.gpg`.
- X-1/X-2/X-3/X-4 all report `device/router/agent 6.6.7`; all maintain three
  OSPF Full neighbors and all six management tunnels up.
- The router package is an application-layer package, not a full Debian OS
  image; full-image installation and clean-device acceptance remain open.
- Evidence: `router-package-6.6.7.md`.


## 2026-12-12 component canary — X-3

- X-3 (`65E0F9EA-A570-4E3D-AB97-A1CAF1909123`) was on image 6.6.3 with
  `flexiwan-agent 6.6.7-1` and `fwagent.py` `8776e2a6...`.
- Production-signed `flexiwan-agent 6.6.7-2` package
  (`b0881bbe...`) was downloaded to root-owned staging, hash-verified and
  installed; only the reviewed `fwagent.py` was activated.
- Final `fwagent.py` is `181a1e3c...`; local `fwagent_api.py`,
  `fwglobals.py` and `fwwatchdog.py` were preserved.
- `flexiwan-router`, `vpp` and `frr` are active; OSPF has three Full
  neighbors; peer probes to all three overlay peers are 0% loss.
- All six management tunnels remained `up` with both endpoint config flags
  true; `.versions.yaml` remains 6.6.3 and no image-level claim is made.
- Full source backup is retained at
  `/root/x3-667-2-upgrade-20261212T024011Z/`; package rollback to 6.6.7-1
  was not executed because the old package artifact is not on X-3.
- Evidence: `x3-canary-6.6.7-2.md`.


Device-side GPG verification (2026-12-11 13:10 UTC):

- Temporary signed APT source was used on X-1, X-2, X-3 and X-4; no
  `/etc/apt` source file or package installation was left behind.
- Public key SHA256 verified:
  `1f07a7c38fff1fd781c9be9ab07a2f0e61f69b0117e5fdbb87245d4992b786f3`.
- APT update verified `InRelease` and `Packages` on all four devices.
- Downloaded package on all four: `flexiwan-agent 6.6.7-2`, amd64,
  SHA256 `b0881bbe94f8eccd681c31fa1305d92a94ab11448e83d27aec8c2bfac55871d6`.
- Devices have no persistent flexiWAN APT source and no `gpg`/`gpgv` binary;
  APT's own signature verification was used.

Current canary preflight (2026-12-11 13:10 UTC) — **HOLD**:

- GitHub `device-canary` preflight run `48789716452` completed success, but it
  only exercises the shallow gate checks.
- An initial detailed read-only check found OSPF neighbor count `0` on all four
  devices, including X-1 reporting tunnels `2, 5, 7` down; a later sample at
  13:27 found X-1 `3`, X-2/X-3/X-4 `1`, confirming a changing, partial
  dataplane state rather than a stable healthy baseline.
- No canary apply or rollback was executed; wave-2 remains unapproved.

Read-only baseline diagnosis (2026-12-11 13:27 UTC):

- Management records: all four devices `isConnected=true`, `sync.state=synced`;
  all active tunnel documents have `deviceAconf=true` and `deviceBconf=true`
  and `isPending=false`; their `status` is `down`, last changed 2026-12-08.
- Device OSPF neighbor counts: X-1 `3`, X-2 `1`, X-3 `1`, X-4 `1`.
- VPP VXLAN state: X-1 `1 up / 2 down`; X-2 `1 up / 2 down`;
  X-3 `0 up / 3 down`; X-4 `1 up / 2 down`.
- Underlay WAN probes from X-1 to X-2/X-3/X-4 are all reachable; IPsec SAs
  with `tunnel Protect` are present.
- X-1 agent logs show `Tunnels down: 2, 5, 7`, STUN timeouts and
  `get_interface_dev_id`/`vxlan_tunnel` mapping errors.
- Classification: management configuration is present and was applied; the
  remaining fault is in the device dataplane/agent tunnel state, not evidence
  of a missing management re-push. Canary remains **HOLD** until the dataplane
  baseline is restored and re-verified.

Bounded X-1 restart (authorized; 2026-12-11 13:38 UTC):

- Pre-restart: `MainPID=1455719`, `NRestarts=0`, OSPF Full `3`,
  VXLAN `vxlan_tunnel11 down / vxlan_tunnel15 up / vxlan_tunnel5 down`,
  WAN underlay all reachable, management 443 sockets `2`.
- Action: `systemctl restart flexiwan-router` only; no VPP or package change.
- Post-restart 13:40 UTC: `MainPID=1331494`, `NRestarts=0`, service active;
  OSPF Full `3`; VXLAN state unchanged (`11 down / 15 up / 5 down`);
  management 443 sockets `2`; WAN underlay all reachable.
- Result: the bounded agent restart did not restore the missing VXLAN/tunnel
  state. Do not proceed to canary; a VPP/agent dataplane recovery or management
  re-sync is a separate authorization.

Independent read-only review (codex + Hermes, 2026-12-11 13:46 UTC):

- X-1 `fping` to all three peer loopbacks: 0% loss (`10.100.0.7`,
  `10.100.0.13`, `10.100.0.17`).
- X-1 OSPF Full `3`; installed OSPF routes to `192.168.2.0/24`,
  `192.168.3.0/24`, `192.168.4.0/24`.
- VXLAN `vxlan_tunnel5`/`vxlan_tunnel11` report down but RX/TX counters advance;
  the management config is present and `sync.state=synced`.
- Codex recommended **not** to stop VPP and **not** to re-sync blindly; the
  evidence supports a probe/status discrepancy or stale runtime view, not a
  proven forwarding outage.
- X-2/X-3/X-4 still show only `1` OSPF Full neighbor each; they are not canary
  targets yet.
- No further device write was performed; canary remains **HOLD** pending a
  stable multi-device baseline and a selected target.

VXLAN state recovery (2026-12-11 14:13 UTC):

- All previously down VXLAN interfaces were set up on X-1/X-2/X-3/X-4 with
  `vppctl set interface state <name> up`; no package, source, or service change.
- X-1 and X-2 now have 3 OSPF Full neighbors each.
- X-3 and X-4 have 2 OSPF Full neighbors each; the direct X-3/X-4 adjacency is
  still absent, but both route to each other via X-2.
- Management tunnel status is now `up` for 2, 3, 5, 6, 7; tunnel 4
  (X-3/X-4) remains down.
- X-1/X-2 existing peer probes remain 0% loss.
- Canary apply/rollback was still not executed; X-1/X-2 6.6.7-2 canary records
  remain the historical PASS evidence.

Full-mesh recovery (2026-12-11 21:06 UTC):

- A bounded `systemctl restart flexiwan-router` on X-3 reapplied tunnel 4
  (X-3/X-4); it remained active with a new MainPID.
- Management tunnel status is now `up` for all six tunnels: 2, 3, 4, 5, 6, 7.
- X-1/X-2/X-3/X-4 each report three OSPF Full neighbors.
- All-to-all overlay `/31` probes from every device now succeed, including
  the previously failing X-3/X-4 endpoint pair.
- No package, source, `.versions.yaml`, database or signing change was made
  for this recovery.

Fleet read-only forwarding probe (2026-12-11 13:47 UTC):

- X-1: 3 OSPF Full peers; fping to `10.100.0.7`, `10.100.0.13`,
  `10.100.0.17`: all 0% loss.
- X-2: 1 OSPF Full peer (`10.100.0.6`): 0% loss.
- X-3: 1 OSPF Full peer (`10.100.0.12`): 0% loss.
- X-4: 1 OSPF Full peer (`10.100.0.16`): 0% loss.
- X-2/X-3/X-4 currently have only one adjacency each (to X-1); this is not a
  full-mesh baseline. Existing adjacencies forward correctly, but the missing
  adjacencies remain an open dataplane/topology issue.
- X-2 direct check: VXLAN `13`/`7` down, `5` up; WAN underlay to all peers OK;
  6 IPsec SAs present; OSPF only X-1 Full. A second read-only review recommended
  leaving X-2 running rather than an unverified VPP teardown or global sync.
- No mutation was performed on X-2/X-3/X-4.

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
- [x] Run `release-candidate.yml` and retain its artifact digest.
- [ ] Configure the production signing runner local `FLEXIEDGE_APT_*`
      environment and keyring/webroot access; the rehearsal configuration has
      been removed.
- [x] Run `sign-and-publish.yml` against a non-production rehearsal webroot.
- [x] Configure the production signing runner local `FLEXIEDGE_APT_*`
      environment and keyring/webroot access.

Production signing environment (2026-12-11 14:06 UTC):

- `flexiedge-signing` runner is active.
- Service environment:
  - `FLEXIEDGE_APT_GNUPGHOME=/home/ubuntu/prod-gnupg`
  - `FLEXIEDGE_APT_FINGERPRINT=9C855899E18B3020823AFDF1B0664CC7C45B00BD`
  - `FLEXIEDGE_APT_WEBROOT=/var/www/flexiwan-apt`
- Production keyring copy is owned by `ubuntu`, mode `0700`; a scratch
  detached signature verified successfully.
- Production webroot group `flexiedge-publisher` has write access; production
  `current` pointer remained:
  `releases/release-6.6.7-2-20261210T015005Z`.
- No production sign-and-publish run was executed by this configuration
  change.

Signing rehearsal evidence:

- Run `48784399026`, conclusion `success`, all publishing steps passed.
- Release ID: `rehearsal-6.6.7-20261211T1245Z`.
- Rehearsal webroot:
  `/home/ubuntu/apt-rehearsal-webroot/current` →
  `releases/rehearsal-6.6.7-20261211T1245Z`.
- `gpgv` verified `InRelease` with
  `9C855899E18B3020823AFDF1B0664CC7C45B00BD`: `Good signature`.
- Signed ISO sidecar:
  `candidate/flexiEdge.trixie.6.6.7.iso.asc`,
  SHA256 `2d2b33b9cac3b14de87d85d4e6c6f1736ddcaaef36d36d3c6f3b22e2863c66cd`.
- Production webroot remained unchanged:
  `/var/www/flexiwan-apt/current` →
  `releases/release-6.6.7-2-20261210T015005Z`.
- Temporary signing runner environment and keyring copy were removed;
  `flexiedge-signing` required reviewer was restored.
- [ ] Decide whether device apply/rollback stays manual or is implemented behind
      the existing fail-closed gate.

Candidate build evidence (build-only, not signed or published):

- Build run `48766038980` completed the ISO and package set; its first upload
  failed on a runner DNS error (`EAI_AGAIN` to GitHub Azure Blob).
- Recovery run `48770938271` revalidated `SHA256SUMS` and uploaded artifact
  `flexiedge-candidate-6.6.7`, artifact ID `16518653356`, 861,604,071 bytes.
- ISO: `flexiEdge.trixie.6.6.7.iso`
  SHA256 `8d04f6b95a2d3ef2f180b24a1514b57ce0f111c8037747c45f4a91709fd92bd6`.
- Agent package: `flexiwan-agent_6.6.7_amd64.deb`
  SHA256 `28f2951097dbf463131660814927525e51cd787ca399c469e45ed5016eeb6950`.
- Manifest: `flexiedge_version=6.6.7`, `production_ready=false`.
- Local fallback copy from the earlier successful build remains at
  `/home/ubuntu/flexiedge-work/debian13/dist/candidate-6.6.7-48724432432/`
  (ISO SHA256 `0ef07ea9aed8d5b48622eeec34876358f19c3db86c21ac17503791d3137fff74`).
- `flexiedge-candidate` required reviewer was restored after the recovery.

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
