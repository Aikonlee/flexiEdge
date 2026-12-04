#!/usr/bin/env bash
set -euo pipefail

# Usage: test-probe-capabilities.sh ROOTFS
# Run as an ordinary user on a stable, readable offline tree. Requires host
# python3 and getcap (libcap2-bin). Only inspects file metadata.
#
# This check cannot prove that a kernel or mount honors the capabilities,
# that packaging and installation preserve them, or that admin can send ICMP.
# On a later fresh rootfs, run the following from an authorized build session
# in a private network namespace. The ping runs as admin and -e 0 forces a
# raw socket so a successful datagram ping cannot mask a missing capability.
#   unshare --net chroot ROOTFS /bin/sh -ec '
#     ip link set lo up
#     runuser -u admin -- /usr/bin/ping -4 -e 0 -c 1 -W 2 127.0.0.1
#   '
# Installed hardware still needs its own unprivileged admin acceptance check.

if [[ $# -ne 1 || ! -d "$1" ]]; then
  echo "Usage: ${0##*/} ROOTFS" >&2
  exit 2
fi

python3 - "$1" <<'PY'
from collections import deque
from pathlib import Path
import os
import stat
import subprocess
import sys


def resolve_in_root(root, path):
    """Resolve symlinks with absolute targets interpreted inside the rootfs."""
    pending = deque(path.split("/"))
    resolved = []
    links = 0
    while pending:
        part = pending.popleft()
        if part in ("", "."):
            continue
        if part == "..":
            if resolved:
                resolved.pop()
            continue
        candidate = root.joinpath(*resolved, part)
        mode = candidate.lstat().st_mode
        if stat.S_ISLNK(mode):
            links += 1
            if links > 40:
                raise ValueError(f"{path}: too many symbolic links")
            target = os.readlink(candidate)
            if target.startswith("/"):
                resolved.clear()
            pending.extendleft(reversed(target.split("/")))
        else:
            if pending and not stat.S_ISDIR(mode):
                raise ValueError(f"{path}: {candidate} is not a directory")
            resolved.append(part)
    return root.joinpath(*resolved)


def check_probe(root, probe):
    for directory in ("/usr/sbin", "/usr/bin", "/sbin", "/bin"):
        try:
            binary = resolve_in_root(root, f"{directory}/{probe}")
        except FileNotFoundError:
            continue
        mode = binary.stat().st_mode
        if not stat.S_ISREG(mode) or stat.S_IMODE(mode) != 0o755:
            raise ValueError(f"{binary}: expected a regular file with mode 0755")
        result = subprocess.run(
            ["getcap", str(binary)], check=True, capture_output=True, text=True
        )
        if result.stderr or result.stdout.rstrip("\n") != f"{binary} cap_net_raw=ep":
            raise ValueError(f"{binary}: expected exactly cap_net_raw=ep")
        print(f"{probe}: /{binary.relative_to(root)} mode 0755 cap_net_raw=ep")
        return
    raise ValueError(f"{probe}: missing from rootfs probe search path")


try:
    root = Path(sys.argv[1]).resolve(strict=True)
    for probe in ("ping", "fping"):
        check_probe(root, probe)
except (OSError, ValueError, subprocess.CalledProcessError) as error:
    sys.exit(f"Probe capability check failed: {error}")
PY
