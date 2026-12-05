//! Operator-requested, bounded local queries. No command or path supplied by UI.
use crate::host_identity::{HostIdentity, inspect_host_identity};
use crate::graphics::{GraphicsMetadata, SessionClaim, DIRECT_PACKAGES, COSMIC_PACKAGES, installed_set, session_claim};

const UNKNOWN: &str = "unverified";
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct RuntimeMetadata {
    attempted: bool,
    package: &'static str,
    service: &'static str,
    unit: &'static str,
    dropins: &'static str,
    reload: &'static str,
    legacy: &'static str,
    graphics: GraphicsMetadata,
}
impl Default for RuntimeMetadata {
    fn default() -> Self {
        Self { attempted: false, package: UNKNOWN, service: UNKNOWN,
            unit: UNKNOWN, dropins: UNKNOWN, reload: UNKNOWN, legacy: UNKNOWN, graphics: GraphicsMetadata::default() }
    }
}
impl RuntimeMetadata {
    pub fn graphics(self) -> GraphicsMetadata { self.graphics }
    pub fn attempted(self) -> bool { self.attempted }
    pub fn package_clean(self) -> bool { self.package == "not_installed" }
    pub fn service_clean(self) -> bool {
        self.service == "inactive" && self.unit == "disabled" &&
            self.dropins == "none_reported" && self.reload == "not_required" &&
            self.legacy == "not_detected"
    }
    pub fn rows(self) -> [(&'static str, &'static str); 6] {
        [("agent_package", self.package), ("systemd_service", self.service),
         ("systemd_unit", self.unit), ("systemd_dropins", self.dropins),
         ("systemd_reload", self.reload), ("legacy_binary", self.legacy)]
    }
    pub fn diagnostic_rows(self) -> [(&'static str, &'static str); 6] {
        let mut rows = self.rows();
        rows[0].1 = match self.package { "preview_candidate" => "unapproved_preview_candidate",
            "unrecognized_version" => "unknown_version", other => other };
        rows[1].1 = if self.service == "active" { "running_unapproved" } else { self.service };
        rows[2].1 = if self.unit == "enabled" { "enabled_unapproved" } else { self.unit };
        rows[3].1 = if self.dropins == "none_reported" { "none_reported_not_verified" } else { self.dropins };
        rows[5].1 = if self.legacy == "not_detected" { "not_detected_not_proven" } else { self.legacy };
        rows
    }
}

// Adapt old Tauri allowlists, but reject malformed package/duplicate property output.
fn package(raw: &str) -> &'static str {
    let Some((status, version)) = raw.trim_end_matches('\n').split_once('|') else { return UNKNOWN };
    if version.len() > 180 || !version.bytes().all(|b| b.is_ascii_alphanumeric() || b".+~:-".contains(&b)) { return UNKNOWN; }
    match status {
        "install ok installed" if !version.is_empty() => {
            if version == "0.1.0~dev1" { "preview_candidate" } else { "unrecognized_version" }
        }
        "deinstall ok config-files" if !version.is_empty() => "not_installed",
        "unknown ok not-installed" | "purge ok not-installed" if version.is_empty() => "not_installed",
        _ => UNKNOWN,
    }
}
fn unit(raw: &str) -> [&'static str; 4] {
    let mut properties = [None; 4];
    for line in raw.lines() {
        let Some((key, value)) = line.split_once('=') else { return [UNKNOWN; 4] };
        let index = match key {
            "ActiveState" => 0, "UnitFileState" => 1, "DropInPaths" => 2, "NeedDaemonReload" => 3,
            _ => return [UNKNOWN; 4],
        };
        if properties[index].replace(value).is_some() { return [UNKNOWN; 4]; }
    }
    [
        match properties[0] { Some("active") => "active", Some("inactive") => "inactive", Some("failed") => "failed", _ => UNKNOWN },
        match properties[1] { Some("enabled") => "enabled", Some("disabled") => "disabled", Some("masked") => "masked", _ => UNKNOWN },
        match properties[2] { Some("") => "none_reported", Some(_) => "present_unreviewed", _ => UNKNOWN },
        match properties[3] { Some("yes") => "reload_required", Some("no") => "not_required", _ => UNKNOWN },
    ]
}

#[cfg(target_os = "linux")]
enum Query { Package, Unit, DirectLibraries, CosmicComponents }

#[cfg(target_os = "linux")]
fn query(which: Query) -> Option<String> {
    // Production callers can only choose the fixed enum above; no UI-supplied arguments.
    const PACKAGE_FORMAT: &str = concat!("$", "{Package}", "|", "$", "{Architecture}", "|", "$", "{Status}", "\\n");
    let args: &[&str] = match which {
        Query::DirectLibraries => &["/usr/bin/dpkg-query", "-W", "-f", PACKAGE_FORMAT,
            "libc6:amd64", "libgcc-s1:amd64", "libxcb1:amd64", "libxkbcommon0:amd64", "libxkbcommon-x11-0:amd64"],
        Query::CosmicComponents => &["/usr/bin/dpkg-query", "-W", "-f", PACKAGE_FORMAT,
            "cosmic-session", "cosmic-comp", "xdg-desktop-portal-cosmic"],
        Query::Package => &["/usr/bin/dpkg-query", "-W", "-f",
            concat!("$", "{Status}", "|", "$", "{Version}"), "lanveriq-agent-offline-preview"],
        Query::Unit => &["/usr/bin/systemctl", "--system", "--no-pager", "--no-ask-password", "--all", "show",
            "--property=ActiveState", "--property=UnitFileState", "--property=DropInPaths",
            "--property=NeedDaemonReload", "--", "lanveriq-agent.service"],
    };
    bounded_query(args)
}

