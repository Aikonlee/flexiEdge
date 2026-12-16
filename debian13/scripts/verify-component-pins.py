#!/usr/bin/env python3
"""Verify final13 offline, optionally fetching missing phase 02 sources."""

import argparse
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
DEBIAN = ROOT / "debian13"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def git(repo, *args):
    result = subprocess.run(["git", "-C", repo, *args], check=True,
                            stdout=subprocess.PIPE, text=True)
    return result.stdout.rstrip("\n")


def verify_checkout(repo, pin):
    require(not repo.is_symlink() and (repo / ".git").exists()
            and git(repo, "rev-parse", "--show-toplevel") == str(repo),
            f"{repo}: expected an independent Git checkout")
    require(git(repo, "rev-parse", "HEAD", "HEAD^{tree}").splitlines()
            == [pin["commit"], pin["tree"]], f"{repo}: wrong commit or tree")
    require(not git(repo, "status", "--porcelain", "--untracked-files=all",
                    "--ignore-submodules=none"), f"{repo}: dirty checkout")


def verify():
    lock = json.loads((ROOT / "components.lock.json").read_text())
    require(lock["schema_version"] == 1 and lock["release"] == "6.6.7",
            "unexpected lock schema or release")
    evidence = json.loads((DEBIAN / "releases/6.6.7/final13-manifest.json").read_text())
    snapshot = evidence["final13_source_snapshot"]
    publication = lock["flexiEdge_publication"]
    require(all(publication[k] == v for k, v in evidence["flexiEdge_publish_clone"].items()),
            "flexiEdge publication mismatch")
    pins = lock["components"]
    commits = {p["name"]: p["commit"] for p in pins}
    require(len(pins) == 5 and commits.keys() == snapshot.keys(), "wrong component set")
    prepare = runpy.run_path(str(DEBIAN / "scripts/prepare-incremental-release.py"))
    require(commits == prepare["FINAL13_PINS"], "FINAL13_PINS mismatch")

    expected = []
    initialized = 0
    for pin in pins:
        name, path, url = pin["name"], pin["path"], pin["repository"]
        require(path == name.lower() and url == f"https://github.com/Aikonlee/{name}.git",
                f"{name}: noncanonical path or repository")
        require((pin["commit"], pin["tree"]) ==
                (snapshot[name]["head_commit"], snapshot[name]["head_tree"]),
                f"{name}: final13 snapshot mismatch")
        expected.extend([f"submodule.{path}.path\n{path}", f"submodule.{path}.url\n{url}"])
        require(git(ROOT, "ls-files", "--stage", "--", path) ==
                f"160000 {pin['commit']} 0\t{path}", f"{path}: index gitlink mismatch")
        repo = ROOT / path
        if repo.is_symlink() or (repo.exists() and any(repo.iterdir())):
            verify_checkout(repo, pin)
            initialized += 1

    config = git(ROOT, "config", "--no-includes", "--file", ".gitmodules", "-z", "--list")
    require(sorted(config.rstrip("\0").split("\0")) == sorted(expected),
            ".gitmodules mismatch")
    print(f"PASS final13 6.6.7: 5 gitlinks, {initialized} initialized, lock and FINAL13_PINS match")
    return pins


def materialize(pins):
    base = DEBIAN
    for part in (".work", "repos"):
        base /= part
        require(not base.is_symlink(), f"refusing symlink: {base}")
        base.mkdir(exist_ok=True)
    for pin in pins:
        repo = base / pin["name"]
        require(not repo.is_symlink(), f"refusing symlink: {repo}")
        if not repo.exists():
            repo.mkdir()
            git(repo, "init", "-q")
            git(repo, "remote", "add", "origin", pin["repository"])
            git(repo, "fetch", "--no-tags", "--depth=1", "origin", pin["commit"])
            git(repo, "checkout", "--detach", "-q", pin["commit"])
        verify_checkout(repo, pin)
        require(git(repo, "config", "--local", "--get-all", "remote.origin.url")
                == pin["repository"], f"{repo}: origin mismatch")
    print("PASS 5 clean build checkouts. Keep these sources in place before phase 02.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--materialize", action="store_true",
                        help="populate debian13/.work/repos before phase 02 (may fetch)")
    args = parser.parse_args()
    os.environ["GIT_NO_LAZY_FETCH"] = "1"
    try:
        components = verify()
        if args.materialize:
            materialize(components)
    except (OSError, ValueError, KeyError, TypeError, subprocess.CalledProcessError) as error:
        sys.exit(f"FAIL: {error}")
