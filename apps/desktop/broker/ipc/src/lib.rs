//! Source-only fixed package protocol and bounded preparation lifecycle.
//! The default backend is permanently release-denied. The system-socket
//! review registration is source-only: no daemon, activation or mutation.
//! A positive preparation is reachable only from this crate's test fixture.

#[path = "../../transaction.rs"]
pub mod transaction;
mod native;
mod policy;
pub mod client;
pub mod release;
pub mod host_state;
mod retained;
pub mod review;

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
const REVIEW_UNRESOLVED: &str = "REVIEW_UNRESOLVED";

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
    // True from consumption until a definitive review result. An interrupted
    // future leaves it true. This is in-memory review exclusion only, not
    // the durable reservation required before any package mutation.
    confirming: bool,
}

impl State {
    fn expire(&mut self, now: Instant) {
        if self.pending.as_ref().is_some_and(|p| now >= p.expires) {
            self.pending = None;
        }
    }

    fn prepare(
        &mut self,
        sender: &str,
        action: Action,
        transport: Option<&native::TransportPeer>,
        system_peer: Option<&transaction::Peer>,
    ) -> (String, String) {
        self.expire(Instant::now());
        if self.pending.is_some() || self.confirming {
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
        if let Some(peer) = transport {
            let observed = &plan.before().peer;
            if observed.uid != peer.uid || observed.pid != peer.pid || observed.start_ticks != peer.start {
                return response(INVALID);
            }
        }
        if system_peer.is_some_and(|peer| plan.before().peer != *peer) {
            return response(INVALID);
        }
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

    fn take_owned(&mut self, sender: &str, token: &str) -> Option<Plan> {
        self.expire(Instant::now());
        if token.len() != 32
            || !token.bytes().all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
        {
            return None;
        }
        let pending = self.pending.as_ref()?;
        if pending.plan.before().peer.unique_bus_name != sender {
            return None;
        }
        let mut expected = String::with_capacity(32);
        for byte in pending.plan.id() {
            write!(&mut expected, "{byte:02x}").expect("writing to String is infallible");
        }
        if expected != token {
            return None;
        }
        self.pending.take().map(|p| p.plan)
    }

    fn begin_confirmation(&mut self, sender: &str, token: &str) -> Result<Plan, &'static str> {
        if self.confirming {
            return Err(NO_PLAN);
        }
        let plan = self.take_owned(sender, token).ok_or(NO_PLAN)?;
        // Consume the token even if the observed state changed. Never
        // request a system prompt for an obsolete preparation.
        if !matches!(self.backend.observe(sender), Ok(current) if current == *plan.before()) {
            return Err(BLOCKED);
        }
        self.confirming = true;
        Ok(plan)
    }

    // A definite OS response does not prove the prepared snapshot is
    // still current. Re-observe before releasing the confirmation slot.
    // This remains a review-only endpoint: no result grants execution.
    fn finish_confirmation(&mut self, plan: &Plan) -> Result<(), &'static str> {
        if !self.confirming {
            return Err(NO_PLAN);
        }
        let current = self.backend.observe(&plan.before().peer.unique_bus_name)
            .map_err(|_| REVIEW_UNRESOLVED)?;
        self.confirming = false;
        if current != *plan.before() {
            return Err(BLOCKED);
        }
        Ok(())
    }

    fn cancel(&mut self, sender: &str, token: &str) -> String {
        if self.take_owned(sender, token).is_some() {
            CANCELLED.into()
        } else {
            NO_PLAN.into()
        }
    }
}

fn response(status: &str) -> (String, String) {
    (status.into(), NO_PLAN.into())
}

pub struct PackageApi {
    state: Mutex<State>,
    system_review: bool,
}

impl Default for PackageApi {
    fn default() -> Self {
        Self {
            state: Mutex::new(State {
                backend: Box::new(Unapproved),
                pending: None,
                confirming: false,
            }),
            system_review: false,
        }
    }
}

/// Review-only system endpoint candidate. Fixed OS socket, no ambient
/// DBUS_SYSTEM_BUS_ADDRESS, no daemon or activation file is provided.
/// The only backend is Unapproved; even a verified logind peer cannot
/// obtain a plan, invoke Polkit interaction or perform a mutation.
pub async fn bind_system_review() -> zbus::Result<zbus::Connection> {
    let api = PackageApi {
        system_review: true,
        ..PackageApi::default()
    };
    zbus::connection::Builder::address("unix:path=/run/dbus/system_bus_socket")?
        .method_timeout(Duration::from_secs(60))
        .name(BUS_NAME)?
        .serve_at(OBJECT_PATH, api)?
        .build()
        .await
}

