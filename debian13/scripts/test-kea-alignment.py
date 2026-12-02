#!/usr/bin/env python3
"""C06: publish/debian13 build inputs must match the DHCP server the agent really uses (Kea).

Truth is *derived from the agent sources* (fwdhcp_server.py / fwglobals.py via AST), not hardcoded:
  * service name   <- 'systemctl start|stop|restart <unit>' strings in fwdhcp_server.py
  * validator      <- 'kea-dhcp4 -t <file>' string in FwDhcpServer._validate_config
  * config/lease/log paths <- KEA_DHCP_* / DHCP_LOG_FILE assignments in fwglobals.py

Environment (for independent replay against saved baseline inputs):
  FW_AGENT_DIR         directory holding fwdhcp_server.py/fwglobals.py   (default: <root>/agent)
  FW_PUBLISH_DEBIAN13  directory holding config/ and scripts/            (default: this file's debian13/)

Run from a publishing tree with an existing agent checkout:
  FW_AGENT_DIR=/absolute/path/to/flexiagent /usr/bin/python3 scripts/test-kea-alignment.py -v

Set KEA_DHCP4 to the absolute path of an isolated validator executable (or a
wrapper accepting -t and a config filename). Set KEA_RUNTIME_DIR to a directory
visible to that validator if its lease/log paths differ from the local paths.
No network, no apt, no systemctl: service calls are recorded by a stub, nothing is started.
If the real `kea-dhcp4` binary is absent the syntax-validation test is SKIPPED (reported as
BLOCKED), never faked as a pass.
"""
import ast
import ipaddress
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

HERE = Path(__file__).resolve()
DEBIAN13 = Path(os.environ.get("FW_PUBLISH_DEBIAN13", HERE.parents[1]))
AGENT = Path(os.environ.get("FW_AGENT_DIR", HERE.parents[3] / "agent"))

PACKAGES_FILE = DEBIAN13 / "config" / "target-packages.list"
ROOTFS_SCRIPT = DEBIAN13 / "scripts" / "02-build-rootfs.sh"
KEA_BINARY = os.environ.get("KEA_DHCP4", "kea-dhcp4")


def string_constants(tree):
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            yield node.value
        elif isinstance(node, ast.JoinedStr):       # f-strings: keep literal parts
            yield "".join(v.value if isinstance(v, ast.Constant) else "{}" for v in node.values)


def package_names():
    names = []
    for line in PACKAGES_FILE.read_text().splitlines():
        line = line.split("#", 1)[0].strip()
        if line:
            names.append(line)
    return names


def agent_service_names():
    tree = ast.parse((AGENT / "fwdhcp_server.py").read_text())
    units = set()
    for s in string_constants(tree):
        m = re.fullmatch(r"systemctl (start|stop|restart) (\S+)", s)
        if m:
            units.add(m.group(2))
    return units


def script_chroot_and_host_text():
    return ROOTFS_SCRIPT.read_text()


class TestPackagesAlignWithAgent(unittest.TestCase):
    def test_agent_uses_exactly_one_dhcp_unit_and_it_is_kea(self):
        self.assertEqual(agent_service_names(), {"kea-dhcp4-server"})

    def test_agent_global_paths_are_kea_paths(self):
        src = (AGENT / "fwglobals.py").read_text()
        self.assertIn("/etc/kea/kea-dhcp4.conf", src)
        self.assertIn("/var/lib/kea/dhcp4.leases", src)
        self.assertIn("/var/log/kea/kea-dhcp4.log", src)

    def test_package_list_installs_the_kea_service_the_agent_starts(self):
        pkgs = package_names()
        for unit in agent_service_names():          # unit name == Debian package name for kea-dhcp4-server
            self.assertIn(unit, pkgs)
        self.assertIn("kea-common", pkgs)           # config dir / shared libs, explicit not implicit

    def test_package_list_has_no_competing_isc_dhcp_server(self):
        pkgs = package_names()
        self.assertFalse([p for p in pkgs if p.startswith("isc-dhcp")], pkgs)

    def test_package_list_has_no_unused_kea_daemons(self):
        # the agent only drives kea-dhcp4; other Kea daemons must not be pulled in explicitly
        for p in package_names():
            if p.startswith("kea-"):
                self.assertIn(p, {"kea-dhcp4-server", "kea-common"}, p)

    def test_package_list_has_no_duplicates_for_kea(self):
        kea = [p for p in package_names() if p.startswith("kea-")]
        self.assertEqual(len(kea), len(set(kea)))


