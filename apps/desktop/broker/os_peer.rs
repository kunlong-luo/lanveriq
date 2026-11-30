//! Linux-native, source-only peer and policy observation.
//! No server, product policy, interactive prompt, package commands or grants.
//! The future trusted D-Bus service must pass its transport-supplied sender,
//! never a sender string from GUI request arguments.

use super::{Action, Peer, Unverified};
use std::fs::File;
use std::io::Read;
use std::process::{Command, Stdio};

const DBUS: &str = "org.freedesktop.DBus";
const DBUS_PATH: &str = "/org/freedesktop/DBus";
const LOGIN: &str = "org.freedesktop.login1";
const LOGIN_PATH: &str = "/org/freedesktop/login1";
const MANAGER: &str = "org.freedesktop.login1.Manager";
const SESSION: &str = "org.freedesktop.login1.Session";
const MAX_BYTES: u64 = 16384;

fn unique_name(s: &str) -> bool {
    s.len() <= 255
        && s.strip_prefix(':').is_some_and(|v| {
            v.contains('.')
                && v.split('.')
                    .all(|part| !part.is_empty() && part.bytes().all(|b| b.is_ascii_digit()))
        })
}

fn object_path(s: &str) -> bool {
    s.len() <= 255
        && s.strip_prefix("/org/freedesktop/login1/session/")
            .is_some_and(|v| {
                !v.is_empty() && v.bytes().all(|b| b.is_ascii_alphanumeric() || b == b'_')
            })
}

fn quoted<'a>(s: &'a str, prefix: &str) -> Result<&'a str, Unverified> {
    let value = s.strip_prefix(prefix).ok_or(Unverified)?;
    let value = value
        .strip_prefix('"')
        .and_then(|v| v.strip_suffix('"'))
        .ok_or(Unverified)?;
    if value.is_empty() || value.contains(['"', '\\', '\n', '\r']) {
        return Err(Unverified);
    }
    Ok(value)
}

fn unsigned(s: &str) -> Result<u32, Unverified> {
    let value = s.strip_prefix("u ").ok_or(Unverified)?;
    if value.is_empty() || !value.bytes().all(|b| b.is_ascii_digit()) {
        return Err(Unverified);
    }
    value.parse().map_err(|_| Unverified)
}

// Fixed executable and bounded native output; no shell or inherited
// DBUS_SYSTEM_BUS_ADDRESS, PATH, locale or caller-provided options.
fn busctl(args: &[&str]) -> Result<String, Unverified> {
    let mut child = Command::new("/usr/bin/timeout")
        .args([
            "--kill-after=1s",
            "4s",
            "/usr/bin/busctl",
            "--system",
            "--no-pager",
            "--timeout=3s",
        ])
        .args(args)
        .env_clear()
        .env("LC_ALL", "C")
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::null())
        .spawn()
        .map_err(|_| Unverified)?;
    let mut out = Vec::new();
    let read = child
        .stdout
        .take()
        .ok_or(Unverified)?
        .take(MAX_BYTES + 1)
        .read_to_end(&mut out);
    let status = child.wait().map_err(|_| Unverified)?;
    if read.is_err() || !status.success() || out.len() as u64 > MAX_BYTES {
        return Err(Unverified);
    }
    let value = String::from_utf8(out).map_err(|_| Unverified)?;
    let line = value.strip_suffix('\n').ok_or(Unverified)?;
    if line.contains(['\n', '\r']) {
        return Err(Unverified);
    }
    Ok(line.into())
}

fn proc_file(pid: u32, name: &str) -> Result<String, Unverified> {
    let mut value = String::new();
    File::open(format!("/proc/{pid}/{name}"))
        .map_err(|_| Unverified)?
        .take(MAX_BYTES + 1)
        .read_to_string(&mut value)
        .map_err(|_| Unverified)?;
    if value.len() as u64 > MAX_BYTES {
        return Err(Unverified);
    }
    Ok(value)
}

