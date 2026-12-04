#!/usr/bin/env bash
set -euo pipefail

# On an authorized canary after boot, verify DNS resolution of time.cloudflare.com
# and UDP/123 reachability. Run timedatectl show-timesync --all and confirm
# ServerName is time.cloudflare.com and NTPMessage shows a received sample.
# Confirm NTPSynchronized=yes with timedatectl show -p NTPSynchronized.
# Use timedatectl timesync-status to check the absolute offset against the
# agreed canary tolerance over successive polls within the acceptance window.

python3 - "$(dirname -- "${BASH_SOURCE[0]}")" <<'PY'
from pathlib import Path
import re
import shlex
import subprocess
import sys
import unittest

scripts = Path(sys.argv[1]).resolve()
build = scripts / "02-build-rootfs.sh"
source = build.read_text()
packages = (scripts.parent / "config/target-packages.list").read_text()
configuration = "[Time]\nNTP=time.cloudflare.com\nFallbackNTP=\n"
enable = "systemctl --root=/ enable systemd-timesyncd.service"


def chroot_body(text, delimiter):
    return text.split(f"<<'{delimiter}'\n", 1)[1].split(f"\n{delimiter}\n", 1)[0]


def has_target_package(text):
    return sum(line.split("#", 1)[0].strip() == "systemd-timesyncd"
               for line in text.splitlines()) == 1


def has_time_sync_setup(text):
    setup = chroot_body(text, "CHROOT_EOF")
    drop_in = (
        "install -D -o root -g root -m 0644 /dev/stdin \\\n"
        "  /etc/systemd/timesyncd.conf.d/flexiedge-cloudflare.conf <<'TIMESYNCD_CONF'\n"
        f"{configuration}TIMESYNCD_CONF\n{enable}\n"
    )
    return (
        "exit 101\nPOLICY_EOF\n" in text
        and 'PACKAGES="$PACKAGES" chroot "$ROOTFS" /bin/bash -euo pipefail' in text
        and setup.index("apt-get install") < setup.find(drop_in)
        and text.index("exit 101\nPOLICY_EOF\n") < text.index("apt-get install")
        < text.index(drop_in) < text.index("<<'CHROOT_TIMESYNCD_EOF'")
        < text.index('rm -f "$ROOTFS/usr/sbin/policy-rc.d"')
    )


class TimeSyncTests(unittest.TestCase):
    def test_shell_syntax(self):
        for path in (build, scripts / "test-time-sync.sh"):
            subprocess.run(["bash", "-n", str(path)], check=True)
        for delimiter in ("CHROOT_EOF", "CHROOT_TIMESYNCD_EOF"):
            subprocess.run(["bash", "-n"], input=chroot_body(source, delimiter),
                           text=True, check=True)
        result = subprocess.run(["bash", "-n"], input="if true; then\n",
                                text=True, capture_output=True)
        self.assertNotEqual(result.returncode, 0)

    def test_target_package(self):
        self.assertTrue(has_target_package(packages))
        for replacement in ("", "#systemd-timesyncd\n", "systemd-timesyncd-extra\n"):
            with self.subTest(replacement=replacement):
                self.assertFalse(has_target_package(
                    packages.replace("systemd-timesyncd\n", replacement)))

    def test_target_setup(self):
        self.assertTrue(has_time_sync_setup(source))
        for original, replacement in (
            ("exit 101", "exit 0"),
            ("FallbackNTP=\n", "FallbackNTP=other.example\n"),
            ("NTP=time.cloudflare.com\n", "NTP=other.example\n"),
            (enable, enable.replace("enable", "enable --now")),
            ('PACKAGES="$PACKAGES" chroot "$ROOTFS"', 'PACKAGES="$PACKAGES"'),
        ):
            with self.subTest(replacement=replacement):
                self.assertFalse(has_time_sync_setup(source.replace(original, replacement, 1)))

    def run_guard(self, *, package="install ok installed", state="enabled",
                  metadata="0:0:644", unit=True, config=True, contents=configuration):
        # Use the named build script as an existing regular-file fixture.
        # Stub only the target queries and drop-in content comparison.
        fixture = shlex.quote(str(build))
        missing = shlex.quote(str(build / "missing"))
        guard = chroot_body(source, "CHROOT_TIMESYNCD_EOF")
        guard = guard.replace("/usr/lib/systemd/system/systemd-timesyncd.service",
                              fixture if unit else missing)
        guard = guard.replace("/etc/systemd/timesyncd.conf.d/flexiedge-cloudflare.conf",
                              fixture if config else missing)
        stubs = '''
dpkg-query() {
  [[ "$*" == '-W -f=${Status} systemd-timesyncd' ]] || return 2
  printf '%s\n' "$PACKAGE"
  [[ -n "$PACKAGE" ]]
}
systemctl() {
  [[ "$*" == '--root=/ is-enabled systemd-timesyncd.service' ]] || return 2
  printf '%s\n' "$STATE"
  [[ "$STATE" != disabled ]]
}
stat() { printf '%s\n' "$METADATA"; }
cmp() {
  command cmp -s <(printf '%s' "$CONTENTS") -
}
'''
        return subprocess.run(
            ["bash", "-euo", "pipefail", "-s"], input=stubs + guard,
            env={"PATH": "/usr/bin:/bin", "PACKAGE": package, "STATE": state,
                 "METADATA": metadata, "CONTENTS": contents},
            text=True, capture_output=True,
        )

    def test_guard_accepts_valid_target(self):
        result = self.run_guard()
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_guard_rejects_invalid_target(self):
        for changes in (
            {"package": ""}, {"package": "deinstall ok config-files"},
            {"unit": False}, {"config": False}, {"metadata": "1000:0:644"},
            {"contents": configuration.replace("FallbackNTP=\n", "")},
            {"state": "disabled"}, {"state": "enabled-runtime"},
        ):
            with self.subTest(changes=changes):
                result = self.run_guard(**changes)
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn("Expected installed and enabled systemd-timesyncd", result.stderr)


unittest.main(argv=[sys.argv[0]], verbosity=2)
PY
