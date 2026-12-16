#!/usr/bin/env python3
"""Build an offline flexiwan-agent component from a Phase 02 target rootfs."""

import argparse
from contextlib import ExitStack
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import subprocess
import sys
import tarfile
import tempfile


PACKAGE = "flexiwan-agent"
SOURCE = "opt/flexiwan/src/flexiagent"
RELEASE = "cfd260c3850b428269823c7f72eaa4c416573700"
CANDIDATE_VERSION = "6.6.7"
CANDIDATE_AGENT = "764776e3c193514c1eac07304b4d78244e630d72"
EMBEDDED_AGENT = "de770c8f7071b4310ce06f9b880aad3b0f33ea44"
# Phase 01 records HEAD even when the compatibility patch is applied in place.
PHASE_01_AGENT = "0f20bbef29c7ff285b1e787ad605fc2926c6cefc"
DIRECTORY = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW

# Exact paths reviewed against the embedded snapshot. No config templates,
# migration/upgrade scripts, tests, build tools, or vendored binaries.
PAYLOAD = """
644 LICENSE
644 OPENSOURCE.md
644 applications/com_flexiwan_monitorntop/application.py
644 applications/com_flexiwan_remotevpn/application.py
644 applications/com_flexiwan_remotevpn/application_cfg.py
644 applications/com_flexiwan_remotevpn/scripts/auth.py
644 applications/com_flexiwan_remotevpn/scripts/client-connect.py
644 applications/com_flexiwan_remotevpn/scripts/down.py
644 applications/com_flexiwan_remotevpn/scripts/script_utils.py
644 applications/com_flexiwan_remotevpn/scripts/scripts_logger.py
644 applications/com_flexiwan_remotevpn/scripts/up.py
644 applications/fwapplication_interface.py
644 cli/fwcli_configure_agent.py
644 cli/fwcli_configure_jobs.py
644 cli/fwcli_configure_pppoe.py
644 cli/fwcli_configure_router.py
644 dpdk-devbind.py
644 fw_acl_command_helpers.py
644 fw_fqdn_resolver.py
644 fw_nat_command_helpers.py
644 fw_nat_manager.py
755 fw_os_utils.py
755 fw_traffic_identification.py
644 fw_vpp_coredump_utils.py
755 fwagent.py
755 fwagent_api.py
644 fwagent_cli.py
644 fwapplications_api.py
644 fwapplications_cfg.py
644 fwcfg_database.py
644 fwcfg_request_handler.py
644 fwdhcp_server.py
644 fwexception.py
755 fwfirewall.py
644 fwfrr.py
644 fwglobals.py
644 fwgrub.py
644 fwikev2.py
644 fwjobs.py
644 fwlog.py
644 fwlte.py
644 fwmessage_handler.py
644 fwmultilink.py
755 fwnetplan.py
644 fwnotifications.py
644 fwobject.py
644 fwpolicies.py
755 fwpppoe.py
644 fwqos.py
644 fwrecover_connection.py
644 fwrouter_api.py
644 fwrouter_cfg.py
644 fwroutes.py
644 fwsqlitedict.py
644 fwstats.py
644 fwstun.py
644 fwsystem_api.py
644 fwsystem_cfg.py
644 fwthread.py
644 fwtranslate_add_app_config.py
644 fwtranslate_add_app_install.py
644 fwtranslate_add_application.py
644 fwtranslate_add_cpu_info.py
644 fwtranslate_add_dhcp_config.py
644 fwtranslate_add_firewall_policy.py
644 fwtranslate_add_interface.py
644 fwtranslate_add_lan_nat_policy.py
644 fwtranslate_add_link_monitor.py
644 fwtranslate_add_lte.py
644 fwtranslate_add_multilink_policy.py
644 fwtranslate_add_notifications_config.py
644 fwtranslate_add_ospf.py
644 fwtranslate_add_qos_policy.py
644 fwtranslate_add_qos_traffic_map.py
644 fwtranslate_add_route.py
644 fwtranslate_add_routing_bgp.py
644 fwtranslate_add_routing_filter.py
644 fwtranslate_add_routing_general.py
644 fwtranslate_add_switch.py
644 fwtranslate_add_tunnel.py
644 fwtranslate_add_vrrp_group.py
644 fwtranslate_add_vxlan_config.py
644 fwtranslate_revert.py
644 fwtranslate_start_router.py
644 fwtunnel_stats.py
644 fwutils.py
644 fwwan_monitor.py
644 fwwatchdog.py
644 fwwebsocket.py
755 fwwifi.py
644 os_api.py
755 scripts/pppoe/etc/ppp/ip-down.d/0000usepeerdns_flexiwan
755 scripts/pppoe/etc/ppp/ip-up.d/0000usepeerdns_flexiwan
755 tools/common/fw_vpp_coredump_analyze.py
644 tools/common/fw_vpp_startupconf.py
755 tools/common/fwkill.py
644 tools/fwdump.py
644 tools/stun/__init__.py
644 tools/system_checker/dpdk_supported_nics.json
755 tools/system_checker/fwsystem_checker.py
644 tools/system_checker/fwsystem_checker_common.py
644 tools/system_checker/ubuntu.py
644 vpp_api.py
644 vpp_papi_dummy.py
"""
ALLOWLIST = {
    path: int(mode, 8)
    for mode, path in (line.split() for line in PAYLOAD.strip().splitlines())
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def open_directory(path):
    """Walk an absolute path without following symlinks in any component."""
    with ExitStack() as stack:
        fd = os.open("/", DIRECTORY)
        stack.callback(os.close, fd)
        for part in path.parts[1:]:
            fd = os.open(part, DIRECTORY, dir_fd=fd)
            stack.callback(os.close, fd)
        return os.dup(fd)


def require_protected(info, path):
    require(info.st_uid == info.st_gid == 0, f"expected root:root ownership: {path}")
    require(not info.st_mode & 0o022, f"group/other writable entry: {path}")


def validate_source_tree(directory, path):
    require_protected(os.fstat(directory), path)
    for name in sorted(os.listdir(directory)):
        child = f"{path}/{name}"
        info = os.stat(name, dir_fd=directory, follow_symlinks=False)
        if stat.S_ISDIR(info.st_mode):
            fd = os.open(name, DIRECTORY, dir_fd=directory)
            try:
                validate_source_tree(fd, child)
            finally:
                os.close(fd)
        else:
            require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1,
                    f"expected a regular, single-link file: {child}")
            require_protected(info, child)


