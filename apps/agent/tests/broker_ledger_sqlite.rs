//! Nonprivileged integration harness only. Reuses Agent's exact Cargo.lock;
//! not included in the Agent runtime and never opens the Agent database.
#![cfg(target_os = "linux")]
#[path = "../../desktop/broker/apt_executor.rs"]
mod apt_executor;
#[path = "../../desktop/broker/ledger.rs"]
mod ledger;
#[path = "../../desktop/broker/ipc/src/retained.rs"]
mod retained;
#[path = "../../desktop/broker/transaction.rs"]
mod transaction;

use ledger::*;
use sqlx::sqlite::{SqliteConnectOptions, SqliteJournalMode, SqliteSynchronous};
use sqlx::{Connection, SqliteConnection};
use std::os::unix::fs::PermissionsExt;
use std::path::{Path, PathBuf};
use transaction::*;

fn provision() -> (tempfile::TempDir, PathBuf) {
    let dir = tempfile::tempdir().unwrap();
    std::fs::set_permissions(dir.path(), std::fs::Permissions::from_mode(0o700)).unwrap();
    let path = dir.path().join("broker.sqlite");
    provision_at(&path);
    (dir, path)
}

// Test-only initializer, never part of the product ledger runtime.
fn provision_at(path: &Path) {
    let rt = tokio::runtime::Builder::new_current_thread()
        .enable_all()
        .build()
        .unwrap();
    rt.block_on(async {
        let mut c = SqliteConnection::connect_with(
            &SqliteConnectOptions::new()
                .filename(path)
                .create_if_missing(true)
                .journal_mode(SqliteJournalMode::Wal)
                .synchronous(SqliteSynchronous::Full),
        )
        .await
        .unwrap();
        sqlx::query("PRAGMA application_id=1280725314")
            .execute(&mut c)
            .await
            .unwrap();
        sqlx::query("PRAGMA user_version=1")
            .execute(&mut c)
            .await
            .unwrap();
        sqlx::query(TABLE).execute(&mut c).await.unwrap();
        sqlx::query(INDEX).execute(&mut c).await.unwrap();
        c.close().await.unwrap();
    });
    std::fs::set_permissions(path, std::fs::Permissions::from_mode(0o600)).unwrap();
}

struct FakeSystem {
    fail: bool,
    target: u8,
    authorization: Result<Authorization, Unverified>,
    change_on_authorize: bool,
}
impl SystemOperations for FakeSystem {
    fn observe(&mut self, _: &str) -> Result<Snapshot, Unverified> {
        Ok(Snapshot {
            peer: Peer {
                unique_bus_name: ":1.42".into(),
                uid: 1000,
                pid: 123,
                start_ticks: 9,
                active_local_session: "session".into(),
            },
            release: Release {
                version: "0.1.0~dev1".into(),
                archive: [self.target; 32],
                payload: [2; 32],
                signed_index: [3; 32],
                publisher_root: [4; 32],
                independent_witness: [5; 32],
                high_water_sequence: 2,
            },
            installed: Installed::Absent,
            retained: [6; 32],
            stopped_and_disabled: true,
        })
    }
    fn authorize(&mut self, _: &Plan) -> Result<Authorization, Unverified> {
        if self.change_on_authorize {
            self.target = 9;
        }
        self.authorization
    }
    fn apply(&mut self, _: &Plan) -> Result<(), Unverified> {
        if self.fail { Err(Unverified) } else { Ok(()) }
    }
    fn verify_post(&mut self, _: &Plan) -> Result<PostState, Unverified> {
        Ok(PostState {
            installed: Installed::Current {
                version: "0.1.0~dev1".into(),
                payload: [2; 32],
            },
            retained: [6; 32],
            stopped_and_disabled: true,
        })
    }
}
fn adapter(path: &Path, fail: bool, target: u8) -> Journaled<FakeSystem> {
    Journaled::new(
        FakeSystem {
            fail,
            target,
            authorization: Ok(Authorization::Granted),
            change_on_authorize: false,
        },
        SqliteLedger::open_existing(path).unwrap(),
    )
}
fn plan(p: &mut Journaled<FakeSystem>, id: u8) -> Plan {
    prepare(p, ":1.42", [id; 16], Action::Install).unwrap()
}
#[test]
fn actual_coordinator_commits_and_rejects_replay_after_reopen() {
    let (_dir, path) = provision();
    let mut a = adapter(&path, false, 1);
    let p = plan(&mut a, 7);
    assert_eq!(execute(&mut a, ":1.42", p), Outcome::Committed);
    drop(a);
    let mut b = adapter(&path, false, 1);
    let p = plan(&mut b, 7);
    assert_eq!(execute(&mut b, ":1.42", p), Outcome::Replay);
    let p = plan(&mut b, 8);
    assert_eq!(execute(&mut b, ":1.42", p), Outcome::Committed);
}
#[test]
fn actual_coordinator_uncertain_mutation_blocks_all_fresh_ids() {
    let (_dir, path) = provision();
    let mut a = adapter(&path, true, 1);
    let p = plan(&mut a, 7);
    assert_eq!(execute(&mut a, ":1.42", p), Outcome::RecoveryRequired);
    drop(a);
    let mut b = adapter(&path, false, 1);
    let p = plan(&mut b, 7);
    assert_eq!(execute(&mut b, ":1.42", p), Outcome::Replay);
    let p = plan(&mut b, 8);
    assert_eq!(execute(&mut b, ":1.42", p), Outcome::RecoveryRequired);
}
#[test]
fn actual_ledger_is_untouched_until_authorization_and_fresh_observation() {
    for (authorization, change_on_authorize, expected) in [
        (Authorization::Denied, false, Outcome::Denied),
        (Authorization::Cancelled, false, Outcome::Cancelled),
        (Authorization::Granted, true, Outcome::Changed),
    ] {
        let (_dir, path) = provision();
        let mut a = Journaled::new(
            FakeSystem {
                fail: true,
                target: 1,
                authorization: Ok(authorization),
                change_on_authorize,
            },
            SqliteLedger::open_existing(&path).unwrap(),
        );
        let p = plan(&mut a, 7);
        assert_eq!(execute(&mut a, ":1.42", p), expected);
        drop(a);
        // Reopening the actual DB and committing the SAME ID proves no
        // reservation or unresolved transaction was written before refusal.
        let mut b = adapter(&path, false, 1);
        let p = plan(&mut b, 7);
        assert_eq!(execute(&mut b, ":1.42", p), Outcome::Committed);
    }
}

