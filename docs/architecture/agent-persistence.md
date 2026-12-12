# Rust Agent: SQLite outbox, persistence and crash recovery

**2026-11-08 当前状态校正：** `apps/agent/src/store.rs` 与 `transport.rs` 已包含 durable upload batch、inventory 完整性/严格 ACK 分类和 Batch A 心跳 typed ACK 的部分实现与单元测试。下文“upload batches / ACK / inventory / integrity diagnostics 尚未实现”的 AGT-02 记录属于**历史阶段快照**，不得作为当前源码清单。**真正缺口**是 Agent 服务的密钥/审批注册、持续调度/网络桥接、跨端真实 TLS/PG18 联调和设备 OS 试点。详见 [Batch A](../development/batch-a-first-heartbeat-implementation.md) 与 [设备协议栈](device-communication-stack.md)。


**Status:** D0 design with partial AGT-02 SQLx synthetic persistence source; production and real OS evidence remain open. **Selected:** **SQLx 0.9 SQLite** + patched bundled SQLite WAL + one serialized write connection; supersedes the rusqlite blocking-worker proposal under [ADR-0007](adrs/0007-mature-ecosystem-first.md). Inspired by Pagevela's single ordered persistence coordinator, but backend is SQLite, not browser IndexedDB. Canonical acknowledgment semantics are specified in [Event Delivery](event-delivery.md).

