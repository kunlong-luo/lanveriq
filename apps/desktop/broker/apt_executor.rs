//! Shared native APT execution candidate, compiled only in the existing
//! nonrelease integration/test targets. The sole constructor boundary is
//! the already reviewed disposable OCI fixture, NOT a graphical VM or host.
//! Never call from a GUI, a product daemon or an authorization provider.
//! Native simulation is advisory; post-state and durable reservation remain
//! the coordinator's responsibility. No extra command/source/path input.
use crate::transaction::{
    Action, Installed, Plan, Unverified,
    apt_plan::{AptPlan, PackageIdentity},
    os_peer,
};
use std::fmt::Write as _;
use std::fs;
use std::path::Path;
use std::process::Command;

const OLD: &str = "0.1.0~dev0";
const NEW: &str = "0.1.0~dev1";
const BOOT: &str = "/etc/systemd/system/multi-user.target.wants/lanveriq-agent.service";
const LAB: &str = "/mnt/lanveriq-lab";
const ANCHOR: &str = "/mnt/lanveriq-anchor";

fn absent(path: &str) -> bool {
    matches!(fs::symlink_metadata(path), Err(e) if e.kind() == std::io::ErrorKind::NotFound)
}

pub(crate) fn scope() -> bool {
    std::env::var("LANVERIQ_RUST_BROKER_OCI").as_deref() == Ok("disposable-only")
        && std::env::var("LANVERIQ_CI_PACKAGE_CASE").as_deref() == Ok("upgrade")
        && Path::new("/.dockerenv").is_file()
        && !Path::new("/run/systemd/system").exists()
        && fs::read_to_string("/proc/1/comm").is_ok_and(|s| s.trim() != "systemd")
        && os_peer::verify_root_worker().is_ok()
}

// Direct native APT port compiled only into the disposable OCI test binary.
// No host installation entry or product authorization provider.
pub(crate) fn direct() -> bool {
    std::env::var("LANVERIQ_RUST_DIRECT_APT").as_deref() == Ok("disposable-only")
}

pub(crate) fn direct_scope() -> bool {
    scope()
        && direct()
        && std::env::var("LANVERIQ_CI_PACKAGE_TRANSACTION_L2").as_deref()
            == Ok("disposable-oci-only")
        && std::env::var("LANVERIQ_LIFECYCLE_AUTH_L2").as_deref() == Ok("disposable-oci-only")
        && fs::read_to_string("/proc/self/mountinfo").is_ok_and(|mounts| {
            [
                LAB,
                ANCHOR,
                "/mnt/lanveriq-broker-source",
                "/mnt/rust-broker-test",
            ]
            .iter()
            .all(|path| {
                mounts.lines().any(|line| {
                    let fields: Vec<_> = line.split_ascii_whitespace().collect();
                    fields.get(4) == Some(path)
                        && fields
                            .get(5)
                            .is_some_and(|opts| opts.split(',').any(|o| o == "ro"))
                })
            })
        })
}

fn native_apt(
    args: &[&str],
    mutation: Option<(&Plan, PackageIdentity)>,
) -> Result<String, Unverified> {
    if !direct_scope() {
        return Err(Unverified);
    }
    let mut command = Command::new("/usr/bin/timeout");
    command
        .args(["--kill-after=1s", "45s", "/usr/bin/apt-get"])
        .args([
            "-oDir::Etc::sourcelist=/mnt/lanveriq-lab/lab.sources",
            "-oDir::Etc::sourceparts=-",
            "-oDir::Etc::trusted=/dev/null",
            "-oDir::Etc::trustedparts=-",
            "-oAcquire::Languages=none",
            "-oAcquire::AllowInsecureRepositories=false",
            "-oAPT::Get::AllowUnauthenticated=false",
            "-oAcquire::Check-Valid-Until=true",
            "-oAcquire::Check-Date=true",
            "-oAPT::Update::Error-Mode=any",
            "-oAPT::Sandbox::User=root",
            "-oDebug::NoLocking=false",
            "-oDPkg::Lock::Timeout=0",
            "-oAPT::Get::Purge=false",
            "-oAPT::Get::AutomaticRemove=false",
        ])
        .env_clear()
        .env("LC_ALL", "C")
        .env("DEBIAN_FRONTEND", "noninteractive")
        .env("PATH", "/usr/sbin:/usr/bin:/sbin:/bin")
        .stdin(std::process::Stdio::null());
    if let Some((plan, identity)) = mutation {
        let action = match plan.action() {
            Action::Install => "install",
            Action::Upgrade => "upgrade",
            Action::Remove => "remove",
        };
        let mut digest = String::with_capacity(64);
        for byte in plan.before().release.archive {
            write!(&mut digest, "{byte:02x}").map_err(|_| Unverified)?;
        }
        command
            .args([
                "-oDPkg::Pre-Install-Pkgs::=/usr/bin/python3 /mnt/lanveriq-broker-source/verify_apt_locked_operations.py",
                "-oDPkg::Tools::options::/usr/bin/python3::Version=3",
            ])
            .env("LANVERIQ_LOCKED_APT_REVIEW", "disposable-only")
            .env("LANVERIQ_LOCKED_APT_ACTION", action)
            .env("LANVERIQ_LOCKED_APT_PACKAGE", identity.name())
            .env("LANVERIQ_LOCKED_APT_ARCHIVE", digest);
    }
    let output = command.args(args).output().map_err(|_| Unverified)?;
    let stdout = String::from_utf8(output.stdout).map_err(|_| Unverified)?;
    println!("{stdout}");
    eprintln!("{}", String::from_utf8_lossy(&output.stderr));
    if !output.status.success() {
        return Err(Unverified);
    }
    if mutation.is_some()
        && stdout
            .lines()
            .filter(|line| *line == "PASS: native APT locked operation reviewed")
            .count()
            != 1
    {
        return Err(Unverified);
    }
    Ok(stdout)
}

pub(crate) fn execute_oci(plan: &Plan, identity: PackageIdentity) -> Result<(), Unverified> {
    if !direct_scope() || !absent(BOOT) {
        return Err(Unverified);
    }
    // The existing disposable fixture remains restricted to exact dev0/dev1.
    let version = plan.before().release.version.as_str();
    match (plan.action(), &plan.before().installed, version) {
        (Action::Install, Installed::Absent, OLD) => {}
        (Action::Upgrade, Installed::Older { version: prior, .. }, NEW) if prior == OLD => {}
        (
            Action::Remove,
            Installed::Current {
                version: current, ..
            },
            NEW,
        ) if current == NEW => {}
        _ => return Err(Unverified),
    }
    let operation = AptPlan::from_plan(identity, plan)?;
    let arguments = operation.arguments();
    let args: Vec<&str> = arguments.iter().map(String::as_str).collect();
    if plan.action() != Action::Remove {
        native_apt(&["update"], None)?;
    }
    let mut simulation = vec!["--simulate"];
    simulation.extend_from_slice(&args);
    if !operation.matches_simulation(&native_apt(&simulation, None)?) {
        return Err(Unverified);
    }
    native_apt(&args, Some((plan, identity)))?;
    Ok(())
}
