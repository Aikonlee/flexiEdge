#!/usr/bin/env bash
set -euo pipefail

if (( EUID != 0 )); then
  echo "Run as root to create and normalize UID/GID 1000 fixtures." >&2
  exit 1
fi

source "$(dirname "${BASH_SOURCE[0]}")/02-build-rootfs.sh"

fixture=$(mktemp -d)
trap 'rm -rf -- "$fixture"' EXIT
rootfs="$fixture/rootfs"
src="$rootfs/opt/flexiwan/src"
agent="$src/flexiagent"
router="$src/flexiRouter"
outside="$fixture/outside"

install -d -o 1000 -g 1000 -m 0775 "$src" "$agent" "$router" "$outside"
install -o 1000 -g 1000 -m 0664 /dev/null "$agent/fwagent.py"
install -o 1000 -g 1000 -m 0666 /dev/null "$agent/config"
install -o 1000 -g 1000 -m 0775 /dev/null "$router/run"
install -o 1000 -g 1000 -m 0666 /dev/null "$outside/untouched"
ln -s ../flexiRouter "$agent/directory-link"
ln -s directory-link/run "$agent/file-link"
ln -s directory-link/missing "$agent/dangling-link"
ln -s .. "$agent/source-link"

assert_metadata() {
  local expected=$1 actual path
  shift
  for path in "$@"; do
    actual=$(stat -c '%u:%g:%a' -- "$path")
    if [[ "$actual" != "$expected" ]]; then
      echo "$path has $actual, expected $expected" >&2
      exit 1
    fi
  done
}

expect_rejection() {
  local diagnostic=$1 output
  if output=$(normalize_source_ownership "$rootfs" 2>&1); then
    echo "Expected normalization to fail with $diagnostic" >&2
    exit 1
  fi
  if [[ "$output" != *"$diagnostic"* ]]; then
    echo "Unexpected normalization failure: $output" >&2
    exit 1
  fi
}

normalize_source_ownership "$rootfs"
assert_metadata 0:0:755 "$src" "$agent" "$router" "$router/run"
assert_metadata 0:0:644 "$agent/fwagent.py" "$agent/config"
assert_metadata 1000:1000:775 "$outside"
assert_metadata 1000:1000:666 "$outside/untouched"
[[ $(readlink "$agent/directory-link") == ../flexiRouter ]]
[[ $(readlink "$agent/file-link") == directory-link/run ]]
[[ $(readlink "$agent/dangling-link") == directory-link/missing ]]
[[ "$agent/file-link" -ef "$router/run" ]]

ln -s "$outside/untouched" "$agent/external-link"
expect_rejection "absolute symlink target"
rm -- "$agent/external-link"

ln -s ../../../../../outside/missing "$agent/external-link"
expect_rejection "symlink target escapes source tree"
rm -- "$agent/external-link"

ln -s source-link/../outside/missing "$agent/chain-link"
expect_rejection "symlink chain escapes source tree"
rm -- "$agent/chain-link"

ln -s cycle-b "$agent/cycle-a"
ln -s cycle-a "$agent/cycle-b"
expect_rejection "too many symlink expansions"
rm -- "$agent/cycle-a" "$agent/cycle-b"

assert_metadata 1000:1000:775 "$outside"
assert_metadata 1000:1000:666 "$outside/untouched"

mkfifo "$agent/fifo"
expect_rejection "unsupported file type"
rm -- "$agent/fifo"

mv -- "$src" "$src.original"
ln -s "$outside" "$src"
# A symlink in the source path itself must fail the directory open.
expect_rejection "source ownership normalization failed"
assert_metadata 1000:1000:775 "$outside"
assert_metadata 1000:1000:666 "$outside/untouched"
rm -- "$src"
mv -- "$src.original" "$src"

if unshare --mount --propagation private true 2>/dev/null; then
  bind_target="$agent/bind"
  mkdir "$bind_target"
  export -f normalize_source_ownership expect_rejection assert_metadata
  export rootfs
  unshare --mount --propagation private bash -euo pipefail -c '
    mount --bind "$1" "$2"
    expect_rejection "unexpected mount boundary"
    assert_metadata 1000:1000:775 "$1"
    assert_metadata 1000:1000:666 "$1/untouched"
  ' _ "$outside" "$bind_target"
else
  echo "Skipping bind mount fixture because private mount namespaces are unavailable."
fi

echo "Rootfs source ownership fixture passed."
