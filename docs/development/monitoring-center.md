# Monitoring Center — V0.1 screen specification

**Route:** `/monitoring`. **Status (2026-12-07, PF-05 IN PROGRESS):** the ordinary preview remains disconnected; existing opt-in REST and scope-filtered synthetic/owner reads are reuse foundations, not an operational Monitoring Center. WSS and its real reconnect/reconciliation loop remain unimplemented/unverified. The core meaning of `监控中心` here is **fleet/device and collection health**, not undisclosed screen surveillance.

## Primary users and permissions
IT operator can view assigned device health, connectivity, queue and supported source status. Security auditor sees only permitted groups/metadata. Details of employee application content require separately authorized **Audit Center** access (v0.2); monitoring view must not become a shortcut around RBAC.

## UI composition
- Header: total enrolled, online, stale, offline, revoked; explicitly show last server refresh and WSS connection (connected/reconnecting/REST resync).
- Device grid/list: display label, OS name/version, **primary reported IP only with the additional `internal_operational` permission (otherwise omitted)**, Agent version, assigned group, `last_seen_at`, queue_count/bytes, policy version, CPU/RAM/disk **summary metrics**, collector capability and error state. The server-observed remote IP is shown separately on detail if useful; neither IP nor MAC is used as identity. Default view is **not an employee screen thumbnail grid**.
- Device drawer: heartbeats and gaps, recent upload error categories, source permissions, collection paused/unsupported status; **Hardware/Network tab** with CPU model/core count, total RAM, OS/kernel/build, per-volume total/free space, multiple NICs and IPv4/IPv6 addresses, nullable MAC, source+freshness and approved asset tag. Detailed NIC/MAC values require role/group permission; never publish them in WSS frames.
- Alerts: connection offline, queue quota, revoked credential, audit source unavailable, clock drift, storage capacity. Alerts are **operational signals**, not productivity or misconduct judgments.
- WSS updates are small scoped hints, not durable records; on first connection/reconnect retrieve authorized IDs, subscribe, then take a **post-subscription REST snapshot**.
- Admin actions: enroll/revoke (delegated), acknowledge an operational alert with reason/audit, view source capability; no arbitrary remote shell or hidden capture toggle.

**Current source boundary (baseline [7b1ab773](https://github.com/kunlong-luo/lanveriq/commit/7b1ab7730657cda8bf449aa31d94588122cb4432)):** `MonitoringOverviewRestController` serves opt-in `GET /api/v1/monitoring/overview`; the security chain requires Console auth, directory and overview HTTP gates, exact Host/Origin and revalidated session. `JpaMonitoringOverviewRepository` uses one PostgreSQL statement, database time, enabled user/role/group scope and EXISTS rather than role fanout. The eight fields are `as_of,total,online,stale,offline,revoked,pending,retired`; active authenticated server receive time determines connectivity (90/300 seconds). `DeviceDirectoryService` provides bounded UUID-cursor pages (1–100), authorized detail and independently restricted/audited network reads via the existing REST controller. Reuse these APIs. PF-03/04 exact-SHA limited L2 evidence is recorded in the [ACTIVE PLAN](../planning/linux-v01-reuse-first-delivery-path-2026-11-24.md); do not repeat unchanged evidence or infer WSS acceptance.

**Web source checkpoint (PF-05):** `createStagedConsoleReader` requires canonical same-origin HTTPS, no-store, no redirects and validated projection; `parseScopedConsoleOverview` checks counter partition and `isConsistentScopedDirectoryPage` detects some torn reads, not a same-count scope replacement. Shared `ScopedMonitoringMetrics` displays all seven counts and server `as_of`, explicitly REST-only, in the existing staged route/workspace consumers; ordinary preview/owner routing and authorization are unchanged. At functional checkpoint [981ec347](https://github.com/kunlong-luo/lanveriq/commit/981ec347f5183f15fc3cee7cbc0867e2f3a75fdf), [Next CI #47803858072](https://github.com/kunlong-luo/lanveriq/actions/runs/47803858072) reported 134/135 tests passed; five workflows failed at the same case-sensitive SSR `datetime` versus `dateTime` assertion. The regression now matches the HTML attribute name case-insensitively, compares both timestamps exactly, and checks every counter value. Fix verification is PENDING; live authorized monitoring remains NOT RUN. No runtime or authorization change in this repair.

**Remaining product exit:** integrate existing secured owner/development entry, directory controls and detail tabs, then use native Spring WebSocket under existing default-OFF trust boundaries (see [WSS contract](../architecture/websocket-contract.md)). Require fresh session/role/group verification on upgrade, subscription and dispatch, bounded connections/frames/queues and after-commit hints; no raw inventory or employee content in frames. On reconnect, authenticate, refresh authorized IDs, subscribe and fetch a post-subscription REST snapshot; reconcile silent losses on visible-page interval/resume, reject stale operation epochs and clear data on authorization uncertainty. Browser reconnect is not Agent automatic recovery. Validate subscription races, revocation, malformed frames, cross-group, timeout/slow-client and rollback negatives in real isolated TLS/PG18/Chromium. Establish comparable query, HTTP, reconnect and render measurements before scoring.

## Initial REST and WSS contracts (draft)
- `GET /api/v1/monitoring/overview` — server-derived counts within authorized device groups; includes `as_of`.
- `GET /api/v1/monitoring/devices?cursor=&limit=` — bounded, scoped device-health summaries; OS/CPU/RAM/disk and a primary IP **only if the caller has `internal_operational` authorization**; do not leak the value in JSON/WSS or summaries otherwise.
- `GET /api/v1/devices/{id}/inventory` — scoped full hardware, network and storage detail, multiple NICs/IPs.
- `GET /api/v1/devices/{id}/metrics` — time-range and size bounded CPU/RAM/disk trend.
- `GET /api/v1/devices/{id}/collection-gaps` — source coverage and inferred server gaps; role-authorized **health-only** coverage for IT operators; detailed event-level information is available only with an auditor's independent permission.
- WSS `device.status.changed`, `agent.backlog.changed`, `device.enrollment.changed` are already specified; never push employee raw content.

## Data freshness and privacy
Show `inventory_last_received_at` separately from `last_seen_at`. A 30s heartbeat does **not** imply a fresh disk/NIC/OS inventory. A system with multiple NICs may have no unambiguous primary IP; do not fabricate one. MAC/serial values are not broadcast as WSS notifications, and no public support screenshot may contain actual employee device identifiers. See [inventory contract](../architecture/device-inventory.md).

## Acceptance
- Online/stale/offline derives from server receive time; fake clocks cover threshold edges.
- Wrong group yields no rows/counts/pushes. Device credential cannot call admin APIs.
- Disconnection triggers visible degraded status + bounded reconnect + REST reconciliation.
- No device reports "all recorded" merely because heartbeat succeeds.
- Test on managed Windows 11 and supplied Pop!_OS 24.04 KDE/KWin pilot (session type still unconfirmed); mark incomplete real-device results.

**Diagram:** [Monitoring Center closure flow](../diagrams/monitoring-center-flow.md). [Dashboard UX](dashboard-ux.md).
