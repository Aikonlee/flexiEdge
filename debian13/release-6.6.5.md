# flexiEdge 6.6.5 lab candidate

The ISO incorporates agent commit `0854a1947cb6018cc3ded7c2c894955f3098998b`
on `debian-13/6.6.4`. Startup configuration regeneration retains an existing,
canonical global `dpdk { no-tx-checksum-offload }` flag. The fresh template
continues to leave the global flag unset.

The X2 canary used a separate, test-scoped live generator change that inserted
the flag unconditionally. The ISO intentionally leaves that behavior scoped
to X2. Approval for a fresh global checksum policy is unresolved.

The inherited watchdog disconnect bypass can leave genuine management outages
unrecovered. Production readiness is false and requires a separate
[watchdog policy decision](watchdog-policy.md).
