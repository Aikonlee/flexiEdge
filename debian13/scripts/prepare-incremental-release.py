#!/usr/bin/env python3
"""Prepare a local incremental release manifest without fetching components."""

import argparse
import base64
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import tempfile


COMPONENTS = ("flexiagent", "flexiRouter", "flexiRouterVPP", "flexiRouterSB", "flexiWANCharts")
OFFICIAL_BASE_COMMITS = {
    "flexiRouter": "a5097c1a09b914eaf5ee5a3c7d6c1b31b26df5f9",
    "flexiRouterVPP": "4b0a9eba63cdf3216c2721d3bfbdb69ec292acf1",
    "flexiRouterSB": "a2104f327ad78af3fc40aee1388cf259d94b8677",
    "flexiWANCharts": "acc9f21abc1f09792f5a927254004de556f1e1d0",
}
PACKAGE_NAMES = {
    "libvppinfra", "python3-pyro4", "python3-serpent", "python3-vpp-api",
    "vpp-crypto-engines", "vpp-plugin-core", "vpp-plugin-dpdk", "vpp",
}
INPUT_DIRS = ("scripts", "config", "installer", "patches")
MANIFEST = ".work/manifest.json"
VERSION_FILE = ".work/release-version"
VERSION = re.compile(r"(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)")
OID = re.compile(r"[0-9a-f]{40}(?:[0-9a-f]{24})?")


class GateError(Exception):
    pass


def require(condition, gate, detail):
    if not condition:
        raise GateError(f"{gate}: {detail}")


def git(repo, *args, env=None, data=None, gate="git"):
    # Discard inherited repository overrides and disable lazy fetch and replacements.
    settings = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    settings.update(GIT_OPTIONAL_LOCKS="0", GIT_NO_LAZY_FETCH="1",
                    GIT_NO_REPLACE_OBJECTS="1", GIT_TERMINAL_PROMPT="0")
    settings.update(env or {})
    result = subprocess.run(
        ["git", "-c", "core.fsmonitor=false", "-C", str(repo), *args],
        input=data, capture_output=True, env=settings, check=False,
    )
    require(result.returncode == 0, gate, f"{repo.name}: git {args[0]} failed (exit {result.returncode})")
    return result.stdout


def revision(repo, ref):
    return git(repo, "rev-parse", "--verify", ref).decode().strip()


def uninitialized_gitlinks(repo, allowed_paths):
    gitlinks = []
    for row in git(repo, "ls-files", "--stage", "-z").split(b"\0"):
        if not row.startswith(b"160000 "):
            continue
        metadata, path = row.split(b"\t", 1)
        _, oid, stage = metadata.decode().split()
        name = os.fsdecode(path)
        require(name in allowed_paths and stage == "0" and OID.fullmatch(oid),
                "component_clean", f"{repo.name}: unexpected Gitlink {name}")
        checkout = repo / name
        require(not checkout.is_symlink() and
                (not checkout.exists() or (checkout.is_dir() and not any(checkout.iterdir()))),
                "component_clean", f"{repo.name}: Gitlink {name} has checkout contents")
        gitlinks.append({"path": name, "gitlink_oid": oid})
    if gitlinks:
        status = git(repo, "submodule", "status", gate="component_clean").splitlines()
        expected = [f"-{entry['gitlink_oid']} {entry['path']}".encode() for entry in gitlinks]
        require(sorted(status) == sorted(expected), "component_clean",
                f"{repo.name}: expected explicitly uninitialized Gitlinks")
    return gitlinks


