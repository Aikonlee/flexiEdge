# flexiEdge 6.6.5 lab candidate

The build completed fresh phases 02, 03, and 04 through the fixed build helper.
The candidate passed offline payload verification and bounded UEFI serial boot.
Production readiness remains **false**.

## Artifact

- ISO `/home/boler/projects/flexiEdge-debian13/dist/flexiEdge.trixie.6.6.5.iso`
- Size **806,082,560 bytes**
- SHA-256 `9daa814a2f6fbb3cd531cca04e9fa8809466a96eed2dbae78da3e217fd435a38`
- Embedded `/flexi/manifest.json` SHA-256 `e0038a9e88fbbc94d28aafabfa5b180cc1993b19360188079a8b562dbbe42f08`. Its 14,635 bytes match the pre-build snapshot and target `/etc/flexiwan/build-info.json`.
- The 6.6.4 ISO still has SHA-256 `752e2464c3fce2bea16baa83e84682b703c615733c30c9d2d2c18a72a32148f2`. The verified backup includes the prior distribution directory, package cache, manifest and release-version file.

The verifier read exactly the declared file length from each ISO extent using
2,048-byte logical blocks. The hashes agree with independent extraction and the
fresh build outputs.

```
ISO extent / osirrox extraction / build squashfs match /flexi/target-rootfs.squashfs LBA=10075 bytes=559063040 sha256=9b2d8449e7e9ec519475b20d2edad0991824aa2d61ee16ef6fe7f71d633441e1
ISO extent / osirrox extraction / build squashfs match /live/filesystem.squashfs LBA=283055 bytes=155049984 sha256=041f2d71c4b50ca2849bd0bc5342f31de323a05583611634d11b0905f7ac37de
```

## Source and package pins

| Component | Local branch | Peeled base | Peeled build commit |
| --- | --- | --- | --- |
| flexiagent | debian-13/6.6.4 | `0f20bbef29c7ff285b1e787ad605fc2926c6cefc` | `0854a1947cb6018cc3ded7c2c894955f3098998b` |
| flexiRouter | detached | `a5097c1a09b914eaf5ee5a3c7d6c1b31b26df5f9` | `a5097c1a09b914eaf5ee5a3c7d6c1b31b26df5f9` |
| flexiRouterVPP | fix/i211-uio-software-crypto-6.6.2 | `4b0a9eba63cdf3216c2721d3bfbdb69ec292acf1` | `ab40f963af1ff0aaa513ecc62a9875becc8f07e8` |
| flexiRouterSB | debian-13/6.6.3 | `a2104f327ad78af3fc40aee1388cf259d94b8677` | `f794c7f5c1ed4cbc3e631f81e552d6338c207d24` |
| flexiWANCharts | master | `acc9f21abc1f09792f5a927254004de556f1e1d0` | `acc9f21abc1f09792f5a927254004de556f1e1d0` |

The publishing worktree is on `debian-13` at `cef0321b86cdf1bd956e4478fa5fe3c9189f0f17`. Its
review changes are uncommitted. The identity from the existing publishing
commit is `fleximanage-dev <fleximanage-dev@users.noreply.github.com>`. The portable patch applies within `debian13/` and
excludes cached packages and licensed source. Each cumulative export was
applied to its pinned base in a temporary Git index and reproduced the exact
component HEAD tree. All input, export, size and cache digests are in
`manifest.build.json`.

| Cached package | Version | Architecture | SHA-256 |
| --- | --- | --- | --- |
| libvppinfra | 26.02-rc0 | amd64 | `1c909de818ff97cafc09d39f4c54d6a555859ad338ebc347625ebb37207855ee` |
| python3-pyro4 | 4.82-2 | all | `737c739bb1abc31567726276d68bf0ce1204bd8d97450e9adeb7567fbafa8fe0` |
| python3-serpent | 1.41-2 | all | `7b36465b3f8623db1347a367e9a3a273aa73b57cb049290f0420b8152dd6a46f` |
| python3-vpp-api | 26.02-rc0 | amd64 | `ea114ed21993b4a8c8744dbf046ac43918e733cd24170f556de9667ff19585ab` |
| vpp-crypto-engines | 26.02-rc0 | amd64 | `1087c6535f33de239e4a274e40b6a0286fef843ac33a1eab467d7855053c9388` |
| vpp-plugin-core | 26.02-rc0 | amd64 | `674698ac484ac1aa8e0b3567f57e8b04e52a2f712168bed8c7ca584eac005d82` |
| vpp-plugin-dpdk | 26.02-rc0 | amd64 | `c36ebb6f2694d1f391e0059b40464ec8a8a9cb16d4ad7aab08343ef7b05b487a` |
| vpp | 26.02-rc0 | amd64 | `c5bf9ebe7c8f34748790244de567e7bbe53355be73208f4ddd3716bf3d4b07e6` |

