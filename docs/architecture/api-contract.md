# REST / Agent JSON / event wire contract v0.1 (design + default-OFF source slices)

**Base:** `/api/v1` over HTTPS only. Dashboard **WSS /ws** is documented separately in [WebSocket contract](websocket-contract.md) and is not used for endpoint batch ACKs. JSON UTF-8; server controls authorization. Version via both URL major and `schema_version` per event. This is a combined **design plus partial implementation**: Springdoc-generated Console device/auth/overview contracts have passed isolated checks; Agent JSON wire interoperability and the new default-OFF heartbeat HTTP controller are **not full end-to-end proof**. See [device transport stack](device-communication-stack.md) for actual rustls/mTLS/ACK status and open TLS version gate. The canonical delivery semantics are in [Event Delivery](event-delivery.md); the API and SQLite writer must conform to that one source of truth.

**Current implementation boundary (Batch A1, 2026-11-08):** the staged [Rust mTLS transport](../../apps/agent/src/transport.rs) provides bounded heartbeat/inventory/event batch methods but **the running Agent service is still idle, without live transport or enrolled keys**. The Spring `POST /api/v1/devices/{deviceId}/heartbeats` route now has source implementation behind **two explicit default-OFF feature flags** (`lanveriq.agent.ingress.assertions-enabled` AND `lanveriq.agent.heartbeat.http-enabled`). It requires an actual pinned Caddy-upstream TLS client certificate, loopback/TLSv1.3 client-auth=need, the canonical request identity and then the JPA active credential guard; **there is no production deployment or batch A TLS/PG18 E2E acceptance of this new route**. Event-batch/inventory/pairing and certificate registration/activation HTTP endpoints, actual Agent key custody and live collection remain unimplemented or inactive. SRV-02 internal pending→active JPA activation and signed-leaf registration are source-staged only. See [Batch A heartbeat source/acceptance](../development/batch-a-first-heartbeat-implementation.md), [SRV-02-REG manual gate](../testing/server-cert-registration-manual.md), and [AGT-03 manual cases](../testing/agent-transport-manual.md).

**PF-08 2026-12-12 correction:** event-batch restricted L2 6b7d205b/#48913123872 passed; prior implementation status is historical. FR18 candidate 88382a51/796ab73a adds optional heartbeat `host_metrics` (omitted by existing callers) with UTC `sampled_at` and optional integer `cpu_usage_percent` (0–100), `memory_used_bytes`, `uptime_seconds`, `system_volume_free_bytes` (nonnegative signed 64-bit). No arbitrary metrics or paths. At least one value required, sample age ≤120s and no later than heartbeat; server future allowance ≤5s. Disabled by default, denied in prod. V36 latest-only row is updated in the existing credential/replay transaction only when both sample and receive times advance ≥60s. Heartbeat receipt is not a metric-specific ACK. No historical metric API. Existing GET /devices/{id} optional host_metrics (detail only, gate/active/non-revoked/current group role plus internal_operational grant) adds source=agent_reported, sampled_at, received_at, freshness=fresh/stale, nullable integer CPU and nullable decimal string memory/uptime/system-volume values; no extra endpoint or list disclosure. Server derives freshness at query time, Web displays unknown and stale distinctly; no owner migration, actual source collection or scheduler authorized. See [inventory contract](device-inventory.md) and [FR evidence](../product/functional-closure.md). Server/PG source L1 and 796ab73a Rust contract 10/10 passed. Actual PG18 #48953171339 failed with missing V36 table (base target34); a55a7247 adds explicit target36/Flyway-enabled startup guard and disposable test target, does not raise base target or authorize owner migration; 7e4fef79 actual PG18 #48954270517 (12 classes ≥165 PASS) confirms the corrected schema/limited write and scoped read; Web #48954270449 183/183 PASS. Actual generated contract blocked on new field whitelist; 1746fa4e exact whitelist/types/negative repair 4/4 SUCCESS, no gate relaxation. 647531cb core L1 job150572759055 128 PASS/1 ignored, Clippy PASS; final 9/9, #48955585783 3/3 actual fixed invented metric foreground mTLS write/ordinary heartbeat preservation/HTTPS grant and withdrawal passed (source150574182077). 1f2a7128 adds existing real browser labeled metric DOM, category denial and reopened detail after withdrawal, final 3/3 and Batch A #48957100266 three jobs SUCCESS, actual source150579217225 scoped HTTPS and labeled Chromium DOM default denial/grant/reopened detail after withdrawal passed. PF-08 limited development DONE; actual OS sampling, active resource usage and metric-specific recovery remain unproved.

## Transport split
Rust Agent ↔ server: authenticated REST for enrollment, heartbeat and batches; browser ↔ server: REST for snapshots/mutations + authenticated WSS notifications. On every WS reconnect, the browser refetches scoped REST data. See [ADR-0006](adrs/0006-agent-rest-dashboard-ws.md).

**WEB-01-READ earlier internal stage (historical):** `DeviceDirectoryService` provides DB-scoped health-only keyset list/single-device projection; the default-OFF `DeviceDirectoryRestController` and independent Spring Security chain **now exist**. The statement that no HTTP controller exists was superseded by WEB-01-HTTP/NXT-20. A future `GET /devices` page is expected to return bounded `items` and opaque-to-client `next_cursor` (currently device UUID internally), with stable device ID, group, label and enrollment state; `last_seen_at`, `heartbeat_received_at`, `inventory_received_at`, `agent_version`, queue and OS/CPU/RAM fields are nullable. This is **not yet an accepted/generated OpenAPI JSON schema**. Unknown or out-of-scope IDs produce the same empty result for a future non-disclosing 404. Network/IP/MAC fields are **omitted**, never included as `null` in this health-only projection. Only future independently authorized network views may include them. A device with no heartbeat is not automatically online; the final server-derived status rule remains to be implemented and tested.

**WEB-01-HTTP source-stage (not deployed):** `GET /api/v1/devices` and `GET /api/v1/devices/{deviceId}` now have controller source, explicit `snake_case` health-only response records, Springdoc annotations and a **separate conditional Spring Security chain**. All three independent console-auth/directory/HTTP opt-in switches must be true; otherwise the existing deny-all filter applies. List: `cursor` UUID or omitted, `limit` 1–100 (default 50), `items` and nullable `next_cursor`; detail: 200 for visible device, same 404 for unknown/out-of-scope. No raw IP/MAC/credentials or event payload. Missing/expired session 401, unsafe/wrong console Host/Origin 403, invalid limits 400, GET responses `Cache-Control: no-store`. OpenAPI annotations are **not** a frozen or generated TypeScript client; real cookie/session/CSRF/TLS/PG acceptance is still blocked.

