# Watchdog policy pending for the 6.6.5 candidate

Production use is blocked. In the inherited `fwwatchdog.py`,
`FwWatchdogConnection.update_connection_status(False)` returns before
incrementing or persisting reconnect failures and before starting or notifying
the connection recovery state machine. The bypass can leave a genuine
management outage unrecovered. The prior code comment records the motivation:
connection recovery could stop a router shortly after a successful local
start. The unconditional bypass applies to disconnects beyond that case.

A10 adds characterization tests for the inherited behavior. The candidate
keeps the baseline watchdog source byte for byte. Release approval needs a
separate policy decision on when recovery may intervene, with validation of
both management loss after local start and genuine outages.