// Private execution boundary; production arguments originate only from Query.
// Coreutils timeout handles TERM/KILL escalation. Test-only callers exercise it
// with disposable fixture programs; no generic command interface is exposed.
#[cfg(target_os = "linux")]
fn bounded_query(args: &[&str]) -> Option<String> {
    bounded_query_inner(args, None)
}

#[cfg(target_os = "linux")]
fn bounded_query_inner(args: &[&str], data_home: Option<&std::ffi::OsStr>) -> Option<String> {
    bounded_process(args, data_home, None)
}

// Only fixed enrollment actions supply input. The timeout starts before
// pipe I/O, owns the process group, and is always reaped by this caller.
#[cfg(target_os = "linux")]
fn bounded_process(args: &[&str], data_home: Option<&std::ffi::OsStr>, input: Option<&[u8]>) -> Option<String> {
    use std::io::Read;
    use std::io::Write;
    use std::process::{Command, Stdio};
    let mut command = Command::new("/usr/bin/timeout");
    let deadline = if args == ["/usr/bin/lanveriq-agent", "enrollment-pair-loopback", "--confirm"]
        || args == ["/usr/bin/lanveriq-agent", "enrollment-activate-loopback", "--confirm"] {
        ["--kill-after=1s", "20s"]
    } else if input.is_some() || args == ["/usr/bin/lanveriq-agent", "enrollment-prepare", "--confirm"] {
        ["--kill-after=1s", "10s"]
    } else { ["--kill-after=1s", "3s"] };
    command.args(deadline).args(args)
        .env_clear().env("LANG", "C").env("PATH", "/usr/bin:/bin")
        .current_dir("/").stdin(if input.is_some() { Stdio::piped() } else { Stdio::null() })
        .stderr(Stdio::null()).stdout(Stdio::piped());
    if let Some(value) = data_home {
        command.env("XDG_DATA_HOME", value);
    }
    let mut child = command.spawn().ok()?;
    let delivered = match input {
        Some(body) => child.stdin.take().is_some_and(|mut pipe| pipe.write_all(body).is_ok()),
        None => true,
    };
    // Taking/dropping the input pipe supplies EOF even on an error.
    let mut bytes = Vec::new();
    let read = child.stdout.take().map(|out| out.take(4097).read_to_end(&mut bytes));
    // Always reap the timeout process, even if reading fails or exceeds the cap.
    let status = child.wait().ok()?;
    if !delivered || !status.success() || !matches!(read, Some(Ok(_))) || bytes.len() > 4096 { return None; }
    String::from_utf8(bytes).ok()
}

// Root-owned fixed path is a local OS trust boundary, not publisher
// attestation. An independently provisioned root-owned digest is mandatory;
// this candidate never provisions or updates that digest or any executable.
#[cfg(target_os = "linux")]
fn protected_file(path: &std::path::Path, executable: bool) -> bool {
    use std::os::unix::fs::MetadataExt;
    if !path.is_absolute() { return false; }
    for (index, item) in path.ancestors().enumerate() {
        let Ok(meta) = std::fs::symlink_metadata(item) else { return false; };
        if meta.uid() != 0 || meta.mode() & 0o022 != 0 { return false; }
        if index == 0 {
            if !meta.is_file() || meta.mode() & 0o7000 != 0
                || (executable && meta.mode() & 0o111 == 0) {
                return false;
            }
        } else if !meta.is_dir() { return false; }
    }
    true
}

#[cfg(target_os = "linux")]
fn valid_status_pin(raw: &str) -> Option<&str> {
    let value = raw.strip_suffix('\n')?;
    (value.len() == 64 && value.bytes().all(|c| c.is_ascii_digit() || (b'a'..=b'f').contains(&c)))
        .then_some(value)
}

fn decode_local_status(raw: &str) -> crate::enrollment_recovery::RecoveryStatus {
    use crate::enrollment_recovery::RecoveryStatus::*;
    match raw {
        "NOT_PREPARED\n" => NotPrepared,
        "CSR_PREPARED\n" => PreparedCsr,
        "AWAITING_REVIEW\n" => AwaitingReview,
        "RECONCILIATION_REQUIRED\n" => ReconciliationRequired,
        _ => Unconfirmed,
    }
}

#[cfg(target_os = "linux")]
#[derive(Clone, Copy)]
enum LocalEnrollmentAction { Status, ReviewedStatus, HistoricalStatus, Prepare, Import, Pair, Activate }

#[cfg(target_os = "linux")]
fn trusted_agent_data_home(action: LocalEnrollmentAction) -> Option<std::path::PathBuf> {
    checked_agent_data_home(action).ok()
}