def repo_state(repo, clean_required=False, allowed_gitlinks=()):
    require(repo.is_dir(), "component_checkout", f"missing {repo}")
    top = Path(os.fsdecode(git(repo, "rev-parse", "--show-toplevel").rstrip(b"\n")))
    require(top.resolve() == repo.resolve(), "git_checkout", f"{repo} is not a repository root")
    flags = ["--ignored=matching"] if clean_required else []
    status = git(repo, "status", "--porcelain=v1", "-z", "--untracked-files=all",
                 "--ignore-submodules=none", *flags)
    gitlinks = []
    if clean_required:
        require(not status, "component_clean", f"{repo.name} has staged, modified, untracked or ignored files")
        entries = git(repo, "ls-files", "-v", "-z").split(b"\0")
        require(all(row.startswith(b"H ") for row in entries if row),
                "component_clean", f"{repo.name} has hidden index entries")
        gitlinks = uninitialized_gitlinks(repo, allowed_gitlinks)
    head = revision(repo, "HEAD^{commit}")
    return {
        "head_commit": head,
        "head_tree": revision(repo, f"{head}^{{tree}}"),
        "working_tree_clean": not status,
        **({"uninitialized_gitlinks": gitlinks} if gitlinks else {}),
    }


def digest(data):
    return {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def input_file(root, relative, gate):
    path = root / relative
    require(path.resolve() == path and path.is_file(), gate,
            f"missing or non-regular input {relative}")
    return path


def file_digest(path):
    with path.open("rb") as stream:
        checksum = hashlib.sha256()
        size = 0
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            checksum.update(block)
            size += len(block)
    return {"bytes": size, "sha256": checksum.hexdigest()}


def tree_inventory(root):
    inventory = {}
    for name in INPUT_DIRS:
        directory = root / name
        require(directory.is_dir() and directory.resolve() == directory,
                "build_inputs", f"missing or linked directory {directory}")
        for path in sorted(directory.rglob("*")):
            relative = path.relative_to(root).as_posix()
            require(not path.is_symlink(), "build_inputs", f"linked input {path}")
            if not path.is_dir():
                entry = input_file(root, relative, "build_inputs")
                inventory[relative] = file_digest(entry) | {
                    "executable": bool(entry.stat().st_mode & stat.S_IXUSR),
                }
    for name in ("README.md", "watchdog-policy.md"):
        if (root / name).exists():
            inventory[name] = file_digest(input_file(root, name, "build_inputs"))
    return inventory


def published_inventory(repo, head):
    blobs = git(repo, "ls-tree", "-r", "-z", head, "--",
                *(f"debian13/{name}" for name in INPUT_DIRS))
    inventory = {}
    for entry in blobs.split(b"\0"):
        if entry:
            metadata, path = entry.split(b"\t", 1)
            mode, kind, oid = metadata.split()
            name = os.fsdecode(path).removeprefix("debian13/")
            require(kind == b"blob" and mode in (b"100644", b"100755"),
                    "publish_inputs", f"non-regular published input {name}")
            inventory[name] = digest(git(repo, "cat-file", "blob", oid.decode())) | {
                "executable": mode == b"100755",
            }
    require(all(any(name.startswith(f"{group}/") for name in inventory) for group in INPUT_DIRS),
            "publish_inputs", "publish HEAD lacks the Debian 13 input directories")
    return inventory


def differences(local, published):
    return {
        name: {"build_root": local.get(name), "publish_head": published.get(name)}
        for name in sorted(local.keys() | published.keys())
        if name.split("/")[0] in INPUT_DIRS and local.get(name) != published.get(name)
    }


def old_repositories(old):
    rows = old.get("repositories")
    require(isinstance(rows, list), "stale_manifest", "missing repository inventory")
    by_name = {}
    for row in rows:
        require(isinstance(row, dict) and isinstance(row.get("name"), str),
                "stale_manifest", "invalid repository entry")
        name = row["name"]
        require(name not in by_name and name in (*COMPONENTS, "flexiEdge"),
                "stale_manifest", f"duplicate or unexpected repository {name}")
        by_name[name] = row
    require(set(COMPONENTS) <= by_name.keys(), "stale_manifest", "missing component entries")
    return by_name


def verify_packages(root, old):
    cache = root / "cache/packages"
    require(cache.is_dir() and cache.resolve() == cache, "vpp_package_set", "cache/packages is missing or linked")
    names = sorted(path.relative_to(root).as_posix() for path in cache.glob("*.deb"))
    require(len(names) == 8 and {Path(name).name.split("_")[0] for name in names} == PACKAGE_NAMES,
            "vpp_package_set", "expected exactly the eight cached release dependencies")
    expected = old.get("cache_packages_sha256")
    require(isinstance(expected, dict) and expected.keys() == set(names),
            "stale_manifest", "cached package list differs from the prior manifest")
    packages = {}
    for name in names:
        current = file_digest(input_file(root, name, "vpp_package_set"))
        require(current == expected[name], "vpp_package_hash", f"SHA-256 or size mismatch for {name}")
        packages[name] = current
    return packages


def recorded_commit(repo, row, field):
    value = row.get(field)
    require(isinstance(value, str) and OID.fullmatch(value), "stale_manifest",
            f"{repo.name}: invalid or absent {field}")
    actual = git(repo, "rev-parse", "--verify", f"{value}^{{commit}}",
                 gate="stale_manifest").decode().strip()
    require(actual == value, "stale_manifest", f"{repo.name}: {field} is not a commit ID")
    return value


def patch_path(name, version):
    return f"patches/{name}-{version}-debian13.patch"


def read_patch(root, path, gate, expected=None):
    patch = input_file(root, path, gate).read_bytes()
    record = digest(patch)
    require(patch, gate, f"empty patch {path}")
    if expected is not None:
        require(isinstance(expected, dict)
                and type(expected.get("bytes")) is int
                and all(expected.get(key) == value for key, value in record.items()),
                gate, f"SHA-256 or size mismatch for {path}")
    return patch, {"file": path, **record}


def recorded_patch(root, name, version, record, gate, inventory):
    path = record.get("file") if isinstance(record, dict) else None
    match = re.fullmatch(rf"patches/{re.escape(name)}-({VERSION.pattern})-debian13\.patch",
                         path or "") if isinstance(path, str) else None
    require(match and tuple(map(int, match[1].split("."))) <= tuple(map(int, version.split("."))),
            gate, f"{name}: invalid recorded patch path")
    patch, verified = read_patch(root, path, gate, record)
    if path != patch_path(name, version) or inventory is not None:
        expected = inventory.get(path) if isinstance(inventory, dict) else None
        require(isinstance(expected, dict) and type(expected.get("bytes")) is int
                and all(expected.get(key) == verified[key] for key in ("bytes", "sha256")),
                gate, f"recorded patch disagrees with the prior inventory for {path}")
    return patch, verified


@contextmanager
def patch_replayer(repo):
    objects = Path(os.fsdecode(git(repo, "rev-parse", "--path-format=absolute",
                                   "--git-path", "objects").rstrip(b"\n")))
    with tempfile.TemporaryDirectory(prefix="incremental-replay-") as directory:
        scratch = Path(directory)
        (scratch / "objects").mkdir()
        env = {
            "GIT_INDEX_FILE": str(scratch / "index"),
            "GIT_OBJECT_DIRECTORY": str(scratch / "objects"),
            "GIT_ALTERNATE_OBJECT_DIRECTORIES": str(objects),
        }

        def replay(start, diff, expected, gate):
            git(repo, "read-tree", start, env=env, gate=gate)
            if diff:
                git(repo, "apply", "--cached", "--whitespace=nowarn", "-",
                    env=env, data=diff, gate=gate)
            result = git(repo, "write-tree", env=env, gate=gate).decode().strip()
            require(result == expected, gate, f"tree mismatch (expected {expected}, got {result})")
            return result

        yield replay


def replay_agent(root, repo, row, old, old_version, version, prior_head, prior_tree, live):
    provenance = old.get("agent_patch_replay")
    legacy = "base_commit" not in row and "patch" not in row
    base = recorded_commit(repo, provenance if legacy and isinstance(provenance, dict) else row,
                           "base_commit")
    base_tree = revision(repo, f"{base}^{{tree}}")
    inventory = old.get("inventory_sha256") if "agent_patch_replay" in old else None
    if "agent_patch_replay" in old:
        require(isinstance(provenance, dict) and provenance.get("base_commit") == base
                and provenance.get("base_tree") == base_tree
                and provenance.get("replayed_tree") == prior_tree,
                "stale_manifest", "agent replay provenance disagrees with the prior repository")

    if legacy:
        path = patch_path(repo.name, old_version)
        expected = inventory.get(path) if isinstance(inventory, dict) else None
        require(isinstance(expected, dict), "agent_old_patch", f"prior inventory must record {path}")
        patch, prior_patch = read_patch(root, path, "agent_old_patch", expected)
    elif "patch" in row and row["patch"] is None and isinstance(provenance, dict):
        source = provenance.get("source_delta")
        require(isinstance(source, dict) and source.get("encoding") == "base64"
                and isinstance(source.get("data"), str),
                "agent_old_patch", "missing recorded agent source delta")
        try:
            patch = base64.b64decode(source["data"], validate=True)
        except ValueError as error:
            raise GateError("agent_old_patch: invalid agent source delta") from error
        require(all(source.get(key) == value for key, value in digest(patch).items()),
                "agent_old_patch", "agent source delta hash or size mismatch")
        prior_patch = None
    else:
        patch, prior_patch = recorded_patch(root, repo.name, old_version, row.get("patch"),
                                            "agent_old_patch", inventory)

    head, tree = live["head_commit"], live["head_tree"]
    new_path = patch_path(repo.name, version)
    has_new_patch = os.path.lexists(root / new_path)
    if legacy and not has_new_patch:
        require((head, tree) == (prior_head, prior_tree), "stale_manifest",
                "flexiagent: local HEAD or tree differs from the prior manifest without a new patch")
    for ancestor, descendant in ((base, prior_head), (prior_head, head)):
        git(repo, "merge-base", "--is-ancestor", ancestor, descendant, gate="agent_source_delta")

    def delta(start):
        return git(repo, "diff", "--binary", "--full-index", "--no-renames",
                   "--no-ext-diff", "--no-textconv", "--src-prefix=a/", "--dst-prefix=b/",
                   start, head, "--", gate="agent_source_delta")

    with patch_replayer(repo) as replay:
        replay(base, patch, prior_tree, "agent_old_patch_replay")
        replay(prior_head, delta(prior_head), tree, "agent_source_delta")
        full_delta = delta(base)
        replay_tree = replay(base, full_delta, tree, "agent_source_delta")
        current_patch = prior_patch if tree == prior_tree else None
        if has_new_patch:
            new_patch, current_patch = read_patch(root, new_path, "agent_new_patch")
            replay(base, new_patch, tree, "agent_new_patch_replay")
    return {"base_commit": base, "patch": current_patch}, {
        "base_commit": base,
        "base_tree": base_tree,
        "prior_head_commit": prior_head,
        "prior_head_tree": prior_tree,
        "prior_patch": prior_patch,
        "source_delta": {"encoding": "base64", "data": base64.b64encode(full_delta).decode(),
                         **digest(full_delta)},
        "replayed_tree": replay_tree,
    }


def component_patch_state(root, repo, row, previous, version, head, tree, inventory):
    path = patch_path(repo.name, version)
    if "base_commit" not in row and "patch" not in row and not os.path.lexists(root / path):
        return {}
    base_record = row if "base_commit" in row else {"base_commit": OFFICIAL_BASE_COMMITS.get(repo.name)}
    require(repo.name in OFFICIAL_BASE_COMMITS or "base_commit" in row,
            "component_base", f"{repo.name}: no base commit recorded")
    base = recorded_commit(repo, base_record, "base_commit")
    state = {"base_commit": base}
    if "patch" in row or os.path.lexists(root / path):
        git(repo, "merge-base", "--is-ancestor", base, head, gate="component_patch")
        with patch_replayer(repo) as replay:
            if "patch" in row:
                patch, state["patch"] = recorded_patch(root, repo.name, previous, row["patch"],
                                                       "component_patch", inventory)
                replay(base, patch, tree, "component_patch")
            if os.path.lexists(root / path):
                patch, state["patch"] = read_patch(root, path, "component_patch")
                replay(base, patch, tree, "component_patch")
    return state


FINAL13_PINS = {
    **OFFICIAL_BASE_COMMITS,
    "flexiagent": "764776e3c193514c1eac07304b4d78244e630d72",
    "flexiRouterVPP": "ab40f963af1ff0aaa513ecc62a9875becc8f07e8",
    "flexiRouterSB": "f794c7f5c1ed4cbc3e631f81e552d6338c207d24",
}


def final13_inputs(root, publish, version):
    # These are complete, aligned Git trees. Replaying compatibility patches
    # against their base commits would describe different sources.
    require(version == "6.6.7" and root == publish / "debian13",
            "final13", "run from the publishing checkout for 6.6.7")
    live = input_file(root, VERSION_FILE, "release_version_input").read_bytes()
    require(live == b"6.6.7\n", "release_version_input", "expected 6.6.7")
    publication = repo_state(publish)
    baseline = "debian13/releases/6.6.7/manifest.build.json"
    prior = git(publish, "show", f"{publication['head_commit']}:{baseline}", gate="cache_baseline")
    old = json.loads(prior)
    require(isinstance(old, dict) and old.get("flexiedge_version") == version
            and old.get("production_ready") is False, "prior_manifest",
            "expected a non-production 6.6.7 cache baseline")
    packages = verify_packages(root, old)
    inventory = tree_inventory(root)
    require(not differences(inventory, published_inventory(publish, publication["head_commit"])),
            "publish_inputs", "build inputs differ from publishing HEAD")
    repos = root / ".work/repos"
    pins = dict(FINAL13_PINS)
    if os.path.lexists(repos / "flexiEdge"):
        pins["flexiEdge"] = publication["head_commit"]
    rows = []
    for name, pin in pins.items():
        repo = repos / name
        require(repo.resolve() == repo, "component_checkout", f"linked checkout {name}")
        state = repo_state(repo, clean_required=True,
                           allowed_gitlinks=("vpp", "vppsb") if name == "flexiRouter" else ())
        require(state["head_commit"] == pin, "component_pin", f"unexpected HEAD for {name}")
        rows.append({"name": name, "path": f".work/repos/{name}", **state})
    inventory.update(packages)
    cache = root / ".work/apt-cache-save-662"
    require(cache.resolve() == cache, "build_inputs", "linked apt dependency cache")
    for path in sorted(cache.glob("*.deb")):
        name = path.relative_to(root).as_posix()
        inventory[name] = file_digest(input_file(root, name, "build_inputs"))
    inventory[VERSION_FILE] = digest(live)
    return {
        "base_os": "Debian 13 (Trixie)", "flexiedge_version": version,
        "release": f"release{version}", "release_status": "candidate",
        "build_status": "final13 candidate input inventory", "production_ready": False,
        "flexiEdge_publish_clone": publication, "build_root_matches_publish_worktree": True,
        "build_root_publish_head_differences": {}, "build_root_publish_worktree_differences": {},
        "repositories": rows, "cache_packages_sha256": packages, "inventory_sha256": inventory,
        "cache_baseline": {"path": baseline, **digest(prior)},
    }


def final13_manifest(root, publish, version, check):
    path = ".work/final13-manifest.json"
    document = final13_inputs(root, publish, version)
    if check:
        saved = json.loads(input_file(root, path, "stale_manifest").read_bytes())
        require(isinstance(saved, dict) and saved.pop("generated_at", None) and saved == document,
                "stale_manifest", "final13 manifest differs from current inputs")
    else:
        document["generated_at"] = datetime.now(timezone.utc).isoformat()
        write_candidate(root / path, document)


def prepare(root, publish, version, allow_rebuild=False):
    require(VERSION.fullmatch(version), "release_version", "expected a numeric X.Y.Z version")
    previous_bytes = input_file(root, MANIFEST, "prior_manifest").read_bytes()
    try:
        old = json.loads(previous_bytes)
    except (ValueError, UnicodeError) as error:
        raise GateError("prior_manifest: invalid JSON") from error
    require(isinstance(old, dict), "prior_manifest", "expected a JSON object")
    previous = old.get("flexiedge_version")
    require(isinstance(previous, str) and VERSION.fullmatch(previous),
            "stale_manifest", "prior manifest lacks a valid flexiedge_version")
    if tuple(map(int, version.split("."))) > tuple(map(int, previous.split("."))):
        rebuild = False
    else:
        require(version == previous and allow_rebuild
                and old.get("production_ready") is False
                and old.get("build_status") == "incremental candidate input inventory",
                "release_version",
                "candidate must be newer than the prior manifest, or an explicitly allowed "
                "non-production rebuild of the same candidate")
        rebuild = True
    require(old.get("release", f"release{previous}") == f"release{previous}",
            "stale_manifest", "prior release label disagrees with flexiedge_version")
    live_version = input_file(root, VERSION_FILE, "release_version_input").read_bytes()
    version_bytes = (version + "\n").encode()
    prior_version_bytes = (previous + "\n").encode()
    require(live_version in (version_bytes, prior_version_bytes),
            "stale_manifest", "on-disk release-version matches neither prior nor requested version")
    if "release_version_input" in old:
        recorded_version = old["release_version_input"]
        require(isinstance(recorded_version, dict) and
                all(recorded_version.get(key) == value for key, value in digest(prior_version_bytes).items()),
                "stale_manifest", "prior release_version_input does not match the prior version")

    rows = old_repositories(old)
    packages = verify_packages(root, old)
    prior_inventory = old.get("inventory_sha256") if "agent_patch_replay" in old else None
    publish_state = repo_state(publish)
    repo_root = root / ".work/repos"
    require(repo_root.is_dir() and repo_root.resolve() == repo_root, "component_checkout",
            "missing or linked .work/repos directory")
    names = list(COMPONENTS)
    if "flexiEdge" in rows or (repo_root / "flexiEdge").exists():
        names.append("flexiEdge")
    repositories = []
    agent = None
    for name in names:
        repo = repo_root / name
        require(repo.resolve() == repo, "component_checkout", f"linked checkout {name}")
        # VPP and SB have independently pinned component checkouts.
        state = repo_state(repo, clean_required=True,
                           allowed_gitlinks=("vpp", "vppsb") if name == "flexiRouter" else ())
        if name in rows:
            row = rows[name]
            prior = recorded_commit(repo, row, "head_commit")
            legacy_tree_missing = (
                "head_tree" not in row
                and prior == state["head_commit"] == row.get("base_commit")
                and row.get("working_tree_clean") is True
                and state["working_tree_clean"] is True
                and (
                    (name == "flexiRouter"
                     and {entry["path"] for entry in state.get("uninitialized_gitlinks", ())}
                     == {"vpp", "vppsb"})
                    # The clean-checkout gate already rejects all Gitlinks in Charts.
                    or (name == "flexiWANCharts"
                        and not os.path.lexists(repo / ".gitmodules"))
                )
            )
            prior_tree = None if legacy_tree_missing else revision(repo, f"{prior}^{{tree}}")
            require(row.get("working_tree_clean") is True
                    and (legacy_tree_missing or row.get("head_tree") == prior_tree),
                    "stale_manifest", f"{name}: prior tree or clean status is invalid")
            if legacy_tree_missing:
                state["prior_head_tree"] = None
            if name == "flexiagent":
                patch_state, agent = replay_agent(root, repo, row, old, previous, version, prior, prior_tree,
                                                 state)
                state.update(patch_state)
            else:
                require(state["head_commit"] == prior, "stale_manifest",
                        f"{name}: local HEAD differs from the prior manifest")
                state.update(component_patch_state(root, repo, row, previous, version, prior,
                                                   prior_tree, prior_inventory))
            if "base_provenance" in row:
                state["base_provenance"] = row["base_provenance"]
        repositories.append({"name": name, "path": f".work/repos/{name}", **state})

    inventory = tree_inventory(root)
    published = published_inventory(publish, publish_state["head_commit"])
    comparison = differences(inventory, published)
    publish_worktree = tree_inventory(publish / "debian13")
    inventory.update(packages)
    apt_cache = root / ".work/apt-cache-save-662"
    require(apt_cache.resolve() == apt_cache, "build_inputs", "linked apt dependency cache")
    for path in sorted(apt_cache.glob("*.deb")):
        relative = path.relative_to(root).as_posix()
        inventory[relative] = file_digest(input_file(root, relative, "build_inputs"))
    inventory[MANIFEST] = digest(previous_bytes)
    inventory[VERSION_FILE] = digest(live_version)
    tool = Path(__file__).resolve()
    tool_record = {"file": f"scripts/{tool.name}", **file_digest(tool)}
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "base_os": "Debian 13 (Trixie)",
        "flexiedge_version": version,
        "release": f"release{version}",
        "release_status": "candidate",
        "production_ready": False,
        "build_status": "incremental candidate input inventory",
        "flexiEdge_publish_clone": publish_state,
        "build_root_matches_publish_worktree": not differences(inventory, publish_worktree),
        "build_root_publish_head_differences": comparison,
        "build_root_publish_worktree_differences": differences(inventory, publish_worktree),
        "repositories": repositories,
        "agent_patch_replay": agent,
        "cache_packages_sha256": packages,
        "inventory_sha256": inventory,
        "preparation_tool": tool_record,
        "prior_manifest": {"path": MANIFEST, "version": previous, **digest(previous_bytes)},
        "rebuild_of": previous if rebuild else None,
        "release_version_input": {"path": VERSION_FILE, "version": version, **digest(version_bytes),
                                  "already_present": live_version == version_bytes},
    }