**2026-12-11 PF-08 candidate (57f0cbdb, not final acceptance):** V11 extends the same `outbox_events` table with exactly one additional fixed event pair `agent_transport/collection_gap`; retains existing legacy rows, cursors and prepared batch fingerprint. `event_delivery_mode` defaults to 0, switches explicitly and irreversibly only for pristine event history with an existing acknowledged, non-halted Plan A development heartbeat pin; no automatic rebind/rotation. Operational append/preparation/ACK verify the saved UUID, epoch, leaf and CA continuity in the transaction; legacy synthetic methods cannot append/prepare/ack operational events, and source relabeling is denied. New batch fingerprints bind identity, CA, policy and timestamp; an exact authenticated ACK is required before CAS deletion, invalid/oversized ACK and conflict/identity refusal persist halt. Explicit network failure retains the same prepared batch; automatic retry and installed service remain disconnected. No actual OS collector, cursor or loss count invented; operational quota rejection returns error. The new Linux fixed-loopback sender is library-only, current server epoch comparison and real joint event-batch proof remain pending. Original 7ffd4cd8 fmt FAIL, corrected 57f0cbdb offline V10 upgrade regression step PASS (#48911721668), core Rust/actual L2 pending. Do not execute V11 on the maintainer's existing database without separate backup/authorization; no owner migration occurred. See [current FR evidence](../product/functional-closure.md) and [ACTIVE PLAN](../planning/linux-v01-reuse-first-delivery-path-2026-11-24.md).

## AGT-03 durable in-flight batch state (synthetic-only)

The second SQLx migration adds a single-outstanding `upload_batches` row to persist `batch_id` and the immutable selected event fingerprint. An ambiguous network response or additional queued events cannot regenerate a different batch identity; after a verified complete ACK the stored batch is cleared transactionally with acknowledged rows. [Transport and manual acceptance](../testing/agent-transport-manual.md). No live upload client or agent service scheduler is running.

## AGT-02 current code boundary

[Standalone Agent SQLite implementation](../../apps/agent/src/store.rs) now has SQLx embedded migrations for `agent_state`, `outbox_events`, `collector_cursors`, `collection_gaps` and `inventory_pending`. Only `synthetic_test/protocol_fixture` may enter the current outbox; the executable still does not load or write this DB. The current SHA-256 content digest is of compact deterministic serde_json payload bytes; exact cross-language wire-envelope canonicalization must be frozen before AGT-03/SRV-03. Real collectors, server ACK validation, upload batches, retry state, inventory collectors, live checkpoint scheduler, integrity diagnostics and SQLite backup/repair are NOT implemented. A single SQLx pool connection plus transactional changes is tested with real local SQLite files, not just mocks. [AGT-02 manual tests](../testing/agent-sqlite-manual.md) remain open on actual endpoint OS and power-failure conditions.

## Proposed local tables
- `agent_state`: schema_version, device_id, enrollment_status, policy_version, next_sequence (audit), **next_inventory_revision** (independent and durably monotonic). Do not use a global last_ack_sequence to delete outstanding lower-numbered rows.
- `outbox_events`: event_id UUID UNIQUE, device_sequence INTEGER UNIQUE NOT NULL, **schema_version**, source, event_type, policy_version, occurred_at_utc, payload_json (allowlisted), **immutable canonical content_digest**, created_at_utc, acked_at_utc NULL, bytes. Persist every event-fingerprint field atomically; retries cannot regenerate it.
- `collector_cursors`: source PRIMARY KEY, cursor_blob, updated_at, last_event_sequence.
- `upload_batches`: id UUID, first_sequence, last_sequence, attempts, next_attempt_at, last_error_code.
- `collection_gaps`: id UUID, source, from_at, to_at, reason, reported_at.
- `inventory_pending`: one bounded latest complete snapshot with stable snapshot_id, **inventory_revision**, validated content digest, body, retry state; replace only older pending versions and never use audit-event sequence.
- `recording_manifests` (v0.3): session_id, segment_id, local_path, sha256, size, state, last_attempt_at. Paths must be confined to the configured media directory.
- Database migrations: SQLx-managed `_sqlx_migrations` metadata; no bespoke migration runner.

Never store plaintext enrollment token, device private key, password, keyboard data, clipboard data or the actual video as SQLite BLOBs. **V0.1 has no real application/process/audit collectors**: scoped inventory and heartbeat are operational, `agent_transport/collection_gap` is the only proposed production **operational gap event** when a gap can be safely persisted, and `synthetic_test/protocol_fixture` is only permitted in a controlled test profile. Real app/audit collectors require V0.2 policy review. A persistent `device_id`/private-key pair must survive an ordinary Agent restart; lost identity requires re-enrollment.

## Write and upload path
1. Adapter observes a scoped event and validates/redacts fields.
2. SQLx single-connection write pool executes an explicit **async transaction** inserting the event, incrementing sequence and advancing source cursor, then commits; never hold DB transactions across network I/O.
3. Async uploader loads up to 100 events or 512 KiB (provisional caps), sends request with device identity; persisted event ID, device_sequence, schema_version and payload/digest make retry idempotent. Persist the prepared `batch_id` for byte-identical retries where used; server dedup is **per event**, not based solely on batch ID.
4. Server validates the **whole batch**, inserts or deduplicates it atomically in PostgreSQL and returns **all** accepted sequences after commit; any invalid/conflicting item rejects the whole batch.
5. Local writer marks **only explicitly acknowledged sequences** and prunes the acknowledged rows. Ambiguous timeout → retry, do not drop. A `409 sequence_conflict` is quarantined and surfaced as degraded.
6. If outbox is full, reserve bounded emergency gap capacity and report the **affected loss interval**. If disk is fully unwriteable, heartbeat exposes integrity_degraded so server can infer a coarse gap. Never fabricate event completeness.

## Inventory offline reliability
A hardware/network inventory change persists a newer `inventory_pending` snapshot and advances `next_inventory_revision` through the SQLx single-connection transaction boundary **atomically**. Agent sends the latest snapshot over its separate HTTPS inventory endpoint. Same ID/revision/content retries are idempotent; a late older revision must not overwrite current server state. A server ack for old revision N **cannot clear** an unacknowledged newer revision N+1. Inventory is **latest-state diagnostics**, unlike the immutable audit event stream. See [Device Inventory](device-inventory.md).

## SQLite configuration proposal
`journal_mode=WAL`; `foreign_keys=ON`; `busy_timeout=5000`; `synchronous=FULL` for durable outbox pending benchmarking. Use bounded transactions, one writer, scheduled checkpoints and `PRAGMA integrity_check` in diagnostics. Use SQLx migrations and `SqlitePoolOptions::max_connections(1)` to avoid a bespoke blocking worker. Bundle SQLite including the WAL-reset fix (>=3.51.3 or officially fixed backport); **SQLite 3.54.1 is latest stable as of 2026-10-30**, but verify the actual `sqlite_version()` linked in each built Agent rather than inferring it from SQLx.

## Identity lifecycle
A clean reinstall with lost local database/device key requires fresh enrollment and a **new device_id**. Do not reset the sequence counter for an existing device_id. Old server evidence remains linked to the revoked historical record; any replacement mapping is approved and audited. See [Event Delivery](event-delivery.md).

## OS storage
- Windows: service-identity-restricted directory under `%ProgramData%/Lanveriq/`; use appropriate ACLs and optional BitLocker.
- Linux: `/var/lib/lanveriq/` owned by dedicated service account (0700). Disk encryption via host policy/LUKS as applicable.
- WAL is stored on a **local disk** only. Avoid SMB/NFS and any multi-host direct database access.
- No secrets in logs. Credentials held in protected OS key storage with supportable rotation.

## Failure scenarios
| Event | Required behavior |
|---|---|
| Restart before transaction commit | event may not have been accepted; report source cursor/gap if unrepeatable |
| Restart after local commit | replay queued event |
| Network timeout after server commit | retry; PG UNIQUE guarantees one logical event |
| Disk nearly full | warn; enforce quota; explicit gap |
| Corrupt SQLite | isolate/quarantine, stop claiming healthy, require controlled repair |
| Clock jump | keep monotonic sequence; flag drift |
| Schema upgrade | transactional migration and backup; no silent data loss |
| Host administrator tampering | cannot guarantee tamper-proof collection; server flags stale/gaps |

## SQLite WAL operational caveat
SQLite WAL supports one writer; a long-lived reader may stall checkpoints, so queries must be short and WAL size observed. Use the [SQLite WAL official guide](https://sqlite.org/wal.html) and test the actual bundled patch version. Do not place SQLite on SMB/NFS or copy an active DB file as a backup without SQLite-aware snapshot handling.

## Required unit tests
Event+cursor atomicity; retry after ambiguous ack; dedup key; sequential cursor; full-queue reporting; restart/replay; WAL checkpoint behavior; migration error; credential redaction. Actual power-loss and disk-pressure validation stay manual until broader integration testing is authorized.
