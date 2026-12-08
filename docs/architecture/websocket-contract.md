# Dashboard WebSocket protocol — v0.1 design

**Status (PF-05 IN PROGRESS):** native admission/subscription and bounded after-commit refresh-hint source candidate, default OFF; browser reconnect and post-subscription REST reconciliation source candidate also present; real TLS/browser joint acceptance remains NOT RUN. **Endpoint:** `wss://<configured-lan-host>/ws` (same-origin as the dashboard). **Scope:** server → authenticated browser notifications. **Agent traffic remains HTTPS REST.** See [ADR-0005](adrs/0005-rest-plus-websocket.md), [ADR-0006](adrs/0006-agent-rest-dashboard-ws.md) and [REST API](api-contract.md).

## Why and what is out of scope
The WebSocket channel reduces device-status/alert latency for 1–10 machines. It **does not** carry raw activity logs, screen recordings, video frames, arbitrary remote commands, authentication secrets or durable event acknowledgments. PostgreSQL + scoped REST queries remain the system of record; notifications are ephemeral hints to invalidate/refetch React Query data.

## Transport and authentication
- Caddy terminates TLS and forwards authenticated upgrade requests to Spring Boot's **native WebSocket handler** (no separate broker, STOMP service or Redis for v0.1).
- Browser uses an existing **Secure, HttpOnly, SameSite** admin session cookie. **Baseline admin role/group authorization is required in V0.1**, even though detailed audit activity and recording permissions arrive later. The server checks authentication during upgrade, exact allowed `Origin`, active session, role and device-group permissions; reject unauthorized upgrades with an HTTP error. Do **not** send access tokens in query parameters, logs or browser localStorage.
- WSS only; reject `ws://` outside localhost-only synthetic development. Restrict Caddy to authorized LAN networks.
- Cookie-based, read-only WS messages do not mutate server business state; **all** policy, pairing and other writes go through CSRF-protected REST APIs. Client requests to subscribe/unsubscribe are never authorization grants.
- Apply per-user connection count (proposal: 5), message-size cap (proposal: 64 KiB), outbound queue cap, and rate limits. Close slow clients rather than allowing unlimited memory.
- Revalidate auth/permissions on subscription, device/group changes, periodic lease and before every event dispatch. Close connections on logout, account/session revocation and permission changes (as practical); client must refetch after reconnect.