impl PackageApi {
    async fn prepare_request(
        &self,
        connection: &zbus::Connection,
        header: zbus::message::Header<'_>,
        action: Action,
    ) -> (String, String) {
        let Some(sender) = header.sender() else {
            return response(INVALID);
        };
        // Native bus/kernel identity from the actual receiving connection.
        // Private bus is NEVER a source of system logind authority.
        let Ok(peer) = native::transport(connection, sender.as_str()).await else {
            return response(INVALID);
        };
        let system_peer = if self.system_review {
            match native::system_peer(connection, sender.as_str()).await {
                Ok(peer) => Some(peer),
                Err(_) => return response(INVALID),
            }
        } else {
            None
        };
        let Ok(mut state) = self.state.lock() else {
            return response(INVALID);
        };
        state.prepare(sender.as_str(), action, Some(&peer), system_peer.as_ref())
    }
}

#[zbus::interface(name = "org.lanveriq.Agent.Package1")]
impl PackageApi {
    fn get_capabilities(&self) -> (u32, bool, bool, bool, String) {
        (PROTOCOL_VERSION, false, false, false, BLOCKED.into())
    }

    async fn prepare_install(
        &self,
        #[zbus(connection)] connection: &zbus::Connection,
        #[zbus(header)] header: zbus::message::Header<'_>,
    ) -> (String, String) {
        self.prepare_request(connection, header, Action::Install).await
    }

    async fn prepare_upgrade(
        &self,
        #[zbus(connection)] connection: &zbus::Connection,
        #[zbus(header)] header: zbus::message::Header<'_>,
    ) -> (String, String) {
        self.prepare_request(connection, header, Action::Upgrade).await
    }

    async fn prepare_remove(
        &self,
        #[zbus(connection)] connection: &zbus::Connection,
        #[zbus(header)] header: zbus::message::Header<'_>,
    ) -> (String, String) {
        self.prepare_request(connection, header, Action::Remove).await
    }

