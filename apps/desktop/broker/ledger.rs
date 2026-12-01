//! Product broker SQLite ledger candidate. No initializer, host service,
//! root entry point or trust provider. A future approved bootstrap must
//! provision the exact schema and independently validate directory custody.
//! SQLx/SQLite and serde_json are reused from the existing locked Agent graph.
use crate::transaction::{
    Action, Authorization, Installed, Ledger, Plan, PostState, Readiness, Reservation, Snapshot,
    SystemOperations, Unverified,
};
use sqlx::sqlite::{SqliteConnectOptions, SqliteSynchronous};
use sqlx::{Connection, SqliteConnection};
use std::os::unix::fs::MetadataExt;
use std::path::{Path, PathBuf};
use std::time::Duration;
use tokio::runtime::{Builder, Handle, Runtime};

// Fixed source-only product candidate, separate from all Agent data.
// No directory/DB creation or installation is implemented here.
pub const PRODUCT_LEDGER: &str = "/var/lib/lanveriq-broker/transactions.sqlite";

pub const APPLICATION_ID: i64 = 0x4c565142;
pub const SCHEMA_VERSION: i64 = 1;
pub const TABLE: &str = "CREATE TABLE broker_transactions(id BLOB NOT NULL PRIMARY KEY CHECK(length(id)=16), plan TEXT NOT NULL CHECK(length(plan) BETWEEN 1 AND 16384), status TEXT NOT NULL CHECK(status IN ('executing','committed'))) STRICT";
pub const INDEX: &str = "CREATE UNIQUE INDEX broker_single_unresolved ON broker_transactions(status) WHERE status='executing'";

/// Canonical, versioned internal record. No secrets, shell, external path,
/// credential material or caller-provided JSON. Equality is exact, not a
/// homemade hash; independently verified digests belong to the snapshot.
fn record(plan: &Plan) -> Result<String, Unverified> {
    let b = plan.before();
    let p = &b.peer;
    let r = &b.release;
    let installed = match &b.installed {
        Installed::Absent => serde_json::json!(["absent"]),
        Installed::Older { version, payload } => serde_json::json!(["older", version, payload]),
        Installed::Current { version, payload } => serde_json::json!(["current", version, payload]),
        Installed::Unknown => return Err(Unverified),
    };
    let action = match plan.action() {
        Action::Install => "install",
        Action::Upgrade => "upgrade",
        Action::Remove => "remove",
    };
    let value = serde_json::json!([
        SCHEMA_VERSION,
        action,
        plan.id(),
        [
            p.unique_bus_name,
            p.uid,
            p.pid,
            p.start_ticks,
            p.active_local_session
        ],
        [
            r.version,
            r.archive,
            r.payload,
            r.signed_index,
            r.publisher_root,
            r.independent_witness,
            r.high_water_sequence
        ],
        installed,
        b.retained,
        b.stopped_and_disabled
    ])
    .to_string();
    if value.len() > 16384 {
        return Err(Unverified);
    }
    Ok(value)
}

// Sync coordinator runs on a dedicated non-async broker worker. No nested
// runtime, no create/migrate/reset/delete fallback. The owner/mode check is
// defense-in-depth, not an independent root custody or anti-rollback proof.
// Pin the observed directory and database identities across the existing
// connection. Sidecars may be created by SQLite itself, so inspect each
// present WAL/SHM separately. This is not an atomic VFS custody guarantee
// and does not protect against privileged rollback or concurrent root writes.
struct Custody {
    path: PathBuf,
    dir: (u64, u64),
    file: (u64, u64),
    owner: (u32, u32),
    root_required: bool,
}

impl Custody {
    fn capture(path: &Path, root_required: bool) -> Result<Self, Unverified> {
        let parent = path.parent().ok_or(Unverified)?;
        let dir = std::fs::symlink_metadata(parent).map_err(|_| Unverified)?;
        let file = std::fs::symlink_metadata(path).map_err(|_| Unverified)?;
        let custody = Self {
            path: path.to_path_buf(),
            dir: (dir.dev(), dir.ino()),
            file: (file.dev(), file.ino()),
            owner: (dir.uid(), dir.gid()),
            root_required,
        };
        custody.check()?;
        Ok(custody)
    }

    fn regular(&self, file: &std::fs::Metadata) -> bool {
        file.is_file()
            && file.mode() & 0o7777 == 0o600
            && file.nlink() == 1
            && (file.uid(), file.gid()) == self.owner
            && file.dev() == self.dir.0
    }