**Source checkpoint:** `MonitoringSocketConfiguration` mounts `/ws` only if the existing Console auth, directory service/HTTP and overview HTTP flags plus explicit `lanveriq.monitoring.websocket-enabled=true` are present (absent means OFF). No Caddy/owner/production wiring is changed; independent enrollment mode and prod are rejected. The actual HTTPS servlet session is bound, exact Origin and no query string required; current VIEW_HEALTH role, group and account/session version are queried, with all-or-none authorization of up to 10 canonical UUIDs. Limits: 32 connections total, 5 per user, 4 KiB inbound frames, 250 ms minimum inbound spacing, 8 KiB decorator buffer, 2 s decorator send limit and 15 s scheduled revalidation. These are source bounds, not measured slow-client or lease-latency guarantees. Logout/session ID/version changes close or deny; no credentials, inventory, IP/MAC, or raw activity in frames. 6b7c5cce admission source passed 6/6 CI. The next source checkpoint additionally sends value-free system.resync_required with reason committed_health_change to subscribed, freshly reauthorized connections after a successful heartbeat, ordinary activation or changed revocation transaction. The optional publisher registers afterCommit only inside an actual synchronized transaction; rollback or absent transaction emits nothing. No socket/DB I/O on the commit callback: per connection coalesces at most its 10 subscribed IDs, four workers, executor queue 32, one drain per connection, 250 ms scheduling tick. Busy workers leave pending hints bounded; this is not a hard latency guarantee. Revalidate current session and entire subscription before each dispatch. f97d06db final 7/7 SUCCESS; a9bf8bd4 final 7/7 and 03e5ea99 final 10/10 SUCCESS. Current source adds after-commit hints only for applied inventory (not duplicate/stale), a 30 s protocol Ping after the previous matching Pong, a 90 s outstanding Pong timeout, and a 60 s periodic value-free resync hint after subscription acceptance or the last refresh hint. Periodic reconciliation asks REST to recompute time-based status and recover silent loss; it does not fabricate a device.status.changed event. Lease, ping and reconciliation share the existing four bounded workers rather than performing DB/network I/O on the scheduling thread. Source limits are not hard real-time deadlines under a blocked worker. Independent enrollment, actual TLS/slow-client evidence and browser joint acceptance remain required. The browser source controller (staged-monitoring-feed) uses only canonical same-origin WSS, fresh REST session verification per reconnect, max 5 retries with exponential jitter (1s base, cap 30s), 10s operation/handshake deadline, exact subscription ACK, post-ACK REST snapshot, 250ms hint coalescing, 60s visible reconciliation and focus refresh. It stops on REST denial/policy close/malformed frames, clears data on uncertainty and rejects stale generations. The staged route candidate uses first 10 authorized rows and independent detail REST reads, not raw WS values; explicit monitoringRealtime prop defaults false and cannot be used for owner/other views. Hidden/pagehide/offline/logout stops and retains existing lock policy. Current checkpoint mounts only in hosted disposable Batch A, via explicit LANVERIQ_SYNTHETIC_PF05_WSS=1 at build/run, exact /ws on temporary loopback Caddy using the existing pinned mTLS hop (HTTP/1.1 upgrade), and the existing edge proof before Next page render. Production reference/owner/ordinary routes stay unchanged. Chromium regression source exercises anonymous and cross-group rejection, subscription/post-ACK REST order, scoped detail, native socket close/reconnect, periodic hint and logout. ac29b373 joint CI still running at review; Server #47813074608 failed source-only Caddy template extraction (four old arguments versus five current; Java tests not reached). Corrected regression covers five renderer combinations, exact /ws, pinned mTLS and disabled default, plus source gate and mocked idle lease revocation/connection cap tests. baa6e023 final 5/5 SUCCESS (Caddy 48/48 and Server unit/build). Current route optimization removes redundant parent list/overview/final identity check before the realtime child owns fresh auth and post-ACK snapshots, suppresses links to unmounted isolated pages, and fences delayed child lock callbacks with the parent operation epoch. ac29b373 Batch A #47813074634 final three jobs SUCCESS, real Chromium job 146608226405 explicitly passed native WSS anonymous/cross-group rejection, exact subscription, post-ACK REST, detail, actual reconnect, periodic hint and logout. af7e3f57 route optimization final 10/10 SUCCESS. Current regression adds real PG18 synthetic-grant deletion while subscribed, 1008 policy close, DOM/REST denial and no automatic retry, logout then exact fixture restoration. 2004a22d final 5/5 SUCCESS; Batch A #47816044544 all three jobs passed, actual Chromium job 146618365463 at 12:18:45Z explicitly verified live PG18 grant removal, close 1008, DOM erasure, REST detail denial, no automatic retry, logout and exact fixture restoration. New synthetic blocked-send regression uses the real afterCommit callback and dispatch handler, two mocked transports, and 1000 callbacks to verify independent progress and one coalesced slow-client follow-up. No actual TLS throughput or hard slow-client timeout measured. 5d178000 final 5/5 SUCCESS; eb71c84e registration 4/4 SUCCESS. Current early hosted acceptance uses the existing mTLS Agent credential before expiry, one new request ID/time with identical durable telemetry, exact ACK/PG18 receipt, real committed_health_change hint before REST, and new DOM receive timestamp. Replay must return empty 409 without mutation/extra hint. Uses curl synthetic sender, not a new Rust runtime session. One observed end-to-end latency sample is not a production SLO. Source review corrects the shared NSS-helper assertion without changing the separate PF-01 trust store; first-send timestamp and byte-identical replay are explicit. Reviewed candidate 5cf899a1 integrated into current main. New joint CI PENDING; live revocation verified at 2004a22d, commit-driven delivery not yet verified. The existing revoked Agent credential is not reactivated. Same-login multi-endpoint scope race and full-page subscription/pagination remain limitations. Source tests are not actual browser TLS evidence. No claim of live monitoring or production readiness. A separate explicit hosted owner build-only gate generates the protected product /monitoring URL and owner shell using the same session boundary/feed; default owner/independent enrollment and ordinary preview stay closed. No Caddy/local activation or actual TLS proof for this owner URL yet. b370e797 joint CI running; new generated-build CI PENDING. Final b370e797 9/10, early commit gate failed before POST on raw milliseconds versus existing REST rounded-second projection. Corrected regression independently requires exact projected REST and DOM values and full PG microsecond/ledger preservation. b59f4a32 owner generated build PASS, Next visual regex regression corrected; new CI PENDING.

## Message envelope (server → browser)
~~~json
{
  "protocol_version": 1,
  "type": "device.status.changed",
  "notification_id": "bf4c1a31-417f-4fe0-9b18-1d4e144e15c0",
  "server_time": "2026-10-30T08:40:00Z",
  "device_id": "018f9fad-5c71-7db1-b89e-b71f8d620f44",
  "payload": {
    "status": "online",
    "last_seen_at": "2026-10-30T08:39:58Z"
  }
}
~~~

- JSON UTF-8; `protocol_version` is a **number**. Every message includes `type`, `notification_id`, `server_time`, and `payload`. `device_id` is included for device-scoped messages; omit for global/system messages. Additional fields must be additive and optional within the same major protocol version.
- Payloads carry **minimal metadata** (status, counts, timestamps), not user activity titles/URLs/content or videos. Device/group names are scope-filtered.
- Notifications are not guaranteed to arrive in order, exactly once, or at all. `notification_id` helps clients deduplicate within a connection, but must not be used to acknowledge or purge Agent events.