class TestRootfsScriptLifecycle(unittest.TestCase):
    def setUp(self):
        self.text = script_chroot_and_host_text()
        # non-comment lines only
        self.code = "\n".join(l for l in self.text.splitlines() if not l.lstrip().startswith("#"))

    def test_script_has_valid_bash_syntax(self):
        r = subprocess.run(["bash", "-n", str(ROOTFS_SCRIPT)], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_script_does_not_reference_isc_dhcp(self):
        self.assertNotRegex(self.code, r"isc-dhcp")

    def test_kea_service_is_disabled_by_default_inside_chroot(self):
        self.assertRegex(self.code, r"systemctl disable[^\n]*\bkea-dhcp4-server\b")

    def test_no_competing_dhcp_unit_is_enabled_anywhere(self):
        self.assertNotRegex(self.code, r"systemctl (--root=\S+ )?enable[^\n]*(kea|isc-dhcp)")

    def test_build_asserts_kea_disabled_in_final_rootfs(self):
        # like the vpp.service assertion: fail the build if the unit ended up enabled
        self.assertRegex(self.code, r'systemctl --root="\$ROOTFS" is-enabled[^\n]*kea-dhcp4-server')
        self.assertRegex(self.code, r"kea_state")

    def test_agent_driven_lifecycle_is_not_replaced_by_script(self):
        # the script must not start/restart DHCP itself
        self.assertNotRegex(self.code, r"systemctl (--root=\S+ )?(start|restart)[^\n]*(kea|isc-dhcp)")
        self.assertNotRegex(self.code, r"(kea|isc-dhcp)[^\n]*\.service[^\n]*WantedBy")


# --------------------------------------------------------------------------------------------
# Behaviour of the real FwDhcpServer (AST-extracted) in an isolated temp tree.

class IPNetwork:
    """Tiny stand-in for netaddr.IPNetwork (netaddr is not installed here)."""
    def __init__(self, text):
        i = ipaddress.ip_interface(text)
        self.ip = i.ip
        self._net = i.network
        self.network = i.network.network_address
        self.prefixlen = i.network.prefixlen

    def __contains__(self, other):
        return other._net.subnet_of(self._net)


class FakeFwObject:
    def __init__(self):
        self.log = Mock()


def load_fwdhcp_server(g, subprocess_stub):
    path = AGENT / "fwdhcp_server.py"
    tree = ast.parse(path.read_text(), filename=str(path))
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "FwDhcpServer")
    ns = {"csv": __import__("csv"), "ipaddress": ipaddress, "json": json, "os": os, "shutil": shutil,
          "subprocess": subprocess_stub, "re": re, "IPNetwork": IPNetwork,
          "fwglobals": SimpleNamespace(g=g), "fwutils": SimpleNamespace(), "FwObject": FakeFwObject}
    exec(compile(ast.Module(body=[cls], type_ignores=[]), str(path), "exec"), ns)
    return ns["FwDhcpServer"]