**PF-03 additive development contract (2026-12-06):** the existing `GET /api/v1/devices/{deviceId}` returns optional `inventory` with source `agent_reported`, exact decimal revision, UTC observation and receipt, bounded CPU/OS and collection states. `operational` is null without a live same-group VIEW_NETWORK role and internal_operational grant; only then are bounded volume/NIC summaries and address counts present. The list omits detail entirely. The current health contract still excludes raw IP/MAC. The internal audited transaction passed c65389e9 Batch A #47637706519 (PG18 suppression/role/revoke and single-statement budget). The separate development HTTP candidate GET /api/v1/devices/{deviceId}/network requires exactly one X-Lanveriq-Asset-Read: network header, no query, all existing default-OFF console/directory switches, current same-origin session and live same-group VIEW_NETWORK plus internal_operational grant. RestrictedNetworkDetail/Interface/Address are isolated from health models. Metadata-only audit commits before no-store 200; unknown/out-of-scope/absent/no-audit share empty 404. Missing/invalid header or query 400; session 401; perimeter 403; non-GET denied. Formal owner Web explicitly rereads scoped summary and validates exact revision/times/NIC/address counts before rendering separate ephemeral state; hide/tab change/navigation/reread/offline/logout clear it. No export, prefetch, persistent cache or production ingress. Source-generated contract 5e7cd795 #47639821839 SUCCESS; subsequent f0f959be fixes only Web JSX and adds PG18 baseline. Formal native/archive owner HTTPS #47743209886 both SUCCESS: explicit raw header, denial/default scope, exact MAC/IPv4/IPv6 DOM, hide, same-session revoke and metadata audit. Final f0f959be Batch A #47743209889 all three jobs SUCCESS and all 13 push workflows SUCCESS. PF-03 limited-development DONE; raw network route remains opt-in and ordinary health contract remains redacted. No actual grants or live collection enabled. See [inventory architecture](device-inventory.md).

**MVP-07 additive source contract (2026-11-27):** `DeviceHealthSummary` adds nullable `os_version` from the existing `device_inventory_current.os_version` column, for both the group-scoped list and detail. No new endpoint, migration, access grant or default enablement. The local owner-only acceptance probe requires matching nonempty OS name/version/CPU and positive integer memory in both responses; missing version is not inferred. Actual CI and local acceptance are recorded in the [local MVP ledger](../planning/local-mvp-tasks.md).

**Generated OpenAPI gate (synthetic-only):** The Springdoc annotations on `GET /api/v1/devices` and `GET /api/v1/devices/{deviceId}` are now exercised by a dedicated CI test that creates an actual `build/contracts/openapi.json` from `/v3/api-docs` within an isolated Boot MVC test context. A separate fail-closed verifier checks paths, methods, cookie security and field allowlists. The candidate JSON may be used to prototype Orval clients after CI succeeds, but does **not** yet prove real PostgreSQL/HTTPS/browser session integration, and does not turn on docs in the production application.