    fn check(&self) -> Result<(), Unverified> {
        let parent = self.path.parent().ok_or(Unverified)?;
        if self.root_required {
            crate::transaction::os_peer::verify_root_worker()?;
            if self.path != Path::new(PRODUCT_LEDGER) || self.owner != (0, 0) {
                return Err(Unverified);
            }
            for ancestor in parent.ancestors() {
                let m = std::fs::symlink_metadata(ancestor).map_err(|_| Unverified)?;
                if !m.is_dir() || m.uid() != 0 || m.gid() != 0 || m.mode() & 0o022 != 0 {
                    return Err(Unverified);
                }
            }
        }
        // Refuse aliased ancestor paths, including a symlinked parent.
        if std::fs::canonicalize(parent).map_err(|_| Unverified)? != parent {
            return Err(Unverified);
        }
        let dir = std::fs::symlink_metadata(parent).map_err(|_| Unverified)?;
        let file = std::fs::symlink_metadata(&self.path).map_err(|_| Unverified)?;
        if !dir.is_dir()
            || dir.mode() & 0o7777 != 0o700
            || (dir.uid(), dir.gid()) != self.owner
            || (dir.dev(), dir.ino()) != self.dir
            || !self.regular(&file)
            || (file.dev(), file.ino()) != self.file
        {
            return Err(Unverified);
        }
        for suffix in ["-wal", "-shm", "-journal"] {
            let mut name = self.path.as_os_str().to_os_string();
            name.push(suffix);
            match std::fs::symlink_metadata(PathBuf::from(name)) {
                Err(e) if e.kind() == std::io::ErrorKind::NotFound => {}
                Ok(m) if suffix != "-journal" && self.regular(&m) => {}
                _ => return Err(Unverified),
            }
        }
        Ok(())
    }
}

pub struct SqliteLedger {
    runtime: Runtime,
    connection: SqliteConnection,
    custody: Custody,
}

impl SqliteLedger {
    // Existing non-product/test paths. The fixed product path cannot use
    // the weaker generic custody mode.
    pub fn open_existing(path: &Path) -> Result<Self, Unverified> {
        if path == Path::new(PRODUCT_LEDGER) {
            return Err(Unverified);
        }
        Self::open(path, false)
    }

    /// Root-side product candidate only; no caller-provided path, no
    /// bootstrap, no recovery or grant. Existing schema and custody required.
    pub fn open_product_existing() -> Result<Self, Unverified> {
        crate::transaction::os_peer::verify_root_worker()?;
        Self::open(Path::new(PRODUCT_LEDGER), true)
    }

    fn open(path: &Path, root_required: bool) -> Result<Self, Unverified> {
        if Handle::try_current().is_ok() || !path.is_absolute() {
            return Err(Unverified);
        }
        let custody = Custody::capture(path, root_required)?;
        let runtime = Builder::new_current_thread()
            .enable_all()
            .build()
            .map_err(|_| Unverified)?;
        let opts = SqliteConnectOptions::new()
            .filename(path)
            .create_if_missing(false)
            .synchronous(SqliteSynchronous::Full)
            .foreign_keys(true)
            .busy_timeout(Duration::from_secs(2));
        let mut connection = runtime
            .block_on(SqliteConnection::connect_with(&opts))
            .map_err(|_| Unverified)?;
        runtime
            .block_on(async {
                let app: i64 = sqlx::query_scalar("PRAGMA application_id")
                    .fetch_one(&mut connection)
                    .await?;
                let ver: i64 = sqlx::query_scalar("PRAGMA user_version")
                    .fetch_one(&mut connection)
                    .await?;
                let sync: i64 = sqlx::query_scalar("PRAGMA synchronous")
                    .fetch_one(&mut connection)
                    .await?;
                let journal: String = sqlx::query_scalar("PRAGMA journal_mode")
                    .fetch_one(&mut connection)
                    .await?;
                let integrity: Vec<String> = sqlx::query_scalar("PRAGMA quick_check")
                    .fetch_all(&mut connection)
                    .await?;
                let schema: Vec<(String,String)> = sqlx::query_as(
                "SELECT name,sql FROM sqlite_schema WHERE name NOT LIKE 'sqlite_%' ORDER BY name")
                .fetch_all(&mut connection).await?;
                Ok::<_, sqlx::Error>(
                    app == APPLICATION_ID
                        && ver == SCHEMA_VERSION
                        && sync == 2
                        && journal == "wal"
                        && integrity == ["ok"]
                        && schema
                            == [
                                ("broker_single_unresolved".into(), INDEX.into()),
                                ("broker_transactions".into(), TABLE.into()),
                            ],
                )
            })
            .map_err(|_| Unverified)?
            .then_some(())
            .ok_or(Unverified)?;
        custody.check()?;
        Ok(Self {
            runtime,
            connection,
            custody,
        })
    }
}

