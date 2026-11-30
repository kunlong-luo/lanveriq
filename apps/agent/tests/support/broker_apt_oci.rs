//! Actual Rust coordinator + SQLite over the existing isolated signed APT lab.
//! Test-only bridge. Product authorization is NOT implemented here: the
//! fixture independently verifies its own D-Bus caller and CI Polkit grant.
use super::*;
use sha2::{Digest as _, Sha256};
use std::fs;
use std::process::Command;

const PKG: &str = "lanveriq-agent-offline-preview";
const OLD: &str = "0.1.0~dev0";
const NEW: &str = "0.1.0~dev1";
const BIN: &str = "/usr/bin/lanveriq-agent";
const UNIT: &str = "/usr/lib/systemd/system/lanveriq-agent.service";
const BOOT: &str = "/etc/systemd/system/multi-user.target.wants/lanveriq-agent.service";
const CFG: &str = "/etc/lanveriq-agent/agent.toml";
const DATA: &str = "/var/lib/private/lanveriq-agent/ci-state";
const LAB: &str = "/mnt/lanveriq-lab";
const ANCHOR: &str = "/mnt/lanveriq-anchor";

fn hash(path: &Path) -> Result<Digest, Unverified> {
    let metadata = fs::symlink_metadata(path).map_err(|_| Unverified)?;
    if !metadata.is_file() || metadata.len() > 128 * 1024 * 1024 {
        return Err(Unverified);
    }
    Ok(Sha256::digest(fs::read(path).map_err(|_| Unverified)?).into())
}

fn anchor(name: &str) -> Result<Digest, Unverified> {
    let text = fs::read_to_string(format!("{ANCHOR}/{name}.sha256")).map_err(|_| Unverified)?;
    let mut digest = [0; 32];
    hex::decode_to_slice(text.strip_suffix('\n').ok_or(Unverified)?, &mut digest)
        .map_err(|_| Unverified)?;
    Ok(digest)
}

fn absent(path: &str) -> bool {
    matches!(fs::symlink_metadata(path), Err(e) if e.kind() == std::io::ErrorKind::NotFound)
}

fn retained() -> Result<Digest, Unverified> {
    let mut h = Sha256::new();
    for p in [CFG, DATA] {
        if absent(p) {
            h.update([0]);
        } else {
            h.update([1]);
            h.update(hash(Path::new(p))?);
        }
    }
    Ok(h.finalize().into())
}

fn installed() -> Result<Installed, Unverified> {
    let out = Command::new("/usr/bin/dpkg-query")
        .args(["-W", "-f=${Status}|${Version}", PKG])
        .env_clear()
        .env("LC_ALL", "C")
        .output()
        .map_err(|_| Unverified)?;
    if !absent(BOOT) {
        return Err(Unverified);
    }
    if out.status.code() == Some(1) && absent(BIN) && absent(UNIT) {
        return Ok(Installed::Absent);
    }
    let version = std::str::from_utf8(&out.stdout)
        .map_err(|_| Unverified)?
        .strip_prefix("install ok installed|")
        .ok_or(Unverified)?;
    let payload = hash(Path::new(BIN))?;
    if !out.status.success()
        || payload != anchor("elf")?
        || hash(Path::new(UNIT))? != anchor("unit")?
    {
        return Err(Unverified);
    }
    match version {
        OLD => Ok(Installed::Older {
            version: OLD.into(),
            payload,
        }),
        NEW => Ok(Installed::Current {
            version: NEW.into(),
            payload,
        }),
        _ => Err(Unverified),
    }
}

fn scope() -> bool {
    std::env::var("LANVERIQ_RUST_BROKER_OCI").as_deref() == Ok("disposable-only")
        && std::env::var("LANVERIQ_CI_PACKAGE_CASE").as_deref() == Ok("upgrade")
        && Path::new("/.dockerenv").is_file()
        && !Path::new("/run/systemd/system").exists()
        && fs::read_to_string("/proc/1/comm").is_ok_and(|s| s.trim() != "systemd")
        && fs::read_to_string("/proc/self/status").is_ok_and(|s| {
            s.lines().any(|l| {
                l.starts_with("Uid:") && l.split_ascii_whitespace().skip(1).all(|n| n == "0")
            })
        })
}

struct AptFixture {
    action: Action,
    nonce: u8,
}

impl SystemOperations for AptFixture {
    fn observe(&mut self, sender: &str) -> Result<Snapshot, Unverified> {
        if !scope() {
            return Err(Unverified);
        }
        let version = if self.action == Action::Install {
            OLD
        } else {
            NEW
        };
        let archive = anchor(if version == OLD { "prior-deb" } else { "deb" })?;
        let deb = format!("{LAB}/repo/pool/main/l/{PKG}/{PKG}_{version}_amd64.deb");
        let signed_index = anchor("release")?;
        if hash(Path::new(&deb))? != archive
            || hash(Path::new(&format!("{LAB}/repo/dists/lab/InRelease")))? != signed_index
        {
            return Err(Unverified);
        }
        Ok(Snapshot {
            // Synthetic coordinator peer. Actual OS sender verification and
            // CI Polkit grant occur INSIDE the existing fixture service.
            peer: Peer {
                unique_bus_name: sender.into(),
                uid: 65534,
                pid: 1,
                start_ticks: 1,
                active_local_session: "disposable-oci-fixture".into(),
            },
            release: Release {
                version: version.into(),
                archive,
                payload: anchor("elf")?,
                signed_index,
                publisher_root: hash(Path::new(&format!("{LAB}/keyrings/publisher.gpg")))?,
                // CI anchor digest is NOT an independent witness signature.
                independent_witness: hash(Path::new(&format!("{ANCHOR}/release.sha256")))?,
                high_water_sequence: 2,
            },
            installed: installed()?,
            retained: retained()?,
            stopped_and_disabled: true, // no systemd in this OCI, boot link checked
        })
    }

