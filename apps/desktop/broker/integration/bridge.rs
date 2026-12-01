//! One nonrelease compilation target for the existing IPC and SQLx
//! implementations. No host mutation, policy, daemon or authority provider.
#![cfg(target_os = "linux")]
use lanveriq_desktop_broker_ipc::{PackageApi, OBJECT_PATH, INTERFACE};
pub use lanveriq_desktop_broker_ipc::transaction;
#[path = "../apt_executor.rs"]
mod apt_executor;
#[path = "../ledger.rs"]
mod ledger;
use ledger::*;
use transaction::*;
use sqlx::sqlite::{SqliteConnectOptions, SqliteJournalMode, SqliteSynchronous};
use sqlx::{Connection as _, SqliteConnection};
use std::os::unix::fs::PermissionsExt;
use std::path::Path;
use zbus::blocking::{Connection, Proxy, connection::Builder};

// A real private D-Bus endpoint supplies the refusal. The snapshot is a
// deliberately synthetic candidate, never an actual installed/release claim.
struct DeniedPort {
    connection: Connection,
    owner: String,
    snapshot: Snapshot,
    native_review: bool,
}

impl SystemOperations for DeniedPort {
    fn observe(&mut self, sender: &str) -> Result<Snapshot, Unverified> {
        if sender != self.snapshot.peer.unique_bus_name {
            return Err(Unverified);
        }
        Ok(self.snapshot.clone())
    }

    fn authorize(&mut self, plan: &Plan) -> Result<Authorization, Unverified> {
        if self.native_review {
            // Dedicated synchronous worker: only the native authorization
            // future runs in this runtime, never the SQLite operations.
            let rt = tokio::runtime::Builder::new_current_thread()
                .enable_all().build().map_err(|_| Unverified)?;
            return rt.block_on(lanveriq_desktop_broker_ipc::review::authorize_nonrelease(
                self.connection.inner(), plan,
            ));
        }
        let proxy = Proxy::new(&self.connection, self.owner.as_str(), OBJECT_PATH, INTERFACE)
            .map_err(|_| Unverified)?;
        let response: (String, String) = proxy.call("PrepareInstall", &()).map_err(|_| Unverified)?;
        if response == ("RELEASE_NOT_APPROVED".into(), "NO_PLAN".into()) {
            Ok(Authorization::Denied)
        } else {
            Err(Unverified)
        }
    }

    fn apply(&mut self, _: &Plan) -> Result<(), Unverified> {
        panic!("a private review bus must never mutate")
    }

    fn verify_post(&mut self, _: &Plan) -> Result<PostState, Unverified> {
        panic!("a private review bus must never mutate")
    }
}

fn provision(path: &Path) {
    let rt = tokio::runtime::Builder::new_current_thread().enable_all().build().unwrap();
    rt.block_on(async {
        let mut c = SqliteConnection::connect_with(
            &SqliteConnectOptions::new()
                .filename(path)
                .create_if_missing(true)
                .journal_mode(SqliteJournalMode::Wal)
                .synchronous(SqliteSynchronous::Full),
        ).await.unwrap();
        for statement in [
            "PRAGMA application_id=1280725314",
            "PRAGMA user_version=1",
            TABLE,
            INDEX,
        ] {
            sqlx::query(statement).execute(&mut c).await.unwrap();
        }
        c.close().await.unwrap();
    });
    std::fs::set_permissions(path, std::fs::Permissions::from_mode(0o600)).unwrap();
}

