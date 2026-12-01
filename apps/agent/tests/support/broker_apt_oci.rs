//! Actual Rust coordinator + SQLite over the existing isolated signed APT lab.
//! Test-only bridge. Product authorization is NOT implemented here: the
//! fixture independently verifies its own D-Bus caller and CI Polkit grant.
use super::*;
use sha2::{Digest as _, Sha256};
use std::fs;
use std::process::Command;
use transaction::apt_plan::{AptPlan, PackageIdentity};

fn identity() -> PackageIdentity {
    if std::env::var("LANVERIQ_RUST_PRODUCT_APT").as_deref() == Ok("disposable-only") {
        assert!(direct_scope());
        PackageIdentity::ProductCandidate
    } else {
        PackageIdentity::IsolatedPreview
    }
}

fn expected_payload(version: &str) -> Result<Digest, Unverified> {
    if identity() == PackageIdentity::ProductCandidate && version == OLD {
        anchor("prior-elf")
    } else {
        anchor("elf")
    }
}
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
    if identity() == PackageIdentity::ProductCandidate {
        if !direct_scope() {
            return Err(Unverified);
        }
        return crate::retained::observe();
    }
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
        .args(["-W", "-f=${Status}|${Version}", identity().name()])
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
        || payload != expected_payload(version)?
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

// Direct native APT port compiled only into the disposable OCI test binary.
// No host installation entry or product authorization provider.
fn direct() -> bool {
    std::env::var("LANVERIQ_RUST_DIRECT_APT").as_deref() == Ok("disposable-only")
}

fn direct_scope() -> bool {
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

fn native_apt(args: &[&str]) -> Result<String, Unverified> {
    if !direct_scope() {
        return Err(Unverified);
    }
    let output = Command::new("/usr/bin/timeout")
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
        ])
        .args(args)
        .env_clear()
        .env("LC_ALL", "C")
        .env("DEBIAN_FRONTEND", "noninteractive")
        .env("PATH", "/usr/sbin:/usr/bin:/sbin:/bin")
        .stdin(std::process::Stdio::null())
        .output()
        .map_err(|_| Unverified)?;
    let stdout = String::from_utf8(output.stdout).map_err(|_| Unverified)?;
    println!("{stdout}");
    eprintln!("{}", String::from_utf8_lossy(&output.stderr));
    if !output.status.success() {
        return Err(Unverified);
    }
    Ok(stdout)
}

fn apply_direct(plan: &Plan) -> Result<(), Unverified> {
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
    let operation = AptPlan::from_plan(identity(), plan)?;
    let arguments = operation.arguments();
    let args: Vec<&str> = arguments.iter().map(String::as_str).collect();
    if plan.action() != Action::Remove {
        native_apt(&["update"])?;
    }
    let mut simulation = vec!["--simulate"];
    simulation.extend_from_slice(&args);
    if !operation.matches_simulation(&native_apt(&simulation)?) {
        return Err(Unverified);
    }
    native_apt(&args)?;
    Ok(())
}

fn authorize_direct(action: Action) -> Result<Authorization, Unverified> {
    if !direct_scope() {
        return Err(Unverified);
    }
    let action_id = match action {
        Action::Install => "org.lanveriq.ci.lifecycle.install",
        Action::Upgrade => "org.lanveriq.ci.lifecycle.upgrade",
        Action::Remove => "org.lanveriq.ci.lifecycle.remove",
    };
    // Actual nonroot process identity, CI-only Polkit rule. NOT the
    // product D-Bus sender, logind session, or independent release grant.
    let result = Command::new("/usr/bin/timeout")
        .args([
            "--kill-after=1s",
            "10s",
            "/usr/sbin/runuser",
            "-u",
            "nobody",
            "--",
            "/usr/bin/python3",
            "-c",
            "import os,sys; assert os.getuid()==65534; start=open('/proc/self/stat').read().rsplit(') ',1)[1].split()[19]; os.execve('/usr/bin/pkcheck',['pkcheck','--action-id',sys.argv[1],'--process',f'{os.getpid()},{start},{os.getuid()}'],{})",
            action_id,
        ])
        .env_clear()
        .stdin(std::process::Stdio::null())
        .status()
        .map_err(|_| Unverified)?;
    match result.code() {
        Some(0) => Ok(Authorization::Granted),
        Some(1) => Ok(Authorization::Denied),
        _ => Err(Unverified),
    }
}

