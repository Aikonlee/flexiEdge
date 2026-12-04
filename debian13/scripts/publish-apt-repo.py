#!/usr/bin/env python3
"""Build and atomically select a signed trixie repository in a local webroot.

Serve the webroot itself. Point APT at WEBROOT/current with Signed-By set
to a locally installed copy of current/signing-key.gpg whose fingerprint
was verified out of band. For Cloudflare, bypass caching on /current/*
(including redirects and errors). Cache pool and SHA256 index objects only
by their full URLs. Retain old objects and releases for clients in flight.
Republish with a new release ID. Roll back to an unexpired release with
rollback RELEASE_ID; if expired, publish its original .debs under a new ID.
Use one local filesystem with hard links and an atomic symlink rename, and
give only the publisher account write access. The GPG agent must already
be able to sign noninteractively.
"""

import argparse
import datetime
import email.utils
import fcntl
import gzip
import hashlib
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile

SUITE = "trixie"
INDEX = Path("main/binary-amd64/Packages")
INSTALL = "apt-get install dpkg-dev apt-utils gnupg python3"
RELEASE_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")
FINGERPRINT = re.compile(r"(?:[A-F0-9]{40}|[A-F0-9]{64})")


def run(*args, **kwargs):
    return subprocess.run(args, check=True, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, **kwargs).stdout


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    path.chmod(0o644)


def control_fields(raw):
    fields = {}
    current = None
    for line in raw.decode("utf-8").split("\n"):
        if not line:
            continue
        if line.startswith((" ", "\t")) and current:
            fields[current] += "\n" + line
            continue
        name, sep, value = line.partition(":")
        current = name.lower()
        if not sep or not re.fullmatch(r"[A-Za-z0-9][-A-Za-z0-9]*", name) or current in fields:
            raise ValueError("invalid or duplicate deb control field")
        fields[current] = value.strip()
    return fields


def package_inputs(sources, stage):
    packages = {}
    for number, source in enumerate(sources):
        if not source.is_file() or source.suffix != ".deb" or source.is_symlink():
            raise ValueError(f"expected a regular .deb file: {source}")
        copy = stage / f"input-{number}.deb"
        shutil.copyfile(source, copy)
        fields = control_fields(run("dpkg-deb", "--field", copy))
        subprocess.run(["dpkg-deb", "--contents", copy], check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        name, version, arch = (fields.get(field, "") for field in
                               ("package", "version", "architecture"))
        if not re.fullmatch(r"[a-z0-9][a-z0-9+.-]+", name):
            raise ValueError(f"invalid package name: {source}")
        run("dpkg", "--validate-version", version)
        if not re.fullmatch(r"[0-9A-Za-z.+:~\-]+", version) or arch not in {"amd64", "all"}:
            raise ValueError(f"invalid package version or architecture: {source}")
        for old_name, old_version in packages:
            if name == old_name and not subprocess.run(
                    ["dpkg", "--compare-versions", version, "eq", old_version],
                    check=False).returncode:
                raise ValueError(f"duplicate package/version: {name} {version}")
        sha = digest(copy)
        relative = Path("pool/main") / name[0] / name / sha / f"{name}_{arch}.deb"
        target = stage / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        copy.chmod(0o644)
        copy.rename(target)
        packages[name, version] = (relative, target.stat().st_size, sha, arch)
    return packages


def checked_file(path, size, sha):
    if (not stat.S_ISREG(path.lstat().st_mode)
            or path.stat().st_size != size or digest(path) != sha):
        raise ValueError(f"size, type or SHA256 mismatch: {path}")


def validate_index(data, base, expected=None):
    seen = {}
    for stanza in data.strip().split(b"\n\n"):
        fields = control_fields(stanza)
        name, version, arch, filename, size, sha = (
            fields[key] for key in ("package", "version", "architecture",
                                    "filename", "size", "sha256"))
        if (not re.fullmatch(r"[a-z0-9][a-z0-9+.-]+", name)
                or arch not in {"amd64", "all"} or not re.fullmatch(r"[a-f0-9]{64}", sha)
                or not re.fullmatch(r"[0-9]+", size)):
            raise ValueError("invalid Packages metadata")
        relative = Path("pool/main") / name[0] / name / sha / f"{name}_{arch}.deb"
        if filename != relative.as_posix() or (name, version) in seen:
            raise ValueError("unexpected package filename or duplicate Packages entry")
        checked_file(base / relative, int(size), sha)
        seen[name, version] = (relative, int(size), sha, arch)
    if expected is not None and seen != expected:
        raise ValueError("Packages index does not match the explicit input set")


def directory(path):
    path.mkdir(mode=0o755, exist_ok=True)
    if not stat.S_ISDIR(path.lstat().st_mode):
        raise ValueError(f"expected a real directory: {path}")


def install_object(source, root, relative):
    parent = root
    for part in relative.parts[:-1]:
        parent /= part
        directory(parent)
    target = root / relative
    sha, size = digest(source), source.stat().st_size
    source.chmod(0o644)
    try:
        os.link(source, target)
    except FileExistsError:
        checked_file(target, size, sha)


def date_header(value):
    return email.utils.format_datetime(value, usegmt=True)


def release_bytes(suite, valid_hours, now):
    headers = (f"Suite: {SUITE}\nCodename: {SUITE}\nArchitectures: amd64\n"
               f"Components: main\nDate: {date_header(now)}\n"
               f"Valid-Until: {date_header(now + datetime.timedelta(hours=valid_hours))}\n"
               "Acquire-By-Hash: yes\nSHA256:\n")
    for relative in (INDEX, INDEX.with_suffix(".gz")):
        path = suite / relative
        headers += f" {digest(path)} {path.stat().st_size} {relative.as_posix()}\n"
    return headers.encode("ascii")


def gpg_command(home):
    return ("gpg", "--no-options", "--homedir", str(home), "--batch",
            "--no-tty", "--no-auto-key-retrieve", "--no-auto-key-locate")


def sign(args, version, suite, now):
    home = args.gnupghome.resolve(strict=True)
    info = home.stat()
    if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid()
            or info.st_mode & 0o077 or home == (Path.home() / ".gnupg").resolve()
            or home.is_relative_to(args.webroot)):
        raise ValueError("use a dedicated, private GNUPGHOME outside the webroot")
    gpg = gpg_command(home)
    key = version / "signing-key.gpg"
    key_data = run(*gpg, "--export-options", "export-minimal", "--export", args.fingerprint)
    if not key_data:
        raise ValueError("specified public key is unavailable")
    write(key, key_data)
    write(version / "signing-key.fingerprint", (args.fingerprint + "\n").encode("ascii"))
    write(version / "signing-key.sha256", f"{digest(key)}  {key.name}\n".encode("ascii"))
    write(suite / "Release", release_bytes(suite, args.valid_hours, now))
    for mode, name in (("--clearsign", "InRelease"), ("--detach-sign", "Release.gpg")):
        run(*gpg, "--local-user", args.fingerprint, "--digest-algo", "SHA256",
            "--pinentry-mode", "error", "--armor", "--output", suite / name, mode, suite / "Release")
        (suite / name).chmod(0o644)


