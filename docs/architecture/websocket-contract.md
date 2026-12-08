# Dashboard WebSocket protocol — implemented v1, V0.1

**Status (PF-05 DONE, limited development, 2026-12-07):** native default-OFF WSS admission, subscription, committed and periodic hints, reconnect, post-ACK REST and real online revocation have passed isolated L2. Final multi-page/HTTP acceptance passed. Actual owner/local and production networking remain closed. **Endpoint:** `wss://<configured-lan-host>/ws`, same-origin; current isolated console is `console.lanveriq.internal`. Agent traffic remains HTTPS REST. See [ADR-0005](adrs/0005-rest-plus-websocket.md), [ADR-0006](adrs/0006-agent-rest-dashboard-ws.md), [REST API](api-contract.md).

## Transport and authorization

- Native Spring WebSocket; isolated Caddy TLS and pinned upstream mTLS, exact Origin/Host and actual secure servlet session. Existing Secure/HttpOnly/SameSite cookie, no query string, token in URL, localStorage or WS credentials. The existing Console auth, directory service/HTTP and monitoring overview HTTP flags plus explicit `lanveriq.monitoring.websocket-enabled=true` are mandatory. Absent means OFF; production and independent enrollment rejected. No new broker, Redis authority or ordinary local Caddy route.
- Current account/session version, expiry and VIEW_HEALTH role/group scope checked on admission, subscription and dispatch/lease. A subscription is not a grant. Deny the entire request if any requested member or resulting subscription is unauthorized; no silent partial intersection.
- Source limits: 32 total sockets, 5/user, max 10 distinct device IDs per connection, 4 KiB inbound frame, at least 250 ms between inbound application frames. Concurrent decorator 8 KiB buffer/2 s send limit; 4 dispatch workers, bounded executor queue of 32, pending device IDs bounded by subscription. These are implementation bounds, not measured hard send/lease latency guarantees.

## Server → browser: exact envelope

~~~json
{
  "protocol_version": 1,
  "type": "system.resync_required",
  "notification_id": "bf4c1a31-417f-4fe0-9b18-1d4e144e15c0",
  "server_time": "2026-12-07T08:40:00Z",
  "payload": {"reason":"committed_health_change"}
}
~~~

Exactly five top-level fields; version numeric 1, UUID notification_id, ISO timestamp and object payload. No top-level device_id or raw health data. Client rejects unexpected envelope/message shape; additive extension is not implicitly accepted. Notification IDs are not durable cursors or Agent acknowledgments. Frames can be lost, duplicated or reordered.

| Implemented message | Payload and effect |
|---|---|
| `system.ready` | `{connection_id,protocol_version}`; nonempty connection string (not required to be UUID), numeric 1. Server time is in envelope. Read scoped IDs. |
| `subscription.accepted` | `{request_id,device_ids}`; exact authorized resulting set, sorted canonical UUIDs. Browser initial request must match exactly. |
| `subscription.rejected` | `{request_id}`; generic rejection without hidden device existence; policy close. |
| `system.resync_required` | `{reason}`, exactly `committed_health_change` or `periodic_reconciliation`. Re-read authorized REST; no rows, counts, device identities or activity content in hints. |

Earlier proposed `device.status.changed`, `agent.backlog.changed`, `device.enrollment.changed`, `device.inventory.changed` and v0.2/v0.3 collector/audit/recording events are **not implemented/accepted by the current v1 feed**. See historical design below; do not implement them as part of this checkpoint.

## Browser → server: exact read-only subscription

~~~json
{"protocol_version":1,"type":"subscribe","request_id":"initial","device_ids":["018f9fad-5c71-7db1-b89e-b71f8d620f44"]}
~~~

- Exactly four fields; `subscribe` or `unsubscribe`; request_id matches ASCII `[A-Za-z0-9_-]{1,64}`. IDs are canonical lowercase nonzero UUIDs, distinct, max ten; empty is valid. Reject duplicate JSON keys/trailing tokens, unsupported types/version, malformed frames, binary application frames and unauthorized requested/resulting sets.
- Subscribe adds requested IDs; unsubscribe removes requested IDs; union/result stays bounded and fully authorized. Browser uses a fresh socket for each page or generation, subscribes once with request_id initial, and waits for its exact ACK (not unsolicited ACK). No wildcard, arbitrary topic/SQL, write/command or employee data.
- Native WS Ping/Pong is transport control, not JSON. Server schedules ping at 30 s, matching Pong deadline 90 s, periodic scope lease 15 s, periodic reconciliation 60 s; scheduler ticks 250 ms, work dispatched on bounded workers. Timing is subject to worker/transport scheduling; a timeout or slow client is not permission to retain old data.