class TestAgentKeaConfigAndLifecycle(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="fwc06_"))
        self.addCleanup(shutil.rmtree, self.root, True)
        (self.root / "etc-kea").mkdir()
        self.conf = self.root / "etc-kea" / "kea-dhcp4.conf"
        self.systemctl = []                          # recorded, never executed
        self.validated = []
        outer = self

        class SubprocessStub:
            CalledProcessError = subprocess.CalledProcessError
            STDOUT = subprocess.STDOUT

            @staticmethod
            def check_call(cmd, shell=False):
                outer.systemctl.append(cmd)
                return 0

            @staticmethod
            def check_output(cmd, stderr=None, shell=False):
                outer.validated.append(cmd)          # validator is stubbed in this class
                return b""

        self.db = {"router_api": {"dhcpd": {"interfaces": {}}}}
        lan = {"dev_id": "pci:0000:04:00.00", "addr": "192.168.50.1/24", "type": "LAN"}
        g = SimpleNamespace(
            KEA_DHCP_CONFIG_FILE=str(self.conf),
            KEA_DHCP_CONFIG_FILE_BACKUP=str(self.conf) + ".fw_orig",
            KEA_DHCP_CONFIG_FILE_TMP=str(self.root / "kea-dhcp4.tmp"),
            KEA_DHCP_LEASE_DB_FILE=str(self.root / "dhcp4.leases"),
            DHCP_LOG_FILE=str(self.root / "kea-dhcp4.log"),
            db=self.db,
            router_cfg=SimpleNamespace(get_interfaces=lambda dev_id=None: [lan] if dev_id == lan["dev_id"] else []))
        self.g = g
        self.server_cls = load_fwdhcp_server(g, SubprocessStub)

    def add_lan(self, server):
        server.add("pci:0000:04:00.00", "192.168.50.100", "192.168.50.200", ["1.1.1.1"],
                   [{"mac": "aa:bb:cc:dd:ee:ff", "host": "h1", "ipv4": "192.168.50.50"}],
                   [], 7200, 3600)

    def test_creates_isolated_lan_dhcp_config(self):
        server = self.server_cls()
        self.add_lan(server)
        data = json.loads(self.conf.read_text())
        d4 = data["Dhcp4"]
        self.assertEqual(len(d4["subnet4"]), 1)
        subnet = d4["subnet4"][0]
        self.assertEqual(subnet["subnet"], "192.168.50.0/24")
        self.assertEqual(subnet["pools"], [{"pool": "192.168.50.100-192.168.50.200"}])
        self.assertIn({"name": "routers", "data": "192.168.50.1"}, subnet["option-data"])
        self.assertIn({"name": "domain-name-servers", "data": "1.1.1.1"}, subnet["option-data"])
        self.assertEqual(subnet["reservations"][0]["ip-address"], "192.168.50.50")
        self.assertEqual(d4["lease-database"]["name"], self.g.KEA_DHCP_LEASE_DB_FILE)
        self.assertEqual(d4["interfaces-config"]["interfaces"], ["*"])
        self.assertEqual(self.db["router_api"]["dhcpd"]["interfaces"], {"pci:0000:04:00.00": None})
        # touched only the isolated files, validator ran on the tmp copy (stubbed here)
        self.assertEqual(self.validated, ["kea-dhcp4 -t %s" % self.g.KEA_DHCP_CONFIG_FILE_TMP])
        self.assertEqual(self.systemctl, [])         # adding a subnet never starts the service

    def test_remove_drops_subnet(self):
        server = self.server_cls()
        self.add_lan(server)
        server.remove("pci:0000:04:00.00")
        self.assertEqual(json.loads(self.conf.read_text())["Dhcp4"]["subnet4"], [])
        self.assertEqual(self.db["router_api"]["dhcpd"]["interfaces"], {})

    def test_lifecycle_commands_target_the_packaged_kea_unit_only(self):
        server = self.server_cls()
        server.start()
        server.stop()
        server.restart()
        self.assertEqual(self.systemctl, ["systemctl start kea-dhcp4-server",
                                          "systemctl stop kea-dhcp4-server",
                                          "systemctl restart kea-dhcp4-server"])

    def test_reset_config_stops_service_and_keeps_backup_of_linux_config(self):
        self.conf.write_text(json.dumps({"Dhcp4": {"interfaces-config": {"interfaces": ["eth5"]}}}))
        server = self.server_cls()
        server.reset_config(["eth5"])
        self.assertEqual(self.systemctl, ["systemctl stop kea-dhcp4-server"])
        self.assertTrue(os.path.exists(self.g.KEA_DHCP_CONFIG_FILE_BACKUP))
        self.assertEqual(json.loads(self.conf.read_text())["Dhcp4"]["interfaces-config"]["interfaces"], [])

    def test_restore_config_restores_backup_then_restarts(self):
        self.conf.write_text("{}")
        Path(self.g.KEA_DHCP_CONFIG_FILE_BACKUP).write_text('{"Dhcp4": {"orig": true}}')
        server = self.server_cls.__new__(self.server_cls)
        FakeFwObject.__init__(server)
        server.restore_config()
        self.assertEqual(json.loads(self.conf.read_text()), {"Dhcp4": {"orig": True}})
        self.assertFalse(os.path.exists(self.g.KEA_DHCP_CONFIG_FILE_BACKUP))
        self.assertEqual(self.systemctl, ["systemctl restart kea-dhcp4-server"])


