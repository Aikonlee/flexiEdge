#!/usr/bin/env python3
"""Offline Gate 3 tests with synthetic Debian packages and disposable roots."""

import io
import lzma
import os
from pathlib import Path, PurePosixPath
import runpy
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch


SCRIPT = Path(__file__).with_name("component-activation.py")
gate = runpy.run_path(str(SCRIPT))


def tar(files, extra=None):
    stream = io.BytesIO()
    dirs = {str(parent) for name in files for parent in PurePosixPath(name).parents}
    with tarfile.open(fileobj=stream, mode="w", format=tarfile.GNU_FORMAT) as archive:
        for name in sorted(dirs):
            member = tarfile.TarInfo(f"./{name}" if name != "." else ".")
            member.type = tarfile.DIRTYPE
            member.mode = 0o755
            archive.addfile(member)
        for name, (mode, data) in files.items():
            member = tarfile.TarInfo(f"./{name}")
            member.mode = mode
            member.size = len(data)
            archive.addfile(member, io.BytesIO(data))
        if extra is not None:
            archive.addfile(extra)
    return lzma.compress(stream.getvalue())


def ar_member(name, data):
    header = f"{name:<16}{0:<12}{0:<6}{0:<6}{'100644':<8}{len(data):<10}`\n"
    return header.encode() + data + (b"\n" if len(data) % 2 else b"")


class ActivationTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir="/tmp")
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)
        self.root = self.work / "root"
        self.root.mkdir(mode=0o700)
        self.live = self.root / gate["LIVE"]
        self.allowlist = gate["payload"]()
        previous_umask = os.umask(0o022)
        try:
            for name in self.allowlist:
                (self.live / name).parent.mkdir(parents=True, exist_ok=True)
        finally:
            os.umask(previous_umask)
        self.first = next(iter(self.allowlist))
        self.old = self.live / self.first
        self.old.write_bytes(b"old bytes")
        self.old.chmod(0o711)
        os.utime(self.old, ns=(1_234_567_890, 2_345_678_901))
        self.original = self.old.stat()
        self.unrelated = self.live / "fwupgrade.sh"
        self.unrelated.write_bytes(b"unrelated")
        self.deb = self.work / "candidate.deb"
        self.report = self.work / "attestation.json"
        self.state = self.root / gate["STATE"]
        self.make_package()

    def make_package(self, version=gate["VERSION"], component_version=gate["VERSION"], extra=None):
        control = f"Package: flexiwan-agent\nVersion: {version}\nArchitecture: amd64\n".encode()
        controls = {"control": (0o644, control), "md5sums": (0o644, b""),
                    "preinst": (0o755, b"exit 99\n")}
        slot = gate["SLOT"]
        files = {f"{slot}/{name}": (mode, self.new_bytes(name))
                 for name, mode in self.allowlist.items()}
        files[f"{slot}/component.json"] = (0o644, gate["encode"](
            {"package_version": component_version, "architecture": "amd64"}))
        package = (b"!<arch>\n" + ar_member("debian-binary", b"2.0\n")
                   + ar_member("control.tar.xz", tar(controls))
                   + ar_member("data.tar.xz", tar(files, extra)))
        self.deb.write_bytes(package)
        self.digest = gate["sha"](package)
        self.report.write_bytes(gate["encode"]({
            "signature_verified": True, "sha256": self.digest, "package": gate["PACKAGE"],
            "version": gate["VERSION"], "architecture": gate["ARCH"],
        }))

    @staticmethod
    def new_bytes(name):
        return f"candidate for {name}".encode()

    def activate(self, **kwargs):
        return gate["activate"](self.root, self.deb, self.report, expected_sha=self.digest, **kwargs)

    def rollback(self):
        return gate["rollback"](self.root, expected_sha=self.digest)

    def recover(self, **kwargs):
        return gate["recover"](self.root, expected_sha=self.digest, **kwargs)

    def crash(self, operation):
        pid = os.fork()
        if pid == 0:
            try:
                operation()
            finally:
                os._exit(1)
        _, status = os.waitpid(pid, 0)
        self.assertEqual(os.waitstatus_to_exitcode(status), 73)

    def crash_on_rename(self, operation, target, *, after=False):
        def run():
            original = os.replace

            def replace(source, destination):
                if Path(destination) != target:
                    return original(source, destination)
                if after:
                    original(source, destination)
                os._exit(73)

            os.replace = replace
            operation()

        self.crash(run)

    def assert_baseline(self):
        info = self.old.stat()
        for key in ("st_mode", "st_uid", "st_gid", "st_atime_ns", "st_mtime_ns"):
            self.assertEqual(getattr(info, key), getattr(self.original, key), key)
        self.assertEqual(gate["read_file"](self.old)[0], b"old bytes")
        self.assertEqual([name for name in self.allowlist if (self.live / name).exists()], [self.first])
        self.assertEqual(self.unrelated.read_bytes(), b"unrelated")

    def test_success_rollback_and_idempotence(self):
        self.assertEqual(self.activate(), "activated")
        inode = self.old.stat().st_ino
        self.assertEqual(self.activate(), "already active")
        self.assertEqual(self.old.stat().st_ino, inode)
        for name, mode in self.allowlist.items():
            data, info = gate["read_file"](self.live / name)
            self.assertEqual(data, self.new_bytes(name))
            self.assertEqual(stat.S_IMODE(info.st_mode), mode)
        self.assertEqual(self.rollback(), "rolled back")
        self.assertEqual(self.rollback(), "already rolled back")
        self.assert_baseline()
        self.assertEqual(self.activate(), "activated")
        self.assertEqual(self.rollback(), "rolled back")
        self.assert_baseline()

    def test_failure_after_replacing_two_files_restores_baseline(self):
        def fail(name):
            if name == list(self.allowlist)[1]:
                raise OSError("injected failure")
        with self.assertRaisesRegex(ValueError, "baseline restored.*injected failure"):
            self.activate(after_replace=fail)
        self.assert_baseline()
        self.assertEqual(self.rollback(), "already rolled back")

    def test_tampered_package_and_cli_pin(self):
        result = subprocess.run([sys.executable, "-B", SCRIPT, "--root", self.root, "activate",
                                 "--deb", self.deb, "--attestation", self.report],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 1)
        self.assertIn("pinned package SHA256 mismatch", result.stderr)
        with self.deb.open("ab") as package:
            package.write(b"tamper")
        with self.assertRaisesRegex(ValueError, "pinned package SHA256"):
            self.activate()
        self.assertFalse(self.state.exists())

    def test_control_and_component_identity(self):
        self.assertEqual(gate["SLOT"], "usr/lib/flexiwan-agent-6.6.7-2")
        for changes in ({"version": "6.6.7-3"}, {"component_version": "6.6.7-3"}):
            with self.subTest(changes=changes):
                self.make_package(**changes)
                with self.assertRaisesRegex(ValueError, "identity mismatch"):
                    self.activate()
                self.assertFalse(self.state.exists())

    def test_absent_or_mismatched_attestation(self):
        with self.assertRaisesRegex(ValueError, "attestation required"):
            gate["activate"](self.root, self.deb, None, expected_sha=self.digest)
        self.report.unlink()
        with self.assertRaises(FileNotFoundError):
            self.activate()
        self.report.write_text("{}")
        with self.assertRaisesRegex(ValueError, "attestation mismatch"):
            self.activate()
        self.assertFalse(self.state.exists())

    def test_symlink_escape_and_special_files(self):
        outside = self.work / "outside"
        outside.write_bytes(b"outside bytes")
        self.old.unlink()
        self.old.symlink_to(outside)
        with self.assertRaisesRegex(ValueError, "unsafe file"):
            self.activate()
        self.assertEqual(outside.read_bytes(), b"outside bytes")
        self.old.unlink()
        os.mkfifo(self.old)
        with self.assertRaisesRegex(ValueError, "unsafe file"):
            self.activate()
        self.assertFalse(self.state.exists())

    def test_unsafe_root_and_parent_symlinks(self):
        link = self.work / "link"
        link.symlink_to(self.root)
        for root in (Path("/"), link):
            with self.subTest(root=root), self.assertRaises(ValueError):
                gate["activate"](root, self.deb, self.report, expected_sha=self.digest)
        moved = self.work / "outside"
        self.live.rename(moved)
        self.live.symlink_to(moved)
        with self.assertRaisesRegex(ValueError, "unsafe directory"):
            self.activate()
        self.assertFalse(self.state.exists())

    def test_duplicate_traversal_unexpected_and_link_entries(self):
        slot = gate["SLOT"]
        for name, kind in ((f"{slot}/{self.first}", tarfile.REGTYPE),
                           (f"{slot}/../outside", tarfile.REGTYPE),
                           (f"{slot}/unlisted", tarfile.REGTYPE),
                           (f"{slot}/unlisted", tarfile.SYMTYPE)):
            with self.subTest(name=name, kind=kind):
                extra = tarfile.TarInfo(name)
                extra.type = kind
                self.make_package(extra=extra)
                with self.assertRaisesRegex(ValueError, "tar entry|archive entry"):
                    self.activate()
                self.assertFalse(self.state.exists())

    def test_backup_tampering_refuses_before_live_mutation(self):
        self.activate()
        (self.state / "backup-0").write_bytes(b"tampered")
        with self.assertRaisesRegex(ValueError, "backup SHA256"):
            self.rollback()
        self.assertEqual(self.old.read_bytes(), self.new_bytes(self.first))

    def test_rollback_completes_with_baseline_over_aggregate_cap(self):
        names = list(self.allowlist)[:2]
        blocker = b"y" * 40
        first, second = (self.live / name for name in names)
        first.write_bytes(blocker)
        second.write_bytes(blocker)
        self.assertEqual(self.activate(), "activated")
        # The aggregate limit is captured as a default when snapshot is defined.
        with patch.object(gate["snapshot"], "__defaults__", (64,)):
            self.assertEqual(self.rollback(), "rolled back")
            self.assertEqual(self.recover(), "already rolled back")
        for name in names:
            self.assertEqual(gate["read_file"](self.live / name)[0], blocker)

    def test_default_acl_inheritance_is_stripped(self):
        if shutil.which("setfacl") is None:
            self.skipTest("setfacl unavailable")
        target = self.live / "vpp_api.py"
        target.unlink(missing_ok=True)
        acl = self.live.parent
        result = subprocess.run(["setfacl", "-d", "-m", f"u:{os.getuid()}:r", acl],
                                capture_output=True, text=True)
        if result.returncode != 0:
            self.skipTest("filesystem does not support default ACLs")
        self.addCleanup(subprocess.run, ["setfacl", "-b", acl], capture_output=True)
        self.assertEqual(self.activate(), "activated")
        self.assertFalse(os.listxattr(target))
        self.assertEqual(self.rollback(), "rolled back")
        self.assertFalse(target.exists())

    def test_incomplete_markers_refuse_both_operations(self):
        self.state.mkdir(mode=0o700)
        for operation in (self.activate, self.rollback):
            with self.assertRaises(FileNotFoundError):
                operation()
        (self.state / "marker.json").write_bytes(gate["encode"]({
            "phase": "applying", "inventory_sha256": "0" * 64, "package_sha256": self.digest,
        }))
        (self.state / "marker.json").chmod(0o600)
        for operation in (self.activate, self.rollback):
            with self.assertRaisesRegex(ValueError, "incomplete or invalid"):
                operation()
        self.assert_baseline()

    def test_crash_before_first_marker_refuses_without_live_changes(self):
        self.crash_on_rename(self.activate, self.state / "marker.json")
        with self.assertRaises(FileNotFoundError):
            self.recover()
        self.assert_baseline()

    def test_crash_after_applying_checkpoint_recovers_without_package(self):
        self.crash(lambda: self.activate(checkpoint=lambda phase, name: os._exit(73)))
        self.deb.unlink()
        self.report.unlink()
        self.assertEqual(self.recover(), "rolled back")
        self.assertEqual(self.recover(), "already rolled back")
        self.assert_baseline()

    def test_crash_before_second_live_rename_discards_pending_inode(self):
        second = self.live / list(self.allowlist)[1]
        self.crash_on_rename(self.activate, second)
        self.assertTrue((self.state / gate["PENDING"]).exists())
        self.assertEqual(gate["read_file"](self.old)[0], self.new_bytes(self.first))
        self.assertEqual(self.recover(), "rolled back")
        self.assertFalse((self.state / gate["PENDING"]).exists())
        self.assert_baseline()

    def test_crash_after_live_rename_before_directory_sync(self):
        self.crash_on_rename(self.activate, self.old, after=True)
        self.assertEqual(self.recover(), "rolled back")
        self.assert_baseline()

    def test_crash_before_active_marker_rename_keeps_applying_checkpoint(self):
        def run():
            original = os.replace
            marker = self.state / "marker.json"

            def replace(source, destination):
                if Path(destination) == marker and marker.exists():
                    os._exit(73)
                return original(source, destination)

            os.replace = replace
            self.activate()

        self.crash(run)
        self.assertEqual(gate["decode"]((self.state / "marker.json").read_bytes())["phase"],
                         "applying")
        self.assertEqual(gate["decode"]((self.state / gate["PENDING"]).read_bytes())["phase"],
                         "active")
        self.assertEqual(self.recover(), "rolled back")
        self.assert_baseline()

    def test_interrupted_restore_and_terminal_checkpoint_are_idempotent(self):
        self.activate()
        self.crash_on_rename(self.rollback, self.old)
        self.assertTrue((self.state / gate["PENDING"]).exists())

        def stop_at(phase):
            def checkpoint(current, name):
                if current == phase:
                    os._exit(73)
            self.crash(lambda: self.recover(checkpoint=checkpoint))

        stop_at("restored")
        self.assertEqual(gate["read_file"](self.old)[0], b"old bytes")
        stop_at("rolled-back")
        self.assertEqual(self.recover(), "already rolled back")
        self.assert_baseline()
        self.assertEqual(self.activate(), "activated")
        self.assertEqual(self.recover(), "rolled back")
        self.assert_baseline()

    def test_recover_rejects_tampered_backup_marker_and_inventory(self):
        self.crash(lambda: self.activate(after_replace=lambda name: os._exit(73)))
        for filename, edit, message in (
            ("backup-0", lambda data: b"tampered", "backup SHA256"),
            ("marker.json", lambda data: data.replace(b"applying", b"restoring"),
             "marker SHA256"),
            ("inventory.json", lambda data: data + b" ", "inventory SHA256"),
        ):
            with self.subTest(filename=filename):
                path = self.state / filename
                original = path.read_bytes()
                path.write_bytes(edit(original))
                with self.assertRaisesRegex(ValueError, message):
                    self.recover()
                self.assertEqual(gate["read_file"](self.old)[0], self.new_bytes(self.first))
                path.write_bytes(original)
        self.assertEqual(self.recover(), "rolled back")
        self.assert_baseline()

    def test_recover_rejects_traversal_even_with_matching_hashes(self):
        self.crash(lambda: self.activate(after_replace=lambda name: os._exit(73)))
        path = self.state / "inventory.json"
        inventory = gate["decode"](path.read_bytes())
        inventory["../outside"] = inventory.pop(self.first)
        raw = gate["encode"](inventory)
        path.write_bytes(raw)
        gate["marker"](self.state, "applying", gate["sha"](raw), self.digest)
        with self.assertRaisesRegex(ValueError, "inventory paths"):
            self.recover()
        self.assertEqual(gate["read_file"](self.old)[0], self.new_bytes(self.first))

    def test_recover_rejects_symlinks_and_unexplained_live_bytes(self):
        self.crash(lambda: self.activate(after_replace=lambda name: os._exit(73)))
        outside = self.work / "outside"
        outside.write_bytes(b"outside")
        second = self.live / list(self.allowlist)[1]
        for path in (second, self.state / gate["PENDING"]):
            with self.subTest(path=path):
                path.symlink_to(outside)
                with self.assertRaisesRegex(ValueError, "unsafe"):
                    self.recover()
                path.unlink()
        second.write_bytes(b"unexplained")
        with self.assertRaisesRegex(ValueError, "matches neither"):
            self.recover()
        self.assertEqual(outside.read_bytes(), b"outside")
        self.assertEqual(gate["read_file"](self.old)[0], self.new_bytes(self.first))


if __name__ == "__main__":
    unittest.main(verbosity=2)