#[cfg(target_os = "linux")]
fn checked_agent_data_home(action: LocalEnrollmentAction) -> Result<std::path::PathBuf, crate::enrollment_recovery::RecoveryBlocker> {
    use crate::enrollment_recovery::RecoveryBlocker::*;
    use std::{io::Read, path::{Path, PathBuf}};
    if !matches!(inspect_host_identity(), HostIdentity::PopOs24Amd64 | HostIdentity::Other) {
        return Err(HostUnverified);
    }
    let binary = Path::new("/usr/bin/lanveriq-agent");
    // Read-only executable approval is not import executable approval.
    let pin = match action {
        LocalEnrollmentAction::Status => Path::new("/etc/lanveriq-agent/enrollment-status.sha256"),
        LocalEnrollmentAction::ReviewedStatus => Path::new("/etc/lanveriq-agent/enrollment-reviewed-status.sha256"),
        LocalEnrollmentAction::HistoricalStatus => Path::new("/etc/lanveriq-agent/enrollment-history.sha256"),
        LocalEnrollmentAction::Import => Path::new("/etc/lanveriq-agent/enrollment-import.sha256"),
        LocalEnrollmentAction::Prepare => Path::new("/etc/lanveriq-agent/enrollment-prepare.sha256"),
        LocalEnrollmentAction::Pair => Path::new("/etc/lanveriq-agent/enrollment-pair.sha256"),
        LocalEnrollmentAction::Activate => Path::new("/etc/lanveriq-agent/enrollment-activate.sha256"),
    };
    if !protected_file(binary, true) { return Err(AgentUnavailable); }
    if !protected_file(pin, false) { return Err(ApprovalUnavailable); }
    let mut raw = String::new();
    let file = std::fs::File::open(pin).map_err(|_| ApprovalUnavailable)?;
    if file.take(66).read_to_string(&mut raw).is_err() { return Err(ApprovalUnavailable); }
    let expected = valid_status_pin(&raw).ok_or(ApprovalUnavailable)?;
    let digest = bounded_query(&["/usr/bin/sha256sum", "--", "/usr/bin/lanveriq-agent"]).ok_or(DigestUnconfirmed)?;
    if digest != format!("{expected}  /usr/bin/lanveriq-agent\n") { return Err(DigestUnconfirmed); }
    let data = match std::env::var_os("XDG_DATA_HOME").filter(|v| !v.is_empty()) {
        Some(value) => PathBuf::from(value),
        None => match std::env::var_os("HOME") {
            Some(value) if !value.is_empty() => PathBuf::from(value).join(".local/share"),
            _ => return Err(DataHomeUnavailable),
        },
    };
    if !data.is_absolute() { return Err(DataHomeUnavailable); }
    // Trusted root/package custody is assumed, not publisher attestation
    // or atomic protection against simultaneous root replacement.
    if !protected_file(binary, true) { return Err(AgentUnavailable); }
    if !protected_file(pin, false) { return Err(ApprovalUnavailable); }
    Ok(data)
}

type RecoveryObservation = (crate::enrollment_recovery::RecoveryStatus, Option<crate::enrollment_recovery::RecoveryBlocker>);

fn observed_status(raw: Option<&str>, decode: fn(&str) -> crate::enrollment_recovery::RecoveryStatus) -> RecoveryObservation {
    use crate::enrollment_recovery::{RecoveryBlocker, RecoveryStatus};
    let status = raw.map(decode).unwrap_or(RecoveryStatus::Unconfirmed);
    let blocker = (status == RecoveryStatus::Unconfirmed).then_some(RecoveryBlocker::QueryUnconfirmed);
    (status, blocker)
}

/// Explicit, consented local read-only query. No user-supplied command.
pub fn inspect_local_enrollment() -> crate::enrollment_recovery::RecoveryStatus {
    inspect_local_enrollment_detailed().0
}

fn inspect_local_enrollment_detailed() -> RecoveryObservation {
    use crate::enrollment_recovery::RecoveryStatus::Unconfirmed;
    #[cfg(target_os = "linux")]
    {
        let data = match checked_agent_data_home(LocalEnrollmentAction::Status) {
            Ok(value) => value,
            Err(reason) => return (Unconfirmed, Some(reason)),
        };
        observed_status(bounded_query_inner(&["/usr/bin/lanveriq-agent", "enrollment-status"], Some(data.as_os_str())).as_deref(), decode_local_status)
    }
    #[cfg(not(target_os = "linux"))]
    { (Unconfirmed, Some(crate::enrollment_recovery::RecoveryBlocker::HostUnverified)) }
}

fn decode_reviewed_status(raw: &str) -> crate::enrollment_recovery::RecoveryStatus {
    use crate::enrollment_recovery::RecoveryStatus::*;
    match raw {
        "REVIEWED_LEAF\n" => ReviewedLeaf,
        "ACTIVATION_UNCONFIRMED\n" => ActivationUnconfirmed,
        "HISTORICAL_ACCEPTANCE\n" => HistoricalAcceptance,
        "RECONCILIATION_REQUIRED\n" => ReconciliationRequired,
        _ => Unconfirmed,
    }
}

fn decode_historical_status(raw: &str) -> crate::enrollment_recovery::RecoveryStatus {
    use crate::enrollment_recovery::RecoveryStatus::*;
    match raw {
        "HISTORICAL_ACCEPTANCE\n" => HistoricalAcceptance,
        "RECONCILIATION_REQUIRED\n" => ReconciliationRequired,
        _ => Unconfirmed,
    }
}

/// Explicit page-local recovery. The conservative status command remains
/// unchanged. Only reconciliation may trigger the independently pinned
/// offline reviewed-status command; no fallback to user-supplied trust.
pub fn inspect_local_enrollment_recovery() -> crate::enrollment_recovery::RecoveryStatus {
    inspect_local_enrollment_recovery_detailed().0
}

