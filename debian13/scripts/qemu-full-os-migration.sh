#!/usr/bin/env bash
# Bounded QEMU destructive full-OS migration and rollback harness.
#
# Installs the supported full-ISO path onto disposable qcow2 clones of a
# verified 6.6.6 baseline, then reinstalls 6.6.6 from the release ISO as a
# full-OS rollback. This is not a package-activation test. It never writes
# the caller's baseline, either release ISO, or any real appliance.
#
# Fixed jump-host inputs (read-only):
#   6.6.6 ISO  /home/boler/projects/flexiEdge-debian13/dist/flexiEdge.trixie.6.6.6.iso
#              9b2428133bb6752fd3bcf0405203b19ac8e7e565f21c1d8bbe2bab72bfefdf04
#   6.6.7 ISO  /home/boler/projects/flexiEdge-debian13/dist/flexiEdge.trixie.6.6.7.iso
#              0c77406fa7008c3391caf47f2aba59d93b09a8fc62aebe5b401ff101eda3c380
# Documented baseline identity (not measured here): installed 6.6.6,
# fwagent.py 8776e2a6b9b97d74a3f5bc22bc4a1225bc795e8058bfe0a3d5858a0d8bae4f64
#
# Usage: qemu-full-os-migration.sh <baseline-6.6.6.qcow2> [work-dir]
set -euo pipefail

RELEASE_ISO_666="/home/boler/projects/flexiEdge-debian13/dist/flexiEdge.trixie.6.6.6.iso"
RELEASE_ISO_667="/home/boler/projects/flexiEdge-debian13/dist/flexiEdge.trixie.6.6.7.iso"
EXPECT_SHA_666="9b2428133bb6752fd3bcf0405203b19ac8e7e565f21c1d8bbe2bab72bfefdf04"
EXPECT_SHA_667="0c77406fa7008c3391caf47f2aba59d93b09a8fc62aebe5b401ff101eda3c380"

INSTALL_TIMEOUT="${FLEXI_INSTALL_TIMEOUT:-3600}"
INSTALLED_BOOT_TIMEOUT="${FLEXI_INSTALLED_BOOT_TIMEOUT:-300}"
QCOW_MIN_BYTES=$((8 * 1024 * 1024))

MARKER_INSTALL_COMPLETE='Rebooting'
MARKER_INSTALL_REBOOT='qemu-exit-0-with--no-reboot'
MARKER_LIVE_LOGIN='login:'
MARKER_INSTALLED_GRUB='flexiEdge'
MARKER_INSTALLED_LOGIN='flexiwan-router login:'

usage() {
  echo "Usage: $0 <baseline-6.6.6.qcow2> [work-dir]" >&2
  echo "  work-dir must be an absolute private path under /tmp or \$HOME." >&2
  echo "  The default work dir is a new directory under /tmp." >&2
  echo "  The baseline qcow2 and both release ISOs are never modified." >&2
}

die() {
  local reason="$*"
  echo "error: ${reason}" >&2
  if [[ -n "${WORK:-}" && -d "${WORK}" && -n "${REPORT:-}" ]]; then
    if [[ -z "${PHASE_FAILURE:-}" ]]; then
      PHASE_FAILURE="${reason}"
    fi
    if [[ -n "${BASELINE:-}" && -f "$BASELINE" && ! -L "$BASELINE" ]]; then
      BASELINE_SHA256_FINAL=$(sha256_of "$BASELINE" 2>/dev/null || true)
    fi
    write_report failure "$PHASE_FAILURE" || true
  fi
  exit 1
}

need_cmd() {
  local name="$1"
  command -v "$name" >/dev/null 2>&1 || die "required tool is missing: $name"
}