def read_input(root, path, allowed_modes, *, protected=False):
    parts = PurePosixPath(path).parts
    with ExitStack() as stack:
        parent = root
        for part in parts[:-1]:
            parent = os.open(part, DIRECTORY, dir_fd=parent)
            stack.callback(os.close, parent)
        fd = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
        with os.fdopen(fd, "rb") as source:
            info = os.fstat(source.fileno())
            mode = stat.S_IMODE(info.st_mode)
            require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1,
                    f"expected a regular, single-link file: {path}")
            if protected:
                require_protected(info, path)
            require(mode in allowed_modes, f"unexpected mode: {path}")
            limit = 32 * 1024 * 1024
            data = source.read(limit + 1)
            require(0 < len(data) <= limit, f"empty or oversized input: {path}")
            return mode, data


def agent_commit(manifest):
    require(isinstance(manifest, dict) and manifest.get("base_os") == "Debian 13 (Trixie)"
            and isinstance(manifest.get("repositories"), list), "invalid Phase 01 build-info")
    agents = [entry for entry in manifest["repositories"]
              if isinstance(entry, dict) and entry.get("name") == "flexiagent"]
    require(len(agents) == 1, "build-info must contain exactly one flexiagent entry")
    agent_entry = agents[0]
    commit = agent_entry.get("commit")
    head_commit = agent_entry.get("head_commit")
    require("commit" not in agent_entry or "head_commit" not in agent_entry
            or commit == head_commit, "conflicting flexiagent commit and head_commit")
    release_version = manifest.get("flexiedge_version")
    if ("head_commit" in agent_entry or "production_ready" in manifest
            or release_version == CANDIDATE_VERSION):
        require(release_version == CANDIDATE_VERSION,
                f"candidate flexiedge_version must be {CANDIDATE_VERSION}")
        require(manifest.get("production_ready") is False,
                "candidate production_ready must be false")
        require(head_commit == CANDIDATE_AGENT, "unexpected flexiagent head_commit in build-info")
        commit = head_commit
    else:
        require(commit in (PHASE_01_AGENT, EMBEDDED_AGENT),
                "unexpected flexiagent commit in Phase 01 build-info")
    return commit


