#!/usr/bin/env python3
"""Gate 3 offline prototype. Does not implement device-side GPG verification.

Use a private, unmounted fixture with pre-existing live parent directories and
no concurrent tree writers. The caller supplies a trusted external attestation.
An interrupted transaction with an incomplete marker requires inspection.
"""

import argparse
import ast
from contextlib import contextmanager
import fcntl
import hashlib
import io
import json
import lzma
import os
from pathlib import Path, PurePosixPath
import stat
import sys
import tarfile
import tempfile


PACKAGE = "flexiwan-agent"
VERSION = "6.6.7-1"
ARCH = "amd64"
PIN = "583d0d001371a80de4067b416b97160a976d4a826b12ca1c41c0ea7736eb095e"
LIVE = "opt/flexiwan/src/flexiagent"
SLOT = f"usr/lib/{PACKAGE}-{VERSION}"
STATE = ".gate3-component"
LIMIT = 64 * 1024 * 1024
IDENTITY = {"Package": PACKAGE, "Version": VERSION, "Architecture": ARCH}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def encode(value):
    return json.dumps(value, sort_keys=True).encode()


def decode(data):
    def unique(pairs):
        result = dict(pairs)
        require(len(result) == len(pairs), "duplicate JSON key")
        return result

    return json.loads(data, object_pairs_hook=unique)


def payload():
    builder = Path(__file__).with_name("build-agent-deb.py")
    tree = ast.parse(builder.read_bytes())
    assignment, = [node for node in tree.body if isinstance(node, ast.Assign)
                   and any(isinstance(target, ast.Name) and target.id == "PAYLOAD"
                           for target in node.targets)]
    return {name: int(mode, 8) for mode, name in
            (line.split() for line in ast.literal_eval(assignment.value).strip().splitlines())}


def read_file(path, device=None):
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1
            and (device is None or info.st_dev == device), f"unsafe file: {path}")
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_NOATIME)
    with os.fdopen(fd, "rb") as stream:
        current = os.fstat(fd)
        require(os.path.samestat(info, current) and current.st_nlink == 1,
                f"file changed while opening: {path}")
        if device is not None:
            require(not os.listxattr(fd), f"extended attributes unsupported: {path}")
        data = stream.read(LIMIT + 1)
        require(len(data) <= LIMIT, f"oversized file: {path}")
        return data, current


def safe_directory(path, device=None, private=False):
    info = path.lstat()
    require(stat.S_ISDIR(info.st_mode) and (device is None or info.st_dev == device)
            and info.st_uid == os.geteuid() and not info.st_mode & (0o077 if private else 0o022),
            f"unsafe directory: {path}")
    return info


@contextmanager
def disposable_root(root):
    # Restrict operations to /tmp/<private work directory>/<disposable root>.
    require(root.is_absolute() and root.parts[:2] == ("/", "tmp")
            and len(root.parts) == 4 and ".." not in root.parts,
            "root must be /tmp/<private work directory>/<disposable root>")
    require(stat.S_ISDIR(Path("/tmp").lstat().st_mode), "unsafe /tmp")
    parent = safe_directory(root.parent, private=True)
    info = safe_directory(root, parent.st_dev, private=True)
    fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        require(os.path.samestat(os.fstat(fd), info), "root changed while opening")
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield info.st_dev
    finally:
        os.close(fd)


def archive_members(data):
    require(data.startswith(b"!<arch>\n"), "invalid deb ar magic")
    expected = ("debian-binary", "control.tar.xz", "data.tar.xz")
    offset = 8
    result = []
    for name in expected:
        header = data[offset:offset + 60]
        require(len(header) == 60 and header[58:] == b"`\n"
                and header[:16].strip().removesuffix(b"/") == name.encode()
                and header[48:58].strip().isdigit(), f"invalid deb member: {name}")
        size = int(header[48:58])
        start = offset + 60
        end = start + size
        require(end <= len(data) and (not size % 2 or data[end:end + 1] == b"\n"),
                f"truncated or invalid deb member: {name}")
        result.append(data[start:end])
        offset = end + size % 2
    require(offset == len(data) and result[0] == b"2.0\n", "unexpected deb members or format")
    return result[1:]


