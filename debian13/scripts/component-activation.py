#!/usr/bin/env python3
"""Gate 3 offline prototype. Does not implement device-side GPG verification.

Use a private, unmounted fixture with pre-existing live parent directories and
no concurrent tree writers. The caller supplies a trusted external attestation.
Use recover to restore the baseline of a journaled transaction after interruption.
Incomplete preparation and legacy markers require inspection. Journal hashes
check consistency within the private fixture and are unkeyed.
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
PENDING = ".pending"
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


def read_file(path, device=None, *, durable=False):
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
        if durable:
            os.fsync(fd)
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


def replace(path, data, mode=0o600, baseline=None, *, state=None):
    if state is None:
        fd, temporary = tempfile.mkstemp(prefix=".gate3-", dir=path.parent)
    else:
        temporary = state / PENDING
        fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    try:
        with os.fdopen(fd, "wb") as stream:
            # A directory default ACL can attach xattrs to the new inode.
            for attribute in os.listxattr(fd):
                os.removexattr(fd, attribute)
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
        if state is not None and state != path.parent:
            flush_directory(state)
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


def current_file(path, device, *, durable=False):
    try:
        return read_file(path, device, durable=durable)
    except FileNotFoundError:
        return None


def snapshot(paths, device, aggregate_limit=LIMIT, *, durable=False):
    baseline = {}
    total = 0
    for name, path in paths.items():
        entry = current_file(path, device, durable=durable)
        if entry is not None:
            data, info = entry
            total += len(data)
            require(aggregate_limit is None or total <= aggregate_limit,
                    "oversized live snapshot")
            baseline[name] = (data, metadata(data, info))
    return baseline


def flush_live_directories(root, paths):
    directories = {parent for path in paths.values() for parent in path.parents
                   if parent == root or root in parent.parents}
    for directory in sorted(directories, key=lambda path: len(path.parts), reverse=True):
        flush_directory(directory)
    flush_directory(root.parent)


def current_snapshot(paths, device):
    # Rollback preflight must not be blocked by an aggregate cap: each file is
    # already bounded by LIMIT, and a large legitimate baseline must not strand
    # the transaction in 'restoring'.
    return snapshot(paths, device, aggregate_limit=None)



def marker(state, phase, digest, expected_sha):
    status = {"phase": phase, "inventory_sha256": digest, "package_sha256": expected_sha}
    status["marker_sha256"] = sha(encode(status))
    replace(state / "marker.json", encode(status), state=state)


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
    marker(state, "applying", sha(raw), expected_sha)


def read_state_file(path, device):
    data, info = read_file(path, device)
    require(info.st_uid == os.geteuid() and stat.S_IMODE(info.st_mode) == 0o600,
            f"unsafe transaction file permissions: {path.name}")
    return data


def load_state(state, device, allowlist, expected_sha, phases, *, permit_pending=False):
    safe_directory(state, device, private=True)
    status = decode(read_state_file(state / "marker.json", device))
    require(isinstance(status, dict)
            and set(status) == {"phase", "inventory_sha256", "package_sha256", "marker_sha256"}
            and status["phase"] in phases and status["package_sha256"] == expected_sha,
            "incomplete or invalid transaction marker")
    checksum = status.pop("marker_sha256")
    require(checksum == sha(encode(status)), "transaction marker SHA256 mismatch")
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
                    and all(0 <= previous[key] < 2**32 - 1 for key in ("uid", "gid"))
                    and all(-2**63 <= previous[key] < 2**63 for key in ("atime", "mtime")),
                    "invalid backup metadata")
            backup_name = f"backup-{index}"
            expected.add(backup_name)
            original = read_state_file(state / backup_name, device)
            require(sha(original) == previous["sha256"], f"backup SHA256 mismatch: {name}")
            backups[name] = (original, previous)
    entries = set(os.listdir(state))
    if permit_pending and PENDING in entries:
        info = (state / PENDING).lstat()
        require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1
                and info.st_dev == device,
                "unsafe pending transaction file")
        entries.remove(PENDING)
    require(entries == expected, "unexpected transaction state entries")
    return status["phase"], digest, staged, backups


def verify_active(paths, device, allowlist, staged):
    for name, path in paths.items():
        data, info = read_file(path, device)
        require(sha(data) == sha(staged[name]) and stat.S_IMODE(info.st_mode) == allowlist[name],
                f"active file verification failed: {name}")


def verify_baseline(paths, device, backups):
    actual = current_snapshot(paths, device)
    require(actual == backups, "rollback baseline verification failed")


def restore(paths, device, backups, *, state=None, checkpoint=None):
    # Validate every destination before writing any of them.
    live = current_snapshot(paths, device)
    for name, path in paths.items():
        if name in backups:
            original, previous = backups[name]
            if live.get(name) == backups[name]:
                continue
            replace(path, original, previous["mode"], previous, state=state)
        elif name in live:
            path.unlink()
            flush_directory(path.parent)
        else:
            continue
        if checkpoint is not None:
            checkpoint("restored", name)
    verify_baseline(paths, device, backups)


def finish_restore(root, state, paths, device, allowlist, expected_sha, phases, checkpoint):
    phase, digest, staged, backups = load_state(
        state, device, allowlist, expected_sha, phases, permit_pending=True)
    if phase == "rolled-back":
        verify_baseline(paths, device, backups)
    elif phase == "active":
        verify_active(paths, device, allowlist, staged)
    else:
        live = current_snapshot(paths, device)
        for name in paths:
            entry = live.get(name)
            require(entry == backups.get(name) or
                    (entry is not None and entry[0] == staged[name]
                     and entry[1]["mode"] == allowlist[name]),
                    f"live file matches neither baseline nor staged payload: {name}")
    # The scratch inode is never evidence and its contents are never installed
    # by recovery. Remove it only after journal and live preflight.
    (state / PENDING).unlink(missing_ok=True)
    flush_directory(state)
    if phase == "rolled-back":
        return "already rolled back"
    marker(state, "restoring", digest, expected_sha)
    if checkpoint is not None:
        checkpoint("restoring", None)
    restore(paths, device, backups, state=state, checkpoint=checkpoint)
    # An earlier process may have died after rename or unlink, before fsync.
    flush_live_directories(root, paths)
    marker(state, "rolled-back", digest, expected_sha)
    if checkpoint is not None:
        checkpoint("rolled-back", None)
    return "rolled back"


def activate(root, deb, attestation, *, expected_sha=PIN, after_replace=None, checkpoint=None):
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
            baseline = snapshot(paths, device, durable=True)
            flush_live_directories(root, paths)
            prepare(state, candidate, baseline, expected_sha)
        try:
            if checkpoint is not None:
                checkpoint("applying", None)
            _, digest, staged, _ = load_state(state, device, allowlist, expected_sha, {"applying"})
            for name, path in paths.items():
                replace(path, staged[name], allowlist[name], state=state)
                if after_replace is not None:
                    after_replace(name)
            verify_active(paths, device, allowlist, staged)
            marker(state, "active", digest, expected_sha)
        except (Exception, KeyboardInterrupt) as error:
            try:
                finish_restore(root, state, paths, device, allowlist, expected_sha,
                               {"applying", "active"}, None)
            except (Exception, KeyboardInterrupt) as recovery_error:
                raise ValueError(f"activation failed ({error}); rollback failed: {recovery_error}") from recovery_error
            raise ValueError(f"activation failed; baseline restored: {error}") from error
        return "activated"


def rollback(root, *, expected_sha=PIN, checkpoint=None):
    return recover_transaction(root, expected_sha, {"active", "rolled-back"}, checkpoint)


def recover(root, *, expected_sha=PIN, checkpoint=None):
    return recover_transaction(root, expected_sha,
                               {"applying", "restoring", "active", "rolled-back"}, checkpoint)


def recover_transaction(root, expected_sha, phases, checkpoint):
    with disposable_root(root) as device:
        allowlist = payload()
        paths = live_paths(root, device, allowlist)
        return finish_restore(root, root / STATE, paths, device, allowlist,
                              expected_sha, phases, checkpoint)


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
    actions.add_parser("recover")
    args = parser.parse_args()
    try:
        if args.action == "activate":
            print(activate(args.root, args.deb, args.attestation))
        elif args.action == "rollback":
            print(rollback(args.root))
        else:
            print(recover(args.root))
        return 0
    except (OSError, ValueError, lzma.LZMAError, tarfile.TarError) as error:
        print(f"FAIL-CLOSED: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