def validate_release(version, scratch, fingerprint):
    suite = version / "dists" / SUITE
    key = version / "signing-key.gpg"
    if ((version / "signing-key.fingerprint").read_text().strip() != fingerprint
            or (version / "signing-key.sha256").read_text() != f"{digest(key)}  {key.name}\n"):
        raise ValueError("public key metadata mismatch")
    verified = scratch / "verified-release"
    gpgv = ("gpgv", "--homedir", scratch, "--keyring", key, "--status-fd", "1")
    for files in (("--output", verified, suite / "InRelease"),
                  (suite / "Release.gpg", suite / "Release")):
        status = run(*gpgv, *files).decode("ascii")
        valid = [line.split() for line in status.splitlines() if line.startswith("[GNUPG:] VALIDSIG ")]
        if len(valid) != 1 or valid[0][-1] != fingerprint or valid[0][9] != "8":
            raise ValueError("unexpected signer or signature hash algorithm")
    raw = (suite / "Release").read_bytes()
    if verified.read_bytes() != raw:
        raise ValueError("inline and detached Release contents differ")
    fields = control_fields(raw)
    now = datetime.datetime.now(datetime.timezone.utc)
    expected_headers = {"suite": SUITE, "codename": SUITE, "architectures": "amd64",
                        "components": "main", "acquire-by-hash": "yes"}
    if any(fields.get(name) != value for name, value in expected_headers.items()):
        raise ValueError("unexpected Release headers")
    created = email.utils.parsedate_to_datetime(fields["date"])
    expires = email.utils.parsedate_to_datetime(fields["valid-until"])
    if not created <= now < expires:
        raise ValueError("Release is expired or not yet valid")
    lines = fields["sha256"].splitlines()
    for line, relative in zip(lines[1:], (INDEX, INDEX.with_suffix(".gz")), strict=True):
        sha, size, filename = line.split()
        if filename != relative.as_posix() or not re.fullmatch(r"[a-f0-9]{64}", sha):
            raise ValueError("invalid Release index path or digest")
        checked_file(suite / relative, int(size), sha)
    data = (suite / INDEX).read_bytes()
    if gzip.decompress((suite / INDEX.with_suffix(".gz")).read_bytes()) != data:
        raise ValueError("compressed index differs from Packages")
    return data


