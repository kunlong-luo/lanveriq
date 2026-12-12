# Event delivery contract — v0.1

**Status:** approved design with partial AGT-02 synthetic SQLx outbox and AGT-03 staged mTLS/ACK adapter; SRV-03 internal ingestion source exists; real device activation, Caddy and live end-to-end validation NOT implemented. This document is the canonical design for endpoint sequence numbers, acknowledgments, replay and event/collector gaps. See [API](api-contract.md), [data model](data-model.md) and [Agent persistence](agent-persistence.md).

**2026-12-11 PF-08 scope:** PG18 event ingestion transaction/negative cases and Rust synthetic outbox/strict ACK tests passed separately (38e8b767 Batch A #48791270307; 5497a3a0 Agent #48555253910). The inventory/heartbeat joint TLS chain is not an event-batch ACK chain. [d3e21d8c](https://github.com/kunlong-luo/lanveriq/commit/d3e21d8c2486778b63ed62015f0ab9e62d85f88e) adds a candidate stateless exact POST controller and chain, active only in mtls and not prod with both independent flags explicitly true. It verifies the peer before bounded raw 512KiB body parsing, rejects malformed UTF-8, duplicate/unknown fields and trailing JSON, and delegates to the existing transactional ingestion service without enabling the synthetic fixture policy. Candidate L1 #48909789514 pending; the opt-in flag is not yet explicitly registered in application.yml and no real joint event-batch route acceptance has run. Agent SQLite source whitelist, persisted device binding and ordinary sender are still incomplete; do not relabel existing synthetic rows. The older status below is historical; see [FR-06 evidence and gaps](../product/functional-closure.md). No real event collection, automatic recovery, production route or new trust is authorized.

## SRV-03 internal source boundary

[Spring JPA ingestion](../../apps/server/src/main/java/com/lanveriq/server/events/DeviceEventIngestionService.java) now validates the whole operational batch and rechecks active device/credential fingerprint under a PostgreSQL device lock, inserts canonical events via JSONB dedup and checks both identifiers plus immutable content digest before returning a full post-commit ACK. [Flyway V6](../../apps/server/src/main/resources/db/migration/V6__endpoint_events_atomic_ingestion.sql) provides the two unique identifiers and immutable-row trigger. **No actual REST endpoint, mTLS adapter, PostgreSQL 18 integration or live replay has been observed.** [Manual acceptance](../testing/server-event-ingestion-manual.md).

## Partial AGT-03 implementation boundary

The Rust module `apps/agent/src/transport.rs` builds a canonical **synthetic_test/protocol_fixture only** event envelope and strict full-batch ACK classifier; SQLx `upload_batches` persists one stable in-flight batch identity. HTTP timeouts or malformed/non-200 responses do not remove local records. This source is not wired into the Agent executable; there is no live identity/certificate custody, retry scheduler or PostgreSQL whole-batch ingestion yet. [Unexecuted TLS/ACK acceptance](../testing/agent-transport-manual.md).

## PF-04 limited-development DONE (2026-12-07)

The existing SQLite synthetic outbox limits are 2,048 events, 16 MiB queued payload and 256 gap rows (not physical database size). The verified 23038c2c checkpoint preserves immutable ambiguous batches, separates duplicate identities from quota rejection, and retains unrelated in-flight batches on sparse low-level ACK. Wire ACK remains all-or-none. The f94d1e5d/dd430017 source adds a single-statement queue snapshot, shared prospective byte/count admission, first/last recorded rejection timestamps, a saturated-record marker, and actual disposable SQLite pressure in the existing reviewed TLS heartbeat acceptance. At 256 records the count is a lower bound of rejected attempts, not a count of lost events; an unchanged cursor may permit an explicit retry. Neither ACK nor restart erases recorded uncertainty. The server's scoped latest-heartbeat gap-risk projection and Web display are implemented; dd430017 passed all six affected workflows including the real isolated SQLite pressure-to-TLS heartbeat and restart proof. Candidate 71cc96df/90553586 adds owner-bound GPUI preflight observation over a bounded fixed frame, and rechecks the exact prepared batch UUID, cutoff, existing fingerprint and full sent members inside the ACK deletion transaction; stale or changed batches fail closed. The low-level sparse ACK API is not the network ACK path. The legacy persisted fingerprint remains compatible. GPUI shows preflight local synthetic queue evidence only; this does not authorize a non-idle heartbeat or automatic retry. Final 1a16f8ee [Batch A #47789444195](https://github.com/kunlong-luo/lanveriq/actions/runs/47789444195) three jobs SUCCESS and [GPUI #47789444079](https://github.com/kunlong-luo/lanveriq/actions/runs/47789444079) four jobs SUCCESS: exact same owner-bound synthetic SQLite pressure report/receipt, native GPUI observation/refusal with no ACK or state change, scoped Web JSON and actual risk DOM, WAL and same-admin cross-runner recovery. Limited PF-04 exit only; ordinary real-source event POST/collection/automatic retry is not enabled. No new physical disk bound, complete loss count, automatic recovery or permission to collect. Current progress and exact CI: [ACTIVE PLAN](../planning/linux-v01-reuse-first-delivery-path-2026-11-24.md).

## Identity and event model
- An enrollment creates a unique **device_id** and local persisted monotonic **device_sequence** counter starting at 1; the server does not infer hardware identity from serial number, MAC or fingerprint.
- **Reinstall with lost device key or SQLite DB = new enrollment and new device_id.** Do not reuse old sequences under the old credential. Preserve old device as revoked/historic and permit an authorized human to link it to a new record as a replacement, without merging evidence.
- **Generate `event_id` once** in the Agent using the maintained Rust [`uuid` crate](https://docs.rs/uuid/latest/uuid/) (prefer v7 for sortable IDs; enable the `v7` feature). Persist alongside event/cursor/sequence **before upload**, and reuse exactly that ID on every retry; never call a UUID generator on a retried event. UUID uniqueness is backed by PostgreSQL unique constraints and immutable payload fingerprint, not an absolute guarantee.
- One canonical event envelope is used for both audit and application-activity sources: `event_id` UUID, `device_sequence` int64 positive, `schema_version` int, `source` enum, `event_type` enum, `occurred_at` UTC, `payload` allowlisted object, `policy_version`. No distinct `kind` field in the wire contract.
- Application activity is ingested as a canonical event and, when needed, projected into a read-only `activity_intervals` query table. **Do not independently upload the same interval to a second endpoint.**
- `collection_gap` is a first-class canonical event; a matching query projection may be maintained. A lack of events is not proof of a user being idle.

## Agent persistence invariants
1. A collector emits an event and its source cursor; the single SQLite writer atomically persists the event, reserves the next sequence number, and commits the cursor. If the transaction fails, no cursor is advanced.
2. Local sequences must never be reused while a device_id is active, including after rollback or restart. `next_sequence` lives in the same transactional store.
3. Uploader chooses a stable batch of at most **100 events and 512 KiB** (draft). Local batches use deterministic order by sequence. All event IDs and payloads remain immutable between retries.
4. The server validates entire batch; rejects malformed/scope-violating batches **without committing a subset**. It inserts new events and treats matching duplicates as already accepted in **one PostgreSQL transaction**.
5. The server responds with all accepted sequences **after commit**. Existing identical records are acknowledged again, making timeout/retry safe. A conflicting reused sequence produces `409 sequence_conflict`; agent quarantines the batch and reports degraded health instead of overwriting or dropping.
6. Agent deletes/marks individual acknowledged rows **only for explicitly acknowledged sequences**, within a SQLite transaction. Do not use a single `last_ack_sequence` to erase unacknowledged lower-numbered rows.
7. On a 5xx, network timeout or 429, retain all rows and retry with bounded exponential backoff and jitter; respect `Retry-After`. On 401/403 pause upload and surface enrollment/revocation status; on 400/422 quarantine and report, no busy retry loop.

## Atomic batch behavior
There are **no partial acknowledgments in v0.1**. A valid batch either commits/acknowledges every event (including identical duplicates), or commits none. This deliberately simplifies endpoint recovery and PostgreSQL dedup. Conflicts with a different payload are rejected for the entire batch. Changing this requires a versioned ADR and updated unit tests.

## Gap and quota behavior
- Reserve a small bounded emergency space for loss/gap metadata. Before dropping ordinary events due to quota, persist a `collection_gap` describing source, interval and reason where possible.
- If SQLite itself is unwriteable, heartbeat carries `integrity_degraded` with affected source/time; server records an observed server-side gap inferred from heartbeat timestamps, **not fabricated detailed activity**. Repair must be explicit.
- Keep `oldest_pending_at`, `queued_bytes`, `dropped_count` and `last_successful_upload_at` in heartbeat so operators can distinguish connection failure from source failure.

## Server invariants
- A server-authenticated device credential must match path `device_id`, body `device_id` and allowed policy. Enforce payload schema, per-batch cap, source allowlist and timestamp drift handling.
- PostgreSQL unique `(device_id, device_sequence)` and unique `(device_id, event_id)` prevent conflicting identities. Store immutable canonical event fingerprint/digest to distinguish identical retry vs mutated retry.
- `received_at` is stamped server-side and used for retention; `occurred_at` is client-provided evidence with clock-offset uncertainty. Keep both.
- Event queries order by `received_at, event_id` for cursor pagination; activity displays `occurred_at` with explicit timezone and late-arrival labeling.

## Required unit tests
Crash between event and cursor, crash after commit before upload, duplicate same sequence/same content, same sequence/different content, duplicate event_id/different sequence, server commit + response loss, 429 retry, out-of-order batches, ack for noncontiguous rows, reinstall new identity, quota gap and DB read-only.

## Sequence diagram
~~~mermaid
sequenceDiagram
  participant O as OS collector
  participant L as SQLite single writer
  participant U as Rust uploader
  participant S as Spring API
  participant P as PostgreSQL
  O->>L: event + source cursor
  L->>L: atomic event + sequence + cursor commit
  U->>L: read pending ordered batch
  U->>S: authenticated POST event batch
  S->>P: validate + transactional insert/dedup
  P-->>S: COMMIT
  S-->>U: accepted_sequences (all)
  U->>L: mark explicit acks and prune
  Note over U,S: lost response => retry same immutable events
~~~