is_private_absolute_workdir() {
  local path="$1"
  local home="${HOME:-}"
  [[ "$path" == /* ]] || return 1
  [[ "$path" != *$'\n'* ]] || return 1
  case "$path" in
    *..*) return 1 ;;
  esac
  if [[ -z "$home" ]]; then
    home=$(getent passwd "$(id -un)" | awk -F: '{print $6}')
  fi
  [[ -n "$home" && "$home" == /* ]] || return 1
  case "$path" in
    /tmp|"$home") return 1 ;;
    /tmp/*|"$home"/*) ;;
    *) return 1 ;;
  esac
  case "$path" in
    /opt|/opt/*|/usr|/usr/*|/etc|/etc/*|/boot|/boot/*|/dev|/dev/*|/proc|/proc/*|/sys|/sys/*|/run|/run/*)
      return 1
      ;;
  esac
  return 0
}

sha256_of() {
  sha256sum -- "$1" | awk '{print $1}'
}

qcow_virtual_bytes() {
  local info bytes
  info=$(qemu-img info -- "$1") || die "qemu-img info failed: $1"
  bytes=$(awk -F'[()]' '/^virtual size:/ {print $2; exit}' <<<"$info")
  bytes=${bytes%% *}
  [[ "$bytes" =~ ^[0-9]+$ ]] || die "unparsed qcow2 virtual size: $1"
  printf '%s\n' "$bytes"
}

assert_regular_qcow() {
  local path="$1" label="$2" magic virtual
  [[ -f "$path" && ! -L "$path" ]] || die "${label} is missing or not a regular file: $path"
  [[ ! -b "$path" && ! -c "$path" ]] || die "${label} is a device node: $path"
  case "$path" in
    /dev|/dev/*) die "${label} is under /dev: $path" ;;
  esac
  magic=$(od -An -tx1 -N4 -- "$path" | tr -d ' \n')
  [[ "$magic" == "514649fb" ]] || die "${label} is not a qcow2 image: $path"
  virtual=$(qcow_virtual_bytes "$path")
  (( virtual > 0 )) || die "${label} has an empty virtual size: $path"
  printf '%s\n' "$virtual"
}

assert_non_header_qcow() {
  local path="$1" label="$2" bytes virtual
  virtual=$(assert_regular_qcow "$path" "$label")
  bytes=$(stat -c '%s' -- "$path")
  if (( bytes < QCOW_MIN_BYTES )); then
    die "${label} is a header-only qcow2 (${bytes} bytes): $path"
  fi
  printf '%s %s\n' "$bytes" "$virtual"
}

stop_pid() {
  local pid="$1"
  if kill -0 "$pid" 2>/dev/null; then
    kill -TERM "$pid" 2>/dev/null || true
    sleep 1
  fi
  if kill -0 "$pid" 2>/dev/null; then
    kill -KILL "$pid" 2>/dev/null || true
  fi
  wait "$pid" 2>/dev/null || true
}

assert_no_direct_kernel() {
  local arg
  for arg in "$@"; do
    case "$arg" in
      -kernel|-initrd|-kernel=*|-initrd=*)
        die "refusing QEMU direct kernel boot (${arg})"
        ;;
    esac
  done
}

find_ovmf() {
  local candidate resolved
  OVMF_CODE=""
  OVMF_VARS_SRC=""
  for candidate in \
    /usr/share/OVMF/OVMF_CODE_4M.fd \
    /usr/share/ovmf/OVMF_CODE_4M.fd \
    /usr/share/edk2/ovmf/OVMF_CODE_4M.fd \
    /usr/share/qemu/ovmf-x86_64-4m-code.bin
  do
    [[ -f "$candidate" ]] || continue
    case "$candidate" in
      *4M*|*4m*) ;;
      *) continue ;;
    esac
    resolved=$(readlink -f -- "$candidate")
    [[ -f "$resolved" && ! -L "$resolved" ]] || continue
    OVMF_CODE="$resolved"
    break
  done
  for candidate in \
    /usr/share/OVMF/OVMF_VARS_4M.fd \
    /usr/share/ovmf/OVMF_VARS_4M.fd \
    /usr/share/edk2/ovmf/OVMF_VARS_4M.fd \
    /usr/share/qemu/ovmf-x86_64-4m-vars.bin
  do
    [[ -f "$candidate" ]] || continue
    case "$candidate" in
      *4M*|*4m*) ;;
      *) continue ;;
    esac
    resolved=$(readlink -f -- "$candidate")
    [[ -f "$resolved" && ! -L "$resolved" ]] || continue
    OVMF_VARS_SRC="$resolved"
    break
  done
  [[ -n "$OVMF_CODE" && -n "$OVMF_VARS_SRC" ]] \
    || die "OVMF CODE 4M and VARS 4M firmware not found. Refusing to boot."
}

parse_uefi_eltorito() {
  local report="$1"
  local line img_idx
  local -a fields
  UEFI_IMG_NUM=""
  UEFI_LBA=""
  UEFI_SECTORS_2048=""
  while IFS= read -r line; do
    [[ "$line" == *"El Torito boot img"* && "$line" == *"UEFI"* ]] || continue
    read -r -a fields <<<"$line"
    img_idx=-1
    for ((img_idx = 0; img_idx < ${#fields[@]}; img_idx++)); do
      if [[ "${fields[img_idx]}" == "UEFI" ]]; then
        break
      fi
    done
    (( img_idx > 0 && img_idx < ${#fields[@]} )) || continue
    UEFI_IMG_NUM="${fields[img_idx - 1]}"
    UEFI_LBA="${fields[${#fields[@]} - 1]}"
    break
  done <<<"$report"
  [[ -n "$UEFI_IMG_NUM" ]] || die "xorriso -report_el_torito plain did not list a UEFI El Torito image"
  [[ "$UEFI_LBA" =~ ^[0-9]+$ ]] || die "unparsed UEFI El Torito start LBA"
  (( 10#$UEFI_LBA > 0 )) || die "UEFI El Torito start LBA is not a positive integer"

  local blks_line=""
  while IFS= read -r line; do
    [[ "$line" == *"El Torito img blks"* ]] || continue
    read -r -a fields <<<"$line"
    (( ${#fields[@]} >= 2 )) || continue
    [[ "${fields[${#fields[@]} - 2]}" == "$UEFI_IMG_NUM" ]] || continue
    blks_line="$line"
    UEFI_SECTORS_2048="${fields[${#fields[@]} - 1]}"
    break
  done <<<"$report"
  [[ -n "$blks_line" ]] || die "xorriso -report_el_torito plain did not list El Torito img blks for UEFI image ${UEFI_IMG_NUM}"
  [[ "$UEFI_SECTORS_2048" =~ ^[0-9]+$ ]] || die "unparsed UEFI El Torito 2048-byte sector count"
  (( 10#$UEFI_SECTORS_2048 > 0 )) || die "UEFI El Torito 2048-byte sector count is not a positive integer"
}

kvm_args() {
  KVM_ARGS=()
  if [[ -r /dev/kvm && -w /dev/kvm ]]; then
    KVM_ARGS=(-enable-kvm -cpu host)
  else
    KVM_ARGS=(-cpu qemu64)
  fi
}

# UEFI QEMU: OVMF 4M, 4 GiB RAM, 2 vCPUs, two user-mode NICs, -no-reboot.
# Caller appends serial, disk, and (install only) CD-ROM. Never -kernel/-initrd.
common_qemu_args() {
  local vars_img="$1"
  QEMU_BASE=(
    qemu-system-x86_64
    "${KVM_ARGS[@]}"
    -m 4096
    -smp 2
    -machine pc
    -display none
    -monitor none
    -no-reboot
    -drive "if=pflash,format=raw,readonly=on,file=${OVMF_CODE}"
    -drive "if=pflash,format=raw,file=${vars_img}"
    -netdev user,id=net0
    -device virtio-net-pci,netdev=net0
    -netdev user,id=net1
    -device virtio-net-pci,netdev=net1
  )
}

prepare_workdir() {
  local work_arg="$1" parent
  if ! is_private_absolute_workdir "$work_arg"; then
    die "work-dir is not a private absolute path under /tmp or \$HOME: $work_arg"
  fi
  parent=$(dirname -- "$work_arg")
  [[ -d "$parent" && ! -L "$parent" ]] || die "work-dir parent is not a real directory: $parent"
  if [[ -e "$work_arg" ]]; then
    [[ -d "$work_arg" && ! -L "$work_arg" ]] || die "work-dir exists and is not a private directory: $work_arg"
    [[ "$(stat -c '%u' "$work_arg")" == "$(id -u)" ]] || die "work-dir is not owned by the current user: $work_arg"
    chmod 700 -- "$work_arg"
  else
    mkdir -m 700 -- "$work_arg"
  fi
  WORK=$(readlink -f -- "$work_arg")
  is_private_absolute_workdir "$WORK" || die "resolved work-dir is not private: $WORK"
}

# Copy a release ISO into the work dir and splice a hidden El Torito UEFI FAT
# whose BOOTX64.EFI contains the unattended installer config. The release ISO
# is only read.
build_test_iso() {
  local release_iso="$1" test_iso="$2" label="$3"
  local fat_img grub_cfg efi_bin report_file release_before release_after
  local fat_bytes fat_bytes_after xorriso_rc

  fat_img="${WORK}/${label}-eltorito-uefi.fat"
  grub_cfg="${WORK}/${label}-unattended-grub.cfg"
  efi_bin="${WORK}/${label}-BOOTX64.EFI"
  report_file="${WORK}/${label}-el-torito-report.txt"

  case "$test_iso" in
    "$WORK"/*) ;;
    *) die "test ISO path is outside the work dir: $test_iso" ;;
  esac
  case "$release_iso" in
    "$WORK"|"$WORK"/*) die "refusing to read a release ISO from the work dir" ;;
  esac

  echo "[full-os] ${label}: locating hidden UEFI El Torito image"
  set +e
  xorriso -indev "$release_iso" -report_el_torito plain </dev/null >"$report_file" 2>"${WORK}/${label}-xorriso.err"
  xorriso_rc=$?
  set -e
  if (( xorriso_rc != 0 )); then
    die "xorriso -report_el_torito plain failed for ${label} (see ${WORK}/${label}-xorriso.err)"
  fi
  parse_uefi_eltorito "$(cat "$report_file")"
  echo "[full-os] ${label}: UEFI El Torito image ${UEFI_IMG_NUM}: LBA ${UEFI_LBA}, ${UEFI_SECTORS_2048} sectors of 2048 bytes"

  release_before=$(sha256_of "$release_iso")
  echo "[full-os] ${label}: extracting hidden FAT image (release ISO is not modified)"
  dd if="$release_iso" of="$fat_img" bs=2048 skip="$UEFI_LBA" count="$UEFI_SECTORS_2048" status=none
  fat_bytes=$(stat -c '%s' -- "$fat_img")
  (( fat_bytes == UEFI_SECTORS_2048 * 2048 )) || die "${label}: extracted FAT image size ${fat_bytes} does not match El Torito geometry"
  mdir -i "$fat_img" ::/EFI/BOOT >/dev/null

  cat >"$grub_cfg" <<'EOF'
set default=0
set timeout=1
menuentry 'flexiEdge unattended install' {
  search --no-floppy --set=root --file /live/vmlinuz
  linux /live/vmlinuz boot=live components quiet console=ttyS0,115200 flexi_mode=serial flexi_unattended=1 flexi_same_disk=1
  initrd /live/initrd.img
}
EOF

  echo "[full-os] ${label}: building test BOOTX64.EFI"
  grub-mkstandalone \
    --format=x86_64-efi \
    --output="$efi_bin" \
    --locales='' \
    --fonts='' \
    --themes='' \
    --modules='part_gpt part_msdos fat ext2 normal linux search search_fs_uuid configfile all_video serial terminal' \
    "boot/grub/grub.cfg=${grub_cfg}"

  echo "[full-os] ${label}: replacing ::/EFI/BOOT/BOOTX64.EFI inside the extracted FAT image"
  mcopy -o -i "$fat_img" "$efi_bin" ::/EFI/BOOT/BOOTX64.EFI
  fat_bytes_after=$(stat -c '%s' -- "$fat_img")
  (( fat_bytes_after == fat_bytes )) || die "${label}: mcopy changed the FAT image size; refusing to splice it back"

  echo "[full-os] ${label}: writing test ISO copy inside the work dir"
  cp --reflink=never -- "$release_iso" "$test_iso"
  dd if="$fat_img" of="$test_iso" bs=2048 seek="$UEFI_LBA" conv=notrunc status=none
  sync -f "$test_iso" 2>/dev/null || sync

  release_after=$(sha256_of "$release_iso")
  [[ "$release_after" == "$release_before" ]] || die "${label}: release ISO hash changed; aborting"
  TEST_ISO_SHA=$(sha256_of "$test_iso")
  [[ "$TEST_ISO_SHA" != "$release_before" ]] || die "${label}: test ISO hash matches the release ISO; El Torito splice had no effect"
  echo "[full-os] ${label}: test ISO sha256 ${TEST_ISO_SHA}"
}

clone_baseline() {
  local dest="$1"
  case "$dest" in
    "$WORK"/*) ;;
    *) die "clone path is outside the work dir: $dest" ;;
  esac
  [[ ! -e "$dest" ]] || die "clone destination already exists: $dest"
  echo "[full-os] cloning baseline to ${dest}"
  if ! cp --reflink=auto -- "$BASELINE" "$dest"; then
    echo "[full-os] cp --reflink=auto failed; converting with qemu-img" >&2
    rm -f -- "$dest"
    qemu-img convert -f qcow2 -O qcow2 -- "$BASELINE" "$dest"
  fi
  [[ -f "$dest" && ! -L "$dest" ]] || die "clone was not created: $dest"
  chmod 600 -- "$dest"
  assert_non_header_qcow "$dest" "baseline clone" >/dev/null
}

# Returns the install marker on stdout. Dies on live-login or missing completion.
run_install() {
  local qcow="$1" test_iso="$2" install_log="$3" vars_img="$4" label="$5"
  local install_pid install_deadline install_complete install_rc saw_live_login
  local pre_sha post_sha post_bytes post_virtual pre_virtual non_header

  pre_sha=$(sha256_of "$qcow")
  pre_virtual=$(qcow_virtual_bytes "$qcow")
  cp -- "$OVMF_VARS_SRC" "$vars_img"
  chmod 600 -- "$vars_img"

  : >"$install_log"
  common_qemu_args "$vars_img"
  echo "[full-os] ${label}: UEFI install from test ISO (timeout ${INSTALL_TIMEOUT}s)"
  assert_no_direct_kernel "${QEMU_BASE[@]}" -serial "file:${install_log}" \
    -drive "file=${qcow},format=qcow2,if=virtio" \
    -drive "file=${test_iso},format=raw,media=cdrom,readonly=on,if=ide" \
    -boot order=d
  "${QEMU_BASE[@]}" \
    -serial "file:${install_log}" \
    -drive "file=${qcow},format=qcow2,if=virtio" \
    -drive "file=${test_iso},format=raw,media=cdrom,readonly=on,if=ide" \
    -boot order=d \
    &
  install_pid=$!

  install_deadline=$((SECONDS + INSTALL_TIMEOUT))
  install_complete=0
  while (( SECONDS < install_deadline )); do
    if [[ -s "$install_log" ]] && grep -F -q -- "$MARKER_INSTALL_COMPLETE" "$install_log"; then
      install_complete=1
    fi
    if ! kill -0 "$install_pid" 2>/dev/null; then
      break
    fi
    if (( install_complete == 1 )); then
      sleep 2
      if ! kill -0 "$install_pid" 2>/dev/null; then
        break
      fi
      if (( SECONDS + 15 < install_deadline )); then
        sleep 2
        continue
      fi
      break
    fi
    sleep 2
  done

  install_rc=0
  if kill -0 "$install_pid" 2>/dev/null; then
    stop_pid "$install_pid"
    install_rc=124
  else
    set +e
    wait "$install_pid"
    install_rc=$?
    set -e
  fi

  if grep -F -q -- "$MARKER_INSTALL_COMPLETE" "$install_log"; then
    install_complete=1
  fi
  saw_live_login=0
  if grep -F -q -- "$MARKER_LIVE_LOGIN" "$install_log"; then
    saw_live_login=1
  fi

  if (( install_complete == 1 )); then
    INSTALL_MATCHED="$MARKER_INSTALL_COMPLETE"
  elif (( install_rc == 0 )); then
    if (( saw_live_login == 1 )); then
      PHASE_FAILURE="$MARKER_LIVE_LOGIN"
      die "${label}: serial log shows a live login and lacks '${MARKER_INSTALL_COMPLETE}'. A live login is not success."
    fi
    if ! grep -E -q 'Linux version|flexiEdge unattended install|flexi_unattended' "$install_log"; then
      PHASE_FAILURE="qemu-exit-without-installer-output"
      die "${label}: QEMU exited 0 without installer serial output. Refusing to treat a bare exit as a reboot."
    fi
    INSTALL_MATCHED="$MARKER_INSTALL_REBOOT"
  else
    if (( saw_live_login == 1 )); then
      PHASE_FAILURE="$MARKER_LIVE_LOGIN"
      die "${label}: timed out or failed on a live login (qemu exit ${install_rc}). A live login is not success."
    fi
    PHASE_FAILURE="install-timeout-or-exit-${install_rc}"
    die "${label}: installer did not complete or reboot (qemu exit ${install_rc}). See ${install_log}"
  fi

  non_header=$(assert_non_header_qcow "$qcow" "${label} qcow2")
  read -r post_bytes post_virtual <<<"$non_header"
  [[ "$post_virtual" == "$pre_virtual" ]] || die "${label}: qcow2 virtual size changed (${pre_virtual} -> ${post_virtual})"
  post_sha=$(sha256_of "$qcow")
  if [[ "$post_sha" == "$pre_sha" ]]; then
    PHASE_FAILURE="qcow2-unchanged-after-install"
    die "${label}: qcow2 bytes are unchanged after install. Refusing to treat that as a full-OS install."
  fi
  echo "[full-os] ${label}: qcow2 is ${post_bytes} bytes (non-header)"
  QCOW_BYTES="$post_bytes"
}

# Requires the installed appliance login. GRUB visibility is diagnostic only.
run_installed_boot() {
  local qcow="$1" boot_log="$2" vars_img="$3" label="$4"
  local boot_pid boot_deadline grub_diag

  : >"$boot_log"
  common_qemu_args "$vars_img"
  echo "[full-os] ${label}: booting installed disk without CD-ROM (timeout ${INSTALLED_BOOT_TIMEOUT}s)"
  assert_no_direct_kernel "${QEMU_BASE[@]}" -serial "file:${boot_log}" \
    -drive "file=${qcow},format=qcow2,if=virtio" \
    -boot c
  "${QEMU_BASE[@]}" \
    -serial "file:${boot_log}" \
    -drive "file=${qcow},format=qcow2,if=virtio" \
    -boot c \
    &
  boot_pid=$!

  boot_deadline=$((SECONDS + INSTALLED_BOOT_TIMEOUT))
  BOOT_MATCHED=""
  grub_diag=""
  while (( SECONDS < boot_deadline )); do
    if [[ -s "$boot_log" ]]; then
      if [[ -z "$grub_diag" ]] && grep -F -q -- "$MARKER_INSTALLED_GRUB" "$boot_log"; then
        grub_diag="installed-grub-visible-not-accepted"
      fi
      if grep -F -q -- "$MARKER_INSTALLED_LOGIN" "$boot_log"; then
        BOOT_MATCHED="$MARKER_INSTALLED_LOGIN"
        break
      fi
    fi
    if ! kill -0 "$boot_pid" 2>/dev/null; then
      break
    fi
    sleep 2
  done
  stop_pid "$boot_pid"

  if [[ -z "$BOOT_MATCHED" && -s "$boot_log" ]]; then
    if [[ -z "$grub_diag" ]] && grep -F -q -- "$MARKER_INSTALLED_GRUB" "$boot_log"; then
      grub_diag="installed-grub-visible-not-accepted"
    fi
    if grep -F -q -- "$MARKER_INSTALLED_LOGIN" "$boot_log"; then
      BOOT_MATCHED="$MARKER_INSTALLED_LOGIN"
    fi
  fi

  if [[ -z "$BOOT_MATCHED" ]]; then
    PHASE_FAILURE="${INSTALL_MATCHED};installed-boot-marker-missing;login-required;grub-alone-not-accepted${grub_diag:+;${grub_diag}}"
    die "${label}: installed-disk boot did not show '${MARKER_INSTALLED_LOGIN}'. GRUB alone (${MARKER_INSTALLED_GRUB}) is not success. See ${boot_log}"
  fi
}

write_report() {
  local result="$1"
  local matched="$2"
  mkdir -p -- "$WORK"
  cat >"$REPORT" <<EOF
result=${result}
final_result=${result}
baseline_qcow2=${BASELINE:-}
baseline_qcow2_sha256=${BASELINE_SHA256:-}
baseline_qcow2_sha256_final=${BASELINE_SHA256_FINAL:-}
baseline_qcow2_bytes=${BASELINE_BYTES:-}
release_iso_6.6.6=${RELEASE_ISO_666}
release_iso_6.6.6_sha256=${SHA_666:-}
release_iso_6.6.7=${RELEASE_ISO_667}
release_iso_6.6.7_sha256=${SHA_667:-}
test_iso_6.6.6=${TEST_ISO_666}
test_iso_6.6.6_sha256=${TEST_SHA_666:-}
test_iso_6.6.7=${TEST_ISO_667}
test_iso_6.6.7_sha256=${TEST_SHA_667:-}
upgrade_qcow2=${UPGRADE_QCOW}
upgrade_qcow2_bytes=${UPGRADE_QCOW_BYTES:-}
upgrade_install_log=${UPGRADE_INSTALL_LOG}
upgrade_boot_log=${UPGRADE_BOOT_LOG}
rollback_qcow2=${ROLLBACK_QCOW}
rollback_qcow2_bytes=${ROLLBACK_QCOW_BYTES:-}
rollback_install_log=${ROLLBACK_INSTALL_LOG}
rollback_boot_log=${ROLLBACK_BOOT_LOG}
marker_install_complete=${MARKER_INSTALL_COMPLETE}
marker_install_reboot=${MARKER_INSTALL_REBOOT}
marker_failure_live_login=${MARKER_LIVE_LOGIN}
marker_installed_grub=${MARKER_INSTALLED_GRUB}
marker_installed_login=${MARKER_INSTALLED_LOGIN}
upgrade_matched=${UPGRADE_MATCHED:-}
rollback_matched=${ROLLBACK_MATCHED:-}
matched_markers=${matched}
EOF
  cat "$REPORT"
}

on_error() {
  local rc=$?
  trap - ERR
  if [[ -n "${WORK:-}" && -n "${REPORT:-}" && -d "$WORK" ]]; then
    BASELINE_SHA256_FINAL=""
    if [[ -n "${BASELINE:-}" && -f "$BASELINE" ]]; then
      BASELINE_SHA256_FINAL=$(sha256_of "$BASELINE" || true)
    fi
    write_report failure "${PHASE_FAILURE:-command-failed-rc-${rc}}" || true
  fi
  exit "$rc"
}

if [[ $# -lt 1 || $# -gt 2 ]]; then
  usage
  exit 1
fi

BASELINE="$1"
if [[ -L "$BASELINE" ]]; then
  die "refusing to follow a symlink baseline: $BASELINE"
fi
if [[ ! -f "$BASELINE" ]]; then
  die "baseline qcow2 is missing: $BASELINE"
fi
BASELINE=$(readlink -f -- "$BASELINE")
[[ -f "$BASELINE" && ! -L "$BASELINE" ]] || die "baseline qcow2 is missing: $BASELINE"

if [[ $# -eq 2 ]]; then
  prepare_workdir "$2"
else
  WORK=$(mktemp -d /tmp/flexiedge-full-os-migration.XXXXXX)
  chmod 700 "$WORK"
  is_private_absolute_workdir "$WORK" || die "resolved work-dir is not private: $WORK"
fi

case "$BASELINE" in
  "$WORK"|"$WORK"/*) die "refusing to use a baseline inside the work dir" ;;
esac
case "$RELEASE_ISO_666" in
  "$WORK"|"$WORK"/*) die "refusing to use a work dir that contains the 6.6.6 release ISO" ;;
esac
case "$RELEASE_ISO_667" in
  "$WORK"|"$WORK"/*) die "refusing to use a work dir that contains the 6.6.7 release ISO" ;;
esac

REPORT="$WORK/report.txt"
TEST_ISO_666="$WORK/flexiedge-6.6.6-unattended-test.iso"
TEST_ISO_667="$WORK/flexiedge-6.6.7-unattended-test.iso"
UPGRADE_QCOW="$WORK/upgrade-6.6.7.qcow2"
ROLLBACK_QCOW="$WORK/rollback-6.6.6.qcow2"
UPGRADE_INSTALL_LOG="$WORK/upgrade-6.6.7-install-serial.log"
UPGRADE_BOOT_LOG="$WORK/upgrade-6.6.7-boot-serial.log"
ROLLBACK_INSTALL_LOG="$WORK/rollback-6.6.6-install-serial.log"
ROLLBACK_BOOT_LOG="$WORK/rollback-6.6.6-boot-serial.log"
UPGRADE_VARS="$WORK/ovmf-vars-upgrade-4m.fd"
ROLLBACK_VARS="$WORK/ovmf-vars-rollback-4m.fd"
PHASE_FAILURE=""
SHA_666=""
SHA_667=""
TEST_SHA_666=""
TEST_SHA_667=""
UPGRADE_MATCHED=""
ROLLBACK_MATCHED=""
UPGRADE_QCOW_BYTES=""
ROLLBACK_QCOW_BYTES=""
BASELINE_SHA256=""
BASELINE_SHA256_FINAL=""
BASELINE_BYTES=""

trap on_error ERR

need_cmd xorriso
need_cmd grub-mkstandalone
if ! command -v mcopy >/dev/null 2>&1 || ! command -v mdir >/dev/null 2>&1; then
  die "required tool is missing: mtools (mcopy and mdir)"
fi
need_cmd qemu-system-x86_64
need_cmd qemu-img
need_cmd dd
need_cmd sha256sum
need_cmd awk
need_cmd od
need_cmd cp
find_ovmf

echo "[full-os] work dir: $WORK"
assert_regular_qcow "$BASELINE" "baseline" >/dev/null
BASELINE_BYTES=$(stat -c '%s' -- "$BASELINE")
BASELINE_SHA256=$(sha256_of "$BASELINE")
echo "[full-os] baseline sha256: $BASELINE_SHA256"

[[ -f "$RELEASE_ISO_666" ]] || die "6.6.6 release ISO is missing: $RELEASE_ISO_666"
[[ -f "$RELEASE_ISO_667" ]] || die "6.6.7 release ISO is missing: $RELEASE_ISO_667"
RELEASE_ISO_666=$(readlink -f -- "$RELEASE_ISO_666")
RELEASE_ISO_667=$(readlink -f -- "$RELEASE_ISO_667")
[[ -f "$RELEASE_ISO_666" && ! -L "$RELEASE_ISO_666" ]] || die "6.6.6 release ISO is missing: $RELEASE_ISO_666"
[[ -f "$RELEASE_ISO_667" && ! -L "$RELEASE_ISO_667" ]] || die "6.6.7 release ISO is missing: $RELEASE_ISO_667"
[[ ! -b "$RELEASE_ISO_666" && ! -c "$RELEASE_ISO_666" ]] || die "6.6.6 release ISO path is a device"
[[ ! -b "$RELEASE_ISO_667" && ! -c "$RELEASE_ISO_667" ]] || die "6.6.7 release ISO path is a device"
case "$RELEASE_ISO_666" in
  /dev|/dev/*|"$WORK"|"$WORK"/*) die "refusing 6.6.6 release ISO path: $RELEASE_ISO_666" ;;
esac
case "$RELEASE_ISO_667" in
  /dev|/dev/*|"$WORK"|"$WORK"/*) die "refusing 6.6.7 release ISO path: $RELEASE_ISO_667" ;;
esac

SHA_666=$(sha256_of "$RELEASE_ISO_666")
SHA_667=$(sha256_of "$RELEASE_ISO_667")
[[ "$SHA_666" == "$EXPECT_SHA_666" ]] || die "6.6.6 release ISO sha256 ${SHA_666} != ${EXPECT_SHA_666}"
[[ "$SHA_667" == "$EXPECT_SHA_667" ]] || die "6.6.7 release ISO sha256 ${SHA_667} != ${EXPECT_SHA_667}"
echo "[full-os] 6.6.6 release ISO sha256: $SHA_666"
echo "[full-os] 6.6.7 release ISO sha256: $SHA_667"

build_test_iso "$RELEASE_ISO_667" "$TEST_ISO_667" "6.6.7"
TEST_SHA_667="$TEST_ISO_SHA"
build_test_iso "$RELEASE_ISO_666" "$TEST_ISO_666" "6.6.6"
TEST_SHA_666="$TEST_ISO_SHA"

[[ "$(sha256_of "$RELEASE_ISO_666")" == "$EXPECT_SHA_666" ]] || die "6.6.6 release ISO hash changed after test ISO build"
[[ "$(sha256_of "$RELEASE_ISO_667")" == "$EXPECT_SHA_667" ]] || die "6.6.7 release ISO hash changed after test ISO build"
[[ "$(sha256_of "$BASELINE")" == "$BASELINE_SHA256" ]] || die "baseline qcow2 hash changed before install"

clone_baseline "$UPGRADE_QCOW"
kvm_args

PHASE_FAILURE=""
run_install "$UPGRADE_QCOW" "$TEST_ISO_667" "$UPGRADE_INSTALL_LOG" "$UPGRADE_VARS" "6.6.7-upgrade"
UPGRADE_QCOW_BYTES="$QCOW_BYTES"
run_installed_boot "$UPGRADE_QCOW" "$UPGRADE_BOOT_LOG" "$UPGRADE_VARS" "6.6.7-upgrade"
UPGRADE_MATCHED="${INSTALL_MATCHED};${BOOT_MATCHED}"
echo "[full-os] 6.6.7 upgrade matched: ${UPGRADE_MATCHED}"

[[ "$(sha256_of "$BASELINE")" == "$BASELINE_SHA256" ]] || die "baseline qcow2 hash changed during 6.6.7 install"

# Full-OS rollback is a second clone of the original baseline, then a 6.6.6
# release-ISO reinstall. It is not an in-place package rollback.
clone_baseline "$ROLLBACK_QCOW"
run_install "$ROLLBACK_QCOW" "$TEST_ISO_666" "$ROLLBACK_INSTALL_LOG" "$ROLLBACK_VARS" "6.6.6-rollback"
ROLLBACK_QCOW_BYTES="$QCOW_BYTES"
run_installed_boot "$ROLLBACK_QCOW" "$ROLLBACK_BOOT_LOG" "$ROLLBACK_VARS" "6.6.6-rollback"
ROLLBACK_MATCHED="${INSTALL_MATCHED};${BOOT_MATCHED}"
echo "[full-os] 6.6.6 rollback matched: ${ROLLBACK_MATCHED}"

BASELINE_SHA256_FINAL=$(sha256_of "$BASELINE")
[[ "$BASELINE_SHA256_FINAL" == "$BASELINE_SHA256" ]] || die "baseline qcow2 hash changed during the run"
[[ "$(sha256_of "$RELEASE_ISO_666")" == "$EXPECT_SHA_666" ]] || die "6.6.6 release ISO hash changed during the run"
[[ "$(sha256_of "$RELEASE_ISO_667")" == "$EXPECT_SHA_667" ]] || die "6.6.7 release ISO hash changed during the run"

trap - ERR
write_report success "${UPGRADE_MATCHED};${ROLLBACK_MATCHED}"
echo "[full-os] success"
exit 0
