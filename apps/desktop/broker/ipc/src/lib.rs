//! Source-only fixed package protocol and bounded preparation lifecycle.
//! The default backend is permanently release-denied. There is no daemon,
//! system-bus registration, interactive authorization or package mutation.
//! A positive preparation is reachable only from this crate's test fixture.

#[path = "../../transaction.rs"]
pub mod transaction;

use std::fmt::Write;
use std::sync::Mutex;
use std::time::{Duration, Instant};
use transaction::{
    Action, Authorization, Plan, PostState, Snapshot, SystemOperations, Unverified, prepare,
};

pub const BUS_NAME: &str = "org.lanveriq.Agent.Package1";
pub const OBJECT_PATH: &str = "/org/lanveriq/Agent/Package1";
pub const INTERFACE: &str = BUS_NAME;
pub const PROTOCOL_VERSION: u32 = 1;

const BLOCKED: &str = "RELEASE_NOT_APPROVED";
const INVALID: &str = "UNVERIFIED_PEER";
const NO_PLAN: &str = "NO_PLAN";
const BUSY: &str = "PREPARATION_BUSY";
const PREPARED: &str = "PREPARED_NONEXECUTABLE";
const CANCELLED: &str = "CANCELLED";
const TTL: Duration = Duration::from_secs(60);

// There is intentionally no external constructor taking an authority provider.
// A missing or unapproved publisher is not a synthetic successful observation.
struct Unapproved;
impl SystemOperations for Unapproved {
    fn observe(&mut self, _: &str) -> Result<Snapshot, Unverified> {
        Err(Unverified)
    }
    fn authorize(&mut self, _: &Plan) -> Result<Authorization, Unverified> {
        Err(Unverified)
    }
    fn apply(&mut self, _: &Plan) -> Result<(), Unverified> {
        Err(Unverified)
    }
    fn verify_post(&mut self, _: &Plan) -> Result<PostState, Unverified> {
        Err(Unverified)
    }
}

struct Pending {
    plan: Plan,
    expires: Instant,
}

struct State {
    backend: Box<dyn SystemOperations + Send>,
    pending: Option<Pending>,
}

impl State {
    fn expire(&mut self, now: Instant) {
        if self.pending.as_ref().is_some_and(|p| now >= p.expires) {
            self.pending = None;
        }
    }

    fn prepare(&mut self, sender: &str, action: Action) -> (String, String) {
        self.expire(Instant::now());
        if self.pending.is_some() {
            return response(BUSY);
        }
        // No client-generated ID. The existing locked getrandom library
        // uses OS entropy; failure is an explicit refusal.
        let mut id = [0; 16];
        if getrandom::fill(&mut id).is_err() || id == [0; 16] {
            return response(INVALID);
        }
        let Ok(plan) = prepare(&mut *self.backend, sender, id, action) else {
            return response(BLOCKED);
        };
        let mut token = String::with_capacity(32);
        for byte in plan.id() {
            write!(&mut token, "{byte:02x}").expect("writing to String is infallible");
        }
        self.pending = Some(Pending {
            plan,
            expires: Instant::now() + TTL,
        });
        (PREPARED.into(), token)
    }

    fn cancel(&mut self, sender: &str, token: &str) -> String {
        self.expire(Instant::now());
        if token.len() != 32
            || !token.bytes().all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
        {
            return NO_PLAN.into();
        }
        let Some(pending) = &self.pending else {
            return NO_PLAN.into();
        };
        if pending.plan.before().peer.unique_bus_name != sender {
            return NO_PLAN.into();
        }
        let mut expected = String::with_capacity(32);
        for byte in pending.plan.id() {
            write!(&mut expected, "{byte:02x}").expect("writing to String is infallible");
        }
        if expected != token {
            return NO_PLAN.into();
        }
        self.pending = None;
        CANCELLED.into()
    }
}

fn response(status: &str) -> (String, String) {
    (status.into(), NO_PLAN.into())
}

