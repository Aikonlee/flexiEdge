#!/usr/bin/env bash
set -euo pipefail
export LC_ALL=C

publisher="$(dirname "$(realpath "$0")")/publish-apt-repo.py"
for tool in python3 dpkg dpkg-deb apt-get apt-cache gpg gpgv gpgconf sha256sum; do
    command -v "$tool" >/dev/null || {
        echo "Missing $tool. Install with: apt-get install dpkg-dev apt-utils apt gnupg python3" >&2
        exit 1
    }
done

work="$(mktemp -d /tmp/test-publish-apt.XXXXXXXX)"
cleanup() {
    for home in "$work/keys" "$work/wrong-keys"; do
        if [[ -d "$home" ]]; then
            gpgconf --homedir "$home" --kill gpg-agent || true
        fi
    done
    rm -rf -- "$work"
}
trap cleanup EXIT
chmod 755 "$work"
mkdir -m 700 "$work/keys" "$work/wrong-keys"
fixture_gpg() {
    local home=$1
    shift
    gpg --no-options --homedir "$home" --batch --no-tty "$@"
}
for home in "$work/keys" "$work/wrong-keys"; do
    fixture_gpg "$home" --pinentry-mode loopback --passphrase '' --quick-generate-key         "Offline APT fixture <fixture@example.invalid>" rsa3072 sign 1d         >"$work/keygen.log" 2>&1
done
fingerprint="$(fixture_gpg "$work/keys" --with-colons --list-keys |
    awk -F: '$1=="fpr" && !found++ {print $10}')"
fixture_gpg "$work/wrong-keys" --export >"$work/wrong.gpg"
root="$work/repo"

build() {
    local name=$1 version=$2 arch=$3 output=$4
    mkdir -p "$work/package/DEBIAN" "$work/package/usr/share/$name"
    cat >"$work/package/DEBIAN/control" <<EOF
Package: $name
Version: $version
Architecture: $arch
Maintainer: Offline fixture <fixture@example.invalid>
Description: Offline APT publisher test package
EOF
    printf '%s\n' "$version" >"$work/package/usr/share/$name/version"
    dpkg-deb --build --root-owner-group "$work/package" "$output" >/dev/null
    rm -rf "$work/package"
}

publish() {
    "$publisher" --webroot "$root" --fingerprint "$fingerprint"         publish --gnupghome "$work/keys" "$@"
}

reject() {
    local pattern=$1
    shift
    if "$@" >"$work/reject.log" 2>&1 || ! grep -Eiq "$pattern" "$work/reject.log"; then
        cat "$work/reject.log" >&2
        echo "Expected rejection matching $pattern" >&2
        exit 1
    fi
}

apt_config() {
    local repo=$1 key=$2 label=$3
    local client="$work/client-$label"
    mkdir -p "$client/lists/partial" "$client/archives/partial" "$client/empty"
    touch "$client/status"
    printf 'deb [arch=amd64 signed-by=%s] file:%s trixie main\n' "$key" "$repo" >"$client/sources.list"
    config="$client/apt.conf"
    cat >"$config" <<EOF
Dir::Etc::Parts "$client/empty";
Dir::Etc::Main "/dev/null";
Dir::Etc::SourceList "$client/sources.list";
Dir::Etc::SourceParts "$client/empty";
Dir::Etc::Trusted "/dev/null";
Dir::Etc::TrustedParts "$client/empty";
Dir::State::status "$client/status";
Dir::State::lists "$client/lists";
Dir::Cache::archives "$client/archives";
Dir::Cache::pkgcache "";
Dir::Cache::srcpkgcache "";
APT::Architecture "amd64";
APT::Architectures { "amd64"; };
APT::Update::Error-Mode "any";
Acquire::Languages "none";
Acquire::Check-Date "true";
Acquire::Check-Valid-Until "true";
Acquire::AllowInsecureRepositories "false";
Acquire::AllowDowngradeToInsecureRepositories "false";
EOF
}

apt_run() {
    APT_CONFIG="$config" "$@"
}

build offline-test-amd 1.0 amd64 "$work/amd.deb"
build offline-test-common 2:1.0-1 all "$work/all.deb"
build offline-test-amd 1.00 amd64 "$work/duplicate.deb"
build offline-test-arm 1.0 arm64 "$work/arm.deb"
build offline-test-amd 2.0 amd64 "$work/new.deb"

