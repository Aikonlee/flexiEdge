# flexiEdge ISO Builder

This project assembles a self-installing flexiWAN flexiEdge image that provisions the open-source SD-WAN stack during installation. It combines the upstream flexiWAN repositories with Ubuntu Server autoinstall to deliver a reproducible router appliance.

## Debian 13 branch

Branch `debian-13` keeps the Focal autoinstall builder and adds a separate Debian 13 (Trixie) product ISO under `debian13/`. Build that image with `debian13/scripts/build-all.sh`. It does not reuse the Ubuntu 20.04 live ISO.

For a final13 (6.6.7) rebuild, the five top-level component submodules are
pinned in [components.lock.json](components.lock.json). Run
`python3 -B debian13/scripts/verify-component-pins.py` offline to check provenance.
See the [release process](debian13/docs/release-process.md#final13-component-sources)
for materializing build sources before phase 02.

The Trixie installer always shows the target-drive menu, including when only one disk is present, then the destroy warning. The extract gauge reads the squashfs size in Kbytes (not the byte field) and line-buffers updates, so it moves during extraction instead of jumping from 0 to 100. Installer logs go to `/tmp/flexiwan-install.log` only; they are not printed under the dialog.

## Prerequisites

Run the bootstrap script once on the build host (Ubuntu/Debian recommended):

```bash
sudo ./scripts/bootstrap.sh
```

This installs ISO authoring tools (`xorriso`, `cloud-image-utils`, `squashfs-tools`, etc.) required by `scripts/build_iso.sh`.

## Building an ISO

```bash
./scripts/build_iso.sh \
  --flexiwan-version 6.6.0 \
  --ubuntu-url https://releases.ubuntu.com/20.04.6/ubuntu-20.04.6-live-server-amd64.iso
```

Key options:

- `--flexiwan-version` — version string embedded in filenames and metadata (defaults to `6.6.0`).
- `--flexiagent-ref` — pinned git tag/ref for `flexiagent` (defaults to `v6.6.0`; also configurable via `FLEXIAGENT_REF`). Companion pins are `flexirouter` (`v21.01.03`), `flexiroutervpp` (`v26.02-rc0`), `flexiroutersb` (`v21.01.02.09.13-rc0`), and `flexiwancharts` (pinned to annotated tag `6.6.0` created at commit `acc9f21abc1f09792f5a927254004de556f1e1d0`; build also records the resolved commit SHA in `manifest.json` for audit) per `docs/baseline-6.5.x.md`.
- `--ubuntu-url` — alternate base Ubuntu live-server ISO.
- `--output` — custom output path (defaults to `dist/flexiEdge.focal.<version>.iso`).
- `--skip-cache` — avoid packaging local `.deb` files from `cache/packages/`.
- `--keep-workdir` — preserve `.work/staging/` for debugging and post-build manifest verification.

The build output (`.iso` + `.sha256`) is written to the `dist/` directory. Local clones of the flexiWAN repositories are automatically archived into the ISO (all 5 pinned repos — `flexiagent` at `FLEXIAGENT_REF`, `flexirouter` at `v21.01.03`, `flexiroutervpp` at `v26.02-rc0`, `flexiroutersb` at `v21.01.02.09.13-rc0`, and `flexiwancharts` pinned to annotated tag `6.6.0` created at commit `acc9f21abc1f09792f5a927254004de556f1e1d0` — are archived via `git archive` without mutating the working tree) and recorded with their resolved commit SHAs in `nocloud/repos/manifest.json` for audit. The flexiManage baseline remains `6.5.1` while flexiEdge and `flexiagent` are `6.6.0`; compatibility must be validated by QEMU/E2E before release (see `docs/baseline-6.5.x.md`).

## Verifying build artifacts

The default build removes `.work/staging/` after creating the ISO. To verify a newly built ISO alongside its generated `manifest.json`, pass `--keep-workdir` to `scripts/build_iso.sh` and then run `scripts/verify-iso.sh`:

```bash
./scripts/build_iso.sh \
  --flexiwan-version 6.6.0 \
  --keep-workdir

./scripts/verify-iso.sh \
  --iso dist/flexiEdge.focal.6.6.0.iso \
  --manifest .work/staging/nocloud/repos/manifest.json
```

To run the verifier locally without building a full ISO (the same check CI executes), point it at the committed fixture in `tests/fixtures/`:

```bash
./scripts/verify-iso.sh \
  --iso tests/fixtures/flexiEdge.focal.6.6.0.iso \
  --manifest tests/fixtures/manifest.json
```

## Optional: Artifact Signing

ISO images can optionally be signed with a GPG detached signature (`.asc`) using an existing signing key on the release host. No private keys or passphrases are stored in this repository.

```bash
GPG_KEY_ID="<your-gpg-key-id>" ./scripts/sign-iso.sh dist/flexiEdge.focal.6.6.0.iso
```

This creates `dist/flexiEdge.focal.6.6.0.iso.asc`. Recipients can verify the signature with:

```bash
gpg --verify dist/flexiEdge.focal.6.6.0.iso.asc dist/flexiEdge.focal.6.6.0.iso
```

## Installing flexiEdge

1. Boot the target hardware/VM from the generated ISO.
2. Choose **Install flexiWAN router (UEFI)** from the boot menu (serial console option also available).
3. The unattended installer will:
   - Lay down Ubuntu Server with hostname `flexiedge` and admin user `flexiwan` (bootstrap password `flexiwan` is expired automatically via cloud-init `chpasswd.expire` and `chage -d 0`, forcing a password change on first login).
   - Install the base networking and build toolchain.
   - Execute `/cdrom/nocloud/setup-flexiwan.sh` to stage the flexiWAN services.
4. After reboot, log in (set a new strong password when prompted) and place your device token in `/etc/flexiwan/agent/token.txt`.
5. Start the agent if needed:

   ```bash
   sudo systemctl start flexiwan-agent.service
   ```

## Re-running provisioning

If the system needs to be reconfigured:

```bash
sudo /usr/local/sbin/flexiwan-setup --reconfigure
```

or run `config/scripts/recovery-reinstall.sh` from the ISO to locate the best available setup script automatically.

## Layout

- `config/autoinstall/` — Ubuntu autoinstall seed (user-data, meta-data).
- `config/scripts/` — provisioning, recovery helpers, and MOTD.
- `scripts/build_iso.sh` — ISO authoring workflow.
- `scripts/verify-iso.sh` — shell syntax, ISO checksum, and manifest verification.
- `scripts/sign-iso.sh` — optional GPG detached signing helper (`GPG_KEY_ID`).
- `scripts/bootstrap.sh` — dependency installer for the build host.
- `tests/fixtures/` — minimal ISO/SHA256/manifest fixtures used by CI.
- `docs/` — architecture, design notes, and 6.6.0 baseline pins.
- `cache/packages/` — optional offline `.deb` cache injected into the ISO.

## Next steps

- Populate `/etc/flexiwan/agent/token.txt` with a device token from flexiManage to complete registration.
- Extend `config/scripts/setup-flexiwan.sh` with hardware-specific drivers or monitoring agents as required.
- Consider integrating automated tests (e.g., Packer or QEMU CI) to boot the ISO and validate the provisioning flow end-to-end.
