#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
COMPONENT=${1:?Usage: apply-component-patch.sh <flexiagent|flexiRouterSB|flexiRouterVPP>}
case "$COMPONENT" in
  flexiagent) BASE=0f20bbef29c7ff285b1e787ad605fc2926c6cefc ;;
  flexiRouterSB) BASE=a2104f327ad78af3fc40aee1388cf259d94b8677 ;;
  flexiRouterVPP) BASE=4b0a9eba63cdf3216c2721d3bfbdb69ec292acf1 ;;
  *) echo "Unknown component: $COMPONENT" >&2; exit 2 ;;
esac
REPO="$ROOT_DIR/.work/repos/$COMPONENT"
PATCH_VERSION="${FLEXI_PATCH_VERSION:-6.6.3}"
PATCH="$ROOT_DIR/patches/$COMPONENT-$PATCH_VERSION-debian13.patch"
[[ -d "$REPO/.git" && -s "$PATCH" ]] || { echo "Missing component or patch: $COMPONENT" >&2; exit 1; }
if git -C "$REPO" apply --reverse --check "$PATCH"; then
  echo "[patch] $COMPONENT already contains the checked patch"
elif [[ "$(git -C "$REPO" rev-parse HEAD)" == "$BASE" ]] && git -C "$REPO" diff --quiet && git -C "$REPO" apply --check "$PATCH"; then
  git -C "$REPO" apply "$PATCH"
  echo "[patch] Applied $COMPONENT patch"
else
  echo "[patch] Refusing to overwrite a different or dirty $COMPONENT checkout" >&2
  exit 1
fi