## Initial message types
| Type | Milestone | Minimal payload / effect |
|---|---|---|
| `system.ready` | v0.1 | `{connection_id, server_time, protocol_version}` for connection health; then REST refresh |
| `device.status.changed` | v0.1 | `{status, last_seen_at}` refresh scoped device list/detail |
| `agent.backlog.changed` | v0.1 | `{queue_count, queue_bytes, integrity_degraded}` refresh device health; throttle/coalesce |
| `device.enrollment.changed` | v0.1 | `{enrollment_state}` after admin enrollment/revoke transaction |
| `device.inventory.changed` | v0.1 | `{inventory_revision, received_at}` refresh restricted inventory via REST; **no IP, MAC, serial or detailed hardware in WS frame** |
| `collector.state.changed` | v0.2 | `{source, state, observed_at}` refresh collector status |
| `audit.ingest.available` | v0.2 | `{latest_received_at}` refresh visible timeline; never include raw event |
| `recording.session.changed` | v0.3 | `{state, session_id}` only for separately entitled, case-scoped viewers |
| `recording.upload.failed` | v0.3 | `{session_id, failure_code}` restricted video-health notification |
| `system.resync_required` | v0.1 | `{reason}` client must refetch all authorized REST resources |

`device.heartbeat.received` may be **coalesced** into device-status/health updates rather than pushed every 30s. For an offline transition with no incoming HTTP request, a server scheduler detects the state change and emits `device.status.changed` only **after** state transition is determined.

## Browser → server frames
Initial version only supports:
~~~json
{"protocol_version":1,"type":"subscribe","request_id":"req-001","device_ids":["018f9fad-5c71-7db1-b89e-b71f8d620f44"]}
~~~
- `device_ids` is a bounded allowlist of requested visible devices (max 10 in v0.1); empty means no device-specific subscription. Server intersects request with active server-side scope. Do not allow wildcards, raw SQL filters, arbitrary topic names or admin commands.
- Reply `subscription.accepted` with only authorized `device_ids`, or `subscription.rejected` without leaking hidden device existence. Refresh subscription after any role/group change. A dashboard overview may request all **currently entitled** devices using REST first; it never subscribes to the entire LAN by client claim.
- Browser may send `unsubscribe` (same request_id/device_ids shape); all other inbound message types are unsupported. Browser WebSocket Ping is protocol-level, not an application event.

## Connection and resynchronization
1. Load authenticated dashboard shell. Open WSS and wait for `system.ready`.
2. **Close the initial snapshot/subscription gap deliberately:** after `system.ready`, fetch an initial scope-filtered REST device-ID list, send `subscribe` for those IDs and wait for `subscription.accepted`, **then fetch the authoritative REST snapshot again**. While that final snapshot is in flight, buffer/coalesce any matching WS hints and invalidate/refetch once it settles. Do not declare the view synchronized from a snapshot taken before the subscription was active.
3. On a notification, invalidate matching TanStack Query keys and fetch on demand; coalesce bursts (draft: 250–1000 ms).
4. On disconnect or server restart, mark feed as `reconnecting`; retry with exponential backoff + jitter (draft base 1 s, cap 30 s), stop after explicit 401/403 until re-login.
5. After **every** successful reconnect, re-authenticate, refresh the authorized device list, resubscribe and take a **post-subscription REST snapshot** of affected resources. Notifications can be lost/reordered; no replay cursor is promised.
5a. **Silent lost hint while the socket remains open:** also reconcile the authorized REST overview on tab visibility/focus/resume and at a **low-frequency configurable interval (pilot proposal: 60–120 s while visible)**, merging with any in-flight refetch. Show `as_of`/last-refresh and stale state; do not poll unlimited audit timelines. WSS connection health is not evidence of up-to-date data.
6. Server sends WS protocol ping periodically (draft: 30 s) and closes idle/dead connections (draft: 90 s). Proxies must permit idle timeout longer than ping interval.
7. If server outbound queue exceeds its per-connection cap, issue `system.resync_required` when possible, close with appropriate code and rely on REST reconnect; do not block ingestion.

## Publishing rules
The Spring service uses an **in-process dispatcher** on a single app instance. Dispatch notifications **only after the PostgreSQL commit succeeds** (e.g. transaction-after-commit callback); never publish if transaction rolls back. A periodic timer detects expired heartbeats; read-only device status can be computed from latest server receive time. No event bus or queue in v0.1.

## Security and privacy tests
- Rejected anonymous/expired session; rejected foreign `Origin`; no cookie/token in URL.
- Cross-group subscription denied, and no cross-group events leak when group changes mid-session.
- Revoke/logout terminates delivery, recording notifications remain case scoped.
- Inbound payload size cap, malformed JSON, unsupported version, flood/slow consumer limits.
- Server emits after commit only; failure/rollback emits nothing.
- Client initial connect/reconnect closes the snapshot-to-subscribe race using a post-subscription REST refresh; duplicate/out-of-order events are harmless. Test a status update occurring after the first REST list response but before `subscription.accepted`, plus a **silently dropped notification with WSS still open** and a browser tab resuming.

## Diagram
See [WebSocket sequence](../diagrams/websocket-flow.md) and [overall component architecture](../diagrams/component-architecture.md).