The VPP package hashes equal the prior manifest and the archived fixture
package set. The extracted VPP binary, libvnet and DPDK plugin also match the
archived test root and the final ISO payload. The accepted fixture logs record
6 GRE cases, 100 FIB delete/re-add cycles, 256-byte headroom and DPDK traffic
and shutdown. These are archived results for identical pinned inputs.
A fresh invocation of those privileged fixtures was outside the fixed helper
scope. The new ISO reports VPP `26.02-rc0` and device, agent and router
`6.6.5`.

## Validation

The source and extracted ISO each passed **116 tests with zero skips**.
Counts are per run.

| Suite | Passed | Skips |
| --- | ---: | --- |
| a08 | 10 | 0 skips |
| a06 | 13 | 0 skips |
| c04 | 38 | 0 skips |
| c06 | 20 | 0 skips |
| publishing | 3 | 0 skips |
| original | 13 | 0 skips |
| a10 | 11 | 0 skips |
| checksum | 8 | 0 skips |

The Kea suite exercised three generated configs using the real binary. The
packaged default config also passed `kea-dhcp4 -t`. See the runtime log for
binary and package versions, hashes, and the offline unit state.

```
Tracked agent files verified 553 transformed ['fwutils.py', 'vpp_api.py', 'vpp_papi_dummy.py'] extra bytecode files 85
fwutils.py AST matches outside get_machine_id
Installed config SHA-256 e27daa4b81d5a6bc250ab4db89c0a2cc4be324fc8157636f43f5070494bcfa4a matches pinned agent.server substitution
Watchdog SHA-256 95a5a03b23625a153d5aff6b45cb671018568a09ab7055bd3017e73915f40938 policy pending
Source and embedded get_machine_id AST match their respective historical matrix inputs
Exact embedded tracked blobs flexiRouter a5097c1a09b914eaf5ee5a3c7d6c1b31b26df5f9 103
Exact embedded tracked blobs flexiRouterVPP ab40f963af1ff0aaa513ecc62a9875becc8f07e8 4631
Exact embedded tracked blobs flexiRouterSB f794c7f5c1ed4cbc3e631f81e552d6338c207d24 118
Exact embedded tracked blobs flexiWANCharts acc9f21abc1f09792f5a927254004de556f1e1d0 40
Fresh VPP config digest b0647cc54a1be9ff8f3ae067f451715e6cb81075d1d6cd045bbf437d5944889f startup.conf global flag unset
Fresh VPP config digest b0647cc54a1be9ff8f3ae067f451715e6cb81075d1d6cd045bbf437d5944889f startup.conf.baseline global flag unset
Fresh VPP config digest b0647cc54a1be9ff8f3ae067f451715e6cb81075d1d6cd045bbf437d5944889f startup.conf.orig global flag unset
```

The complete `agent-full.diff` records the machine-ID fallback and both VPP
import compatibility transformations. The verifier replayed all three from the
pinned phase 02 script and compared the resulting bytes. Its historical
matrix comparison verified the source and packaged machine-ID ASTs. The
remaining `fwutils.py` AST matches the requested source. The evidence also
includes the installed agent config diff and Edge UI transformation evidence.

UEFI boot used `scripts/test-iso-qemu.sh` with a bounded deadline.
The 180-second run with networking disabled captured GRUB and timed out before login. A 240-second retry used an emulated NIC restricted to the guest and captured both markers.
The successful run’s disposable disk had no allocated guest data.

```
GRUB 'GNU GRUB  version 2.14'
Serial login 'boler-RESCUER-R720-15IKBN login:'
Disposable qcow2 has no allocated guest data
```

Serial transcript SHA-256 `769139b9a08c8f57844818e1960f5dccd751a6d670a1c53a415499950d8523de`.

## Policy and review

The agent preserves an explicitly configured canonical global
`no-tx-checksum-offload` flag. The fresh template leaves the flag unset.
X2's unconditional generator change remains intentionally scoped to that
live test. Fresh global policy approval is unresolved.

The inherited watchdog disconnect bypass can leave genuine management
outages unrecovered. It remains byte-identical to the accepted baseline.
Production approval requires a separate watchdog decision. No installation,
device access, management database operation, commit or push was performed.

## Evidence

- Release evidence `/home/boler/projects/flexiEdge-debian13/.work/hermes-sync/post-canary-full-release-20261203`
- Build logs `phase-02.log`, `phase-03.log`, `phase-04.log`
- Source results `source-tests.tsv` and `source-*.log`
- Package gate `vpp-gate.log`
- Verification evidence `/home/boler/projects/flexiEdge-debian13/.work/hermes-sync/post-canary-full-release-20261203/evidence/verification.NJEAbm`
- Publishing scope and complete diff `publishing.stat` and `publishing-6.6.5.diff`
- Build input diff `integration.diff` and original hashes `original.sha256`
- Prior ISO hash inventory `prior-iso.sha256`

```
 M debian13/README.md
 M debian13/patches/README.md
 M debian13/scripts/apply-component-patch.sh
 M debian13/watchdog-policy.md
?? debian13/patches/flexiRouterSB-6.6.5-debian13.patch
?? debian13/patches/flexiRouterVPP-6.6.5-debian13.patch
?? debian13/patches/flexiagent-6.6.5-debian13.patch
?? debian13/release-6.6.5.md
```