fn kernel_start(pid: u32, uid: u32, status: &str, stat: &str) -> Result<u64, Unverified> {
    if uid == 0 || pid == 0 {
        return Err(Unverified);
    }
    let mut rows = status.lines().filter_map(|line| line.strip_prefix("Uid:"));
    let fields = rows.next().ok_or(Unverified)?;
    if rows.next().is_some() {
        return Err(Unverified);
    }
    let ids: Vec<u32> = fields
        .split_ascii_whitespace()
        .map(|x| x.parse().map_err(|_| Unverified))
        .collect::<Result<_, _>>()?;
    if ids != [uid; 4] {
        return Err(Unverified);
    }
    let (head, tail) = stat.rsplit_once(") ").ok_or(Unverified)?;
    let (record_pid, _) = head.split_once(" (").ok_or(Unverified)?;
    if record_pid.parse::<u32>().ok() != Some(pid) {
        return Err(Unverified);
    }
    let start = tail
        .split_ascii_whitespace()
        .nth(19)
        .ok_or(Unverified)?
        .parse::<u64>()
        .map_err(|_| Unverified)?;
    if start == 0 {
        return Err(Unverified);
    }
    Ok(start)
}

/// Verify native process identity for a transport-provided UID/PID pair.
pub fn verify_kernel(pid: u32, uid: u32) -> Result<u64, Unverified> {
    if uid == 0 || pid == 0 {
        return Err(Unverified);
    }
    kernel_start(
        pid,
        uid,
        &proc_file(pid, "status")?,
        &proc_file(pid, "stat")?,
    )
}

fn bus_identity(sender: &str) -> Result<(u32, u32, u64), Unverified> {
    if !unique_name(sender) {
        return Err(Unverified);
    }
    let uid = unsigned(&busctl(&[
        "call",
        DBUS,
        DBUS_PATH,
        DBUS,
        "GetConnectionUnixUser",
        "s",
        sender,
    ])?)?;
    let pid = unsigned(&busctl(&[
        "call",
        DBUS,
        DBUS_PATH,
        DBUS,
        "GetConnectionUnixProcessID",
        "s",
        sender,
    ])?)?;
    if uid == 0 || pid == 0 {
        return Err(Unverified);
    }
    let start = verify_kernel(pid, uid)?;
    Ok((uid, pid, start))
}

fn session_user(value: &str, uid: u32) -> bool {
    let Some(rest) = value.strip_prefix("(uo) ") else {
        return false;
    };
    let Some((id, path)) = rest.split_once(' ') else {
        return false;
    };
    id.parse::<u32>().ok() == Some(uid)
        && path == format!("\"/org/freedesktop/login1/user/_{uid}\"")
}

fn active_session(pid: u32, uid: u32) -> Result<String, Unverified> {
    let pid = pid.to_string();
    let value = busctl(&[
        "call",
        LOGIN,
        LOGIN_PATH,
        MANAGER,
        "GetSessionByPID",
        "u",
        &pid,
    ])?;
    let path = quoted(&value, "o ")?;
    if !object_path(path) {
        return Err(Unverified);
    }
    let property = |name| busctl(&["get-property", LOGIN, path, SESSION, name]);
    if property("Active")? != "b true"
        || property("Remote")? != "b false"
        || property("State")? != "s \"active\""
        || property("Class")? != "s \"user\""
        || !matches!(property("Type")?.as_str(), "s \"x11\"" | "s \"wayland\"")
        || !session_user(&property("User")?, uid)
    {
        return Err(Unverified);
    }
    let id = property("Id")?;
    let id = quoted(&id, "s ")?;
    if id.len() > 128
        || !id
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || b == b'_' || b == b'-')
    {
        return Err(Unverified);
    }
    Ok(id.into())
}

/// Read current kernel and logind state twice around the bus lookups.
/// Only a server receiving authenticated D-Bus transport metadata may
/// treat this as a peer observation. An untrusted UI string is not identity.
/// No fallback to a guessed user session, environment or caller claims.
pub fn observe_peer(sender: &str) -> Result<Peer, Unverified> {
    let (uid, pid, start_ticks) = bus_identity(sender)?;
    let active_local_session = active_session(pid, uid)?;
    if bus_identity(sender)? != (uid, pid, start_ticks)
        || active_session(pid, uid)? != active_local_session
        || bus_identity(sender)? != (uid, pid, start_ticks)
    {
        return Err(Unverified);
    }
    Ok(Peer {
        unique_bus_name: sender.into(),
        uid,
        pid,
        start_ticks,
        active_local_session,
    })
}

