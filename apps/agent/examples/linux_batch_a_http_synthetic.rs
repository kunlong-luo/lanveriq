//! CI-only real Reqwest/Rustls POST probe against a disposable Caddy/Tomcat/PG18 stack.
//! This is never linked into or invoked from the installed Agent runtime.
//! The test runner must provide a loopback-only DNS entry and throwaway PKI.
#[cfg(target_os = "linux")]
#[tokio::main]
async fn main() -> Result<(), Box<dyn std::error::Error>> {
    use lanveriq_agent::first_pin_review::{
        FirstPinReviewObservation, OfflineFirstPinReview, inspect_offline_review_against_local_key,
    };
    use lanveriq_agent::heartbeat_credential_pin::{
        HeartbeatCredentialPin, HeartbeatEpochPreflightObservation,
        inspect_explicit_heartbeat_epoch_preflight,
    };
    use lanveriq_agent::heartbeat_runtime::{
        HeartbeatAttemptOutcome, HeartbeatSessionEnd, run_explicit_heartbeat_once,
    };
    use lanveriq_agent::heartbeat_schedule::HeartbeatHalt;
    use lanveriq_agent::inventory::{
        Address, Cpu, Hardware, Memory, NetworkInterface, OperatingSystem, RawInventory, Volume,
    };
    use lanveriq_agent::inventory_platform::collect_minimal_linux_inventory;
    use lanveriq_agent::store::{
        InventoryStage, OperationalGap, OutboxStore, StoreError, SyntheticEvent,
    };
    use lanveriq_agent::transport::{
        ActivationRequest, AgentTlsTransport, CredentialEpochDisposition, DeliveryDisposition,
        Heartbeat, HeartbeatLookupDisposition, HostMetricSample, LocalConnectionOutcome,
        LocalHeartbeatApproval, TransportError, probe_local_connection,
        run_local_development_heartbeat_session,
        run_local_development_heartbeat_session_with_metrics, run_local_reviewed_heartbeat_session,
        send_local_operational_batch,
    };
    use ring::rand::SystemRandom;
    use ring::signature::{Ed25519KeyPair, KeyPair};
    use rustls_pki_types::{CertificateDer, pem::PemObject};
    use sha2::Digest;
    use std::{
        cell::Cell,
        env, fs,
        path::PathBuf,
        time::{SystemTime, UNIX_EPOCH},
    };
    use uuid::Uuid;

    if env::var("GITHUB_ACTIONS").as_deref() != Ok("true")
        || env::var("RUNNER_OS").as_deref() != Ok("Linux")
        || env::var("LANVERIQ_SYNTHETIC_AGENT_HTTP_ONLY").as_deref() != Ok("yes")
    {
        return Err(
            "only explicit disposable Linux GitHub Actions can issue synthetic POSTs".into(),
        );
    }
    let pf03_assets = match env::var("LANVERIQ_SYNTHETIC_PF03_ASSET_FIELDS").as_deref() {
        Ok("1") => {
            if env::var("RUNNER_ENVIRONMENT").as_deref() != Ok("github-hosted")
                || env::var("LANVERIQ_SYNTHETIC_LINUX_READONLY_SAMPLE").as_deref() != Ok("1")
                || env::var("LANVERIQ_SYNTHETIC_INVENTORY_CHAIN").as_deref() != Ok("1")
                || env::var("LANVERIQ_SYNTHETIC_CHAIN_UI").as_deref() != Ok("1")
            {
                return Err("PF-03 fixed assets require hosted full-chain mode".into());
            }
            true
        }
        Ok("0") | Err(env::VarError::NotPresent) => false,
        _ => return Err("invalid PF-03 fixture mode".into()),
    };
    let args: Vec<String> = env::args().collect();
    if args
        .get(1)
        .is_some_and(|value| matches!(value.as_str(), "eq02-heartbeat" | "eq02-queue"))
    {
        return eq02_heartbeat_worker(&args).await;
    }
    if args.len() != 3
        || !matches!(
            args[1].as_str(),
            "accepted"
                | "revoked"
                | "expired"
                | "offline"
                | "recovered"
                | "probe-timeout"
                | "pf04-pressure"
                | "pf08-events-stage"
                | "pf08-events-offline"
                | "pf08-events-accepted"
                | "pf08-events-revoked"
                | "eq01-events-fill"
                | "eq01-events-offline"
                | "eq01-events-first"
                | "eq01-events-drain"
        )
    {
        return Err("expected one test phase and one disposable device UUID".into());
    }
    let device = Uuid::parse_str(&args[2])?;
    if device.to_string() != "00000000-0000-7000-8000-000000000001" {
        return Err("only the fixed disposable fixture ID is permitted".into());
    }
    let pki = PathBuf::from(env::var("LANVERIQ_SYNTHETIC_AGENT_HTTP_PKI")?);
    if !pki.is_absolute()
        || pki.file_name().and_then(|s| s.to_str()) != Some("pki")
        || !pki.starts_with("/tmp")
    {
        return Err("synthetic PKI must be inside a private temporary directory".into());
    }
    let ca = fs::read(env::var("LANVERIQ_SYNTHETIC_AGENT_HTTP_CA")?)?;
    let mut identity = fs::read(pki.join("agent.crt"))?;
    identity.extend_from_slice(b"\n");
    identity.extend_from_slice(&fs::read(pki.join("agent.key"))?);
    let client = AgentTlsTransport::new("https://agent.lanveriq.internal", &ca, &identity)?;
    let ca_der = CertificateDer::pem_slice_iter(&ca)
        .next()
        .ok_or("missing disposable CA")??;
    let ca_pin = format!("{:x}", sha2::Sha256::digest(ca_der.as_ref()));
    if args[1] == "probe-timeout" {
        let started = std::time::Instant::now();
        assert_eq!(
            probe_local_connection(
                "https://agent.lanveriq.internal",
                &ca,
                &ca_pin,
                &identity,
                device,
            )
            .await,
            LocalConnectionOutcome::Timeout
        );
        assert!(started.elapsed() < std::time::Duration::from_secs(14));
        println!("PASS: local MVP probe rejects stalled TLS within its deadline");
        return Ok(());
    }
    if args[1].starts_with("pf08-events-") || args[1].starts_with("eq01-events-") {
        if !pf03_assets
            || env::var("RUNNER_ENVIRONMENT").as_deref() != Ok("github-hosted")
            || env::var("LANVERIQ_SYNTHETIC_PF02_RUNTIME").as_deref() != Ok("1")
            || env::var("LANVERIQ_SYNTHETIC_PF08_EVENTS").as_deref() != Ok("1")
        {
            return Err("PF-08 event proof requires the explicit hosted full-chain fixture".into());
        }
        if args[1].starts_with("eq01-events-")
            && (env::var("LANVERIQ_SYNTHETIC_EQ01_QUEUE").as_deref() != Ok("1")
                || env::var("GITHUB_REF").as_deref() != Ok("refs/heads/main"))
        {
            return Err("EQ-01 queue requires explicit hosted main mode".into());
        }
        use std::os::unix::fs::PermissionsExt;
        let root = pki.parent().ok_or("missing disposable fixture parent")?;
        let file = root.join("pf08-events.sqlite");
        let replay = root.join("pf08-events-replay.sqlite");
        let conflict = root.join("pf08-events-conflict.sqlite");
        let revoked = root.join("pf08-events-revoked.sqlite");
        let epoch_file = root.join("pf08-events-epoch");
        let copy_closed = |source: &std::path::Path,
                           target: &std::path::Path|
         -> Result<(), Box<dyn std::error::Error>> {
            for suffix in ["-wal", "-shm", "-journal"] {
                let mut path = source.as_os_str().to_os_string();
                path.push(suffix);
                if fs::symlink_metadata(path).is_ok() {
                    return Err("PF-08 fixture source is not closed".into());
                }
            }
            if !fs::symlink_metadata(source)?.is_file() || fs::symlink_metadata(target).is_ok() {
                return Err("PF-08 fixture copy path refused".into());
            }
            fs::copy(source, target)?;
            fs::set_permissions(target, fs::Permissions::from_mode(0o600))?;
            Ok(())
        };
        if args[1] == "pf08-events-stage" {
            let epoch = match client.observe_current_credential_epoch(device).await? {
                CredentialEpochDisposition::ObservedOnly(epoch) => epoch,
                _ => return Err("PF-08 current credential epoch unavailable".into()),
            };
            if fs::symlink_metadata(&epoch_file).is_ok() {
                return Err("PF-08 epoch fixture already exists".into());
            }
            fs::write(&epoch_file, epoch.credential_epoch_id.to_string())?;
            let pin = HeartbeatCredentialPin::new(
                device,
                epoch.credential_epoch_id,
                &epoch.cert_sha256_fingerprint,
            )?;
            for target in [&file, &conflict] {
                copy_closed(&root.join("pf02-heartbeat.sqlite"), target)?;
                let store = OutboxStore::open_existing_heartbeat_store(target).await?;
                store
                    .enable_local_operational_events(&pin, &ca_pin, true)
                    .await?;
                let gap = OperationalGap {
                    event_id: Uuid::now_v7(),
                    occurred_at_utc: "2026-10-31T00:00:02Z".into(),
                    policy_version: 2,
                    range_start: "2026-10-31T00:00:00Z".into(),
                    range_end: "2026-10-31T00:00:01Z".into(),
                };
                assert_eq!(store.append_operational_gap(&pin, &ca_pin, &gap).await?, 1);
                assert_eq!(store.synthetic_queue_status().await?.event_count, 1);
                store.close().await;
            }
            println!("PASS: PF-08 staged fixed invented gaps in two closed bound SQLite copies.");
            return Ok(());
        }
        let leaf = CertificateDer::pem_slice_iter(&identity)
            .next()
            .ok_or("missing disposable leaf")??;
        let pin = HeartbeatCredentialPin::new(
            device,
            Uuid::parse_str(&fs::read_to_string(&epoch_file)?)?,
            &format!("{:x}", sha2::Sha256::digest(leaf.as_ref())),
        )?;
        match args[1].as_str() {
            "eq01-events-fill" => {
                let store = OutboxStore::open_existing_heartbeat_store(&file).await?;
                assert_eq!(store.next_sequence().await?, 2);
                assert_eq!(store.synthetic_queue_status().await?.event_count, 0);
                let mut gap = OperationalGap {
                    event_id: Uuid::now_v7(),
                    occurred_at_utc: "2026-10-31T00:00:02Z".into(),
                    policy_version: 2,
                    range_start: "2026-10-31T00:00:00Z".into(),
                    range_end: "2026-10-31T00:00:01Z".into(),
                };
                for sequence in 2..=2049 {
                    gap.event_id = Uuid::now_v7();
                    assert_eq!(
                        store.append_operational_gap(&pin, &ca_pin, &gap).await?,
                        sequence
                    );
                }
                let full = store.synthetic_queue_status().await?;
                assert_eq!(full.event_count, 2048);
                assert!(!full.can_admit(1));
                gap.event_id = Uuid::now_v7();
                assert!(matches!(
                    store.append_operational_gap(&pin, &ca_pin, &gap).await,
                    Err(StoreError::QueueFull)
                ));
                assert_eq!(store.next_sequence().await?, 2050);
                assert_eq!(store.synthetic_queue_status().await?, full);
                store.close().await;
                println!("EQ01_QUEUE full=2048 rejected=1 next_sequence=2050 PASS");
            }
            "eq01-events-offline" => {
                let store = OutboxStore::open_existing_heartbeat_store(&file).await?;
                let full = store.synthetic_queue_status().await?;
                assert_eq!(full.event_count, 2048);
                assert!(matches!(
                    send_local_operational_batch(&store, &pin, &ca, &identity, true).await,
                    Err(TransportError::Network(_))
                ));
                assert_eq!(store.synthetic_queue_status().await?, full);
                assert_eq!(store.next_sequence().await?, 2050);
                store.close().await;
                println!("EQ01_QUEUE offline_retained=2048 PASS");
            }
            "eq01-events-first" => {
                let store = OutboxStore::open_existing_heartbeat_store(&file).await?;
                assert_eq!(store.synthetic_queue_status().await?.event_count, 2048);
                assert_eq!(
                    send_local_operational_batch(&store, &pin, &ca, &identity, true).await?,
                    Some(DeliveryDisposition::Accepted)
                );
                assert_eq!(store.synthetic_queue_status().await?.event_count, 1948);
                assert_eq!(store.next_sequence().await?, 2050);
                let gap = OperationalGap {
                    event_id: Uuid::now_v7(),
                    occurred_at_utc: "2026-10-31T00:00:02Z".into(),
                    policy_version: 2,
                    range_start: "2026-10-31T00:00:00Z".into(),
                    range_end: "2026-10-31T00:00:01Z".into(),
                };
                assert_eq!(
                    store.append_operational_gap(&pin, &ca_pin, &gap).await?,
                    2050
                );
                assert_eq!(store.next_sequence().await?, 2051);
                assert_eq!(store.synthetic_queue_status().await?.event_count, 1949);
                let mut ids = fs::OpenOptions::new()
                    .append(true)
                    .open(root.join("eq01-event-ids"))?;
                std::io::Write::write_all(&mut ids, format!("2050:{}\n", gap.event_id).as_bytes())?;
                store.close().await;
                println!("EQ01_QUEUE exact_ack=100 readmitted=1 retained=1949 PASS");
            }
            "eq01-events-drain" => {
                let store = OutboxStore::open_existing_heartbeat_store(&file).await?;
                assert_eq!(store.synthetic_queue_status().await?.event_count, 1949);
                let mut remaining = 1949;
                for batch in 1..=20 {
                    assert_eq!(
                        send_local_operational_batch(&store, &pin, &ca, &identity, true).await?,
                        Some(DeliveryDisposition::Accepted)
                    );
                    remaining -= remaining.min(100);
                    assert_eq!(store.synthetic_queue_status().await?.event_count, remaining);
                    assert_eq!(store.next_sequence().await?, 2051);
                    println!("EQ01_QUEUE drain_batch={batch} remaining={remaining}");
                }
                assert_eq!(remaining, 0);
                assert_eq!(
                    send_local_operational_batch(&store, &pin, &ca, &identity, true).await?,
                    None
                );
                store.close().await;
                let reopened = OutboxStore::open_existing_heartbeat_store(&file).await?;
                assert_eq!(reopened.synthetic_queue_status().await?.event_count, 0);
                assert_eq!(reopened.next_sequence().await?, 2051);
                reopened.close().await;
                println!("EQ01_QUEUE drained=1949 reopened_empty=PASS");
            }
            "pf08-events-offline" => {
                let store = OutboxStore::open_existing_heartbeat_store(&file).await?;
                assert!(matches!(
                    send_local_operational_batch(&store, &pin, &ca, &identity, true).await,
                    Err(TransportError::Network(_))
                ));
                assert_eq!(store.synthetic_queue_status().await?.event_count, 1);
                store.close().await;
                // Copy the exact already-prepared batch, not a regenerated UUID.
                copy_closed(&file, &replay)?;
                copy_closed(&file, &revoked)?;
                println!("PASS: PF-08 real outage retained exact prepared batch across reopen.");
            }
            "pf08-events-accepted" => {
                for (target, expected, retained) in [
                    (&file, DeliveryDisposition::Accepted, 0),
                    (&replay, DeliveryDisposition::Accepted, 0),
                    (&conflict, DeliveryDisposition::Quarantine, 1),
                ] {
                    let store = OutboxStore::open_existing_heartbeat_store(target).await?;
                    assert_eq!(
                        send_local_operational_batch(&store, &pin, &ca, &identity, true).await?,
                        Some(expected)
                    );
                    store.close().await;
                    let reopened = OutboxStore::open_existing_heartbeat_store(target).await?;
                    assert_eq!(
                        reopened.synthetic_queue_status().await?.event_count,
                        retained
                    );
                    if retained == 0 {
                        assert_eq!(
                            send_local_operational_batch(&reopened, &pin, &ca, &identity, true)
                                .await?,
                            None
                        );
                    } else {
                        assert!(
                            send_local_operational_batch(&reopened, &pin, &ca, &identity, true)
                                .await
                                .is_err()
                        );
                    }
                    reopened.close().await;
                }
                println!("PASS: PF-08 real batch ACK, identical replay and conflict halt.");
            }
            "pf08-events-revoked" => {
                let store = OutboxStore::open_existing_heartbeat_store(&revoked).await?;
                assert_eq!(
                    send_local_operational_batch(&store, &pin, &ca, &identity, true).await?,
                    Some(DeliveryDisposition::PauseIdentity)
                );
                store.close().await;
                let reopened = OutboxStore::open_existing_heartbeat_store(&revoked).await?;
                assert_eq!(reopened.synthetic_queue_status().await?.event_count, 1);
                assert!(
                    send_local_operational_batch(&reopened, &pin, &ca, &identity, true)
                        .await
                        .is_err()
                );
                reopened.close().await;
                println!("PASS: PF-08 revoked epoch retained pending batch and durable halt.");
            }
            _ => return Err("unknown PF-08 fixture phase".into()),
        }
        return Ok(());
    }
    if args[1] == "pf04-pressure" {
        if env::var("RUNNER_ENVIRONMENT").as_deref() != Ok("github-hosted")
            || env::var("LANVERIQ_SYNTHETIC_PF02_RUNTIME").as_deref() != Ok("1")
            || !pf03_assets
        {
            return Err("PF-04 pressure requires hosted full-chain fixture".into());
        }
        use std::os::unix::fs::PermissionsExt;
        let root = pki.parent().ok_or("missing disposable fixture parent")?;
        let source = root.join("pf02-heartbeat.sqlite");
        let target = root.join("pf04-pressure.sqlite");
        let wire = root.join("pf04-pressure.json");
        for suffix in ["-wal", "-shm", "-journal"] {
            if root.join(format!("pf02-heartbeat.sqlite{suffix}")).exists() {
                return Err("PF-04 source must be closed".into());
            }
        }
        if fs::symlink_metadata(&target).is_ok()
            || fs::symlink_metadata(&wire).is_ok()
            || !fs::symlink_metadata(&source)?.is_file()
        {
            return Err("PF-04 pressure fixture already exists or source missing".into());
        }
        fs::copy(&source, &target)?;
        fs::set_permissions(&target, fs::Permissions::from_mode(0o600))?;
        let store = OutboxStore::open_existing_heartbeat_store(&target).await?;
        store.local_idle_heartbeat(device, 2).await?;
        let mut event = SyntheticEvent {
            event_id: Uuid::now_v7(),
            occurred_at_utc: "2026-11-12T09:02:00Z".into(),
            policy_version: 2,
            payload: serde_json::json!({"synthetic":true}),
            cursor: vec![1],
        };
        for _ in 0..2048 {
            event.event_id = Uuid::now_v7();
            store.append_synthetic(&event).await?;
        }
        event.event_id = Uuid::now_v7();
        assert!(matches!(
            store.append_synthetic(&event).await,
            Err(StoreError::QueueFull)
        ));
        let pressure = store.synthetic_queue_status().await?;
        assert_eq!(pressure.event_count, 2048);
        assert_eq!(pressure.recorded_quota_rejections, 1);
        assert!(store.local_idle_heartbeat(device, 2).await.is_err());
        let mut heartbeat = Heartbeat::synthetic(device, "2026-11-12T09:03:00Z".into());
        heartbeat.policy_version = 2;
        pressure.apply_to_synthetic_heartbeat(&mut heartbeat);
        assert_disposition(
            "pf04-pressure",
            client.send_heartbeat(&heartbeat).await?,
            DeliveryDisposition::Accepted,
        )?;
        fs::write(&wire, serde_json::to_vec(&heartbeat)?)?;
        store.close().await;
        let reopened = OutboxStore::open_existing_heartbeat_store(&target).await?;
        assert_eq!(reopened.synthetic_queue_status().await?, pressure);
        reopened.close().await;
        println!(
            "PASS: PF-04 exact pressure receipt from the same closed owner-bound GPUI fixture."
        );
        return Ok(());
    }
    if args[1] == "accepted" {
        let activation = ActivationRequest::synthetic(device);
        assert_disposition(
            "activation",
            client.send_activation(&activation).await?,
            DeliveryDisposition::Accepted,
        )?;
        let probe_origin = "https://agent.lanveriq.internal";
        assert_eq!(
            probe_local_connection(probe_origin, &ca, &ca_pin, &identity, device).await,
            LocalConnectionOutcome::Observed
        );
        assert_eq!(
            probe_local_connection(probe_origin, &ca, &"0".repeat(64), &identity, device).await,
            LocalConnectionOutcome::Rejected
        );
        assert_eq!(
            probe_local_connection(
                "http://agent.lanveriq.internal",
                &ca,
                &ca_pin,
                &identity,
                device,
            )
            .await,
            LocalConnectionOutcome::Rejected
        );
        let wrong_device = Uuid::parse_str("00000000-0000-7000-8000-000000000002")?;
        assert_eq!(
            probe_local_connection(probe_origin, &ca, &ca_pin, &identity, wrong_device).await,
            LocalConnectionOutcome::Rejected
        );
        let wrong_ca = fs::read(pki.join("untrusted-ca.crt"))?;
        let wrong_der = CertificateDer::pem_slice_iter(&wrong_ca)
            .next()
            .ok_or("missing disposable wrong CA")??;
        let wrong_pin = format!("{:x}", sha2::Sha256::digest(wrong_der.as_ref()));
        assert_eq!(
            probe_local_connection(probe_origin, &wrong_ca, &wrong_pin, &identity, device).await,
            LocalConnectionOutcome::Unreachable
        );
        println!(
            "PASS: local MVP probe observed exact epoch; wrong pin, HTTP, device and CA denied"
        );
        // A3: only this throwaway, explicitly approved CI example is wired
        // to the SQLite attempt coordinator. The installed Agent still has
        // no sender task, timer, credentials or networking enabled.
        let state_file = pki
            .parent()
            .ok_or("synthetic PKI parent missing")?
            .join("synthetic-heartbeat.sqlite");
        let first_request_id = Cell::new(Uuid::nil());
        let store = OutboxStore::open(&state_file).await?;
        // A9: the disposable reviewer identity is pinned *offline* before
        // heartbeat history exists. The reviewer private key stays in CI
        // memory only; installed Agent has no production trust anchor.
        let reviewer_pkcs8 = Ed25519KeyPair::generate_pkcs8(&SystemRandom::new())
            .map_err(|_| "cannot generate synthetic reviewer key")?;
        let reviewer = Ed25519KeyPair::from_pkcs8(reviewer_pkcs8.as_ref())
            .map_err(|_| "cannot decode synthetic reviewer key")?;
        store
            .initialize_offline_reviewer_public_key(device, reviewer.public_key().as_ref())
            .await?;
        let first_outcome = run_explicit_heartbeat_once(&store, device, true, 1_000, 30, |id| {
            first_request_id.set(id);
            let mut heartbeat = Heartbeat::synthetic(device, "2026-11-12T09:00:00Z".into());
            heartbeat.request_id = id;
            let sender = &client;
            async move { sender.send_heartbeat(&heartbeat).await }
        })
        .await?;
        if first_outcome != HeartbeatAttemptOutcome::Accepted {
            return Err("synthetic first heartbeat did not earn a strict ACK".into());
        }
        store.close().await;

        // Reopen the same SQLite file. The second POST will commit in PG18,
        // but an injected local ACK-loss window must retain its pending UUID.
        let store = OutboxStore::open(&state_file).await?;
        let second_request_id = Cell::new(Uuid::nil());
        let second_outcome = run_explicit_heartbeat_once(&store, device, true, 1_030, 30, |id| {
            second_request_id.set(id);
            let mut heartbeat = Heartbeat::synthetic(device, "2026-11-12T09:01:00Z".into());
            heartbeat.request_id = id;
            heartbeat.status = "degraded";
            heartbeat.policy_version = 2;
            heartbeat.integrity_degraded = true;
            let sender = &client;
            async move {
                let disposition = sender.send_heartbeat(&heartbeat).await?;
                if disposition != DeliveryDisposition::Accepted {
                    return Ok(disposition);
                }
                // The server has returned its strict ACK, but the caller
                // deliberately loses it before updating the local checkpoint.
                Err(TransportError::InvalidAcknowledgement)
            }
        })
        .await;
        if !matches!(
            second_outcome,
            Err(
                lanveriq_agent::heartbeat_runtime::HeartbeatDriverError::Transport(
                    TransportError::InvalidAcknowledgement
                )
            )
        ) {
            return Err("synthetic ACK-loss injection was not quarantined".into());
        }
        store.close().await;

        let store = OutboxStore::open(&state_file).await?;
        let state = store.load_heartbeat_schedule_recovery(device).await?;
        if state.generation != 4
            || state.checkpoint.as_ref().is_none_or(|checkpoint| {
                checkpoint.pending_request_id != Some(second_request_id.get())
                    || checkpoint.last_acknowledged_at != Some(1_000)
                    || checkpoint.halted != Some(HeartbeatHalt::Quarantine)
            })
        {
            return Err("synthetic ACK-loss checkpoint did not survive restart".into());
        }

        // The server must prove *durable ledger membership*, with the same
        // current registered leaf via both Caddy/Tomcat TLS1.3 hops. An
        // unknown UUID is unresolved, NOT negative proof for retransmission.
        assert_eq!(
            client
                .lookup_heartbeat_request(device, first_request_id.get())
                .await?,
            HeartbeatLookupDisposition::Committed
        );
        assert_eq!(
            client
                .lookup_heartbeat_request(device, second_request_id.get())
                .await?,
            HeartbeatLookupDisposition::Committed
        );
        // A7: real TLS1.3 current-certificate epoch preflight. The
        // certificate fingerprint comes only from the loaded local DER,
        // never an arbitrary caller-provided expected fingerprint. Because
        // ACK-loss produced a durable checkpoint, this MUST remain unbound
        // and cannot install a retroactively attributed SQLite pin.
        let preflight = inspect_explicit_heartbeat_epoch_preflight(&store, device, true, |id| {
            client.observe_current_credential_epoch(id)
        })
        .await?;
        if preflight != HeartbeatEpochPreflightObservation::UnboundNeedsReview {
            return Err("synthetic epoch preflight unexpectedly granted local identity".into());
        }
        if store.load_heartbeat_credential_pin(device).await?.is_some() {
            return Err("synthetic epoch preflight silently installed a local pin".into());
        }
        let after_preflight = store.load_heartbeat_schedule_recovery(device).await?;
        if after_preflight.generation != state.generation
            || after_preflight.checkpoint != state.checkpoint
        {
            return Err("synthetic preflight modified durable pending/quarantine".into());
        }
        let wrong_epoch_device = Uuid::parse_str("00000000-0000-7000-8000-000000000002")?;
        if client
            .observe_current_credential_epoch(wrong_epoch_device)
            .await?
            != CredentialEpochDisposition::PauseIdentity
        {
            return Err("synthetic cross-device epoch read was not denied".into());
        }
        println!(
            "PASS: real Rust TLS1.3 SQLite epoch preflight is unbound-needs-review, no pin/ACK release and durable quarantine unchanged."
        );
        // A8: a fresh, entirely synthetic reviewer key exists only in
        // this disposable CI process. Its signature is NOT a real admin
        // authorization or a deployable trust root. The binding includes
        // a CURRENT TLS DER-bound observation from the actual mTLS client.
        let verified_epoch = match client.observe_current_credential_epoch(device).await? {
            CredentialEpochDisposition::ObservedOnly(epoch) => epoch,
            _ => return Err("synthetic current TLS epoch unavailable for signature test".into()),
        };
        let now = SystemTime::now().duration_since(UNIX_EPOCH)?.as_secs();
        let mut signed_review = OfflineFirstPinReview {
            schema_version: 1,
            device_id: verified_epoch.device_id,
            credential_epoch_id: verified_epoch.credential_epoch_id,
            cert_sha256_fingerprint: verified_epoch.cert_sha256_fingerprint.clone(),
            review_id: Uuid::now_v7(),
            not_before_unix: now - 30,
            expires_at_unix: now + 300,
            signature_hex: String::new(),
        };
        signed_review.signature_hex =
            hex::encode(reviewer.sign(&signed_review.signing_payload()?).as_ref());
        if inspect_offline_review_against_local_key(&store, &signed_review, &verified_epoch, now)
            .await?
            != FirstPinReviewObservation::SignatureValidForSuppliedKeyOnly
        {
            return Err("synthetic detached review signature did not verify".into());
        }
        let mut forged_review = signed_review.clone();
        forged_review.review_id = Uuid::now_v7();
        if inspect_offline_review_against_local_key(&store, &forged_review, &verified_epoch, now)
            .await
            .is_ok()
        {
            return Err("synthetic tampered review signature was accepted".into());
        }
        // A10: review must NOT be consumed to rewrite the identity of a
        // previously transmitted/ambiguous request.
        if store
            .install_first_pin_with_offline_review(&signed_review, &verified_epoch, now)
            .await
            .is_ok()
        {
            return Err("historical ACK-loss review unexpectedly installed pin".into());
        }
        if store.load_heartbeat_credential_pin(device).await?.is_some()
            || store
                .load_heartbeat_schedule_recovery(device)
                .await?
                .generation
                != state.generation
        {
            return Err("synthetic review signature implicitly modified SQLite".into());
        }
        // On a DIFFERENT freshly opened disposable SQLite file, prove
        // exact same TLS-bound identity can be pinned only once, while
        // audit usage and pin remain together across a process restart.
        let reviewed_file = pki
            .parent()
            .ok_or("synthetic PKI parent missing")?
            .join("synthetic-first-pin-reviewed.sqlite");
        let clean = OutboxStore::open(&reviewed_file).await?;
        clean
            .initialize_offline_reviewer_public_key(device, reviewer.public_key().as_ref())
            .await?;
        clean
            .install_first_pin_with_offline_review(&signed_review, &verified_epoch, now)
            .await?;
        if clean
            .install_first_pin_with_offline_review(&signed_review, &verified_epoch, now)
            .await
            .is_ok()
        {
            return Err("synthetic review replay was consumed twice".into());
        }
        clean.close().await;
        let clean = OutboxStore::open(&reviewed_file).await?;
        let pinned = clean
            .load_heartbeat_credential_pin(device)
            .await?
            .ok_or("synthetic reviewed identity missing after restart")?;
        if pinned.credential_epoch_id != verified_epoch.credential_epoch_id
            || pinned.cert_sha256_fingerprint != verified_epoch.cert_sha256_fingerprint
        {
            return Err("synthetic reviewed identity changed across restart".into());
        }
        println!(
            "PASS: real TLS-bound epoch, immutable local reviewer key, atomic SQLite first pin + unique review-ID consumption, replay denied, old ACK quarantine held."
        );
        // MVP-15 candidate: this is still the disposable synthetic review,
        // never real owner authorization. Test the concrete loopback path
        // with no callback-injected TLS evidence or success response.
        let reviewer_digest = format!("{:x}", sha2::Sha256::digest(reviewer.public_key().as_ref()));
        // PF-04: derive queue pressure from actual disposable SQLite rows,
        // not manually injected healthy/degraded values. No collector,
        // background uploader or automatic recovery is started.
        let mut event = SyntheticEvent {
            event_id: Uuid::now_v7(),
            occurred_at_utc: "2026-11-12T09:02:00Z".into(),
            policy_version: 2,
            payload: serde_json::json!({"synthetic":true}),
            cursor: vec![1],
        };
        for target in [0, 100, 1000, 2048] {
            let count = clean.synthetic_queue_status().await?.event_count;
            for _ in count..target {
                event.event_id = Uuid::now_v7();
                clean.append_synthetic(&event).await?;
            }
            // Warm, sequential SQLite read baseline. No release-mode or
            // CPU/RSS claim: this is the existing debug L2 fixture.
            for round in 1..=3 {
                for _ in 0..5 {
                    assert_eq!(clean.synthetic_queue_status().await?.event_count, target);
                }
                let mut micros = Vec::with_capacity(60);
                for _ in 0..60 {
                    let start = std::time::Instant::now();
                    let snapshot = clean.synthetic_queue_status().await?;
                    micros.push(start.elapsed().as_micros());
                    assert_eq!(snapshot.event_count, target);
                }
                micros.sort_unstable();
                println!(
                    "PF04_QUEUE_READ_BASELINE debug warm rows={} round={} n=60 p50_us={} p95_us={} p99_us={}",
                    target, round, micros[29], micros[56], micros[59]
                );
            }
        }
        event.event_id = Uuid::now_v7();
        assert!(matches!(
            clean.append_synthetic(&event).await,
            Err(StoreError::QueueFull)
        ));
        let pressure = clean.synthetic_queue_status().await?;
        assert_eq!(pressure.event_count, 2048);
        assert_eq!(pressure.recorded_quota_rejections, 1);
        assert!(!pressure.can_admit(1));
        let mut reviewed_heartbeat = Heartbeat::synthetic(device, "2026-11-12T09:02:00Z".into());
        reviewed_heartbeat.policy_version = 2;
        pressure.apply_to_synthetic_heartbeat(&mut reviewed_heartbeat);
        let (stop_tx, stop_rx) = tokio::sync::oneshot::channel();
        let mut stop_tx = Some(stop_tx);
        let mut fields = Some(reviewed_heartbeat);
        let reviewed = run_local_reviewed_heartbeat_session(
            &clean,
            Some(LocalHeartbeatApproval {
                approved_ca_sha256: &ca_pin,
                approved_reviewer_sha256: &reviewer_digest,
            }),
            &ca,
            &identity,
            device,
            || {
                // Request stop while an actual attempt is in flight. The
                // session must persist the exact ACK before it can return.
                stop_tx.take().unwrap().send(()).unwrap();
                std::future::ready(Ok(fields.take().unwrap()))
            },
            async { stop_rx.await.unwrap() },
        )
        .await?;
        assert_eq!(reviewed.accepted, 1);
        assert_eq!(reviewed.end, HeartbeatSessionEnd::Stopped);
        clean.close().await;
        let clean = OutboxStore::open(&reviewed_file).await?;
        let saved = clean.load_heartbeat_schedule_recovery(device).await?;
        assert_eq!(saved.generation, 2);
        let saved = saved
            .checkpoint
            .ok_or("reviewed heartbeat checkpoint missing")?;
        assert!(saved.pending_request_id.is_none());
        assert!(saved.last_acknowledged_at.is_some());
        assert!(saved.halted.is_none());
        assert_eq!(clean.synthetic_queue_status().await?, pressure);
        clean.close().await;
        println!(
            "PASS: PF-04 bounded SQLite pressure reported via exact heartbeat ACK; queue retained after restart."
        );
        println!("PASS: reviewed loopback Rust heartbeat exact ACK and durable SQLite restart.");
        println!("PASS: foreground session stop after exact ACK; no second attempt.");
        let missing = Uuid::now_v7();
        assert_eq!(
            client.lookup_heartbeat_request(device, missing).await?,
            HeartbeatLookupDisposition::Unresolved
        );
        let resend_count = Cell::new(0);
        let no_resend = run_explicit_heartbeat_once(&store, device, true, 100_000, 30, |_| {
            resend_count.set(resend_count.get() + 1);
            async { Ok(DeliveryDisposition::Accepted) }
        })
        .await?;
        if no_resend != HeartbeatAttemptOutcome::Halted(HeartbeatHalt::Quarantine)
            || resend_count.get() != 0
        {
            return Err("synthetic ledger read implicitly cleared quarantine".into());
        }
        let unchanged = store.load_heartbeat_schedule_recovery(device).await?;
        if unchanged.generation != state.generation || unchanged.checkpoint != state.checkpoint {
            return Err("synthetic ledger read mutated the local checkpoint".into());
        }
        store.close().await;

        // A real duplicate wire request is an intentional negative probe,
        // never an automatic retry by the now-settled coordinator.
        let mut first = Heartbeat::synthetic(device, "2026-11-12T09:00:00Z".into());
        first.request_id = first_request_id.get();
        // Persist the first outbound JSON for a separate real HTTP 409 probe.
        // This is an operational-only synthetic payload; no device collection.
        fs::write(
            env::var("LANVERIQ_SYNTHETIC_FIRST_HEARTBEAT_FILE")?,
            serde_json::to_vec(&first)?,
        )?;
        assert_disposition(
            "heartbeat-replay",
            client.send_heartbeat(&first).await?,
            DeliveryDisposition::Quarantine,
        )?;
        let wrong_device = Uuid::parse_str("00000000-0000-7000-8000-000000000002")?;
        assert_eq!(
            client
                .lookup_heartbeat_request(wrong_device, first_request_id.get())
                .await?,
            HeartbeatLookupDisposition::PauseIdentity
        );
        let mismatch = Heartbeat::synthetic(wrong_device, "2026-11-12T09:02:00Z".into());
        assert_disposition(
            "heartbeat-wrong-device",
            client.send_heartbeat(&mismatch).await?,
            DeliveryDisposition::PauseIdentity,
        )?;
        println!(
            "PASS: real Rust Reqwest TLS1.3 activation, SQLite restart/strict ACK, injected post-commit ACK loss with durable quarantine, committed/unknown read-only ledger lookup, replay and wrong-device denial."
        );

        // INV-FULL-CHAIN-L2. This exact fixture carries NO real OS sample,
        // NIC, MAC, IP, volume, hostname, user or employee activity.
        // Installed Agent and non-opted-in acceptance never send inventory.
        if env::var("LANVERIQ_SYNTHETIC_INVENTORY_CHAIN").as_deref() == Ok("1") {
            if env::var("LANVERIQ_SYNTHETIC_CHAIN_UI").as_deref() != Ok("1") {
                return Err("inventory synthetic POST requires full-chain UI opt-in".into());
            }
            let inventory_file = pki
                .parent()
                .ok_or("synthetic private inventory parent missing")?
                .join("synthetic-inventory-outbox.sqlite");
            // The new explicit gate inspects ONLY real, disposable Linux
            // OS/CPU/RAM through existing sysinfo + os_info dependencies.
            // The normal L2 mode retains the same hard-coded synthetic data.
            let real_sample =
                env::var("LANVERIQ_SYNTHETIC_LINUX_READONLY_SAMPLE").as_deref() == Ok("1");
            let raw = if real_sample {
                let observed = collect_minimal_linux_inventory();
                if observed
                    .hardware
                    .cpu
                    .as_ref()
                    .and_then(|v| v.model.as_ref())
                    .is_none()
                    || observed
                        .hardware
                        .memory
                        .as_ref()
                        .and_then(|v| v.total_bytes)
                        .is_none()
                    || observed.os.name.as_deref().is_none_or(str::is_empty)
                    || !observed.interfaces.is_empty()
                    || !observed.volumes.is_empty()
                    || observed
                        .capabilities
                        .get("network_interfaces")
                        .map(String::as_str)
                        != Some("not_collected")
                {
                    return Err("minimal Linux sample is incomplete or exceeds whitelist".into());
                }
                observed
            } else {
                RawInventory {
                    hardware: Hardware {
                        manufacturer: None,
                        model: None,
                        cpu: Some(Cpu {
                            model: Some("Synthetic Inventory CPU".into()),
                            arch: Some("x86_64".into()),
                            physical_cores: Some(4),
                            logical_cores: Some(8),
                        }),
                        memory: Some(Memory {
                            total_bytes: Some(8_000_000_000),
                        }),
                    },
                    os: OperatingSystem {
                        family: "linux".into(),
                        name: Some("Synthetic Inventory Linux".into()),
                        version: Some("24.04".into()),
                        build: None,
                        kernel_release: None,
                        arch: Some("x86_64".into()),
                    },
                    interfaces: Vec::new(),
                    volumes: Vec::new(),
                    capabilities: [("hardware_inventory".into(), "available".into())]
                        .into_iter()
                        .collect(),
                }
            };
            let inventory_store = OutboxStore::open(&inventory_file).await?;
            if !matches!(
                inventory_store
                    .stage_inventory_snapshot(device, "2026-11-24T09:00:00Z", raw.clone())
                    .await?,
                InventoryStage::Staged(_)
            ) {
                return Err("synthetic inventory outbox was not durably staged".into());
            }
            let staged = inventory_store
                .verified_pending_inventory(device)
                .await?
                .ok_or("inventory outbox did not hold the verified payload")?;
            if staged.revision != 1 {
                return Err("synthetic inventory first revision not monotonic".into());
            }
            // Keep only this fixed synthetic wire body for a second, direct
            // HTTP duplicate/revocation negative control in the SAME runner.
            let fixture_path = PathBuf::from(env::var("LANVERIQ_SYNTHETIC_INVENTORY_BODY_FILE")?);
            if !fixture_path.starts_with(pki.parent().ok_or("missing private fixture root")?)
                || fixture_path.file_name().and_then(|n| n.to_str())
                    != Some("synthetic-inventory-request.json")
            {
                return Err("inventory test body escaped disposable directory".into());
            }
            fs::write(fixture_path, staged.body_json.as_bytes())?;
            inventory_store.close().await;

            // Reopen the SQLite outbox BEFORE any HTTP POST. The actual
            // unmodified persisted JSON is passed through existing Reqwest,
            // and only exact Spring ACK can release this pending snapshot.
            let inventory_store = OutboxStore::open(&inventory_file).await?;
            if client.send_next_inventory(&inventory_store, device).await?
                != Some(DeliveryDisposition::Accepted)
            {
                return Err("synthetic inventory did not receive exact mTLS ACK".into());
            }
            if inventory_store
                .verified_pending_inventory(device)
                .await?
                .is_some()
                || inventory_store.latest_inventory_revision().await? != Some(1)
            {
                return Err("inventory ACK did not atomically clear exact pending snapshot".into());
            }
            inventory_store.close().await;
            let reopened = OutboxStore::open(&inventory_file).await?;
            if !matches!(
                reopened
                    .stage_inventory_snapshot(device, "2026-11-24T09:01:00Z", raw)
                    .await?,
                InventoryStage::Unchanged
            ) || client
                .send_next_inventory(&reopened, device)
                .await?
                .is_some()
            {
                return Err("identical inventory wrongly retransmitted after restart".into());
            }
            // Plan A runs against the same actual device-bound, ACKed inventory
            // SQLite store. The disposable runner is NOT owner approval.
            let no_approval = run_local_development_heartbeat_session(
                &reopened,
                None,
                b"invalid",
                b"invalid",
                device,
                2,
                std::future::pending(),
            )
            .await?;
            assert_eq!(no_approval.end, HeartbeatSessionEnd::Disabled);
            let metric_mode = env::var("LANVERIQ_SYNTHETIC_PF08_METRICS").as_deref() == Ok("1");
            if metric_mode
                && (!pf03_assets
                    || env::var("RUNNER_ENVIRONMENT").as_deref() != Ok("github-hosted"))
            {
                return Err("PF-08 fixed metric fixture requires hosted full chain".into());
            }
            let mut cadence = lanveriq_agent::inventory_platform::HostMetricCadence::default();
            let plan_a = run_local_development_heartbeat_session_with_metrics(
                &reopened,
                Some(&ca_pin),
                &ca,
                &identity,
                device,
                2,
                (
                    tokio::time::sleep(std::time::Duration::from_secs(2)),
                    |sent_at: &str| {
                        cadence.poll(metric_mode, std::time::Instant::now(), || {
                            Some(HostMetricSample {
                                sampled_at: sent_at.into(),
                                cpu_usage_percent: Some(17),
                                memory_used_bytes: Some(4096),
                                uptime_seconds: Some(0),
                                system_volume_free_bytes: Some(0),
                            })
                        })
                    },
                ),
            )
            .await?;
            assert_eq!(plan_a.accepted, 1);
            assert_eq!(plan_a.end, HeartbeatSessionEnd::Stopped);
            assert!(
                reopened
                    .load_heartbeat_credential_pin(device)
                    .await?
                    .is_none()
            );
            assert!(
                reopened
                    .load_offline_reviewer_public_key(device)
                    .await?
                    .is_none()
            );
            assert_eq!(
                reopened
                    .load_heartbeat_schedule_recovery(device)
                    .await?
                    .generation,
                0
            );
            reopened.close().await;
            if env::var("LANVERIQ_SYNTHETIC_PF02_RUNTIME").as_deref() == Ok("1") {
                if env::var("RUNNER_ENVIRONMENT").as_deref() != Ok("github-hosted") {
                    return Err("PF-02 runtime fixture requires a hosted runner".into());
                }
                use std::os::unix::fs::PermissionsExt;
                let fixture = pki
                    .parent()
                    .ok_or("missing disposable fixture parent")?
                    .join("pf02-heartbeat.sqlite");
                // Capture only the closed synthetic checkpoint, before the
                // original inventory store stages its next pending revision.
                // No subsequent heartbeat writer uses that original store.
                for suffix in ["-wal", "-shm", "-journal"] {
                    let mut sidecar = inventory_file.as_os_str().to_os_string();
                    sidecar.push(suffix);
                    if fs::symlink_metadata(sidecar).is_ok() {
                        return Err("synthetic heartbeat snapshot still has a sidecar".into());
                    }
                }
                if fixture.exists() {
                    return Err("PF-02 fixture already exists".into());
                }
                fs::copy(&inventory_file, &fixture)?;
                fs::set_permissions(&fixture, fs::Permissions::from_mode(0o600))?;
            }
            println!("PASS: Plan A real loopback mTLS heartbeat, exact ACK, no formal trust.");

            if real_sample {
                // A separate revision is durably prepared, never sent while
                // the credential is still valid. Expired/revoked phases must
                // fail-closed and preserve it across process restarts.
                let mut new_raw = collect_minimal_linux_inventory();
                new_raw
                    .capabilities
                    .insert("ci_only_retry_probe".into(), "not_collected".into());
                // Fixed invented data only. Never call the live NIC/disk adapter
                // in CI. The independent first-revision host whitelist stays intact.
                if pf03_assets {
                    new_raw.interfaces = vec![
                        NetworkInterface {
                            key: "pf03-nic-a".into(),
                            name: "SyntheticEth0".into(),
                            kind: Some("ethernet".into()),
                            mac_address: Some("02:00:00:00:00:03".into()),
                            link_state: Some("up".into()),
                            is_virtual: Some(false),
                            addresses: vec![
                                Address {
                                    ip: "192.0.2.31".into(),
                                    prefix_length: 24,
                                    family: "ipv4".into(),
                                    scope: Some("global".into()),
                                },
                                Address {
                                    ip: "2001:db8::31".into(),
                                    prefix_length: 64,
                                    family: "ipv6".into(),
                                    scope: Some("global".into()),
                                },
                            ],
                        },
                        NetworkInterface {
                            key: "pf03-nic-b".into(),
                            name: "SyntheticVirtual1".into(),
                            kind: None,
                            mac_address: None,
                            link_state: None,
                            is_virtual: Some(true),
                            addresses: vec![],
                        },
                    ];
                    new_raw.volumes = vec![Volume {
                        key: "pf03-root".into(),
                        mount_point: "/".into(),
                        filesystem: Some("ext4".into()),
                        total_bytes: 500_000_000_000,
                        free_bytes: Some(0),
                        is_system: Some(true),
                    }];
                    new_raw
                        .capabilities
                        .insert("network_interfaces".into(), "available".into());
                    new_raw
                        .capabilities
                        .insert("mounted_volumes".into(), "available".into());
                    new_raw
                        .capabilities
                        .insert("manufacturer_model".into(), "unsupported".into());
                    new_raw
                        .capabilities
                        .insert("desktop_session".into(), "permission_denied".into());
                }
                let retry_store = OutboxStore::open(&inventory_file).await?;
                let pending = match retry_store
                    .stage_inventory_snapshot(device, "2026-11-24T09:02:00Z", new_raw.clone())
                    .await?
                {
                    InventoryStage::Staged(value) => value,
                    _ => return Err("rejected inventory attempt not durably staged".into()),
                };
                if pending.revision != 2 {
                    return Err("rejected inventory revision must be 2".into());
                }
                if pf03_assets {
                    new_raw.interfaces.reverse();
                    for nic in &mut new_raw.interfaces {
                        nic.addresses.reverse();
                    }
                    if retry_store
                        .stage_inventory_snapshot(device, "2026-11-24T09:03:00Z", new_raw)
                        .await?
                        != InventoryStage::AlreadyPending(pending)
                    {
                        return Err("PF-03 permutation changed exact pending revision".into());
                    }
                    println!(
                        "PASS: fixed synthetic full asset permutation retains exact revision."
                    );
                }
                retry_store.close().await;
                // No timer or automatic retry is installed by this test.
                println!(
                    "PASS: Linux-only OS/CPU/RAM read-only whitelist sampled; a separate unsubmitted revision is prepared for expired/revoked credential denial."
                );
            } else {
                println!(
                    "PASS: actual Rust SQLite inventory outbox -> Reqwest double mTLS -> strict Spring ACK -> SQLite restart without resend."
                );
            }
        }
    } else if args[1] == "recovered" {
        // Recovery is explicit, CI-only and occurs while the SAME registered
        // disposable credential remains valid. Never schedule a background send.
        if env::var("LANVERIQ_SYNTHETIC_LINUX_READONLY_SAMPLE").as_deref() != Ok("1")
            || env::var("LANVERIQ_SYNTHETIC_INVENTORY_CHAIN").as_deref() != Ok("1")
        {
            return Err("recovery requires the explicit Linux read-only CI chain".into());
        }
        let parent = pki.parent().ok_or("missing disposable recovery parent")?;
        let path = parent.join("synthetic-inventory-outbox.sqlite");
        let store = OutboxStore::open(&path).await?;
        let pending = store
            .verified_pending_inventory(device)
            .await?
            .ok_or("recovery revision missing before reconnected send")?;
        if pending.revision != 2 {
            return Err("recovery must consume the exact pending revision 2".into());
        }
        let body: serde_json::Value = serde_json::from_str(&pending.body_json)?;
        if body["inventory_revision"].as_u64() != Some(2)
            || body["device_id"].as_str() != Some("00000000-0000-7000-8000-000000000001")
            || body["snapshot_id"].as_str().is_none()
        {
            return Err("recovery body lost durable device/revision binding".into());
        }
        let recovered_file = PathBuf::from(env::var(
            "LANVERIQ_SYNTHETIC_INVENTORY_RECOVERED_BODY_FILE",
        )?);
        if !recovered_file.starts_with(parent)
            || recovered_file.file_name().and_then(|v| v.to_str())
                != Some("synthetic-inventory-recovered.json")
        {
            return Err("recovery fixture escaped private disposable directory".into());
        }
        // Preserve the exact bytes that Reqwest sends for independent PG18
        // matching. The source fixture never contains credentials or user data.
        fs::write(&recovered_file, pending.body_json.as_bytes())?;
        if client.send_next_inventory(&store, device).await? != Some(DeliveryDisposition::Accepted)
            || store.verified_pending_inventory(device).await?.is_some()
            || store.latest_inventory_revision().await? != Some(2)
        {
            return Err("reconnected inventory was not released by exact Spring ACK".into());
        }
        store.close().await;
        let reopened = OutboxStore::open(&path).await?;
        if reopened.verified_pending_inventory(device).await?.is_some()
            || reopened.latest_inventory_revision().await? != Some(2)
        {
            return Err("successful recovery was not durable across SQLite reopen".into());
        }
        // A DIFFERENT third snapshot stays pending for the following expired
        // and revoked credential probes. A recovered ACK must never unlock
        // a future revision or silently bypass credential expiration.
        let mut third = collect_minimal_linux_inventory();
        third
            .capabilities
            .insert("ci_only_revoked_probe".into(), "not_collected".into());
        let staged = reopened
            .stage_inventory_snapshot(device, "2026-11-24T09:03:00Z", third)
            .await?;
        if !matches!(staged, InventoryStage::Staged(ref value) if value.revision == 3)
            || reopened
                .verified_pending_inventory(device)
                .await?
                .as_ref()
                .map(|v| v.revision)
                != Some(3)
        {
            return Err("third pending inventory was not isolated from recovery ACK".into());
        }
        reopened.close().await;
        println!(
            "PASS: restored real Caddy mTLS accepted exact durable Rust revision 2, \
             Spring ACK cleared only revision 2 across restart; future revision 3 remained queued."
        );
    } else if args[1] == "offline" {
        assert_eq!(
            probe_local_connection(
                "https://agent.lanveriq.internal",
                &ca,
                &ca_pin,
                &identity,
                device,
            )
            .await,
            LocalConnectionOutcome::Unreachable
        );
        println!("PASS: local MVP probe reports disconnected Caddy, not stale success");
        if env::var("LANVERIQ_SYNTHETIC_LINUX_READONLY_SAMPLE").as_deref() != Ok("1") {
            return Err("offline inventory probe requires explicit CI-only sample gate".into());
        }
        let path = pki
            .parent()
            .ok_or("missing private store root")?
            .join("synthetic-inventory-outbox.sqlite");
        let store = OutboxStore::open(&path).await?;
        let pending = store
            .verified_pending_inventory(device)
            .await?
            .ok_or("offline inventory pending revision missing")?;
        if pending.revision != 2
            || !matches!(
                client.send_next_inventory(&store, device).await,
                Err(TransportError::Network(_))
            )
            || store.verified_pending_inventory(device).await? != Some(pending.clone())
        {
            return Err(
                "offline inventory send unexpectedly acknowledged or mutated pending".into(),
            );
        }
        store.close().await;
        let reopened = OutboxStore::open(&path).await?;
        if reopened.verified_pending_inventory(device).await? != Some(pending.clone()) {
            return Err("offline pending was lost after process restart".into());
        }
        // CI-only ACK-withheld simulation: the harness separately submits
        // these exact persisted bytes after Caddy returns, while Rust remains
        // unaware of that server commit. No product sender or retry is added.
        let parent = pki.parent().ok_or("missing disposable recovery parent")?;
        let fixture_path = PathBuf::from(env::var(
            "LANVERIQ_SYNTHETIC_INVENTORY_RECOVERED_BODY_FILE",
        )?);
        if !fixture_path.starts_with(parent)
            || fixture_path.file_name().and_then(|v| v.to_str())
                != Some("synthetic-inventory-recovered.json")
        {
            return Err("offline recovery fixture escaped private disposable directory".into());
        }
        fs::write(&fixture_path, pending.body_json.as_bytes())?;
        reopened.close().await;
        println!(
            "PASS: actual Reqwest disconnected HTTPS inventory attempt retains exact SQLite pending revision across restart; CI-only original wire bytes exported for ACK-withheld test."
        );
    } else {
        let denied = Heartbeat::synthetic(device, "2026-11-12T09:03:00Z".into());
        assert_disposition(
            "heartbeat-denied-credential",
            client.send_heartbeat(&denied).await?,
            DeliveryDisposition::PauseIdentity,
        )?;
        let first: serde_json::Value = serde_json::from_slice(&fs::read(env::var(
            "LANVERIQ_SYNTHETIC_FIRST_HEARTBEAT_FILE",
        )?)?)?;
        let request_id = Uuid::parse_str(
            first["request_id"]
                .as_str()
                .ok_or("missing disposable request UUID")?,
        )?;
        assert_eq!(
            client.lookup_heartbeat_request(device, request_id).await?,
            HeartbeatLookupDisposition::PauseIdentity
        );
        // Independently reject read-only epoch access with the same revoked
        // or expired credential after the server-side status transition.
        assert_eq!(
            client.observe_current_credential_epoch(device).await?,
            CredentialEpochDisposition::PauseIdentity
        );
        if env::var("LANVERIQ_SYNTHETIC_LINUX_READONLY_SAMPLE").as_deref() == Ok("1") {
            let inventory_path = pki
                .parent()
                .ok_or("disposable inventory directory missing")?
                .join("synthetic-inventory-outbox.sqlite");
            let inventory_store = OutboxStore::open(&inventory_path).await?;
            let before = inventory_store
                .verified_pending_inventory(device)
                .await?
                .ok_or("expired/revoked: pending inventory was lost")?;
            if before.revision != 3
                || client.send_next_inventory(&inventory_store, device).await?
                    != Some(DeliveryDisposition::PauseIdentity)
                || inventory_store.verified_pending_inventory(device).await? != Some(before.clone())
            {
                return Err(
                    "expired/revoked inventory request did not fail closed with pending retained"
                        .into(),
                );
            }
            inventory_store.close().await;
            let reopened = OutboxStore::open(&inventory_path).await?;
            if reopened.verified_pending_inventory(device).await? != Some(before) {
                return Err("expired/revoked inventory pending lost after SQLite restart".into());
            }
            reopened.close().await;
            println!(
                "PASS: actual Rust inventory HTTP denies expired/revoked identity and keeps the exact pending revision after SQLite reopen."
            );
        }
        println!(
            "PASS: real Rust Reqwest heartbeat and read-only ledger lookup denied after synthetic credential {}.",
            args[1]
        );
    }
    Ok(())
}

