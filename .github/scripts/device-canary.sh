#!/usr/bin/env bash
set -euo pipefail

device=""
mode=""
version=""
confirm=""

while [[ $# -gt 0 ]]; do
  case "$1" in
    --device) device="$2"; shift 2 ;;
    --mode) mode="$2"; shift 2 ;;
    --version) version="$2"; shift 2 ;;
    --confirm) confirm="$2"; shift 2 ;;
    *) echo "Unknown argument: $1" >&2; exit 1 ;;
  esac
done

if [[ ! "$device" =~ ^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$ ]]; then
  echo "Invalid or unsafe device name" >&2
  exit 1
fi
if [[ "$mode" != "preflight" && "$mode" != "apply" && "$mode" != "rollback" ]]; then
  echo "Invalid mode" >&2
  exit 1
fi

allowlist="${FLEXIEDGE_LAB_ALLOWLIST:-}"
if [[ -z "$allowlist" ]]; then
  echo "FAIL CLOSED: FLEXIEDGE_LAB_ALLOWLIST is not configured on the lab runner." >&2
  exit 1
fi
allowed=false
IFS=',' read -r -a lab_targets <<<"$allowlist"
for target in "${lab_targets[@]}"; do
  if [[ "$target" == "$device" ]]; then
    allowed=true
  fi
done
if [[ "$allowed" != "true" ]]; then
  echo "Refusing: $device is not a named target in FLEXIEDGE_LAB_ALLOWLIST." >&2
  exit 1
fi

ssh_alias="flexiedge-lab-$device"
if [[ -z "${FLEXIEDGE_LAB_SSH_CONFIG:-}" || ! -f "$FLEXIEDGE_LAB_SSH_CONFIG" ]]; then
  echo "FAIL CLOSED: FLEXIEDGE_LAB_SSH_CONFIG must point to the documented local SSH config." >&2
  exit 1
fi
if ! command -v ssh >/dev/null 2>&1; then
  echo "FAIL CLOSED: ssh is not installed on the lab runner." >&2
  exit 1
fi
ssh -F "$FLEXIEDGE_LAB_SSH_CONFIG" -o BatchMode=yes -o ConnectTimeout=10 "$ssh_alias" \
  'test "$(hostname -f 2>/dev/null || hostname)" != ""'

if [[ "$mode" == "preflight" ]]; then
  ssh -F "$FLEXIEDGE_LAB_SSH_CONFIG" -o BatchMode=yes -o ConnectTimeout=10 "$ssh_alias" \
    'uname -a; test -d /sys/firmware/efi && echo "UEFI=yes" || echo "UEFI=no"; dpkg-query -W flexiwan-agent 2>/dev/null || true'
  echo "Preflight completed; no device write was performed."
  exit 0
fi

if [[ "$mode" == "apply" ]]; then
  if [[ "$confirm" != "APPLY" ]]; then
    echo "Refusing apply: confirm must be exactly APPLY." >&2
    exit 1
  fi
  if [[ ! "$version" =~ ^[0-9][A-Za-z0-9.+~-]{0,79}$ ]]; then
    echo "Apply requires a valid immutable version." >&2
    exit 1
  fi
elif [[ "$confirm" != "ROLLBACK" ]]; then
  echo "Refusing rollback: confirm must be exactly ROLLBACK." >&2
  exit 1
fi

echo "Refusing $mode: this workflow is a reviewable gate and device writes are intentionally disabled." >&2
exit 1