def source_snapshot(rootfs):
    require(rootfs.name == "target-rootfs", "input must be a Phase 02 target-rootfs directory")
    with ExitStack() as stack:
        fd = open_directory(rootfs)
        stack.callback(os.close, fd)
        agent = fd
        for part in PurePosixPath(SOURCE).parts:
            agent = os.open(part, DIRECTORY, dir_fd=agent)
            stack.callback(os.close, agent)
        validate_source_tree(agent, SOURCE)

        manifest_path = "etc/flexiwan/build-info.json"
        input_modes = {
            "usr/lib/os-release": (0o644, 0o755),
            "usr/bin/dpkg": (0o644, 0o755),
            "var/lib/dpkg/status": (0o644, 0o755),
            manifest_path: (0o600, 0o644),
        }
        files = {}
        for path, allowed_modes in input_modes.items():
            try:
                files[path] = read_input(fd, path, allowed_modes, protected=path == manifest_path)
            except OSError as error:
                raise ValueError(f"cannot safely read {path}: {error.strerror}") from error
        for path, mode in ALLOWLIST.items():
            key = f"{SOURCE}/{path}"
            try:
                files[key] = read_input(agent, path, (mode,), protected=True)
            except (OSError, ValueError) as error:
                raise ValueError(f"cannot safely read {key}: {error}") from error

    os_release = files["usr/lib/os-release"][1].decode().splitlines()
    require("ID=debian" in os_release and 'VERSION_ID="13"' in os_release
            and "VERSION_CODENAME=trixie" in os_release, "expected Debian 13 trixie")
    status = [record.splitlines() for record in
              files["var/lib/dpkg/status"][1].decode().split("\n\n")]
    dpkg = [record for record in status if "Package: dpkg" in record]
    require(len(dpkg) == 1 and "Status: install ok installed" in dpkg[0]
            and [line for line in dpkg[0] if line.startswith("Architecture:")] ==
            ["Architecture: amd64"], "target dpkg must be installed for amd64")
    executable = files["usr/bin/dpkg"][1]
    require(files["usr/bin/dpkg"][0] == 0o755
            and executable.startswith(b"\x7fELF\x02\x01\x01")
            and executable[18:20] == b"\x3e\x00", "target dpkg must be an amd64 ELF")
    require(not any("Package: flexiwan-agent" in record for record in status),
            "target dpkg database already contains flexiwan-agent; review its ownership")

    manifest = json.loads(files[manifest_path][1])
    commit = agent_commit(manifest)

    # Canonical JSON hashes path, input mode and bytes, including Phase 02
    # transformations. A digest from the same untrusted tree proves nothing.
    inventory = [[path, mode, hashlib.sha256(data).hexdigest()]
                 for path, (mode, data) in sorted(files.items())]
    digest = hashlib.sha256(json.dumps(inventory, separators=(",", ":")).encode()).hexdigest()
    # Stage reviewed package modes while retaining actual input modes in the digest.
    payload = {path: (mode, files[f"{SOURCE}/{path}"][1]) for path, mode in ALLOWLIST.items()}
    return digest, commit, payload


def write_file(path, data, mode):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    path.chmod(mode)


def verify_archive(archive, option, files, env):
    expected_dirs = {"."}
    for name in files:
        expected_dirs.update(str(parent) for parent in PurePosixPath(name).parents)
    seen = set()
    data = subprocess.check_output(["dpkg-deb", option, archive], env=env)
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:") as members:
        for member in members:
            name = str(PurePosixPath(member.name))
            require(name not in seen and member.uid == member.gid == member.mtime == 0,
                    f"invalid archive metadata: {name}")
            seen.add(name)
            if name in expected_dirs:
                require(member.isdir() and member.mode == 0o755, f"invalid directory: {name}")
            else:
                require(name in files and member.isreg(), f"unexpected archive entry: {name}")
                mode, content = files[name]
                require(member.mode == mode and members.extractfile(member).read() == content,
                        f"archive file mismatch: {name}")
    require(seen == expected_dirs | files.keys(), "archive is missing required entries")


