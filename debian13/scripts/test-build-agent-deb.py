#!/usr/bin/env python3
"""Integration tests for build-agent-deb.py using root-owned fixtures."""

import hashlib
import io
import json
import os
from pathlib import Path
import runpy
import stat
import subprocess
import tarfile
import tempfile
import unittest


BUILDER = Path(__file__).resolve().with_name("build-agent-deb.py")
REPO = BUILDER.parents[2]
SOURCE = "flexiagent"
VERSION = "6.6.5+offline1"
ALLOWLIST = runpy.run_path(str(BUILDER))["ALLOWLIST"]


class CandidateProvenanceTest(unittest.TestCase):
    def test_only_aligned_agent_is_accepted(self):
        validate = runpy.run_path(str(BUILDER))["agent_commit"]
        row = {"name": "flexiagent", "head_commit": "764776e3c193514c1eac07304b4d78244e630d72"}
        manifest = {"base_os": "Debian 13 (Trixie)", "flexiedge_version": "6.6.7",
                    "production_ready": False, "repositories": [row]}
        self.assertEqual(validate(manifest), row["head_commit"])
        row["head_commit"] = "de770c8f7071b4310ce06f9b880aad3b0f33ea44"
        with self.assertRaisesRegex(ValueError, "unexpected flexiagent head_commit"):
            validate(manifest)


@unittest.skipUnless(os.geteuid() == 0 and os.getegid() == 0,
                     "run as root:root to exercise source ownership checks")
class BuildAgentTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.work = Path(temporary.name)
        self.root = self.work / "target-rootfs"
        self.agent = self.root / "opt/flexiwan/src/flexiagent"
        snapshot = subprocess.check_output(["git", "archive", "HEAD", SOURCE], cwd=REPO)
        with tarfile.open(fileobj=io.BytesIO(snapshot)) as archive:
            for entry in archive:
                relative = Path(entry.name)
                if entry.isfile():
                    target = self.agent.parent / relative
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(archive.extractfile(entry).read())
                    target.chmod(0o755 if entry.mode & 0o111 else 0o644)

        # Agent bytes are tracked source. OS/package-manager markers are fixtures,
        # not a bootable Phase 02 image or a claim of runtime compatibility.
        self.fixture("usr/lib/os-release", 'ID=debian\nVERSION_ID="13"\nVERSION_CODENAME=trixie\n')
        self.status = ("Package: dpkg\nStatus: install ok installed\nArchitecture: amd64\n"
                       "Version: 1.22.22\nMaintainer: Test\nDescription: Fixture\n")
        self.fixture("var/lib/dpkg/status", self.status)
        self.elf = b"\x7fELF\x02\x01\x01" + bytes(11) + b"\x3e\x00" + bytes(44)
        self.fixture("usr/bin/dpkg", self.elf, 0o755)
        self.manifest = json.dumps({
            "base_os": "Debian 13 (Trixie)",
            "repositories": [{"name": "flexiagent",
                              "commit": "de770c8f7071b4310ce06f9b880aad3b0f33ea44"}],
        })
        self.fixture("etc/flexiwan/build-info.json", self.manifest)
        for path in ("agent/token.txt", "agent/.versions.yaml", "agent/fwagent_conf.yaml",
                     "agent/uuid", "agent/psk"):
            self.fixture(f"etc/flexiwan/{path}", "test-secret-marker")
        for path in (".git/config", "__pycache__/fwagent.pyc", "token.py", "private.yaml"):
            self.fixture(f"opt/flexiwan/src/flexiagent/{path}", "test-secret-marker")
        self.digest = self.invoke("--print-source-digest").stdout.strip()
        self.output = self.work / "output"

    def fixture(self, path, value, mode=0o644):
        path = self.root / path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(value.encode() if isinstance(value, str) else value)
        path.chmod(mode)
        return path

    def invoke(self, *args, root=None, error=None, env=None):
        result = subprocess.run([BUILDER, root or self.root, *args], text=True,
                                capture_output=True, env=env)
        if error is None:
            self.assertEqual(result.returncode, 0, result.stderr)
        else:
            self.assertNotEqual(result.returncode, 0, result.stdout)
            self.assertIn("FAIL-CLOSED:", result.stderr)
            self.assertIn(error, result.stderr)
        return result

    def build(self, *, version=VERSION, digest=None, output=None, **kwargs):
        return self.invoke("--version", version, "--expected-source-sha256", digest or self.digest,
                           "--output-dir", output or self.output, **kwargs)

    def test_archive_reproducibility_and_install_guard(self):
        archive = Path(self.build().stdout.strip())
        listing = subprocess.check_output(["dpkg-deb", "-c", archive], text=True)
        for line in listing.splitlines():
            self.assertIn("root/root", line)
            path = line.split(maxsplit=5)[-1]
            slot = f"./usr/lib/flexiwan-agent-{VERSION}/"
            self.assertTrue(path.startswith(slot) or path in ("./", "./usr/", "./usr/lib/"), line)
        for excluded in ("/etc/flexiwan", ".git", "__pycache__", "token.py", "private.yaml",
                         "fwagent_conf.yaml", "fwupgrade.sh"):
            self.assertNotIn(excluded, listing)
        self.assertIn("-rwxr-xr-x root/root", listing)
        self.assertIn("/fwagent.py", listing)
        for field, value in (("Package", "flexiwan-agent"), ("Architecture", "amd64"),
                             ("Version", VERSION)):
            self.assertEqual(subprocess.check_output(["dpkg-deb", "-f", archive, field],
                                                     text=True).strip(), value)

        data = archive.read_bytes()
        self.assertEqual((self.output / "SHA256SUMS").read_text(),
                         f"{hashlib.sha256(data).hexdigest()}  {archive.name}\n")
        second = self.work / "second"
        self.fixture("opt/flexiwan/src/flexiagent/__pycache__/stale.pyc", "changed")
        self.build(output=second, env={**os.environ, "SOURCE_DATE_EPOCH": "1777777777",
                                       "TZ": "Pacific/Honolulu", "DPKG_DEB_COMPRESSOR_TYPE": "gzip"})
        self.assertEqual((second / archive.name).read_bytes(), data)
        self.assertEqual((second / "SHA256SUMS").read_bytes(),
                         (self.output / "SHA256SUMS").read_bytes())
        self.build(error="output already exists")
        self.assertEqual(archive.read_bytes(), data)

        extracted = self.work / "unpack"
        subprocess.run(["dpkg-deb", "-x", archive, extracted], check=True)
        installed = extracted / f"usr/lib/flexiwan-agent-{VERSION}"
        self.assertEqual((installed / "fwagent.py").read_bytes(),
                         (self.agent / "fwagent.py").read_bytes())
        self.assertEqual(json.loads((installed / "component.json").read_text())
                         ["phase_02_input_sha256"], self.digest)
        controls = self.work / "controls"
        subprocess.run(["dpkg-deb", "-e", archive, controls], check=True)
        self.assertEqual({p.name for p in controls.iterdir()}, {"control", "md5sums", "preinst"})
        env = {**os.environ, "DPKG_ROOT": str(self.root)}
        subprocess.run([controls / "preinst", "install"], env=env, check=True)
        # An empty directory and a dangling symlink both count as collisions.
        collision = self.root / "usr/lib" / installed.name
        collision.mkdir()
        for _ in range(2):
            result = subprocess.run([controls / "preinst", "install"], env=env,
                                    capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("payload slot already exists", result.stderr)
            if collision.is_dir():
                collision.rmdir()
                collision.symlink_to(self.work / "missing")
        self.assertEqual((self.root / "etc/flexiwan/agent/token.txt").read_text(),
                         "test-secret-marker")

    def test_upgrade_and_rollback_ownership_guard(self):
        previous = "6.6.4"
        old_slot = f"/usr/lib/flexiwan-agent-{previous}"
        current_slot = f"/usr/lib/flexiwan-agent-{VERSION}"
        prefix = "/.\n/usr\n/usr/lib\n"
        db_status = self.status + (
            "\nPackage: flexiwan-agent\nStatus: install ok installed\n"
            f"Architecture: amd64\nVersion: {previous}\nMaintainer: Test\nDescription: Fixture\n"
        )
        env = {**os.environ, "DPKG_ROOT": str(self.root)}
        # Build both packages before adding the simulated installed package.
        for version in (VERSION, previous):
            archive = Path(self.build(version=version, output=self.work / version).stdout.strip())
            subprocess.run(["dpkg-deb", "-e", archive, self.work / f"control-{version}"],
                           check=True)
        self.fixture("var/lib/dpkg/status", db_status)
        file_list = "var/lib/dpkg/info/flexiwan-agent.list"
        self.fixture(file_list, f"{prefix}{old_slot}\n{old_slot}/fwagent.py\n")
        upgrade = [self.work / f"control-{VERSION}/preinst", "upgrade", previous, VERSION]
        subprocess.run(upgrade, env=env, check=True)
        self.fixture(file_list, f"{prefix}{old_slot}\n/opt/flexiwan/src/flexiagent/fwagent.py\n")
        result = subprocess.run(upgrade, env=env, capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("unexpected previous payload path", result.stderr)
        self.fixture("var/lib/dpkg/status", db_status.replace(previous, VERSION))
        self.fixture(file_list, f"{prefix}{current_slot}\n{current_slot}/fwagent.py\n")
        rollback = [self.work / f"control-{previous}/preinst", "upgrade", VERSION, previous]
        subprocess.run(rollback, env=env, check=True)
        (self.root / old_slot.lstrip("/")).mkdir()
        result = subprocess.run(rollback, env=env, capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("payload slot already exists", result.stderr)

    def test_rejects_bad_digest_and_modified_source(self):
        self.build(digest="invalid", error="lowercase SHA-256")
        self.build(digest="0" * 64, error="source digest mismatch")
        source = self.agent / "fwagent.py"
        original = source.read_bytes()
        source.write_bytes(original + b"\n# changed\n")
        self.build(error="source digest mismatch")
        self.assertFalse(self.output.exists())

    def test_preserves_payload_modes_and_hashes_manifest_mode(self):
        manifest = self.root / "etc/flexiwan/build-info.json"
        metadata = json.loads(self.manifest)
        metadata["repositories"].append({"name": "other-repository", "commit": "a" * 40})
        manifest.write_text(json.dumps(metadata))
        manifest.chmod(0o600)
        baseline = self.invoke("--print-source-digest").stdout.strip()
        manifest.chmod(0o644)
        self.assertNotEqual(self.invoke("--print-source-digest").stdout.strip(), baseline)
        manifest.chmod(0o600)

        archive = Path(self.build(digest=baseline).stdout.strip())
        data = subprocess.check_output(["dpkg-deb", "--fsys-tarfile", archive])
        slot = Path(f"usr/lib/flexiwan-agent-{VERSION}")
        expected = {str(slot / path): mode for path, mode in ALLOWLIST.items()}
        expected[str(slot / "component.json")] = 0o644
        with tarfile.open(fileobj=io.BytesIO(data)) as members:
            self.assertEqual({str(Path(member.name)): member.mode
                              for member in members if member.isfile()}, expected)
        self.assertEqual(stat.S_IMODE(manifest.stat().st_mode), 0o600)

    def test_rejects_unsafe_entries_outside_the_package_allowlist(self):
        directory = self.agent / "__pycache__"
        source = directory / "fwagent.pyc"
        for path, mode in ((source, 0o664), (directory, 0o775), (self.agent, 0o775)):
            with self.subTest(path=path):
                relative = path.relative_to(self.root)
                original_mode = stat.S_IMODE(path.stat().st_mode)
                path.chmod(mode)
                os.chown(path, 1000, 1000)
                try:
                    error = f"expected root:root ownership: {relative}"
                    self.invoke("--print-source-digest", error=error)
                    self.build(error=error)
                    os.chown(path, 0, 0)
                    self.build(error=f"group/other writable entry: {relative}")
                finally:
                    os.chown(path, 0, 0)
                    path.chmod(original_mode)

        source.unlink()
        source.symlink_to(self.root / "etc/flexiwan/build-info.json")
        error = f"expected a regular, single-link file: {source.relative_to(self.root)}"
        self.invoke("--print-source-digest", error=error)
        self.build(error=error)
        source.unlink()
        os.mkfifo(source, 0o644)
        self.build(error=error)
        self.assertFalse(self.output.exists())

    def test_rejects_unreviewed_modes_and_file_types(self):
        for path, modes in (
            (self.agent / "fwwatchdog.py", (0o600, 0o664, 0o666, 0o755, 0o775)),
            (self.agent / "fwagent.py", (0o644, 0o664, 0o775)),
            (self.root / "etc/flexiwan/build-info.json", (0o664, 0o666, 0o755)),
        ):
            original_mode = stat.S_IMODE(path.stat().st_mode)
            for mode in modes:
                with self.subTest(path=path.name, mode=oct(mode)):
                    path.chmod(mode)
                    if mode & 0o022:
                        self.build(error=f"group/other writable entry: {path.relative_to(self.root)}")
                    else:
                        self.build(error="unexpected mode")
            path.chmod(original_mode)

        source = self.agent / "fwwatchdog.py"
        hardlink = self.work / "hardlink"
        os.link(source, hardlink)
        self.build(error="expected a regular, single-link file")
        hardlink.unlink()
        source.unlink()
        os.mkfifo(source, 0o644)
        self.build(error="expected a regular, single-link file")
        self.assertFalse(self.output.exists())

    def test_rejects_wrong_target_os_architecture_and_provenance(self):
        self.fixture("var/lib/dpkg/status", self.status.replace("amd64", "arm64"))
        self.build(error="installed for amd64")
        self.fixture("var/lib/dpkg/status", self.status)
        self.fixture("usr/bin/dpkg", self.elf[:18] + b"\xb7\x00" + self.elf[20:], 0o755)
        self.build(error="must be an amd64 ELF")
        self.fixture("usr/bin/dpkg", self.elf, 0o755)
        self.fixture("etc/flexiwan/build-info.json", self.manifest.replace("de770", "00000"))
        self.build(error="unexpected flexiagent commit")
        self.fixture("etc/flexiwan/build-info.json", self.manifest)
        self.fixture("var/lib/dpkg/status", self.status + "\nPackage: flexiwan-agent\n")
        self.build(error="already contains flexiwan-agent")
        self.fixture("usr/lib/os-release", 'ID=debian\nVERSION_ID="12"\nVERSION_CODENAME=bookworm\n')
        self.build(error="expected Debian 13")
        self.assertFalse(self.output.exists())

    def candidate_manifest(self):
        manifest = json.loads(self.manifest)
        manifest.update(flexiedge_version="6.6.7", production_ready=False)
        agent = manifest["repositories"][0]
        del agent["commit"]
        agent["head_commit"] = "764776e3c193514c1eac07304b4d78244e630d72"
        return manifest

    def test_builds_staged_candidate_from_head_commit(self):
        manifest = self.candidate_manifest()
        self.fixture("etc/flexiwan/build-info.json", json.dumps(manifest))
        digest = self.invoke("--print-source-digest").stdout.strip()
        version = "6.6.7"
        archive = Path(self.build(version=version, digest=digest).stdout.strip())
        payload = subprocess.check_output(["dpkg-deb", "--fsys-tarfile", archive])
        slot = f"./usr/lib/flexiwan-agent-{version}"
        with tarfile.open(fileobj=io.BytesIO(payload)) as members:
            component = json.load(members.extractfile(f"{slot}/component.json"))
            self.assertEqual(component["phase_01_agent_commit"],
                             "764776e3c193514c1eac07304b4d78244e630d72")
            self.assertTrue(all(name.startswith(f"{slot}/") or name in
                                (".", "./usr", "./usr/lib", slot) for name in members.getnames()))
        controls = subprocess.check_output(["dpkg-deb", "--ctrl-tarfile", archive])
        with tarfile.open(fileobj=io.BytesIO(controls)) as members:
            self.assertEqual(set(members.getnames()), {".", "./control", "./md5sums", "./preinst"})

    def test_accepts_phase_01_recorded_commit(self):
        manifest = json.loads(self.manifest)
        manifest["repositories"][0]["commit"] = "0f20bbef29c7ff285b1e787ad605fc2926c6cefc"
        self.fixture("etc/flexiwan/build-info.json", json.dumps(manifest))
        self.invoke("--print-source-digest")

    def test_rejects_invalid_candidate_provenance(self):
        cases = (
            ({"flexiedge_version": "6.6.6"}, {}, "candidate flexiedge_version"),
            ({"flexiedge_version": None}, {}, "candidate flexiedge_version"),
            ({"production_ready": True}, {}, "candidate production_ready"),
            ({"production_ready": None}, {}, "candidate production_ready"),
            ({}, {"head_commit": "0f20bbef29c7ff285b1e787ad605fc2926c6cefc"},
             "unexpected flexiagent head_commit"),
            ({}, {"head_commit": "de770c8f7071b4310ce06f9b880aad3b0f33ea44"},
             "unexpected flexiagent head_commit"),
            ({}, {"head_commit": None}, "unexpected flexiagent head_commit"),
            ({}, {"commit": "a" * 40}, "conflicting flexiagent commit and head_commit"),
            ({"repositories": []}, {}, "exactly one flexiagent entry"),
            ({"repositories": [{"name": "flexiagent"}] * 2}, {}, "exactly one flexiagent entry"),
        )
        for manifest_changes, agent_changes, error in cases:
            with self.subTest(manifest_changes=manifest_changes, agent_changes=agent_changes):
                manifest = self.candidate_manifest()
                agent = manifest["repositories"][0]
                for fields, changes in ((manifest, manifest_changes), (agent, agent_changes)):
                    for key, value in changes.items():
                        if value is None:
                            del fields[key]
                        else:
                            fields[key] = value
                self.fixture("etc/flexiwan/build-info.json", json.dumps(manifest))
                self.build(version="6.6.7", error=error)
                self.assertFalse(self.output.exists())

    def test_rejects_unsafe_versions_paths_and_permissions(self):
        for version in ("1:6.6.5", "../1", "not-a-version", "6.6.5-"):
            with self.subTest(version=version):
                self.build(version=version, error="version")
        self.build(output=self.root / "out", error="outside target-rootfs")
        self.build(output=self.work / "missing" / "out", error="No such file")
        link_parent = self.work / "link-parent"
        link_parent.symlink_to(self.root, target_is_directory=True)
        self.build(output=link_parent / "out", error="Not a directory")
        source = self.agent / "fwagent.py"
        source.chmod(0o4755)
        self.build(error="unexpected mode")
        source.unlink()
        self.build(error="cannot safely read")
        source.symlink_to(self.agent / "fwutils.py")
        self.build(error="expected a regular, single-link file")
        self.assertFalse(self.output.exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
