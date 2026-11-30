//! Root-side read-only package and systemd evidence candidate.
//! Not an approved runtime provider. No start/stop/reload, install, caller
//! paths, or authority conversion. A matching archive is still untrusted
//! until independently approved; this observes only a moment in time.
use crate::release::{ArchiveEvidence, sha256};
use crate::transaction::{Unverified, apt_plan::PackageIdentity};
use std::fs;
use std::io::Read;
use std::os::unix::fs::MetadataExt;
use std::path::Path;
use std::process::{Command, Output, Stdio};

const BIN: &str = "/usr/bin/lanveriq-agent";
const UNIT: &str = "/usr/lib/systemd/system/lanveriq-agent.service";
const NAME: &str = PackageIdentity::ProductCandidate.name();
const PREVIEW: &str = PackageIdentity::IsolatedPreview.name();
const MAX_OUTPUT: usize = 16384;

#[derive(Debug, PartialEq, Eq)]
pub enum PackageState {
    Absent,
    InstalledMatchingCandidate,
}

#[derive(Debug, PartialEq, Eq)]
pub struct HostEvidence {
    pub package: PackageState,
    pub stopped_and_disabled_observed: bool,
    pub retained_digest: crate::transaction::Digest,
}

fn query(program: &str, args: &[&str]) -> Result<Output, Unverified> {
    let result = Command::new("/usr/bin/timeout")
        .args(["--kill-after=1s", "5s", program])
        .args(args)
        .env_clear()
        .env("LC_ALL", "C")
        .env("PATH", "/usr/bin:/bin")
        .current_dir("/")
        .stdin(Stdio::null())
        .output()
        .map_err(|_| Unverified)?;
    if result.stdout.len() > MAX_OUTPUT || result.stderr.len() > MAX_OUTPUT {
        return Err(Unverified);
    }
    Ok(result)
}

fn absent(path: &str) -> bool {
    matches!(fs::symlink_metadata(path), Err(e) if e.kind() == std::io::ErrorKind::NotFound)
}

fn root_custody(path: &Path, mode: u32) -> Result<(), Unverified> {
    let m = fs::symlink_metadata(path).map_err(|_| Unverified)?;
    if !m.is_file() || m.uid() != 0 || m.gid() != 0 || m.nlink() != 1
        || m.mode() & 0o7777 != mode
        || m.len() == 0 || m.len() > 128 * 1024 * 1024
    {
        return Err(Unverified);
    }
    for parent in path.ancestors().skip(1) {
        let m = fs::symlink_metadata(parent).map_err(|_| Unverified)?;
        if !m.is_dir() || m.uid() != 0 || m.gid() != 0 || m.mode() & 0o022 != 0 {
            return Err(Unverified);
        }
    }
    Ok(())
}

fn package_version(
    code: Option<i32>,
    stdout: &str,
    stderr: &str,
    name: &str,
) -> Result<Option<String>, Unverified> {
    if code == Some(1) && stdout.is_empty()
        && stderr == format!("dpkg-query: no packages found matching {name}\n")
    {
        return Ok(None);
    }
    if code != Some(0) || !stderr.is_empty() {
        return Err(Unverified);
    }
    let prefix = format!("{name}|amd64|install ok installed|");
    let version = stdout.strip_prefix(&prefix).ok_or(Unverified)?;
    if version.is_empty() || version.len() > 180 || !version.as_bytes()[0].is_ascii_digit()
        || !version.bytes().all(|b| b.is_ascii_alphanumeric() || b".+:~-".contains(&b))
    {
        return Err(Unverified);
    }
    Ok(Some(version.into()))
}

fn observed_version(name: &str) -> Result<Option<String>, Unverified> {
    let output = query("/usr/bin/dpkg-query", &[
        "-W", "-f=${Package}|${Architecture}|${Status}|${Version}", name,
    ])?;
    package_version(
        output.status.code(),
        std::str::from_utf8(&output.stdout).map_err(|_| Unverified)?,
        std::str::from_utf8(&output.stderr).map_err(|_| Unverified)?,
        name,
    )
}