def publish(args, scratch, target):
    if os.path.lexists(target):
        raise ValueError("release ID already exists; choose a new ID or use rollback")
    packages = package_inputs(args.debs, scratch)
    indexer = ("apt-ftparchive", "packages", "pool") if shutil.which("apt-ftparchive") else (
        "dpkg-scanpackages", "--multiversion", "--hash", "sha256", "pool", "/dev/null")
    data = run(*indexer, cwd=scratch, env={**os.environ, "LC_ALL": "C",
                                           "APT_CONFIG": "/dev/null"})
    validate_index(data, scratch, packages)

    version = scratch / "version"
    suite = version / "dists" / SUITE
    write(suite / INDEX, data)
    write(suite / INDEX.with_suffix(".gz"), gzip.compress(data, mtime=0))
    sign(args, version, suite, datetime.datetime.now(datetime.timezone.utc))
    validate_release(version, scratch, args.fingerprint)

    for relative, _, _, _ in packages.values():
        install_object(scratch / relative, args.webroot, relative)
    for relative in (INDEX, INDEX.with_suffix(".gz")):
        source = suite / relative
        install_object(source, args.webroot, Path("index-objects/SHA256") / digest(source))
    (version / "pool").symlink_to("../../pool", target_is_directory=True)
    by_hash = suite / INDEX.parent / "by-hash"
    by_hash.symlink_to(os.path.relpath(args.webroot / "index-objects",
                                      target / "dists" / SUITE / INDEX.parent),
                       target_is_directory=True)
    version.rename(target)


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--webroot", required=True, type=Path)
    parser.add_argument("--fingerprint", required=True, help="full primary GPG fingerprint")
    commands = parser.add_subparsers(dest="command", required=True)
    add = commands.add_parser("publish")
    add.add_argument("--gnupghome", required=True, type=Path)
    add.add_argument("--valid-hours", type=int, default=168, help="1 to 720; default 168")
    add.add_argument("release_id")
    add.add_argument("debs", nargs="+", type=Path)
    commands.add_parser("rollback").add_argument("release_id")
    args = parser.parse_args()
    args.fingerprint = args.fingerprint.upper()
    if not FINGERPRINT.fullmatch(args.fingerprint) or not RELEASE_ID.fullmatch(args.release_id):
        parser.error("invalid full fingerprint or release ID")
    needed = ["gpgv"]
    if args.command == "publish":
        if not 1 <= args.valid_hours <= 720:
            parser.error("--valid-hours must be between 1 and 720")
        needed.extend(("dpkg", "dpkg-deb", "gpg"))
        if not shutil.which("apt-ftparchive"):
            needed.append("dpkg-scanpackages")
    missing = [tool for tool in needed if not shutil.which(tool)]
    if missing:
        parser.error(f"missing {', '.join(missing)}; install with: {INSTALL}")

    args.webroot = args.webroot.resolve()
    os.umask(0o022)
    args.webroot.mkdir(parents=True, exist_ok=True)
    lock = os.open(args.webroot / ".publish.lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(lock, "rb") as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)
        current = args.webroot / "current"
        if os.path.lexists(current) and not current.is_symlink():
            raise ValueError("current exists and is not a symlink")
        directory(args.webroot / "releases")
        target = args.webroot / "releases" / args.release_id
        with tempfile.TemporaryDirectory(prefix=".publish-", dir=args.webroot) as tmp:
            scratch = Path(tmp)
            pointer = scratch / "current"
            pointer.symlink_to(Path("releases") / args.release_id, target_is_directory=True)
            if args.command == "publish":
                publish(args, scratch, target)
            else:
                if not stat.S_ISDIR(target.lstat().st_mode):
                    raise ValueError("rollback target is not a release directory")
                data = validate_release(target, scratch, args.fingerprint)
                validate_index(data, args.webroot)
                for relative in (INDEX, INDEX.with_suffix(".gz")):
                    index = target / "dists" / SUITE / relative
                    sha = digest(index)
                    checked_file(index.parent / "by-hash/SHA256" / sha, index.stat().st_size, sha)
            os.replace(pointer, current)
    print(f"Active release {args.release_id}; signing fingerprint {args.fingerprint}")


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as error:
        # In particular, do not forward GnuPG diagnostics or subprocess output.
        sys.exit(f"publish-apt-repo: {Path(error.cmd[0]).name} failed ({error.returncode})")
    except (OSError, ValueError, KeyError) as error:
        sys.exit(f"publish-apt-repo: {error}")
