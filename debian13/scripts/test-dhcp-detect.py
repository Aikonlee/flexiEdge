"""Regression checks for DHCP discovery on an unnumbered VPP WAN.

Set FW_AGENT_DIR to the directory containing fwutils.py to test a separate
agent checkout. By default use debian13/.work/repos/flexiagent.
"""
import ast
import os
from pathlib import Path
import unittest

DEBIAN13 = Path(__file__).resolve().parents[1]
SOURCE = Path(os.environ.get("FW_AGENT_DIR", DEBIAN13 / ".work/repos/flexiagent")) / "fwutils.py"


class DhcpDetectTests(unittest.TestCase):
    def setUp(self):
        tree = ast.parse(SOURCE.read_text())
        names = {"_vpp_cli_reported_failure", "vpp_set_dhcp_detect"}
        functions = [node for node in tree.body if isinstance(node, ast.FunctionDef)
                     and node.name in names]
        self.assertEqual({fn.name for fn in functions}, names)
        self.commands = []
        namespace = {
            "dev_id_parse": lambda _: ("pci", None),
            "dev_id_to_vpp_sw_if_index": lambda _: 1,
            "vpp_sw_if_index_to_name": lambda _: "GigabitEthernet2/0/0",
            "_vppctl_read": lambda command, wait=False: self.commands.append(command) or "",
        }
        exec(compile(ast.Module(body=functions, type_ignores=[]), str(SOURCE), "exec"), namespace)
        self.configure = namespace["vpp_set_dhcp_detect"]

    def test_enable_provides_ipv4_to_receive_dhcp_replies(self):
        self.assertEqual(self.configure("pci:0000:02:00.00", False), (True, None))
        self.assertEqual(self.commands,
                         ["set interface ip address GigabitEthernet2/0/0 169.254.1.2/32"])

    def test_disable_removes_the_only_temporary_address(self):
        self.assertEqual(self.configure("pci:0000:02:00.00", True), (True, None))
        self.assertEqual(self.commands,
                         ["set interface ip address del GigabitEthernet2/0/0 169.254.1.2/32"])

    def test_cli_error_is_not_misreported_as_success(self):
        self.configure.__globals__["_vppctl_read"] = lambda command, wait=False: "unknown input"
        success, error = self.configure("pci:0000:02:00.00", False)
        self.assertFalse(success)
        self.assertIn("unknown input", error)


if __name__ == "__main__":
    unittest.main()