impl Ledger for SqliteLedger {
    fn readiness(&mut self, plan: &Plan) -> Result<Readiness, Unverified> {
        if Handle::try_current().is_ok() {
            return Err(Unverified);
        }
        self.custody.check()?;
        let id = plan.id();
        // One SQLite read snapshot; replay has priority over another
        // unresolved transaction. Do not change or repair the journal.
        let (replay, busy): (i64, i64) = self
            .runtime
            .block_on(
                sqlx::query_as(
                    "SELECT EXISTS(SELECT 1 FROM broker_transactions WHERE id=?), EXISTS(SELECT 1 FROM broker_transactions WHERE status='executing')",
                )
                .bind(id.as_slice())
                .fetch_one(&mut self.connection),
            )
            .map_err(|_| Unverified)?;
        self.custody.check()?;
        match (replay, busy) {
            (1, 0 | 1) => Ok(Readiness::Replay),
            (0, 1) => Ok(Readiness::BusyOrUnresolved),
            (0, 0) => Ok(Readiness::Available),
            _ => Err(Unverified),
        }
    }

    fn reserve(&mut self, plan: &Plan) -> Result<Reservation, Unverified> {
        if Handle::try_current().is_ok() {
            return Err(Unverified);
        }
        let record = record(plan)?;
        let id = plan.id();
        self.custody.check()?;
        let result = self.runtime.block_on(async {
            // One native atomic write. Unique partial index is a second
            // invariant; no read-then-write race between separate brokers.
            let result = sqlx::query("INSERT INTO broker_transactions(id,plan,status) SELECT ?,?,'executing' WHERE NOT EXISTS (SELECT 1 FROM broker_transactions WHERE status='executing') ON CONFLICT(id) DO NOTHING")
                .bind(id.as_slice()).bind(&record).execute(&mut self.connection).await?;
            if result.rows_affected() == 1 { return Ok(Reservation::Reserved); }
            let exists: i64 = sqlx::query_scalar("SELECT EXISTS(SELECT 1 FROM broker_transactions WHERE id=?)")
                .bind(id.as_slice()).fetch_one(&mut self.connection).await?;
            Ok(if exists == 1 { Reservation::Replay } else { Reservation::BusyOrUnresolved })
        }).map_err(|_:sqlx::Error| Unverified)?;
        self.custody.check()?;
        Ok(result)
    }

    fn commit(&mut self, plan: &Plan) -> Result<(), Unverified> {
        if Handle::try_current().is_ok() {
            return Err(Unverified);
        }
        let record = record(plan)?;
        let id = plan.id();
        self.custody.check()?;
        let result = self.runtime.block_on(sqlx::query(
            "UPDATE broker_transactions SET status='committed' WHERE id=? AND plan=? AND status='executing'")
            .bind(id.as_slice()).bind(&record).execute(&mut self.connection))
            .map_err(|_| Unverified)?;
        self.custody.check()?;
        if result.rows_affected() == 1 {
            Ok(())
        } else {
            Err(Unverified)
        }
    }
}

/// Connects the actual durable implementation to the existing coordinator.
/// System operations cannot override the ledger. No OS implementation ships.
pub struct Journaled<S> {
    system: S,
    ledger: SqliteLedger,
    // A native authorization error must not be followed by another prompt
    // on the same worker. No package reservation has been made at this point.
    authorization_unresolved: bool,
}
impl<S: SystemOperations> Journaled<S> {
    pub fn new(system: S, ledger: SqliteLedger) -> Self {
        Self {
            system,
            ledger,
            authorization_unresolved: false,
        }
    }
}
impl<S: SystemOperations> SystemOperations for Journaled<S> {
    fn observe(&mut self, sender: &str) -> Result<Snapshot, Unverified> {
        self.system.observe(sender)
    }
    fn authorize(&mut self, plan: &Plan) -> Result<Authorization, Unverified> {
        if self.authorization_unresolved {
            return Err(Unverified);
        }
        let result = self.system.authorize(plan);
        if result.is_err() {
            self.authorization_unresolved = true;
        }
        result
    }
    fn apply(&mut self, plan: &Plan) -> Result<(), Unverified> {
        if self.authorization_unresolved {
            return Err(Unverified);
        }
        self.ledger.custody.check()?;
        self.system.apply(plan)
    }
    fn verify_post(&mut self, plan: &Plan) -> Result<PostState, Unverified> {
        self.ledger.custody.check()?;
        let state = self.system.verify_post(plan)?;
        self.ledger.custody.check()?;
        Ok(state)
    }
}
impl<S: SystemOperations> Ledger for Journaled<S> {
    fn readiness(&mut self, plan: &Plan) -> Result<Readiness, Unverified> {
        if self.authorization_unresolved {
            return Err(Unverified);
        }
        self.ledger.readiness(plan)
    }

    fn reserve(&mut self, plan: &Plan) -> Result<Reservation, Unverified> {
        if self.authorization_unresolved {
            return Err(Unverified);
        }
        self.ledger.reserve(plan)
    }
    fn commit(&mut self, plan: &Plan) -> Result<(), Unverified> {
        self.ledger.commit(plan)
    }
}
