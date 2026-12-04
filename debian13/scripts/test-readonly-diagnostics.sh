#!/bin/bash
set -euo pipefail

scripts=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
bash -n "$scripts/flexiwan-readonly-diagnostics"

python3 - "$scripts" <<'PY'
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

scripts = Path(sys.argv[1])
wrapper = scripts / "flexiwan-readonly-diagnostics"
build = (scripts / "02-build-rootfs.sh").read_text()
installed = "/usr/local/sbin/flexiwan-readonly-diagnostics"
sudoers = "/etc/sudoers.d/flexiwan-readonly-diagnostics"
commands = ("interface", "gre", "vxlan", "ospf")
rule = "admin flexiwan-router = (root) NOPASSWD: NOSETENV: " + ", ".join(
    f"{installed} {command}" for command in commands
)
count = 1  # bash -n above


def check(condition, description):
    global count
    if not condition:
        sys.exit(f"FAIL: {description}")
    count += 1


continued = " " + chr(92) + "\n  "
check(
    continued.join([
        "install -D -o root -g root -m 0755",
        '"$ROOT_DIR/scripts/flexiwan-readonly-diagnostics"',
        f'"$ROOTFS{installed}"',
    ]) in build,
    "wrapper installation path, owner, and mode",
)
check(
    continued.join([
        "install -o root -g root -m 0440 /dev/stdin",
        f'"$ROOTFS{sudoers}" <<\'DIAGNOSTICS_SUDOERS_EOF\'',
    ]) + f"\n{rule}\nDIAGNOSTICS_SUDOERS_EOF\n" in build,
    "exact sudoers commands, owner, and mode",
)
check(
    f'chroot "$ROOTFS" /usr/sbin/visudo -cf {sudoers}\n' in build,
    "sudoers validation in target rootfs",
)

with tempfile.TemporaryDirectory(prefix="diag-") as temp:
    temp = Path(temp)
    mock_wrapper = temp / wrapper.name
    vpp_socket = temp / "vpp.sock"
    ospf_socket = temp / "ospfd.vty"
    source = wrapper.read_text()
    for original, replacement in {
        "/usr/bin/vppctl": temp / "vppctl",
        "/usr/bin/vtysh": temp / "vtysh",
        "/run/vpp/cli.sock": vpp_socket,
        "/run/frr/ospfd.vty": ospf_socket,
    }.items():
        source = source.replace(original, str(replacement))
    mock_wrapper.write_text(source)
    mock_wrapper.chmod(0o700)

    marker = temp / "injected"
    startup = temp / "bash-env"
    startup.write_text(f"/usr/bin/touch {marker}\n")
    environment = dict(os.environ, BASH_ENV=str(startup), DIAGNOSTICS_SENTINEL="inherited")

    def run(*args):
        return subprocess.run(
            [str(mock_wrapper), *args], env=environment, capture_output=True,
            text=True, input="unexpected stdin\n", timeout=5,
        )

    for args in (
        (), ("",), ("show interface",), ("show ipsec sa",), ("interface", "extra"),
        ("ospf", "-c", "configure terminal"), ("gre; id",), ("vxlan\nshow interface",),
        (f"$(touch {marker})",), ("--help",),
    ):
        result = run(*args)
        check(result.returncode == 2 and not result.stdout and not marker.exists(), repr(args))

    for name in ("vppctl", "vtysh"):
        binary = temp / name
        binary.write_text(
            "#!/usr/bin/python3\n"
            "import json, os, sys\n"
            "assert 'DIAGNOSTICS_SENTINEL' not in os.environ\n"
            "assert 'BASH_ENV' not in os.environ\n"
            "assert os.getcwd() == '/' and sys.stdin.read() == ''\n"
            "print(json.dumps(sys.argv))\n"
        )
        binary.chmod(0o700)

    for command in ("interface", "ospf"):
        check(run(command).returncode == 1, f"{command} rejects a missing socket")
    vpp_socket.touch()
    check(run("gre").returncode == 1, "a regular file cannot stand in for a socket")

    # Exercise dispatch without opening sockets, which may be blocked by the sandbox.
    mock_wrapper.write_text(source.replace("-S $socket", "-f $socket"))
    ospf_socket.touch()
    for command, expected in {
        "interface": [temp / "vppctl", "-s", vpp_socket, "show", "interface"],
        "gre": [temp / "vppctl", "-s", vpp_socket, "show", "gre", "tunnel"],
        "vxlan": [temp / "vppctl", "-s", vpp_socket, "show", "vxlan", "tunnel"],
        "ospf": [temp / "vtysh", "-c", "show ip ospf neighbor"],
    }.items():
        result = run(command)
        check(
            result.returncode == 0 and json.loads(result.stdout) == list(map(str, expected))
            and not marker.exists(),
            f"{command} uses the fixed command with a clean environment",
        )
    for command, binary in (("interface", "vppctl"), ("ospf", "vtysh")):
        (temp / binary).unlink()
        result = run(command)
        check(
            result.returncode == 1 and "CLI or socket unavailable" in result.stderr,
            f"{command} rejects a missing binary",
        )

print(f"PASS: {count} checks")
PY