    // Confirmation consumes the owned plan before any await. Private bus
    // never invokes a system policy prompt. The only shipped backend is
    // Unapproved, so the actual system path cannot prepare a plan yet.
    // Even OS YES returns RELEASE_NOT_APPROVED, never an execution grant.
    async fn confirm_prepared(
        &self,
        token: &str,
        #[zbus(connection)] connection: &zbus::Connection,
        #[zbus(header)] header: zbus::message::Header<'_>,
    ) -> String {
        let Some(sender) = header.sender() else {
            return NO_PLAN.into();
        };
        let plan = {
            let Ok(mut state) = self.state.lock() else {
                return NO_PLAN.into();
            };
            state.begin_confirmation(sender.as_str(), token)
        };
        let plan = match plan {
            Ok(plan) => plan,
            Err(status) => return status.into(),
        };
        let result = if !self.system_review {
            Ok(policy::Observation::OsYesNotApproved)
        } else {
            let cancellation_id = format!("lanveriq-{token}");
            policy::review_plan(connection, &plan, &cancellation_id).await
        };
        // No mutex held during native D-Bus awaits. A dropped future, failed
        // native query, cancellation uncertainty or changed peer keeps the
        // review slot blocked for this service lifetime. No OS transaction
        // has been invoked. A restart cannot grant release authorization.
        let status = match result {
            Ok(policy::Observation::Denied) => "POLKIT_DENIED",
            Ok(policy::Observation::Challenge) => "POLKIT_CHALLENGE",
            Ok(policy::Observation::Dismissed) => CANCELLED,
            Ok(policy::Observation::OsYesNotApproved) => BLOCKED,
            Err(_) => return REVIEW_UNRESOLVED.into(),
        };
        let Ok(mut state) = self.state.lock() else {
            return REVIEW_UNRESOLVED.into();
        };
        match state.finish_confirmation(&plan) {
            Ok(()) => status.into(),
            Err(status) => status.into(),
        }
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
    struct Synthetic {
        uid: u32,
        pid: u32,
        start: u64,
    }
    impl SystemOperations for Synthetic {
        fn observe(&mut self, sender: &str) -> Result<Snapshot, Unverified> {
            Ok(Snapshot {
                peer: Peer {
                    unique_bus_name: sender.into(),
                    uid: self.uid,
                    pid: self.pid,
                    start_ticks: self.start,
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
        let status = std::fs::read_to_string("/proc/self/status").unwrap();
        let uid: u32 = status.lines().find_map(|l| l.strip_prefix("Uid:"))
            .unwrap().split_ascii_whitespace().next().unwrap().parse().unwrap();
        let pid = std::process::id();
        let start = transaction::os_peer::verify_kernel(pid, uid).unwrap();
        State {
            backend: Box::new(Synthetic { uid, pid, start }),
            pending: None,
            confirming: false,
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
                    system_review: false,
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
        let other: String = a.call("ConfirmPrepared", &(&next,)).unwrap();
        assert_eq!(other, NO_PLAN);
        let confirm: String = b.call("ConfirmPrepared", &(&next,)).unwrap();
        assert_eq!(confirm, BLOCKED);
        let replay: String = b.call("ConfirmPrepared", &(&next,)).unwrap();
        assert_eq!(replay, NO_PLAN);
        let unavailable: Result<String, _> = b.call("Execute", &(&next,));
        assert!(unavailable.is_err());
    }

    struct PolicyTestApi;

    #[zbus::interface(name = "org.lanveriq.Agent.Package1.PolicyTest")]
    impl PolicyTestApi {
        async fn probe(
            &self,
            #[zbus(connection)] connection: &zbus::Connection,
            #[zbus(header)] header: zbus::message::Header<'_>,
        ) -> String {
            let Some(sender) = header.sender() else {
                return "UNVERIFIED".into();
            };
            match policy::test_native_denial(connection, sender.as_str()).await {
                Ok(policy::Observation::Denied) => "NATIVE_DENIED".into(),
                _ => "UNVERIFIED".into(),
            }
        }
    }

    #[test]
    #[ignore = "invoked as nonroot child by disposable system bus fixture"]
    fn isolated_nonroot_desktop_capability_probe() {
        assert!(std::path::Path::new("/.dockerenv").is_file());
        assert!(!std::path::Path::new("/run/systemd/system").exists());
        let pid = std::process::id();
        let status = std::fs::read_to_string("/proc/self/status").unwrap();
        let uid: u32 = status.lines().find_map(|l| l.strip_prefix("Uid:"))
            .unwrap().split_ascii_whitespace().next().unwrap().parse().unwrap();
        assert_eq!(uid, 65534);
        assert!(transaction::os_peer::verify_kernel(pid, uid).is_ok());
        let expected = match std::env::var("LANVERIQ_CI_CAPABILITY_EXPECTED").as_deref() {
            Ok("absent") => client::CapabilityStatus::Unavailable,
            Ok("denied") => client::CapabilityStatus::ReleaseNotApproved,
            _ => panic!("unrecognized isolated test expectation"),
        };
        assert_eq!(client::inspect_bounded(), expected);
        println!("PASS: nonroot shared desktop client observed {expected:?}");
    }

    fn probe_desktop_client(expected: &str) {
        let output = std::process::Command::new("/usr/sbin/runuser")
            .args(["-u", "nobody", "--", "/usr/bin/env",
                &format!("LANVERIQ_CI_CAPABILITY_EXPECTED={expected}"),
                "/mnt/lanveriq-ipc-tests", "--ignored", "--exact",
                "tests::isolated_nonroot_desktop_capability_probe", "--nocapture"])
            .output().unwrap();
        let stdout = String::from_utf8(output.stdout).unwrap();
        assert!(output.status.success(), "child probe failed: {stdout} {}", String::from_utf8_lossy(&output.stderr));
        assert!(stdout.contains("1 passed"));
        assert!(stdout.contains("PASS: nonroot shared desktop client observed"));
        print!("{stdout}");
    }

    #[test]
    #[ignore = "requires disposable networkless OCI with isolated system bus"]
    fn isolated_system_bus_rejects_missing_logind_and_root() {
        assert_eq!(std::env::var("LANVERIQ_SYSTEM_REVIEW_OCI").as_deref(), Ok("disposable-only"));
        assert!(std::path::Path::new("/.dockerenv").is_file());
        assert!(!std::path::Path::new("/run/systemd/system").exists());
        // Reuse the same OCI to check real dpkg absence and refusal when
        // there is no systemd. No fake clean-service or package evidence.
        host_state::tests::real_package_absence_and_no_systemd_refuse();
        probe_desktop_client("absent");
        let _server = Builder::address("unix:path=/run/dbus/system_bus_socket")
            .unwrap()
            .name(BUS_NAME)
            .unwrap()
            .serve_at(OBJECT_PATH, PackageApi { system_review: true, ..PackageApi::default() })
            .unwrap()
            .serve_at("/org/lanveriq/Agent/Package1/PolicyTest", PolicyTestApi)
            .unwrap()
            .build()
            .unwrap();
        // Actual system bus daemon. The test must not be green if logind
        // happens to be running or the gdbus request is only a transport error.
        let client = Builder::address("unix:path=/run/dbus/system_bus_socket")
            .unwrap().build().unwrap();
        let bus = Proxy::new(&client, "org.freedesktop.DBus", "/org/freedesktop/DBus",
            "org.freedesktop.DBus").unwrap();
        let logind: bool = bus.call("NameHasOwner", &("org.freedesktop.login1",)).unwrap();
        assert!(!logind);
        probe_desktop_client("denied");
        let proxy = Proxy::new(&client, BUS_NAME, OBJECT_PATH, INTERFACE).unwrap();
        let root: (String, String) = proxy.call("PrepareInstall", &()).unwrap();
        assert_eq!(root, response(INVALID));
        for method in ["PrepareInstall", "PrepareUpgrade", "PrepareRemove"] {
            let output = std::process::Command::new("/usr/sbin/runuser")
                .args(["-u", "nobody", "--", "/usr/bin/gdbus", "call", "--system",
                    "--dest", BUS_NAME, "--object-path", OBJECT_PATH, "--method",
                    &format!("{INTERFACE}.{method}")])
                .output().unwrap();
            assert!(output.status.success(), "system bus request failed");
            assert_eq!(String::from_utf8(output.stdout).unwrap().trim(),
                "('UNVERIFIED_PEER', 'NO_PLAN')");
        }
        assert!(!std::path::Path::new("/usr/bin/lanveriq-agent").exists());
        println!("PASS: actual isolated system bus root/no-logind refusals, no package or grant");
        let result = std::process::Command::new("/usr/sbin/runuser")
            .args(["-u", "nobody", "--", "/usr/bin/gdbus", "call", "--system",
                "--dest", BUS_NAME, "--object-path", "/org/lanveriq/Agent/Package1/PolicyTest",
                "--method", "org.lanveriq.Agent.Package1.PolicyTest.Probe"])
            .output().unwrap();
        assert!(result.status.success(), "native Polkit request transport failed");
        assert_eq!(String::from_utf8(result.stdout).unwrap().trim(), "('NATIVE_DENIED',)");
        println!("PASS: same-bus typed native Polkit CheckAuthorization returned explicit DENIED");
        drop(proxy);
        drop(_server);
        probe_desktop_client("absent");
    }

    #[test]
    fn confirmation_excludes_new_preparation_until_definitive_result() {
        let mut state = synthetic_state();
        let (status, token) = state.prepare(":1.42", Action::Install, None, None);
        assert_eq!(status, PREPARED);
        assert!(matches!(state.begin_confirmation(":1.43", &token), Err(NO_PLAN)));
        let plan = state.begin_confirmation(":1.42", &token).unwrap();
        assert_eq!(plan.action(), Action::Install);
        assert!(state.confirming);
        // No new plan while native authentication is in flight, even
        // when an old token is cancelled, replayed, or its TTL elapses.
        state.expire(Instant::now() + TTL);
        assert_eq!(state.cancel(":1.42", &token), NO_PLAN);
        assert!(matches!(state.begin_confirmation(":1.42", &token), Err(NO_PLAN)));
        assert_eq!(state.prepare(":1.43", Action::Install, None, None), response(BUSY));
        assert_eq!(state.finish_confirmation(&plan), Ok(()));
        let (status, fresh) = state.prepare(":1.43", Action::Install, None, None);
        assert_eq!(status, PREPARED);
        assert_ne!(fresh, token);
    }

    #[test]
    fn confirmation_rechecks_after_review_and_refuses_unverified_state() {
        let mut state = synthetic_state();
        let (status, token) = state.prepare(":1.42", Action::Install, None, None);
        assert_eq!(status, PREPARED);
        let plan = state.begin_confirmation(":1.42", &token).unwrap();
        let peer = &plan.before().peer;
        state.backend = Box::new(Synthetic {
            uid: peer.uid,
            pid: peer.pid,
            start: peer.start_ticks + 1,
        });
        assert_eq!(state.finish_confirmation(&plan), Err(BLOCKED));
        assert!(!state.confirming);
        let (status, token) = state.prepare(":1.42", Action::Install, None, None);
        assert_eq!(status, PREPARED);
        let plan = state.begin_confirmation(":1.42", &token).unwrap();
        state.backend = Box::new(Unapproved);
        assert_eq!(state.finish_confirmation(&plan), Err(REVIEW_UNRESOLVED));
        assert!(state.confirming);
        assert_eq!(state.prepare(":1.42", Action::Install, None, None), response(BUSY));
    }

    #[test]
    fn expired_preparation_cannot_be_cancelled_or_reused() {
        let mut state = synthetic_state();
        let (status, token) = state.prepare(":1.42", Action::Install, None, None);
        assert_eq!(status, PREPARED);
        state.pending.as_mut().unwrap().expires = Instant::now();
        assert_eq!(state.cancel(":1.42", &token), NO_PLAN);
        let (status, fresh) = state.prepare(":1.42", Action::Install, None, None);
        assert_eq!(status, PREPARED);
        assert_ne!(token, fresh);
    }
}
