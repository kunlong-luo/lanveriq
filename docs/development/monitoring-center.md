# Monitoring Center — V0.1 screen specification

**Route:** `/monitoring`. **Status (PF-05 DONE, limited development, 2026-12-07):** native scoped REST/WSS, real TLS/browser reconciliation, committed heartbeat hints, replay rejection and live revocation have passed isolated L2. The protected owner product URL passed hosted generated-route build/SSR; ordinary preview remains disconnected and actual local owner/Caddy activation is NOT APPROVED. Final multi-page real-browser acceptance and bounded HTTP measurements passed at [c495b69f](https://github.com/kunlong-luo/lanveriq/commit/c495b69f9445843794b276f39afa9e4f8fb2513c). This is fleet/device and collection health, not employee surveillance.

## Primary users and permissions

IT operator and other current VIEW_HEALTH roles see only server-authorized groups. No employee activity, screen/recording data or arbitrary control. Network details require separate live role/group/internal_operational grants and audited reads; the monitoring feed never requests or retains restricted network values. Enrollment/revocation workflows and operational alert acknowledgement are separate authorized actions, not WSS commands.

## Implemented UI and data authority

- `MonitoringOverviewRestController` and `JpaMonitoringOverviewRepository`: one scoped PostgreSQL statement using database time and EXISTS (not role fanout); seven counters partition total: online, stale, offline, revoked, pending, retired. Show server `as_of`. Connectivity depends on authenticated server receive time (90/300-second thresholds), never registration alone.
- `DeviceDirectoryService` and existing REST reader: bounded UUID cursor pages (API 1–100), authorized detail, label/group, enrollment and health, last heartbeat, queue, reported gap risk, OS/CPU/RAM and inventory freshness. Unknown/unreported stays unknown; a successful heartbeat does not prove complete collection.
- Shared `ScopedMonitoringMetrics`, `DeviceDirectory`, `DeviceDetailTabs`, owner ConsoleShell and existing design tokens; no new UI framework. Monitoring does not expose raw IP/MAC or restricted network action.
- Current page has at most ten WSS subscriptions. Overview covers the entire current authorized fleet, not just the page. Home/previous/next use UUID cursor navigation; history bounded to 100 cursors. A new page generation clears data, stops the old socket and freshly authorizes before rendering.
- WSS carries value-free refresh hints only. After ready, read current IDs, subscribe, verify exact ACK, then read authoritative REST data. Recheck page membership, group, label and cursor after overview/detail; use the latest authorized rows. A same-count group change must not restore old data. Separate endpoint reads remain **non-atomic**, not a transactionally consistent combined snapshot.
- UI distinguishes connecting, subscribing, syncing, synchronized, reconnecting, locked and unavailable. Show no old snapshot while uncertain. Reconnect is bounded and reauthorizes; logout, hide, pagehide and offline stop and clear; policy close locks without automatic retry. Manual revalidation is explicit. Browser reconnect does not enable Agent automatic recovery.
- Owner navigation/route generation is explicit hosted build-only, with edge proof and empty SSR. The normal owner local launcher still admits only login/devices; independent enrollment cannot enable this monitoring mount.

## Actual REST and WSS contracts

| Method/path | Current PF-05 use |
|---|---|
| GET `/api/v1/auth/session` | Revalidate the same administrator identity; no client identity cache. |
| GET `/api/v1/devices?limit=10&cursor=…` | Current authorized page; first page omits cursor. |
| GET `/api/v1/devices/{id}` | Independently scoped health/asset detail. |
| GET `/api/v1/monitoring/overview` | `as_of,total,online,stale,offline,revoked,pending,retired`. |
| WSS `/ws` | Strict v1 subscribe/ack and `system.resync_required`; see [implemented WSS contract](../architecture/websocket-contract.md). |

The existing restricted `/api/v1/devices/{id}/network` is not a monitoring feed endpoint. All actual reads are same-origin HTTPS, no-store, with current session/role/group scope. Planned `/api/v1/monitoring/devices`, separate inventory/metrics/collection-gaps endpoints, operational alerts, historical graphs and collector trend views are **not implemented by PF-05**; no simulated metrics or promised active endpoint.

## Evidence and remaining acceptance

- [19c8169a Batch A #47951628707](https://github.com/kunlong-luo/lanveriq/actions/runs/47951628707): real mTLS heartbeat transaction, exact PG18 receipt, committed hint → REST → DOM, replay 409 without extra hint; actual 570 ms submit-to-DOM sample. Real TLS WSS admission, cross-group denial, detail, reconnect, periodic reconciliation, logout, online grant removal/1008/DOM erasure/no retry and exact grant restoration passed.
- [434782a5 Batch A #47967646260](https://github.com/kunlong-luo/lanveriq/actions/runs/47967646260): 10/10 push CI, three Batch A jobs SUCCESS; second actual submit-to-DOM sample 486 ms. Strict typecheck and generated owner product route PASS.
- Final [c495b69f Batch A #47976163007](https://github.com/kunlong-luo/lanveriq/actions/runs/47976163007): all 5 push workflows and three Batch A jobs (147173928097/147173928368/147181057645) SUCCESS. Actual Chromium 2026-12-08 03:22:16Z verified 10+1 exact subscriptions, old socket closure, same-total group replacement, 1008 lock, data erasure, REST rejection/replacement and exact cleanup. All 360 timed authorized HTTP requests and 60 warm-ups valid, worst round P95 12 ms; five page transitions 102.476–107.747 ms (median 105.644); third submit-to-DOM 469 ms. See [actual per-round evidence](../testing/strategy.md#performance). Documentation 41e589f8 4/4. No production capacity, heartbeat P95, LCP/INP or controlled speedup claim.
- Actual local endpoint expansion, independent four-end deployment/real-device acceptance and production/official release remain separately gated. The existing [DoD](../planning/definition-of-done.md) limited exit is met with exact-SHA L1/L2 evidence, recorded performance limits and closure documents. Stop PF-05; PF-06 TODO requires separate authorization. Do not reopen earlier passed tasks.

## Privacy and freshness

Inventory receipt is distinct from heartbeat receipt. MAC/IP/serial, employee content and real credentials never enter WSS payloads or public evidence. See [inventory contract](../architecture/device-inventory.md), [Testing Strategy](../testing/strategy.md#performance), [ACTIVE PLAN](../planning/linux-v01-reuse-first-delivery-path-2026-11-24.md), [Monitoring Center flow](../diagrams/monitoring-center-flow.md) and [Dashboard UX](dashboard-ux.md).

**Historical design and checkpoint evidence:** [fixed preceding specification](https://github.com/kunlong-luo/lanveriq/blob/c495b69f9445843794b276f39afa9e4f8fb2513c/docs/development/monitoring-center.md); retains earlier failed CI, initial proposals and all exact-SHA links. This live specification describes implemented behavior, not those superseded draft interfaces.
