# flexiEdge 6.6.7 final13 — STUN warning disposition

**Decision: the residual STUN warning does not block production for final13.**

## Observation

The device agent periodically logs:

`FwStun: _handle_stun_none_response: failed getting public IP/port for address <WAN>, retry in 60 seconds`

This warning remains visible after the final13 build (for example on X-1 at
2026-12-15T23:59Z–2026-12-16T00:03Z). It is a STUN discovery warning, not a
tunnel/OSPF/IPsec or forwarding error.

## Evidence

- The reviewed STUN fix is present in the final13 image:
  `/opt/flexiwan/src/flexiagent/fwstun.py` SHA-256
  `4055d117303f88b5c204f4c1f14f6f241628a40978ff657eaa799c8b185f4541`
  matching the external-agent fix in the flexiagent checkout.
- The configured fallback server `stun.stunprotocol.org` does not resolve in
  the lab environment (`getent hosts stun.stunprotocol.org` fails), while
  UDP STUN probes to other configured servers (`stun.l.google.com:19302`,
  `stun.gmx.de:3478`) returned successful bind responses in the prior
  evidence collection.
- All four final13 devices maintain 6/6 management tunnels, 3 OSPF Full
  neighbors, 3 IPsec SAs in `tunnel Protect`, and 0% loss overlay probes.
- The warning is retried at 60 seconds; it does not stop `vpp`,
  `flexiwan-router`, management WebSocket connectivity, tunnel establishment
  or traffic forwarding.

## Decision

Waive this residual warning for the final13 lab candidate and production
gate review. It is an environmental STUN server/DNS discovery warning with
no observed dataplane or management functional impact. Follow-up cleanup of
the obsolete STUN server entry can be done separately; it must not be treated
as a release blocker.

Production cutover remains blocked by the other release gates, including
Gate 2 reproducible publication verification and explicit Gate 6 human
authorization.