def write_candidate(output, document):
    # Link only a complete candidate into place, and fail if another writer got there first.
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=output.parent,
                                     prefix=".incremental-", delete=False) as stream:
        temporary = Path(stream.name)
        try:
            json.dump(document, stream, indent=2, sort_keys=True)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
            os.link(temporary, output)
        finally:
            temporary.unlink()


def main():
    parser = argparse.ArgumentParser(
        description=__doc__,
        epilog="The inventory hashes the existing manifest and version file. The requested "
               "version bytes are recorded separately. Keep inputs stable during preparation.",
    )
    parser.add_argument("--build-root", required=True, type=Path, help="existing Debian 13 build root")
    parser.add_argument("--publish-repo", required=True, type=Path, help="flexiEdge publication Git checkout")
    parser.add_argument("--version", required=True, help="new numeric X.Y.Z release")
    parser.add_argument("--allow-rebuild", action="store_true",
                        help="allow an explicit rebuild of the same non-production candidate")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--final13", action="store_true", help="create a fresh .work/final13-manifest.json")
    mode.add_argument("--check-final13", action="store_true", help="verify final13 against live inputs")
    mode.add_argument("--output", type=Path, help="new candidate file outside inventoried inputs")
    args = parser.parse_args()
    try:
        root, publish = args.build_root.resolve(), args.publish_repo.resolve()
        if args.final13 or args.check_final13:
            final13_manifest(root, publish, args.version, args.check_final13)
            return
        output = args.output.parent.resolve() / args.output.name
        require(not os.path.lexists(output) and output != root / MANIFEST and output != root / VERSION_FILE,
                "candidate_output", "output must be a new file and cannot be a live release input")
        protected = [root / name for name in (*INPUT_DIRS, ".git", "cache", ".work/repos",
                                              ".work/apt-cache-save-662")]
        protected.extend(publish / "debian13" / name for name in INPUT_DIRS)
        protected.append(publish / ".git")
        require(not any(output.is_relative_to(path) for path in protected),
                "candidate_output", "output cannot be inside an inventoried input tree or publish checkout")
        document = prepare(root, publish, args.version, allow_rebuild=args.allow_rebuild)
        try:
            write_candidate(output, document)
        except OSError as error:
            raise GateError(f"candidate_output: {error}") from error
    except (GateError, OSError, ValueError) as error:
        parser.exit(1, f"incremental release blocked: {error}\n")
    print(f"Candidate written to {output} (production_ready=false)")


if __name__ == "__main__":
    main()
