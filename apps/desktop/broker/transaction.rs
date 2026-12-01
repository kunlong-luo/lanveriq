//! G-05 product broker transaction coordinator, source-only.
//! No D-Bus export, OS commands, root entry point, or release trust provider.
//! An independently reviewed platform adapter must supply every observation;
//! GUI input must never be deserialized into these internal authority types.

#[path = "apt_plan.rs"]
pub mod apt_plan;

#[path = "os_peer.rs"]
pub mod os_peer;

pub type Digest = [u8; 32];
pub type RequestId = [u8; 16];

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Action {
    Install,
    Upgrade,
    Remove,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Peer {
    pub unique_bus_name: String,
    pub uid: u32,
    pub pid: u32,
    pub start_ticks: u64,
    pub active_local_session: String,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Release {
    pub version: String,
    pub archive: Digest,
    pub payload: Digest,
    pub signed_index: Digest,
    pub publisher_root: Digest,
    pub independent_witness: Digest,
    pub high_water_sequence: u64,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Installed {
    Absent,
    // The reviewed adapter must use native Debian version comparison and
    // verified installed package/payload metadata. No lexical comparison.
    Older { version: String, payload: Digest },
    Current { version: String, payload: Digest },
    Unknown,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Snapshot {
    pub peer: Peer,
    pub release: Release,
    pub installed: Installed,
    // Digest of the retained state evidence, including presence/absence.
    pub retained: Digest,
    pub stopped_and_disabled: bool,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct PostState {
    pub installed: Installed,
    pub retained: Digest,
    pub stopped_and_disabled: bool,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Outcome {
    Denied,
    Cancelled,
    AuthorizationUnresolved,
    Changed,
    Replay,
    RecoveryRequired,
    Committed,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Authorization {
    Granted,
    Denied,
    Cancelled,
}
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Reservation {
    Reserved,
    Replay,
    BusyOrUnresolved,
}
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Unverified;

// No public constructors or serialized UI representations of a plan.
#[derive(Debug)]
pub struct Plan {
    id: RequestId,
    action: Action,
    before: Snapshot,
}
impl Plan {
    pub fn id(&self) -> RequestId {
        self.id
    }
    pub fn action(&self) -> Action {
        self.action
    }
    pub fn before(&self) -> &Snapshot {
        &self.before
    }
}

/// Server-side port only. No implementation is approved or shipped today.
/// Each observe must freshly verify D-Bus sender/kernel identity, active local
/// logind session, fixed package/source, native APT signatures, independent
/// publisher approval, revocation, time and high-water, and actual OS state.
/// The adapter must serialize package operations with native locks, prevent
/// substitution through execution, and not rely on the UI or environment.
/// reserve must atomically persist the entire plan and exclude other unresolved
/// transactions. A failed reserve/commit must never be treated as a success.
/// apply must accept only this fixed action/target, recheck scope under its OS
/// transaction boundary, and never start/enable services or delete data.
pub trait SystemOperations {
    fn observe(&mut self, sender: &str) -> Result<Snapshot, Unverified>;
    // An error means authorization is uncertain (e.g. an interrupted
    // native prompt), not an explicit denial. The owning worker must
    // refuse further requests until the uncertainty is independently resolved.
    fn authorize(&mut self, plan: &Plan) -> Result<Authorization, Unverified>;
    fn apply(&mut self, plan: &Plan) -> Result<(), Unverified>;
    fn verify_post(&mut self, plan: &Plan) -> Result<PostState, Unverified>;
}
/// Read-only advisory state. Never authorizes or reserves an operation.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Readiness {
    Available,
    Replay,
    BusyOrUnresolved,
}

pub trait Ledger {
    fn readiness(&mut self, plan: &Plan) -> Result<Readiness, Unverified>;
    fn reserve(&mut self, plan: &Plan) -> Result<Reservation, Unverified>;
    fn commit(&mut self, plan: &Plan) -> Result<(), Unverified>;
}
pub trait Platform: SystemOperations + Ledger {}
impl<T: SystemOperations + Ledger> Platform for T {}

fn valid(s: &Snapshot, sender: &str, action: Action) -> bool {
    let p = &s.peer;
    let r = &s.release;
    if !sender.starts_with(':')
        || sender != p.unique_bus_name
        || p.uid == 0
        || p.pid == 0
        || p.start_ticks == 0
        || p.active_local_session.is_empty()
        || !s.stopped_and_disabled
        || r.version.is_empty()
        || r.high_water_sequence == 0
        || [
            r.archive,
            r.payload,
            r.signed_index,
            r.publisher_root,
            r.independent_witness,
        ]
        .contains(&[0; 32])
    {
        return false;
    }
    match (&s.installed, action) {
        (Installed::Absent, Action::Install) => true,
        (Installed::Older { version, payload }, Action::Upgrade | Action::Remove) => {
            !version.is_empty() && version != &r.version && *payload != [0; 32]
        }
        (Installed::Current { version, payload }, Action::Remove) => {
            version == &r.version && payload == &r.payload
        }
        _ => false,
    }
}

/// Called only by the future trusted transport using a server-generated ID.
/// Prepare reads; it neither authorizes nor reserves any package mutation.
pub fn prepare<P: SystemOperations + ?Sized>(
    platform: &mut P,
    sender: &str,
    id: RequestId,
    action: Action,
) -> Result<Plan, Outcome> {
    if id == [0; 16] {
        return Err(Outcome::Denied);
    }
    let before = platform.observe(sender).map_err(|_| Outcome::Denied)?;
    if !valid(&before, sender, action) {
        return Err(Outcome::Denied);
    }
    Ok(Plan { id, action, before })
}

fn unchanged<P: Platform>(platform: &mut P, plan: &Plan) -> bool {
    let sender = &plan.before.peer.unique_bus_name;
    matches!(platform.observe(sender), Ok(current) if current == plan.before)
}

fn post_matches(plan: &Plan, state: &PostState) -> bool {
    if !state.stopped_and_disabled || state.retained != plan.before.retained {
        return false;
    }
    match (plan.action, &state.installed) {
        (Action::Remove, Installed::Absent) => true,
        (Action::Install | Action::Upgrade, Installed::Current { version, payload }) => {
            version == &plan.before.release.version && payload == &plan.before.release.payload
        }
        _ => false,
    }
}

/// Ownership consumes the plan in-process; persistent replay protection is
/// still mandatory across processes/restarts in the reserve implementation.
/// After durable reserve, ANY uncertainty leaves the reservation unresolved.
/// No automatic rollback, regrant, data purge or service activation exists.
pub fn execute<P: Platform>(platform: &mut P, sender: &str, plan: Plan) -> Outcome {
    if sender != plan.before.peer.unique_bus_name || !unchanged(platform, &plan) {
        return Outcome::Changed;
    }
    // Avoid asking for OS consent when a durable refusal already exists.
    // This read is advisory: reserve still performs the mandatory atomic
    // write after authorization and fresh observation.
    match platform.readiness(&plan) {
        Ok(Readiness::Available) => {}
        Ok(Readiness::Replay) => return Outcome::Replay,
        _ => return Outcome::RecoveryRequired,
    }
    match platform.authorize(&plan) {
        Ok(Authorization::Granted) => {}
        Ok(Authorization::Cancelled) => return Outcome::Cancelled,
        Ok(Authorization::Denied) => return Outcome::Denied,
        Err(_) => return Outcome::AuthorizationUnresolved,
    }
    if !unchanged(platform, &plan) {
        return Outcome::Changed;
    }
    match platform.reserve(&plan) {
        Ok(Reservation::Reserved) => {}
        Ok(Reservation::Replay) => return Outcome::Replay,
        _ => return Outcome::RecoveryRequired,
    }
    if !unchanged(platform, &plan) || platform.apply(&plan).is_err() {
        return Outcome::RecoveryRequired;
    }
    match platform.verify_post(&plan) {
        Ok(state) if post_matches(&plan, &state) => {}
        _ => return Outcome::RecoveryRequired,
    }
    match platform.commit(&plan) {
        Ok(()) => Outcome::Committed,
        Err(_) => Outcome::RecoveryRequired,
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[derive(Clone)]
    struct Fake {
        snapshot: Snapshot,
        post: PostState,
        auth: Authorization,
        reservation: Reservation,
        readiness: Result<Readiness, Unverified>,
        change_after_auth: bool,
        change_after_reserve: bool,
        apply_fails: bool,
        commit_fails: bool,
        calls: Vec<&'static str>,
    }
    impl Fake {
        fn new() -> Self {
            Self {
                snapshot: Snapshot {
                    peer: Peer {
                        unique_bus_name: ":1.42".into(),
                        uid: 1000,
                        pid: 123,
                        start_ticks: 9,
                        active_local_session: "session".into(),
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
                },
                post: PostState {
                    installed: Installed::Current {
                        version: "0.1.0~dev1".into(),
                        payload: [2; 32],
                    },
                    retained: [6; 32],
                    stopped_and_disabled: true,
                },
                auth: Authorization::Granted,
                reservation: Reservation::Reserved,
                readiness: Ok(Readiness::Available),
                change_after_auth: false,
                change_after_reserve: false,
                apply_fails: false,
                commit_fails: false,
                calls: vec![],
            }
        }
        fn run(&mut self, action: Action) -> Outcome {
            match prepare(self, ":1.42", [7; 16], action) {
                Ok(plan) => execute(self, ":1.42", plan),
                Err(outcome) => outcome,
            }
        }
    }
    impl SystemOperations for Fake {
        fn observe(&mut self, _: &str) -> Result<Snapshot, Unverified> {
            self.calls.push("observe");
            Ok(self.snapshot.clone())
        }
        fn authorize(&mut self, _: &Plan) -> Result<Authorization, Unverified> {
            self.calls.push("authorize");
            if self.change_after_auth {
                self.snapshot.peer.start_ticks += 1;
            }
            Ok(self.auth)
        }
        fn apply(&mut self, _: &Plan) -> Result<(), Unverified> {
            self.calls.push("apply");
            if self.apply_fails {
                Err(Unverified)
            } else {
                Ok(())
            }
        }
        fn verify_post(&mut self, _: &Plan) -> Result<PostState, Unverified> {
            self.calls.push("post");
            Ok(self.post.clone())
        }
    }
    impl Ledger for Fake {
        fn readiness(&mut self, _: &Plan) -> Result<Readiness, Unverified> {
            self.calls.push("readiness");
            self.readiness
        }
        fn reserve(&mut self, _: &Plan) -> Result<Reservation, Unverified> {
            self.calls.push("reserve");
            if self.change_after_reserve {
                self.snapshot.release.archive = [8; 32];
            }
            Ok(self.reservation)
        }
        fn commit(&mut self, _: &Plan) -> Result<(), Unverified> {
            self.calls.push("commit");
            if self.commit_fails {
                Err(Unverified)
            } else {
                Ok(())
            }
        }
    }

    #[test]
    fn fixed_install_sequence() {
        let mut f = Fake::new();
        assert_eq!(f.run(Action::Install), Outcome::Committed);
        assert_eq!(
            f.calls,
            [
                "observe",
                "observe",
                "readiness",
                "authorize",
                "observe",
                "reserve",
                "observe",
                "apply",
                "post",
                "commit"
            ]
        );
    }
    #[test]
    fn upgrade_and_remove_require_expected_state() {
        let mut f = Fake::new();
        assert_eq!(f.run(Action::Upgrade), Outcome::Denied);
        assert_eq!(f.run(Action::Remove), Outcome::Denied);
        f.snapshot.installed = Installed::Older {
            version: "0.1.0~dev0".into(),
            payload: [9; 32],
        };
        assert_eq!(f.run(Action::Install), Outcome::Denied);
        assert_eq!(f.run(Action::Upgrade), Outcome::Committed);
        f.snapshot.installed = f.post.installed.clone();
        assert_eq!(f.run(Action::Upgrade), Outcome::Denied);
        f.post.installed = Installed::Absent;
        assert_eq!(f.run(Action::Remove), Outcome::Committed);
    }
    #[test]
    fn unknown_authority_or_running_service_never_reserves() {
        for n in 0..6 {
            let mut f = Fake::new();
            match n {
                0 => f.snapshot.peer.uid = 0,
                1 => f.snapshot.peer.active_local_session.clear(),
                2 => f.snapshot.release.independent_witness = [0; 32],
                3 => f.snapshot.release.high_water_sequence = 0,
                4 => f.snapshot.stopped_and_disabled = false,
                _ => f.snapshot.installed = Installed::Unknown,
            }
            assert_eq!(f.run(Action::Install), Outcome::Denied);
            assert_eq!(f.calls, ["observe"]);
        }
    }
    #[test]
    fn authorization_and_subject_changes_are_nonmutating() {
        for (auth, expected) in [
            (Authorization::Denied, Outcome::Denied),
            (Authorization::Cancelled, Outcome::Cancelled),
        ] {
            let mut f = Fake::new();
            f.auth = auth;
            assert_eq!(f.run(Action::Install), expected);
            assert!(!f.calls.contains(&"reserve"));
        }
        let mut f = Fake::new();
        f.change_after_auth = true;
        assert_eq!(f.run(Action::Install), Outcome::Changed);
        assert!(!f.calls.contains(&"reserve"));
        let mut f = Fake::new();
        let p = prepare(&mut f, ":1.42", [7; 16], Action::Install).unwrap();
        assert_eq!(execute(&mut f, ":1.43", p), Outcome::Changed);
        assert!(!f.calls.contains(&"authorize"));
    }
    #[test]
    fn known_replay_or_unresolved_state_never_requests_authorization() {
        for (ready, expected) in [
            (Ok(Readiness::Replay), Outcome::Replay),
            (Ok(Readiness::BusyOrUnresolved), Outcome::RecoveryRequired),
            (Err(Unverified), Outcome::RecoveryRequired),
        ] {
            let mut f = Fake::new();
            f.readiness = ready;
            assert_eq!(f.run(Action::Install), expected);
            assert_eq!(f.calls, ["observe", "observe", "readiness"]);
        }
    }

    #[test]
    fn durable_reservation_is_mandatory() {
        for (r, expected) in [
            (Reservation::Replay, Outcome::Replay),
            (Reservation::BusyOrUnresolved, Outcome::RecoveryRequired),
        ] {
            let mut f = Fake::new();
            f.reservation = r;
            assert_eq!(f.run(Action::Install), expected);
            assert!(!f.calls.contains(&"apply"));
        }
        let mut f = Fake::new();
        f.change_after_reserve = true;
        assert_eq!(f.run(Action::Install), Outcome::RecoveryRequired);
        assert!(!f.calls.contains(&"apply"));
    }
    #[test]
    fn any_uncertain_mutation_or_wrong_postcondition_stays_unresolved() {
        for n in 0..5 {
            let mut f = Fake::new();
            match n {
                0 => f.apply_fails = true,
                1 => f.post.retained = [8; 32],
                2 => f.post.stopped_and_disabled = false,
                3 => f.post.installed = Installed::Absent,
                _ => f.commit_fails = true,
            }
            assert_eq!(f.run(Action::Install), Outcome::RecoveryRequired);
            assert!(f.calls.contains(&"reserve"));
            assert_eq!(f.calls.contains(&"commit"), n == 4);
        }
    }
}
