#!/usr/bin/env python3
"""Tests using synthetic release inputs only."""

import base64
import hashlib
import json
import runpy
import shutil
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


TOOL = Path(__file__).with_name("prepare-incremental-release.py").resolve()
COMPONENTS = ("flexiagent", "flexiRouter", "flexiRouterVPP", "flexiRouterSB", "flexiWANCharts")
PACKAGES = ("libvppinfra", "python3-pyro4", "python3-serpent", "python3-vpp-api",
            "vpp-crypto-engines", "vpp-plugin-core", "vpp-plugin-dpdk", "vpp")


def git(repo, *args, data=None):
    return subprocess.run(["git", "-C", str(repo), *args], input=data,
                          capture_output=True, check=True).stdout


def fingerprint(data):
    return {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def synthetic_revision(repo, parent=None):
    git(repo, "add", "--all")
    tree = git(repo, "write-tree").decode().strip()
    # Create an isolated fixture object directly. No branch or git commit command.
    parent_line = f"parent {parent}\n" if parent else ""
    ident = "Synthetic Fixture <fixture@example.invalid> 1700000000 +0000"
    data = f"tree {tree}\n{parent_line}author {ident}\ncommitter {ident}\n\nSynthetic fixture\n"
    head = git(repo, "hash-object", "-t", "commit", "-w", "--stdin", data=data.encode()).decode().strip()
    git(repo, "update-ref", "--no-deref", "HEAD", head)
    return head, tree


class SyntheticIncrementalRelease(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="synthetic-incremental-release-")
        self.addCleanup(temporary.cleanup)
        self.workspace = Path(temporary.name)
        self.root = self.workspace / "build"
        self.publish = self.workspace / "publication"
        self.publish.mkdir()
        git(self.publish, "init", "-q")
        for name in ("scripts", "config", "installer", "patches"):
            self.put(self.publish, f"debian13/{name}/synthetic-input", b"synthetic published input\n")
            self.put(self.root, f"{name}/synthetic-input", b"synthetic published input\n")
        self.publish_head, _ = synthetic_revision(self.publish)
        self.put(self.root, "scripts/synthetic-input", b"synthetic build input\n")
        self.put(self.root, "scripts/prepare-incremental-release.py", TOOL.read_bytes())
        self.put(self.root, ".work/apt-cache-save-662/synthetic.deb", b"synthetic apt dependency")
        self.put(self.root, ".work/release-version", b"6.6.6\n")
        self.output = self.workspace / "candidate.json"
        rows = []
        for name in COMPONENTS:
            repo = self.root / ".work/repos" / name
            repo.mkdir(parents=True)
            git(repo, "init", "-q")
            source = self.put(repo, "synthetic-source", f"synthetic {name} base\n".encode())
            base, tree = synthetic_revision(repo)
            head = base
            row = {"name": name, "base_commit": base, "working_tree_clean": True}
            if name == "flexiagent":
                self.agent_repo = repo
                source.write_bytes(b"synthetic prior patch\n")
                head, tree = synthetic_revision(repo, base)
                patch = git(repo, "diff", "--binary", base, head)
                patch_name = "patches/flexiagent-6.6.6-debian13.patch"
                self.patch = self.put(self.root, patch_name, patch)
                row["patch"] = {"file": patch_name, **fingerprint(patch)}
                source.write_bytes(b"synthetic incremental agent change\n")
                self.agent_head, self.agent_tree = synthetic_revision(repo, head)
            rows.append(row | {"head_commit": head, "head_tree": tree})
        packages = {}
        for package in PACKAGES:
            name = f"cache/packages/{package}_synthetic_amd64.deb"
            data = f"synthetic bytes for {package}\n".encode()
            self.put(self.root, name, data)
            packages[name] = fingerprint(data)
        self.old = {
            "flexiedge_version": "6.6.6",
            "repositories": rows,
            "cache_packages_sha256": packages,
            "production_ready": True,
            "inventory_sha256": {"stale_old_inventory": {}},
            "reused_vpp_binary_sha256": {"stale_old_binary": "stale"},
        }
        self.manifest = self.root / ".work/manifest.json"
        self.save_old()

    def put(self, root, name, data):
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def save_old(self):
        self.manifest.write_text(json.dumps(self.old), encoding="utf-8")

    def add_gitlinks(self, component="flexiRouter", paths=("vpp", "vppsb")):
        repos = self.root / ".work/repos"
        repo = repos / component
        row = next(row for row in self.old["repositories"] if row["name"] == component)
        pins = {path: git(repos / dependency, "rev-parse", "HEAD").decode().strip()
                for path, dependency in zip(paths, ("flexiRouterVPP", "flexiRouterSB"))}
        for path, oid in pins.items():
            git(repo, "config", "-f", ".gitmodules", f"submodule.{path}.path", path)
            git(repo, "config", "-f", ".gitmodules", f"submodule.{path}.url", f"./{path}")
            git(repo, "update-index", "--add", "--cacheinfo", f"160000,{oid},{path}")
            (repo / path).mkdir()
        head, tree = synthetic_revision(repo, row["head_commit"])
        row.update(head_commit=head, head_tree=tree)
        self.save_old()
        return repo, pins

    def test_final13_regenerates_from_clean_pins_and_rechecks_inputs(self):
        module = runpy.run_path(str(TOOL))
        generate = module["final13_manifest"]
        pins = module["FINAL13_PINS"]
        self.assertEqual(pins["flexiagent"], "764776e3c193514c1eac07304b4d78244e630d72")
        root = self.publish / "debian13"
        for directory in ("scripts", "patches"):
            shutil.copytree(self.root / directory, root / directory, dirs_exist_ok=True)
        for directory in (".work", "cache"):
            shutil.copytree(self.root / directory, root / directory)
        self.old.update(flexiedge_version="6.6.7", production_ready=False,
                        build_root_matches_publish_worktree=False)
        self.put(root, "releases/6.6.7/manifest.build.json", json.dumps(self.old).encode())
        git(self.publish, "add", "debian13/scripts", "debian13/patches", "debian13/releases")
        self.put(self.publish, ".git/info/exclude", b"/debian13/.work/\n/debian13/cache/\n")
        head, _ = synthetic_revision(self.publish)
        prior = self.put(root, ".work/manifest.json", json.dumps(self.old).encode())
        self.put(root, ".work/release-version", b"6.6.7\n")
        candidate = root / ".work/final13-manifest.json"
        args = (root, self.publish, "6.6.7")
        with self.assertRaisesRegex(module["GateError"], "component_pin"):
            generate(*args, check=False)
        self.assertFalse(candidate.exists())
        for name in COMPONENTS:
            pins[name] = git(root / ".work/repos" / name, "rev-parse", "HEAD").decode().strip()
        generate(*args, check=False)
        saved = json.loads(candidate.read_bytes())
        self.assertEqual(saved["flexiEdge_publish_clone"]["head_commit"], head)
        self.assertEqual({r["name"]: r["head_commit"] for r in saved["repositories"]}, pins)
        self.assertTrue(saved["build_root_matches_publish_worktree"])
        self.assertIs(saved["production_ready"], False)
        self.assertEqual(json.loads(prior.read_bytes()), self.old)
        generate(*args, check=True)
        with self.assertRaises(FileExistsError):
            generate(*args, check=False)
        candidate.write_bytes(prior.read_bytes())
        with self.assertRaisesRegex(module["GateError"], "stale_manifest"):
            generate(*args, check=True)
        candidate.write_text(json.dumps(saved))
        self.put(root, "scripts/synthetic-input", b"changed")
        with self.assertRaisesRegex(module["GateError"], "publish_inputs"):
            generate(*args, check=True)

    def run_tool(self, version="6.6.7", output=None):
        return subprocess.run(
            [sys.executable, str(TOOL), "--build-root", str(self.root), "--publish-repo",
             str(self.publish), "--version", version, "--output", str(output or self.output)],
            capture_output=True, text=True, check=False,
        )

    def assert_blocked(self, gate, **kwargs):
        previous = self.manifest.read_bytes() if self.manifest.exists() else None
        result = self.run_tool(**kwargs)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn(f"{gate}:", result.stderr)
        self.assertFalse(self.output.exists())
        if previous is not None:
            self.assertEqual(self.manifest.read_bytes(), previous)

    def test_clean_candidate(self):
        manifest_before = self.manifest.read_bytes()
        index_before = (self.agent_repo / ".git/index").read_bytes()
        result = self.run_tool()
        self.assertEqual(result.returncode, 0, result.stderr)
        candidate = json.loads(self.output.read_bytes())
        self.assertEqual(candidate["flexiedge_version"], "6.6.7")
        self.assertIs(candidate["production_ready"], False)
        self.assertEqual(candidate["flexiEdge_publish_clone"]["head_commit"], self.publish_head)
        rows = {item["name"]: item for item in candidate["repositories"]}
        self.assertEqual(set(rows), set(COMPONENTS))
        self.assertTrue(all(item["working_tree_clean"] for item in rows.values()))
        self.assertEqual(rows["flexiagent"]["head_commit"], self.agent_head)
        replay = candidate["agent_patch_replay"]
        self.assertEqual(replay["replayed_tree"], self.agent_tree)
        delta = replay["source_delta"]
        self.assertEqual(delta["sha256"], fingerprint(base64.b64decode(delta["data"]))["sha256"])
        self.assertEqual(candidate["cache_packages_sha256"], self.old["cache_packages_sha256"])
        inventory = candidate["inventory_sha256"]
        self.assertIn("scripts/prepare-incremental-release.py", inventory)
        self.assertEqual(inventory[".work/manifest.json"], fingerprint(manifest_before))
        self.assertEqual(inventory[".work/apt-cache-save-662/synthetic.deb"],
                         fingerprint(b"synthetic apt dependency"))
        self.assertNotIn("stale_old_inventory", inventory)
        self.assertNotIn("reused_vpp_binary_sha256", candidate)
        self.assertEqual(candidate["release_version_input"]["sha256"], fingerprint(b"6.6.7\n")["sha256"])
        self.assertFalse(candidate["release_version_input"]["already_present"])
        self.assertIn("scripts/synthetic-input", candidate["build_root_publish_head_differences"])
        self.assertEqual(self.manifest.read_bytes(), manifest_before)
        self.assertEqual((self.root / ".work/release-version").read_bytes(), b"6.6.6\n")
        self.assertEqual((self.agent_repo / ".git/index").read_bytes(), index_before)
        self.assertNotEqual(self.run_tool().returncode, 0)

    def agent_patch(self, version, head):
        base = self.old["repositories"][0]["base_commit"]
        path = f"patches/flexiagent-{version}-debian13.patch"
        data = git(self.agent_repo, "diff", "--binary", base, head)
        self.put(self.root, path, data)
        return path, {"file": path, **fingerprint(data)}

    def promote_candidate(self):
        self.old = json.loads(self.output.read_bytes())
        self.output.unlink()
        self.save_old()
        return self.old["repositories"][0]

    def seal_legacy_candidate(self):
        path, record = self.agent_patch("6.6.7", self.agent_head)
        result = self.run_tool()
        self.assertEqual(result.returncode, 0, result.stderr)
        row = self.promote_candidate()
        self.assertEqual(row.pop("patch"), record)
        del row["base_commit"]
        self.save_old()
        self.put(self.root, ".work/release-version", b"6.6.7\n")
        return row, path, record

    def test_consecutive_releases_from_sealed_candidate(self):
        base = self.old["repositories"][0]["base_commit"]
        _, _, old_patch = self.seal_legacy_candidate()
        sealed = self.manifest.read_bytes()
        self.put(self.agent_repo, "synthetic-source", b"synthetic 6.6.8 change\n")
        head, tree = synthetic_revision(self.agent_repo, self.agent_head)
        # The release export is cumulative from the recorded base.
        path = "patches/flexiagent-6.6.8-debian13.patch"
        patch = git(self.agent_repo, "diff", "--binary", base, head)
        self.put(self.root, path, patch)
        result = self.run_tool("6.6.8")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.manifest.read_bytes(), sealed)
        row = self.promote_candidate()
        self.assertEqual(row["base_commit"], base)
        self.assertEqual(row["patch"], {"file": path, **fingerprint(patch)})
        self.assertEqual(row["head_commit"], head)
        self.assertEqual(self.old["agent_patch_replay"]["prior_patch"], old_patch)
        self.assertEqual(self.old["agent_patch_replay"]["replayed_tree"], tree)
        self.put(self.root, ".work/release-version", b"6.6.8\n")
        result = self.run_tool("6.6.9")
        self.assertEqual(result.returncode, 0, result.stderr)
        candidate = json.loads(self.output.read_bytes())
        self.assertEqual(candidate["repositories"][0]["patch"], row["patch"])

    def test_sealed_candidate_rejects_tampered_inventory_and_provenance(self):
        row, path, record = self.seal_legacy_candidate()
        original = self.manifest.read_bytes()
        for tamper, gate in (
            (lambda: self.old["inventory_sha256"].pop(path), "agent_old_patch"),
            (lambda: self.old["inventory_sha256"][path].update(bytes=record["bytes"] + 1),
             "agent_old_patch"),
            (lambda: self.old["inventory_sha256"][path].update(sha256="0" * 64), "agent_old_patch"),
            (lambda: self.old["agent_patch_replay"].update(base_commit=self.agent_head),
             "stale_manifest"),
            (lambda: self.old["repositories"][0].update(head_tree=row["head_commit"]),
             "stale_manifest"),
        ):
            with self.subTest(gate=gate, tamper=tamper.__code__.co_firstlineno):
                self.old = json.loads(original)
                tamper()
                self.save_old()
                self.assert_blocked(gate, version="6.6.8")

    def test_sealed_candidate_rejects_moved_head_without_new_patch(self):
        self.seal_legacy_candidate()
        synthetic_revision(self.agent_repo, self.agent_head)
        self.assert_blocked("stale_manifest", version="6.6.8")

    def test_sealed_candidate_rejects_wrong_new_patch(self):
        base = self.old["repositories"][0]["base_commit"]
        row, _, _ = self.seal_legacy_candidate()
        patch = git(self.agent_repo, "diff", "--binary", base, row["head_commit"])
        self.put(self.root, "patches/flexiagent-6.6.8-debian13.patch", patch)
        self.put(self.agent_repo, "synthetic-source", b"unmatched 6.6.8 source\n")
        synthetic_revision(self.agent_repo, self.agent_head)
        self.assert_blocked("agent_new_patch_replay", version="6.6.8")

    def test_component_patch_metadata_is_preserved_and_replayed(self):
        row = next(row for row in self.old["repositories"] if row["name"] == "flexiRouterSB")
        repo = self.root / ".work/repos" / row["name"]
        base = row["base_commit"]
        self.put(repo, "synthetic-source", b"patched component\n")
        row["head_commit"], row["head_tree"] = synthetic_revision(repo, base)
        row["base_provenance"] = {"commit": base, "tag": "synthetic"}
        patch = git(repo, "diff", "--binary", base, row["head_commit"])
        path = "patches/flexiRouterSB-6.6.6-debian13.patch"
        self.put(self.root, path, patch)
        row["patch"] = {"file": path, **fingerprint(patch)}
        self.save_old()
        path = "patches/flexiRouterSB-6.6.7-debian13.patch"
        self.put(self.root, path, patch)
        result = self.run_tool()
        self.assertEqual(result.returncode, 0, result.stderr)
        candidate = json.loads(self.output.read_bytes())
        new_row = next(entry for entry in candidate["repositories"] if entry["name"] == row["name"])
        self.assertEqual(new_row["base_commit"], base)
        self.assertEqual(new_row["base_provenance"], row["base_provenance"])
        self.assertEqual(new_row["patch"], {"file": path, **fingerprint(patch)})

    def test_candidate_without_new_patch_can_be_replayed(self):
        result = self.run_tool()
        self.assertEqual(result.returncode, 0, result.stderr)
        row = self.promote_candidate()
        self.assertIsNone(row["patch"])
        self.put(self.root, ".work/release-version", b"6.6.7\n")
        result = self.run_tool("6.6.8")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.output.unlink()
        self.old["agent_patch_replay"]["source_delta"]["sha256"] = "0" * 64
        self.save_old()
        self.assert_blocked("agent_old_patch", version="6.6.8")

    def test_dirty_component(self):
        (self.agent_repo / "synthetic-source").write_bytes(b"dirty fixture")
        self.assert_blocked("component_clean")

    def test_uninitialized_router_gitlinks_are_recorded(self):
        repo, pins = self.add_gitlinks()
        self.assertEqual(git(repo, "submodule", "status").decode().splitlines(),
                         [f"-{oid} {path}" for path, oid in pins.items()])
        result = self.run_tool()
        self.assertEqual(result.returncode, 0, result.stderr)
        rows = json.loads(self.output.read_bytes())["repositories"]
        router = next(row for row in rows if row["name"] == "flexiRouter")
        self.assertEqual(router["uninitialized_gitlinks"],
                         [{"path": path, "gitlink_oid": oid} for path, oid in pins.items()])

    def legacy_router(self, paths=("vpp", "vppsb")):
        repo, pins = self.add_gitlinks(paths=paths)
        row = next(row for row in self.old["repositories"] if row["name"] == "flexiRouter")
        row["base_commit"] = row["head_commit"]
        del row["head_tree"]
        self.save_old()
        return repo, row, pins

    def test_legacy_router_missing_tree_is_recorded_as_unknown(self):
        repo, row, pins = self.legacy_router()
        result = self.run_tool()
        self.assertEqual(result.returncode, 0, result.stderr)
        rows = json.loads(self.output.read_bytes())["repositories"]
        router = next(row for row in rows if row["name"] == "flexiRouter")
        self.assertEqual(router["head_commit"], row["head_commit"])
        self.assertEqual(router["head_tree"], git(repo, "rev-parse", "HEAD^{tree}").decode().strip())
        self.assertIsNone(router["prior_head_tree"])
        self.assertEqual(router["uninitialized_gitlinks"],
                         [{"path": path, "gitlink_oid": oid} for path, oid in pins.items()])

    def test_legacy_router_rejects_invalid_prior_metadata(self):
        repo, row, _ = self.legacy_router()
        parent = git(repo, "rev-parse", "HEAD^").decode().strip()
        original = row.copy()
        for changes in ({"head_tree": None}, {"head_tree": parent},
                        {"working_tree_clean": False}, {"working_tree_clean": 1},
                        {"base_commit": parent}, {"head_commit": parent, "base_commit": parent}):
            with self.subTest(changes=changes):
                row.clear()
                row.update(original | changes)
                self.save_old()
                self.assert_blocked("stale_manifest")

    def test_legacy_router_requires_both_gitlinks(self):
        self.legacy_router(paths=("vpp",))
        self.assert_blocked("stale_manifest")

    def test_legacy_router_rejects_dirty_checkout(self):
        repo, _, _ = self.legacy_router()
        self.put(repo, "synthetic-source", b"dirty fixture")
        self.assert_blocked("component_clean")

    def legacy_charts(self):
        repo = self.root / ".work/repos/flexiWANCharts"
        row = next(row for row in self.old["repositories"] if row["name"] == repo.name)
        del row["head_tree"]
        self.save_old()
        return repo, row

    def test_legacy_charts_missing_tree_is_recorded_as_unknown(self):
        repo, row = self.legacy_charts()
        result = self.run_tool()
        self.assertEqual(result.returncode, 0, result.stderr)
        rows = json.loads(self.output.read_bytes())["repositories"]
        charts = next(entry for entry in rows if entry["name"] == repo.name)
        self.assertEqual(charts["head_commit"], row["head_commit"])
        self.assertEqual(charts["head_tree"], git(repo, "rev-parse", "HEAD^{tree}").decode().strip())
        self.assertIn("prior_head_tree", charts)
        self.assertIsNone(charts["prior_head_tree"])
        self.assertNotIn("uninitialized_gitlinks", charts)

    def test_legacy_charts_rejects_invalid_prior_metadata(self):
        repo, row = self.legacy_charts()
        self.put(repo, "synthetic-source", b"new revision\n")
        head, _ = synthetic_revision(repo, row["head_commit"])
        original = row.copy()
        for changes in ({}, {"head_commit": head}, {"head_commit": head, "base_commit": head, "head_tree": None},
                        {"head_commit": head, "base_commit": head, "head_tree": head},
                        {"head_commit": head, "base_commit": head, "working_tree_clean": False},
                        {"head_commit": head, "base_commit": head, "working_tree_clean": 1}):
            with self.subTest(changes=changes):
                row.clear()
                row.update(original | changes)
                self.save_old()
                self.assert_blocked("stale_manifest")

    def test_legacy_charts_rejects_dirty_checkout(self):
        repo, _ = self.legacy_charts()
        self.put(repo, "synthetic-source", b"dirty fixture")
        self.assert_blocked("component_clean")

    def test_legacy_charts_rejects_submodule_declaration_without_gitlink(self):
        repo, row = self.legacy_charts()
        self.put(repo, ".gitmodules", b'[submodule "example"]\n\tpath = example\n\turl = ./example\n')
        head, _ = synthetic_revision(repo, row["head_commit"])
        row.update(head_commit=head, base_commit=head)
        self.save_old()
        self.assert_blocked("stale_manifest")

    def test_missing_tree_for_another_component_is_blocked(self):
        row = next(row for row in self.old["repositories"] if row["name"] == "flexiRouterVPP")
        del row["head_tree"]
        self.save_old()
        self.assert_blocked("stale_manifest")

    def test_initialized_router_gitlink_is_blocked(self):
        repo, _, pins = self.legacy_router()
        checkout = repo / "vpp"
        git(checkout, "init", "-q")
        self.put(checkout, "synthetic-source", b"synthetic flexiRouterVPP base\n")
        head, _ = synthetic_revision(checkout)
        self.assertEqual(head, pins["vpp"])
        git(repo, "config", "submodule.vpp.active", "true")
        self.assertEqual(git(repo, "status", "--porcelain", "--ignore-submodules=none"), b"")
        self.assertTrue(git(repo, "submodule", "status").startswith(b" "))
        self.assert_blocked("component_clean")

    def test_uninitialized_gitlink_with_contents_is_blocked(self):
        repo, _, _ = self.legacy_router()
        self.put(repo, "vpp/copied-input", b"unexpected build input")
        self.assertTrue(git(repo, "submodule", "status").startswith(b"-"))
        self.assert_blocked("component_clean")

    def test_staged_gitlink_change_is_blocked(self):
        repo, _, pins = self.legacy_router()
        git(repo, "update-index", "--cacheinfo", f"160000,{pins['vppsb']},vpp")
        self.assert_blocked("component_clean")

    def test_unexpected_gitlink_path_is_blocked(self):
        self.add_gitlinks(paths=("unexpected",))
        self.assert_blocked("component_clean")

    def test_gitlink_in_other_component_is_blocked(self):
        self.add_gitlinks(component="flexiWANCharts", paths=("vpp",))
        self.assert_blocked("component_clean")

    def test_legacy_charts_rejects_gitlinks(self):
        self.add_gitlinks(component="flexiWANCharts", paths=("vpp",))
        _, row = self.legacy_charts()
        row["base_commit"] = row["head_commit"]
        self.save_old()
        self.assert_blocked("component_clean")

    def test_untracked_component_file(self):
        self.put(self.agent_repo, "untracked", b"synthetic untracked fixture")
        self.assert_blocked("component_clean")

    def test_package_hash_mismatch(self):
        name = next(iter(self.old["cache_packages_sha256"]))
        data = (self.root / name).read_bytes()
        (self.root / name).write_bytes(b"X" + data[1:])
        self.assert_blocked("vpp_package_hash")

    def test_invalid_equal_or_older_version(self):
        for version in ("06.6.7", "6.6.7/other", "6.6.6", "6.6.5"):
            with self.subTest(version=version):
                self.assert_blocked("release_version", version=version)

    def test_missing_old_patch(self):
        self.patch.unlink()
        self.assert_blocked("agent_old_patch")

    def test_patch_with_valid_hash_but_wrong_tree(self):
        row = self.old["repositories"][0]
        repo = self.agent_repo
        patch = git(repo, "diff", "--binary", row["base_commit"], self.agent_head)
        self.patch.write_bytes(patch)
        row["patch"].update(fingerprint(patch))
        self.save_old()
        self.assert_blocked("agent_old_patch_replay")

    def test_unreplayable_agent_history(self):
        synthetic_revision(self.agent_repo)
        self.assert_blocked("agent_source_delta")

    def test_stale_component_head(self):
        repo = self.root / ".work/repos/flexiRouterVPP"
        parent = git(repo, "rev-parse", "HEAD").decode().strip()
        self.put(repo, "new-source", b"synthetic unexpected change")
        synthetic_revision(repo, parent)
        self.assert_blocked("stale_manifest")

    def test_stale_version_input(self):
        (self.root / ".work/release-version").write_bytes(b"6.6.5\n")
        self.assert_blocked("stale_manifest")

    def test_stale_version_fingerprint(self):
        self.old["release_version_input"] = fingerprint(b"6.6.5\n")
        self.save_old()
        self.assert_blocked("stale_manifest")

    def test_overwrite_live_manifest_is_blocked(self):
        self.assert_blocked("candidate_output", output=self.manifest)

    def test_no_prior_manifest(self):
        self.manifest.unlink()
        self.assert_blocked("prior_manifest")


if __name__ == "__main__":
    unittest.main(verbosity=2)