#[test]
fn uncertain_authorization_blocks_worker_without_package_reservation() {
    let (_dir, path) = provision();
    let mut a = Journaled::new(
        FakeSystem {
            fail: true,
            target: 1,
            authorization: Err(Unverified),
            change_on_authorize: false,
        },
        SqliteLedger::open_existing(&path).unwrap(),
    );
    let first = plan(&mut a, 7);
    assert_eq!(
        execute(&mut a, ":1.42", first),
        Outcome::AuthorizationUnresolved
    );
    let fresh = plan(&mut a, 8);
    assert_eq!(a.readiness(&fresh), Err(Unverified));
    assert_eq!(a.reserve(&fresh), Err(Unverified));
    assert_eq!(a.apply(&fresh), Err(Unverified));
    assert_eq!(execute(&mut a, ":1.42", fresh), Outcome::RecoveryRequired);
    drop(a);
    // The package ledger remains untouched. This does not authorize
    // restarting a real worker while an OS prompt is still unresolved.
    let mut reopened = adapter(&path, false, 1);
    let first = plan(&mut reopened, 7);
    assert_eq!(reopened.readiness(&first), Ok(Readiness::Available));
}

#[test]
fn durable_readiness_refuses_before_authorization_and_preserves_atomic_reserve() {
    let (_dir, path) = provision();
    let mut a = adapter(&path, false, 1);
    let first = plan(&mut a, 7);
    let mut b = adapter(&path, false, 1);
    let second = plan(&mut b, 8);
    assert_eq!(a.readiness(&first), Ok(Readiness::Available));
    assert_eq!(b.readiness(&second), Ok(Readiness::Available));
    assert_eq!(a.reserve(&first), Ok(Reservation::Reserved));
    assert_eq!(b.readiness(&first), Ok(Readiness::Replay));
    assert_eq!(b.readiness(&second), Ok(Readiness::BusyOrUnresolved));
    // A prior Available read cannot replace the atomic reserve.
    assert_eq!(b.reserve(&second), Ok(Reservation::BusyOrUnresolved));
    drop(a);
    drop(b);
    let mut denied = Journaled::new(
        FakeSystem {
            fail: true,
            target: 1,
            authorization: Ok(Authorization::Denied),
            change_on_authorize: false,
        },
        SqliteLedger::open_existing(&path).unwrap(),
    );
    // Denied auth would return Denied if invoked. The existing durable
    // refusal instead takes precedence, even after connection restart.
    let replay = plan(&mut denied, 7);
    assert_eq!(execute(&mut denied, ":1.42", replay), Outcome::Replay);
    let fresh = plan(&mut denied, 8);
    assert_eq!(
        execute(&mut denied, ":1.42", fresh),
        Outcome::RecoveryRequired
    );
}