def checked_tar(compressed, files):
    decoder = lzma.LZMADecompressor(format=lzma.FORMAT_XZ, memlimit=LIMIT)
    data = decoder.decompress(compressed, max_length=LIMIT)
    require(decoder.eof and not decoder.unused_data, "invalid or oversized xz stream")
    directories = {str(parent) for name in files for parent in PurePosixPath(name).parents}
    seen = set()
    result = {}
    end = 0
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:") as archive:
        for member in archive:
            name = member.name.removeprefix("./")
            require(member.offset == end and member.offset_data == end + 512
                    and not member.pax_headers and name not in seen
                    and member.uid == member.gid == member.mtime == 0 and not member.linkname,
                    f"invalid or duplicate tar entry: {member.name}")
            seen.add(name)
            end = member.offset_data + (member.size + 511) // 512 * 512
            if name in directories:
                require(member.type == tarfile.DIRTYPE and member.size == 0
                        and member.mode == 0o755, f"invalid archive directory: {name}")
            else:
                require(name in files and member.type in (tarfile.REGTYPE, tarfile.AREGTYPE)
                        and member.mode == files[name], f"unexpected archive entry: {name}")
                result[name] = archive.extractfile(member).read()
    require(seen == directories | files.keys() and len(data) - end >= 1024
            and not any(data[end:]), "incomplete tar or unexpected trailing data")
    return result


def load_candidate(deb, attestation, expected_sha, allowlist):
    require(attestation is not None, "external signature attestation required")
    data, _ = read_file(deb)
    require(sha(data) == expected_sha, "pinned package SHA256 mismatch")
    report, _ = read_file(attestation)
    report = decode(report)
    require(report == {"signature_verified": True, "sha256": expected_sha,
                               "package": PACKAGE, "version": VERSION, "architecture": ARCH}
            and report["signature_verified"] is True,
            "external signature attestation mismatch")
    control, contents = archive_members(data)
    controls = checked_tar(control, {"control": 0o644, "md5sums": 0o644, "preinst": 0o755})
    fields = {}
    for line in controls["control"].decode().splitlines():
        if line.startswith(" "):
            continue
        field, separator, value = line.partition(":")
        require(separator and field not in fields, "invalid or duplicate control field")
        fields[field] = value.strip()
    require(all(fields.get(key) == value for key, value in IDENTITY.items()),
            "package identity mismatch")
    files = {f"{SLOT}/{name}": mode for name, mode in allowlist.items()}
    manifest = f"{SLOT}/component.json"
    files[manifest] = 0o644
    checked = checked_tar(contents, files)
    component = decode(checked[manifest])
    require(isinstance(component, dict) and component.get("package_version") == VERSION
            and component.get("architecture") == ARCH, "component identity mismatch")
    return {name: checked[f"{SLOT}/{name}"] for name in allowlist}


def metadata(data, info):
    return {"sha256": sha(data), "mode": stat.S_IMODE(info.st_mode),
            "uid": info.st_uid, "gid": info.st_gid,
            "atime": info.st_atime_ns, "mtime": info.st_mtime_ns}


