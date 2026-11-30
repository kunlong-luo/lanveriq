//! Read-only client candidate for the desktop installation wizard.
//! No package action, caller-supplied address, command or authority token.
//! Capability observations NEVER enable installation in this version.
use std::sync::{atomic::{AtomicBool, Ordering}, mpsc};
use std::time::Duration;
use zbus::blocking::{Connection, Proxy, connection::Builder};

const NAME: &str = "org.lanveriq.Agent.Package1";
const PATH: &str = "/org/lanveriq/Agent/Package1";
const DAEMON: &str = "org.freedesktop.DBus";
const DAEMON_PATH: &str = "/org/freedesktop/DBus";

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum CapabilityStatus {
    Unavailable,
    TimedOut,
    Busy,
    UnverifiedService,
    Incompatible,
    ReleaseNotApproved,
}

impl CapabilityStatus {
    pub const fn label(self) -> &'static str {
        match self {
            Self::Unavailable => "安装服务尚不可用",
            Self::TimedOut => "安装服务查询超时",
            Self::Busy => "上一次查询仍在结束",
            Self::UnverifiedService => "无法核验安装服务身份",
            Self::Incompatible => "安装服务协议或权限状态不兼容",
            Self::ReleaseNotApproved => "正式发行尚未批准",
        }
    }
}

pub(crate) fn classify(reply: (u32, bool, bool, bool, String)) -> CapabilityStatus {
    match reply {
        (1, false, false, false, reason) if reason == "RELEASE_NOT_APPROVED" => {
            CapabilityStatus::ReleaseNotApproved
        }
        _ => CapabilityStatus::Incompatible,
    }
}

pub(crate) fn read(connection: &Connection, owner: &str) -> Result<CapabilityStatus, zbus::Error> {
    let proxy = Proxy::new(connection, owner, PATH, NAME)?;
    let reply: (u32, bool, bool, bool, String) = proxy.call("GetCapabilities", &())?;
    Ok(classify(reply))
}

/// Call only from a background worker. Method calls have a fixed timeout;
/// the GUI must independently bound connection setup/worker lifetime.
/// An absent name is not activated. Pin the unique owner, verify root UID
/// and check ownership again; this is NOT signed service attestation.
fn inspect_system() -> CapabilityStatus {
    let Ok(builder) = Builder::address("unix:path=/run/dbus/system_bus_socket") else {
        return CapabilityStatus::Unavailable;
    };
    let Ok(connection) = builder.method_timeout(Duration::from_secs(3)).build() else {
        return CapabilityStatus::Unavailable;
    };
    let Ok(bus) = Proxy::new(&connection, DAEMON, DAEMON_PATH, DAEMON) else {
        return CapabilityStatus::Unavailable;
    };
    let Ok(owner): Result<String, _> = bus.call("GetNameOwner", &(NAME,)) else {
        return CapabilityStatus::Unavailable;
    };
    if !owner.starts_with(':') {
        return CapabilityStatus::UnverifiedService;
    }
    let uid: Result<u32, _> = bus.call("GetConnectionUnixUser", &(&owner,));
    if !matches!(uid, Ok(0)) {
        return CapabilityStatus::UnverifiedService;
    }
    let result = read(&connection, &owner).unwrap_or(CapabilityStatus::Incompatible);
    let after: Result<String, _> = bus.call("GetNameOwner", &(NAME,));
    let uid_after: Result<u32, _> = bus.call("GetConnectionUnixUser", &(&owner,));
    if !matches!(after, Ok(ref value) if value == &owner) || !matches!(uid_after, Ok(0)) {
        return CapabilityStatus::UnverifiedService;
    }
    result
}


// A timed-out native connection cannot cause an unlimited worker backlog.
// Only one query may exist per process; the UI never waits beyond 6 seconds.
// This is a display deadline, not cancellation of the underlying OS call.
static RUNNING: AtomicBool = AtomicBool::new(false);

struct WorkerGuard;
impl Drop for WorkerGuard {
    fn drop(&mut self) {
        RUNNING.store(false, Ordering::Release);
    }
}

pub fn inspect_bounded() -> CapabilityStatus {
    if RUNNING.compare_exchange(false, true, Ordering::AcqRel, Ordering::Acquire).is_err() {
        return CapabilityStatus::Busy;
    }
    let (tx, rx) = mpsc::sync_channel(1);
    let spawn = std::thread::Builder::new().name("broker-capability".into()).spawn(move || {
        let _guard = WorkerGuard;
        let _ = tx.send(inspect_system());
    });
    if spawn.is_err() {
        RUNNING.store(false, Ordering::Release);
        return CapabilityStatus::Unavailable;
    }
    match rx.recv_timeout(Duration::from_secs(6)) {
        Ok(status) => status,
        Err(mpsc::RecvTimeoutError::Timeout) => CapabilityStatus::TimedOut,
        Err(mpsc::RecvTimeoutError::Disconnected) => CapabilityStatus::Unavailable,
    }
}