#[test]
fn existing_ipc_and_sqlite_share_one_denied_transaction() {
    assert!(std::env::var_os("DBUS_SESSION_BUS_ADDRESS").is_some());
    let name = "org.lanveriq.Agent.Package1.IntegrationReview";
    let server = Builder::session().unwrap().name(name).unwrap()
        .serve_at(OBJECT_PATH, PackageApi::default()).unwrap().build().unwrap();
    let connection = Connection::session().unwrap();
    let sender = connection.unique_name().unwrap().as_str().to_owned();
    let owner = server.unique_name().unwrap().as_str().to_owned();
    let daemon = Proxy::new(&connection, "org.freedesktop.DBus",
        "/org/freedesktop/DBus", "org.freedesktop.DBus").unwrap();
    let uid: u32 = daemon.call("GetConnectionUnixUser", &(sender.as_str(),)).unwrap();
    let pid: u32 = daemon.call("GetConnectionUnixProcessID", &(sender.as_str(),)).unwrap();
    let start = os_peer::verify_kernel(pid, uid).unwrap();
    drop(daemon);
    let port = DeniedPort {
        connection,
        owner,
        native_review: false,
        snapshot: Snapshot {
            peer: Peer { unique_bus_name: sender.clone(), uid, pid, start_ticks: start,
                active_local_session: "synthetic-not-logind".into() },
            release: Release { version: "0.1.0~dev1".into(), archive: [1; 32],
                payload: [2; 32], signed_index: [3; 32], publisher_root: [4; 32],
                independent_witness: [5; 32], high_water_sequence: 2 },
            installed: Installed::Absent,
            retained: [6; 32],
            stopped_and_disabled: true,
        },
    };
    let dir = tempfile::tempdir().unwrap();
    std::fs::set_permissions(dir.path(), std::fs::Permissions::from_mode(0o700)).unwrap();
    let path = dir.path().join("broker.sqlite");
    provision(&path);
    // The exact shared root-side ledger stays unavailable on this
    // nonroot process; no access or initialization of a real host DB.
    assert!(SqliteLedger::open_product_existing().is_err());
    let native_port = DeniedPort {
        connection: port.connection.clone(),
        owner: port.owner.clone(),
        snapshot: port.snapshot.clone(),
        native_review: true,
    };
    let mut platform = Journaled::new(port, SqliteLedger::open_existing(&path).unwrap());
    let id = [7; 16];
    let plan = prepare(&mut platform, &sender, id, Action::Install).unwrap();
    assert_eq!(platform.readiness(&plan), Ok(Readiness::Available));
    // The exact same native executor as the actual product OCI must refuse
    // before launching a process on this ordinary nonroot review runner.
    assert!(!apt_executor::direct_scope());
    assert_eq!(
        apt_executor::execute_oci(&plan, apt_plan::PackageIdentity::ProductCandidate),
        Err(Unverified)
    );
    assert_eq!(execute(&mut platform, &sender, plan), Outcome::Denied);
    // A real refusal must not write an executing/committed record.
    let retry = prepare(&mut platform, &sender, id, Action::Install).unwrap();
    assert_eq!(platform.readiness(&retry), Ok(Readiness::Available));
    drop(platform);
    let mut ledger = SqliteLedger::open_existing(&path).unwrap();
    assert_eq!(ledger.readiness(&retry), Ok(Readiness::Available));
    drop(ledger);
    // Native authorization cannot run from a nonroot private-bus worker.
    // The same coordinator must preserve uncertainty and not reserve or apply.
    let mut native = Journaled::new(native_port, SqliteLedger::open_existing(&path).unwrap());
    let plan = prepare(&mut native, &sender, [8; 16], Action::Install).unwrap();
    assert_eq!(execute(&mut native, &sender, plan), Outcome::AuthorizationUnresolved);
    let fresh = prepare(&mut native, &sender, [9; 16], Action::Install).unwrap();
    assert_eq!(native.readiness(&fresh), Err(Unverified));
    assert_eq!(execute(&mut native, &sender, fresh), Outcome::RecoveryRequired);
    drop(native);
    let mut reopened = SqliteLedger::open_existing(&path).unwrap();
    assert_eq!(reopened.readiness(&retry), Ok(Readiness::Available));
    println!("PASS: same IPC transaction types and locked SQLx ledger, actual private bus denied, no reservation");
    println!("PASS: nonroot native authorization port refused; same worker blocked without package reservation");
}
