//! Shared Linux kernel peer validation. Bus identity and policy checks
//! now live in the same-connection typed zbus adapter; no CLI fallback.
use super::Unverified;
use std::fs::File;
use std::io::Read;

const MAX_BYTES: u64 = 16384;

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

// The privileged worker is not a transport peer. Require all four
// native UIDs to be root; never relax verify_kernel's nonroot constraint.
fn root_ids(status: &str) -> bool {
    let mut rows = status.lines().filter_map(|line| line.strip_prefix("Uid:"));
    let Some(row) = rows.next() else {
        return false;
    };
    rows.next().is_none() && row.split_ascii_whitespace().eq(["0", "0", "0", "0"])
}

pub fn verify_root_worker() -> Result<(), Unverified> {
    root_ids(&proc_file(std::process::id(), "status")?)
        .then_some(())
        .ok_or(Unverified)
}

#[cfg(test)]
mod tests {
    use super::*;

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
    fn root_worker_identity_is_separate_from_nonroot_peer() {
        assert!(root_ids("Uid: 0 0 0 0"));
        assert!(!root_ids("Uid: 1000 0 0 0"));
        assert!(!root_ids("Uid: 0 0 0"));
        assert!(!root_ids("Uid: 0 0 0 0\nUid: 0 0 0 0"));
        let status = proc_file(std::process::id(), "status").unwrap();
        assert_eq!(verify_root_worker().is_ok(), root_ids(&status));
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
        let result = verify_kernel(pid, uid);
        if uid == 0 {
            assert!(result.is_err());
        } else {
            assert!(result.unwrap() > 0);
        }
    }
}
