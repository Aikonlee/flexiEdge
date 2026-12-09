#!/usr/bin/env bash
# Test-only ISO harness for flexiEdge 6.6.6.
#
# Copies a release ISO and replaces the hidden El Torito UEFI FAT image with
# one whose BOOTX64.EFI boots straight into the unattended installer. The
# input ISO, visible ISO-root grub.cfg, visible EFI binary, product source,
# and the host are left unchanged. This script never installs a device.
set -euo pipefail

INSTALL_TIMEOUT="${FLEXI_INSTALL_TIMEOUT:-3600}"
INSTALLED_BOOT_TIMEOUT="${FLEXI_INSTALLED_BOOT_TIMEOUT:-300}"
QCOW_MIN_BYTES=$((8 * 1024 * 1024))

MARKER_INSTALL_COMPLETE='Rebooting'
MARKER_INSTALL_REBOOT='qemu-exit-0-with--no-reboot'
MARKER_LIVE_LOGIN='login:'
MARKER_INSTALLED_GRUB='flexiEdge'
MARKER_INSTALLED_LOGIN='flexiwan-router login:'

usage() {
  echo "Usage: $0 <release.iso> [work-dir]" >&2
  echo "  work-dir must be an absolute private path under /tmp, /var/tmp, or \$HOME." >&2
  echo "  The default work dir is a new directory under /tmp." >&2
}

