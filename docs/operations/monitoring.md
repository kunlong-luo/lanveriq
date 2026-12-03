# Operational signals and incident response

## Essential signals
Server: API uptime, DB connectivity, storage free %, event ingestion requests/latency, ingestion rejects/duplicates, retention queue, backup age, admin login failures.
Agent: last heartbeat, OS/capability, assigned policy digest, SQLite queue rows/bytes, oldest pending event, upload error class, clock drift, collector health, dropped-event/gap count.
Recording (later): OS permission/capture status, encoder failure, segment-close delay, pending upload bytes, rejected checksum, missing manifest and storage quota.

## Dashboard live-connection health
Track active WSS connections, rejected Origin/auth/scope upgrades, slow-consumer disconnects, notification queue depth and post-commit dispatch failures. WS messages are **not** durable: a client must refetch REST after reconnect. Alert on unusual failed upgrades and cross-scope violations without logging employee data or session cookies. See [WSS contract](../architecture/websocket-contract.md).

## Alerts and thresholds (initial examples)
- Device stale >90 seconds, offline >300 seconds; operator can distinguish powered off from network failure only with external evidence.
- Queue >70% early warning, >90% urgent; disk free <15%; expired/revoked credentials; repeated ingestion denial.
- Recording unavailability is **not** a reason to bypass a portal or system permission.
- Backup older than policy target; restore testing overdue.

## Incident response
1. Determine affected devices and exact interval without attributing motives to employees.
2. Preserve necessary server evidence with role-limited access and case reference.
3. Contain compromised credentials or endpoints, revoke/rotate identities.
4. Restore collection when lawful/authorized, record outage and data gaps.
5. Follow privacy incident notification procedures where applicable.
6. Verify recovery and document root cause, corrective action and real user impact.

## Auditability
Record admin data search/export/playback, denied access, enrollment, policy changes and retention deletion. Deny unaudited raw file access to video.

## Private service health

Use the existing local read-only smoke probe for ordinary HTTP loopback only. It rejects redirects, non-JSON, duplicate status, non-UP, component/detail disclosure, and anonymous device reads; never emits raw response bodies. Actuator UP is service/dependency health, not a device status, permission check, release approval, or full transaction acceptance. Do not expose management routes through Caddy. Any future container readiness/liveness, resource/retention settings and log collector require real topology and load evidence; avoid restarting a healthy process merely because optional Redis is down. See [deployment](../architecture/deployment.md).