def flush_directory(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def replace(path, data, mode=0o600, baseline=None):
    fd, temporary = tempfile.mkstemp(prefix=".gate3-", dir=path.parent)
    try:
        # A directory default ACL can attach xattrs to the new inode; the
        # transaction later rejects xattrs, so clear them before verification.
        for attribute in os.listxattr(fd):
            os.removexattr(fd, attribute)
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            if baseline is not None:
                info = os.fstat(fd)
                if (info.st_uid, info.st_gid) != (baseline["uid"], baseline["gid"]):
                    os.fchown(fd, baseline["uid"], baseline["gid"])
            os.fchmod(fd, mode)
            if baseline is not None:
                os.utime(fd, ns=(baseline["atime"], baseline["mtime"]))
            os.fsync(fd)
        os.replace(temporary, path)
        flush_directory(path.parent)
    finally:
        Path(temporary).unlink(missing_ok=True)


def live_paths(root, device, allowlist):
    paths = {}
    for name in allowlist:
        current = root
        relative = PurePosixPath(LIVE, name)
        for part in relative.parts[:-1]:
            current /= part
            safe_directory(current, device)
        paths[name] = current / relative.name
    return paths


def current_file(path, device):
    try:
        return read_file(path, device)
    except FileNotFoundError:
        return None


def snapshot(paths, device, aggregate_limit=LIMIT):
    baseline = {}
    total = 0
    for name, path in paths.items():
        entry = current_file(path, device)
        if entry is not None:
            data, info = entry
            total += len(data)
            require(aggregate_limit is None or total <= aggregate_limit,
                    "oversized live snapshot")
            baseline[name] = (data, metadata(data, info))
    return baseline


def current_snapshot(paths, device):
    # Rollback preflight must not be blocked by an aggregate cap: each file is
    # already bounded by LIMIT, and a large legitimate baseline must not strand
    # the transaction in 'restoring'.
    return snapshot(paths, device, aggregate_limit=None)



def marker(state, phase, digest, expected_sha):
    replace(state / "marker.json", encode({"phase": phase, "inventory_sha256": digest,
                                           "package_sha256": expected_sha}))


def prepare(state, candidate, baseline, expected_sha):
    state.mkdir(mode=0o700)
    flush_directory(state.parent)
    inventory = {}
    for index, (name, data) in enumerate(candidate.items()):
        replace(state / f"stage-{index}", data)
        previous = None
        if name in baseline:
            original, previous = baseline[name]
            replace(state / f"backup-{index}", original)
        inventory[name] = {"stage_sha256": sha(data), "baseline": previous}
    raw = encode(inventory)
    replace(state / "inventory.json", raw)
    digest = sha(raw)
    marker(state, "applying", digest, expected_sha)
    return digest


def read_state_file(path, device):
    data, info = read_file(path, device)
    require(info.st_uid == os.geteuid() and stat.S_IMODE(info.st_mode) == 0o600,
            f"unsafe transaction file permissions: {path.name}")
    return data


def load_state(state, device, allowlist, expected_sha, phases):
    safe_directory(state, device, private=True)
    status = decode(read_state_file(state / "marker.json", device))
    require(isinstance(status, dict)
            and set(status) == {"phase", "inventory_sha256", "package_sha256"}
            and status["phase"] in phases and status["package_sha256"] == expected_sha,
            "incomplete or invalid transaction marker")
    raw = read_state_file(state / "inventory.json", device)
    digest = sha(raw)
    require(digest == status["inventory_sha256"], "inventory SHA256 mismatch")
    inventory = decode(raw)
    require(isinstance(inventory, dict) and set(inventory) == set(allowlist),
            "invalid transaction inventory paths")
    expected = {"marker.json", "inventory.json"}
    staged = {}
    backups = {}
    for index, name in enumerate(allowlist):
        record = inventory[name]
        require(isinstance(record, dict) and set(record) == {"baseline", "stage_sha256"},
                "invalid transaction inventory entry")
        stage_name = f"stage-{index}"
        expected.add(stage_name)
        data = read_state_file(state / stage_name, device)
        require(sha(data) == record["stage_sha256"], f"stage SHA256 mismatch: {name}")
        staged[name] = data
        previous = record["baseline"]
        if previous is not None:
            require(isinstance(previous, dict)
                    and set(previous) == {"sha256", "mode", "uid", "gid", "atime", "mtime"}
                    and all(type(previous[key]) is int for key in previous if key != "sha256")
                    and 0 <= previous["mode"] <= 0o7777
                    and previous["uid"] >= 0 and previous["gid"] >= 0, "invalid backup metadata")
            backup_name = f"backup-{index}"
            expected.add(backup_name)
            original = read_state_file(state / backup_name, device)
            require(sha(original) == previous["sha256"], f"backup SHA256 mismatch: {name}")
            backups[name] = (original, previous)
    require(set(os.listdir(state)) == expected, "unexpected transaction state entries")
    return status["phase"], digest, staged, backups


def verify_active(paths, device, allowlist, staged):
    for name, path in paths.items():
        data, info = read_file(path, device)
        require(sha(data) == sha(staged[name]) and stat.S_IMODE(info.st_mode) == allowlist[name],
                f"active file verification failed: {name}")


def verify_baseline(paths, device, backups):
    actual = snapshot(paths, device)
    require(actual == backups, "rollback baseline verification failed")


def restore(paths, device, backups):
    # Validate every destination before writing any of them.
    live = current_snapshot(paths, device)
    for name, path in paths.items():
        if name in backups:
            original, previous = backups[name]
            if live.get(name) != backups[name]:
                replace(path, original, previous["mode"], previous)
        elif name in live:
            path.unlink()
            flush_directory(path.parent)
    verify_baseline(paths, device, backups)


def activate(root, deb, attestation, *, expected_sha=PIN, after_replace=None):
    with disposable_root(root) as device:
        # Supply local artifacts as sibling regular files in the private work directory.
        require(deb.parent == root.parent and
                (attestation is None or attestation.parent == root.parent),
                "package and attestation must be sibling files beside the test root")
        allowlist = payload()
        candidate = load_candidate(deb, attestation, expected_sha, allowlist)
        paths = live_paths(root, device, allowlist)
        state = root / STATE
        if os.path.lexists(state):
            phase, digest, staged, backups = load_state(
                state, device, allowlist, expected_sha, {"active", "rolled-back"})
            require(staged == candidate, "staged bytes differ from pinned package")
            if phase == "active":
                verify_active(paths, device, allowlist, staged)
                return "already active"
            verify_baseline(paths, device, backups)
            marker(state, "applying", digest, expected_sha)
        else:
            baseline = snapshot(paths, device)
            digest = prepare(state, candidate, baseline, expected_sha)
        try:
            _, _, staged, _ = load_state(state, device, allowlist, expected_sha, {"applying"})
            for name, path in paths.items():
                replace(path, staged[name], allowlist[name])
                if after_replace is not None:
                    after_replace(name)
            verify_active(paths, device, allowlist, staged)
            marker(state, "active", digest, expected_sha)
        except (Exception, KeyboardInterrupt) as error:
            try:
                _, _, _, backups = load_state(
                    state, device, allowlist, expected_sha, {"applying", "active"})
                marker(state, "restoring", digest, expected_sha)
                restore(paths, device, backups)
                marker(state, "rolled-back", digest, expected_sha)
            except (Exception, KeyboardInterrupt) as recovery_error:
                raise ValueError(f"activation failed ({error}); rollback failed: {recovery_error}") from recovery_error
            raise ValueError(f"activation failed; baseline restored: {error}") from error
        return "activated"


def rollback(root, *, expected_sha=PIN):
    with disposable_root(root) as device:
        allowlist = payload()
        paths = live_paths(root, device, allowlist)
        state = root / STATE
        phase, digest, staged, backups = load_state(
            state, device, allowlist, expected_sha, {"active", "rolled-back"})
        if phase == "rolled-back":
            verify_baseline(paths, device, backups)
            return "already rolled back"
        verify_active(paths, device, allowlist, staged)
        marker(state, "restoring", digest, expected_sha)
        restore(paths, device, backups)
        marker(state, "rolled-back", digest, expected_sha)
        return "rolled back"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path,
                        help="/tmp/<private work directory>/<disposable root>")
    actions = parser.add_subparsers(dest="action", required=True)
    activation = actions.add_parser("activate")
    activation.add_argument("--deb", required=True, type=Path)
    activation.add_argument("--attestation", required=True, type=Path,
                            help="trusted external JSON with signature_verified=true, "
                                 "sha256, package, version and architecture")
    actions.add_parser("rollback")
    args = parser.parse_args()
    try:
        if args.action == "activate":
            print(activate(args.root, args.deb, args.attestation))
        else:
            print(rollback(args.root))
        return 0
    except (OSError, ValueError, lzma.LZMAError, tarfile.TarError) as error:
        print(f"FAIL-CLOSED: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