pub struct PackageApi {
    state: Mutex<State>,
}

impl Default for PackageApi {
    fn default() -> Self {
        Self {
            state: Mutex::new(State {
                backend: Box::new(Unapproved),
                pending: None,
            }),
        }
    }
}

impl PackageApi {
    fn prepare_request(
        &self,
        header: zbus::message::Header<'_>,
        action: Action,
    ) -> (String, String) {
        let Some(sender) = header.sender() else {
            return response(INVALID);
        };
        let Ok(mut state) = self.state.lock() else {
            return response(INVALID);
        };
        // Sender comes exclusively from zbus's actual message header.
        // Private bus tests never consult system bus or logind identities.
        state.prepare(sender.as_str(), action)
    }
}

#[zbus::interface(name = "org.lanveriq.Agent.Package1")]
impl PackageApi {
    fn get_capabilities(&self) -> (u32, bool, bool, bool, String) {
        (PROTOCOL_VERSION, false, false, false, BLOCKED.into())
    }

    fn prepare_install(&self, #[zbus(header)] header: zbus::message::Header<'_>) -> (String, String) {
        self.prepare_request(header, Action::Install)
    }

    fn prepare_upgrade(&self, #[zbus(header)] header: zbus::message::Header<'_>) -> (String, String) {
        self.prepare_request(header, Action::Upgrade)
    }

    fn prepare_remove(&self, #[zbus(header)] header: zbus::message::Header<'_>) -> (String, String) {
        self.prepare_request(header, Action::Remove)
    }

