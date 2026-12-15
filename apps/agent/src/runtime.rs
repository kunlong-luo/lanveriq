use crate::config::AgentConfig;
use std::future::Future;
use std::time::Duration;
use tokio::time::{MissedTickBehavior, interval};

/// A cancellable, resource-bounded lifecycle. No actual collection or network
/// activity is performed in AGT-01. The interval is only a service liveness
/// scheduling primitive until authorized heartbeat work is implemented.
pub async fn run_until_shutdown<F>(config: &AgentConfig, shutdown: F)
where
    F: Future<Output = ()>,
{
    let mut ticks = interval(Duration::from_secs(config.runtime.cycle_seconds));
    ticks.set_missed_tick_behavior(MissedTickBehavior::Skip);
    tokio::pin!(shutdown);

    loop {
        tokio::select! {
            biased;
            () = &mut shutdown => {
                tracing::info!("agent stopping");
                break;
            }
            _ = ticks.tick() => {
                tracing::trace!("idle AGT-01 lifecycle tick (no collection)");
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::config::AgentConfig;

    #[tokio::test]
    async fn cancellation_wins_over_immediate_tick() {
        let config =
            AgentConfig::parse("schema_version = 1\n[runtime]\ncycle_seconds = 10\n").unwrap();
        let finished = tokio::time::timeout(
            Duration::from_secs(1),
            run_until_shutdown(&config, async {}),
        )
        .await;
        assert!(finished.is_ok());
    }

    #[tokio::test]
    async fn cancels_without_waiting_for_next_long_tick() {
        let config =
            AgentConfig::parse("schema_version = 1\n[runtime]\ncycle_seconds = 300\n").unwrap();
        let (sender, receiver) = tokio::sync::oneshot::channel::<()>();
        let future = run_until_shutdown(&config, async {
            let _ = receiver.await;
        });
        tokio::pin!(future);
        tokio::select! {
            _ = &mut future => panic!("agent exited before shutdown"),
            _ = tokio::time::sleep(Duration::from_millis(10)) => {}
        }
        sender.send(()).unwrap();
        assert!(
            tokio::time::timeout(Duration::from_secs(1), future)
                .await
                .is_ok()
        );
    }
}

// One shared owner-local foreground entry. The installed idle lifecycle above
// never calls it; the former MVP-15 example delegates to the same code.
#[cfg(target_os = "linux")]
mod local_heartbeat {
    use crate::heartbeat_runtime::HeartbeatSessionEnd;
    use crate::store::{OutboxStore, SyntheticQueueStatus};
    use crate::transport::run_local_development_heartbeat_session_observed;
    use serde::Deserialize;
    use std::fs::{File, Metadata, symlink_metadata};
    use std::io::{IsTerminal, Read, Write};
    use std::os::unix::fs::MetadataExt;
    use std::path::{Path, PathBuf};
    use std::time::Duration;
    use uuid::Uuid;

    const LIMIT: u64 = 256 * 1024;

    #[derive(Deserialize)]
    #[serde(deny_unknown_fields)]
    struct Profile {
        schema_version: u32,
        device_id: Uuid,
        policy_version: i64,
        state_file: PathBuf,
        ca_pem: PathBuf,
        approved_ca_sha256: String,
        identity_pem: PathBuf,
    }

    fn digest(value: &str) -> bool {
        value.len() == 64
            && value
                .bytes()
                .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
    }

    fn parse(bytes: &[u8]) -> Option<Profile> {
        let profile: Profile = toml::from_str(std::str::from_utf8(bytes).ok()?).ok()?;
        (profile.schema_version == 2
            && !profile.device_id.is_nil()
            && profile.policy_version > 0
            && digest(&profile.approved_ca_sha256)
            && [&profile.state_file, &profile.ca_pem, &profile.identity_pem]
                .iter()
                .all(|path| path.is_absolute()))
        .then_some(profile)
    }

    fn private(meta: &Metadata, uid: u32) -> bool {
        meta.is_file() && meta.uid() == uid && meta.mode() & 0o077 == 0 && meta.nlink() == 1
    }

    fn private_path(path: &Path, uid: u32) -> Option<Metadata> {
        if !path.is_absolute() || path.canonicalize().ok()? != path {
            return None;
        }
        let parent = path.parent()?.metadata().ok()?;
        let meta = symlink_metadata(path).ok()?;
        (parent.is_dir()
            && parent.uid() == uid
            && parent.mode() & 0o077 == 0
            && private(&meta, uid))
        .then_some(meta)
    }

    fn read_file(path: &Path, confidential: bool, uid: u32) -> Option<Vec<u8>> {
        if !path.is_absolute() {
            return None;
        }
        let before = if confidential {
            private_path(path, uid)?
        } else {
            symlink_metadata(path).ok()?
        };
        if !before.is_file() || !(1..=LIMIT).contains(&before.len()) {
            return None;
        }
        let file = File::open(path).ok()?;
        let opened = file.metadata().ok()?;
        if (before.dev(), before.ino()) != (opened.dev(), opened.ino())
            || (confidential && !private(&opened, uid))
        {
            return None;
        }
        let mut bytes = Vec::new();
        file.take(LIMIT + 1).read_to_end(&mut bytes).ok()?;
        (1..=LIMIT).contains(&(bytes.len() as u64)).then_some(bytes)
    }

    fn owner_uid(approved: bool) -> Result<u32, &'static str> {
        let uid = std::fs::metadata("/proc/self")
            .map_err(|_| "OWNER_REQUIRED")?
            .uid();
        if uid == 0 || !approved || !std::io::stdin().is_terminal() {
            return Err("EXPLICIT_OWNER_TERMINAL_REQUIRED");
        }
        Ok(uid)
    }

    pub async fn run(profile_path: &Path, approved: bool) -> Result<(), &'static str> {
        run_with_metrics(profile_path, approved, false).await
    }

    pub async fn run_with_metrics(
        profile_path: &Path,
        approved: bool,
        approved_metrics: bool,
    ) -> Result<(), &'static str> {
        let uid = owner_uid(approved)?;
        let mut interrupt =
            tokio::signal::unix::signal(tokio::signal::unix::SignalKind::interrupt())
                .map_err(|_| "STOP_SIGNAL_UNAVAILABLE")?;
        let mut terminate =
            tokio::signal::unix::signal(tokio::signal::unix::SignalKind::terminate())
                .map_err(|_| "STOP_SIGNAL_UNAVAILABLE")?;
        run_profile(
            profile_path,
            uid,
            async {
                tokio::select! {
                    _ = interrupt.recv() => {},
                    _ = terminate.recv() => {},
                }
            },
            |_| true,
            || println!("ACKNOWLEDGED"),
            approved_metrics,
        )
        .await
        .map(|_| ())
    }

    async fn run_profile<S, Q, F>(
        profile_path: &Path,
        uid: u32,
        stop: S,
        queue_observed: Q,
        observed: F,
        approved_metrics: bool,
    ) -> Result<HeartbeatSessionEnd, &'static str>
    where
        S: std::future::Future<Output = ()>,
        Q: Fn(&SyntheticQueueStatus) -> bool,
        F: Fn(),
    {
        let profile = parse(&read_file(profile_path, true, uid).ok_or("PROFILE_UNAVAILABLE")?)
            .ok_or("PROFILE_INVALID")?;
        private_path(&profile.state_file, uid).ok_or("STATE_CUSTODY_REJECTED")?;
        // Never open a state file that already has a journal or WAL sidecar.
        // An active writer must be stopped by its owner, not by this program.
        for suffix in ["-wal", "-shm", "-journal"] {
            let mut sidecar = profile.state_file.as_os_str().to_os_string();
            sidecar.push(suffix);
            match symlink_metadata(PathBuf::from(sidecar)) {
                Err(error) if error.kind() == std::io::ErrorKind::NotFound => {}
                _ => return Err("STATE_SIDECAR_PRESENT"),
            }
        }
        let ca = read_file(&profile.ca_pem, false, uid).ok_or("CA_UNAVAILABLE")?;
        let identity = read_file(&profile.identity_pem, true, uid).ok_or("IDENTITY_UNAVAILABLE")?;
        if !crate::transport::local_probe_ca_matches(&ca, &profile.approved_ca_sha256) {
            return Err("CA_PIN_MISMATCH");
        }
        let store = OutboxStore::open_existing_heartbeat_store(&profile.state_file)
            .await
            .map_err(|_| "STATE_UNAVAILABLE")?;
        // Keep every post-open result inside this scope so each normal
        // success or refusal awaits the same pool close before reporting.
        let result = async {
            // Read only the owner-bound synthetic queue before the idle-only
            // guard. A nonempty queue can be shown, but must still refuse POST.
            let queue = store
                .owner_queue_status(profile.device_id)
                .await
                .map_err(|_| "STATE_SCHEMA_OR_OWNER_REJECTED")?;
            if !queue_observed(&queue) {
                return Err("DESKTOP_PIPE_UNAVAILABLE");
            }
            store
                .prepare_local_development_schema(profile.device_id, profile.policy_version)
                .await
                .map_err(|_| "STATE_SCHEMA_OR_OWNER_REJECTED")?;
            println!("SESSION: foreground only; Ctrl+C stops after the current attempt");
            let mut sampler = crate::inventory_platform::LinuxHostMetricSampler::default();
            run_local_development_heartbeat_session_observed(
                &store,
                Some(&profile.approved_ca_sha256),
                &ca,
                &identity,
                profile.device_id,
                profile.policy_version,
                (stop, observed, |sent_at: &str| {
                    sampler.poll(approved_metrics, std::time::Instant::now(), sent_at)
                }),
            )
            .await
            .map_err(|_| "SESSION_REFUSED_OR_UNCERTAIN")
        }
        .await;
        store.close().await;
        let report = result?;
        println!("ACKNOWLEDGED_COUNT={}", report.accepted);
        match report.end {
            HeartbeatSessionEnd::Stopped => println!("SESSION_END=STOPPED"),
            HeartbeatSessionEnd::LimitReached => println!("SESSION_END=LIMIT_REACHED"),
            _ => return Err("SESSION_REFUSED_OR_UNCERTAIN"),
        }
        Ok(report.end)
    }

    fn queue_frame(queue: &SyntheticQueueStatus) -> String {
        let risk = if queue.gap_details_saturated {
            "S"
        } else if queue.recorded_quota_rejections > 0 {
            "R"
        } else {
            "N"
        };
        format!(
            "QUEUE_V1 {} {} {}\n",
            queue.event_count, queue.payload_bytes, risk
        )
    }

    const START: &[u8] = b"LANVERIQ_HEARTBEAT_START_V1\n";
    const STOP: &[u8] = b"LANVERIQ_HEARTBEAT_STOP_V1\n";

    fn exact_frame(reader: &mut impl Read, expected: &[u8]) -> bool {
        let mut frame = [0; 32];
        let Some(target) = frame.get_mut(..expected.len()) else {
            return false;
        };
        reader.read_exact(target).is_ok() && target == expected
    }

    /// Owner-approved source-build session, not an installed broker.
    /// The GUI receives no profile, identity, address or privilege.
    /// EOF, a second frame, signals and failed output stop further work.
    pub async fn desktop(profile_path: &Path, approved: bool) -> Result<(), &'static str> {
        use std::cell::RefCell;
        use std::process::{Command, Stdio};

        let uid = owner_uid(approved)?;
        let mut interrupt =
            tokio::signal::unix::signal(tokio::signal::unix::SignalKind::interrupt())
                .map_err(|_| "STOP_SIGNAL_UNAVAILABLE")?;
        let mut terminate =
            tokio::signal::unix::signal(tokio::signal::unix::SignalKind::terminate())
                .map_err(|_| "STOP_SIGNAL_UNAVAILABLE")?;
        let executable = Path::new(env!("CARGO_MANIFEST_DIR"))
            .join("../desktop/target/debug/lanveriq-desktop-gpui-candidate");
        let meta = symlink_metadata(&executable).map_err(|_| "DESKTOP_UNAVAILABLE")?;
        if !meta.is_file() || meta.uid() != uid || meta.mode() & 0o022 != 0 {
            return Err("DESKTOP_CUSTODY_REJECTED");
        }
        let mut child = Command::new(executable)
            .arg("--local-heartbeat-session")
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .spawn()
            .map_err(|_| "DESKTOP_UNAVAILABLE")?;
        let mut reader = child.stdout.take().ok_or("DESKTOP_PIPE_UNAVAILABLE")?;
        let writer = RefCell::new(child.stdin.take().ok_or("DESKTOP_PIPE_UNAVAILABLE")?);
        let (start_tx, start_rx) = tokio::sync::oneshot::channel();
        let (stop_tx, mut stop_rx) = tokio::sync::watch::channel(false);
        let reader_stop = stop_tx.clone();
        let reader_thread = std::thread::spawn(move || {
            let started = exact_frame(&mut reader, START);
            if start_tx.send(started).is_ok() && started {
                // Malformed input or EOF also stops; no second start.
                let _ = exact_frame(&mut reader, STOP);
            }
            let _ = reader_stop.send(true);
        });
        let shutdown = async {
            tokio::select! {
                _ = interrupt.recv() => {},
                _ = terminate.recv() => {},
            }
        };
        tokio::pin!(shutdown);
        let started = tokio::select! {
            biased;
            _ = &mut shutdown => false,
            result = tokio::time::timeout(Duration::from_secs(120), start_rx) => {
                matches!(result, Ok(Ok(true)))
            }
        };
        let send = |frame: &[u8]| {
            let mut output = writer.borrow_mut();
            output
                .write_all(frame)
                .and_then(|()| output.flush())
                .is_ok()
        };
        if !started {
            // Only this unprivileged child, never a host service.
            let _ = child.kill();
            let _ = child.wait();
            let _ = reader_thread.join();
            return Err("DESKTOP_START_NOT_CONFIRMED");
        }
        let result = run_profile(
            profile_path,
            uid,
            async {
                tokio::select! {
                    _ = &mut shutdown => {},
                    _ = stop_rx.wait_for(|stopped| *stopped) => {},
                }
            },
            |queue| {
                let delivered = send(queue_frame(queue).as_bytes());
                if delivered {
                    // Fixed observation marker only; never print queue contents.
                    println!("QUEUE_OBSERVED");
                }
                delivered
            },
            || {
                if !send(b"ACK\n") {
                    let _ = stop_tx.send(true);
                }
                println!("ACKNOWLEDGED");
            },
            false,
        )
        .await;
        let _ = send(match result {
            Ok(HeartbeatSessionEnd::Stopped) => b"STOPPED\n",
            Ok(HeartbeatSessionEnd::LimitReached) => b"LIMIT_REACHED\n",
            _ => b"REFUSED\n",
        });
        drop(writer);
        // SQLite is closed and no heartbeat remains active. Reap only the
        // child we started when the operator closes its result window.
        let _ = child.wait();
        let _ = reader_thread.join();
        result.map(|_| ())
    }

    #[cfg(test)]
    mod tests {
        use super::*;

        #[test]
        fn queue_frame_is_bounded_and_distinguishes_saturated_history() {
            let mut status = SyntheticQueueStatus {
                event_count: 2048,
                payload_bytes: 16 * 1024 * 1024,
                oldest_pending_at: None,
                recorded_quota_rejections: 256,
                gap_details_saturated: true,
                first_recorded_gap_at: None,
                last_recorded_gap_at: None,
            };
            let frame = queue_frame(&status);
            assert_eq!(frame, "QUEUE_V1 2048 16777216 S\n");
            assert!(frame.len() <= 32);
            status.gap_details_saturated = false;
            status.recorded_quota_rejections = 1;
            assert_eq!(queue_frame(&status), "QUEUE_V1 2048 16777216 R\n");
            status.recorded_quota_rejections = 0;
            assert_eq!(queue_frame(&status), "QUEUE_V1 2048 16777216 N\n");
        }

        #[test]
        fn desktop_frames_allow_only_exact_start_and_stop() {
            assert!(exact_frame(&mut &START[..], START));
            assert!(exact_frame(&mut &STOP[..], STOP));
            assert!(!exact_frame(&mut &STOP[..], START));
            assert!(!exact_frame(&mut &b""[..], START));
            assert!(!exact_frame(
                &mut &b"LANVERIQ_HEARTBEAT_START_V2\n"[..],
                START
            ));
        }

        #[test]
        fn strict_profile_refuses_unknown_fields_missing_digest_and_relative_path() {
            let source = format!(
                "schema_version=2\ndevice_id=\"{}\"\npolicy_version=1\nstate_file=\"/tmp/state\"\nca_pem=\"/tmp/ca\"\nidentity_pem=\"/tmp/key\"\napproved_ca_sha256=\"{}\"\n",
                Uuid::now_v7(),
                "a".repeat(64)
            );
            assert!(parse(source.as_bytes()).is_some());
            assert!(
                parse(
                    source
                        .replace("schema_version=2", "schema_version=1")
                        .as_bytes()
                )
                .is_none()
            );
            assert!(parse(format!("{source}auto_reconnect=true\n").as_bytes()).is_none());
            assert!(parse(source.replace("/tmp/state", "relative").as_bytes()).is_none());
            assert!(parse(source.replace(&"a".repeat(64), "invalid").as_bytes()).is_none());
        }
    }
}

#[cfg(target_os = "linux")]
pub use local_heartbeat::{
    desktop as run_local_heartbeat_desktop, run as run_local_heartbeat_session,
    run_with_metrics as run_local_heartbeat_session_with_metrics,
};