    fn authorize(&mut self, plan: &Plan) -> Result<Authorization, Unverified> {
        // Only the predeclared CI operation enters the actual fixture.
        // This is NOT a product OS authorization or an independent release grant.
        if !scope() || plan.action() != self.action || plan.id() != [self.nonce; 16] {
            return Err(Unverified);
        }
        Ok(Authorization::Granted)
    }

    fn apply(&mut self, plan: &Plan) -> Result<(), Unverified> {
        if !scope() || plan.action() != self.action {
            return Err(Unverified);
        }
        let operation = match self.action {
            Action::Install => "install",
            Action::Upgrade => "upgrade",
            Action::Remove => "remove",
        };
        let nonce = format!("{:032x}", self.nonce);
        let output = Command::new("/usr/sbin/runuser")
            .args([
                "-u",
                "nobody",
                "--",
                "/usr/bin/gdbus",
                "call",
                "--system",
                "--timeout",
                "120",
                "--dest",
                "org.lanveriq.CI.LifecycleLab",
                "--object-path",
                "/org/lanveriq/CI/LifecycleLab",
                "--method",
                "org.lanveriq.CI.LifecycleLab.Execute",
                &format!("'{operation}'"),
                &format!("'{nonce}'"),
            ])
            .output()
            .map_err(|_| Unverified)?;
        let reply = std::str::from_utf8(&output.stdout).map_err(|_| Unverified)?;
        println!("CI APT fixture {operation}: {}", reply.trim());
        if !output.status.success() || reply.trim() != "('PACKAGE_COMMITTED',)" {
            return Err(Unverified);
        }
        Ok(())
    }

    fn verify_post(&mut self, plan: &Plan) -> Result<PostState, Unverified> {
        let current = installed()?;
        // Native installed state OLD is current relative to the exact first
        // target. For subsequent upgrade observations it remains Older.
        let current = match current {
            Installed::Older { version, payload } if version == plan.before().release.version => {
                Installed::Current { version, payload }
            }
            other => other,
        };
        Ok(PostState {
            installed: current,
            retained: retained()?,
            stopped_and_disabled: absent(BOOT) && !Path::new("/run/systemd/system").exists(),
        })
    }
}

fn run(path: &Path, action: Action, nonce: u8) -> Outcome {
    let mut platform = Journaled::new(
        AptFixture { action, nonce },
        SqliteLedger::open_existing(path).unwrap(),
    );
    let plan = prepare(&mut platform, ":1.42", [nonce; 16], action).unwrap();
    execute(&mut platform, ":1.42", plan)
}

#[test]
#[ignore = "disposable networkless signed APT/Polkit fixture only"]
fn real_signed_apt_lifecycle_through_rust_coordinator_and_sqlite() {
    assert!(scope());
    assert_eq!(installed(), Ok(Installed::Absent));
    let (_dir, path) = provision();
    let original = retained().unwrap();
    assert_eq!(run(&path, Action::Install, 1), Outcome::Committed);
    assert!(matches!(installed(), Ok(Installed::Older { .. })));
    assert_eq!(retained().unwrap(), original);
    for (file, content) in [
        (CFG, b"CI config retained".as_slice()),
        (DATA, b"CI state retained".as_slice()),
    ] {
        fs::create_dir_all(Path::new(file).parent().unwrap()).unwrap();
        fs::write(file, content).unwrap();
    }
    let saved = retained().unwrap();
    assert_eq!(run(&path, Action::Upgrade, 2), Outcome::Committed);
    assert!(matches!(installed(), Ok(Installed::Current { .. })));
    assert_eq!(retained().unwrap(), saved);
    assert_eq!(run(&path, Action::Remove, 4), Outcome::Committed);
    assert_eq!(installed(), Ok(Installed::Absent));
    assert_eq!(retained().unwrap(), saved);
    // Real native frontend lock, not a simulated mutation error.
    let ready = _dir.path().join("locked");
    let mut lock = Command::new("/usr/bin/python3")
        .args(["-c", "import fcntl,pathlib,signal,sys; f=open('/var/lib/dpkg/lock-frontend','a'); fcntl.lockf(f,fcntl.LOCK_EX|fcntl.LOCK_NB); pathlib.Path(sys.argv[1]).touch(); signal.pause()"])
        .arg(&ready)
        .spawn()
        .unwrap();
    for _ in 0..100 {
        if ready.exists() {
            break;
        }
        std::thread::sleep(std::time::Duration::from_millis(50));
    }
    let locked = ready.exists();
    let result = if locked {
        Some(run(&path, Action::Install, 5))
    } else {
        None
    };
    let _ = lock.kill();
    let _ = lock.wait();
    assert!(locked);
    assert_eq!(result, Some(Outcome::RecoveryRequired));
    // Each run opens the actual Rust journal anew. The second call must
    // be blocked BEFORE invoking any fixture action, even after lock release.
    assert_eq!(run(&path, Action::Install, 5), Outcome::Replay);
    assert_eq!(run(&path, Action::Install, 6), Outcome::RecoveryRequired);
    assert_eq!(installed(), Ok(Installed::Absent));
    assert_eq!(retained().unwrap(), saved);
    println!(
        "PASS: Rust coordinator + SQLx ledger + native signed APT install/upgrade/remove and real lock failure; CI fixture only"
    );
}