fn package_owns(path: &str) -> Result<(), Unverified> {
    let output = query("/usr/bin/dpkg-query", &["-S", "--", path])?;
    if !output.status.success() || !output.stderr.is_empty()
        || output.stdout != format!("{NAME}: {path}\n").as_bytes()
    {
        return Err(Unverified);
    }
    Ok(())
}

fn verify_file(path: &str, mode: u32, expected: [u8; 32]) -> Result<(), Unverified> {
    if expected == [0; 32] {
        return Err(Unverified);
    }
    let p = Path::new(path);
    root_custody(p, mode)?;
    package_owns(path)?;
    if sha256(p)? != expected {
        return Err(Unverified);
    }
    root_custody(p, mode)
}

const KEYS: [&str; 11] = [
    "Id", "LoadState", "ActiveState", "SubState", "UnitFileState", "FragmentPath",
    "DropInPaths", "NeedDaemonReload", "MainPID", "ControlPID", "Job",
];

fn stopped_unit(raw: &str, installed: bool) -> bool {
    let mut values = [None; KEYS.len()];
    for line in raw.lines() {
        let Some((key, value)) = line.split_once('=') else { return false; };
        let Some(index) = KEYS.iter().position(|k| *k == key) else { return false; };
        if values[index].replace(value).is_some() { return false; }
    }
    let expected = if installed {
        ["lanveriq-agent.service", "loaded", "inactive", "dead", "disabled", UNIT, "", "no", "0", "0", ""]
    } else {
        ["lanveriq-agent.service", "not-found", "inactive", "dead", "", "", "", "no", "0", "0", ""]
    };
    values.iter().zip(expected).all(|(actual, expected)| *actual == Some(expected))
}

fn inspect_unit(installed: bool) -> Result<(), Unverified> {
    let mut args = vec!["--system", "--no-pager", "--no-ask-password", "--all", "show"];
    let properties: Vec<_> = KEYS.iter().map(|key| format!("--property={key}")).collect();
    args.extend(properties.iter().map(String::as_str));
    args.extend(["--", "lanveriq-agent.service"]);
    let output = query("/usr/bin/systemctl", &args)?;
    if !output.status.success() || !output.stderr.is_empty()
        || !stopped_unit(std::str::from_utf8(&output.stdout).map_err(|_| Unverified)?, installed)
    {
        return Err(Unverified);
    }
    Ok(())
}

fn observe_package(candidate: &ArchiveEvidence) -> Result<PackageState, Unverified> {
    if observed_version(PREVIEW)?.is_some() {
        return Err(Unverified);
    }
    match observed_version(NAME)? {
        None if absent(BIN) && absent(UNIT) => Ok(PackageState::Absent),
        Some(version) if version == candidate.release.version => {
            if candidate.elf_sha256 != candidate.release.expected_payload_sha256 {
                return Err(Unverified);
            }
            verify_file(BIN, 0o755, candidate.elf_sha256)?;
            verify_file(UNIT, 0o644, candidate.unit_sha256)?;
            Ok(PackageState::InstalledMatchingCandidate)
        }
        _ => Err(Unverified),
    }
}

// The transport peer validator intentionally refuses uid 0. The worker
// itself has the opposite role: require all four native UIDs to be root.
fn root_ids(status: &str) -> bool {
    let mut rows = status.lines().filter_map(|line| line.strip_prefix("Uid:"));
    let Some(row) = rows.next() else { return false; };
    rows.next().is_none() && row.split_ascii_whitespace().eq(["0", "0", "0", "0"])
}

fn root_worker() -> Result<(), Unverified> {
    let mut status = String::new();
    fs::File::open("/proc/self/status").map_err(|_| Unverified)?
        .take(16385).read_to_string(&mut status).map_err(|_| Unverified)?;
    if status.len() > 16384 || !root_ids(&status) {
        return Err(Unverified);
    }
    Ok(())
}