## Client synchronization and safety

1. Fresh same-origin session check; open WSS, wait ready, read current authorized page IDs, send subscribe and wait matching accepted set.
2. Fetch post-subscription authoritative REST page, overview and optional independently authorized detail. Re-read page membership/cursor/ID/group/label, verify session; compare with subscribed IDs. A mismatch or unavailable result clears data and reauthorizes/reconnects. This is defensive reconciliation, not an atomic cross-endpoint snapshot.
3. A hint schedules coalesced REST refresh after 250 ms; an in-flight refresh retains one dirty flag. Visible-page reconciliation also occurs at 60 s and on focus. Server-side periodic value-free hints reconcile time-driven status; there is no fabricated offline transition event.
4. Generation aborts/timers prevent stale callbacks. On transport loss clear data, use bounded exponential retries (five consecutive, 1/2/4/8/16 s with 0.75–1 jitter) and per-stage 10 s deadline. Native error clears display while waiting for authoritative close or deadline; policy/data close 1003/1007/1008/1009 locks, as do rejected subscription or unauthorized REST. No automatic unlock.
5. On page navigation close old socket, clear previous rows/detail and select the new authorized cursor. On hide/pagehide/offline/logout, stop and clear; parent session lock and explicit revalidation protect resumption. Browser reconnect is unrelated to Agent auto-recovery.

## Transaction dispatch and bounded behavior

`MonitoringChangePublisher` registers afterCommit only for an actual synchronized transaction. Successful heartbeat, ordinary activation, changed revocation and applied inventory publish a device ID internally; rollback, replay/duplicate or unapplied inventory emits no hint. The callback only adds matching subscribed IDs to bounded in-memory pending sets; network/DB authorization runs on dispatch workers. Before sending, revalidate current session and whole subscription. At most one scheduled drain per connection; coalesce while transport is blocked, retain bounded pending on executor rejection. Periodic reconciliation recovers silently lost hints. No raw inventory, counts, identifiers, employee content or secrets in notification hints, no event-broker dependency or durable replay promise.

## Actual evidence and limits

- [ac29b373 Batch A #47813074634](https://github.com/kunlong-luo/lanveriq/actions/runs/47813074634): actual TLS/Chromium admission, cross-group rejection, exact ACK → REST, detail, reconnect, periodic hint, logout.
- [2004a22d Batch A #47816044544](https://github.com/kunlong-luo/lanveriq/actions/runs/47816044544): online real PG18 grant removal, close 1008, DOM erase, detail denied, no retry and exact fixture restoration. [5d178000 Server #47816746089](https://github.com/kunlong-luo/lanveriq/actions/runs/47816746089): blocked mock transport plus healthy mock and 1,000 callbacks; synthetic concurrency proof, not physical slow TLS send limit.
- [19c8169a #47951628707](https://github.com/kunlong-luo/lanveriq/actions/runs/47951628707) and [434782a5 #47967646260](https://github.com/kunlong-luo/lanveriq/actions/runs/47967646260): all respective push CI and three-job real Batch A PASS. Actual committed synthetic mTLS heartbeat → exact PG18 receipt → hint → REST → DOM, replay 409 without additional mutation/hint; isolated submit-to-DOM samples 570/486 ms. Real live revocation passed again.
- [c495b69f #47976163007](https://github.com/kunlong-luo/lanveriq/actions/runs/47976163007): 5/5 push CI and three Batch A jobs SUCCESS. Actual Chromium job 147173928368 at 03:22:16Z confirmed real 10+1 cursor pages, exact native subscription sets, old socket closure, same-count group replacement closes 1008 and clears data, scoped REST denial/replacement and cleanup. 360 timed + 60 warm-up authorized HTTP calls zero errors; worst per-round P95 12 ms; five page transitions median 105.644 ms; third submit-to-DOM 469 ms. [Testing Strategy](../testing/strategy.md#performance) records all rounds and limits. Actual worst-case slow transport, atomic cross-endpoint read and independent production capacity not proven. Limited PF-05 development DONE; all release gates remain OPEN.

[Monitoring Center specification](../development/monitoring-center.md) · [WebSocket sequence](../diagrams/websocket-flow.md) · [ACTIVE PLAN](../planning/linux-v01-reuse-first-delivery-path-2026-11-24.md).

**Historical draft and detailed checkpoint history:** [fixed preceding contract](https://github.com/kunlong-luo/lanveriq/blob/c495b69f9445843794b276f39afa9e4f8fb2513c/docs/architecture/websocket-contract.md). Prior proposals and all failure evidence preserved there; this live contract supersedes its incompatible draft envelope/message types.