#[cfg(target_os = "linux")]
fn assert_disposition(
    stage: &str,
    actual: lanveriq_agent::transport::DeliveryDisposition,
    wanted: lanveriq_agent::transport::DeliveryDisposition,
) -> Result<(), Box<dyn std::error::Error>> {
    if actual == wanted {
        Ok(())
    } else {
        Err(format!("synthetic {stage}: response {actual:?}, expected {wanted:?}").into())
    }
}

#[cfg(not(target_os = "linux"))]
fn main() {
    panic!("Linux CI-only synthetic HTTP probe");
}

// EQ02 transport calibration only: no new product sender or runtime switch.
// The original fixed single-device example retains its exact entry guard.
#[cfg(target_os = "linux")]
async fn eq02_heartbeat_worker(args: &[String]) -> Result<(), Box<dyn std::error::Error>> {
    use lanveriq_agent::heartbeat_runtime::{HeartbeatAttemptOutcome, run_explicit_heartbeat_once};
    use lanveriq_agent::store::OutboxStore;
    use lanveriq_agent::transport::{AgentTlsTransport, Heartbeat};
    use ring::rand::SystemRandom;
    use ring::signature::{Ed25519KeyPair, KeyPair};
    use std::{
        cell::Cell,
        collections::HashSet,
        env, fs,
        io::Write,
        net::ToSocketAddrs,
        os::unix::fs::{MetadataExt, PermissionsExt},
        path::{Path, PathBuf},
        time::Instant,
    };
    use uuid::Uuid;

    type WorkerResult<T> = Result<T, Box<dyn std::error::Error>>;

    let queue = args.get(1).is_some_and(|value| value == "eq02-queue");
    if args.len() != 5
        || env::var("LANVERIQ_SYNTHETIC_EQ02_RUST").as_deref() != Ok(if queue { "0" } else { "1" })
        || env::var("LANVERIQ_SYNTHETIC_EQ02_QUEUE").as_deref() != Ok(if queue { "1" } else { "0" })
        || env::var("GITHUB_REF").as_deref() != Ok("refs/heads/main")
        || env::var("GITHUB_EVENT_NAME").as_deref() != Ok("workflow_dispatch")
        || env::var("RUNNER_ENVIRONMENT").as_deref() != Ok("github-hosted")
        || env::var("LANVERIQ_SYNTHETIC_PF03_ASSET_FIELDS").as_deref() != Ok("1")
        || env::var("LANVERIQ_SYNTHETIC_PF08_EVENTS").as_deref() != Ok("1")
        || env::var("LANVERIQ_SYNTHETIC_EQ02_HTTP").as_deref() != Ok("0")
        || env::var("LANVERIQ_SYNTHETIC_EQ02_MIXED").as_deref() != Ok("0")
        || env::var("LANVERIQ_SYNTHETIC_EQ01_ACTIVE").as_deref() != Ok("0")
        || env::var("LANVERIQ_SYNTHETIC_EQ01_QUEUE").as_deref() != Ok("0")
        || if queue {
            !matches!(args[3].as_str(), "fill" | "offline" | "drain") || args[4] != "32"
        } else {
            !matches!(args[3].as_str(), "1" | "2" | "3")
                || !matches!(args[4].as_str(), "fresh" | "retained")
        }
    {
        return Err("EQ02 Rust worker refused scope".into());
    }
    let uid = fs::metadata("/proc/self")?.uid();
    if uid == 0 {
        return Err("EQ02 requires nonroot process".into());
    }
    let device = Uuid::parse_str(&args[2])?;
    let pki = PathBuf::from(env::var("LANVERIQ_SYNTHETIC_AGENT_HTTP_PKI")?);
    let root = pki.parent().ok_or("EQ02 missing private parent")?;
    let private_dir = |path: &Path| -> WorkerResult<()> {
        let m = fs::symlink_metadata(path)?;
        if !m.is_dir() || m.uid() != uid || m.permissions().mode() & 0o077 != 0 {
            return Err("EQ02 private directory refused".into());
        }
        Ok(())
    };
    if root.parent() != Some(Path::new("/tmp"))
        || !root
            .file_name()
            .and_then(|v| v.to_str())
            .is_some_and(|v| v.starts_with("tmp."))
        || pki != root.join("pki")
        || fs::canonicalize(root)? != root
    {
        return Err("EQ02 private root refused".into());
    }
    private_dir(root)?;
    private_dir(&pki)?;
    let work = root.join(if queue { "eq02-queue" } else { "eq02-rust" });
    private_dir(&work)?;
    let private_file = |path: &Path, max: u64, secret: bool| -> WorkerResult<Vec<u8>> {
        let m = fs::symlink_metadata(path)?;
        if !m.is_file()
            || m.uid() != uid
            || m.len() == 0
            || m.len() > max
            || (secret && m.permissions().mode() & 0o077 != 0)
        {
            return Err("EQ02 fixture file refused".into());
        }
        Ok(fs::read(path)?)
    };
    let manifest = String::from_utf8(private_file(&root.join("eq02-identities"), 4096, true)?)?;
    let mut ids = HashSet::new();
    let mut matched = None;
    for (index, line) in manifest.lines().enumerate() {
        let fields: Vec<_> = line.split_whitespace().collect();
        let name = format!("eq02-{}", index + 1);
        if index >= 32 || fields.len() != 2 || fields[0] != name {
            return Err("EQ02 manifest shape refused".into());
        }
        let id = Uuid::parse_str(fields[1])?;
        if id.is_nil()
            || id.to_string() != fields[1]
            || matches!(
                fields[1],
                "00000000-0000-7000-8000-000000000001" | "00000000-0000-7000-8000-000000000099"
            )
            || !ids.insert(id)
        {
            return Err("EQ02 manifest identity refused".into());
        }
        if id == device {
            matched = Some(name);
        }
    }
    if ids.len() != 32 {
        return Err("EQ02 manifest cardinality refused".into());
    }
    let name = matched.ok_or("EQ02 device absent from generated manifest")?;
    let ca = private_file(&root.join("public-caddy-root.crt"), 16384, false)?;
    let mut identity = private_file(&pki.join(format!("{name}.crt")), 32768, false)?;
    identity.extend_from_slice(b"\n");
    identity.extend_from_slice(&private_file(
        &pki.join(format!("{name}.key")),
        32768,
        true,
    )?);
    let addresses: Vec<_> = ("agent.lanveriq.internal", 443)
        .to_socket_addrs()?
        .collect();
    if addresses.is_empty() || addresses.iter().any(|address| !address.ip().is_loopback()) {
        return Err("EQ02 requires disposable loopback DNS".into());
    }
    if queue {
        return eq02_queue_worker(&args[3], &work, &name, device, &ca, &identity).await;
    }
    // A tier has a distinct file name, supplied only by the parent fixture,
    // and each arm gets a newly initialized, independent SQLite database.
    let tier = env::var("LANVERIQ_SYNTHETIC_EQ02_RUST_TIER")?;
    if !matches!(tier.as_str(), "4" | "16" | "32") {
        return Err("EQ02 tier refused".into());
    }
    let index: usize = name.strip_prefix("eq02-").ok_or("EQ02 name")?.parse()?;
    if index > tier.parse::<usize>()? {
        return Err("EQ02 device outside tier".into());
    }
    let db = work.join(format!("{name}-{tier}-{}-{}.sqlite", args[3], args[4]));
    // create_new is atomic; no preexisting owner DB or sidecar may be opened.
    for suffix in ["-wal", "-shm", "-journal"] {
        if fs::symlink_metadata(format!("{}{suffix}", db.display())).is_ok() {
            return Err("EQ02 preexisting sidecar refused".into());
        }
    }
    fs::OpenOptions::new()
        .write(true)
        .create_new(true)
        .open(&db)?;
    fs::set_permissions(&db, fs::Permissions::from_mode(0o600))?;
    let store = OutboxStore::open(&db).await?;
    let reviewer_pkcs8 = Ed25519KeyPair::generate_pkcs8(&SystemRandom::new())
        .map_err(|_| "EQ02 synthetic reviewer generation failed")?;
    let reviewer = Ed25519KeyPair::from_pkcs8(reviewer_pkcs8.as_ref())
        .map_err(|_| "EQ02 synthetic reviewer decode failed")?;
    store
        .initialize_offline_reviewer_public_key(device, reviewer.public_key().as_ref())
        .await?;
    let retained = if args[4] == "retained" {
        Some(AgentTlsTransport::new(
            "https://agent.lanveriq.internal",
            &ca,
            &identity,
        )?)
    } else {
        None
    };

    fn sample_self() -> WorkerResult<(u64, u64, u64)> {
        let stat = fs::read_to_string("/proc/self/stat")?;
        let fields: Vec<_> = stat
            .rsplit_once(')')
            .ok_or("EQ02 proc stat")?
            .1
            .split_whitespace()
            .collect();
        let ticks = fields.get(11).ok_or("EQ02 user ticks")?.parse::<u64>()?
            + fields.get(12).ok_or("EQ02 system ticks")?.parse::<u64>()?;
        let memory = fs::read_to_string("/proc/self/smaps_rollup")?;
        let read = |key: &str| -> WorkerResult<u64> {
            Ok(memory
                .lines()
                .find_map(|line| line.strip_prefix(key))
                .ok_or("EQ02 missing memory field")?
                .split_whitespace()
                .next()
                .ok_or("EQ02 missing memory value")?
                .parse()?)
        };
        Ok((ticks, read("Rss:")?, read("Pss:")?))
    }

    println!("READY");
    std::io::stdout().flush()?;
    let mut go = String::new();
    std::io::stdin().read_line(&mut go)?;
    if go != "GO\n" {
        return Err("EQ02 start barrier refused".into());
    }
    let before = sample_self()?;
    let mut rss = before.1;
    let mut pss = before.2;
    let start = Instant::now();
    let mut samples = Vec::with_capacity(5);
    // First attempt is a warmup; the remaining four are measured. This
    // legacy explicit synthetic schedule uses logical time, not real cadence.
    for attempt in 0..5u64 {
        let request = Cell::new(Uuid::nil());
        let transport_ms = Cell::new(0.0);
        let begin = Instant::now();
        let client = &retained;
        let ca = &ca;
        let identity = &identity;
        let request_ref = &request;
        let transport_ref = &transport_ms;
        let outcome = run_explicit_heartbeat_once(
            &store,
            device,
            true,
            1000 + attempt * 30,
            30,
            |id| async move {
                request_ref.set(id);
                let mut heartbeat = Heartbeat::synthetic(device, "2026-10-31T00:00:00Z".into());
                heartbeat.request_id = id;
                let send_start = Instant::now();
                let result = if let Some(existing) = client.as_ref() {
                    existing.send_heartbeat(&heartbeat).await
                } else {
                    let fresh =
                        AgentTlsTransport::new("https://agent.lanveriq.internal", ca, identity)?;
                    fresh.send_heartbeat(&heartbeat).await
                };
                transport_ref.set(send_start.elapsed().as_secs_f64() * 1000.0);
                result
            },
        )
        .await?;
        if outcome != HeartbeatAttemptOutcome::Accepted || request.get().is_nil() {
            return Err("EQ02 strict heartbeat ACK absent".into());
        }
        let wall_ms = begin.elapsed().as_secs_f64() * 1000.0;
        samples.push(serde_json::json!({
            "request_id": request.get(), "wall_ms": wall_ms, "transport_ms": transport_ms.get()
        }));
        let m = sample_self()?;
        rss = rss.max(m.1);
        pss = pss.max(m.2);
    }
    let after = sample_self()?;
    let elapsed = start.elapsed().as_secs_f64();
    store.close().await;
    let reopened = OutboxStore::open_existing_heartbeat_store(&db).await?;
    let state = reopened.load_heartbeat_schedule_recovery(device).await?;
    if state.generation != 10
        || state.checkpoint.as_ref().is_none_or(|c| {
            c.pending_request_id.is_some()
                || c.halted.is_some()
                || c.last_acknowledged_at != Some(1120)
        })
    {
        return Err("EQ02 durable checkpoint mismatch".into());
    }
    reopened.close().await;
    println!(
        "{}",
        serde_json::json!({
            "samples": samples, "ticks": after.0.checked_sub(before.0).ok_or("EQ02 ticks regressed")?,
            "seconds": elapsed, "rss_kib": rss.max(after.1), "pss_kib": pss.max(after.2),
            "checkpoint": true
        })
    );
    Ok(())
}

