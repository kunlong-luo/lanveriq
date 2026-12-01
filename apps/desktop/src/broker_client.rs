//! Nonexecuting desktop installation review client.
//! Fixed system socket and methods; no caller-supplied command, package,
//! version, address or authority. Review results NEVER enable installation.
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
fn system_owner() -> Result<(Connection, String), CapabilityStatus> {
    let builder = Builder::address("unix:path=/run/dbus/system_bus_socket")
        .map_err(|_| CapabilityStatus::Unavailable)?;
    let connection = builder.method_timeout(Duration::from_secs(3)).build()
        .map_err(|_| CapabilityStatus::Unavailable)?;
    let bus = Proxy::new(&connection, DAEMON, DAEMON_PATH, DAEMON)
        .map_err(|_| CapabilityStatus::Unavailable)?;
    let owner: String = bus.call("GetNameOwner", &(NAME,))
        .map_err(|_| CapabilityStatus::Unavailable)?;
    if !owner_valid(&connection, &owner) {
        return Err(CapabilityStatus::UnverifiedService);
    }
    drop(bus);
    Ok((connection, owner))
}

fn owner_valid(connection: &Connection, owner: &str) -> bool {
    if !owner.starts_with(':') { return false; }
    let Ok(bus) = Proxy::new(connection, DAEMON, DAEMON_PATH, DAEMON) else { return false; };
    let current: Result<String, _> = bus.call("GetNameOwner", &(NAME,));
    let uid: Result<u32, _> = bus.call("GetConnectionUnixUser", &(owner,));
    matches!(current, Ok(ref value) if value == owner) && matches!(uid, Ok(0))
}

fn inspect_system() -> CapabilityStatus {
    let (connection, owner) = match system_owner() {
        Ok(value) => value,
        Err(status) => return status,
    };
    let result = read(&connection, &owner).unwrap_or(CapabilityStatus::Incompatible);
    if !owner_valid(&connection, &owner) { return CapabilityStatus::UnverifiedService; }
    result
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum ReviewAction { Install, Upgrade, Remove }

impl ReviewAction {
    fn method(self) -> &'static str {
        match self {
            Self::Install => "PrepareInstall",
            Self::Upgrade => "PrepareUpgrade",
            Self::Remove => "PrepareRemove",
        }
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum ReviewStatus {
    Service(CapabilityStatus),
    Denied,
    PeerUnverified,
    Busy,
    NonexecutingPlanDiscarded,
    Unresolved,
    Incompatible,
}

impl ReviewStatus {
    pub fn label(self) -> &'static str {
        match self {
            Self::Service(status) => status.label(),
            Self::Denied => "安装计划被拒绝：发行未批准",
            Self::PeerUnverified => "安装计划被拒绝：会话未核验",
            Self::Busy => "已有计划或确认正在处理",
            Self::NonexecutingPlanDiscarded => "非执行计划已核验并取消；未安装",
            Self::Unresolved => "计划结果未确认；请勿重复请求",
            Self::Incompatible => "安装计划协议不兼容；未执行",
        }
    }
}

fn valid_token(token: &str) -> bool {
    token.len() == 32
        && token.bytes().all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
        && token.bytes().any(|b| b != b'0')
}

/// The same connection/unique owner is used for the complete read-only
/// preflight. A plan is consumed by cancellation, never by execution.
/// This is intentionally not the future authorized VM confirmation flow.
pub(crate) fn review_on(connection: &Connection, owner: &str, action: ReviewAction) -> ReviewStatus {
    let Ok(proxy) = Proxy::new(connection, owner, PATH, NAME) else {
        return ReviewStatus::Incompatible;
    };
    let reply: Result<(String, String), _> = proxy.call(action.method(), &());
    let Ok((status, token)) = reply else { return ReviewStatus::Unresolved; };
    match (status.as_str(), token.as_str()) {
        ("RELEASE_NOT_APPROVED", "NO_PLAN") => ReviewStatus::Denied,
        ("UNVERIFIED_PEER", "NO_PLAN") => ReviewStatus::PeerUnverified,
        ("PREPARATION_BUSY", "NO_PLAN") => ReviewStatus::Busy,
        ("PREPARED_NONEXECUTABLE", token) if valid_token(token) => {
            let cancelled: Result<String, _> = proxy.call("CancelPrepared", &(token,));
            if matches!(cancelled, Ok(ref status) if status == "CANCELLED") {
                ReviewStatus::NonexecutingPlanDiscarded
            } else {
                ReviewStatus::Unresolved
            }
        }
        _ => ReviewStatus::Incompatible,
    }
}

fn review_system(action: ReviewAction) -> ReviewStatus {
    let (connection, owner) = match system_owner() {
        Ok(value) => value,
        Err(status) => return ReviewStatus::Service(status),
    };
    // Never interpret a new capability tuple as approval. The only
    // recognized system service is still the nonexecuting protocol.
    if !matches!(read(&connection, &owner), Ok(CapabilityStatus::ReleaseNotApproved))
        || !owner_valid(&connection, &owner)
    {
        return ReviewStatus::Incompatible;
    }
    let result = review_on(&connection, &owner, action);
    if !owner_valid(&connection, &owner) {
        return ReviewStatus::Unresolved;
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

fn bounded<T: Send + 'static>(
    task: impl FnOnce() -> T + Send + 'static,
) -> Result<T, CapabilityStatus> {
    if RUNNING.compare_exchange(false, true, Ordering::AcqRel, Ordering::Acquire).is_err() {
        return Err(CapabilityStatus::Busy);
    }
    let (tx, rx) = mpsc::sync_channel(1);
    let spawn = std::thread::Builder::new().name("broker-review".into()).spawn(move || {
        let _guard = WorkerGuard;
        let _ = tx.send(task());
    });
    if spawn.is_err() {
        RUNNING.store(false, Ordering::Release);
        return Err(CapabilityStatus::Unavailable);
    }
    match rx.recv_timeout(Duration::from_secs(6)) {
        Ok(status) => Ok(status),
        Err(mpsc::RecvTimeoutError::Timeout) => Err(CapabilityStatus::TimedOut),
        Err(mpsc::RecvTimeoutError::Disconnected) => Err(CapabilityStatus::Unavailable),
    }
}

pub fn inspect_bounded() -> CapabilityStatus {
    bounded(inspect_system).unwrap_or_else(|status| status)
}

pub fn review_bounded(action: ReviewAction) -> ReviewStatus {
    match bounded(move || review_system(action)) {
        Ok(status) => status,
        Err(CapabilityStatus::TimedOut | CapabilityStatus::Unavailable) => ReviewStatus::Unresolved,
        Err(status) => ReviewStatus::Service(status),
    }
}