**Executed synthetic contract evidence (2026-10-31):** [Server CI #41190792718](https://github.com/kunlong-luo/lanveriq/actions/runs/41190792718) passed on commit `050610d222d6125fc49ff060ea80cd69d223b7e3`. The actual Springdoc-generated `openapi.json` for `GET /devices` and `GET /devices/{deviceId}` was validated against the exact two-route/GET-only/session-cookie/response-field contract and uploaded as the 14-day artifact `lanveriq-device-openapi-050610d222d6125fc49ff060ea80cd69d223b7e3`. This validates **source-generated metadata in a synthetic Boot MVC context only**, not live database row authorization, a signed HTTPS connection, accepted production browser sessions or a finished Orval client. Swagger and API docs remain OFF in default server config.

**MVP-15 connectivity projection (source candidate, CI and owner acceptance pending):** Scoped list/detail add optional `connectivity_status`. The existing PostgreSQL query uses one statement timestamp and authenticated heartbeat receipt: active online at age ≤90s, stale >90s to ≤300s, offline >300s or no receipt; revoked is explicit, pending/retired/future receipts are unknown. Browser shows the query snapshot, never infers connectivity from inventory or client time. No new route or permission is enabled.

**MON-01-OVERVIEW staged API:** The backend now has an independently opt-in, administrator-session-guarded `GET /api/v1/monitoring/overview`. Server-generated JSON is `{as_of,total,online,stale,offline,revoked,pending,retired}`, with one database clock snapshot and mutually exclusive counts; it never derives total counts from a client-side paginated list or discloses unassigned groups. Pending and retired are separate. This operation is part of the source-generated Springdoc contract verification but requires a new successful CI run before accepting the expanded artifact. Actual PG/TLS/browser execution still open.

**AUTH-01-SESSION-STATUS (source stage):** When the otherwise-default-OFF console authentication slice is enabled, `GET /api/v1/auth/session` returns `{ "login": "<normalized-login>" }` only for a currently authenticated, enabled account whose session version still matches the database. Anonymous or rotated sessions are rejected with **401**, not a browser redirect; the response uses `Cache-Control: no-store`. The Springdoc/Orval contract gate now includes this fourth GET-only path and **passed** [CI #41261183351](https://github.com/kunlong-luo/lanveriq/actions/runs/41261183351) together with synthetic Spring Security MVC lifecycle tests. It conveys authentication, **not** group authorization: device and monitoring queries independently recheck live group scopes in PostgreSQL. Actual browser-cookie, TLS, PostgreSQL and reverse-proxy acceptance remain unverified.

**AUTH-01-OPENAPI-FILTERS (source-stage):** The actual console authentication endpoints are `GET /api/v1/auth/csrf` (anonymous, 200 JSON `{csrfToken}`), `POST /api/v1/auth/login` (CSRF + exact HTTPS Origin, `application/x-www-form-urlencoded` `username,password`, 204 on success), `POST /api/v1/auth/logout` (authenticated secure session cookie + fresh CSRF + exact Origin, 204 on success). Spring Security owns both POSTs: the Springdoc customizer documents the existing filters and never creates an alternate login controller. The OpenAPI verifier demands exactly seven operations (5 GET + 2 POST), no credential fields in URL and no response body from POST success. [Java 25 CI #41262871704](https://github.com/kunlong-luo/lanveriq/actions/runs/41262871704) verified Springdoc generation, strict contract checking, real Orval Fetch/TanStack Query code generation (including `useMutation`), and TypeScript checking. All HTTP auth remains OFF by default; real PostgreSQL, TLS and browser acceptance are still pending.

### NXT-20 staged device directory query (default OFF, 2026-11-08)

The existing `GET /api/v1/devices` endpoint remains gated by **all three** console/session/directory/HTTP feature switches, with PostgreSQL live role/group authorization on every JPA query. The additive `GET /api/v1/devices?cursor=<uuid>&limit=50&sort=device_id_asc&group_id=<uuid>&label_prefix=<literal>` uses **only UUID ascending keyset order**, `limit` 1–100, an optional exact device-group intersection and an optional case-insensitive, literal, bounded 1–64-codepoint device-label prefix. Unsupported global name/group ordering returns 400; wildcards in the prefix are SQL-escaped, never interpreted as arbitrary globs. The existing allowlisted health-only `{items,next_cursor}` response and `no-store` behavior remain unchanged. `next_cursor` represents a live page boundary, **not** a cross-request snapshot, hidden-group total, signed grant or sort-independent cursor. Changing any filter/session resets the cursor. Details and test gates: [NXT-20 implementation contract](../development/frontend-backend-directory-nxt20.md). This is a compiled opt-in contract, **not** production permission to enable real sessions, employee data or public Pages API calls.

## Device API
| Method | Path | Principal | Semantics |
|---|---|---|---|
| POST | /enrollments | authenticated admin | Create one-use short-lived device code, device group, expiry |
| POST | /devices/enroll | pairing-capable installer on enrollment host | Validate token + CSR; create pending_certificate UUIDv7, **not an active credential** |
| GET | /devices/{id}/enrollment-csr | scoped authorized security admin on console host | Return stored pending CSR + server device/group/expiry metadata for independent operator review; no private key |
| POST | /devices/{id}/client-certificates | scoped authorized security admin on console host | Validate a separately signed clientAuth leaf/chain against pending CSR/SPKI, trusted client CA and device ID; atomically register pending credential fingerprint; no certificate signing on web server |
| POST | /devices/{id}/activate | bound pending-certificate Agent on **mTLS Agent host** | Verify registered certificate fingerprint and atomically activate pending enrollment; same-cert retries idempotent |
| POST | /devices/{id}/heartbeats | bound device credential | 30s status, version, queue and *latest sampled* CPU/RAM/volume health; **not** complete hardware info |
| POST | /devices/{id}/event-batches | bound device credential | Validate, insert-once, durable ack |
| GET | /devices | authorized operator | Scope-filtered paginated inventory |
| GET | /monitoring/overview | scoped IT operator | Server-derived online/stale/offline counts with `as_of`; never bypass group scope |
| GET | /monitoring/devices | scoped IT operator | Bounded fleet health/queue and permitted hardware summary; optional primary IP only if unambiguous/authorized |
| GET | /devices/{id} | authorized operator | Device detail, capability and health |
| POST | /devices/{id}/inventory | bound device credential | Idempotent bounded OS/CPU/RAM/NIC/IP/MAC/volume snapshot, versioned; **not** an event-batch ACK |
| GET | /devices/{id}/inventory | scoped IT/security operator | Restricted current inventory incl. multiple NICs/IPs and volume capacities |
| GET | /devices/{id}/metrics | scoped IT/security operator | Bounded host CPU/RAM/disk samples, time-range/cursor filters |
| POST | /devices/{id}/revoke | privileged admin | Disable identity and future uploads |
| GET | /devices/{id}/activity | scoped auditor | Time-range and kind-filtered activity |
| GET | /devices/{id}/audit-events | scoped auditor | Time-range and event filters |
| GET | /devices/{id}/collection-gaps | scoped IT operator (health-only), scoped auditor (approved detail) | Role-specific projections; never expose sensitive event fields to a health-only operator |
| GET | /admin/access-log | privileged auditor | Immutable viewing/action trace |

## V0.3 restricted recording APIs (design only)
The **Agent upload** plane has separate authenticated endpoints: `POST /recording-sessions`, `POST /recording-segments/init`, `PUT /recording-segments/{id}/content`, `POST /recording-segments/{id}/complete`, each requiring the enrolled device's credential, allowed recording policy and verified upload constraints.

The **reviewer plane** uses `GET /recordings`, `GET /recordings/{sessionId}`, `GET /recordings/{sessionId}/segments`, `POST /review-cases`, `POST /review-cases/{caseId}/approve` and `GET /review-cases/{caseId}/recordings/{sessionId}/stream`. Playback requires logged-in identity, device-group scope, approved case and a bounded authorized time interval on **every** Range request. Never expose a case-less `GET /recordings/{id}/play` or direct NAS link. A case identifier is not a bearer secret; an expired/revoked grant fails closed. See [Recording & Playback Center](../development/recording-playback-center.md).

## Identity and scope invariants
The canonical Agent ID is **server-created `devices.id` as PostgreSQL UUIDv7**. Public payloads call it `device_id`, and authenticated credentials must bind the same device ID; MAC, IP, hostname and serial are never device auth. **V0.1 already needs minimal admin role + device-group authorization** for inventory, monitoring queries and WSS subscriptions. V0.2 expands sensitive audit/search/export roles; never defer V0.1 isolation to V0.2. See [Device Identity](device-identity.md) and [RBAC](../security/authorization-matrix.md).

## Asset inventory contract
See [Device Inventory](device-inventory.md) for the typed snapshot body, sampling (static at startup/change/24h, dynamic around 60–120s), MAC/IP source labels, full-snapshot transaction and policy limitations. The server stamps `received_at` and trusted `server_observed_remote_ip`. Hardware identity is **not** derived from MAC, IP, hostname, disk or CPU. Service authenticates `device_id` by bound credential even for inventory uploads. The only canonical identifier is server-assigned `devices.id UUIDv7`.

## Request envelopes
Enrollment request fields for the D0-selected operator-mediated mTLS design: `schema_version`, `token`, `agent_version`, `os`, `capabilities`, `csr_pem`, `policy_notice_version`. The server must authenticate identity beyond LAN IP; token only bootstraps identity. Enrollment tokens are not reused as ongoing API keys. On a lost local database/identity, a reinstall enrolls as a **new device_id**, leaving old evidence under a revoked historical identity. Token consumption must be atomic.

Heartbeat fields: `device_id`, `sent_at`, `agent_version`, `status`, `capabilities`, `queue_count`, `queue_bytes`, `oldest_pending_at`, `last_successful_upload_at`, `dropped_count`, `integrity_degraded`, `collection_errors`. Server stamps `received_at` and derives online/stale/offline. See [health states](health-and-gap-semantics.md).

Event batch (**V0.1 operational gap fixture**, not a user-activity or application collector; payload contains only bounded transport health):
~~~json
{
  "schema_version": 1,
  "batch_id": "7ba33d0d-9340-47ad-b4c7-70a5080ad239",
  "device_id": "018f9fad-5c71-7db1-b89e-b71f8d620f44",
  "events": [
    {
      "event_id": "6782a074-e42c-4198-adfa-5f6ab57d7d43",
      "device_sequence": 101,
      "schema_version": 1,
      "source": "agent_transport",
      "event_type": "collection_gap",
      "policy_version": 1,
      "occurred_at": "2026-10-30T09:00:00Z",
      "payload": {"affected_source": "agent_transport", "reason": "quota_exceeded", "range_start": "2026-10-30T08:57:00Z", "range_end": "2026-10-30T09:00:00Z"}
    }
  ]
}
~~~

Response after DB commit:
~~~json
{"schema_version":1,"accepted_sequences":[101],"server_time":"2026-10-30T09:00:02Z","request_id":"a2fdba9e-fb11-42fd-ad05-3b7f19cbe0b2"}
~~~

## D-11/D-22 V0.1 approved design-level wire baseline (implementation not tested)

**Decision rule:** The maintainer's D0 technical approval authorizes this *version-1 design* as the implementation baseline; the JSON examples are illustrative rather than generated OpenAPI or compiled DTOs. Exact implementation schemas and negative fixtures must preserve these semantics, and any incompatible change requires explicit versioned review. The canonical transport split, authorization, event sequencing and inventory-CAS rules remain in [Event Delivery](event-delivery.md), [Inventory](device-inventory.md), [Enrollment](enrollment-bootstrap.md) and [RBAC](../security/authorization-matrix.md). Once accepted, generate actual OpenAPI with Springdoc and TS clients with Orval *after* code starts; fail on schema drift rather than hand-maintain parallel type definitions.

### V0.1 endpoint ownership and version rules (approved design)

- API major prefix `/api/v1`; JSON uses `snake_case`, `schema_version: 1` for versioned payloads, integer `policy_version`, UTC RFC 3339 timestamps with `Z`, integer byte counts, positive monotonic 64-bit `device_sequence`/`inventory_revision`, UUIDv7 **server** device IDs and persisted UUID **Agent** event/snapshot IDs.
- `console` host: administrator session REST, `/ws` WSS and restricted monitoring queries. `enroll` host: pairing request only, TLS server verification and a one-use secret; new device has no client certificate yet. `agent` host: **mTLS-only** enrolled-device routes, with a narrowly authorized pending-certificate **activation** endpoint. Hostnames are examples; D-07 signing/route controls must be approved before implementation.
- Required fields must not disappear; nullable fields are explicit `null` **with a capability/error reason** for unavailable data. An **unauthorized field is omitted entirely** from read projections (not `null` with a revealing reason). Unknown mandatory schema versions fail with `422 unsupported_schema_version`; additive, optional response properties may be added within `v1`. No automatic widening of collection rights.
- **V0.1 allowed canonical event pairs** for deployed Agent: `agent_transport / collection_gap` (minimal operational coverage; allowlisted keys `affected_source`, `reason`, `range_start`, `range_end`). Development/test profile may add `synthetic_test / protocol_fixture` using invented data; production configuration must reject this pair. No process titles, URLs, window activity, system audit details, recordings or other V0.2+ sources in V0.1.
- Batch cap: 100 events and 512 KiB; inventory cap: 128 KiB, 32 NICs, 16 IPs/NIC, 64 volumes, 256 characters per bounded string, subject to the [inventory limits](device-inventory.md). Reject over-limit requests before writes. Idempotent duplicate event-batches return the same acknowledged sequences **after** commit; a conflicting event ID/sequence rejects the *entire* batch.

### V0.1 one-use enrollment (selected manual certificate issuance pilot)

**PF-01 restart projection:** 9f0c2c69 corrected Agent #46802880994 and actual continuous GPUI/Web #46802881070 SUCCESS. [8ea37f6a](https://github.com/kunlong-luo/lanveriq/commit/8ea37f6a13f0f72c32eed5ac205db517c1100151) connects an explicit recovery-only GPUI session to the validated Rust offline status via fixed anonymous request and six bounded status replies (unknown results fail closed). The joint candidate reopens the original historical identity in a fresh native window; new core/native CI pending. No endpoint/wire field, no current remote state or execution authorization; ordinary input/transfer remain unimplemented and production OpenAPI/default routes unchanged.

**PF-01 native lifecycle acceptance:** 9922c4f6 actual Rust activation custody #46799594850 SUCCESS; cac8f4d6 #46800228380 SUCCESS with real Chromium and three explicit GPUI actions on one identity. [04272c4a](https://github.com/kunlong-luo/lanveriq/commit/04272c4a2c969f1606c99fbc45f08859b7e8f0e6) PG18 #46801242383 SUCCESS confirms cross-group token/CSR/leaf denial and stale expired/revoked review rejection without credential or successful registration audit. [d87d813b](https://github.com/kunlong-luo/lanveriq/commit/d87d813b97979c6430a582ffec3ee467453c3768) stages a single-window three-action real native candidate via distinct bounded inherited pipe replies, same HTTP/identity contract, fresh consent each step; latest CI pending. No new HTTP schema, private-key transfer, normal product input or production authorization.

**PF-01 latest acceptance:** 19aa1aec separate browser #46789938849 and native #46789938765 actual TLS workflows SUCCESS. [4ac07eb6](https://github.com/kunlong-luo/lanveriq/commit/4ac07eb6746e828ac952c1f58fb241983930f4a4) persists the historical pending response with the original CSR digest and verifies local key binding on explicit fresh-process reopen; no new wire fields or public API. [b796b63a](https://github.com/kunlong-luo/lanveriq/commit/b796b63a9e54b4a2accbc3277fcccad91fc36cb1) combines real browser issue/review/register and real GPUI consent in the same disposable identity lifecycle. Latest joint and custody CI pending; no ordinary product/release approval.

**PF-01 browser acceptance increment:** improved public leaf delivery [#46789181996](https://github.com/kunlong-luo/lanveriq/actions/runs/46789181996) SUCCESS. [19aa1aec](https://github.com/kunlong-luo/lanveriq/commit/19aa1aec8a4b163295930fb4ea5fb415c0e1d3a6) drives the existing issue/selection/review/register endpoints with actual temporary Next.js/Chromium form controls, same-session wrong-digest denial and same-Rust-identity mTLS activation. Browser-only and native-only joint CI remain pending; no added API or published OpenAPI, no ordinary route mount or production authorization.

**PF-01 native delivery fixture:** [32bfa5ae](https://github.com/kunlong-luo/lanveriq/commit/32bfa5aeed8c38fbe347f6cd9d8703284f788cc0) links explicit real GPUI consent/one-shot request to actual Rust pending receipt in isolated CI; the native process receives only bounded status, not token or key. [afb74780](https://github.com/kunlong-luo/lanveriq/commit/afb74780d5745d7ef48f69c30fc14172b5546f24) verifies the public leaf against the authenticated registration fingerprint, separately provisioned client CA, exact pending UUID and local key before exclusive private-directory write; then exact mTLS activation. No new public endpoint, online signer, secret delivery, production identity store or published OpenAPI is introduced. Joint native and improved delivery CI remain pending.

**PF-01 real TLS acceptance candidate:** [87f68899](https://github.com/kunlong-luo/lanveriq/commit/87f688994c447984ff7bd6608bdbf52144908d81) tests the existing staged schemas through a dedicated disposable loopback Caddy enrollment vhost with independent upstream pin, actual session token issue, Rust CSR request/202 receipt, scoped admin review/registration and same-device mTLS activation. Probe asserts DB states without inserting synthetic device/credential rows. First workflow #46787157936 CANCELLED; corrected 3f56f872 [#46787376681](https://github.com/kunlong-luo/lanveriq/actions/runs/46787376681) SUCCESS, actual HTTP/TLS core only; not a published OpenAPI or full Web/GPUI acceptance.

**PF-01 staged pairing implementation:** [a054b36e](https://github.com/kunlong-luo/lanveriq/commit/a054b36e8c8296863a21f0bebbcae4e5aab5d562) provides the exact POST below behind `lanveriq.enrollment.pairing-http-enabled=false` by default, a dedicated enrollment upstream TLS pin/host, approved configured notice version, 32 KiB fixed body and bounded single-node rate/concurrency. The request's platform/capabilities are syntax-checked only, not trusted or stored as inventory. Returns 202 with the five fields below, 400 malformed/stale configured notice, 403 untrusted ingress or unavailable token/transaction conflict, 413 size, 429 limit; no-store and no secret echo. [0f51a0e7](https://github.com/kunlong-luo/lanveriq/commit/0f51a0e73339c6bffc63938a622e210517cb03b8) consumes only strict pending v7 receipts on a single explicit disposable loopback request, no retry/redirect/system trust. Server MVC and PG18 passed; Rust first formatting gate failed and [d0e1a682](https://github.com/kunlong-luo/lanveriq/commit/d0e1a68228f6081d9055165c24cbcbb52248cb4d) is pending verification. Full TLS routing, GPUI, receipt custody, published OpenAPI and combined L2 are not yet accepted.

`POST /api/v1/devices/enroll` request (to enrollment host; no Agent mTLS certificate yet):
~~~json
{
  "schema_version": 1,
  "token": "REDACTED_ONE_USE_TOKEN",
  "agent_version": "0.1.0",
  "os": {"family": "linux", "arch": "x86_64"},
  "capabilities": {"hardware_inventory": "supported", "desktop_session": "unavailable"},
  "csr_pem": "PEM_CSR_PLACEHOLDER_NOT_A_REAL_KEY",
  "policy_notice_version": 1
}
~~~
Proposed `202 Accepted` after the token is **atomically consumed** and the server creates a UUIDv7 `device_id` in `pending_certificate` state:
~~~json
{
  "schema_version": 1,
  "device_id": "018f9fad-5c71-7db1-b89e-b71f8d620f44",
  "enrollment_state": "pending_certificate",
  "server_time": "2026-10-30T09:00:02Z",
  "request_id": "a2fdba9e-fb11-42fd-ad05-3b7f19cbe0b2"
}
~~~
The CSR signing and trusted out-of-band leaf delivery follow [D-07](enrollment-bootstrap.md); no private key is returned or sent. `device_public_key` is derivable from a validated CSR and must not be separately accepted as a contradictory identity. First valid enrolled mTLS **activation request** activates the credential; pending Agent credentials cannot use heartbeats/events/inventory. Reusing the pairing token fails; recovery is an administrator-audited new attempt. Neither this response nor a device ID is proof of an active authenticated device.

### V0.1 security-admin CSR review and certificate registration (console only)

**PF-01 selection increment (staged, not published):** [0b11dd6d](https://github.com/kunlong-luo/lanveriq/commit/0b11dd6d6991e8ec3715fb2126ff71b84adc5695) adds GET /api/v1/enrollments/selection under the existing three console enrollment gates, returning groups [{id,name}], pending [{deviceId,groupId,groupName}], groupsTruncated/pendingTruncated booleans. Current owner group grants are checked by PostgreSQL; expired and already registered pending entries are excluded, each list capped at 100. [91836ad4](https://github.com/kunlong-luo/lanveriq/commit/91836ad4e05ddbf92317aaec23769b7fb91ec277) adds revoked-device exclusion and repairs the expiry test setup. [41ebe76f](https://github.com/kunlong-luo/lanveriq/commit/41ebe76fd4b025098395d3652a5097666ef03293) uses these projections and the existing issue/review/register endpoints in the isolated Web candidate. Full generated OpenAPI, notice/expiry metadata, pagination beyond cap and actual browser TLS are not accepted yet.

**2026-12-02 staged implementation (not a published contract):** [03175b32](https://github.com/kunlong-luo/lanveriq/commit/03175b32e70f575bd731df0c751c282103611c61) adds console-only `POST /api/v1/enrollments` with `group_id` and a server-configured notice version, returning 201 with `token_id`, `token`, `policy_notice_version`, `expires_in_seconds` (300); the CSR GET currently returns deviceId/groupId/publicPem/csrSha256/spkiSha256; registration POST accepts `csr_sha256` and `certificate_chain_pem`, returns the pending certificate receipt, not activation. All responses no-store; authorization denial is non-enumerating 404, invalid request 400 at this stage. Three explicit default-deny switches, HTTPS/Origin/CSRF, current DB scope, size and rate limits are required. Notice/expiry read metadata, canonical error mapping and generated OpenAPI verification remain incomplete. MVC first run failed, subsequent test-wiring fix passed Server unit/MVC; PG18 transaction workflow passed. Full browser TLS and end-to-end enrollment remain unaccepted. No change to the independent enrollment/Agent host contract or production permission.

These endpoints complete the **operator-mediated offline signing** loop; otherwise `pending_certificate` devices would have no auditable path to an active credential:

1. `GET /api/v1/devices/{id}/enrollment-csr`: only a separately authorized, group-scoped security administrator over the console's authenticated session and read audit. Returns a **pending** certificate-signing request and immutable server-derived `device_id`, group, CSR digest, policy/notice binding and pending expiry. CSR is public key material, **not** a private key; it still contains untrusted subject/extension requests that the operator must not adopt blindly.
2. Operator validates the device/group and CSR digest with the requestor, signs **offline** using the reviewed client-only CA and a maintained `step certificate sign --template ...` workflow. The issuer-controlled template **overrides** untrusted CSR subject/SAN requests with a server-authorized device identity, enforces **CA=false, digitalSignature, clientAuth EKU only**, suitable algorithm, bounded lifetime and unique issuer serial. Never use the `step` default leaf profile unchanged because it can include both serverAuth and clientAuth; no private CA signing key is deployed to Spring or its web service. Verify the output using maintained certificate tooling before registration.
3. `POST /api/v1/devices/{id}/client-certificates` (console-admin session **plus CSRF**, restricted role/group, audit) accepts **only the public PEM leaf and issuer chain**, and a reference to the pending CSR. Spring verifies issuer chain against the dedicated approved client CA, validity window, EKU/basic constraints, registered CSR **SPKI/public-key match**, authoritative device-ID identity (not CSR-supplied), unique credential fingerprint/serial, pending enrollment and absence of conflicting registrations. Perform the pending-credential registration in one PostgreSQL transaction; do **not** mark the device `active`.
4. The operator transfers the signed **public leaf/chain only** to the authorized endpoint through a separately verified channel and checks its fingerprint. No unauthenticated certificate-pickup URL or secret-bearing query string is implied. The Agent holds the corresponding private key locally and calls the separate mTLS `/activate` route.

**Suggested bounded response semantics:** 200 CSR fetch; 201 certificate registration; 409 conflict for consumed/mismatched pending identity or duplicate registered fingerprint; 410 pending enrollment expired; 422 invalid CSR/issuer/leaf/profile; 403 admin without assigned group/permission. Wrong-group calls use the API's non-enumerating 404 policy. **Missing private key, invalid CA, revoked leaf or inappropriate EKU cannot be repaired by ignoring TLS validation.**

**D0 technical baseline accepted:** the endpoint roles, CSR/leaf registration and security predicates above are selected. Generate and verify their exact OpenAPI DTOs during implementation; do not portray this text as compiled, tested, deployed or independently security-audited.

### V0.1 first proof and activation endpoint (Agent mTLS host only)

`POST /api/v1/devices/{id}/activate` is the **sole pending → active transition**. It requires a Caddy-verified client certificate, a **registered pending credential fingerprint**, an unexpired `pending_certificate` enrollment, exact path/body `device_id`, a non-revoked credential and an atomic PostgreSQL transition. It **does not** accept a pairing token or caller-supplied fingerprint. A different device/certificate, expired pending state or unknown CSR/leaf must fail. Retry with the **same already-active bound certificate** is idempotent (does not create or reassign device ID).

~~~json
{
  "schema_version": 1,
  "device_id": "018f9fad-5c71-7db1-b89e-b71f8d620f44",
  "agent_version": "0.1.0"
}
~~~

Proposed successful response:
~~~json
{
  "schema_version": 1,
  "device_id": "018f9fad-5c71-7db1-b89e-b71f8d620f44",
  "enrollment_state": "active",
  "server_time": "2026-10-30T09:00:30Z",
  "request_id": "a2fdba9e-fb11-42fd-ad05-3b7f19cbe0b2"
}
~~~

**All heartbeat/event/inventory routes reject a pending certificate until activation has committed.** The single signed-leaf registration route is console-admin-only (no CA private key exposed); pending-CSR fetch is likewise restricted and audited. Use exact certificate identity and database state on each subsequent request; a merely trusted client CA is not enough.

### V0.1 Agent heartbeat (approved design)

`POST /api/v1/devices/{id}/heartbeats` **only** on the enrolled-Agent mTLS host:
~~~json
{
  "schema_version": 1,
  "device_id": "018f9fad-5c71-7db1-b89e-b71f8d620f44",
  "sent_at": "2026-10-30T09:01:00Z",
  "agent_version": "0.1.0",
  "policy_version": 1,
  "status": "running",
  "capabilities": {"hardware_inventory": "supported", "app_activity": "not_collected"},
  "queue_count": 1,
  "queue_bytes": 320,
  "oldest_pending_at": "2026-10-30T08:57:00Z",
  "last_successful_upload_at": null,
  "dropped_count": 0,
  "integrity_degraded": false,
  "collection_errors": []
}
~~~
Server stamps `received_at` (never trusts `sent_at` for online/stale/offline) and returns `{"server_time":"2026-10-30T09:01:01Z","request_id":"..."}`. Lightweight metrics may appear as a **separately typed optional sampled block**, not a full network inventory on every heartbeat. `status: running` means Agent process state, **not** evidence of source coverage or online determination.

### V0.1 inventory upload response and scope-filtered read

Use the full [inventory request example](device-inventory.md) unchanged as the candidate `POST /devices/{id}/inventory` body. Response after transactional compare-and-set:
~~~json
{
  "schema_version": 1,
  "snapshot_id": "014d9348-d2b1-44d7-a234-8e7be9838fe9",
  "inventory_revision": 17,
  "result": "accepted",
  "current_revision": 17,
  "server_time": "2026-10-30T09:01:02Z",
  "request_id": "a2fdba9e-fb11-42fd-ad05-3b7f19cbe0b2"
}
~~~
`result` is `accepted | duplicate | stale_ignored`. `accepted` and `duplicate` require identical revision/snapshot/digest. Older revisions return `stale_ignored` and report the server's larger `current_revision`; do not roll back child NIC/IP/volume tables or clear a newer local pending snapshot. Same revision with different snapshot contents is `409 inventory_conflict` and must be investigated.

`GET /api/v1/monitoring/overview` for assigned device groups returns only scoped counts, `as_of` and status classifications; no IP, MAC, hostname or out-of-scope counts. `GET /devices/{id}/inventory` for an authorized **health-only** role includes bounded non-sensitive OS/CPU/RAM/capability/freshness summaries, **omitting** interfaces, addresses, MAC, server-observed IP and asset tag. The complete permitted network details require group scope **plus** `internal_operational` permission, and read/export audit. Unknown information is not zero; for a permitted nullable field return `null` plus a reason `unsupported | permission_denied | not_collected | transient_error`. Frontend must not infer permission from a button or WSS subscription.

### V0.1 stable error envelope (approved design)

~~~json
{
  "code": "sequence_conflict",
  "message": "The submitted sequence conflicts with a stored event.",
  "request_id": "a2fdba9e-fb11-42fd-ad05-3b7f19cbe0b2"
}
~~~
HTTP and stable `code` pairs selected for V0.1: `400 invalid_json`, `401 unauthenticated`, `403 forbidden | revoked_device`, `404 not_found` (consistent non-disclosing scope handling), `409 sequence_conflict | inventory_conflict | enrollment_conflict`, `410 pending_enrollment_expired` (authenticated/admin-scoped pending enrollment only), `413 request_too_large`, `422 invalid_schema | unsupported_schema_version | invalid_client_certificate`, `429 rate_limited`, `503 temporarily_unavailable`. A `429` or retryable `503` may include numeric `retry_after_seconds` and corresponding `Retry-After`; clamp and use exponential backoff with jitter. Never echo authentication tokens, raw sensitive payloads or hidden device existence. No non-2xx is an event ACK. `401/403` pauses Agent upload until identity is repaired; `409` quarantines conflict; `422` requires schema/policy remediation, never rapid retry.

### Approved-baseline implementation and compatibility checklist

1. D-07 design selects the approved three-host ingress and operator-mediated signing/registration; implementing and testing Caddy fingerprint binding, custody and renewal are required **after** the D0 gate, before any live pilot.
2. Treat the documented field shape, required/optional/null distinctions, `schema_version`, event source/event_type enums, inventory `result`, error codes, size caps and role-specific projections as the V0.1 **design baseline**. Implementation must produce contract fixtures for wrong-device credentials, duplicate changed digest, stale inventory, unsupported schema and health-only IP/MAC denial, then generate real OpenAPI before Orval.
3. The dated reviewed Git snapshot and maintainer authorization belong to the [D0 gate](../governance/documentation-gate.md). This is **design approval**, not live/OpenAPI-tested API behavior.

## All-or-nothing transaction (v0.1)
A batch is limited to **100 events and 512 KiB**, with no partial acknowledgments. Server validates device identity, schema version, policy/source allowlist and all events before it commits. A fully valid batch inserts or recognizes identical duplicates in **one PostgreSQL transaction**. A failed batch commits nothing. Only confirmed `accepted_sequences` may be marked acknowledged; never delete everything below a single high-watermark. Same `device_id + device_sequence` with different event content (or same `event_id` mapped to a different sequence) is `409 sequence_conflict` and requires a halted/quarantined batch, not overwrite. See [Event Delivery](event-delivery.md).

## Error and retry
- 400 invalid syntax; 401 no identity; 403 revoked/out-of-scope; 409 identity or sequence payload conflict; 413 oversized; 422 field/schema validation; 429 backoff; 5xx retry. Network timeout, 429 and 5xx retain the local batch and use bounded retry, not repeated immediate retries.
- Stable `code`, `message`, `request_id`, optional `retry_after_seconds`. Freeze these error semantics and role-scoped response projections in OpenAPI **before** Orval generation; no non-2xx response counts as an ACK. Never echo credentials or sensitive payload.
- A duplicate sequence with identical immutable canonical event content is idempotent; a conflict in sequence or event ID with different content is an audit-worthy **conflict**, not an overwrite. Canonical event fields are `event_id`, `device_sequence`, `schema_version`, `source`, `event_type`, `occurred_at`, `payload`, `policy_version`. The database adds server-received `received_at`.
- Limit pagination and time range. Validate `device_id` against credential, not the body alone. Query ordering uses stable `received_at, event_id` cursor keys; source timestamps are untrusted and should not silently reorder evidence. Admin device/time/data-category scopes are enforced before database rows are returned; see [permission matrix](../security/authorization-matrix.md).

## Authentication
Initial certificate trust and device pairing are specified in [LAN bootstrap](enrollment-bootstrap.md). 

Admin: secure session with MFA support and role/device-group scopes; Agent: revocable unique credential bound to device. **mTLS is the D0-selected Agent authentication design, not a tested deployment**: CA/certificate issuance, enrollment, proxy identity binding, rotation and revocation remain unresolved in [D-07](../governance/open-decisions.md). Browser and pre-enrollment requests must not inherit mandatory post-enrollment Agent certificate checks. No insecure plaintext HTTP exception on a trusted LAN.


**PF-06 ordinary management candidate (2026-12-07, default OFF):** `POST /api/v1/devices/{id}/revoke` requires the separate revocation flags and exact confirmation; internal transaction rechecks the session epoch after the device lock. `GET /api/v1/admin/groups`, `GET /api/v1/admin/groups/{group}/members` and `GET /api/v1/admin/groups/{group}/audit` use the separate admin-management HTTP flag, existing console/directory gates and live owner role/group/session. UUID keyset limit 1–100; group/member IDs ascending, audit IDs descending; no hidden-group counts. Audit requires exactly one `X-Lanveriq-Audit-Read: management` and a committed metadata-only read audit (REQUIRES_NEW, before data returns). `POST /api/v1/admin/groups/{group}/members/{target}/roles/{role}/{operation}` accepts only existing same-group non-owner target roles it_operator/security_auditor, grant/revoke, exact `X-Lanveriq-Confirm-Role: group/target/role/operation`, no request body/query, HTTPS and CSRF; no owner grants, self-change, last-role removal, cross-group onboarding, data-category grant, or protected PF-01 group changes. No Caddy deployment, generated contract or live browser claim; evidence and outstanding product scope in ACTIVE PLAN. All production gates remain OFF.


**PF-06 group rename candidate (default OFF):** `POST /api/v1/admin/groups/{group}/rename` uses the existing management gate, HTTPS/session/Origin/CSRF, exactly one `X-Lanveriq-Confirm-Group: UUID` and `X-Lanveriq-Expected-Name-Sha256` (lowercase SHA-256 of current UTF-8 group name), bounded 1–480 byte UTF-8 `text/plain` body containing the new 1–120 codepoint name, no query or chunked transfer. Existing name mismatch, wrong scope and unique conflict deny without returning other group details; identical current name is a no-op. Lock user then group, recheck current owner/epoch, exclude protected lineage and reserved local acceptance group, atomically append `admin.group.rename`. 204 on success/no-op, 400 malformed, 403 denied. No UUID/assignment/credential change, no new group or global grants. Candidate CI pending; no generated contract or TLS deployment claim.


**PF-06 session revocation HTTP candidate (default OFF):** `POST /api/v1/admin/groups/{group}/members/{target}/revoke-sessions` requires the existing management gates, HTTPS/current session/Origin/CSRF and exactly one `X-Lanveriq-Confirm-Sessions: group/target` header, no body/query. Current same-group owner, target with no other group membership, issuer epoch rechecked after stable UUID user locks and in UPDATE; independent development lineage excluded, V35 audit guard retained. Atomic session_version increment and audit; 204 without epoch, 400 malformed, 403 denied, 429 rate limited. Explicit non-idempotent operation: never automatically retry. Single-node token buckets (global 60/min, actor 12/min); not a distributed limiter. Source candidate CI pending; no production route or generated contract claim.

**PF-06 isolated Web management candidate:** The existing owner device workspace mounts the management panel only under an additional default-OFF UI gate with the ordinary development edge proof. Bounded 50-item strict projections, fresh same-origin session before/after, fresh CSRF for each explicit confirmed write, no automatic retry or persistent data. Existing public preview, ordinary read-only owner launcher and independent PF-01 mode remain unchanged. Caddy routing, generated contract and actual new management browser acceptance remain open; this is source integration, not authorization to enable actual operations.

**PF-06 contract candidate:** the existing isolated Springdoc contract test now includes the seven gated management routes (three reads/four writes). Concrete group/member/audit page schemas preserve the established JSON projection; Python checks the exact paths, cookie, required confirmation/CSRF headers, empty write responses, bounded plain-text rename and absence of extra fields. Orval type checks use generated model names; runtime transport retains its stricter validation. Native isolated browser L2 for the prior implementation passed at e2e29c1c, Owner HTTPS #48011714435; actual generation and cross-app contract CI for this candidate remain pending. No runtime OpenAPI exposure or actual permission change.

**PF-06 generated contract validation:** 0494e926 Springdoc emitted 11 GET / 8 POST paths and passed Python verification, but Orval 8.44.0 rejected missing parameter schema/content in management header declarations (workflow #48012591296, job147293883332). Candidate explicitly supplies string schemas and extends the existing gate to require them; runtime permission and confirmation checks unchanged. Orval generation/typecheck still pending.

**PF-06 contract evidence:** beb9eba6 [#48014918574](https://github.com/kunlong-luo/lanveriq/actions/runs/48014918574) actual Springdoc, Python and Orval generation/typecheck PASS (11 GET/8 POST). New candidate `POST /api/v1/admin/groups/{group}/members/{target}/remove` requires exactly one `X-Lanveriq-Confirm-Member-Removal: group/target`, same-origin session/CSRF, HTTPS and no body/query. Current same-group owner, existing non-self member with only managed roles, no active independent data grant, protected lineage excluded. Atomic exact group role removal plus `admin.member.remove` audit, no account deletion or global epoch change; 204, 400, 401, 403; already removed denies. Default OFF, new candidate generation and browser acceptance pending.

PF-06 b9dd1583 actual offboarding and generated contract PASS: Owner HTTPS #48017360172, PG18 #48017360192, Springdoc/Orval #48017360096 (11 GET/9 POST). Existing no-store scoped transport and default-off boundary unchanged. No create/join/move endpoint authorized.

**PF-06 limited development DONE (2026-12-08, approved option B):** b9dd1583 verified management/offboarding L2 and 11 GET/9 POST generated contract; final functional 2023f0ef 8/8, Batch A 3/3. Earlier candidate/pending statements superseded within this scope. New group/Owner creation, new membership and cross-group device transfer/history authority remain unimplemented and unapproved; no such routes. Default-off gates unchanged. See ACTIVE PLAN for exact exit/evidence.

### EQ-04 A2 成员邀请候选契约（隔离、默认 OFF）

`/api/v1/admin/member-admissions/{self,request,inspect,approve,accept,revoke}` 六个精确 POST 仅在普通管理链、非 prod、独立服务和 HTTP 开关同时开启时存在。Origin、X-CSRF-TOKEN、X-Lanveriq-Confirm-Member-Admission（动作名）必需；无 URL 查询，self 无请求体，仅返回当前账号 `{id}`；其余严格有界 JSON，request `{group,target,role}` 返回精确 binding，inspect `{id}` 返回 `{binding,approver,state}`，approve/revoke 提交 binding，accept 提交 `{binding,approver}`，后者三项 204。400/401/403/429 无响应体候选，不自动重试。角色仅 it_operator/security_auditor；服务器逐次复核，精确 receipt ID 不是授权票据。Springdoc 隔离测试生成，现有 Python gate/Orval build-only bridge 检查，不开启真实文档服务。Web 复用同源显式操作，实际三方浏览器验收仍待完成；无 A1/A3 新授权入口、默认 Flyway target34 不变。

EQ-04 A2 后建账号和业务拒绝候选：目标本人读取、消费、撤回须满足账号创建时间不晚于邀请创建时间；不会在请求或审批阶段查询任意目标账号。Controller业务403另行最小审计（仅当前有效actor与固定动作、无目标或组标识），拒绝响应仍空且no-store；故障不转为成功。过滤器拒绝及完整浏览器/初始epoch证据未完成。
