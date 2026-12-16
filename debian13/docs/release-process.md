# Debian 13 flexiEdge 6.6.7 candidate release

Release two artifacts for Debian 13 (Trixie) amd64: a signed APT component and a
UEFI installer ISO. Keep `production_ready=false` in the manifest and release
record. Record actual results and blockers against the artifact hashes. The
agent package is **staged, NON-ACTIVATING source** under
`/usr/lib/flexiwan-agent-6.6.7`. Keep flexiManage auto-install disabled.
Device activation, migration of the existing source installation, and hardware
installation require separate authorization.

## Final13 component sources

From the flexiEdge repository root, verify the five lowercase submodule paths
against `components.lock.json`, the final13 manifest and `FINAL13_PINS`.
The offline check accepts absent or empty submodules. To inspect their source,
run `git submodule update --init` and verify again.

```bash
python3 -B debian13/scripts/verify-component-pins.py
python3 -B debian13/scripts/verify-component-pins.py --materialize
```

The second command fetches missing repositories into
`debian13/.work/repos/<name>` using the case-sensitive lock names. It checks
origin, commit, tree and cleanliness and leaves existing checkouts untouched.
Inspect any failed or partial checkout before retrying. Use these sources
before phase 02 (`02-build-rootfs.sh`). Avoid rerunning phase 01 via
`build-all.sh` over them. The manifest, package cache and other build inputs
are still required. The historical flexiEdge publication checkout differed
from the build root as recorded in the final13 manifest. Component checks
alone cannot establish ISO equivalence.

## 1. Freeze inputs and build on the jump host

Build as `boler` on the amd64 jump host in a dedicated workspace. Set
`BUILD_ROOT` to `/home/boler/projects/flexiEdge-debian13`, `PUBLISH_REPO` to the
publication Git checkout, `PREPARE` and `AGENT_BUILDER` to the separately
supplied Python scripts, and `RUN` to a new absolute directory outside both
checkouts under a parent controlled by the release owner. Keep `RUN`, the
initial artifact snapshot, owned by the release owner with mode 0700. Use
Bash and stop on any failed command. Keep the prior release artifact snapshot
and its checksum inventory available for rollback before starting.

```bash
set -euo pipefail
VERSION=6.6.7
mkdir -m 0700 -- "$RUN"
install -m 0444 "$BUILD_ROOT/.work/manifest.json" "$RUN/prior-manifest.json"
(cd "$RUN" && sha256sum prior-manifest.json > prior-manifest.sha256)
chmod a-w "$RUN/prior-manifest.sha256"
sudo -n cmp "$RUN/prior-manifest.json" "$BUILD_ROOT/.work/manifest.json"
python3 "$PREPARE" --build-root "$BUILD_ROOT" --publish-repo "$PUBLISH_REPO" \
  --version "$VERSION" --output "$RUN/manifest.json"
jq -e --arg version "$VERSION" --arg sha "$(sha256sum "$RUN/prior-manifest.json" | cut -d ' ' -f1)" \
  '.production_ready == false and .flexiedge_version == $version and
   .prior_manifest.sha256 == $sha and (.cache_packages_sha256 | length == 8)' \
  "$RUN/manifest.json"
jq -r '.cache_packages_sha256 | to_entries[] | "\(.value.sha256)  \(.key)"' \
  "$RUN/manifest.json" > "$RUN/vpp.sha256"
(cd "$BUILD_ROOT" && sha256sum -c "$RUN/vpp.sha256")
```

Preserve the prior manifest and its digest in immutable release storage. Keep
inputs stable and review the candidate's repository revisions, agent patch
replay and publication-tree differences before building. Reuse the eight VPP
dependency debs only when their names, sizes and SHA-256 values match the prior
manifest. Stop on drift. Skip phase 01 and `build-all.sh` for incremental reuse.

The jump-host wrapper reads `.work/release-version` and exports
`EDGEUI_SOURCE`. Run phases 02, 03 and 04 in order through the wrapper.
The wrapper invokes `04-build-iso.sh` with no output argument. Phase 04
writes `dist/flexiEdge.trixie.6.6.7.iso` and
`dist/flexiEdge.trixie.6.6.7.iso.sha256`. Verify the output, copy it and its
sidecar to the release-specific `RUN` path, and retain that snapshot in
immutable release storage.

Check ownership and permissions in the real phase 02 rootfs before continuing.
Every file and directory under `/opt/flexiwan/src`, including the source
directory itself, must be owned by `root:root` and must have no group or other
write bits. The fixture passed this check. Stop if the real tree fails.