/// UI-only reason accompanies the same conservative status; no new wire codes.
pub fn inspect_local_enrollment_recovery_detailed() -> (crate::enrollment_recovery::RecoveryStatus, Option<crate::enrollment_recovery::RecoveryBlocker>) {
    use crate::enrollment_recovery::RecoveryStatus::*;
    let (status, blocker) = inspect_local_enrollment_detailed();
    if status != ReconciliationRequired { return (status, blocker); }
    #[cfg(target_os = "linux")]
    {
        if let Some(data) = trusted_agent_data_home(LocalEnrollmentAction::ReviewedStatus) {
            let (reviewed, blocker) = observed_status(bounded_query_inner(&["/usr/bin/lanveriq-agent", "enrollment-reviewed-status"], Some(data.as_os_str())).as_deref(), decode_reviewed_status);
            if reviewed != ReconciliationRequired { return (reviewed, blocker); }
        }
        // Independently pinned observation-only route: no activation-ready
        // result, no fallback after malformed output or execution failure.
        let Some(data) = trusted_agent_data_home(LocalEnrollmentAction::HistoricalStatus) else { return (ReconciliationRequired, None); };
        observed_status(bounded_query_inner(&["/usr/bin/lanveriq-agent", "enrollment-historical-status"], Some(data.as_os_str())).as_deref(), decode_historical_status)
    }
    #[cfg(not(target_os = "linux"))]
    { (ReconciliationRequired, None) }
}

/// Transport shape only, not JSON, certificate or authorization validation.
/// The Agent remains the only parser/independent approval authority.
pub fn valid_public_handoff_input(value: &str) -> bool {
    !value.trim().is_empty() && value.len() <= 32768 &&
        value.bytes().all(|b| (b' '..=b'~').contains(&b))
}

fn decode_import_result(raw: &str) -> crate::pairing_session::PairingState {
    if raw == "REVIEWED_LEAF\n" { crate::pairing_session::PairingState::Confirmed }
    else { crate::pairing_session::PairingState::Unconfirmed }
}

/// Explicit fixed offline import, never pairing/activation. Requires a
/// separate independently provisioned executable pin AND the Agent's
/// independently approved UID/device/leaf/issuer/expiry record. No UI
/// path, authority or command parameters. No automatic retry.
pub fn import_local_reviewed_leaf(confirmed: bool, payload: String) -> crate::pairing_session::PairingState {
    use crate::pairing_session::PairingState::Unconfirmed;
    if !confirmed || !valid_public_handoff_input(&payload) { return Unconfirmed; }
    #[cfg(target_os = "linux")]
    {
        let Some(data) = trusted_agent_data_home(LocalEnrollmentAction::Import) else { return Unconfirmed; };
        bounded_process(&["/usr/bin/lanveriq-agent", "enrollment-import-reviewed-leaf", "--confirm"],
            Some(data.as_os_str()), Some(payload.as_bytes()))
            .as_deref().map(decode_import_result).unwrap_or(Unconfirmed)
    }
    #[cfg(not(target_os = "linux"))]
    { Unconfirmed }
}

// Exact bounded public observation, not an approval or remote state.
fn valid_prepared_handoff(raw: &str) -> bool {
    if raw.len()>1024 { return false; }
    let mut lines=raw.split('\n');
    if lines.next()!=Some("schema_version=1")
        || lines.next()!=Some("purpose=prepared-enrollment-observation") { return false; }
    let uid=|line:Option<&str>, key:&str| line.and_then(|s|s.strip_prefix(key))
        .and_then(|s|s.parse::<u32>().ok().filter(|n|*n>0&&*n<u32::MAX&&n.to_string()==s));
    let Some(owner)=uid(lines.next(),"uid=") else { return false; };
    let Some(original)=uid(lines.next(),"original_uid=") else { return false; };
    if owner==original { return false; }
    let Some(id)=lines.next().and_then(|s|s.strip_prefix("prepare_approval_id=")) else { return false; };
    if id.len()!=36 || !id.bytes().enumerate().all(|(i,b)| {
        if [8,13,18,23].contains(&i) { b==b'-' }
        else { b.is_ascii_digit() || (b'a'..=b'f').contains(&b) }
    }) || id.as_bytes()[14]!=b'7' || !b"89ab".contains(&id.as_bytes()[19]) { return false; }
    for key in ["bundle_path_sha256=","csr_sha256=","spki_sha256="] {
        if !lines.next().and_then(|s|s.strip_prefix(key)).is_some_and(|v|
            v.len()==64 && v.bytes().all(|b|b.is_ascii_digit()||(b'a'..=b'f').contains(&b))) {
            return false;
        }
    }
    lines.next()==Some("") && lines.next().is_none()
}

/// Explicit read-only public digest handoff using the existing independently
/// pinned status executable. No write approval, arbitrary command or path.
pub fn observe_prepared_handoff() -> Option<String> {
    #[cfg(target_os = "linux")]
    {
        let data=trusted_agent_data_home(LocalEnrollmentAction::Status)?;
        let result=bounded_query_inner(&["/usr/bin/lanveriq-agent","enrollment-prepared-handoff"],Some(data.as_os_str()))?;
        valid_prepared_handoff(&result).then_some(result)
    }
    #[cfg(not(target_os = "linux"))]
    { None }
}

fn decode_prepare_result(raw: &str) -> crate::pairing_session::PairingState {
    if raw == "CSR_PREPARED\n" { crate::pairing_session::PairingState::Confirmed }
    else { crate::pairing_session::PairingState::Unconfirmed }
}

