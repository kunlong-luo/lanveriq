//! Product protocol candidate. No service activation, root binary,
//! package mutations, interactive authorization or release trust provider.
//! Registration is exercised only on a private CI session bus.
//! A reviewed system-bus bootstrap must be implemented separately.

pub const BUS_NAME: &str = "org.lanveriq.Agent.Package1";
pub const OBJECT_PATH: &str = "/org/lanveriq/Agent/Package1";
pub const INTERFACE: &str = BUS_NAME;
pub const PROTOCOL_VERSION: u32 = 1;

const BLOCKED: &str = "RELEASE_NOT_APPROVED";
const INVALID: &str = "UNVERIFIED_PEER";
const NO_PLAN: &str = "NO_PLAN";

#[derive(Default)]
pub struct PackageApi;

// No caller-supplied peer, command, path, package name, version or credentials.
// At this stage the publisher gate is permanently closed. Even a genuine
// bus sender receives no plan, so there is no Execute/Cancel capability.
#[zbus::interface(name = "org.lanveriq.Agent.Package1")]
impl PackageApi {
    fn get_capabilities(&self) -> (u32, bool, bool, bool, String) {
        (PROTOCOL_VERSION, false, false, false, BLOCKED.into())
    }

    fn prepare_install(&self, #[zbus(header)] header: zbus::message::Header<'_>) -> (String, String) {
        blocked_request(header)
    }

    fn prepare_upgrade(&self, #[zbus(header)] header: zbus::message::Header<'_>) -> (String, String) {
        blocked_request(header)
    }

    fn prepare_remove(&self, #[zbus(header)] header: zbus::message::Header<'_>) -> (String, String) {
        blocked_request(header)
    }
}

fn blocked_request(header: zbus::message::Header<'_>) -> (String, String) {
    // zbus extracts header from the actual received message. This validates
    // only presence of the sender, not UID, active session or permission.
    // Do not query system bus identities from a private/session bus.
    if header.sender().is_none() {
        return (INVALID.into(), NO_PLAN.into());
    }
    (BLOCKED.into(), NO_PLAN.into())
}

#[cfg(test)]
mod tests {
    use super::*;
    use zbus::blocking::{Connection, Proxy, connection::Builder};

    #[test]
    fn private_bus_fixed_methods_never_create_plan_or_grant() {
        // Test must be invoked by dbus-run-session in CI. No system-bus
        // connection is made and no OS policy is installed.
        assert!(std::env::var_os("DBUS_SESSION_BUS_ADDRESS").is_some());
        let _server = Builder::session()
            .unwrap()
            .name(BUS_NAME)
            .unwrap()
            .serve_at(OBJECT_PATH, PackageApi)
            .unwrap()
            .build()
            .unwrap();
        let client = Connection::session().unwrap();
        let proxy = Proxy::new(&client, BUS_NAME, OBJECT_PATH, INTERFACE).unwrap();
        let caps: (u32, bool, bool, bool, String) =
            proxy.call("GetCapabilities", &()).unwrap();
        assert_eq!(caps, (1, false, false, false, BLOCKED.into()));
        for name in ["PrepareInstall", "PrepareUpgrade", "PrepareRemove"] {
            let reply: (String, String) = proxy.call(name, &()).unwrap();
            assert_eq!(reply, (BLOCKED.into(), NO_PLAN.into()));
            let extra: Result<(String, String), _> = proxy.call(name, &("arbitrary",));
            assert!(extra.is_err(), "unexpected arguments accepted");
        }
        for name in ["Execute", "Cancel", "Start", "Enable", "Purge", "RunCommand"] {
            let reply: Result<String, _> = proxy.call(name, &());
            assert!(reply.is_err(), "unreviewed method exported");
        }
        let introspection = Proxy::new(
            &client,
            BUS_NAME,
            OBJECT_PATH,
            "org.freedesktop.DBus.Introspectable",
        )
        .unwrap();
        let xml: String = introspection.call("Introspect", &()).unwrap();
        for method in ["GetCapabilities", "PrepareInstall", "PrepareUpgrade", "PrepareRemove"] {
            assert!(xml.contains(&format!("method name=\"{method}\"")));
        }
        for method in ["Execute", "Cancel", "Start", "Enable", "Purge", "RunCommand"] {
            assert!(!xml.contains(&format!("method name=\"{method}\"")));
        }
    }
}