    // Only the owner of an unexecuted preparation may discard it.
    // This never cancels, rolls back or clears a durable OS transaction.
    fn cancel_prepared(
        &self,
        token: &str,
        #[zbus(header)] header: zbus::message::Header<'_>,
    ) -> String {
        let Some(sender) = header.sender() else {
            return NO_PLAN.into();
        };
        let Ok(mut state) = self.state.lock() else {
            return NO_PLAN.into();
        };
        state.cancel(sender.as_str(), token)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use transaction::{Installed, Peer, Release};
    use zbus::blocking::{Connection, Proxy, connection::Builder};

    // Only compiled in the test binary. No root, package command, OS grant
    // or release keys. It proves the actual coordinator/transport binding.
    struct Synthetic;
    impl SystemOperations for Synthetic {
        fn observe(&mut self, sender: &str) -> Result<Snapshot, Unverified> {
            Ok(Snapshot {
                peer: Peer {
                    unique_bus_name: sender.into(),
                    uid: 1000,
                    pid: 123,
                    start_ticks: 9,
                    active_local_session: "synthetic".into(),
                },
                release: Release {
                    version: "0.1.0~dev1".into(),
                    archive: [1; 32],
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
            panic!("prepare must never authorize")
        }
        fn apply(&mut self, _: &Plan) -> Result<(), Unverified> {
            panic!("prepare must never mutate")
        }
        fn verify_post(&mut self, _: &Plan) -> Result<PostState, Unverified> {
            panic!("prepare must never mutate")
        }
    }

    fn synthetic_state() -> State {
        State {
            backend: Box::new(Synthetic),
            pending: None,
        }
    }

    #[test]
    fn private_bus_default_never_creates_plan_or_grant() {
        assert!(std::env::var_os("DBUS_SESSION_BUS_ADDRESS").is_some());
        let _server = Builder::session()
            .unwrap()
            .name(BUS_NAME)
            .unwrap()
            .serve_at(OBJECT_PATH, PackageApi::default())
            .unwrap()
            .build()
            .unwrap();
        let client = Connection::session().unwrap();
        let proxy = Proxy::new(&client, BUS_NAME, OBJECT_PATH, INTERFACE).unwrap();
        let caps: (u32, bool, bool, bool, String) = proxy.call("GetCapabilities", &()).unwrap();
        assert_eq!(caps, (1, false, false, false, BLOCKED.into()));
        for name in ["PrepareInstall", "PrepareUpgrade", "PrepareRemove"] {
            let reply: (String, String) = proxy.call(name, &()).unwrap();
            assert_eq!(reply, response(BLOCKED));
            let extra: Result<(String, String), _> = proxy.call(name, &("arbitrary",));
            assert!(extra.is_err());
        }
        let reply: String = proxy.call("CancelPrepared", &("00000000000000000000000000000001",)).unwrap();
        assert_eq!(reply, NO_PLAN);
        for name in ["Execute", "Cancel", "Start", "Enable", "Purge", "RunCommand"] {
            let reply: Result<String, _> = proxy.call(name, &());
            assert!(reply.is_err());
        }
        let introspection = Proxy::new(
            &client,
            BUS_NAME,
            OBJECT_PATH,
            "org.freedesktop.DBus.Introspectable",
        )
        .unwrap();
        let xml: String = introspection.call("Introspect", &()).unwrap();
        for method in ["GetCapabilities", "PrepareInstall", "PrepareUpgrade", "PrepareRemove", "CancelPrepared"] {
            assert!(xml.contains(&format!("method name=\"{method}\"")));
        }
        for method in ["Execute", "Cancel", "Start", "Enable", "Purge", "RunCommand"] {
            assert!(!xml.contains(&format!("method name=\"{method}\"")));
        }
    }

    #[test]
    fn private_bus_binds_one_nonexecuting_plan_to_actual_sender() {
        assert!(std::env::var_os("DBUS_SESSION_BUS_ADDRESS").is_some());
        let name = "org.lanveriq.Agent.Package1.TestOnly";
        let _server = Builder::session()
            .unwrap()
            .name(name)
            .unwrap()
            .serve_at(
                OBJECT_PATH,
                PackageApi {
                    state: Mutex::new(synthetic_state()),
                },
            )
            .unwrap()
            .build()
            .unwrap();
        let first = Connection::session().unwrap();
        let second = Connection::session().unwrap();
        assert_ne!(first.unique_name(), second.unique_name());
        let a = Proxy::new(&first, name, OBJECT_PATH, INTERFACE).unwrap();
        let b = Proxy::new(&second, name, OBJECT_PATH, INTERFACE).unwrap();
        let invalid: (String, String) = a.call("PrepareUpgrade", &()).unwrap();
        assert_eq!(invalid, response(BLOCKED));
        let (status, token): (String, String) = a.call("PrepareInstall", &()).unwrap();
        assert_eq!(status, PREPARED);
        assert_eq!(token.len(), 32);
        let busy: (String, String) = b.call("PrepareInstall", &()).unwrap();
        assert_eq!(busy, response(BUSY));
        let refused: String = b.call("CancelPrepared", &(&token,)).unwrap();
        assert_eq!(refused, NO_PLAN);
        let refused: String = a.call("CancelPrepared", &("invalid",)).unwrap();
        assert_eq!(refused, NO_PLAN);
        let cancelled: String = a.call("CancelPrepared", &(&token,)).unwrap();
        assert_eq!(cancelled, CANCELLED);
        let replay: String = a.call("CancelPrepared", &(&token,)).unwrap();
        assert_eq!(replay, NO_PLAN);
        let (status, next): (String, String) = b.call("PrepareInstall", &()).unwrap();
        assert_eq!(status, PREPARED);
        assert_ne!(token, next);
        let unavailable: Result<String, _> = b.call("Execute", &(&next,));
        assert!(unavailable.is_err());
    }

    #[test]
    fn expired_preparation_cannot_be_cancelled_or_reused() {
        let mut state = synthetic_state();
        let (status, token) = state.prepare(":1.42", Action::Install);
        assert_eq!(status, PREPARED);
        state.pending.as_mut().unwrap().expires = Instant::now();
        assert_eq!(state.cancel(":1.42", &token), NO_PLAN);
        let (status, fresh) = state.prepare(":1.42", Action::Install);
        assert_eq!(status, PREPARED);
        assert_ne!(token, fresh);
    }
}