```bash
(cd "$RUN" && sha256sum -c prior-manifest.sha256)
sudo -n cmp "$RUN/prior-manifest.json" "$BUILD_ROOT/.work/manifest.json"
install -m 0644 "$RUN/manifest.json" "$BUILD_ROOT/.work/manifest.json"
printf '%s\n' "$VERSION" > "$BUILD_ROOT/.work/release-version"
BUILD_HELPER=/home/boler/projects/flexiEdge-debian13/scripts/00-sudo-build-helper.sh
ROOTFS="$BUILD_ROOT/.work/target-rootfs"
SRC="$ROOTFS/opt/flexiwan/src"
ISO_NAME="flexiEdge.trixie.${VERSION}.iso"
ISO="$RUN/$ISO_NAME"
DIST="$BUILD_ROOT/dist"
test ! -e "$ISO"
sudo "$BUILD_HELPER" 02
sudo -n cmp "$RUN/manifest.json" "$ROOTFS/etc/flexiwan/build-info.json"
sudo -n test -d "$SRC"
sudo -n test ! -L "$SRC"
unsafe_source=$(sudo -n find "$SRC" \( -type f -o -type d \) \
  \( ! -uid 0 -o ! -gid 0 -o -perm /022 \) -print)
if [[ -n "$unsafe_source" ]]; then
  printf 'Unsafe source ownership or mode:\n%s\n' "$unsafe_source" >&2
  exit 1
fi
sudo "$BUILD_HELPER" 03
sudo "$BUILD_HELPER" 04
test -s "$DIST/$ISO_NAME"
(cd "$DIST" && sha256sum --strict -c "$ISO_NAME.sha256")
install -m 0444 -- "$DIST/$ISO_NAME" "$ISO"
install -m 0444 -- "$DIST/$ISO_NAME.sha256" "$RUN/$ISO_NAME.sha256"
(cd "$RUN" && sha256sum --strict -c "$ISO_NAME.sha256")
sudo -n cmp "$RUN/manifest.json" "$BUILD_ROOT/.work/manifest.json"
(cd "$BUILD_ROOT" && sha256sum -c "$RUN/vpp.sha256")
```

## 2. Build and inspect the component

Record the source digest from the trusted, reviewed phase 02 tree and retain it
with the release inputs. At package build time use that independently recorded
value as `EXPECTED_SOURCE_SHA256`. A freshly calculated digest on the package
builder alone provides no independent verification.

The 6.6.7 agent builder supports the candidate manifest's flexiagent
`head_commit` beginning with `de770c8` and `production_ready=false`.
Confirm these values during manifest review. The builder requires root-owned,
safe source. Use the checked phase 02 rootfs and stop if the builder rejects
provenance, ownership, permissions or the source allowlist.

```bash
ROOTFS="$BUILD_ROOT/.work/target-rootfs"
python3 "$AGENT_BUILDER" "$ROOTFS" --print-source-digest
# In the packaging session, load EXPECTED_SOURCE_SHA256 from the trusted record.
PKG_DIR="$RUN/component"
python3 "$AGENT_BUILDER" "$ROOTFS" --expected-source-sha256 "$EXPECTED_SOURCE_SHA256" \
  --version "$VERSION" --output-dir "$PKG_DIR"
DEB="flexiwan-agent_${VERSION}_amd64.deb"
(cd "$PKG_DIR" && sha256sum -c SHA256SUMS)
dpkg-deb -f "$PKG_DIR/$DEB" Package Version Architecture
dpkg-deb -c "$PKG_DIR/$DEB"
dpkg-deb -e "$PKG_DIR/$DEB" "$RUN/component-control"
```

Require the exact name, version and architecture. Inspect payload and control
scripts for the versioned source slot, absence of live config or credentials,
and absence of service activation, restart or runtime path changes.

## 3. Sign on the ARM64 deb VM and test from amd64

The APT service runs on a separate ARM64 VM. Transfer all eight verified VPP
dependency debs and `vpp.sha256` plus the new agent deb and its `SHA256SUMS`
through the approved artifact channel. Preserve
the VPP paths relative to `INCOMING` so the original checksum inventory can be
verified there. Run the following as the signing account on the
ARM64 deb VM. Set `PUBLISHER` to the absolute path to this tree's
`debian13/scripts/publish-apt-repo.py`, `INCOMING` to the received package
directory, `FPR` to the independently verified full primary fingerprint, and
`REPO_ID` to a fresh release ID. Use a local filesystem for the webroot with
publisher-only write access and serve it over HTTPS. Keep the GPG home owned
by the signing account with mode 0700, outside the webroot. The GPG agent must
already support noninteractive signing.