// The CI driver verifies this exact repository with the native product
// signature verifier before mounting it and its separate anchors read-only.
// Rebind all observed bytes here; still no independent production trust.
fn product_witness(version: &str) -> Result<Digest, Unverified> {
    if identity() != PackageIdentity::ProductCandidate || !direct_scope() {
        return Err(Unverified);
    }
    let (role, witness, signature) = match version {
        OLD => ("prior", "prior-witness", "prior-signature"),
        NEW => ("current", "witness", "signature"),
        _ => return Err(Unverified),
    };
    for (path, label) in [
        ("repo/dists/lab/main/binary-amd64/Packages", "packages"),
        ("keyrings/publisher.gpg", "publisher"),
        ("keyrings/witness.gpg", "witness-key"),
        (&format!("witness/{role}.manifest"), witness),
        (&format!("witness/{role}.sig"), signature),
    ] {
        if hash(Path::new(&format!("{LAB}/{path}")))? != anchor(label)? {
            return Err(Unverified);
        }
    }
    anchor(witness)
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
        let pkg = identity().name();
        let deb = format!("{LAB}/repo/pool/main/l/{pkg}/{pkg}_{version}_amd64.deb");
        let signed_index = anchor("release")?;
        if hash(Path::new(&deb))? != archive
            || hash(Path::new(&format!("{LAB}/repo/dists/lab/InRelease")))? != signed_index
        {
            return Err(Unverified);
        }
        let witness = if identity() == PackageIdentity::ProductCandidate {
            product_witness(version)?
        } else {
            hash(Path::new(&format!("{ANCHOR}/release.sha256")))?
        };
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
                payload: expected_payload(version)?,
                signed_index,
                publisher_root: hash(Path::new(&format!("{LAB}/keyrings/publisher.gpg")))?,
                // Both branches are CI-only; the product witness is a
                // real signature, but not an independently approved root.
                independent_witness: witness,
                high_water_sequence: if identity() == PackageIdentity::ProductCandidate
                    && version == OLD
                {
                    1
                } else {
                    2
                },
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
        if direct() {
            return authorize_direct(plan.action());
        }
        Ok(Authorization::Granted)
    }

    fn apply(&mut self, plan: &Plan) -> Result<(), Unverified> {
        if !scope() || plan.action() != self.action {
            return Err(Unverified);
        }
        if direct() {
            return apply_direct(plan);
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
        if identity() == PackageIdentity::ProductCandidate {
            assert_eq!(path, Path::new(PRODUCT_LEDGER));
            SqliteLedger::open_product_existing().unwrap()
        } else {
            SqliteLedger::open_existing(path).unwrap()
        },
    );
    let plan = prepare(&mut platform, ":1.42", [nonce; 16], action).unwrap();
    execute(&mut platform, ":1.42", plan)
}

#[test]
#[ignore = "disposable networkless signed APT/Polkit fixture only"]
fn real_signed_apt_lifecycle_through_rust_coordinator_and_sqlite() {
    assert!(scope());
    if direct() {
        assert!(direct_scope());
        assert!(!Path::new("/run/lanveriq-ci-package/transactions.sqlite").exists());
    }
    assert_eq!(installed(), Ok(Installed::Absent));
    if identity() == PackageIdentity::ProductCandidate {
        assert_ne!(
            expected_payload(OLD).unwrap(),
            expected_payload(NEW).unwrap()
        );
    }
    let (_dir, path) = if identity() == PackageIdentity::ProductCandidate {
        // Fixed root path is provisioned ONLY in the already scoped,
        // disposable product fixture. Never initialize on a real host.
        assert!(direct_scope());
        let path = PathBuf::from(PRODUCT_LEDGER);
        let parent = path.parent().unwrap();
        assert!(absent(parent.to_str().unwrap()));
        assert!(SqliteLedger::open_product_existing().is_err());
        fs::create_dir(parent).unwrap();
        fs::set_permissions(parent, fs::Permissions::from_mode(0o700)).unwrap();
        provision_at(&path);
        assert!(SqliteLedger::open_existing(&path).is_err());
        fs::set_permissions(parent, fs::Permissions::from_mode(0o770)).unwrap();
        assert!(SqliteLedger::open_product_existing().is_err());
        fs::set_permissions(parent, fs::Permissions::from_mode(0o700)).unwrap();
        assert!(SqliteLedger::open_product_existing().is_ok());
        (tempfile::tempdir().unwrap(), path)
    } else {
        provision()
    };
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
    if identity() == PackageIdentity::ProductCandidate {
        // Synthetic nested state only. Use the exact same fixed-root
        // scanner as the product's root-side candidate; no real credentials.
        for (file, bytes) in [
            (
                "/etc/lanveriq-agent/credentials/fixture.pem",
                b"CI placeholder".as_slice(),
            ),
            (
                "/var/lib/private/lanveriq-agent/outbox/fixture.sqlite",
                b"CI queue placeholder".as_slice(),
            ),
        ] {
            fs::create_dir_all(Path::new(file).parent().unwrap()).unwrap();
            fs::write(file, bytes).unwrap();
        }
        std::os::unix::fs::symlink("private/lanveriq-agent", "/var/lib/lanveriq-agent").unwrap();
        let unexpected = "/etc/lanveriq-agent/credentials/unexpected";
        std::os::unix::fs::symlink("fixture.pem", unexpected).unwrap();
        assert!(retained().is_err());
        fs::remove_file(unexpected).unwrap();
        let verified = retained().unwrap();
        assert_eq!(verified, retained().unwrap());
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
    if direct() {
        assert!(!Path::new("/run/lanveriq-ci-package/transactions.sqlite").exists());
        let rt = tokio::runtime::Builder::new_current_thread()
            .enable_all()
            .build()
            .unwrap();
        let rows: Vec<(String, i64)> = rt.block_on(async {
            let mut conn =
                SqliteConnection::connect_with(&SqliteConnectOptions::new().filename(&path))
                    .await
                    .unwrap();
            sqlx::query_as(
                "SELECT status,count(*) FROM broker_transactions GROUP BY status ORDER BY status",
            )
            .fetch_all(&mut conn)
            .await
            .unwrap()
        });
        assert_eq!(rows, vec![("committed".into(), 3), ("executing".into(), 1)]);
        if identity() == PackageIdentity::ProductCandidate {
            println!(
                "PASS: product identity and distinct historical/current ELF through single SQLx journal"
            );
            println!(
                "PASS: shared fixed retained tree evidence unchanged across product lifecycle"
            );
            println!("PASS: fixed root-owned product ledger through lifecycle and reopen");
        }
        println!(
            "PASS: direct Rust APT + single SQLx journal, native CI process Polkit, no Python transaction service"
        );
    } else {
        println!(
            "PASS: Rust coordinator + SQLx ledger + native signed APT install/upgrade/remove and real lock failure; CI fixture only"
        );
    }
}
