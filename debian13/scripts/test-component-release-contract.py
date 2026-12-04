#!/usr/bin/env python3
"""Validate the Gate 1 component release contract without contacting APT or devices."""

import json
from pathlib import Path
import unittest


CONTRACT_PATH = (
    Path(__file__).resolve().parents[1]
    / "releases" / "6.6.7" / "component-release.json"
)
PACKAGE_SHA256 = "583d0d001371a80de4067b416b97160a976d4a826b12ca1c41c0ea7736eb095e"


def unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate JSON key: {key}")
        result[key] = value
    return result


class ComponentReleaseContractTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.contract = json.loads(
            CONTRACT_PATH.read_text(encoding="utf-8"), object_pairs_hook=unique_keys
        )

    def test_envelope(self):
        self.assertEqual(
            set(self.contract),
            {
                "schema_version", "gate", "status", "release_type", "package",
                "apt_provenance", "deployment", "hardware_evidence", "pending",
            },
        )
        for key in ("schema_version", "gate"):
            with self.subTest(key=key):
                self.assertIs(type(self.contract[key]), int)
                self.assertEqual(self.contract[key], 1)
        self.assertEqual(self.contract["status"], "DEVELOPMENT-ONLY")
        self.assertEqual(self.contract["release_type"], "component")

    def test_package_and_apt_provenance(self):
        self.assertEqual(self.contract["package"], {
            "name": "flexiwan-agent",
            "debian_version": "6.6.7-1",
            "architecture": "amd64",
            "sha256": PACKAGE_SHA256,
        })
        provenance = self.contract["apt_provenance"]
        self.assertEqual(provenance, {
            "repository": "https://deb.opensource-opennetworking.org/current",
            "suite": "trixie",
            "component": "main",
            "signing_key_fingerprint": "9C855899E18B3020823AFDF1B0664CC7C45B00BD",
            "verification_chain": [
                "signed InRelease",
                "InRelease-authenticated Packages index",
                "exact package SHA-256",
            ],
            "package_filename": (
                f"pool/main/f/flexiwan-agent/{PACKAGE_SHA256}/flexiwan-agent_amd64.deb"
            ),
            "json_detached_signature": False,
        })
        self.assertIs(provenance["json_detached_signature"], False)

    def test_dispatch_and_whole_device_guards(self):
        deployment = self.contract["deployment"]
        self.assertEqual(deployment, {
            "automatic_dispatch_authorized": False,
            "eligibility": "tested_canaries_only",
            "fresh_per_device_approval_required": True,
            "whole_device_target": None,
            "write_whole_device_version_or_about": False,
        })
        self.assertIs(deployment["automatic_dispatch_authorized"], False)
        self.assertIs(deployment["fresh_per_device_approval_required"], True)
        self.assertIs(deployment["write_whole_device_version_or_about"], False)

    def test_canary_evidence_and_pending_work(self):
        evidence = self.contract["hardware_evidence"]
        self.assertEqual(evidence, {
            "scope": "short_smoke_only",
            "canaries": [
                {
                    "name": "X-1",
                    "uuid": "48142760-71F5-43EB-878B-7580B306E74A",
                    "observed_whole_device_version": "6.6.2",
                    "short_smoke": "PASS",
                },
                {
                    "name": "X-2",
                    "uuid": "52F5EDBE-E6D5-4AE0-AE9D-B294205A483A",
                    "observed_whole_device_version": "6.6.2",
                    "short_smoke": "PASS",
                },
                {
                    "name": "X-3",
                    "uuid": "65E0F9EA-A570-4E3D-AB97-A1CAF1909123",
                    "observed_whole_device_version": "6.6.3",
                    "short_smoke": "PASS",
                },
            ],
            "prior_tunnel_outage": "recovered_spontaneously",
            "long_soak_accepted": False,
        })
        self.assertIs(evidence["long_soak_accepted"], False)
        self.assertEqual(self.contract["pending"], {
            "rollback_rehearsal": "pending",
            "device_side_signature_verification": "pending",
            "device_side_runtime_installation": "pending",
        })


if __name__ == "__main__":
    unittest.main()