```bash
set -euo pipefail
WEBROOT=/var/www/flexiwan-apt
GNUPGHOME=/etc/flexiwan-apt/gnupg
DEB=flexiwan-agent_6.6.7_amd64.deb
VPP_DEBS=(
  cache/packages/libvppinfra_26.02-rc0_amd64.deb
  cache/packages/python3-pyro4_4.82-2_all.deb
  cache/packages/python3-serpent_1.41-2_all.deb
  cache/packages/python3-vpp-api_26.02-rc0_amd64.deb
  cache/packages/vpp-crypto-engines_26.02-rc0_amd64.deb
  cache/packages/vpp-plugin-core_26.02-rc0_amd64.deb
  cache/packages/vpp-plugin-dpdk_26.02-rc0_amd64.deb
  cache/packages/vpp_26.02-rc0_amd64.deb
)
(
  cd "$INCOMING"
  sha256sum --strict -c vpp.sha256
  sha256sum --strict -c SHA256SUMS
  diff -u <(sort vpp.sha256) <(sha256sum -- "${VPP_DEBS[@]}" | sort)
)
PUBLISH_DEBS=()
for vpp_deb in "${VPP_DEBS[@]}"; do
  PUBLISH_DEBS+=("$INCOMING/$vpp_deb")
done
PUBLISH_DEBS+=("$INCOMING/$DEB")
gpg --homedir "$GNUPGHOME" --list-secret-keys "$FPR"
if test -L "$WEBROOT/current"; then readlink "$WEBROOT/current"; fi
python3 "$PUBLISHER" --webroot "$WEBROOT" --fingerprint "$FPR" \
  publish --gnupghome "$GNUPGHOME" --valid-hours 168 "$REPO_ID" "${PUBLISH_DEBS[@]}"
test "$(readlink "$WEBROOT/current")" = "releases/$REPO_ID"
```

Record the previous pointer and fingerprint before publishing. Publish takes
an explicit package set and switches `current` immediately. Use the authorized
candidate origin for this nine-package release. Retain old releases and shared
pool and by-hash objects.

On a disposable Debian 13 amd64 client, set `ORIGIN` to the HTTPS repository
base without a trailing slash and `FPR` from the trusted fingerprint record.
Use the package digest `DEB_SHA256` from the verified build record.

```bash
set -euo pipefail
test "$(dpkg --print-architecture)" = amd64
mkdir -p "$HOME/flexiwan-apt-smoke"
cd "$(mktemp -d "$HOME/flexiwan-apt-smoke/run.XXXXXX")"
curl -fsS "$ORIGIN/current/signing-key.gpg" -o signing-key.gpg
test "$(gpg --batch --show-keys --with-colons signing-key.gpg |
  awk -F: '$1=="pub"{primary=1; next} $1=="fpr" && primary {print $10; primary=0}')" = "$FPR"
mkdir -p apt/state/lists/partial apt/cache/archives/partial
touch apt/state/status
chmod 0644 signing-key.gpg
printf 'deb [arch=amd64 signed-by="%s/signing-key.gpg"] %s/current trixie main\n' "$PWD" "$ORIGIN" > apt/sources.list
APT_OPTIONS=(
  -o "Dir::Etc::sourcelist=$PWD/apt/sources.list"
  -o Dir::Etc::sourceparts=-
  -o "Dir::State=$PWD/apt/state"
  -o "Dir::State::status=$PWD/apt/state/status"
  -o "Dir::Cache=$PWD/apt/cache"
)
apt-get "${APT_OPTIONS[@]}" -o APT::Update::Error-Mode=any update
apt-get "${APT_OPTIONS[@]}" download flexiwan-agent=6.6.7
printf '%s  %s\n' "$DEB_SHA256" flexiwan-agent_6.6.7_amd64.deb | sha256sum -c -
```

Gate on successful signature and validity checks, version-specific download,
and a matching artifact hash. Keep the check download-only. Cloudflare
proxying is a later, separate cutover. Bypass cache on `/current/*` including
redirects and errors, retain immutable objects, and repeat update, download and
pointer rollback validation through the proxy.

## 4. Verify the ISO and rehearse X-1 rollback