/// Offline, one-shot identity preparation under its own executable and
/// root-managed scope approval. No pairing secret or other input.
pub fn prepare_local_enrollment(confirmed: bool) -> crate::pairing_session::PairingState {
    use crate::pairing_session::PairingState::Unconfirmed;
    if !confirmed { return Unconfirmed; }
    #[cfg(target_os = "linux")]
    {
        let Some(data) = trusted_agent_data_home(LocalEnrollmentAction::Prepare) else { return Unconfirmed; };
        bounded_process(&["/usr/bin/lanveriq-agent", "enrollment-prepare", "--confirm"],
            Some(data.as_os_str()), None).as_deref().map(decode_prepare_result).unwrap_or(Unconfirmed)
    }
    #[cfg(not(target_os = "linux"))]
    { Unconfirmed }
}

fn decode_pair_result(raw: &str) -> crate::pairing_session::PairingState {
    if raw == "AWAITING_REVIEW\n" { crate::pairing_session::PairingState::Pending }
    else { crate::pairing_session::PairingState::Unconfirmed }
}

/// One explicit independently approved loopback development pairing.
/// No arbitrary origin, trust, path or command. Token only on stdin.
pub fn pair_local_enrollment(confirmed: bool, token: String) -> crate::pairing_session::PairingState {
    use crate::pairing_session::PairingState::Unconfirmed;
    if !confirmed || !crate::probe_channel::valid_pairing_input(&token) { return Unconfirmed; }
    #[cfg(target_os = "linux")]
    {
        let Some(data) = trusted_agent_data_home(LocalEnrollmentAction::Pair) else { return Unconfirmed; };
        let mut frame = [0u8; 44];
        frame[..43].copy_from_slice(token.as_bytes());
        frame[43] = b'\n';
        drop(token);
        let result = bounded_process(&["/usr/bin/lanveriq-agent", "enrollment-pair-loopback", "--confirm"],
            Some(data.as_os_str()), Some(&frame));
        frame.fill(0);
        result.as_deref().map(decode_pair_result).unwrap_or(Unconfirmed)
    }
    #[cfg(not(target_os = "linux"))]
    { Unconfirmed }
}

fn decode_activation_result(raw: &str) -> crate::pairing_session::PairingState {
    if raw == "HISTORICAL_ACCEPTANCE\n" { crate::pairing_session::PairingState::Confirmed }
    else { crate::pairing_session::PairingState::Unconfirmed }
}

/// One explicit, independently approved loopback activation. The Agent
/// independently checks the original reviewed identity and persists intent.
/// No user-controlled frame, destination, credential, or automatic retry.
pub fn activate_local_enrollment(confirmed: bool) -> crate::pairing_session::PairingState {
    use crate::pairing_session::PairingState::Unconfirmed;
    if !confirmed { return Unconfirmed; }
    #[cfg(target_os = "linux")]
    {
        let Some(data) = trusted_agent_data_home(LocalEnrollmentAction::Activate) else { return Unconfirmed; };
        bounded_process(&["/usr/bin/lanveriq-agent", "enrollment-activate-loopback", "--confirm"],
            Some(data.as_os_str()), Some(b"ACTIVATE\n"))
            .as_deref().map(decode_activation_result).unwrap_or(Unconfirmed)
    }
    #[cfg(not(target_os = "linux"))]
    { Unconfirmed }
}

#[cfg(target_os = "linux")]
fn legacy() -> &'static str {
    match std::fs::symlink_metadata("/usr/local/bin/lanveriq-agent") {
        Ok(_) => "present_unreviewed",
        Err(e) if e.kind() == std::io::ErrorKind::NotFound => "not_detected",
        Err(_) => UNKNOWN,
    }
}

/// Fresh identity is checked on every request; root/failed identity skips all queries.
pub fn inspect_runtime() -> (HostIdentity, RuntimeMetadata) {
    let identity = inspect_host_identity();
    let mut result = RuntimeMetadata::default();
    #[cfg(target_os = "linux")]
    if matches!(identity, HostIdentity::PopOs24Amd64 | HostIdentity::Other) {
        result.attempted = true;
        result.package = query(Query::Package).as_deref().map(package).unwrap_or(UNKNOWN);
        let [service, unit_state, dropins, reload] = query(Query::Unit).as_deref().map(unit).unwrap_or([UNKNOWN; 4]);
        result.service = service;
        result.unit = unit_state;
        result.dropins = dropins;
        result.reload = reload;
        result.legacy = legacy();
        let direct = query(Query::DirectLibraries).is_some_and(|raw| installed_set(&raw, &DIRECT_PACKAGES, false));
        let (session, cosmic) = if identity == HostIdentity::PopOs24Amd64 {
            let desktop = std::env::var("XDG_CURRENT_DESKTOP").unwrap_or_default();
            let kind = std::env::var("XDG_SESSION_TYPE").unwrap_or_default();
            let display = std::env::var("WAYLAND_DISPLAY").unwrap_or_default();
            let session = session_claim(&desktop, &kind, &display);
            let cosmic = session == SessionClaim::CosmicWayland &&
                query(Query::CosmicComponents).is_some_and(|raw| installed_set(&raw, &COSMIC_PACKAGES, true));
            (session, cosmic)
        } else { (SessionClaim::Unknown, false) };
        result.graphics = GraphicsMetadata::from_observations(identity, session, direct, cosmic);
    }
    (identity, result)
}

