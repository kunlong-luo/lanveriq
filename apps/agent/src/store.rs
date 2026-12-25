//! SQLx WAL outbox with synthetic events and local-only typed inventory.
//! Neither path is connected to Agent service scheduling or network I/O.
use crate::first_pin_review::{OfflineFirstPinReview, inspect_offline_first_pin_review};
use crate::heartbeat_credential_pin::HeartbeatCredentialPin;
use crate::heartbeat_schedule::HeartbeatCheckpoint;
use crate::inventory::{InventorySnapshot, RawInventory};
use crate::inventory_schedule::InventoryScheduleCheckpoint;
use crate::transport::CurrentCredentialEpoch;
use sha2::{Digest, Sha256};
use sqlx::sqlite::{SqliteConnectOptions, SqliteJournalMode, SqlitePoolOptions, SqliteSynchronous};
use sqlx::{Row, SqlitePool};
use std::{path::Path, time::Duration};
use thiserror::Error;
use uuid::Uuid;

const MAX_EVENTS: i64 = 2048;
const MAX_QUEUED_BYTES: i64 = 16 * 1024 * 1024;
const MAX_EVENT_BYTES: usize = 16384;
const MAX_GAPS: i64 = 256;

#[derive(Debug, Error)]
pub enum StoreError {
    #[error("absolute SQLite path with an existing parent directory required")]
    InvalidPath,
    #[error("SQLite build missing WAL-reset security fix")]
    UnsafeSqlite,
    #[error("invalid synthetic fixture")]
    InvalidFixture,
    #[error("invalid normalized inventory")]
    Inventory(#[from] crate::inventory::InventoryError),
    #[error("inventory belongs to a different enrolled device or has conflicting state")]
    InventoryConflict,
    #[error("heartbeat checkpoint missing, stale, inconsistent or bound to another device")]
    HeartbeatConflict,
    #[error("outbox full; gap recorded if space available")]
    QueueFull,
    #[error("duplicate event identity")]
    Duplicate,
    #[error("persisted outbox batch identity or membership is inconsistent")]
    BatchConflict,
    #[error("SQLite statement failed")]
    Database(#[from] sqlx::Error),
    #[error("SQLite migration failed")]
    Migration(#[from] sqlx::migrate::MigrateError),
    #[error("invalid JSON")]
    Json(#[from] serde_json::Error),
}

#[derive(Debug, Clone)]
pub struct SyntheticEvent {
    pub event_id: Uuid,
    pub occurred_at_utc: String,
    pub policy_version: i64,
    pub payload: serde_json::Value,
    pub cursor: Vec<u8>,
}

/// Explicit transport-gap observation. No OS collector or user activity.
#[derive(Debug, Clone)]
pub struct OperationalGap {
    pub event_id: Uuid,
    pub occurred_at_utc: String,
    pub policy_version: i64,
    pub range_start: String,
    pub range_end: String,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct PendingEvent {
    pub event_id: Uuid,
    pub sequence: i64,
    pub policy_version: i64,
    pub occurred_at_utc: String,
    pub payload_json: String,
    pub content_digest: String,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct PendingInventory {
    pub snapshot_id: Uuid,
    pub revision: i64,
    pub body_json: String,
}

/// A coherent, verified local state read for a future explicitly approved
/// scheduler driver. No OS probe, timer, HTTP request or ACK is performed.
#[derive(Debug, Clone)]
pub struct InventoryScheduleRecovery {
    pub checkpoint: Option<InventoryScheduleCheckpoint>,
    pub generation: i64,
    pub pending: Option<PendingInventory>,
}

/// Crash-safe local heartbeat attempt recovery. It is not an authorization
/// grant, an ACK, or a request to collect or transmit any device data.
#[derive(Debug, Clone)]
pub struct HeartbeatScheduleRecovery {
    pub checkpoint: Option<HeartbeatCheckpoint>,
    pub generation: i64,
}

/// Local staging outcomes. No outcome implies remote upload or server ACK.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum InventoryStage {
    Staged(PendingInventory),
    AlreadyPending(PendingInventory),
    Unchanged,
}

#[derive(Debug, Clone)]
pub struct PreparedBatch {
    pub batch_id: Uuid,
    pub events: Vec<PendingEvent>,
}

/// One SQLite statement's view of the synthetic event queue. Rejected
/// append attempts are not proven lost events; the unchanged cursor may
/// allow an explicit retry. At the detail cap, the recorded count is only
/// a lower bound. None of these fields proves complete source coverage.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct SyntheticQueueStatus {
    pub event_count: i64,
    pub payload_bytes: i64,
    pub oldest_pending_at: Option<String>,
    pub recorded_quota_rejections: i64,
    pub gap_details_saturated: bool,
    pub first_recorded_gap_at: Option<String>,
    pub last_recorded_gap_at: Option<String>,
}

impl SyntheticQueueStatus {
    /// Byte admission is prospective: even below the absolute byte cap,
    /// the next payload may not fit. No waiting, eviction or auto-recovery.
    pub fn can_admit(&self, payload_bytes: usize) -> bool {
        can_admit_event(self.event_count, self.payload_bytes, payload_bytes)
    }

    /// Apply only to the explicitly approved synthetic heartbeat path. A
    /// rejected append is not a proven dropped event; do not invent a count.
    pub fn apply_to_synthetic_heartbeat(&self, heartbeat: &mut crate::transport::Heartbeat) {
        heartbeat.queue_count = self.event_count;
        heartbeat.queue_bytes = self.payload_bytes;
        heartbeat.oldest_pending_at = self.oldest_pending_at.clone();
        if self.recorded_quota_rejections > 0 {
            heartbeat.status = "degraded";
            heartbeat.integrity_degraded = true;
            heartbeat.collection_errors.push("queue_full".into());
        }
        if self.gap_details_saturated {
            heartbeat
                .collection_errors
                .push("gap_details_saturated".into());
        }
    }
}

fn can_admit_event(count: i64, bytes: i64, incoming: usize) -> bool {
    (1..=MAX_EVENT_BYTES).contains(&incoming)
        && (0..MAX_EVENTS).contains(&count)
        && (0..=MAX_QUEUED_BYTES - incoming as i64).contains(&bytes)
}

type EventOwner<'a> = Option<(&'a HeartbeatCredentialPin, &'a str)>;

pub struct OutboxStore {
    pool: SqlitePool,
    sqlite_version: String,
}

impl OutboxStore {
    pub async fn open(path: &Path) -> Result<Self, StoreError> {
        if !path.is_absolute() || !path.parent().is_some_and(Path::is_dir) {
            return Err(StoreError::InvalidPath);
        }
        let opts = SqliteConnectOptions::new()
            .filename(path)
            .create_if_missing(true)
            .foreign_keys(true)
            .journal_mode(SqliteJournalMode::Wal)
            .synchronous(SqliteSynchronous::Full)
            .busy_timeout(Duration::from_secs(5));
        let pool = SqlitePoolOptions::new()
            .max_connections(1)
            .min_connections(1)
            .connect_with(opts)
            .await?;
        let version: String = sqlx::query_scalar("SELECT sqlite_version()")
            .fetch_one(&pool)
            .await?;
        if !is_patched_sqlite(&version) {
            pool.close().await;
            return Err(StoreError::UnsafeSqlite);
        }
        sqlx::migrate!("./migrations").run(&pool).await?;
        Ok(Self {
            pool,
            sqlite_version: version,
        })
    }

    /// Development caller only: never creates or migrates a database.
    /// The caller must first validate owner custody of the existing file.
    pub async fn open_existing_heartbeat_store(path: &Path) -> Result<Self, StoreError> {
        if !path.is_absolute() || !path.is_file() {
            return Err(StoreError::InvalidPath);
        }
        let opts = SqliteConnectOptions::new()
            .filename(path)
            .create_if_missing(false)
            .foreign_keys(true)
            .synchronous(SqliteSynchronous::Full)
            .busy_timeout(Duration::from_secs(5));
        let pool = SqlitePoolOptions::new()
            .max_connections(1)
            .min_connections(1)
            .connect_with(opts)
            .await?;
        let version: String = sqlx::query_scalar("SELECT sqlite_version()")
            .fetch_one(&pool)
            .await?;
        let journal: String = sqlx::query_scalar("PRAGMA journal_mode")
            .fetch_one(&pool)
            .await?;
        if !is_patched_sqlite(&version) || !journal.eq_ignore_ascii_case("wal") {
            pool.close().await;
            return Err(StoreError::UnsafeSqlite);
        }
        Ok(Self {
            pool,
            sqlite_version: version,
        })
    }

    /// The local MVP sender reports only an actually empty queue and no
    /// recorded gaps. Any backlog or unknown schema stops this narrow path;
    /// it must not claim zero telemetry by manufacturing synthetic fields.
    pub async fn local_idle_heartbeat(
        &self,
        device_id: Uuid,
        policy_version: i64,
    ) -> Result<crate::transport::Heartbeat, StoreError> {
        if device_id.is_nil() || policy_version <= 0 {
            return Err(StoreError::HeartbeatConflict);
        }
        let mut tx = self.pool.begin().await?;
        verify_heartbeat_owner(&mut tx, device_id).await?;
        let owner: Option<String> =
            sqlx::query_scalar("SELECT device_id FROM inventory_latest_state WHERE singleton=1")
                .fetch_optional(&mut *tx)
                .await?;
        let counts: (i64, i64, i64, i64) = sqlx::query_as(
            "SELECT (SELECT count(*) FROM outbox_events), \
             (SELECT count(*) FROM inventory_pending), \
             (SELECT count(*) FROM collection_gaps), \
             (SELECT count(*) FROM upload_batches)",
        )
        .fetch_one(&mut *tx)
        .await?;
        if owner.as_deref() != Some(device_id.to_string().as_str()) || counts != (0, 0, 0, 0) {
            return Err(StoreError::HeartbeatConflict);
        }
        Self::idle_status(tx, device_id, policy_version).await
    }

    /// Exclusively reserved new enrollment store. Never fabricate an inventory
    /// snapshot to satisfy the existing development session's ownership guard.
    #[cfg(target_os = "linux")]
    pub(crate) async fn first_enrollment_heartbeat(
        &self,
        device_id: Uuid,
        policy_version: i64,
    ) -> Result<crate::transport::Heartbeat, StoreError> {
        let mut tx = self.pool.begin().await?;
        let occupied: i64 = sqlx::query_scalar(
            "SELECT EXISTS(SELECT 1 FROM inventory_latest_state)
             OR EXISTS(SELECT 1 FROM inventory_schedule_checkpoint)
             OR EXISTS(SELECT 1 FROM inventory_pending)
             OR EXISTS(SELECT 1 FROM outbox_events)
             OR EXISTS(SELECT 1 FROM collection_gaps)
             OR EXISTS(SELECT 1 FROM upload_batches)
             OR EXISTS(SELECT 1 FROM heartbeat_schedule_checkpoint)
             OR EXISTS(SELECT 1 FROM local_development_heartbeat)",
        )
        .fetch_one(&mut *tx)
        .await?;
        if device_id.is_nil() || policy_version <= 0 || occupied != 0 {
            return Err(StoreError::HeartbeatConflict);
        }
        Self::idle_status(tx, device_id, policy_version).await
    }

    async fn idle_status(
        mut tx: sqlx::Transaction<'_, sqlx::Sqlite>,
        device_id: Uuid,
        policy_version: i64,
    ) -> Result<crate::transport::Heartbeat, StoreError> {
        let sent_at: String = sqlx::query_scalar("SELECT strftime('%Y-%m-%dT%H:%M:%SZ','now')")
            .fetch_one(&mut *tx)
            .await?;
        tx.commit().await?;
        Ok(crate::transport::Heartbeat {
            schema_version: 1,
            device_id,
            // Replaced by the coordinator's durable request ID before POST.
            request_id: Uuid::nil(),
            sent_at,
            agent_version: env!("CARGO_PKG_VERSION").into(),
            policy_version,
            status: "running",
            capabilities: [
                ("hardware_inventory".into(), "not_collected".into()),
                ("app_activity".into(), "not_collected".into()),
            ]
            .into_iter()
            .collect(),
            queue_count: 0,
            queue_bytes: 0,
            oldest_pending_at: None,
            last_successful_upload_at: None,
            dropped_count: 0,
            integrity_degraded: false,
            collection_errors: Vec::new(),
            host_metrics: None,
        })
    }

    /// Explicit Plan A schema preparation on an already opened, owner-bound
    /// empty development outbox. No new database or trust material is created.
    pub async fn prepare_local_development_schema(
        &self,
        device_id: Uuid,
        policy_version: i64,
    ) -> Result<(), StoreError> {
        self.local_idle_heartbeat(device_id, policy_version).await?;
        sqlx::migrate!("./migrations").run(&self.pool).await?;
        Ok(())
    }

    pub(crate) async fn load_local_development_heartbeat(
        &self,
        device_id: Uuid,
        ca_sha256: &str,
    ) -> Result<Option<(HeartbeatCredentialPin, HeartbeatCheckpoint, i64)>, StoreError> {
        let mut tx = self.pool.begin().await?;
        let value = local_development_state(&mut tx, device_id, ca_sha256).await?;
        tx.commit().await?;
        Ok(value)
    }

    // Separate local development history. Binding and the FIRST pending UUID
    // commit together; neither legacy nor formally reviewed writers can touch
    // this checkpoint. No reset or credential rotation is provided.
    pub(crate) async fn save_local_development_heartbeat(
        &self,
        pin: &HeartbeatCredentialPin,
        ca_sha256: &str,
        checkpoint: &HeartbeatCheckpoint,
        expected_generation: i64,
    ) -> Result<i64, StoreError> {
        checkpoint
            .validate(pin.device_id)
            .map_err(|_| StoreError::HeartbeatConflict)?;
        if !(0..i64::MAX - 1).contains(&expected_generation) {
            return Err(StoreError::HeartbeatConflict);
        }
        let mut tx = self.pool.begin().await?;
        let old = local_development_state(&mut tx, pin.device_id, ca_sha256).await?;
        match old {
            None => {
                if expected_generation != 0
                    || checkpoint.pending_request_id.is_none()
                    || checkpoint.last_acknowledged_at.is_some()
                    || checkpoint.halted.is_some()
                {
                    return Err(StoreError::HeartbeatConflict);
                }
                sqlx::query(
                    "INSERT INTO local_development_heartbeat \
                     (singleton,device_id,credential_epoch_id,cert_sha256_fingerprint,ca_sha256,state_json,generation) \
                     VALUES(1,?,?,?,?,?,1)",
                )
                .bind(pin.device_id.to_string())
                .bind(pin.credential_epoch_id.to_string())
                .bind(&pin.cert_sha256_fingerprint)
                .bind(ca_sha256)
                .bind(serde_json::to_string(checkpoint)?)
                .execute(&mut *tx)
                .await?;
                let marked = sqlx::query(
                    "UPDATE agent_state SET local_development_heartbeat_seen=1 WHERE singleton=1 AND local_development_heartbeat_seen=0",
                )
                .execute(&mut *tx)
                .await?
                .rows_affected();
                if marked != 1 {
                    return Err(StoreError::HeartbeatConflict);
                }
            }
            Some((saved, old, generation)) => {
                if saved != *pin
                    || generation != expected_generation
                    || !heartbeat_checkpoint_transition_valid(&old, checkpoint)
                {
                    return Err(StoreError::HeartbeatConflict);
                }
                let affected = sqlx::query(
                    "UPDATE local_development_heartbeat SET state_json=?,generation=generation+1 \
                     WHERE singleton=1 AND generation=?",
                )
                .bind(serde_json::to_string(checkpoint)?)
                .bind(expected_generation)
                .execute(&mut *tx)
                .await?
                .rows_affected();
                if affected != 1 {
                    return Err(StoreError::HeartbeatConflict);
                }
            }
        }
        tx.commit().await?;
        Ok(expected_generation + 1)
    }

    pub fn sqlite_version(&self) -> &str {
        &self.sqlite_version
    }

    /// Atomically append one synthetic event and its cursor, or neither.
    pub async fn append_synthetic(&self, event: &SyntheticEvent) -> Result<i64, StoreError> {
        if event.policy_version < 1
            || !event.payload.is_object()
            || event.cursor.is_empty()
            || event.cursor.len() > 4096
            || !(20..=40).contains(&event.occurred_at_utc.len())
            || !event.occurred_at_utc.ends_with('Z')
        {
            return Err(StoreError::InvalidFixture);
        }
        let payload = serde_json::to_string(&event.payload)?;
        if payload.is_empty() || payload.len() > MAX_EVENT_BYTES {
            return Err(StoreError::InvalidFixture);
        }
        let digest = format!("{:x}", Sha256::digest(payload.as_bytes()));
        let mut tx = self.pool.begin().await?;
        // Refuse the legacy writer before any quota/gap/cursor mutation.
        verify_event_mode(&mut tx, None).await?;
        // An already queued identity is not a new lost observation, even
        // when the queue has reached its quota. Keep cursor and gap unchanged.
        let duplicate: bool =
            sqlx::query_scalar("SELECT EXISTS(SELECT 1 FROM outbox_events WHERE event_id=?)")
                .bind(event.event_id.to_string())
                .fetch_one(&mut *tx)
                .await?;
        if duplicate {
            return Err(StoreError::Duplicate);
        }
        let (count, bytes): (i64, i64) =
            sqlx::query_as("SELECT COUNT(*), COALESCE(SUM(bytes),0) FROM outbox_events")
                .fetch_one(&mut *tx)
                .await?;
        if !can_admit_event(count, bytes, payload.len()) {
            sqlx::query(
                "INSERT INTO collection_gaps(source,reason) \
                SELECT 'synthetic_test','queue_full' \
                WHERE (SELECT COUNT(*) FROM collection_gaps) < ?",
            )
            .bind(MAX_GAPS)
            .execute(&mut *tx)
            .await?;
            tx.commit().await?;
            return Err(StoreError::QueueFull);
        }
        let sequence: i64 =
            sqlx::query_scalar("SELECT next_sequence FROM agent_state WHERE singleton=1")
                .fetch_one(&mut *tx)
                .await?;
        if sequence == i64::MAX {
            return Err(StoreError::QueueFull);
        }
        let inserted = sqlx::query("INSERT INTO outbox_events \
                (event_id,device_sequence,schema_version,source,event_type,policy_version,occurred_at_utc,payload_json,content_digest,bytes) \
                VALUES (?, ?, 1, 'synthetic_test', 'protocol_fixture', ?, ?, ?, ?, ?)")
            .bind(event.event_id.to_string())
            .bind(sequence)
            .bind(event.policy_version)
            .bind(&event.occurred_at_utc)
            .bind(&payload)
            .bind(digest)
            .bind(payload.len() as i64)
            .execute(&mut *tx).await;
        if let Err(error) = inserted {
            if matches!(&error, sqlx::Error::Database(db) if db.is_unique_violation()) {
                return Err(StoreError::Duplicate);
            }
            return Err(StoreError::Database(error));
        }
        sqlx::query("UPDATE agent_state SET next_sequence=next_sequence+1 WHERE singleton=1")
            .execute(&mut *tx)
            .await?;
        sqlx::query(
            "INSERT INTO collector_cursors(source,cursor_blob,last_event_sequence) \
                VALUES ('synthetic_test', ?, ?) ON CONFLICT(source) DO UPDATE SET \
                cursor_blob=excluded.cursor_blob, last_event_sequence=excluded.last_event_sequence",
        )
        .bind(&event.cursor)
        .bind(sequence)
        .execute(&mut *tx)
        .await?;
        tx.commit().await?;
        Ok(sequence)
    }

    /// Explicit development-only enrollment of a pristine event history.
    /// The existing immutable Plan A heartbeat binding is continuity, NOT
    /// independent approval. This never migrates or contacts the server.
    pub async fn enable_local_operational_events(
        &self,
        pin: &HeartbeatCredentialPin,
        ca_sha256: &str,
        approved: bool,
    ) -> Result<(), StoreError> {
        if !approved {
            return Err(StoreError::BatchConflict);
        }
        let mut tx = self.pool.begin().await?;
        verify_local_event_owner(&mut tx, pin, ca_sha256).await?;
        let mode: (i64, i64) = sqlx::query_as(
            "SELECT event_delivery_mode,event_delivery_halted FROM agent_state WHERE singleton=1",
        )
        .fetch_one(&mut *tx)
        .await?;
        match mode {
            (0, 0) => {
                let changed =
                    sqlx::query("UPDATE agent_state SET event_delivery_mode=1 WHERE singleton=1")
                        .execute(&mut *tx)
                        .await?
                        .rows_affected();
                if changed != 1 {
                    return Err(StoreError::BatchConflict);
                }
            }
            (1, 0) => {}
            _ => return Err(StoreError::BatchConflict),
        }
        tx.commit().await?;
        Ok(())
    }

    /// Stage only the fixed allowlisted transport-gap schema. The caller
    /// supplies an explicit observation, never a synthetic-row conversion.
    /// No cursor or loss count is invented when the bounded queue is full.
    pub async fn append_operational_gap(
        &self,
        pin: &HeartbeatCredentialPin,
        ca_sha256: &str,
        event: &OperationalGap,
    ) -> Result<i64, StoreError> {
        if event.event_id.is_nil() || event.policy_version <= 0 {
            return Err(StoreError::InvalidFixture);
        }
        let mut tx = self.pool.begin().await?;
        verify_event_mode(&mut tx, Some((pin, ca_sha256))).await?;
        for timestamp in [&event.occurred_at_utc, &event.range_start, &event.range_end] {
            let valid: bool = sqlx::query_scalar(
                "SELECT coalesce(strftime('%Y-%m-%dT%H:%M:%SZ',?)=? \
                 AND ?>='1970-01-01T00:00:00Z' \
                 AND ?<=strftime('%Y-%m-%dT%H:%M:%SZ','now','+1 day'),0)",
            )
            .bind(timestamp)
            .bind(timestamp)
            .bind(timestamp)
            .bind(timestamp)
            .fetch_one(&mut *tx)
            .await?;
            if !valid {
                return Err(StoreError::InvalidFixture);
            }
        }
        if event.range_start > event.range_end || event.range_end > event.occurred_at_utc {
            return Err(StoreError::InvalidFixture);
        }
        let payload = serde_json::to_string(&serde_json::json!({
            "affected_source": "agent_transport",
            "reason": "quota_exceeded",
            "range_start": event.range_start,
            "range_end": event.range_end,
        }))?;
        let (count, bytes): (i64, i64) =
            sqlx::query_as("SELECT COUNT(*), COALESCE(SUM(bytes),0) FROM outbox_events")
                .fetch_one(&mut *tx)
                .await?;
        if !can_admit_event(count, bytes, payload.len()) {
            return Err(StoreError::QueueFull);
        }
        let sequence: i64 =
            sqlx::query_scalar("SELECT next_sequence FROM agent_state WHERE singleton=1")
                .fetch_one(&mut *tx)
                .await?;
        if sequence == i64::MAX {
            return Err(StoreError::QueueFull);
        }
        let digest = format!("{:x}", Sha256::digest(payload.as_bytes()));
        let inserted = sqlx::query(
            "INSERT INTO outbox_events \
             (event_id,device_sequence,schema_version,source,event_type,policy_version,occurred_at_utc,payload_json,content_digest,bytes) \
             VALUES (?, ?, 1, 'agent_transport', 'collection_gap', ?, ?, ?, ?, ?)",
        )
        .bind(event.event_id.to_string())
        .bind(sequence)
        .bind(event.policy_version)
        .bind(&event.occurred_at_utc)
        .bind(&payload)
        .bind(digest)
        .bind(payload.len() as i64)
        .execute(&mut *tx)
        .await;
        if let Err(error) = inserted {
            if matches!(&error, sqlx::Error::Database(db) if db.is_unique_violation()) {
                return Err(StoreError::Duplicate);
            }
            return Err(StoreError::Database(error));
        }
        sqlx::query("UPDATE agent_state SET next_sequence=next_sequence+1 WHERE singleton=1")
            .execute(&mut *tx)
            .await?;
        tx.commit().await?;
        Ok(sequence)
    }

    pub async fn pending_batch(&self) -> Result<Vec<PendingEvent>, StoreError> {
        let mut tx = self.pool.begin().await?;
        verify_event_mode(&mut tx, None).await?;
        let rows = sqlx::query(
            "SELECT event_id,device_sequence,policy_version,occurred_at_utc,payload_json,content_digest \
                FROM outbox_events ORDER BY device_sequence LIMIT 100",
        )
        .fetch_all(&mut *tx)
        .await?;
        let mut total = 0_usize;
        let mut result = Vec::with_capacity(rows.len());
        for row in rows {
            let payload: String = row.try_get("payload_json")?;
            total += payload.len();
            if total > 512 * 1024 {
                break;
            }
            let uuid: String = row.try_get("event_id")?;
            result.push(PendingEvent {
                event_id: Uuid::parse_str(&uuid).map_err(|_| StoreError::InvalidFixture)?,
                sequence: row.try_get("device_sequence")?,
                policy_version: row.try_get("policy_version")?,
                occurred_at_utc: row.try_get("occurred_at_utc")?,
                payload_json: payload,
                content_digest: row.try_get("content_digest")?,
            });
        }
        tx.commit().await?;
        Ok(result)
    }

    /// Persists a stable batch UUID and the exact selected event fingerprint.
    /// Additional local events after a timeout cannot mutate that batch.
    /// This method owns one SQLite transaction on the SQLx single connection.
    pub async fn prepare_synthetic_batch(&self) -> Result<Option<PreparedBatch>, StoreError> {
        self.prepare_event_batch(None).await
    }

    #[cfg(any(target_os = "linux", test))]
    pub(crate) async fn prepare_operational_batch(
        &self,
        pin: &HeartbeatCredentialPin,
        ca_sha256: &str,
    ) -> Result<Option<PreparedBatch>, StoreError> {
        self.prepare_event_batch(Some((pin, ca_sha256))).await
    }

    async fn prepare_event_batch(
        &self,
        owner: EventOwner<'_>,
    ) -> Result<Option<PreparedBatch>, StoreError> {
        let mut tx = self.pool.begin().await?;
        verify_event_mode(&mut tx, owner).await?;
        let existing: Option<(String, i64, String)> = sqlx::query_as(
            "SELECT batch_id,last_sequence,content_fingerprint FROM upload_batches WHERE singleton=1",
        )
        .fetch_optional(&mut *tx)
        .await?;

        if let Some((old_id, cutoff, old_fingerprint)) = &existing {
            let rows = sqlx::query(
                "SELECT event_id,device_sequence,policy_version,occurred_at_utc,payload_json,content_digest,bytes \
                 FROM outbox_events WHERE device_sequence <= ? ORDER BY device_sequence LIMIT 100",
            )
            .bind(cutoff)
            .fetch_all(&mut *tx)
            .await?;
            let selected = parse_batch_rows(rows)?;
            if !selected.is_empty() && event_fingerprint(&selected, owner) == *old_fingerprint {
                let id = Uuid::parse_str(old_id).map_err(|_| StoreError::InvalidFixture)?;
                tx.commit().await?;
                return Ok(Some(PreparedBatch {
                    batch_id: id,
                    events: selected,
                }));
            }
            // A verified ACK retires its batch in the ACK transaction.
            // Unexpected membership changes must not silently replace an
            // ambiguous in-flight batch or hide a possible integrity gap.
            return Err(StoreError::BatchConflict);
        }

        let rows = sqlx::query(
            "SELECT event_id,device_sequence,policy_version,occurred_at_utc,payload_json,content_digest,bytes \
             FROM outbox_events ORDER BY device_sequence LIMIT 100",
        )
        .fetch_all(&mut *tx)
        .await?;
        let selected = parse_batch_rows(rows)?;
        if selected.is_empty() {
            tx.commit().await?;
            return Ok(None);
        }
        let batch_id = Uuid::now_v7();
        let end = selected.last().ok_or(StoreError::InvalidFixture)?.sequence;
        let digest = event_fingerprint(&selected, owner);
        sqlx::query(
            "INSERT INTO upload_batches(singleton,batch_id,last_sequence,content_fingerprint) \
             VALUES(1,?,?,?)",
        )
        .bind(batch_id.to_string())
        .bind(end)
        .bind(digest)
        .execute(&mut *tx)
        .await?;
        tx.commit().await?;
        Ok(Some(PreparedBatch {
            batch_id,
            events: selected,
        }))
    }

    /// The network caller must present the exact prepared batch it sent.
    /// Recheck identity and full membership inside the deletion transaction:
    /// a stale receipt or changed persisted payload cannot delete new work.
    pub(crate) async fn acknowledge_prepared(
        &self,
        prepared: &PreparedBatch,
    ) -> Result<(), StoreError> {
        self.acknowledge_event_batch(prepared, None).await
    }

    #[cfg(any(target_os = "linux", test))]
    pub(crate) async fn acknowledge_operational_batch(
        &self,
        prepared: &PreparedBatch,
        pin: &HeartbeatCredentialPin,
        ca_sha256: &str,
    ) -> Result<(), StoreError> {
        self.acknowledge_event_batch(prepared, Some((pin, ca_sha256)))
            .await
    }

    /// Quarantine/identity refusal is persistent. No resume API exists.
    #[cfg(any(target_os = "linux", test))]
    pub(crate) async fn halt_operational_batch(
        &self,
        pin: &HeartbeatCredentialPin,
        ca_sha256: &str,
    ) -> Result<(), StoreError> {
        let mut tx = self.pool.begin().await?;
        verify_event_mode(&mut tx, Some((pin, ca_sha256))).await?;
        sqlx::query("UPDATE agent_state SET event_delivery_halted=1 WHERE singleton=1")
            .execute(&mut *tx)
            .await?;
        tx.commit().await?;
        Ok(())
    }

    async fn acknowledge_event_batch(
        &self,
        prepared: &PreparedBatch,
        owner: EventOwner<'_>,
    ) -> Result<(), StoreError> {
        let cutoff = prepared
            .events
            .last()
            .ok_or(StoreError::BatchConflict)?
            .sequence;
        let mut tx = self.pool.begin().await?;
        verify_event_mode(&mut tx, owner).await?;
        let saved: Option<(String, i64, String)> = sqlx::query_as(
            "SELECT batch_id,last_sequence,content_fingerprint FROM upload_batches WHERE singleton=1",
        )
        .fetch_optional(&mut *tx)
        .await?;
        if saved
            != Some((
                prepared.batch_id.to_string(),
                cutoff,
                event_fingerprint(&prepared.events, owner),
            ))
        {
            return Err(StoreError::BatchConflict);
        }
        let rows = sqlx::query(
            "SELECT event_id,device_sequence,policy_version,occurred_at_utc,payload_json,content_digest,bytes \
             FROM outbox_events WHERE device_sequence <= ? ORDER BY device_sequence LIMIT 101",
        )
        .bind(cutoff)
        .fetch_all(&mut *tx)
        .await?;
        if rows.len() != prepared.events.len() || parse_batch_rows(rows)? != prepared.events {
            return Err(StoreError::BatchConflict);
        }
        // The exact ordered prefix was verified inside this same transaction.
        // Delete only that prefix, and roll back if its cardinality changes.
        let deleted = sqlx::query("DELETE FROM outbox_events WHERE device_sequence <= ?")
            .bind(cutoff)
            .execute(&mut *tx)
            .await?
            .rows_affected();
        if deleted != prepared.events.len() as u64 {
            return Err(StoreError::BatchConflict);
        }
        sqlx::query("DELETE FROM upload_batches WHERE singleton=1")
            .execute(&mut *tx)
            .await?;
        tx.commit().await?;
        Ok(())
    }

    /// An ambiguous HTTP timeout MUST NOT call acknowledge. Only explicitly
    /// confirmed sequences can be removed; never a high-watermark purge.
    pub async fn acknowledge(&self, sequences: &[i64]) -> Result<u64, StoreError> {
        if sequences.len() > 100 || sequences.iter().any(|s| *s <= 0) {
            return Err(StoreError::InvalidFixture);
        }
        let mut tx = self.pool.begin().await?;
        verify_event_mode(&mut tx, None).await?;
        let cutoff: Option<i64> =
            sqlx::query_scalar("SELECT last_sequence FROM upload_batches WHERE singleton=1")
                .fetch_optional(&mut *tx)
                .await?;
        let mut count = 0_u64;
        let mut touches_prepared = false;
        for seq in sequences {
            let deleted = sqlx::query("DELETE FROM outbox_events WHERE device_sequence=?")
                .bind(seq)
                .execute(&mut *tx)
                .await?
                .rows_affected();
            count += deleted;
            touches_prepared |= deleted > 0 && cutoff.is_some_and(|end| *seq <= end);
        }
        if touches_prepared {
            sqlx::query("DELETE FROM upload_batches WHERE singleton=1")
                .execute(&mut *tx)
                .await?;
        }
        tx.commit().await?;
        Ok(count)
    }

    pub async fn cursor(&self) -> Result<Option<(Vec<u8>, i64)>, StoreError> {
        Ok(sqlx::query_as(
            "SELECT cursor_blob,last_event_sequence FROM collector_cursors \
                WHERE source='synthetic_test'",
        )
        .fetch_optional(&self.pool)
        .await?)
    }

    pub async fn next_sequence(&self) -> Result<i64, StoreError> {
        Ok(
            sqlx::query_scalar("SELECT next_sequence FROM agent_state WHERE singleton=1")
                .fetch_one(&self.pool)
                .await?,
        )
    }

    /// Read-only snapshot of the existing synthetic outbox, not the
    /// inventory revision queue or a grant to transmit any data.
    pub async fn synthetic_queue_status(&self) -> Result<SyntheticQueueStatus, StoreError> {
        let mut connection = self.pool.acquire().await?;
        Self::read_synthetic_queue_status(&mut connection).await
    }

    /// Local preflight, after explicit owner consent and file custody checks.
    /// The read does not relax the separate idle-only heartbeat guard.
    #[cfg(any(target_os = "linux", test))]
    pub(crate) async fn owner_queue_status(
        &self,
        device_id: Uuid,
    ) -> Result<SyntheticQueueStatus, StoreError> {
        if device_id.is_nil() {
            return Err(StoreError::HeartbeatConflict);
        }
        let mut tx = self.pool.begin().await?;
        verify_heartbeat_owner(&mut tx, device_id).await?;
        let owner: Option<String> =
            sqlx::query_scalar("SELECT device_id FROM inventory_latest_state WHERE singleton=1")
                .fetch_optional(&mut *tx)
                .await?;
        if owner.as_deref() != Some(device_id.to_string().as_str()) {
            return Err(StoreError::HeartbeatConflict);
        }
        let status = Self::read_synthetic_queue_status(&mut tx).await?;
        tx.commit().await?;
        Ok(status)
    }

    async fn read_synthetic_queue_status(
        connection: &mut sqlx::SqliteConnection,
    ) -> Result<SyntheticQueueStatus, StoreError> {
        let (count, bytes, oldest, gaps, first, last): (
            i64,
            i64,
            Option<String>,
            i64,
            Option<String>,
            Option<String>,
        ) = sqlx::query_as(
            "SELECT COUNT(*), COALESCE(SUM(bytes),0), \
             (SELECT strftime('%Y-%m-%dT%H:%M:%SZ',created_at_utc) \
                FROM outbox_events ORDER BY device_sequence LIMIT 1), \
             (SELECT COUNT(*) FROM collection_gaps), \
             (SELECT strftime('%Y-%m-%dT%H:%M:%SZ',observed_at_utc) \
                FROM collection_gaps ORDER BY id LIMIT 1), \
             (SELECT strftime('%Y-%m-%dT%H:%M:%SZ',observed_at_utc) \
                FROM collection_gaps ORDER BY id DESC LIMIT 1) \
             FROM outbox_events",
        )
        .fetch_one(connection)
        .await?;
        if !(0..=MAX_EVENTS).contains(&count)
            || !(0..=MAX_QUEUED_BYTES).contains(&bytes)
            || !(0..=MAX_GAPS).contains(&gaps)
            || (count == 0) != (bytes == 0)
            || (count == 0) != oldest.is_none()
            || (gaps == 0) != first.is_none()
            || (gaps == 0) != last.is_none()
        {
            return Err(StoreError::BatchConflict);
        }
        Ok(SyntheticQueueStatus {
            event_count: count,
            payload_bytes: bytes,
            oldest_pending_at: oldest,
            recorded_quota_rejections: gaps,
            gap_details_saturated: gaps == MAX_GAPS,
            first_recorded_gap_at: first,
            last_recorded_gap_at: last,
        })
    }

    pub async fn gap_count(&self) -> Result<i64, StoreError> {
        Ok(sqlx::query_scalar("SELECT COUNT(*) FROM collection_gaps")
            .fetch_one(&self.pool)
            .await?)
    }

    /// Local-only INV-01-C durable snapshot selection. Never reads the OS:
    /// callers must provide approved, normalized whitelist data explicitly.
    ///
    /// Content digest intentionally excludes observed_at, snapshot_id and
    /// inventory_revision; their volatility must not create false changes.
    /// Latest semantic digest survives ACK and process restarts. One SQLite
    /// transaction owns all state changes and the pending wire JSON.
    pub async fn stage_inventory_snapshot(
        &self,
        device_id: Uuid,
        observed_at: &str,
        raw: RawInventory,
    ) -> Result<InventoryStage, StoreError> {
        // Normalization is also the only allowed JSON field boundary. Never
        // accept arbitrary user-supplied JSON or identity from the raw data.
        let mut body =
            InventorySnapshot::from_raw(device_id, Uuid::now_v7(), 1, observed_at.to_owned(), raw)?;
        let semantic_json = serde_json::to_vec(&(
            &body.device_id,
            &body.hardware,
            &body.os,
            &body.interfaces,
            &body.volumes,
            &body.capabilities,
        ))?;
        let semantic_digest = format!("{:x}", Sha256::digest(&semantic_json));

        let mut tx = self.pool.begin().await?;
        // A pre-staged schedule checkpoint also pins this SQLite inventory
        // to exactly one device; never mix state across re-enrollment.
        let schedule_owner: Option<String> = sqlx::query_scalar(
            "SELECT device_id FROM inventory_schedule_checkpoint WHERE singleton=1",
        )
        .fetch_optional(&mut *tx)
        .await?;
        if schedule_owner.is_some_and(|owner| owner != device_id.to_string()) {
            return Err(StoreError::InventoryConflict);
        }
        let (latest, pending) = read_inventory_rows(&mut tx).await?;

        if let Some((ref owner, ref previous_id, last_revision, ref digest)) = latest {
            if owner != &device_id.to_string() {
                return Err(StoreError::InventoryConflict);
            }
            let checked_pending = match pending {
                Some((id, revision, json, stored_digest)) => Some(verify_typed_pending(
                    device_id,
                    (previous_id, last_revision, digest),
                    (&id, revision, json, &stored_digest),
                )?),
                None => None,
            };
            if digest == &semantic_digest {
                return match checked_pending {
                    Some(value) => Ok(InventoryStage::AlreadyPending(value)),
                    None => Ok(InventoryStage::Unchanged),
                };
            }
        } else if pending.is_some() {
            // A pre-V3 synthetic pending row has no device binding or
            // semantic state. Fail closed rather than silently deleting it.
            return Err(StoreError::InventoryConflict);
        }

        let revision: i64 =
            sqlx::query_scalar("SELECT next_inventory_revision FROM agent_state WHERE singleton=1")
                .fetch_one(&mut *tx)
                .await?;
        if revision < 1 || revision == i64::MAX {
            return Err(StoreError::QueueFull);
        }
        body.inventory_revision = revision as u64;
        let wire_json = serde_json::to_string(&body)?;
        if wire_json.len() > 128 * 1024 {
            return Err(StoreError::Inventory(
                crate::inventory::InventoryError::TooLarge,
            ));
        }
        let wire_digest = format!("{:x}", Sha256::digest(wire_json.as_bytes()));
        sqlx::query(
            "INSERT INTO inventory_pending \
             (singleton,snapshot_id,inventory_revision,body_json,content_digest) \
             VALUES(1,?,?,?,?) ON CONFLICT(singleton) DO UPDATE SET \
             snapshot_id=excluded.snapshot_id, \
             inventory_revision=excluded.inventory_revision, \
             body_json=excluded.body_json,content_digest=excluded.content_digest",
        )
        .bind(body.snapshot_id.to_string())
        .bind(revision)
        .bind(&wire_json)
        .bind(wire_digest)
        .execute(&mut *tx)
        .await?;
        sqlx::query(
            "INSERT INTO inventory_latest_state \
             (singleton,device_id,snapshot_id,inventory_revision,semantic_digest) \
             VALUES(1,?,?,?,?) ON CONFLICT(singleton) DO UPDATE SET \
             device_id=excluded.device_id,snapshot_id=excluded.snapshot_id, \
             inventory_revision=excluded.inventory_revision, \
             semantic_digest=excluded.semantic_digest",
        )
        .bind(device_id.to_string())
        .bind(body.snapshot_id.to_string())
        .bind(revision)
        .bind(semantic_digest)
        .execute(&mut *tx)
        .await?;
        let advanced = sqlx::query(
            "UPDATE agent_state SET next_inventory_revision=next_inventory_revision+1 \
             WHERE singleton=1 AND next_inventory_revision=?",
        )
        .bind(revision)
        .execute(&mut *tx)
        .await?
        .rows_affected();
        if advanced != 1 {
            return Err(StoreError::InventoryConflict);
        }
        tx.commit().await?;
        Ok(InventoryStage::Staged(PendingInventory {
            snapshot_id: body.snapshot_id,
            revision,
            body_json: wire_json,
        }))
    }

    /// Only this typed inventory accessor may feed the staged HTTPS client.
    /// The legacy synthetic inventory getter is NOT upload-safe.
    pub async fn verified_pending_inventory(
        &self,
        device_id: Uuid,
    ) -> Result<Option<PendingInventory>, StoreError> {
        let mut tx = self.pool.begin().await?;
        let pending = load_verified_pending(&mut tx, device_id).await?;
        tx.commit().await?;
        Ok(pending)
    }

    /// Only an independently authenticated server ACK may invoke this API.
    /// Timeout / 5xx / guessed revision is never a valid ACK. The old ACK
    /// cannot clear a newer pending revision or a different device identity.
    pub async fn acknowledge_inventory_snapshot(
        &self,
        device_id: Uuid,
        snapshot_id: Uuid,
        revision: i64,
    ) -> Result<bool, StoreError> {
        if device_id.is_nil() || snapshot_id.is_nil() || revision <= 0 {
            return Err(StoreError::InvalidFixture);
        }
        let mut tx = self.pool.begin().await?;
        let Some(pending) = load_verified_pending(&mut tx, device_id).await? else {
            return Ok(false);
        };
        if pending.snapshot_id != snapshot_id || pending.revision != revision {
            return Ok(false);
        }
        let affected = sqlx::query(
            "DELETE FROM inventory_pending \
             WHERE singleton=1 AND snapshot_id=? AND inventory_revision=?",
        )
        .bind(snapshot_id.to_string())
        .bind(revision)
        .execute(&mut *tx)
        .await?
        .rows_affected();
        if affected != 1 {
            return Err(StoreError::InventoryConflict);
        }
        tx.commit().await?;
        Ok(true)
    }

    /// Current semantic revision is intentionally retained after ACK.
    pub async fn latest_inventory_revision(&self) -> Result<Option<i64>, StoreError> {
        Ok(sqlx::query_scalar(
            "SELECT inventory_revision FROM inventory_latest_state WHERE singleton=1",
        )
        .fetch_optional(&self.pool)
        .await?)
    }

    /// Latest-only inventory has an independent monotonic revision.
    pub async fn stage_synthetic_inventory(
        &self,
        snapshot: Uuid,
        body: &serde_json::Value,
    ) -> Result<i64, StoreError> {
        if !body.is_object() {
            return Err(StoreError::InvalidFixture);
        }
        let json = serde_json::to_string(body)?;
        if json.len() > 65536 {
            return Err(StoreError::InvalidFixture);
        }
        let digest = format!("{:x}", Sha256::digest(json.as_bytes()));
        let mut tx = self.pool.begin().await?;
        let bound: i64 =
            sqlx::query_scalar("SELECT COUNT(*) FROM inventory_latest_state WHERE singleton=1")
                .fetch_one(&mut *tx)
                .await?;
        if bound != 0 {
            return Err(StoreError::InventoryConflict);
        }
        let rev: i64 =
            sqlx::query_scalar("SELECT next_inventory_revision FROM agent_state WHERE singleton=1")
                .fetch_one(&mut *tx)
                .await?;
        if rev == i64::MAX {
            return Err(StoreError::QueueFull);
        }
        sqlx::query(
            "INSERT INTO inventory_pending \
                (singleton,snapshot_id,inventory_revision,body_json,content_digest) \
                VALUES(1,?,?,?,?) ON CONFLICT(singleton) DO UPDATE SET \
                snapshot_id=excluded.snapshot_id,inventory_revision=excluded.inventory_revision, \
                body_json=excluded.body_json,content_digest=excluded.content_digest",
        )
        .bind(snapshot.to_string())
        .bind(rev)
        .bind(json)
        .bind(digest)
        .execute(&mut *tx)
        .await?;
        sqlx::query(
            "UPDATE agent_state SET next_inventory_revision=next_inventory_revision+1 \
                WHERE singleton=1",
        )
        .execute(&mut *tx)
        .await?;
        tx.commit().await?;
        Ok(rev)
    }

    pub async fn pending_inventory(&self) -> Result<Option<PendingInventory>, StoreError> {
        let row = sqlx::query(
            "SELECT snapshot_id,inventory_revision,body_json \
                FROM inventory_pending WHERE singleton=1",
        )
        .fetch_optional(&self.pool)
        .await?;
        match row {
            None => Ok(None),
            Some(r) => {
                let id: String = r.try_get("snapshot_id")?;
                Ok(Some(PendingInventory {
                    snapshot_id: Uuid::parse_str(&id).map_err(|_| StoreError::InvalidFixture)?,
                    revision: r.try_get("inventory_revision")?,
                    body_json: r.try_get("body_json")?,
                }))
            }
        }
    }

    pub async fn acknowledge_inventory(&self, revision: i64) -> Result<bool, StoreError> {
        if revision <= 0 {
            return Err(StoreError::InvalidFixture);
        }
        Ok(sqlx::query(
            "DELETE FROM inventory_pending WHERE inventory_revision=? \
                 AND NOT EXISTS(SELECT 1 FROM inventory_latest_state WHERE singleton=1)",
        )
        .bind(revision)
        .execute(&self.pool)
        .await?
        .rows_affected()
            == 1)
    }

    /// INV-01-F: capture a verified outbox and schedule checkpoint in ONE
    /// SQLite read transaction. An invalid pending row or checkpoint aborts
    /// recovery; never treat corruption as a fresh first start.
    pub async fn load_inventory_schedule_recovery(
        &self,
        device_id: Uuid,
    ) -> Result<InventoryScheduleRecovery, StoreError> {
        let mut tx = self.pool.begin().await?;
        let pending = load_verified_pending(&mut tx, device_id).await?;
        let row: Option<(String, String, i64)> = sqlx::query_as(
            "SELECT device_id,state_json,generation \
             FROM inventory_schedule_checkpoint WHERE singleton=1",
        )
        .fetch_optional(&mut *tx)
        .await?;
        let ever_saved: i64 =
            sqlx::query_scalar("SELECT inventory_schedule_seen FROM agent_state WHERE singleton=1")
                .fetch_one(&mut *tx)
                .await?;
        if !matches!((ever_saved, row.is_some()), (0, false) | (1, true)) {
            // Do not reset a lost identity pause/backoff to first-start state.
            return Err(StoreError::InventoryConflict);
        }
        let (checkpoint, generation) = match row {
            Some((owner, json, generation)) => (
                Some(parse_inventory_schedule_checkpoint(
                    device_id, &owner, &json, generation,
                )?),
                generation,
            ),
            None => (None, 0),
        };
        tx.commit().await?;
        Ok(InventoryScheduleRecovery {
            checkpoint,
            generation,
            pending,
        })
    }

    /// Compare-and-swap checkpoint update. Generation 0 means no row yet;
    /// each successful write increments it. Reject stale writers, device
    /// swaps, tampered rows and attempts to silently clear security halts.
    /// This does NOT update inventory or authorize any upload.
    pub async fn save_inventory_schedule_checkpoint(
        &self,
        checkpoint: &InventoryScheduleCheckpoint,
        expected_generation: i64,
    ) -> Result<i64, StoreError> {
        checkpoint
            .validate(checkpoint.device_id)
            .map_err(|_| StoreError::InventoryConflict)?;
        if !(0..i64::MAX - 1).contains(&expected_generation) {
            return Err(StoreError::InventoryConflict);
        }
        let json = serde_json::to_string(checkpoint)?;
        let mut tx = self.pool.begin().await?;
        // A single transaction protects all checked state and the CAS write.
        let _pending = load_verified_pending(&mut tx, checkpoint.device_id).await?;
        let current: Option<(String, String, i64)> = sqlx::query_as(
            "SELECT device_id,state_json,generation \
             FROM inventory_schedule_checkpoint WHERE singleton=1",
        )
        .fetch_optional(&mut *tx)
        .await?;
        let ever_saved: i64 =
            sqlx::query_scalar("SELECT inventory_schedule_seen FROM agent_state WHERE singleton=1")
                .fetch_one(&mut *tx)
                .await?;
        if !matches!((ever_saved, current.is_some()), (0, false) | (1, true)) {
            return Err(StoreError::InventoryConflict);
        }
        let current_generation = match current {
            Some((owner, state, generation)) => {
                let previous = parse_inventory_schedule_checkpoint(
                    checkpoint.device_id,
                    &owner,
                    &state,
                    generation,
                )?;
                if previous.halted.is_some() && previous.halted != checkpoint.halted {
                    return Err(StoreError::InventoryConflict);
                }
                generation
            }
            None => 0,
        };
        if current_generation != expected_generation {
            return Err(StoreError::InventoryConflict);
        }
        let new_generation = expected_generation + 1;
        let affected = sqlx::query(
            "INSERT INTO inventory_schedule_checkpoint \
             (singleton,device_id,state_json,generation) VALUES(1,?,?,1) \
             ON CONFLICT(singleton) DO UPDATE SET \
             state_json=excluded.state_json,generation=inventory_schedule_checkpoint.generation+1 \
             WHERE inventory_schedule_checkpoint.device_id=excluded.device_id \
             AND inventory_schedule_checkpoint.generation=?",
        )
        .bind(checkpoint.device_id.to_string())
        .bind(json)
        .bind(expected_generation)
        .execute(&mut *tx)
        .await?
        .rows_affected();
        if affected != 1 {
            return Err(StoreError::InventoryConflict);
        }
        let marker_written =
            sqlx::query("UPDATE agent_state SET inventory_schedule_seen=1 WHERE singleton=1")
                .execute(&mut *tx)
                .await?
                .rows_affected();
        if marker_written != 1 {
            return Err(StoreError::InventoryConflict);
        }
        tx.commit().await?;
        Ok(new_generation)
    }

    /// Batch A3: read heartbeat attempt and "ever persisted" marker in the
    /// same SQLite transaction; missing/corrupted state must never reset a
    /// previous 401/403 pause, ambiguous request or replay quarantine.
    pub async fn load_heartbeat_schedule_recovery(
        &self,
        device_id: Uuid,
    ) -> Result<HeartbeatScheduleRecovery, StoreError> {
        if device_id.is_nil() {
            return Err(StoreError::HeartbeatConflict);
        }
        let mut tx = self.pool.begin().await?;
        verify_heartbeat_owner(&mut tx, device_id).await?;
        let current: Option<(String, String, i64)> = sqlx::query_as(
            "SELECT device_id,state_json,generation FROM heartbeat_schedule_checkpoint WHERE singleton=1",
        )
        .fetch_optional(&mut *tx)
        .await?;
        let seen: i64 =
            sqlx::query_scalar("SELECT heartbeat_schedule_seen FROM agent_state WHERE singleton=1")
                .fetch_one(&mut *tx)
                .await?;
        if !matches!((seen, current.is_some()), (0, false) | (1, true)) {
            return Err(StoreError::HeartbeatConflict);
        }
        let recovered = match current {
            Some((owner, json, generation)) => HeartbeatScheduleRecovery {
                checkpoint: Some(parse_heartbeat_checkpoint(
                    device_id, &owner, &json, generation,
                )?),
                generation,
            },
            None => HeartbeatScheduleRecovery {
                checkpoint: None,
                generation: 0,
            },
        };
        tx.commit().await?;
        Ok(recovered)
    }

    /// Every one-shot sender MUST persist its pending request UUID BEFORE
    /// networking. Only a caller holding a strict, matching authenticated
    /// ACK may transition pending -> acknowledged. No implicit unpause exists.
    /// CAS and all checks live in one SQLite transaction.
    pub async fn save_heartbeat_schedule_checkpoint(
        &self,
        checkpoint: &HeartbeatCheckpoint,
        expected_generation: i64,
    ) -> Result<i64, StoreError> {
        self.save_heartbeat_checkpoint_inner(checkpoint, expected_generation, None)
            .await
    }

    // Only the concrete reviewed one-shot coordinator may use this path.
    // The legacy public writer above still refuses every pinned store.
    pub(crate) async fn save_reviewed_heartbeat_checkpoint(
        &self,
        checkpoint: &HeartbeatCheckpoint,
        expected_generation: i64,
        pin: &HeartbeatCredentialPin,
        reviewer_sha256: &str,
    ) -> Result<i64, StoreError> {
        self.save_heartbeat_checkpoint_inner(
            checkpoint,
            expected_generation,
            Some((pin, reviewer_sha256)),
        )
        .await
    }

    pub(crate) async fn load_reviewed_heartbeat_pin(
        &self,
        device_id: Uuid,
        reviewer_sha256: &str,
    ) -> Result<HeartbeatCredentialPin, StoreError> {
        let mut tx = self.pool.begin().await?;
        verify_heartbeat_owner(&mut tx, device_id).await?;
        let pin = verify_reviewed_heartbeat_pin(&mut tx, device_id, reviewer_sha256).await?;
        tx.commit().await?;
        Ok(pin)
    }

    async fn save_heartbeat_checkpoint_inner(
        &self,
        checkpoint: &HeartbeatCheckpoint,
        expected_generation: i64,
        reviewed: Option<(&HeartbeatCredentialPin, &str)>,
    ) -> Result<i64, StoreError> {
        checkpoint
            .validate(checkpoint.device_id)
            .map_err(|_| StoreError::HeartbeatConflict)?;
        if !(0..i64::MAX - 1).contains(&expected_generation) {
            return Err(StoreError::HeartbeatConflict);
        }
        let json = serde_json::to_string(checkpoint)?;
        let mut tx = self.pool.begin().await?;
        verify_heartbeat_owner(&mut tx, checkpoint.device_id).await?;
        // Pin, reviewer audit and generation are checked inside the same
        // transaction as the checkpoint write. A stale legacy caller cannot
        // write after first pin installation; the reviewed path cannot
        // switch identity between durable pending and exact ACK.
        if let Some((expected_pin, reviewer_sha256)) = reviewed {
            let actual =
                verify_reviewed_heartbeat_pin(&mut tx, checkpoint.device_id, reviewer_sha256)
                    .await?;
            if actual != *expected_pin {
                return Err(StoreError::HeartbeatConflict);
            }
        } else {
            let pinned: (i64, i64) = sqlx::query_as(
                "SELECT heartbeat_credential_pin_seen, \
                 (SELECT COUNT(*) FROM heartbeat_credential_pin) FROM agent_state WHERE singleton=1",
            )
            .fetch_one(&mut *tx)
            .await?;
            if pinned.0 != 0 || pinned.1 != 0 {
                return Err(StoreError::HeartbeatConflict);
            }
        }
        let current: Option<(String, String, i64)> = sqlx::query_as(
            "SELECT device_id,state_json,generation FROM heartbeat_schedule_checkpoint WHERE singleton=1",
        )
        .fetch_optional(&mut *tx)
        .await?;
        let seen: i64 =
            sqlx::query_scalar("SELECT heartbeat_schedule_seen FROM agent_state WHERE singleton=1")
                .fetch_one(&mut *tx)
                .await?;
        if !matches!((seen, current.is_some()), (0, false) | (1, true)) {
            return Err(StoreError::HeartbeatConflict);
        }
        let generation = match current {
            Some((owner, state, generation)) => {
                let old =
                    parse_heartbeat_checkpoint(checkpoint.device_id, &owner, &state, generation)?;
                if !heartbeat_checkpoint_transition_valid(&old, checkpoint) {
                    return Err(StoreError::HeartbeatConflict);
                }
                generation
            }
            None => {
                // A first checkpoint must not forge a previous ACK or halt.
                if checkpoint.last_acknowledged_at.is_some() || checkpoint.halted.is_some() {
                    return Err(StoreError::HeartbeatConflict);
                }
                0
            }
        };
        if generation != expected_generation {
            return Err(StoreError::HeartbeatConflict);
        }
        let affected = sqlx::query(
            "INSERT INTO heartbeat_schedule_checkpoint \
             (singleton,device_id,state_json,generation) VALUES(1,?,?,1) \
             ON CONFLICT(singleton) DO UPDATE SET \
             state_json=excluded.state_json,generation=heartbeat_schedule_checkpoint.generation+1 \
             WHERE heartbeat_schedule_checkpoint.device_id=excluded.device_id \
             AND heartbeat_schedule_checkpoint.generation=?",
        )
        .bind(checkpoint.device_id.to_string())
        .bind(json)
        .bind(expected_generation)
        .execute(&mut *tx)
        .await?
        .rows_affected();
        if affected != 1 {
            return Err(StoreError::HeartbeatConflict);
        }
        let marked =
            sqlx::query("UPDATE agent_state SET heartbeat_schedule_seen=1 WHERE singleton=1")
                .execute(&mut *tx)
                .await?
                .rows_affected();
        if marked != 1 {
            return Err(StoreError::HeartbeatConflict);
        }
        tx.commit().await?;
        Ok(expected_generation + 1)
    }

    /// Fail-closed local pin recovery. Missing after prior persistence,
    /// wrong-device ownership and malformed storage are NOT unbound state.
    pub async fn load_heartbeat_credential_pin(
        &self,
        device_id: Uuid,
    ) -> Result<Option<HeartbeatCredentialPin>, StoreError> {
        if device_id.is_nil() {
            return Err(StoreError::HeartbeatConflict);
        }
        let mut tx = self.pool.begin().await?;
        verify_heartbeat_owner(&mut tx, device_id).await?;
        let row: Option<(String, String, String)> = sqlx::query_as(
            "SELECT device_id,credential_epoch_id,cert_sha256_fingerprint \
             FROM heartbeat_credential_pin WHERE singleton=1",
        )
        .fetch_optional(&mut *tx)
        .await?;
        let seen: i64 = sqlx::query_scalar(
            "SELECT heartbeat_credential_pin_seen FROM agent_state WHERE singleton=1",
        )
        .fetch_one(&mut *tx)
        .await?;
        if !matches!((seen, row.is_some()), (0, false) | (1, true)) {
            return Err(StoreError::HeartbeatConflict);
        }
        let recovered = match row {
            None => None,
            Some((owner, epoch, fingerprint)) => {
                if owner != device_id.to_string() {
                    return Err(StoreError::HeartbeatConflict);
                }
                let epoch = Uuid::parse_str(&epoch).map_err(|_| StoreError::HeartbeatConflict)?;
                Some(HeartbeatCredentialPin::new(device_id, epoch, &fingerprint)?)
            }
        };
        // A10: legacy direct provisioned pins do not become authorized
        // retroactively; audit consumption must match the immutable pin.
        let (used_seen, used_count): (i64, i64) = sqlx::query_as(
            "SELECT heartbeat_first_pin_review_seen, (SELECT COUNT(*) FROM heartbeat_first_pin_review_usage) \
             FROM agent_state WHERE singleton=1",
        )
        .fetch_one(&mut *tx)
        .await?;
        if !matches!((used_seen, used_count), (0, 0) | (1, 1))
            || (recovered.is_some() != (used_seen == 1))
        {
            return Err(StoreError::HeartbeatConflict);
        }
        if let Some(pin) = &recovered {
            let audit: Option<(String, String, String)> = sqlx::query_as(
                "SELECT device_id,credential_epoch_id,cert_sha256_fingerprint \
                 FROM heartbeat_first_pin_review_usage WHERE singleton=1",
            )
            .fetch_optional(&mut *tx)
            .await?;
            if audit
                != Some((
                    pin.device_id.to_string(),
                    pin.credential_epoch_id.to_string(),
                    pin.cert_sha256_fingerprint.clone(),
                ))
            {
                return Err(StoreError::HeartbeatConflict);
            }
        }
        tx.commit().await?;
        Ok(recovered)
    }

    /// Legacy entry-point is now deliberately fail-closed. A10 disallows
    /// ever installing a credential pin without atomically consuming a
    /// device-bound, signature-verified first-pin review. No test backdoor.
    pub async fn initialize_heartbeat_credential_pin(
        &self,
        _pin: &HeartbeatCredentialPin,
    ) -> Result<(), StoreError> {
        Err(StoreError::HeartbeatConflict)
    }

    /// Explicit OFFLINE first-pin review consumption. The supplied current
    /// epoch must have come from the separately authenticated TLS client;
    /// a caller-provided value alone is NOT TLS evidence or an authorized
    /// administrator approval. This function is NOT called by Agent runtime.
    ///
    /// One SQLite transaction verifies the pre-provisioned reviewer key,
    /// detached signature, no previous heartbeat/pin/review, and commits
    /// both audit record and immutable first pin. Crash/error rolls back
    /// BOTH. It cannot authorize old pending UUID recovery or rotation.
    pub async fn install_first_pin_with_offline_review(
        &self,
        review: &OfflineFirstPinReview,
        observed: &CurrentCredentialEpoch,
        now_unix: u64,
    ) -> Result<(), StoreError> {
        let pin = HeartbeatCredentialPin::new(
            observed.device_id,
            observed.credential_epoch_id,
            &observed.cert_sha256_fingerprint,
        )?;
        let mut tx = self.pool.begin().await?;
        verify_heartbeat_owner(&mut tx, pin.device_id).await?;
        let (key_seen, heartbeat_seen, pin_seen, review_seen): (i64, i64, i64, i64) =
            sqlx::query_as(
                "SELECT heartbeat_reviewer_public_key_seen, heartbeat_schedule_seen, \
                 heartbeat_credential_pin_seen, heartbeat_first_pin_review_seen \
                 FROM agent_state WHERE singleton=1",
            )
            .fetch_one(&mut *tx)
            .await?;
        let (key_rows, heartbeat_rows, pin_rows, review_rows): (i64, i64, i64, i64) =
            sqlx::query_as(
                "SELECT (SELECT COUNT(*) FROM heartbeat_reviewer_public_key_pin), \
                 (SELECT COUNT(*) FROM heartbeat_schedule_checkpoint), \
                 (SELECT COUNT(*) FROM heartbeat_credential_pin), \
                 (SELECT COUNT(*) FROM heartbeat_first_pin_review_usage)",
            )
            .fetch_one(&mut *tx)
            .await?;
        if key_seen != 1
            || key_rows != 1
            || heartbeat_seen != 0
            || heartbeat_rows != 0
            || pin_seen != 0
            || pin_rows != 0
            || review_seen != 0
            || review_rows != 0
        {
            return Err(StoreError::HeartbeatConflict);
        }
        let key_row: (String, Vec<u8>) = sqlx::query_as(
            "SELECT device_id,ed25519_public_key \
             FROM heartbeat_reviewer_public_key_pin WHERE singleton=1",
        )
        .fetch_one(&mut *tx)
        .await?;
        if key_row.0 != pin.device_id.to_string()
            || key_row.1.len() != 32
            || key_row.1.iter().all(|byte| *byte == 0)
        {
            return Err(StoreError::HeartbeatConflict);
        }
        inspect_offline_first_pin_review(review, observed, &key_row.1, now_unix)
            .map_err(|_| StoreError::HeartbeatConflict)?;
        // The unique review_id and device/epoch/DER fingerprint are consumed
        // in the same DB transaction as pin. A network GET or signature
        // observation ALONE never spends the review.
        let signature_digest = format!(
            "{:x}",
            Sha256::digest(
                hex::decode(&review.signature_hex).map_err(|_| StoreError::HeartbeatConflict)?
            )
        );
        let key_digest = format!("{:x}", Sha256::digest(&key_row.1));
        sqlx::query(
            "INSERT INTO heartbeat_first_pin_review_usage \
             (singleton,review_id,device_id,credential_epoch_id,cert_sha256_fingerprint, \
              reviewer_key_sha256,signature_sha256,applied_at_unix) \
             VALUES(1,?,?,?,?,?,?,?)",
        )
        .bind(review.review_id.to_string())
        .bind(pin.device_id.to_string())
        .bind(pin.credential_epoch_id.to_string())
        .bind(&pin.cert_sha256_fingerprint)
        .bind(key_digest)
        .bind(signature_digest)
        .bind(i64::try_from(now_unix).map_err(|_| StoreError::HeartbeatConflict)?)
        .execute(&mut *tx)
        .await?;
        sqlx::query(
            "INSERT INTO heartbeat_credential_pin \
             (singleton,device_id,credential_epoch_id,cert_sha256_fingerprint) VALUES (1,?,?,?)",
        )
        .bind(pin.device_id.to_string())
        .bind(pin.credential_epoch_id.to_string())
        .bind(&pin.cert_sha256_fingerprint)
        .execute(&mut *tx)
        .await?;
        let marked = sqlx::query(
            "UPDATE agent_state \
             SET heartbeat_first_pin_review_seen=1, heartbeat_credential_pin_seen=1 \
             WHERE singleton=1",
        )
        .execute(&mut *tx)
        .await?
        .rows_affected();
        if marked != 1 {
            return Err(StoreError::HeartbeatConflict);
        }
        tx.commit().await?;
        Ok(())
    }

    /// Explicit offline only. Installation before any heartbeat history or
    /// credential pin is one-way. This is a local continuity check, NOT
    /// proof of operator approval; no Agent runtime or issuer calls it.
    pub async fn initialize_offline_reviewer_public_key(
        &self,
        device_id: Uuid,
        public_key: &[u8],
    ) -> Result<(), StoreError> {
        if device_id.is_nil() || public_key.len() != 32 || public_key.iter().all(|byte| *byte == 0)
        {
            return Err(StoreError::HeartbeatConflict);
        }
        let mut tx = self.pool.begin().await?;
        verify_heartbeat_owner(&mut tx, device_id).await?;
        let (key_seen, heartbeat_seen, pin_seen): (i64, i64, i64) = sqlx::query_as(
            "SELECT heartbeat_reviewer_public_key_seen, heartbeat_schedule_seen, heartbeat_credential_pin_seen \
             FROM agent_state WHERE singleton=1",
        )
        .fetch_one(&mut *tx)
        .await?;
        let current_keys: i64 =
            sqlx::query_scalar("SELECT COUNT(*) FROM heartbeat_reviewer_public_key_pin")
                .fetch_one(&mut *tx)
                .await?;
        let old_heartbeats: i64 =
            sqlx::query_scalar("SELECT COUNT(*) FROM heartbeat_schedule_checkpoint")
                .fetch_one(&mut *tx)
                .await?;
        let old_pins: i64 = sqlx::query_scalar("SELECT COUNT(*) FROM heartbeat_credential_pin")
            .fetch_one(&mut *tx)
            .await?;
        if key_seen != 0
            || heartbeat_seen != 0
            || pin_seen != 0
            || current_keys != 0
            || old_heartbeats != 0
            || old_pins != 0
        {
            return Err(StoreError::HeartbeatConflict);
        }
        sqlx::query(
            "INSERT INTO heartbeat_reviewer_public_key_pin(singleton,device_id,ed25519_public_key) VALUES(1,?,?)",
        )
        .bind(device_id.to_string())
        .bind(public_key)
        .execute(&mut *tx)
        .await?;
        let marked = sqlx::query(
            "UPDATE agent_state SET heartbeat_reviewer_public_key_seen=1 WHERE singleton=1",
        )
        .execute(&mut *tx)
        .await?
        .rows_affected();
        if marked != 1 {
            return Err(StoreError::HeartbeatConflict);
        }
        tx.commit().await?;
        Ok(())
    }

    /// Detect key deletion, corruption and cross-device reuse; missing after
    /// prior persistence MUST NOT look like never-enrolled state.
    pub async fn load_offline_reviewer_public_key(
        &self,
        device_id: Uuid,
    ) -> Result<Option<[u8; 32]>, StoreError> {
        if device_id.is_nil() {
            return Err(StoreError::HeartbeatConflict);
        }
        let mut tx = self.pool.begin().await?;
        verify_heartbeat_owner(&mut tx, device_id).await?;
        let row: Option<(String, Vec<u8>)> = sqlx::query_as(
            "SELECT device_id,ed25519_public_key FROM heartbeat_reviewer_public_key_pin WHERE singleton=1",
        )
        .fetch_optional(&mut *tx)
        .await?;
        let seen: i64 = sqlx::query_scalar(
            "SELECT heartbeat_reviewer_public_key_seen FROM agent_state WHERE singleton=1",
        )
        .fetch_one(&mut *tx)
        .await?;
        if !matches!((seen, row.is_some()), (0, false) | (1, true)) {
            return Err(StoreError::HeartbeatConflict);
        }
        let recovered = match row {
            None => None,
            Some((owner, bytes)) => {
                if owner != device_id.to_string()
                    || bytes.len() != 32
                    || bytes.iter().all(|byte| *byte == 0)
                {
                    return Err(StoreError::HeartbeatConflict);
                }
                let mut public_key = [0u8; 32];
                public_key.copy_from_slice(&bytes);
                Some(public_key)
            }
        };
        tx.commit().await?;
        Ok(recovered)
    }

    pub async fn settings(&self) -> Result<(String, i64, i64), StoreError> {
        let journal: String = sqlx::query_scalar("PRAGMA journal_mode")
            .fetch_one(&self.pool)
            .await?;
        let sync: i64 = sqlx::query_scalar("PRAGMA synchronous")
            .fetch_one(&self.pool)
            .await?;
        let keys: i64 = sqlx::query_scalar("PRAGMA foreign_keys")
            .fetch_one(&self.pool)
            .await?;
        Ok((journal, sync, keys))
    }

    pub async fn close(self) {
        self.pool.close().await;
    }
}

// Every development read/write rejects formal or legacy state, including
// erased rows with a surviving seen marker. All checks share the transaction.
async fn local_development_state(
    tx: &mut sqlx::Transaction<'_, sqlx::Sqlite>,
    device_id: Uuid,
    ca_sha256: &str,
) -> Result<Option<(HeartbeatCredentialPin, HeartbeatCheckpoint, i64)>, StoreError> {
    if device_id.is_nil()
        || ca_sha256.len() != 64
        || !ca_sha256
            .bytes()
            .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
    {
        return Err(StoreError::HeartbeatConflict);
    }
    verify_heartbeat_owner(tx, device_id).await?;
    let owner: Option<String> =
        sqlx::query_scalar("SELECT device_id FROM inventory_latest_state WHERE singleton=1")
            .fetch_optional(&mut **tx)
            .await?;
    if owner.as_deref() != Some(device_id.to_string().as_str()) {
        return Err(StoreError::HeartbeatConflict);
    }
    let (formal, seen): (i64, i64) = sqlx::query_as(
        "SELECT heartbeat_schedule_seen + heartbeat_credential_pin_seen + \
         heartbeat_reviewer_public_key_seen + heartbeat_first_pin_review_seen + \
         (SELECT count(*) FROM heartbeat_schedule_checkpoint) + \
         (SELECT count(*) FROM heartbeat_credential_pin) + \
         (SELECT count(*) FROM heartbeat_reviewer_public_key_pin) + \
         (SELECT count(*) FROM heartbeat_first_pin_review_usage), local_development_heartbeat_seen \
         FROM agent_state WHERE singleton=1",
    )
    .fetch_one(&mut **tx)
    .await?;
    let row: Option<(String, String, String, String, String, i64)> = sqlx::query_as(
        "SELECT device_id,credential_epoch_id,cert_sha256_fingerprint,ca_sha256,state_json,generation \
         FROM local_development_heartbeat WHERE singleton=1",
    )
    .fetch_optional(&mut **tx)
    .await?;
    if formal != 0 || !matches!((seen, row.is_some()), (0, false) | (1, true)) {
        return Err(StoreError::HeartbeatConflict);
    }
    let Some((owner, epoch, fingerprint, saved_ca, json, generation)) = row else {
        return Ok(None);
    };
    if saved_ca != ca_sha256 {
        return Err(StoreError::HeartbeatConflict);
    }
    let epoch = Uuid::parse_str(&epoch).map_err(|_| StoreError::HeartbeatConflict)?;
    let pin = HeartbeatCredentialPin::new(device_id, epoch, &fingerprint)?;
    let checkpoint = parse_heartbeat_checkpoint(device_id, &owner, &json, generation)?;
    Ok(Some((pin, checkpoint, generation)))
}

// Local continuity only: the caller must separately obtain the approved
// reviewer digest. SQLite cannot establish independent key custody.
async fn verify_reviewed_heartbeat_pin(
    tx: &mut sqlx::Transaction<'_, sqlx::Sqlite>,
    device_id: Uuid,
    reviewer_sha256: &str,
) -> Result<HeartbeatCredentialPin, StoreError> {
    if device_id.is_nil()
        || reviewer_sha256.len() != 64
        || !reviewer_sha256
            .bytes()
            .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
    {
        return Err(StoreError::HeartbeatConflict);
    }
    let markers: (i64, i64, i64) = sqlx::query_as(
        "SELECT heartbeat_credential_pin_seen, heartbeat_first_pin_review_seen, \
         heartbeat_reviewer_public_key_seen FROM agent_state WHERE singleton=1",
    )
    .fetch_one(&mut **tx)
    .await?;
    if markers != (1, 1, 1) {
        return Err(StoreError::HeartbeatConflict);
    }
    let row: Option<(String, String, Vec<u8>, String)> = sqlx::query_as(
        "SELECT p.credential_epoch_id,p.cert_sha256_fingerprint,k.ed25519_public_key, \
         a.reviewer_key_sha256 FROM heartbeat_credential_pin p \
         JOIN heartbeat_first_pin_review_usage a ON a.singleton=p.singleton \
           AND a.device_id=p.device_id AND a.credential_epoch_id=p.credential_epoch_id \
           AND a.cert_sha256_fingerprint=p.cert_sha256_fingerprint \
         JOIN heartbeat_reviewer_public_key_pin k ON k.singleton=p.singleton \
           AND k.device_id=p.device_id WHERE p.singleton=1 AND p.device_id=?",
    )
    .bind(device_id.to_string())
    .fetch_optional(&mut **tx)
    .await?;
    let (epoch, fingerprint, key, audited_digest) = row.ok_or(StoreError::HeartbeatConflict)?;
    if key.len() != 32
        || key.iter().all(|b| *b == 0)
        || audited_digest != reviewer_sha256
        || format!("{:x}", Sha256::digest(&key)) != reviewer_sha256
    {
        return Err(StoreError::HeartbeatConflict);
    }
    let epoch = Uuid::parse_str(&epoch).map_err(|_| StoreError::HeartbeatConflict)?;
    HeartbeatCredentialPin::new(device_id, epoch, &fingerprint)
}

fn parse_heartbeat_checkpoint(
    device_id: Uuid,
    owner: &str,
    json: &str,
    generation: i64,
) -> Result<HeartbeatCheckpoint, StoreError> {
    if owner != device_id.to_string() || !(1..i64::MAX).contains(&generation) {
        return Err(StoreError::HeartbeatConflict);
    }
    let checkpoint: HeartbeatCheckpoint =
        serde_json::from_str(json).map_err(|_| StoreError::HeartbeatConflict)?;
    checkpoint
        .validate(device_id)
        .map_err(|_| StoreError::HeartbeatConflict)?;
    Ok(checkpoint)
}

fn heartbeat_checkpoint_transition_valid(
    old: &HeartbeatCheckpoint,
    new: &HeartbeatCheckpoint,
) -> bool {
    if old.device_id != new.device_id
        || old.halted.is_some() && old.halted != new.halted
        || old
            .last_acknowledged_at
            .is_some_and(|prior| new.last_acknowledged_at.is_none_or(|next| next < prior))
    {
        return false;
    }
    match (old.pending_request_id, new.pending_request_id) {
        (None, None) => {
            old.last_acknowledged_at == new.last_acknowledged_at && new.halted.is_none()
        }
        (None, Some(_)) => {
            old.halted.is_none()
                && new.halted.is_none()
                && old.last_acknowledged_at == new.last_acknowledged_at
        }
        (Some(previous), Some(next)) => {
            previous == next && old.last_acknowledged_at == new.last_acknowledged_at
        }
        (Some(_), None) => {
            old.halted.is_none()
                && new.halted.is_none()
                && new.last_acknowledged_at.is_some_and(|current| {
                    old.last_acknowledged_at.is_none_or(|prior| current > prior)
                })
        }
    }
}

/// Heartbeat, inventory and their checkpoints may not cohabit a SQLite DB
/// under different device IDs. Reads are transaction-bound with the CAS.
async fn verify_heartbeat_owner(
    tx: &mut sqlx::Transaction<'_, sqlx::Sqlite>,
    device_id: Uuid,
) -> Result<(), StoreError> {
    let inventory_owner: Option<String> =
        sqlx::query_scalar("SELECT device_id FROM inventory_latest_state WHERE singleton=1")
            .fetch_optional(&mut **tx)
            .await?;
    let schedule_owner: Option<String> =
        sqlx::query_scalar("SELECT device_id FROM inventory_schedule_checkpoint WHERE singleton=1")
            .fetch_optional(&mut **tx)
            .await?;
    if inventory_owner.is_some_and(|owner| owner != device_id.to_string())
        || schedule_owner.is_some_and(|owner| owner != device_id.to_string())
    {
        return Err(StoreError::HeartbeatConflict);
    }
    Ok(())
}

fn parse_inventory_schedule_checkpoint(
    expected_device: Uuid,
    owner: &str,
    json: &str,
    generation: i64,
) -> Result<InventoryScheduleCheckpoint, StoreError> {
    if owner != expected_device.to_string() || !(1..i64::MAX).contains(&generation) {
        return Err(StoreError::InventoryConflict);
    }
    let checkpoint: InventoryScheduleCheckpoint =
        serde_json::from_str(json).map_err(|_| StoreError::InventoryConflict)?;
    checkpoint
        .validate(expected_device)
        .map_err(|_| StoreError::InventoryConflict)?;
    Ok(checkpoint)
}

/// SHA-256 detects accidental corruption; it is not a cryptographic MAC.
/// OS SQLite file custody and server-authenticated transport remain separate.
type LatestInventoryRow = (String, String, i64, String);
type PendingInventoryRow = (String, i64, String, String);
type InventoryRows = (Option<LatestInventoryRow>, Option<PendingInventoryRow>);

// Fetch both singleton rows in one SQLite statement in the caller's existing
// transaction. The constant anchor keeps an orphan pending row observable;
// an inner join (or a latest-only left join) would hide that invalid state.
async fn read_inventory_rows(
    tx: &mut sqlx::Transaction<'_, sqlx::Sqlite>,
) -> Result<InventoryRows, StoreError> {
    let row = sqlx::query(
        "SELECT l.singleton,l.device_id,l.snapshot_id,l.inventory_revision,l.semantic_digest, \
                p.singleton,p.snapshot_id,p.inventory_revision,p.body_json,p.content_digest \
         FROM (SELECT 1 AS singleton) AS anchor \
         LEFT JOIN inventory_latest_state AS l ON l.singleton=anchor.singleton \
         LEFT JOIN inventory_pending AS p ON p.singleton=anchor.singleton",
    )
    .fetch_one(&mut **tx)
    .await?;
    let latest = if row.try_get::<Option<i64>, _>(0)?.is_some() {
        Some((
            row.try_get(1)?,
            row.try_get(2)?,
            row.try_get(3)?,
            row.try_get(4)?,
        ))
    } else {
        None
    };
    let pending = if row.try_get::<Option<i64>, _>(5)?.is_some() {
        Some((
            row.try_get(6)?,
            row.try_get(7)?,
            row.try_get(8)?,
            row.try_get(9)?,
        ))
    } else {
        None
    };
    Ok((latest, pending))
}

async fn load_verified_pending(
    tx: &mut sqlx::Transaction<'_, sqlx::Sqlite>,
    device_id: Uuid,
) -> Result<Option<PendingInventory>, StoreError> {
    if device_id.is_nil() {
        return Err(StoreError::InventoryConflict);
    }
    let (latest, pending) = read_inventory_rows(tx).await?;
    match (latest, pending) {
        (None, None) => Ok(None),
        (None, Some(_)) => Err(StoreError::InventoryConflict),
        (Some((owner, _, _, _)), _) if owner != device_id.to_string() => {
            Err(StoreError::InventoryConflict)
        }
        (Some(_), None) => Ok(None),
        (
            Some((_, id, revision, semantic_digest)),
            Some((pending_id, pending_rev, body, digest)),
        ) => Ok(Some(verify_typed_pending(
            device_id,
            (&id, revision, &semantic_digest),
            (&pending_id, pending_rev, body, &digest),
        )?)),
    }
}

fn verify_typed_pending(
    device_id: Uuid,
    latest: (&str, i64, &str),
    queued: (&str, i64, String, &str),
) -> Result<PendingInventory, StoreError> {
    let (last_id, last_revision, semantic_digest) = latest;
    let (id, revision, body_json, stored_digest) = queued;
    if device_id.is_nil()
        || revision < 1
        || last_revision != revision
        || last_id != id
        || body_json.is_empty()
        || body_json.len() > 128 * 1024
        || stored_digest != format!("{:x}", Sha256::digest(body_json.as_bytes()))
    {
        return Err(StoreError::InventoryConflict);
    }
    let parsed: InventorySnapshot =
        serde_json::from_str(&body_json).map_err(|_| StoreError::InventoryConflict)?;
    if parsed.schema_version != 1
        || parsed.device_id != device_id
        || parsed.snapshot_id.to_string() != id
        || parsed.inventory_revision != revision as u64
    {
        return Err(StoreError::InventoryConflict);
    }
    // Require canonical whitelist content, even if the stored SHA-256
    // itself was altered. Reject unapproved additional JSON fields.
    let normalized = InventorySnapshot::from_raw(
        parsed.device_id,
        parsed.snapshot_id,
        parsed.inventory_revision,
        parsed.observed_at.clone(),
        RawInventory {
            hardware: parsed.hardware.clone(),
            os: parsed.os.clone(),
            interfaces: parsed.interfaces.clone(),
            volumes: parsed.volumes.clone(),
            capabilities: parsed.capabilities.clone(),
        },
    )
    .map_err(|_| StoreError::InventoryConflict)?;
    if normalized != parsed {
        return Err(StoreError::InventoryConflict);
    }
    let semantics = serde_json::to_vec(&(
        &parsed.device_id,
        &parsed.hardware,
        &parsed.os,
        &parsed.interfaces,
        &parsed.volumes,
        &parsed.capabilities,
    ))
    .map_err(|_| StoreError::InventoryConflict)?;
    if semantic_digest != format!("{:x}", Sha256::digest(&semantics)) {
        return Err(StoreError::InventoryConflict);
    }
    Ok(PendingInventory {
        snapshot_id: parsed.snapshot_id,
        revision,
        body_json,
    })
}

fn parse_batch_rows(rows: Vec<sqlx::sqlite::SqliteRow>) -> Result<Vec<PendingEvent>, StoreError> {
    let mut bytes = 0_usize;
    let mut selected = Vec::with_capacity(rows.len());
    for row in rows {
        let length: i64 = row.try_get("bytes")?;
        // Reserve room for up to 100 JSON envelope headers; Reqwest's
        // complete serialized request must still fit the 512 KiB wire cap.
        if length < 1 || bytes + length as usize > 480 * 1024 {
            break;
        }
        bytes += length as usize;
        let uuid: String = row.try_get("event_id")?;
        selected.push(PendingEvent {
            event_id: Uuid::parse_str(&uuid).map_err(|_| StoreError::InvalidFixture)?,
            sequence: row.try_get("device_sequence")?,
            policy_version: row.try_get("policy_version")?,
            occurred_at_utc: row.try_get("occurred_at_utc")?,
            payload_json: row.try_get("payload_json")?,
            content_digest: row.try_get("content_digest")?,
        });
    }
    Ok(selected)
}

async fn verify_local_event_owner(
    tx: &mut sqlx::Transaction<'_, sqlx::Sqlite>,
    pin: &HeartbeatCredentialPin,
    ca_sha256: &str,
) -> Result<(), StoreError> {
    let (saved, checkpoint, _) = local_development_state(tx, pin.device_id, ca_sha256)
        .await?
        .ok_or(StoreError::BatchConflict)?;
    if saved != *pin
        || checkpoint.last_acknowledged_at.is_none()
        || checkpoint.pending_request_id.is_some()
        || checkpoint.halted.is_some()
    {
        return Err(StoreError::BatchConflict);
    }
    Ok(())
}

async fn verify_event_mode(
    tx: &mut sqlx::Transaction<'_, sqlx::Sqlite>,
    owner: EventOwner<'_>,
) -> Result<(), StoreError> {
    let mode: (i64, i64) = sqlx::query_as(
        "SELECT event_delivery_mode,event_delivery_halted FROM agent_state WHERE singleton=1",
    )
    .fetch_one(&mut **tx)
    .await?;
    match (mode, owner) {
        ((0, 0), None) => Ok(()),
        ((1, 0), Some((pin, ca))) => verify_local_event_owner(tx, pin, ca).await,
        _ => Err(StoreError::BatchConflict),
    }
}

fn event_fingerprint(events: &[PendingEvent], owner: EventOwner<'_>) -> String {
    let Some((pin, ca)) = owner else {
        // Preserve the historical synthetic batch fingerprint exactly.
        return fingerprint(events);
    };
    let mut hash = Sha256::new();
    hash.update(b"lanveriq-operational-gap-v1");
    hash.update(pin.device_id.as_bytes());
    hash.update(pin.credential_epoch_id.as_bytes());
    hash.update(pin.cert_sha256_fingerprint.as_bytes());
    hash.update(ca.as_bytes());
    for item in events {
        hash.update(item.sequence.to_be_bytes());
        hash.update(item.event_id.as_bytes());
        hash.update(item.policy_version.to_be_bytes());
        hash.update((item.occurred_at_utc.len() as u64).to_be_bytes());
        hash.update(item.occurred_at_utc.as_bytes());
        hash.update(item.content_digest.as_bytes());
    }
    format!("{:x}", hash.finalize())
}

fn fingerprint(events: &[PendingEvent]) -> String {
    let mut hash = Sha256::new();
    for item in events {
        hash.update(item.sequence.to_be_bytes());
        hash.update(item.event_id.as_bytes());
        hash.update(item.content_digest.as_bytes());
    }
    format!("{:x}", hash.finalize())
}

fn is_patched_sqlite(version: &str) -> bool {
    let parts: Option<Vec<u32>> = version.split('.').map(|v| v.parse::<u32>().ok()).collect();
    let Some(parts) = parts else {
        return false;
    };
    if parts.len() != 3 {
        return false;
    }
    (parts[0], parts[1], parts[2]) >= (3, 51, 3) && parts[1] != 52
}

#[cfg(test)]
mod tests {
    use super::*;
    async fn operational_fixture(store: &OutboxStore) -> HeartbeatCredentialPin {
        let device = Uuid::now_v7();
        let pin = HeartbeatCredentialPin::new(device, Uuid::now_v7(), &"a".repeat(64)).unwrap();
        sqlx::query(
            "INSERT INTO inventory_latest_state \
             (singleton,device_id,snapshot_id,inventory_revision,semantic_digest) VALUES(1,?,?,1,?)",
        )
        .bind(device.to_string())
        .bind(Uuid::now_v7().to_string())
        .bind("c".repeat(64))
        .execute(&store.pool)
        .await
        .unwrap();
        let mut checkpoint = HeartbeatCheckpoint::initial(device).unwrap();
        let request = Uuid::now_v7();
        checkpoint.begin(true, 100, 30, request).unwrap();
        let ca = "b".repeat(64);
        store
            .save_local_development_heartbeat(&pin, &ca, &checkpoint, 0)
            .await
            .unwrap();
        checkpoint
            .finish(
                request,
                101,
                crate::transport::DeliveryDisposition::Accepted,
            )
            .unwrap();
        store
            .save_local_development_heartbeat(&pin, &ca, &checkpoint, 1)
            .await
            .unwrap();
        pin
    }

    fn operational_gap() -> OperationalGap {
        OperationalGap {
            event_id: Uuid::now_v7(),
            occurred_at_utc: "2026-10-31T00:00:02Z".into(),
            policy_version: 1,
            range_start: "2026-10-31T00:00:00Z".into(),
            range_end: "2026-10-31T00:00:01Z".into(),
        }
    }

    #[tokio::test]
    async fn operational_batch_is_bound_and_exact_across_restart() {
        let dir = tempfile::tempdir().unwrap();
        let path = dir.path().join("operational.sqlite");
        let store = OutboxStore::open(&path).await.unwrap();
        let pin = operational_fixture(&store).await;
        let ca = "b".repeat(64);
        let gap = operational_gap();
        assert!(store.append_operational_gap(&pin, &ca, &gap).await.is_err());
        assert!(
            store
                .enable_local_operational_events(&pin, &ca, false)
                .await
                .is_err()
        );
        store
            .enable_local_operational_events(&pin, &ca, true)
            .await
            .unwrap();
        assert_eq!(
            store.append_operational_gap(&pin, &ca, &gap).await.unwrap(),
            1
        );
        let first = store
            .prepare_operational_batch(&pin, &ca)
            .await
            .unwrap()
            .unwrap();
        assert!(store.prepare_synthetic_batch().await.is_err());
        let legacy = SyntheticEvent {
            event_id: Uuid::now_v7(),
            occurred_at_utc: gap.occurred_at_utc.clone(),
            policy_version: 1,
            payload: serde_json::json!({"synthetic": true}),
            cursor: vec![1],
        };
        assert!(store.append_synthetic(&legacy).await.is_err());
        assert_eq!(store.gap_count().await.unwrap(), 0);
        assert!(store.cursor().await.unwrap().is_none());
        assert!(store.acknowledge(&[1]).await.is_err());
        assert!(store.acknowledge_prepared(&first).await.is_err());
        let mut wrong = pin.clone();
        wrong.cert_sha256_fingerprint = "d".repeat(64);
        assert!(store.prepare_operational_batch(&wrong, &ca).await.is_err());
        store
            .append_operational_gap(&pin, &ca, &operational_gap())
            .await
            .unwrap();
        store.close().await;
        let reopened = OutboxStore::open(&path).await.unwrap();
        let retry = reopened
            .prepare_operational_batch(&pin, &ca)
            .await
            .unwrap()
            .unwrap();
        assert_eq!(first.batch_id, retry.batch_id);
        assert_eq!(first.events, retry.events);
        let mut changed = retry.clone();
        changed.events[0].policy_version = 2;
        assert!(
            reopened
                .acknowledge_operational_batch(&changed, &pin, &ca)
                .await
                .is_err()
        );
        reopened
            .acknowledge_operational_batch(&retry, &pin, &ca)
            .await
            .unwrap();
        let next = reopened
            .prepare_operational_batch(&pin, &ca)
            .await
            .unwrap()
            .unwrap();
        assert_ne!(first.batch_id, next.batch_id);
        assert_eq!(next.events[0].sequence, 2);
        reopened.halt_operational_batch(&pin, &ca).await.unwrap();
        reopened.close().await;
        let halted = OutboxStore::open(&path).await.unwrap();
        assert!(halted.prepare_operational_batch(&pin, &ca).await.is_err());
        assert!(
            halted
                .enable_local_operational_events(&pin, &ca, true)
                .await
                .is_err()
        );
        assert_eq!(
            halted.synthetic_queue_status().await.unwrap().event_count,
            1
        );
    }

    #[tokio::test]
    async fn retired_source_queue_cannot_be_rebound_or_acked_by_new_identity() {
        let dir = tempfile::tempdir().unwrap();
        let source_path = dir.path().join("source.sqlite");
        let target_path = dir.path().join("target.sqlite");
        let source = OutboxStore::open(&source_path).await.unwrap();
        let target = OutboxStore::open(&target_path).await.unwrap();
        let old_pin = operational_fixture(&source).await;
        let new_pin = operational_fixture(&target).await;
        let ca = "b".repeat(64);
        assert_ne!(old_pin.device_id, new_pin.device_id);
        assert_ne!(old_pin.credential_epoch_id, new_pin.credential_epoch_id);
        // Identical event IDs/payloads and local sequence values are intentional:
        // only the owner/epoch, persisted batch identity and exact membership
        // can distinguish these independent queues. No real identities are used.
        let gap = operational_gap();
        for (db, pin) in [(&source, &old_pin), (&target, &new_pin)] {
            db.enable_local_operational_events(pin, &ca, true)
                .await
                .unwrap();
            assert_eq!(db.append_operational_gap(pin, &ca, &gap).await.unwrap(), 1);
        }
        let old = source
            .prepare_operational_batch(&old_pin, &ca)
            .await
            .unwrap()
            .unwrap();
        let new = target
            .prepare_operational_batch(&new_pin, &ca)
            .await
            .unwrap()
            .unwrap();
        assert_eq!(old.events, new.events);
        assert_ne!(old.batch_id, new.batch_id);
        assert!(
            source
                .prepare_operational_batch(&new_pin, &ca)
                .await
                .is_err()
        );
        assert!(
            source
                .enable_local_operational_events(&new_pin, &ca, true)
                .await
                .is_err()
        );
        assert!(
            target
                .acknowledge_operational_batch(&old, &new_pin, &ca)
                .await
                .is_err()
        );
        assert!(
            source
                .acknowledge_operational_batch(&new, &old_pin, &ca)
                .await
                .is_err()
        );
        assert!(
            source
                .acknowledge_operational_batch(&old, &new_pin, &ca)
                .await
                .is_err()
        );
        // Simulate the existing transport's identity-refusal disposition;
        // this is not a real server call or a migration/recovery command.
        source.halt_operational_batch(&old_pin, &ca).await.unwrap();
        source.close().await;
        target.close().await;
        let source = OutboxStore::open(&source_path).await.unwrap();
        let target = OutboxStore::open(&target_path).await.unwrap();
        assert!(
            source
                .prepare_operational_batch(&old_pin, &ca)
                .await
                .is_err()
        );
        assert!(
            source
                .prepare_operational_batch(&new_pin, &ca)
                .await
                .is_err()
        );
        assert!(
            source
                .acknowledge_operational_batch(&old, &old_pin, &ca)
                .await
                .is_err()
        );
        assert!(
            source
                .enable_local_operational_events(&old_pin, &ca, true)
                .await
                .is_err()
        );
        let recovered = target
            .prepare_operational_batch(&new_pin, &ca)
            .await
            .unwrap()
            .unwrap();
        assert_eq!(recovered.batch_id, new.batch_id);
        assert_eq!(recovered.events, new.events);
        target
            .acknowledge_operational_batch(&recovered, &new_pin, &ca)
            .await
            .unwrap();
        assert_eq!(
            target.synthetic_queue_status().await.unwrap().event_count,
            0
        );
        assert_eq!(
            source.synthetic_queue_status().await.unwrap().event_count,
            1
        );
        assert_eq!(source.next_sequence().await.unwrap(), 2);
        let retained: String = sqlx::query_scalar("SELECT batch_id FROM upload_batches")
            .fetch_one(&source.pool)
            .await
            .unwrap();
        assert_eq!(retained, old.batch_id.to_string());
        // The public synthetic read must also refuse a halted operational
        // queue. Only the test's private SQL inspection verifies retention.
        assert!(source.pending_batch().await.is_err());
        let rows = sqlx::query(
            "SELECT event_id,device_sequence,policy_version,occurred_at_utc,payload_json,content_digest,bytes \
             FROM outbox_events ORDER BY device_sequence LIMIT 100",
        )
        .fetch_all(&source.pool)
        .await
        .unwrap();
        assert_eq!(parse_batch_rows(rows).unwrap(), old.events);
    }

    #[tokio::test]
    async fn old_synthetic_history_cannot_be_rebound_or_relabelled() {
        let dir = tempfile::tempdir().unwrap();
        let store = OutboxStore::open(&dir.path().join("old.sqlite"))
            .await
            .unwrap();
        let pin = operational_fixture(&store).await;
        let event = SyntheticEvent {
            event_id: Uuid::now_v7(),
            occurred_at_utc: "2026-10-31T00:00:00Z".into(),
            policy_version: 1,
            payload: serde_json::json!({"synthetic": true}),
            cursor: vec![1],
        };
        store.append_synthetic(&event).await.unwrap();
        assert!(
            sqlx::query(
                "UPDATE outbox_events SET source='agent_transport',event_type='collection_gap'"
            )
            .execute(&store.pool)
            .await
            .is_err()
        );
        store.acknowledge(&[1]).await.unwrap();
        assert!(
            store
                .enable_local_operational_events(&pin, &"b".repeat(64), true)
                .await
                .is_err()
        );
        assert_eq!(store.next_sequence().await.unwrap(), 2);
    }

    #[tokio::test]
    async fn exact_network_ack_cannot_delete_changed_or_replaced_batch() {
        let dir = tempfile::tempdir().unwrap();
        let store = OutboxStore::open(&dir.path().join("exact-ack.sqlite"))
            .await
            .unwrap();
        let mut event = SyntheticEvent {
            event_id: Uuid::now_v7(),
            occurred_at_utc: "2026-10-31T00:00:00Z".into(),
            policy_version: 1,
            payload: serde_json::json!({"synthetic": true}),
            cursor: vec![1],
        };
        store.append_synthetic(&event).await.unwrap();
        let first = store.prepare_synthetic_batch().await.unwrap().unwrap();
        event.event_id = Uuid::now_v7();
        store.append_synthetic(&event).await.unwrap();
        let mut changed = first.clone();
        changed.events[0].policy_version = 2;
        assert!(matches!(
            store.acknowledge_prepared(&changed).await,
            Err(StoreError::BatchConflict)
        ));
        assert_eq!(store.pending_batch().await.unwrap().len(), 2);
        store.acknowledge_prepared(&first).await.unwrap();
        let second = store.prepare_synthetic_batch().await.unwrap().unwrap();
        assert_ne!(first.batch_id, second.batch_id);
        assert!(matches!(
            store.acknowledge_prepared(&first).await,
            Err(StoreError::BatchConflict)
        ));
        let retained = store.prepare_synthetic_batch().await.unwrap().unwrap();
        assert_eq!(retained.batch_id, second.batch_id);
        assert_eq!(retained.events, second.events);
        store.acknowledge_prepared(&second).await.unwrap();
        assert!(store.pending_batch().await.unwrap().is_empty());
    }

    #[tokio::test]
    async fn failed_cursor_write_rolls_back_event_and_sequence() {
        let dir = tempfile::tempdir().unwrap();
        let store = OutboxStore::open(&dir.path().join("rollback.sqlite"))
            .await
            .unwrap();
        sqlx::query(
            "CREATE TRIGGER fail_cursor BEFORE INSERT ON collector_cursors \
             BEGIN SELECT RAISE(ABORT, 'synthetic cursor failure'); END",
        )
        .execute(&store.pool)
        .await
        .unwrap();
        let event = SyntheticEvent {
            event_id: Uuid::now_v7(),
            occurred_at_utc: "2026-10-31T00:00:00Z".into(),
            policy_version: 1,
            payload: serde_json::json!({"synthetic": true}),
            cursor: vec![1],
        };
        assert!(matches!(
            store.append_synthetic(&event).await,
            Err(StoreError::Database(_))
        ));
        assert_eq!(store.next_sequence().await.unwrap(), 1);
        assert!(store.pending_batch().await.unwrap().is_empty());
        assert!(store.cursor().await.unwrap().is_none());
        sqlx::query("DROP TRIGGER fail_cursor")
            .execute(&store.pool)
            .await
            .unwrap();
        assert_eq!(store.append_synthetic(&event).await.unwrap(), 1);
    }

    // Explicit Release benchmark; ordinary L1 does not repeat this workload.
    #[tokio::test]
    #[ignore = "hosted synthetic outbox performance baseline"]
    async fn synthetic_outbox_load_baseline() {
        use std::time::Instant;

        fn report(round: usize, phase: &str, samples: &mut [u128]) {
            samples.sort_unstable();
            let rank = |percent: usize| samples[(samples.len() * percent).div_ceil(100) - 1];
            println!(
                "PF07_OUTBOX round={round} phase={phase} samples={} p50_us={} p95_us={} p99_us={}",
                samples.len(),
                rank(50),
                rank(95),
                rank(99)
            );
        }

        for round in 1..=3 {
            let dir = tempfile::tempdir().unwrap();
            let path = dir.path().join("queue.sqlite");
            let store = OutboxStore::open(&path).await.unwrap();
            let mut early = Vec::new();
            let mut late = Vec::new();
            for index in 0..1024 {
                let event = SyntheticEvent {
                    event_id: Uuid::now_v7(),
                    occurred_at_utc: "2026-10-31T00:00:00Z".into(),
                    policy_version: 1,
                    payload: serde_json::json!({"synthetic": "x".repeat(1024)}),
                    cursor: vec![1],
                };
                let start = Instant::now();
                assert_eq!(store.append_synthetic(&event).await.unwrap(), index + 1);
                let elapsed = start.elapsed().as_micros();
                if index < 128 {
                    early.push(elapsed);
                } else if index >= 896 {
                    late.push(elapsed);
                }
            }
            report(round, "append_early", &mut early);
            report(round, "append_late", &mut late);
            assert_eq!(
                store.synthetic_queue_status().await.unwrap().event_count,
                1024
            );
            let wal = path.with_extension("sqlite-wal");
            println!(
                "PF07_OUTBOX round={round} db_bytes={} wal_bytes={}",
                std::fs::metadata(&path).unwrap().len(),
                std::fs::metadata(wal).unwrap().len()
            );
            store.close().await;
            let start = Instant::now();
            let store = OutboxStore::open(&path).await.unwrap();
            println!(
                "PF07_OUTBOX round={round} reopen_us={}",
                start.elapsed().as_micros()
            );
            assert_eq!(store.next_sequence().await.unwrap(), 1025);
            assert_eq!(store.cursor().await.unwrap(), Some((vec![1], 1024)));
            let mut prepare = Vec::new();
            let mut ack = Vec::new();
            let mut removed = 0;
            while removed < 1024 {
                let start = Instant::now();
                let batch = store.prepare_synthetic_batch().await.unwrap().unwrap();
                prepare.push(start.elapsed().as_micros());
                assert_eq!(batch.events[0].sequence, removed + 1);
                let start = Instant::now();
                store.acknowledge_prepared(&batch).await.unwrap();
                ack.push(start.elapsed().as_micros());
                removed += batch.events.len() as i64;
            }
            assert_eq!(removed, 1024);
            assert!(store.pending_batch().await.unwrap().is_empty());
            assert_eq!(store.synthetic_queue_status().await.unwrap().event_count, 0);
            assert_eq!(store.gap_count().await.unwrap(), 0);
            report(round, "prepare", &mut prepare);
            report(round, "ack", &mut ack);
            store.close().await;
        }
    }

    #[tokio::test]
    async fn full_queue_records_bounded_gap_without_advancing_cursor() {
        let dir = tempfile::tempdir().unwrap();
        let store = OutboxStore::open(&dir.path().join("queue.sqlite"))
            .await
            .unwrap();
        // Seed synthetic fixtures transactionally in one test-only statement;
        // no privileged disk-fill or network operation is performed.
        sqlx::query(
            "WITH RECURSIVE counter(n) AS ( \
             SELECT 1 UNION ALL SELECT n+1 FROM counter WHERE n < 2048) \
             INSERT INTO outbox_events(event_id,device_sequence,schema_version,source, \
             event_type,policy_version,occurred_at_utc,payload_json,content_digest,bytes) \
             SELECT printf('fixture-%d',n),n,1,'synthetic_test','protocol_fixture',1, \
             '2026-10-31T00:00:00Z','{}',lower(hex(zeroblob(32))),2 FROM counter",
        )
        .execute(&store.pool)
        .await
        .unwrap();
        let event = SyntheticEvent {
            event_id: Uuid::now_v7(),
            occurred_at_utc: "2026-10-31T00:00:00Z".into(),
            policy_version: 1,
            payload: serde_json::json!({"synthetic": true}),
            cursor: vec![1],
        };
        for _ in 0..3 {
            assert!(matches!(
                store.append_synthetic(&event).await,
                Err(StoreError::QueueFull)
            ));
        }
        assert_eq!(store.gap_count().await.unwrap(), 3);
        // A duplicate identity at quota is not an additional queue-full gap.
        sqlx::query("UPDATE outbox_events SET event_id=? WHERE device_sequence=1")
            .bind(event.event_id.to_string())
            .execute(&store.pool)
            .await
            .unwrap();
        assert!(matches!(
            store.append_synthetic(&event).await,
            Err(StoreError::Duplicate)
        ));
        assert_eq!(store.gap_count().await.unwrap(), 3);
        assert!(store.cursor().await.unwrap().is_none());
        assert_eq!(store.next_sequence().await.unwrap(), 1);
    }

    #[tokio::test]
    async fn inconsistent_prepared_batch_is_not_replaced_after_restart() {
        let dir = tempfile::tempdir().unwrap();
        let path = dir.path().join("batch-conflict.sqlite");
        let store = OutboxStore::open(&path).await.unwrap();
        let event = SyntheticEvent {
            event_id: Uuid::now_v7(),
            occurred_at_utc: "2026-10-31T00:00:00Z".into(),
            policy_version: 1,
            payload: serde_json::json!({"synthetic": true}),
            cursor: vec![1],
        };
        store.append_synthetic(&event).await.unwrap();
        let prepared = store.prepare_synthetic_batch().await.unwrap().unwrap();
        sqlx::query("UPDATE upload_batches SET content_fingerprint=lower(hex(zeroblob(32)))")
            .execute(&store.pool)
            .await
            .unwrap();
        store.close().await;

        let reopened = OutboxStore::open(&path).await.unwrap();
        assert!(matches!(
            reopened.prepare_synthetic_batch().await,
            Err(StoreError::BatchConflict)
        ));
        let retained: String = sqlx::query_scalar("SELECT batch_id FROM upload_batches")
            .fetch_one(&reopened.pool)
            .await
            .unwrap();
        assert_eq!(retained, prepared.batch_id.to_string());
        assert_eq!(reopened.pending_batch().await.unwrap(), prepared.events);
        assert_eq!(reopened.next_sequence().await.unwrap(), 2);
        assert_eq!(reopened.cursor().await.unwrap(), Some((vec![1], 1)));
    }

    #[test]
    fn rejects_old_and_withdrawn_sqlite() {
        for v in ["3.50.4", "3.51.2", "3.52.0", "bad", "3.51"] {
            assert!(!is_patched_sqlite(v));
        }
        for v in ["3.51.3", "3.53.0", "3.54.1"] {
            assert!(is_patched_sqlite(v));
        }
    }
}

#[cfg(test)]
#[path = "store_inventory_tests.rs"]
mod inventory_store_tests;
