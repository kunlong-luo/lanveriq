//! Read-only client candidate for the desktop installation wizard.
//! No package action, caller-supplied address, command or authority token.
//! Capability observations NEVER enable installation in this version.
use std::time::Duration;
use zbus::blocking::{Connection, Proxy, connection::Builder};

const NAME: &str = "org.lanveriq.Agent.Package1";
const PATH: &str = "/org/lanveriq/Agent/Package1";
const DAEMON: &str = "org.freedesktop.DBus";
const DAEMON_PATH: &str = "/org/freedesktop/DBus";

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum CapabilityStatus {
    Unavailable,
    UnverifiedService,
    Incompatible,
    ReleaseNotApproved,
}

impl CapabilityStatus {
    pub const fn label(self) -> &'static str {
        match self {
            Self::Unavailable => "安装服务尚不可用",
            Self::UnverifiedService => "无法核验安装服务身份",
            Self::Incompatible => "安装服务协议或权限状态不兼容",
            Self::ReleaseNotApproved => "正式发行尚未批准",
        }
    }
}

fn classify(reply: (u32, bool, bool, bool, String)) -> CapabilityStatus {
    match reply {
        (1, false, false, false, reason) if reason == "RELEASE_NOT_APPROVED" => {
            CapabilityStatus::ReleaseNotApproved
        }
        _ => CapabilityStatus::Incompatible,
    }
}

fn read(connection: &Connection, owner: &str) -> Result<CapabilityStatus, zbus::Error> {
    let proxy = Proxy::new(connection, owner, PATH, NAME)?;
    let reply: (u32, bool, bool, bool, String) = proxy.call("GetCapabilities", &())?;
    Ok(classify(reply))
}

/// Call only from a background worker. Method calls have a fixed timeout;
/// the GUI must independently bound connection setup/worker lifetime.
/// An absent name is not activated. Pin the unique owner, verify root UID
/// and check ownership again; this is NOT signed service attestation.
pub fn inspect_system() -> CapabilityStatus {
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

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn private_transport_and_all_capability_combinations_remain_denied() {
        let name = "org.lanveriq.Agent.Package1.ClientTest";
        let server = Builder::session().unwrap().name(name).unwrap()
            .serve_at(PATH, crate::PackageApi::default()).unwrap().build().unwrap();
        let connection = Connection::session().unwrap();
        let owner = server.unique_name().unwrap();
        assert_eq!(read(&connection, owner.as_str()).unwrap(), CapabilityStatus::ReleaseNotApproved);
        for mask in 0..8 {
            for version in [0, 1, 2] {
                let expected = if version == 1 && mask == 0 {
                    CapabilityStatus::ReleaseNotApproved
                } else {
                    CapabilityStatus::Incompatible
                };
                assert_eq!(classify((version, mask & 1 != 0, mask & 2 != 0,
                    mask & 4 != 0, "RELEASE_NOT_APPROVED".into())), expected);
            }
        }
        assert_eq!(classify((1, false, false, false, "other".into())), CapabilityStatus::Incompatible);
    }
}
