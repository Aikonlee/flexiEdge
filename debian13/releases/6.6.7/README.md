# Gate 1 component release · DEVELOPMENT-ONLY

> **Historical — superseded.** See the [6.6.7 milestone](MILESTONE-6.6.7.md) for the canonical artifact, gate decisions and production state.

`component-release.json` is the historical Gate 1 contract for
`flexiwan-agent 6.6.7-1`. The current production package is
`6.6.7-2`, documented in `component-6.6.7-2.md`. Do not use the old
contract JSON as the current package identity. The signed APT `InRelease`
authenticates the `Packages` index, which records the exact package path
and SHA-256. The signed-APT verifier independently confirmed the
hash-qualified path recorded in the contract. The JSON itself has no
detached signature.

Automatic dispatch is unauthorized. Eligibility is limited to the listed
canaries, and any action requires fresh per-device approval. The observed
whole-device versions describe the smoke-test baselines. There is no
whole-device upgrade target. Keep the component version out of the
whole-device version and About display.

X-1 and X-2 passed component-only activation, rollback and dataplane smoke
tests. The 24-hour soak, production signed-APT verification, physical
full-image acceptance and fleet rollout remain open. `production_ready`
remains false.

From the repository root, run the offline contract test with
`python3 debian13/scripts/test-component-release-contract.py`.