class TestRealKeaSyntaxValidation(unittest.TestCase):
    """Runs the *real* `kea-dhcp4 -t` on a config produced by FwDhcpServer.add().
    SKIPPED (= BLOCKED, not passed) when the binary is not installed on this host."""

    def validate_generated_config(self, linux_interfaces, preserve_ip):
        binary = shutil.which(KEA_BINARY)
        if not binary:
            self.skipTest(f"BLOCKED: {KEA_BINARY} unavailable")
        root = Path(tempfile.mkdtemp(prefix="fwc06real_"))
        self.addCleanup(shutil.rmtree, root, True)
        conf = root / "kea-dhcp4.conf"
        candidate = root / "tmp.conf"
        runtime = Path(os.environ.get("KEA_RUNTIME_DIR", root))
        outer = self

        class SubprocessReal:
            CalledProcessError = subprocess.CalledProcessError
            STDOUT = subprocess.STDOUT

            @staticmethod
            def check_output(cmd, stderr=None, shell=False):
                outer.assertEqual(cmd, f"kea-dhcp4 -t {candidate}")
                result = subprocess.run([binary, "-t", str(candidate)],
                                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
                print(f"\n{outer._testMethodName}: generated input\n{candidate.read_text()}"
                      f"\nkea-dhcp4 -t exit status {result.returncode}\n"
                      f"{result.stdout.decode(errors='replace')}", flush=True)
                result.check_returncode()
                return result.stdout

            @staticmethod
            def check_call(cmd, shell=False):
                outer.fail(f"service call attempted: {cmd}")

        lan = {"dev_id": "pci:0000:04:00.00", "addr": "192.168.50.1/24"}
        if linux_interfaces is not None:
            conf.write_text(json.dumps({"Dhcp4": {"interfaces-config": {"interfaces": linux_interfaces}}}))
        g = SimpleNamespace(
            KEA_DHCP_CONFIG_FILE=str(conf), KEA_DHCP_CONFIG_FILE_BACKUP=str(conf) + ".bak",
            KEA_DHCP_CONFIG_FILE_TMP=str(candidate), KEA_DHCP_LEASE_DB_FILE=str(runtime / "leases"),
            DHCP_LOG_FILE=str(runtime / "kea.log"),
            db={"router_api": {"dhcpd": {"interfaces": {}}}},
            router_cfg=SimpleNamespace(get_interfaces=lambda dev_id=None: [lan]))
        server = load_fwdhcp_server(g, SubprocessReal)()
        server.add(lan["dev_id"], "192.168.50.100", "192.168.50.200", ["1.1.1.1", "8.8.8.8"],
                   [{"mac": "aa:bb:cc:dd:ee:ff", "host": "printer", "ipv4": "192.168.50.50",
                     "useHostNameAsDhcpOption": True}],
                   [{"option": "domain-name", "value": "example.test"},
                    {"option": "routers", "value": "192.168.50.1, 192.168.50.110"}],
                   7200, 3600, preserve_ip=preserve_ip)
        self.assertTrue(conf.exists())
        self.assertEqual(json.loads(conf.read_text())["Dhcp4"]["interfaces-config"]["interfaces"], ["*"])

    def test_generated_config_passes_kea_dhcp4_t(self):
        self.validate_generated_config(linux_interfaces=None, preserve_ip=False)

    def test_config_after_linux_interface_removal_passes_kea_dhcp4_t(self):
        self.validate_generated_config(linux_interfaces=[], preserve_ip=False)

    def test_preserve_ip_config_passes_kea_dhcp4_t(self):
        self.validate_generated_config(linux_interfaces=None, preserve_ip=True)


if __name__ == "__main__":
    unittest.main()