#[cfg(test)]
mod tests {
    #[test]
    fn prepared_handoff_accepts_only_exact_public_fields() {
        let raw=format!("schema_version=1\npurpose=prepared-enrollment-observation\nuid=1000\noriginal_uid=1001\nprepare_approval_id=018f0000-0000-7000-8000-000000000001\nbundle_path_sha256={}\ncsr_sha256={}\nspki_sha256={}\n","a".repeat(64),"b".repeat(64),"c".repeat(64));
        assert!(super::valid_prepared_handoff(&raw));
        for invalid in [raw.replace("uid=1000","uid=0"),raw.replace("original_uid=1001","original_uid=1000"),
            raw.replace("-7000-","-4000-"),raw.replace("csr_sha256=","token="),
            raw.replace("a".repeat(64).as_str(),"A"),format!("{raw}secret=extra\n"),
            raw.trim_end().to_string()] {
            assert!(!super::valid_prepared_handoff(&invalid));
        }
    }

    use super::*;
    #[test]
    fn display_observation_preserves_strict_status_and_rejects_invalid_replies() {
        use crate::enrollment_recovery::{RecoveryBlocker, RecoveryStatus::*};
        assert_eq!(observed_status(None, decode_local_status), (Unconfirmed, Some(RecoveryBlocker::QueryUnconfirmed)));
        assert_eq!(observed_status(Some("ACTIVE\n"), decode_local_status), (Unconfirmed, Some(RecoveryBlocker::QueryUnconfirmed)));
        assert_eq!(observed_status(Some("NOT_PREPARED\n"), decode_local_status), (NotPrepared, None));
        assert_eq!(observed_status(Some("RECONCILIATION_REQUIRED\n"), decode_reviewed_status), (ReconciliationRequired, None));
        assert_eq!(observed_status(Some("REVIEWED_LEAF\n"), decode_historical_status), (Unconfirmed, Some(RecoveryBlocker::QueryUnconfirmed)));
    }