fn action_id(action: Action) -> &'static str {
    match action {
        Action::Install => "org.lanveriq.agent.package.install",
        Action::Upgrade => "org.lanveriq.agent.package.upgrade",
        Action::Remove => "org.lanveriq.agent.package.remove",
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum PolicyObservation {
    Denied,
    OsYesNotApproved,
}

fn policy_result(code: Option<i32>) -> Result<PolicyObservation, Unverified> {
    match code {
        Some(1) => Ok(PolicyObservation::Denied),
        Some(0) => Ok(PolicyObservation::OsYesNotApproved),
        _ => Err(Unverified),
    }
}

/// Noninteractive review only. There is intentionally no conversion into
/// Authorization::Granted; independent release authority is not approved.
/// The future interactive adapter needs its own review and acceptance.
pub fn review_policy(peer: &Peer, action: Action) -> Result<PolicyObservation, Unverified> {
    if observe_peer(&peer.unique_bus_name)? != *peer {
        return Err(Unverified);
    }
    let status = Command::new("/usr/bin/timeout")
        .args([
            "--kill-after=1s",
            "5s",
            "/usr/bin/pkcheck",
            "--action-id",
            action_id(action),
            "--system-bus-name",
            &peer.unique_bus_name,
        ])
        .env_clear()
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .status()
        .map_err(|_| Unverified)?;
    if observe_peer(&peer.unique_bus_name)? != *peer {
        return Err(Unverified);
    }
    policy_result(status.code())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn strict_bus_and_session_values() {
        assert!(unique_name(":1.42"));
        for invalid in ["root", ":1", ":1..2", ":1.2 --system", ":1.2\n", ":.1"] {
            assert!(!unique_name(invalid));
        }
        assert_eq!(unsigned("u 1000"), Ok(1000));
        assert!(unsigned("u 1000 0").is_err());
        assert!(unsigned("i 1000").is_err());
        assert!(object_path("/org/freedesktop/login1/session/_32"));
        assert!(!object_path("/org/freedesktop/login1/session/../../other"));
        assert!(session_user(
            "(uo) 1000 \"/org/freedesktop/login1/user/_1000\"",
            1000
        ));
        assert!(!session_user(
            "(uo) 1001 \"/org/freedesktop/login1/user/_1001\"",
            1000
        ));
        assert!(quoted("s \"bad\\path\"", "s ").is_err());
    }

    #[test]
    fn kernel_uid_and_pid_start_are_bound() {
        let tail = format!("S {} 42", vec!["0"; 18].join(" "));
        let stat = format!("123 (weird ) name) {tail}");
        let status = "Name:\ttest\nUid:\t1000\t1000\t1000\t1000\n";
        assert_eq!(kernel_start(123, 1000, status, &stat), Ok(42));
        assert!(kernel_start(124, 1000, status, &stat).is_err());
        assert!(kernel_start(123, 0, status, &stat).is_err());
        assert!(kernel_start(123, 1000, "Uid: 1000 0 1000 1000", &stat).is_err());
        assert!(kernel_start(123, 1000, "Uid: 1000 1000 1000 1000\nUid: 0 0 0 0", &stat).is_err());
    }

    #[test]
    fn policy_yes_is_not_a_product_grant() {
        assert_eq!(
            policy_result(Some(0)),
            Ok(PolicyObservation::OsYesNotApproved)
        );
        assert_eq!(policy_result(Some(1)), Ok(PolicyObservation::Denied));
        for code in [Some(2), Some(124), Some(127), None] {
            assert!(policy_result(code).is_err());
        }
        assert_ne!(action_id(Action::Install), action_id(Action::Upgrade));
        assert_ne!(action_id(Action::Upgrade), action_id(Action::Remove));
    }

    #[test]
    fn real_proc_self_has_consistent_kernel_identity() {
        let pid = std::process::id();
        let status = proc_file(pid, "status").unwrap();
        let uid = status
            .lines()
            .find_map(|line| line.strip_prefix("Uid:"))
            .unwrap()
            .split_ascii_whitespace()
            .next()
            .unwrap()
            .parse::<u32>()
            .unwrap();
        let result = kernel_start(pid, uid, &status, &proc_file(pid, "stat").unwrap());
        if uid == 0 {
            assert!(result.is_err());
        } else {
            assert!(result.unwrap() > 0);
        }
    }
}