```bash
(cd "$RUN" && sha256sum --strict -c "$ISO_NAME.sha256")
xorriso -osirrox on -indev "$ISO" -extract /flexi/manifest.json "$RUN/embedded-manifest.json"
cmp "$RUN/manifest.json" "$RUN/embedded-manifest.json"
jq -e '.flexiedge_version == "6.6.7" and .production_ready == false' "$RUN/embedded-manifest.json"
bash "$BUILD_ROOT/scripts/test-iso-qemu.sh" "$ISO" "$RUN/uefi-canary.qcow2"
```

Compare the new ISO digest against the prior verified ISO digest and record both.
In QEMU with OVMF, select the serial UEFI installer, install to the disposable
disk, and verify the installed system boots from disk. On the guest run
`test -d /sys/firmware/efi`,
`sudo -n jq -e '.flexiedge_version == "6.6.7" and .production_ready == false' /etc/flexiwan/build-info.json`,
and `fwagent version`. Record boot and installer evidence.

Before any authorized X-1 canary change, verify console access and a
restorable pre-change disk or system backup with persistent configuration,
identity and network state. Record baseline management connectivity, routing,
VPP, FRR and representative traffic. Define the observation window and abort
criteria before the change. On regression, restore the pre-change system
through the console, then recheck the baseline. Record the observed recovery
before passing the canary gate. Later hardware installation and fourth-device
installation each require separate authorization.

## 5. Roll back and maintain signing trust

- **APT pointer.** On the signing VM, set `PREV_ID` and `PREV_FPR` from the
  recorded good release. Run
  `python3 "$PUBLISHER" --webroot "$WEBROOT" --fingerprint "$PREV_FPR" rollback "$PREV_ID"`.
  Repeat the amd64 APT check with the previous version and digest. If the
  previous Release metadata has expired or the signer is no longer trusted,
  publish the verified previous package set under a fresh ID with the current
  trusted signer. For a first publication with no previous pointer, withdraw
  the candidate endpoint from service.
- **Local artifact snapshot and ISO.** Keep candidate and previous snapshots
  intact, with manifests, package and ISO checksums, and verification records.
  If local artifacts use a `current` symlink, verify the previous snapshot
  and switch atomically using a temporary link on the same filesystem.
  Set `PREV_SNAPSHOT` to the retained absolute directory and
  `ARTIFACT_ROOT` to the local snapshot parent with a symlink named `current`.

  ```bash
  test -L "$ARTIFACT_ROOT/current"
  (cd "$PREV_SNAPSHOT" && sha256sum -c SHA256SUMS)
  switch_dir=$(mktemp -d "$ARTIFACT_ROOT/.rollback.XXXXXX")
  ln -s -- "$PREV_SNAPSHOT" "$switch_dir/current"
  mv -Tf -- "$switch_dir/current" "$ARTIFACT_ROOT/current"
  rmdir -- "$switch_dir"
  ```

  `SHA256SUMS` here is the retained snapshot-wide inventory. Select the
  prior verified ISO and recheck its hash before using it as install media.
  For an already installed system, restore the pre-change disk/configuration
  backup. Switching media or artifact pointers only changes future retrieval.
- **Staged component.** On an authorized test system where only the staged
  component was installed, check ownership with
  `dpkg-query -W flexiwan-agent` and `dpkg-query -L flexiwan-agent`.
  Restore the previous staged package with `sudo dpkg -i "$PREV_DEB"` after
  verifying its retained digest and confirming its versioned slot is vacant.
  If no component was installed before the test, remove the stage with
  `sudo dpkg -r flexiwan-agent`. If activation or migration changed runtime
  paths or state, restore the pre-change system backup and revalidate service.
- **Expiry and rotation.** Track both OpenPGP key expiry and Release
  `Valid-Until`. Refresh Release metadata before expiry by publishing under
  a fresh ID. For planned key rotation, distribute and independently verify
  the replacement fingerprint and update managed `Signed-By` keyrings
  before switching the signer. During overlap test both forward and rollback
  paths, then remove retired trust. Re-sign verified rollback inputs with the
  active trusted key when needed. Keep signature and validity checks enabled.
- **Accidental exposure.** `signing-key.gpg` is the intended public export.
  If that export appeared at an unintended URL, verify its fingerprint and
  contents, then remove the unintended copy and purge any cache. Public-only
  disclosure does not require revocation. If secret key material, the private
  GPG home or signing credentials may have leaked, suspend publication,
  contain the exposure, revoke the affected key and remove its client trust,
  then rotate and re-sign from verified artifacts. Re-run the amd64 checks
  after distributing the replacement trust.