die() {
  echo "error: $*" >&2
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
    /tmp|/var/tmp|"$home") return 1 ;;
    /tmp/*|/var/tmp/*|"$home"/*) ;;
    *) return 1 ;;
  esac
  case "$path" in
    /opt|/opt/*|/usr|/usr/*|/etc|/etc/*|/boot|/boot/*|/dev|/dev/*|/proc|/proc/*|/sys|/sys/*|/run|/run/*)
      return 1
      ;;
  esac
  return 0
}

find_ovmf() {
  local candidate
  OVMF_CODE=""
  OVMF_VARS_SRC=""
  for candidate in \
    /usr/share/OVMF/OVMF_CODE_4M.fd \
    /usr/share/ovmf/OVMF_CODE_4M.fd \
    /usr/share/edk2/ovmf/OVMF_CODE_4M.fd \
    /usr/share/qemu/ovmf-x86_64-4m-code.bin
  do
    if [[ -f "$candidate" ]]; then
      OVMF_CODE="$candidate"
      break
    fi
  done
  for candidate in \
    /usr/share/OVMF/OVMF_VARS_4M.fd \
    /usr/share/ovmf/OVMF_VARS_4M.fd \
    /usr/share/edk2/ovmf/OVMF_VARS_4M.fd \
    /usr/share/qemu/ovmf-x86_64-4m-vars.bin
  do
    if [[ -f "$candidate" ]]; then
      OVMF_VARS_SRC="$candidate"
      break
    fi
  done
  [[ -n "$OVMF_CODE" && -n "$OVMF_VARS_SRC" ]] || die "OVMF CODE 4M and VARS 4M firmware not found (install the ovmf package). Refusing to boot."
  case "$(basename "$OVMF_CODE")" in
    *4M*|*4m*) ;;
    *) die "OVMF code firmware is not a 4M image: $OVMF_CODE" ;;
  esac
  case "$(basename "$OVMF_VARS_SRC")" in
    *4M*|*4m*) ;;
    *) die "OVMF vars firmware is not a 4M image: $OVMF_VARS_SRC" ;;
  esac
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

sha256_of() {
  sha256sum -- "$1" | awk '{print $1}'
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

kvm_args() {
  KVM_ARGS=()
  if [[ -r /dev/kvm && -w /dev/kvm ]]; then
    KVM_ARGS=(-enable-kvm -cpu host)
  else
    KVM_ARGS=(-cpu qemu64)
  fi
}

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

write_report() {
  local result="$1"
  local matched="$2"
  cat >"$REPORT" <<EOF
result=${result}
release_iso=${RELEASE_ISO}
release_iso_sha256=${RELEASE_SHA256}
test_iso=${TEST_ISO}
test_iso_sha256=${TEST_SHA256}
qcow2=${QCOW}
install_log=${INSTALL_LOG}
installed_boot_log=${INSTALLED_LOG}
el_torito_uefi_lba=${UEFI_LBA:-}
el_torito_uefi_sectors_2048=${UEFI_SECTORS_2048:-}
marker_install_complete=${MARKER_INSTALL_COMPLETE}
marker_install_reboot=${MARKER_INSTALL_REBOOT}
marker_failure_live_login=${MARKER_LIVE_LOGIN}
marker_installed_grub=${MARKER_INSTALLED_GRUB}
marker_installed_login=${MARKER_INSTALLED_LOGIN}
matched_markers=${matched}
EOF
  cat "$REPORT"
}

if [[ $# -lt 1 || $# -gt 2 ]]; then
  usage
  exit 1
fi

RELEASE_ISO="$1"
if [[ ! -f "$RELEASE_ISO" ]]; then
  die "ISO is missing: $RELEASE_ISO"
fi
if [[ -L "$RELEASE_ISO" ]]; then
  RELEASE_ISO=$(readlink -f -- "$RELEASE_ISO")
fi
[[ -f "$RELEASE_ISO" ]] || die "ISO is missing: $RELEASE_ISO"

if [[ $# -eq 2 ]]; then
  WORK_ARG="$2"
  if ! is_private_absolute_workdir "$WORK_ARG"; then
    die "work-dir is not a private absolute path: $WORK_ARG"
  fi
  parent=$(dirname -- "$WORK_ARG")
  [[ -d "$parent" && ! -L "$parent" ]] || die "work-dir parent is not a real directory: $parent"
  if [[ -e "$WORK_ARG" ]]; then
    [[ -d "$WORK_ARG" && ! -L "$WORK_ARG" ]] || die "work-dir exists and is not a private directory: $WORK_ARG"
    [[ "$(stat -c '%u' "$WORK_ARG")" == "$(id -u)" ]] || die "work-dir is not owned by the current user: $WORK_ARG"
    chmod 700 -- "$WORK_ARG"
  else
    mkdir -m 700 -- "$WORK_ARG"
  fi
  WORK=$(readlink -f -- "$WORK_ARG")
else
  WORK=$(mktemp -d /tmp/flexiedge-uefi-unattended.XXXXXX)
  chmod 700 "$WORK"
fi
is_private_absolute_workdir "$WORK" || die "resolved work-dir is not private: $WORK"

need_cmd xorriso
need_cmd grub-mkstandalone
if ! command -v mcopy >/dev/null 2>&1 || ! command -v mdir >/dev/null 2>&1; then
  die "required tool is missing: mtools (mcopy)"
fi
need_cmd qemu-system-x86_64
need_cmd qemu-img
need_cmd dd
need_cmd sha256sum
need_cmd awk
find_ovmf

RELEASE_ISO=$(readlink -f -- "$RELEASE_ISO")
case "$RELEASE_ISO" in
  "$WORK"|"$WORK"/*)
    die "refusing to use a work-dir that contains the release ISO"
    ;;
esac

REPORT="$WORK/report.txt"
INSTALL_LOG="$WORK/install-serial.log"
INSTALLED_LOG="$WORK/installed-boot-serial.log"
TEST_ISO="$WORK/flexiedge-unattended-test.iso"
FAT_IMG="$WORK/eltorito-uefi.fat"
GRUB_CFG="$WORK/unattended-grub.cfg"
EFI_BIN="$WORK/BOOTX64.EFI"
QCOW="$WORK/target.qcow2"
VARS_IMG="$WORK/ovmf-vars-4m.fd"
XORRISO_REPORT="$WORK/el-torito-report.txt"
RELEASE_SHA256=""
TEST_SHA256=""

echo "[unattended-test] work dir: $WORK"
echo "[unattended-test] locating hidden UEFI El Torito image"
set +e
xorriso -indev "$RELEASE_ISO" -report_el_torito plain </dev/null >"$XORRISO_REPORT" 2>"$WORK/xorriso.err"
xorriso_rc=$?
set -e
if (( xorriso_rc != 0 )); then
  die "xorriso -report_el_torito plain failed (see $WORK/xorriso.err)"
fi
parse_uefi_eltorito "$(cat "$XORRISO_REPORT")"
echo "[unattended-test] UEFI El Torito image ${UEFI_IMG_NUM}: LBA ${UEFI_LBA}, ${UEFI_SECTORS_2048} sectors of 2048 bytes"

RELEASE_SHA256=$(sha256_of "$RELEASE_ISO")
echo "[unattended-test] release ISO sha256: $RELEASE_SHA256"

echo "[unattended-test] extracting hidden FAT image (input ISO is not modified)"
dd if="$RELEASE_ISO" of="$FAT_IMG" bs=2048 skip="$UEFI_LBA" count="$UEFI_SECTORS_2048" status=none
fat_bytes=$(stat -c '%s' "$FAT_IMG")
(( fat_bytes == UEFI_SECTORS_2048 * 2048 )) || die "extracted FAT image size ${fat_bytes} does not match El Torito geometry"
mdir -i "$FAT_IMG" ::/EFI/BOOT >/dev/null

cat >"$GRUB_CFG" <<'EOF'
set default=0
set timeout=1
menuentry 'flexiEdge unattended install' {
  search --no-floppy --set=root --file /live/vmlinuz
  linux /live/vmlinuz boot=live components quiet console=ttyS0,115200 flexi_mode=serial flexi_unattended=1 flexi_same_disk=1
  initrd /live/initrd.img
}
EOF

echo "[unattended-test] building test BOOTX64.EFI"
grub-mkstandalone \
  --format=x86_64-efi \
  --output="$EFI_BIN" \
  --locales='' \
  --fonts='' \
  --themes='' \
  --modules='part_gpt part_msdos fat ext2 normal linux search search_fs_uuid configfile all_video serial terminal' \
  "boot/grub/grub.cfg=${GRUB_CFG}"

echo "[unattended-test] replacing ::/EFI/BOOT/BOOTX64.EFI inside the extracted FAT image"
mcopy -o -i "$FAT_IMG" "$EFI_BIN" ::/EFI/BOOT/BOOTX64.EFI
fat_bytes_after=$(stat -c '%s' "$FAT_IMG")
(( fat_bytes_after == fat_bytes )) || die "mcopy changed the FAT image size; refusing to splice it back"

echo "[unattended-test] writing test ISO copy"
cp --reflink=never -- "$RELEASE_ISO" "$TEST_ISO"
dd if="$FAT_IMG" of="$TEST_ISO" bs=2048 seek="$UEFI_LBA" conv=notrunc status=none
sync -f "$TEST_ISO" 2>/dev/null || sync

TEST_SHA256=$(sha256_of "$TEST_ISO")
release_sha_after=$(sha256_of "$RELEASE_ISO")
[[ "$release_sha_after" == "$RELEASE_SHA256" ]] || die "release ISO hash changed; aborting"
[[ "$TEST_SHA256" != "$RELEASE_SHA256" ]] || die "test ISO hash matches the release ISO; El Torito splice had no effect"
echo "[unattended-test] test ISO sha256: $TEST_SHA256"

echo "[unattended-test] creating 20 GiB qcow2 and disposable OVMF vars"
qemu-img create -f qcow2 "$QCOW" 20G
qcow_header_bytes=$(stat -c '%s' "$QCOW")
cp -- "$OVMF_VARS_SRC" "$VARS_IMG"
chmod 600 "$VARS_IMG"

kvm_args
: >"$INSTALL_LOG"
common_qemu_args "$VARS_IMG"
echo "[unattended-test] booting test ISO (timeout ${INSTALL_TIMEOUT}s)"
"${QEMU_BASE[@]}" \
  -serial "file:${INSTALL_LOG}" \
  -drive "file=${QCOW},format=qcow2,if=virtio" \
  -drive "file=${TEST_ISO},format=raw,media=cdrom,readonly=on,if=ide" \
  -boot order=d \
  &
install_pid=$!

install_deadline=$((SECONDS + INSTALL_TIMEOUT))
install_complete=0
while (( SECONDS < install_deadline )); do
  if [[ -s "$INSTALL_LOG" ]] && grep -F -q -- "$MARKER_INSTALL_COMPLETE" "$INSTALL_LOG"; then
    install_complete=1
  fi
  if ! kill -0 "$install_pid" 2>/dev/null; then
    break
  fi
  if (( install_complete == 1 )); then
    # Marker is already on the serial log. Give the guest a short window to reboot.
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

if grep -F -q -- "$MARKER_INSTALL_COMPLETE" "$INSTALL_LOG"; then
  install_complete=1
fi

saw_live_login=0
if grep -F -q -- "$MARKER_LIVE_LOGIN" "$INSTALL_LOG"; then
  saw_live_login=1
fi

install_matched=""
if (( install_complete == 1 )); then
  install_matched="$MARKER_INSTALL_COMPLETE"
elif (( install_rc == 0 )); then
  if (( saw_live_login == 1 )); then
    write_report failure "$MARKER_LIVE_LOGIN"
    die "serial log shows a live login and lacks '${MARKER_INSTALL_COMPLETE}'. A live login is not success."
  fi
  if ! grep -E -q 'Linux version|flexiEdge unattended install|flexi_unattended' "$INSTALL_LOG"; then
    write_report failure "qemu-exit-without-installer-output"
    die "QEMU exited 0 without installer serial output. Refusing to treat a bare exit as a reboot."
  fi
  install_matched="$MARKER_INSTALL_REBOOT"
else
  if (( saw_live_login == 1 )); then
    write_report failure "$MARKER_LIVE_LOGIN"
    die "timed out or failed on a live login (qemu exit ${install_rc}). A live login is not success."
  fi
  write_report failure "install-timeout-or-exit-${install_rc}"
  die "installer did not complete or reboot (qemu exit ${install_rc}). See ${INSTALL_LOG}"
fi

qcow_bytes=$(stat -c '%s' "$QCOW")
if (( qcow_bytes <= qcow_header_bytes || qcow_bytes < QCOW_MIN_BYTES )); then
  write_report failure "header-only-qcow2"
  die "qcow2 is header-only (${qcow_bytes} bytes, created at ${qcow_header_bytes}). Refusing installed-disk boot."
fi
echo "[unattended-test] qcow2 grew to ${qcow_bytes} bytes"

echo "[unattended-test] booting installed disk without CD-ROM (timeout ${INSTALLED_BOOT_TIMEOUT}s)"
: >"$INSTALLED_LOG"
common_qemu_args "$VARS_IMG"
"${QEMU_BASE[@]}" \
  -serial "file:${INSTALLED_LOG}" \
  -drive "file=${QCOW},format=qcow2,if=virtio" \
  -boot c \
  &
boot_pid=$!

boot_deadline=$((SECONDS + INSTALLED_BOOT_TIMEOUT))
boot_matched=""
grub_diag=""
while (( SECONDS < boot_deadline )); do
  if [[ -s "$INSTALLED_LOG" ]]; then
    # GRUB visibility is diagnostic only and must not end the wait.
    if [[ -z "$grub_diag" ]] && grep -F -q -- "$MARKER_INSTALLED_GRUB" "$INSTALLED_LOG"; then
      grub_diag="installed-grub-visible-not-accepted"
    fi
    if grep -F -q -- "$MARKER_INSTALLED_LOGIN" "$INSTALLED_LOG"; then
      boot_matched="$MARKER_INSTALLED_LOGIN"
      break
    fi
  fi
  if ! kill -0 "$boot_pid" 2>/dev/null; then
    break
  fi
  sleep 2
done
stop_pid "$boot_pid"

if [[ -z "$boot_matched" && -s "$INSTALLED_LOG" ]]; then
  if [[ -z "$grub_diag" ]] && grep -F -q -- "$MARKER_INSTALLED_GRUB" "$INSTALLED_LOG"; then
    grub_diag="installed-grub-visible-not-accepted"
  fi
  if grep -F -q -- "$MARKER_INSTALLED_LOGIN" "$INSTALLED_LOG"; then
    boot_matched="$MARKER_INSTALLED_LOGIN"
  fi
fi

if [[ -z "$boot_matched" ]]; then
  write_report failure "${install_matched};installed-boot-marker-missing;login-required;grub-alone-not-accepted${grub_diag:+;${grub_diag}}"
  die "installed-disk boot did not show login (${MARKER_INSTALLED_LOGIN}). GRUB alone (${MARKER_INSTALLED_GRUB}) is not installed-boot acceptance. See ${INSTALLED_LOG}"
fi

release_sha_final=$(sha256_of "$RELEASE_ISO")
[[ "$release_sha_final" == "$RELEASE_SHA256" ]] || die "release ISO hash changed after the run"

write_report success "${install_matched};${boot_matched}"
echo "[unattended-test] success"
exit 0