#[test]
fn exact_plan_commit_and_single_unresolved_across_two_connections() {
    let (_dir, path) = provision();
    let mut a = adapter(&path, false, 1);
    let mut b = adapter(&path, false, 9);
    let p = plan(&mut a, 7);
    assert_eq!(a.reserve(&p), Ok(Reservation::Reserved));
    assert_eq!(
        b.reserve(&plan(&mut adapter(&path, false, 9), 8)),
        Ok(Reservation::BusyOrUnresolved)
    );
    let wrong = plan(&mut b, 7);
    assert!(b.commit(&wrong).is_err());
    assert_eq!(b.reserve(&wrong), Ok(Reservation::Replay));
    assert_eq!(a.commit(&p), Ok(()));
    assert!(a.commit(&p).is_err());
    let fresh = plan(&mut b, 8);
    assert_eq!(b.reserve(&fresh), Ok(Reservation::Reserved));
}
#[test]
fn missing_wrong_schema_and_insecure_paths_never_initialize() {
    let (dir, path) = provision();
    let missing = dir.path().join("missing.sqlite");
    assert!(SqliteLedger::open_existing(&missing).is_err());
    assert!(!missing.exists());
    let link = dir.path().join("link.sqlite");
    std::os::unix::fs::symlink(&path, &link).unwrap();
    assert!(SqliteLedger::open_existing(&link).is_err());
    std::fs::set_permissions(&path, std::fs::Permissions::from_mode(0o644)).unwrap();
    assert!(SqliteLedger::open_existing(&path).is_err());
    std::fs::set_permissions(&path, std::fs::Permissions::from_mode(0o600)).unwrap();
    let rt = tokio::runtime::Builder::new_current_thread()
        .enable_all()
        .build()
        .unwrap();
    rt.block_on(async {
        let mut c = SqliteConnection::connect_with(&SqliteConnectOptions::new().filename(&path))
            .await
            .unwrap();
        sqlx::query("DROP INDEX broker_single_unresolved")
            .execute(&mut c)
            .await
            .unwrap();
        c.close().await.unwrap();
    });
    assert!(SqliteLedger::open_existing(&path).is_err());
}

#[test]
fn fixed_product_path_cannot_use_generic_ledger_open() {
    // No access or mutation of any actual product path.
    assert!(SqliteLedger::open_existing(Path::new(PRODUCT_LEDGER)).is_err());
}

#[test]
fn ledger_rejects_unsafe_sidecars_before_open() {
    let (dir, path) = provision();
    let target = dir.path().join("untouched");
    std::fs::write(&target, b"fixture").unwrap();
    for suffix in ["-wal", "-shm", "-journal"] {
        let sidecar = dir.path().join(format!("broker.sqlite{suffix}"));
        std::os::unix::fs::symlink(&target, &sidecar).unwrap();
        assert!(SqliteLedger::open_existing(&path).is_err());
        assert_eq!(std::fs::read(&target).unwrap(), b"fixture");
        std::fs::remove_file(&sidecar).unwrap();
    }
    let journal = dir.path().join("broker.sqlite-journal");
    std::fs::write(&journal, b"unexpected").unwrap();
    std::fs::set_permissions(&journal, std::fs::Permissions::from_mode(0o600)).unwrap();
    assert!(SqliteLedger::open_existing(&path).is_err());
    std::fs::remove_file(&journal).unwrap();
    assert!(SqliteLedger::open_existing(&path).is_ok());
}

#[test]
fn live_ledger_refuses_database_substitution_before_reserve_and_commit() {
    let (dir, path) = provision();
    let mut a = adapter(&path, false, 1);
    let p = plan(&mut a, 7);
    let original = dir.path().join("original.sqlite");
    std::fs::rename(&path, &original).unwrap();
    std::fs::copy(&original, &path).unwrap();
    assert!(a.reserve(&p).is_err());
    std::fs::remove_file(&path).unwrap();
    std::fs::rename(&original, &path).unwrap();
    assert_eq!(a.reserve(&p), Ok(Reservation::Reserved));
    std::fs::rename(&path, &original).unwrap();
    std::fs::copy(&original, &path).unwrap();
    assert!(a.apply(&p).is_err());
    assert!(a.commit(&p).is_err());
    std::fs::remove_file(&path).unwrap();
    std::fs::rename(&original, &path).unwrap();
    assert_eq!(a.commit(&p), Ok(()));
}

#[path = "support/broker_apt_oci.rs"]
mod broker_apt_oci;
