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
    use crate::store::OutboxStore;
    use crate::transport::run_local_development_heartbeat_session;
    use serde::Deserialize;
    use std::fs::{File, Metadata, symlink_metadata};
    use std::io::{IsTerminal, Read};
    use std::os::unix::fs::MetadataExt;
    use std::path::{Path, PathBuf};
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

    pub async fn run(profile_path: &Path, approved: bool) -> Result<(), &'static str> {
        let uid = std::fs::metadata("/proc/self")
            .map_err(|_| "OWNER_REQUIRED")?
            .uid();
        if uid == 0 || !approved || !std::io::stdin().is_terminal() {
            return Err("EXPLICIT_OWNER_TERMINAL_REQUIRED");
        }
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
        let mut terminate =
            tokio::signal::unix::signal(tokio::signal::unix::SignalKind::terminate())
                .map_err(|_| "STOP_SIGNAL_UNAVAILABLE")?;
        let store = OutboxStore::open_existing_heartbeat_store(&profile.state_file)
            .await
            .map_err(|_| "STATE_UNAVAILABLE")?;
        if store
            .prepare_local_development_schema(profile.device_id, profile.policy_version)
            .await
            .is_err()
        {
            store.close().await;
            return Err("STATE_SCHEMA_OR_OWNER_REJECTED");
        }
        println!("SESSION: foreground only; Ctrl+C stops after the current attempt");
        let result = run_local_development_heartbeat_session(
            &store,
            Some(&profile.approved_ca_sha256),
            &ca,
            &identity,
            profile.device_id,
            profile.policy_version,
            async {
                tokio::select! {
                    _ = tokio::signal::ctrl_c() => {},
                    _ = terminate.recv() => {},
                }
            },
        )
        .await;
        store.close().await;
        let report = result.map_err(|_| "SESSION_REFUSED_OR_UNCERTAIN")?;
        println!("ACKNOWLEDGED_COUNT={}", report.accepted);
        match report.end {
            HeartbeatSessionEnd::Stopped => println!("SESSION_END=STOPPED"),
            HeartbeatSessionEnd::LimitReached => println!("SESSION_END=LIMIT_REACHED"),
            _ => return Err("SESSION_REFUSED_OR_UNCERTAIN"),
        }
        Ok(())
    }

    #[cfg(test)]
    mod tests {
        use super::*;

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
pub use local_heartbeat::run as run_local_heartbeat_session;
