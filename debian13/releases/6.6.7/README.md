# Gate 1 component release · DEVELOPMENT-ONLY

`component-release.json` records `flexiwan-agent` Debian package `6.6.7-1`
for amd64 from Debian trixie/main. The signed APT `InRelease` authenticates
the `Packages` index, which records the exact package path and SHA-256.
The signed-APT verifier independently confirmed the hash-qualified path
recorded in the contract. The JSON itself has no detached signature.

Automatic dispatch is unauthorized. Eligibility is limited to the three
listed canaries, and any action requires fresh per-device approval. The
observed whole-device versions describe the smoke-test baselines. There
is no whole-device upgrade target. Keep the component version out of
the whole-device version and About display.

All three canaries passed short smoke tests. A prior tunnel outage
recovered spontaneously. Long-soak acceptance, rollback rehearsal,
device-side signature verification, and device-side runtime installation
have not been established.

From the repository root, run the offline contract test with
`python3 debian13/scripts/test-component-release-contract.py`.