// EQ02 operational queue checkpoint: no legacy checkpoint, copied owner DB,
// fabricated pin, host collection or implicit retry. All state is disposable.
#[cfg(target_os = "linux")]
async fn eq02_queue_worker(
    phase: &str,
    work: &std::path::Path,
    name: &str,
    device: uuid::Uuid,
    ca: &[u8],
    identity: &[u8],
) -> Result<(), Box<dyn std::error::Error>> {
    use lanveriq_agent::heartbeat_credential_pin::HeartbeatCredentialPin;
    use lanveriq_agent::heartbeat_runtime::HeartbeatSessionEnd;
    use lanveriq_agent::inventory::{Cpu, Hardware, Memory, OperatingSystem, RawInventory};
    use lanveriq_agent::store::{InventoryStage, OperationalGap, OutboxStore, StoreError};
    use lanveriq_agent::transport::{
        AgentTlsTransport, CredentialEpochDisposition, DeliveryDisposition, TransportError,
        run_local_development_heartbeat_session, send_local_operational_batch,
    };
    use rustls_pki_types::{CertificateDer, pem::PemObject};
    use sha2::Digest;
    use std::{
        fs,
        io::Write,
        os::unix::fs::{MetadataExt, OpenOptionsExt, PermissionsExt},
        time::{Duration, Instant},
    };
    use uuid::Uuid;

    let db = work.join(format!("{name}.sqlite"));
    let epoch_file = work.join(format!("{name}.epoch"));
    let ids_file = work.join(format!("{name}.ids"));
    let private = |path: &std::path::Path| -> Result<(), Box<dyn std::error::Error>> {
        let m = fs::symlink_metadata(path)?;
        if !m.is_file()
            || m.uid() != fs::metadata("/proc/self")?.uid()
            || m.nlink() != 1
            || m.permissions().mode() & 0o077 != 0
        {
            return Err("EQ02 queue private file refused".into());
        }
        Ok(())
    };
    let create = |path: &std::path::Path| -> std::io::Result<fs::File> {
        fs::OpenOptions::new()
            .write(true)
            .create_new(true)
            .mode(0o600)
            .open(path)
    };
    for suffix in ["-wal", "-shm", "-journal"] {
        if fs::symlink_metadata(format!("{}{suffix}", db.display())).is_ok() {
            return Err("EQ02 queue requires closed SQLite".into());
        }
    }
    let leaf = CertificateDer::pem_slice_iter(identity)
        .next()
        .ok_or("EQ02 queue leaf missing")??;
    let root = CertificateDer::pem_slice_iter(ca)
        .next()
        .ok_or("EQ02 queue CA missing")??;
    let fingerprint = format!("{:x}", sha2::Sha256::digest(leaf.as_ref()));
    let ca_pin = format!("{:x}", sha2::Sha256::digest(root.as_ref()));
    let sample = || -> Result<(u64, u64, u64), Box<dyn std::error::Error>> {
        let stat = fs::read_to_string("/proc/self/stat")?;
        let fields: Vec<_> = stat
            .rsplit_once(')')
            .ok_or("EQ02 queue proc stat")?
            .1
            .split_whitespace()
            .collect();
        let ticks = fields
            .get(11)
            .ok_or("EQ02 queue user ticks")?
            .parse::<u64>()?
            + fields
                .get(12)
                .ok_or("EQ02 queue system ticks")?
                .parse::<u64>()?;
        let memory = fs::read_to_string("/proc/self/smaps_rollup")?;
        let read = |key: &str| -> Result<u64, Box<dyn std::error::Error>> {
            Ok(memory
                .lines()
                .find_map(|line| line.strip_prefix(key))
                .ok_or("EQ02 queue memory field")?
                .split_whitespace()
                .next()
                .ok_or("EQ02 queue memory value")?
                .parse()?)
        };
        Ok((ticks, read("Rss:")?, read("Pss:")?))
    };
    println!("READY");
    std::io::stdout().flush()?;
    let mut go = String::new();
    std::io::stdin().read_line(&mut go)?;
    if go != "GO\n" {
        return Err("EQ02 queue start barrier refused".into());
    }
    let before = sample()?;
    let started = Instant::now();
    let mut rss = before.1;
    let mut pss = before.2;
    let mut samples = Vec::with_capacity(21);
    let store;
    let pin;
    if phase == "fill" {
        create(&db)?;
        store = OutboxStore::open(&db).await?;
        let client = AgentTlsTransport::new("https://agent.lanveriq.internal", ca, identity)?;
        let raw = RawInventory {
            hardware: Hardware {
                manufacturer: None,
                model: None,
                cpu: Some(Cpu {
                    model: Some("Synthetic Inventory CPU".into()),
                    arch: Some("x86_64".into()),
                    physical_cores: Some(4),
                    logical_cores: Some(8),
                }),
                memory: Some(Memory {
                    total_bytes: Some(8_000_000_000),
                }),
            },
            os: OperatingSystem {
                family: "linux".into(),
                name: Some("Synthetic Inventory Linux".into()),
                version: Some("24.04".into()),
                build: None,
                kernel_release: None,
                arch: Some("x86_64".into()),
            },
            interfaces: Vec::new(),
            volumes: Vec::new(),
            capabilities: [("hardware_inventory".into(), "available".into())]
                .into_iter()
                .collect(),
        };
        assert!(matches!(
            store
                .stage_inventory_snapshot(device, "2026-11-24T09:00:00Z", raw)
                .await?,
            InventoryStage::Staged(_)
        ));
        assert_eq!(
            client.send_next_inventory(&store, device).await?,
            Some(DeliveryDisposition::Accepted)
        );
        assert!(store.verified_pending_inventory(device).await?.is_none());
        assert_eq!(store.latest_inventory_revision().await?, Some(1));
        let epoch = match client.observe_current_credential_epoch(device).await? {
            CredentialEpochDisposition::ObservedOnly(epoch) => epoch,
            _ => return Err("EQ02 queue current credential unavailable".into()),
        };
        assert_eq!(epoch.cert_sha256_fingerprint, fingerprint);
        pin = HeartbeatCredentialPin::new(device, epoch.credential_epoch_id, &fingerprint)?;
        let session = run_local_development_heartbeat_session(
            &store,
            Some(&ca_pin),
            ca,
            identity,
            device,
            2,
            tokio::time::sleep(Duration::from_secs(20)),
        )
        .await?;
        assert_eq!(session.accepted, 1);
        assert_eq!(session.end, HeartbeatSessionEnd::Stopped);
        store
            .enable_local_operational_events(&pin, &ca_pin, true)
            .await?;
        create(&epoch_file)?.write_all(epoch.credential_epoch_id.to_string().as_bytes())?;
    } else {
        for path in [&db, &epoch_file, &ids_file] {
            private(path)?;
        }
        assert_eq!(fs::metadata(&epoch_file)?.len(), 36);
        let epoch = Uuid::parse_str(&fs::read_to_string(&epoch_file)?)?;
        pin = HeartbeatCredentialPin::new(device, epoch, &fingerprint)?;
        store = OutboxStore::open_existing_heartbeat_store(&db).await?;
    }
    let mut gap = OperationalGap {
        event_id: Uuid::now_v7(),
        occurred_at_utc: "2026-10-31T00:00:02Z".into(),
        policy_version: 2,
        range_start: "2026-10-31T00:00:00Z".into(),
        range_end: "2026-10-31T00:00:01Z".into(),
    };
    let expected_count = match phase {
        "fill" => {
            assert_eq!(store.next_sequence().await?, 1);
            let mut ids = std::io::BufWriter::new(create(&ids_file)?);
            for sequence in 1..=2048 {
                gap.event_id = Uuid::now_v7();
                assert_eq!(
                    store.append_operational_gap(&pin, &ca_pin, &gap).await?,
                    sequence
                );
                writeln!(ids, "{sequence}:{}", gap.event_id)?;
                if sequence % 128 == 0 {
                    let m = sample()?;
                    rss = rss.max(m.1);
                    pss = pss.max(m.2);
                }
            }
            ids.flush()?;
            let full = store.synthetic_queue_status().await?;
            assert_eq!(full.event_count, 2048);
            assert!(!full.can_admit(1));
            gap.event_id = Uuid::now_v7();
            assert!(matches!(
                store.append_operational_gap(&pin, &ca_pin, &gap).await,
                Err(StoreError::QueueFull)
            ));
            assert_eq!(store.next_sequence().await?, 2049);
            assert_eq!(store.synthetic_queue_status().await?, full);
            2048
        }
        "offline" => {
            let full = store.synthetic_queue_status().await?;
            assert_eq!(full.event_count, 2048);
            assert!(matches!(
                send_local_operational_batch(&store, &pin, ca, identity, true).await,
                Err(TransportError::Network(_))
            ));
            assert_eq!(store.synthetic_queue_status().await?, full);
            assert_eq!(store.next_sequence().await?, 2049);
            2048
        }
        "drain" => {
            assert_eq!(store.synthetic_queue_status().await?.event_count, 2048);
            let mut remaining = 2048;
            for batch in 0..21 {
                let start = Instant::now();
                eprintln!("EQ02_QUEUE_DRAIN batch={} stage=send", batch + 1);
                let outcome =
                    match send_local_operational_batch(&store, &pin, ca, identity, true).await {
                        Ok(Some(DeliveryDisposition::Accepted)) => "accepted",
                        Ok(Some(DeliveryDisposition::Retry { .. })) => "retry",
                        Ok(Some(DeliveryDisposition::PauseIdentity)) => "identity",
                        Ok(Some(DeliveryDisposition::Quarantine)) => "quarantine",
                        Ok(None) => "empty",
                        Err(TransportError::Network(error)) if error.is_timeout() => "timeout",
                        Err(TransportError::Network(error)) if error.is_connect() => "connect",
                        Err(TransportError::Network(_)) => "network",
                        Err(TransportError::InvalidAcknowledgement) => "ack_invalid",
                        Err(TransportError::OversizedResponse) => "response_oversized",
                        Err(TransportError::Store(_)) => "store",
                        Err(_) => "other",
                    };
                eprintln!("EQ02_QUEUE_DRAIN batch={} stage={outcome}", batch + 1);
                if outcome != "accepted" {
                    return Err("EQ02 queue drain did not receive exact ACK".into());
                }
                samples.push(start.elapsed().as_secs_f64() * 1000.0);
                remaining -= remaining.min(100);
                assert_eq!(store.synthetic_queue_status().await?.event_count, remaining);
                if batch == 0 {
                    eprintln!("EQ02_QUEUE_DRAIN batch=1 stage=readmit");
                    assert_eq!(store.next_sequence().await?, 2049);
                    assert_eq!(
                        store.append_operational_gap(&pin, &ca_pin, &gap).await?,
                        2049
                    );
                    writeln!(
                        fs::OpenOptions::new().append(true).open(&ids_file)?,
                        "2049:{}",
                        gap.event_id
                    )?;
                    remaining += 1;
                    assert_eq!(store.synthetic_queue_status().await?.event_count, remaining);
                }
                assert_eq!(store.next_sequence().await?, 2050);
                let m = sample()?;
                rss = rss.max(m.1);
                pss = pss.max(m.2);
                eprintln!("EQ02_QUEUE_DRAIN batch={} stage=checked", batch + 1);
            }
            eprintln!("EQ02_QUEUE_DRAIN batch=21 stage=empty_check");
            assert_eq!(remaining, 0);
            assert_eq!(
                send_local_operational_batch(&store, &pin, ca, identity, true).await?,
                None
            );
            0
        }
        _ => return Err("EQ02 queue phase refused".into()),
    };
    if phase == "drain" {
        eprintln!("EQ02_QUEUE_DRAIN batch=21 stage=reopen");
    }
    store.close().await;
    let reopened = OutboxStore::open_existing_heartbeat_store(&db).await?;
    assert_eq!(
        reopened.synthetic_queue_status().await?.event_count,
        expected_count
    );
    assert_eq!(
        reopened.next_sequence().await?,
        if phase == "drain" { 2050 } else { 2049 }
    );
    reopened.close().await;
    let after = sample()?;
    println!(
        "{}",
        serde_json::json!({
            "phase": phase, "count": expected_count, "batch_ms": samples,
            "seconds": started.elapsed().as_secs_f64(),
            "ticks": after.0.checked_sub(before.0).ok_or("EQ02 queue ticks regressed")?,
            "rss_kib": rss.max(after.1), "pss_kib": pss.max(after.2)
        })
    );
    Ok(())
}