/// Intended for an independently authorized root-side worker only.
/// The current IPC never calls this. No trusted time, historical-version
/// comparison, complete retained-state policy or native transaction lock here.
pub fn inspect_candidate(candidate: &ArchiveEvidence) -> Result<HostEvidence, Unverified> {
    root_worker()?;
    if ![
        "/usr/local/bin/lanveriq-agent",
        "/run/lanveriq-agent",
        "/etc/systemd/system/lanveriq-agent.service",
        "/run/systemd/system/lanveriq-agent.service",
        "/etc/systemd/system/multi-user.target.wants/lanveriq-agent.service",
    ].iter().all(|path| absent(path)) {
        return Err(Unverified);
    }
    let package = observe_package(candidate)?;
    inspect_unit(package == PackageState::InstalledMatchingCandidate)?;
    let retained_digest = crate::retained::observe()?;
    // Re-read package and unit evidence after the bounded retained scan.
    if observe_package(candidate)? != package {
        return Err(Unverified);
    }
    inspect_unit(package == PackageState::InstalledMatchingCandidate)?;
    Ok(HostEvidence { package, stopped_and_disabled_observed: true, retained_digest })
}

#[cfg(test)]
pub(crate) mod tests {
    use super::*;

    #[test]
    fn package_and_service_observations_reject_ambiguous_state() {
        assert!(root_ids("Uid:\t0\t0\t0\t0\n"));
        assert!(!root_ids("Uid: 1000 0 0 0\n"));
        assert!(!root_ids("Uid: 0 0 0 0\nUid: 0 0 0 0\n"));
        assert!(!root_ids("Uid: 0 0 0\n"));
        let absent = format!("dpkg-query: no packages found matching {NAME}\n");
        assert_eq!(package_version(Some(1), "", &absent, NAME), Ok(None));
        assert!(package_version(Some(1), "", "", NAME).is_err());
        assert!(package_version(Some(2), "", &absent, NAME).is_err());
        let installed = format!("{NAME}|amd64|install ok installed|0.1.0~dev1");
        assert_eq!(package_version(Some(0), &installed, "", NAME), Ok(Some("0.1.0~dev1".into())));
        for wrong in [
            installed.replace("amd64", "arm64"),
            installed.replace("install ok installed", "install reinstreq half-installed"),
            format!("{installed}\n{installed}"),
            installed.replace("0.1.0~dev1", "--option"),
        ] {
            assert!(package_version(Some(0), &wrong, "", NAME).is_err());
        }
        let good = format!("Id=lanveriq-agent.service\nLoadState=loaded\nActiveState=inactive\nSubState=dead\nUnitFileState=disabled\nFragmentPath={UNIT}\nDropInPaths=\nNeedDaemonReload=no\nMainPID=0\nControlPID=0\nJob=\n");
        assert!(stopped_unit(&good, true));
        for bad in [
            good.replace("inactive", "active"),
            good.replace("disabled", "enabled"),
            good.replace("DropInPaths=", "DropInPaths=/etc/override.conf"),
            good.replace("NeedDaemonReload=no", "NeedDaemonReload=yes"),
            good.replace("MainPID=0", "MainPID=9"),
            good.replace("Job=\n", "Job=7\n"),
            format!("{good}ActiveState=inactive\n"),
            good.replace("ControlPID=0\n", ""),
        ] {
            assert!(!stopped_unit(&bad, true));
        }
        assert!(!stopped_unit(&good, false));
    }

    pub(crate) fn real_package_absence_and_no_systemd_refuse() {
        assert!(root_worker().is_ok());
        assert!(Path::new("/.dockerenv").is_file());
        assert!(!Path::new("/run/systemd/system").exists());
        assert_eq!(observed_version(NAME), Ok(None));
        assert_eq!(observed_version(PREVIEW), Ok(None));
        assert!(inspect_unit(false).is_err());
        let retained = crate::retained::observe().unwrap();
        assert_eq!(retained, crate::retained::observe().unwrap());
        println!("PASS: actual dpkg absence, stable retained observation and missing systemd refused");
    }
}