    #[test]
    fn local_status_never_elevates_unreviewed_or_remote_claims() {
        use crate::enrollment_recovery::RecoveryStatus::*;
        assert_eq!(decode_local_status("NOT_PREPARED\n"), NotPrepared);
        assert_eq!(decode_local_status("CSR_PREPARED\n"), PreparedCsr);
        assert_eq!(decode_prepare_result("CSR_PREPARED\n"), crate::pairing_session::PairingState::Confirmed);
        for raw in ["AWAITING_REVIEW\n","CSR_PREPARED\nextra","ACTIVE\n"] {
            assert_eq!(decode_prepare_result(raw), crate::pairing_session::PairingState::Unconfirmed);
        }
        assert_eq!(decode_local_status("AWAITING_REVIEW\n"), AwaitingReview);
        assert_eq!(decode_local_status("RECONCILIATION_REQUIRED\n"), ReconciliationRequired);
        for raw in ["", "ACTIVE\n", "REVIEWED_LEAF\n", "HISTORICAL_ACCEPTANCE\n",
                    "ACTIVATION_UNCONFIRMED\n", "AWAITING_REVIEW\nextra", "NOT_PREPARED"] {
            assert_eq!(decode_local_status(raw), Unconfirmed);
        }
    }
    #[test]
    fn historical_status_cannot_promote_pending_or_reviewed_identity() {
        use crate::enrollment_recovery::RecoveryStatus::*;
        assert_eq!(decode_historical_status("HISTORICAL_ACCEPTANCE\n"), HistoricalAcceptance);
        assert_eq!(decode_historical_status("RECONCILIATION_REQUIRED\n"), ReconciliationRequired);
        for raw in ["REVIEWED_LEAF\n", "ACTIVATION_UNCONFIRMED\n", "AWAITING_REVIEW\n", "ACTIVE\n", "HISTORICAL_ACCEPTANCE", "HISTORICAL_ACCEPTANCE\nextra"] {
            assert_eq!(decode_historical_status(raw), Unconfirmed);
        }
    }
    #[test]
    fn reviewed_status_only_accepts_exact_offline_observations() {
        use crate::enrollment_recovery::RecoveryStatus::*;
        assert_eq!(decode_reviewed_status("REVIEWED_LEAF\n"), ReviewedLeaf);
        assert_eq!(decode_reviewed_status("ACTIVATION_UNCONFIRMED\n"), ActivationUnconfirmed);
        assert_eq!(decode_reviewed_status("HISTORICAL_ACCEPTANCE\n"), HistoricalAcceptance);
        assert_eq!(decode_reviewed_status("RECONCILIATION_REQUIRED\n"), ReconciliationRequired);
        for raw in ["", "ACTIVE\n", "NOT_PREPARED\n", "AWAITING_REVIEW\n",
                    "REVIEWED_LEAF\nextra", "HISTORICAL_ACCEPTANCE", "REVIEWED_LEAF\r\n"] {
            assert_eq!(decode_reviewed_status(raw), Unconfirmed);
        }
    }
    #[cfg(target_os = "linux")]
    #[test]
    fn status_pin_requires_exact_canonical_digest() {
        let good = format!("{}\n", "a".repeat(64));
        assert_eq!(valid_status_pin(&good), Some(good.trim_end()));
        for raw in ["", &"a".repeat(64), &format!("{}\n", "A".repeat(64)),
                    &format!("{good}extra"), &format!("{}\r\n", "a".repeat(64))] {
            assert!(valid_status_pin(raw).is_none());
        }
        assert!(!protected_file(std::path::Path::new("relative"), true));
        assert!(!protected_file(std::path::Path::new("/"), true));
        assert!(!protected_file(std::path::Path::new("/dev/null"), false));
    }
    #[test]
    fn public_handoff_is_bounded_and_only_exact_import_result_is_confirmed() {
        use crate::pairing_session::PairingState::*;
        assert!(valid_public_handoff_input(r#"{"fingerprint":"example","pem":"public"}"#));
        assert!(valid_public_handoff_input(&"x".repeat(32768)));
        for invalid in ["", " ", "\n", "证书", &"x".repeat(32769)] {
            assert!(!valid_public_handoff_input(invalid));
        }
        assert_eq!(decode_import_result("REVIEWED_LEAF\n"), Confirmed);
        for invalid in ["", "ACTIVE\n", "HISTORICAL_ACCEPTANCE\n", "REVIEWED_LEAF", "REVIEWED_LEAF\nextra"] {
            assert_eq!(decode_import_result(invalid), Unconfirmed);
        }
        assert_eq!(import_local_reviewed_leaf(false, "{}".into()), Unconfirmed);
        assert_eq!(import_local_reviewed_leaf(true, "".into()), Unconfirmed);
    }
    #[test]
    fn pairing_bridge_requires_consent_canonical_input_and_exact_receipt() {
        use crate::pairing_session::PairingState::*;
        assert_eq!(pair_local_enrollment(false, "A".repeat(43)), Unconfirmed);
        assert_eq!(pair_local_enrollment(true, "A".repeat(42) + "B"), Unconfirmed);
        assert_eq!(decode_pair_result("AWAITING_REVIEW\n"), Pending);
        for invalid in ["", "AWAITING_REVIEW", "AWAITING_REVIEW\nextra", "ACTIVE\n", "REVIEWED_LEAF\n"] {
            assert_eq!(decode_pair_result(invalid), Unconfirmed);
        }
    }
    #[test]
    fn activation_requires_consent_and_exact_historical_receipt() {
        use crate::pairing_session::PairingState::*;
        assert_eq!(activate_local_enrollment(false), Unconfirmed);
        assert_eq!(decode_activation_result("HISTORICAL_ACCEPTANCE\n"), Confirmed);
        for invalid in ["", "HISTORICAL_ACCEPTANCE", "HISTORICAL_ACCEPTANCE\nextra", "ACTIVE\n", "REVIEWED_LEAF\n", "ACTIVATION_UNCONFIRMED\n"] {
            assert_eq!(decode_activation_result(invalid), Unconfirmed);
        }
    }
    #[test]
    fn package_allowlist_rejects_ambiguous_state() {
        assert_eq!(package("install ok installed|0.1.0~dev1"), "preview_candidate");
        assert_eq!(package("install ok installed|9.9"), "unrecognized_version");
        assert_eq!(package("deinstall ok config-files|0.1.0~dev1"), "not_installed");
        for raw in ["", "install reinstreq half-installed|1", "install ok installed|", "garbage|1",
            "install ok installed|1\ninstall ok installed|2", "install ok installed|1|2"] {
            assert_eq!(package(raw), UNKNOWN);
        }
    }
    #[test]
    fn unit_metadata_never_exposes_dropin_paths_and_rejects_duplicates() {
        assert_eq!(unit("ActiveState=inactive\nUnitFileState=disabled\nDropInPaths=\nNeedDaemonReload=no\n"),
            ["inactive", "disabled", "none_reported", "not_required"]);
        assert_eq!(unit("ActiveState=active\nUnitFileState=enabled\nDropInPaths=/home/private/a.conf\nNeedDaemonReload=yes"),
            ["active", "enabled", "present_unreviewed", "reload_required"]);
        assert_eq!(unit("ActiveState=inactive\nActiveState=active"), [UNKNOWN; 4]);
        assert_eq!(unit(""), [UNKNOWN; 4]);
    }
    #[test]
    fn default_metadata_cannot_support_clean_review() {
        let m = RuntimeMetadata::default();
        assert!(!m.attempted() && !m.package_clean() && !m.service_clean());
        assert!(m.rows().iter().all(|(_, v)| *v == UNKNOWN));
    }
    #[test]
    fn runtime_projection_never_grants_installation_and_clears_stale_metadata() {
        use crate::review::{GateStatus, runtime_diagnostic, runtime_review_gates};
        use crate::Workspace;
        let clean = RuntimeMetadata { attempted: true, package: "not_installed",
            service: "inactive", unit: "disabled", dropins: "none_reported",
            reload: "not_required", legacy: "not_detected", graphics: GraphicsMetadata::default() };
        let gates = runtime_review_gates(HostIdentity::PopOs24Amd64, clean);
        assert_eq!(gates[1].status, GateStatus::MetadataOnly);
        assert_eq!(gates[2].status, GateStatus::MetadataOnly);
        assert_eq!(gates[3].status, GateStatus::NotChecked);
        assert!(gates[4..].iter().all(|g| g.status == GateStatus::NotApproved));
        let dirty = RuntimeMetadata { service: "active", unit: "enabled", dropins: "present_unreviewed", ..clean };
        assert_eq!(runtime_review_gates(HostIdentity::PopOs24Amd64, dirty)[2].status, GateStatus::Blocked);
        let report = runtime_diagnostic(HostIdentity::PopOs24Amd64, dirty);
        for line in ["systemd_service=running_unapproved", "systemd_unit=enabled_unapproved",
            "systemd_dropins=present_unreviewed", "install_authorized=false",
            "agent_start_authorized=false", "cosmic_preflight=not_verified"] {
            assert!(report.lines().any(|actual| actual == line));
        }
        let mut workspace = Workspace::default();
        workspace.replace_runtime_metadata(HostIdentity::PopOs24Amd64, clean);
        workspace.replace_runtime_metadata(HostIdentity::Blocked, dirty);
        assert!(!workspace.runtime_metadata().attempted());
        assert!(workspace.runtime_metadata().rows().iter().all(|(_, value)| *value == UNKNOWN));
    }

    #[test]
    fn graphics_projection_is_advisory_and_cleared_on_failure() {
        use crate::review::{GateStatus, runtime_review_gates, runtime_diagnostic};
        use crate::Workspace;
        let graphics = GraphicsMetadata::from_observations(HostIdentity::PopOs24Amd64, SessionClaim::CosmicWayland, true, true);
        let m = RuntimeMetadata { attempted: true, graphics, ..RuntimeMetadata::default() };
        let gates = runtime_review_gates(HostIdentity::PopOs24Amd64, m);
        assert_eq!(gates[3].status, GateStatus::MetadataOnly);
        assert!(gates[4..].iter().all(|g| g.status == GateStatus::NotApproved));
        let report = runtime_diagnostic(HostIdentity::PopOs24Amd64, m);
        assert!(report.contains("cosmic_preflight=metadata_checked_not_l3"));
        let kde = RuntimeMetadata { graphics: GraphicsMetadata::from_observations(
            HostIdentity::PopOs24Amd64, SessionClaim::KdeX11, true, false), ..m };
        let kde_gates = runtime_review_gates(HostIdentity::PopOs24Amd64, kde);
        assert_eq!(kde_gates[3].status, GateStatus::MetadataOnly);
        assert!(kde_gates[4..].iter().all(|g| g.status == GateStatus::NotApproved));
        let kde_report = runtime_diagnostic(HostIdentity::PopOs24Amd64, kde);
        for line in ["desktop_session_claim=kde_x11_claim", "desktop_preflight=metadata_checked_not_l3",
                     "cosmic_preflight=not_verified", "install_authorized=false", "agent_start_authorized=false"] {
            assert!(kde_report.lines().any(|actual| actual == line));
        }
        assert!(report.contains("install_authorized=false"));
        let mut workspace = Workspace::default();
        workspace.replace_runtime_metadata(HostIdentity::PopOs24Amd64, m);
        workspace.replace_host_identity(HostIdentity::NotChecked);
        assert!(!workspace.runtime_metadata().graphics().attempted());
    }

    #[cfg(target_os = "linux")]
    #[test]
    #[ignore = "Explicit disposable non-root Ubuntu process boundary smoke"]
    fn live_query_boundary_rejects_failed_and_oversize_output() {
        assert_eq!(bounded_query(&["/usr/bin/printf", "%s", "fixture"]), Some("fixture".into()));
        assert_eq!(bounded_query(&["/usr/bin/false"]), None);
        assert_eq!(bounded_query(&["/usr/bin/printf", "\\377"]), None);
        let exact = "x".repeat(4096);
        assert_eq!(bounded_query(&["/usr/bin/printf", "%s", &exact]), Some(exact.clone()));
        let excess = "x".repeat(4097);
        assert_eq!(bounded_query(&["/usr/bin/printf", "%s", &excess]), None);
        assert_eq!(bounded_query(&["/usr/bin/yes", "fixture"]), None);
    }

    #[cfg(target_os = "linux")]
    #[test]
    #[ignore = "Explicit disposable non-root Ubuntu process boundary smoke"]
    fn live_query_boundary_times_out_and_escalates() {
        use std::time::{Duration, Instant};
        let started = Instant::now();
        assert_eq!(bounded_query(&["/usr/bin/sleep", "30"]), None);
        assert!(started.elapsed() >= Duration::from_secs(3));
        assert!(started.elapsed() < Duration::from_secs(10));
        // Fixed test fixture only: ignore TERM and hold stdout open. Coreutils
        // must escalate to KILL, and the reader/wait must return no metadata.
        let started = Instant::now();
        assert_eq!(bounded_query(&["/usr/bin/python3", "-I", "-c",
            "import signal,time; signal.signal(signal.SIGTERM, signal.SIG_IGN); print('fixture', flush=True); time.sleep(30)"]), None);
        assert!(started.elapsed() >= Duration::from_secs(4));
        assert!(started.elapsed() < Duration::from_secs(12));
    }

    #[cfg(target_os = "linux")]
    #[test]
    #[ignore = "Explicit disposable non-root Ubuntu smoke"]
    fn live_ubuntu_runtime_readonly() {
        let (identity, metadata) = inspect_runtime();
        assert_eq!(identity, HostIdentity::Other);
        assert!(metadata.attempted());
        // This runner need not have a running systemd or an installed Agent.
        assert!(matches!(metadata.rows()[0].1, "unverified" | "not_installed" | "preview_candidate" | "unrecognized_version"));
        assert!(matches!(metadata.rows()[1].1, "unverified" | "active" | "inactive" | "failed"));
        assert_eq!(metadata.rows()[5].1, legacy());
        assert!(metadata.graphics().attempted());
        assert!(!metadata.graphics().metadata_complete());
        assert_eq!(metadata.graphics().rows()[1].1, "软件包元数据齐全");
    }
}