publish revision-1 "$work/amd.deb" "$work/all.deb"
key="$root/releases/revision-1/signing-key.gpg"
(cd "$(dirname "$key")" && sha256sum --check signing-key.sha256)
test "$(cat "$root/current/signing-key.fingerprint")" = "$fingerprint"
apt_config "$root/current" "$key" success
apt_run apt-get update
apt_run apt-cache policy offline-test-amd | grep -Fx '  Candidate: 1.0'
apt_run apt-cache policy offline-test-common | grep -Fx '  Candidate: 2:1.0-1'
(
    cd "$work"
    apt_run apt-get download offline-test-amd
    cmp "$work/amd.deb" offline-test-amd_1.0_amd64.deb
)
echo 'PASS signed apt update and package download (amd64 plus all index entries)'

reject 'already exists' publish revision-1 "$work/new.deb"
reject 'duplicate package/version' publish duplicate "$work/amd.deb" "$work/duplicate.deb"
reject 'architecture' publish wrong-arch "$work/arm.deb"
reject 'required' publish empty
reject 'regular .deb' publish missing "$work/missing.deb"
test "$(readlink "$root/current")" = releases/revision-1

find "$root/releases/revision-1" -type f -exec sha256sum {} + >"$work/revision-1.sha256"
old_pool="$(find "$root/pool" -name 'offline-test-amd_amd64.deb')"
publish revision-2 "$work/new.deb"
test "$(readlink "$root/current")" = releases/revision-2
cmp "$old_pool" "$work/amd.deb"
index="$root/releases/revision-1/dists/trixie/main/binary-amd64/Packages.gz"
cmp "$index" "$root/current/dists/trixie/main/binary-amd64/by-hash/SHA256/$(sha256sum "$index" | cut -d' ' -f1)"
"$publisher" --webroot "$root" --fingerprint "$fingerprint" rollback revision-1
test "$(readlink "$root/current")" = releases/revision-1
sha256sum --quiet --check "$work/revision-1.sha256"
echo 'PASS failed publications, immutable republish, by-hash retention and rollback'

apt_config "$root/current" "$work/wrong.gpg" wrong-key
reject 'NO_PUBKEY|Missing key|public key is not available' apt_run apt-get update
echo 'PASS APT rejects wrong Signed-By key'

# Copy a fixture only. Omit by-hash locally so APT reads the corrupted index.
fixture="$work/fixture"
suite="$fixture/dists/trixie"
cp -aL "$root/current" "$fixture"
rm -rf "$suite/main/binary-amd64/by-hash"
echo 'tampered index' >"$suite/main/binary-amd64/Packages"
echo 'tampered compressed index' >"$suite/main/binary-amd64/Packages.gz"
apt_config "$fixture" "$key" tampered
reject 'Hash Sum mismatch|unexpected size' apt_run apt-get update
echo 'PASS APT rejects tampered index'

cp "$root/current/dists/trixie/InRelease" "$suite/InRelease"
sed -i 's/^Suite: trixie/Suite: changed/' "$suite/InRelease"
apt_config "$fixture" "$key" bad-signature
reject 'BADSIG|Bad signature|signature verification failed|does not verify' apt_run apt-get update
echo 'PASS APT rejects tampered InRelease'

cp "$root/current/dists/trixie/Release" "$suite/Release"
sed -i -e 's/^Date:.*/Date: Sat, 01 Jan 2000 00:00:00 GMT/' \
    -e 's/^Valid-Until:.*/Valid-Until: Sun, 02 Jan 2000 00:00:00 GMT/' "$suite/Release"
rm "$suite/InRelease"
fixture_gpg "$work/keys" --local-user "$fingerprint" --digest-algo SHA256 \
    --output "$suite/InRelease" --clearsign "$suite/Release"
apt_config "$fixture" "$key" expired
reject 'expired' apt_run apt-get update
echo 'PASS APT rejects correctly signed expired Release'

cp "$root/current/dists/trixie/Release" "$suite/Release"
cp "$root/current/dists/trixie/main/binary-amd64/"Packages{,.gz} "$suite/main/binary-amd64/"
rm "$suite/InRelease"
apt_config "$fixture" "$key" detached
apt_run apt-get update
echo 'PASS APT accepts detached Release.gpg'

tampered_deb="$(find "$fixture/pool" -name 'offline-test-amd_amd64.deb' | sort)"
while IFS= read -r deb; do
    printf 'X' | dd of="$deb" bs=1 count=1 conv=notrunc status=none
done <<<"$tampered_deb"
(
    mkdir "$work/tampered-download"
    cd "$work/tampered-download"
    reject 'Hash Sum mismatch' apt_run apt-get download offline-test-amd
)
echo 'PASS APT rejects a same-size tampered package'