def build(output, version, digest, commit, payload):
    slot = f"usr/lib/{PACKAGE}-{version}"
    files = {f"{slot}/{path}": entry for path, entry in payload.items()}
    files[f"{slot}/component.json"] = (0o644, (json.dumps({
        "architecture": "amd64",
        "package_version": version,
        "reference_release": RELEASE,
        "reference_embedded_agent": commit if commit == CANDIDATE_AGENT else EMBEDDED_AGENT,
        "phase_01_agent_commit": commit,
        "phase_02_input_sha256": digest,
    }, indent=2, sort_keys=True) + "\n").encode())
    control = f"""Package: {PACKAGE}
Version: {version}
Architecture: amd64
Section: admin
Priority: optional
Maintainer: flexiWAN offline build
Description: Staged flexiWAN Agent component for Debian 13
 Versioned Agent source for offline deployment with the Phase 02 runtime.
 Activation and migration from a source installation require separate validation.
"""
    # An occupied slot may be unmanaged or contain local modifications. Refuse
    # even same-version reinstall. A different version has a different slot.
    preinst = f"""#!/bin/sh
set -eu
root=${{DPKG_ROOT:-}}
case "$1" in
    install) ;;
    upgrade)
        old_slot="/usr/lib/{PACKAGE}-${{2:?missing previous version}}"
        old_files=$(dpkg-query --admindir="$root/var/lib/dpkg" -L {PACKAGE})
        found_slot=no
        while IFS= read -r entry; do
            case "$entry" in
                "$old_slot") found_slot=yes ;;
                /.|/usr|/usr/lib|"$old_slot/"*) ;;
                *) echo "flexiwan-agent: unexpected previous payload path" >&2; exit 1 ;;
            esac
        done <<EOF
$old_files
EOF
        [ "$found_slot" = yes ] || exit 1
        ;;
    *) echo "flexiwan-agent: unsupported preinst action" >&2; exit 1 ;;
esac
for parent in "$root/usr" "$root/usr/lib"; do
    if [ -L "$parent" ] || [ ! -d "$parent" ]; then
        echo "flexiwan-agent: unsafe payload parent" >&2
        exit 1
    fi
done
if [ -e "$root/{slot}" ] || [ -L "$root/{slot}" ]; then
    echo "flexiwan-agent: payload slot already exists" >&2
    exit 1
fi
"""
    checksums = "".join(
        f"{hashlib.md5(data, usedforsecurity=False).hexdigest()}  {name}\n"
        for name, (_, data) in sorted(files.items())
    )
    controls = {
        "control": (0o644, control.encode()),
        "md5sums": (0o644, checksums.encode()),
        "preinst": (0o755, preinst.encode()),
    }
    env = {"PATH": os.defpath, "LC_ALL": "C", "TZ": "UTC", "SOURCE_DATE_EPOCH": "0"}
    name = f"{PACKAGE}_{version}_amd64.deb"
    # Exclusive reservation prevents stale artifacts and concurrent publication.
    # SHA256SUMS is written last. Interrupted reservations require a new path.
    output.mkdir(mode=0o755)
    try:
        with tempfile.TemporaryDirectory(dir=output) as temporary:
            work = Path(temporary)
            staging = work / "package"
            for path, (mode, data) in sorted(files.items()):
                write_file(staging / path, data, mode)
            for path, (mode, data) in sorted(controls.items()):
                write_file(staging / "DEBIAN" / path, data, mode)
            for directory, _, _ in os.walk(staging):
                os.chmod(directory, 0o755)
                os.utime(directory, (0, 0))
            for path in (*files, *(f"DEBIAN/{path}" for path in controls)):
                os.utime(staging / path, (0, 0))
            archive = work / name
            subprocess.run(["dpkg-deb", "--root-owner-group", "--threads-max=1", "-Zxz", "-z6",
                            "--build", staging, archive], env=env, check=True,
                           stdout=subprocess.DEVNULL)
            verify_archive(archive, "--fsys-tarfile", files, env)
            verify_archive(archive, "--ctrl-tarfile", controls, env)
            checksum = hashlib.sha256(archive.read_bytes()).hexdigest()
            write_file(work / "SHA256SUMS", f"{checksum}  {name}\n".encode(), 0o644)
            archive.chmod(0o644)
            archive.rename(output / name)
            (work / "SHA256SUMS").rename(output / "SHA256SUMS")
    except BaseException:
        (output / name).unlink(missing_ok=True)
        (output / "SHA256SUMS").unlink(missing_ok=True)
        output.rmdir()
        raise
    print(output / name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("rootfs", type=Path)
    operation = parser.add_mutually_exclusive_group(required=True)
    operation.add_argument("--print-source-digest", action="store_true",
                           help="inventory a trusted Phase 02 tree for later offline verification")
    operation.add_argument("--expected-source-sha256",
                           help="independently recorded SHA-256 of the Phase 02 package inputs")
    parser.add_argument("--version", help="explicit epoch-free Debian package version")
    parser.add_argument("--output-dir", type=Path, help="new directory outside target-rootfs")
    args = parser.parse_args()
    try:
        rootfs = args.rootfs.absolute()
        require(".." not in rootfs.parts, "rootfs path must not contain '..'")
        if args.print_source_digest:
            require(args.version is None and args.output_dir is None,
                    "digest mode does not build a package")
            print(source_snapshot(rootfs)[0])
            return 0
        require(re.fullmatch(r"[0-9a-f]{64}", args.expected_source_sha256),
                "expected a lowercase SHA-256 digest")
        require(args.version and re.fullmatch(r"[0-9][A-Za-z0-9.+~-]{0,79}", args.version),
                "invalid epoch-free Debian version")
        subprocess.run(["dpkg", "--validate-version", args.version], check=True)
        require(args.output_dir is not None, "missing --output-dir")
        output = args.output_dir.absolute()
        require(".." not in output.parts and output != rootfs and rootfs not in output.parents,
                "output must be outside target-rootfs and must not contain '..'")
        os.close(open_directory(output.parent))
        require(not os.path.lexists(output), "output already exists; use a new directory")
        digest, commit, payload = source_snapshot(rootfs)
        require(digest == args.expected_source_sha256, "Phase 02 source digest mismatch")
        build(output, args.version, digest, commit, payload)
        return 0
    except (OSError, ValueError, subprocess.CalledProcessError, tarfile.TarError) as error:
        print(f"FAIL-CLOSED: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
