//! Explicit single-attempt coordinator for Batch A3 synthetic/authorized callers.
//! This module does not run a timer, construct telemetry or change the installed
//! Agent service. The caller must separately authorize and validate a request
//! whose UUID equals the supplied durable attempt ID.
use crate::heartbeat_credential_pin::HeartbeatCredentialPin;
use crate::heartbeat_schedule::{
    HeartbeatCheckpoint, HeartbeatDecision, HeartbeatHalt, HeartbeatScheduleError,
};
use crate::store::{OutboxStore, StoreError};
use crate::transport::{CredentialEpochDisposition, DeliveryDisposition, TransportError};
use std::future::Future;
use thiserror::Error;
use uuid::Uuid;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum HeartbeatAttemptOutcome {
    Disabled,
    WaitUntil(u64),
    NeedsReconciliation(Uuid),
    Halted(HeartbeatHalt),
    Accepted,
}

#[derive(Debug, Error)]
pub enum HeartbeatDriverError {
    #[error("local heartbeat policy refused request")]
    Schedule(#[from] HeartbeatScheduleError),
    #[error("durable heartbeat checkpoint could not be saved")]
    Store(#[from] StoreError),
    #[error("heartbeat sender did not return a verified response")]
    Transport(#[from] TransportError),
    #[error("current credential epoch did not match the reviewed local identity")]
    IdentityNotVerified,
}

/// The only allowed sequence is: recover -> decide -> persist pending UUID ->
/// attempt exactly ONE send -> persist the already-classified response.
/// A crash at any step leaves a pending UUID, which forces reconciliation
/// rather than automatic retransmission with a changed body/request identity.
/// This helper is NOT called by the Agent service or systemd unit.
pub async fn run_explicit_heartbeat_once<F, Fut>(
    store: &OutboxStore,
    device_id: Uuid,
    enabled: bool,
    now: u64,
    interval_seconds: u64,
    sender: F,
) -> Result<HeartbeatAttemptOutcome, HeartbeatDriverError>
where
    F: FnOnce(Uuid) -> Fut,
    Fut: Future<Output = Result<DeliveryDisposition, TransportError>>,
{
    // This legacy driver has no authenticated certificate/epoch evidence.
    // Once a local epoch is pinned, even a valid-looking original ACK must
    // never let this old entry point send or release a pending request.
    if store
        .load_heartbeat_credential_pin(device_id)
        .await?
        .is_some()
    {
        return Err(HeartbeatDriverError::Store(StoreError::HeartbeatConflict));
    }
    let recovery = store.load_heartbeat_schedule_recovery(device_id).await?;
    let mut checkpoint = match recovery.checkpoint {
        Some(value) => value,
        None => HeartbeatCheckpoint::initial(device_id)?,
    };
    match checkpoint.decide(enabled, now, interval_seconds)? {
        HeartbeatDecision::Disabled => return Ok(HeartbeatAttemptOutcome::Disabled),
        HeartbeatDecision::WaitUntil(until) => {
            return Ok(HeartbeatAttemptOutcome::WaitUntil(until));
        }
        HeartbeatDecision::NeedsReconciliation(id) => {
            return Ok(HeartbeatAttemptOutcome::NeedsReconciliation(id));
        }
        HeartbeatDecision::Halted(reason) => {
            return Ok(HeartbeatAttemptOutcome::Halted(reason));
        }
        HeartbeatDecision::Ready => {}
    }

    let request_id = Uuid::now_v7();
    checkpoint.begin(enabled, now, interval_seconds, request_id)?;
    let pending_generation = store
        .save_heartbeat_schedule_checkpoint(&checkpoint, recovery.generation)
        .await?;

    let disposition = match sender(request_id).await {
        Ok(disposition) => disposition,
        Err(error) => {
            checkpoint.note_uncertain_outcome()?;
            store
                .save_heartbeat_schedule_checkpoint(&checkpoint, pending_generation)
                .await?;
            return Err(HeartbeatDriverError::Transport(error));
        }
    };
    checkpoint.finish(request_id, now, disposition.clone())?;
    store
        .save_heartbeat_schedule_checkpoint(&checkpoint, pending_generation)
        .await?;
    Ok(match disposition {
        DeliveryDisposition::Accepted => HeartbeatAttemptOutcome::Accepted,
        DeliveryDisposition::PauseIdentity => {
            HeartbeatAttemptOutcome::Halted(HeartbeatHalt::Identity)
        }
        DeliveryDisposition::Quarantine | DeliveryDisposition::Retry { .. } => {
            HeartbeatAttemptOutcome::Halted(HeartbeatHalt::Quarantine)
        }
    })
}

// Internal candidate coordinator. The only non-test caller uses a single
// concrete loopback-only TLS transport for both GET and POST. An injected
// lookup/sender is not an external API or a grant of reviewer authority.
pub(crate) async fn run_reviewed_heartbeat_once<L, LFut, S, SFut>(
    store: &OutboxStore,
    device_id: Uuid,
    reviewer_sha256: &str,
    now: u64,
    interval_seconds: u64,
    lookup: L,
    sender: S,
) -> Result<HeartbeatAttemptOutcome, HeartbeatDriverError>
where
    L: FnOnce(Uuid) -> LFut,
    LFut: Future<Output = Result<CredentialEpochDisposition, TransportError>>,
    S: FnOnce(Uuid) -> SFut,
    SFut: Future<Output = Result<DeliveryDisposition, TransportError>>,
{
    let pin = store
        .load_reviewed_heartbeat_pin(device_id, reviewer_sha256)
        .await?;
    let recovery = store.load_heartbeat_schedule_recovery(device_id).await?;
    let mut checkpoint = match recovery.checkpoint {
        Some(value) => value,
        None => HeartbeatCheckpoint::initial(device_id)?,
    };
    match checkpoint.decide(true, now, interval_seconds)? {
        HeartbeatDecision::Disabled => return Ok(HeartbeatAttemptOutcome::Disabled),
        HeartbeatDecision::WaitUntil(until) => {
            return Ok(HeartbeatAttemptOutcome::WaitUntil(until));
        }
        HeartbeatDecision::NeedsReconciliation(id) => {
            return Ok(HeartbeatAttemptOutcome::NeedsReconciliation(id));
        }
        HeartbeatDecision::Halted(reason) => {
            return Ok(HeartbeatAttemptOutcome::Halted(reason));
        }
        HeartbeatDecision::Ready => {}
    }
    let CredentialEpochDisposition::ObservedOnly(observed) = lookup(device_id).await? else {
        return Err(HeartbeatDriverError::IdentityNotVerified);
    };
    let current = HeartbeatCredentialPin::new(
        observed.device_id,
        observed.credential_epoch_id,
        &observed.cert_sha256_fingerprint,
    )?;
    if current != pin {
        return Err(HeartbeatDriverError::IdentityNotVerified);
    }

    let request_id = Uuid::now_v7();
    checkpoint.begin(true, now, interval_seconds, request_id)?;
    let pending_generation = store
        .save_reviewed_heartbeat_checkpoint(&checkpoint, recovery.generation, &pin, reviewer_sha256)
        .await?;
    let disposition = match sender(request_id).await {
        Ok(disposition) => disposition,
        Err(error) => {
            checkpoint.note_uncertain_outcome()?;
            store
                .save_reviewed_heartbeat_checkpoint(
                    &checkpoint,
                    pending_generation,
                    &pin,
                    reviewer_sha256,
                )
                .await?;
            return Err(HeartbeatDriverError::Transport(error));
        }
    };
    checkpoint.finish(request_id, now, disposition.clone())?;
    store
        .save_reviewed_heartbeat_checkpoint(&checkpoint, pending_generation, &pin, reviewer_sha256)
        .await?;
    Ok(match disposition {
        DeliveryDisposition::Accepted => HeartbeatAttemptOutcome::Accepted,
        DeliveryDisposition::PauseIdentity => {
            HeartbeatAttemptOutcome::Halted(HeartbeatHalt::Identity)
        }
        DeliveryDisposition::Quarantine | DeliveryDisposition::Retry { .. } => {
            HeartbeatAttemptOutcome::Halted(HeartbeatHalt::Quarantine)
        }
    })
}

// Plan A uses the separate local-only binding and CAS. The concrete
// loopback transport supplies both authenticated epoch GET and strict POST.
// Never falls through to the legacy or reviewed checkpoint writers.
pub(crate) async fn run_local_development_once<L, LFut, S, SFut>(
    store: &OutboxStore,
    device_id: Uuid,
    ca_sha256: &str,
    now: u64,
    lookup: L,
    sender: S,
) -> Result<HeartbeatAttemptOutcome, HeartbeatDriverError>
where
    L: FnOnce(Uuid) -> LFut,
    LFut: Future<Output = Result<CredentialEpochDisposition, TransportError>>,
    S: FnOnce(Uuid) -> SFut,
    SFut: Future<Output = Result<DeliveryDisposition, TransportError>>,
{
    let prior = store
        .load_local_development_heartbeat(device_id, ca_sha256)
        .await?;
    let (saved_pin, mut checkpoint, generation) = match prior {
        Some((pin, checkpoint, generation)) => (Some(pin), checkpoint, generation),
        None => (None, HeartbeatCheckpoint::initial(device_id)?, 0),
    };
    match checkpoint.decide(true, now, 30)? {
        HeartbeatDecision::Disabled => return Ok(HeartbeatAttemptOutcome::Disabled),
        HeartbeatDecision::WaitUntil(until) => {
            return Ok(HeartbeatAttemptOutcome::WaitUntil(until));
        }
        HeartbeatDecision::NeedsReconciliation(id) => {
            return Ok(HeartbeatAttemptOutcome::NeedsReconciliation(id));
        }
        HeartbeatDecision::Halted(reason) => {
            return Ok(HeartbeatAttemptOutcome::Halted(reason));
        }
        HeartbeatDecision::Ready => {}
    }
    let CredentialEpochDisposition::ObservedOnly(observed) = lookup(device_id).await? else {
        return Err(HeartbeatDriverError::IdentityNotVerified);
    };
    let pin = HeartbeatCredentialPin::new(
        observed.device_id,
        observed.credential_epoch_id,
        &observed.cert_sha256_fingerprint,
    )?;
    if pin.device_id != device_id || saved_pin.is_some_and(|saved| saved != pin) {
        return Err(HeartbeatDriverError::IdentityNotVerified);
    }
    let request_id = Uuid::now_v7();
    checkpoint.begin(true, now, 30, request_id)?;
    let pending_generation = store
        .save_local_development_heartbeat(&pin, ca_sha256, &checkpoint, generation)
        .await?;
    let disposition = match sender(request_id).await {
        Ok(disposition) => disposition,
        Err(error) => {
            checkpoint.note_uncertain_outcome()?;
            store
                .save_local_development_heartbeat(&pin, ca_sha256, &checkpoint, pending_generation)
                .await?;
            return Err(HeartbeatDriverError::Transport(error));
        }
    };
    checkpoint.finish(request_id, now, disposition.clone())?;
    store
        .save_local_development_heartbeat(&pin, ca_sha256, &checkpoint, pending_generation)
        .await?;
    Ok(match disposition {
        DeliveryDisposition::Accepted => HeartbeatAttemptOutcome::Accepted,
        DeliveryDisposition::PauseIdentity => {
            HeartbeatAttemptOutcome::Halted(HeartbeatHalt::Identity)
        }
        DeliveryDisposition::Quarantine | DeliveryDisposition::Retry { .. } => {
            HeartbeatAttemptOutcome::Halted(HeartbeatHalt::Quarantine)
        }
    })
}

/// Result of an explicitly approved, bounded foreground development session.
/// No timer is attached to the installed service, and no failed attempt retries.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum HeartbeatSessionEnd {
    Disabled,
    Stopped,
    LimitReached,
    Refused(HeartbeatAttemptOutcome),
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct HeartbeatSessionReport {
    pub accepted: u32,
    pub end: HeartbeatSessionEnd,
}

/// A fresh explicitly approved local session may wait out an ordinary
/// cadence interval. Pending/halted checkpoints are still refused by the
/// existing driver; a backwards clock must not create an unbounded wait.
pub(crate) fn local_restart_delay(
    checkpoint: Option<&HeartbeatCheckpoint>,
    now: u64,
) -> Result<std::time::Duration, HeartbeatDriverError> {
    let Some(checkpoint) = checkpoint else {
        return Ok(std::time::Duration::ZERO);
    };
    if let HeartbeatDecision::WaitUntil(until) = checkpoint.decide(true, now, 30)? {
        let delay = until - now;
        if delay > 30 {
            return Err(HeartbeatScheduleError::InvalidCheckpoint.into());
        }
        return Ok(std::time::Duration::from_secs(delay));
    }
    Ok(std::time::Duration::ZERO)
}

pub(crate) async fn run_bounded_heartbeat_session<A, AFut, S>(
    attempt: A,
    stop: S,
    spacing: std::time::Duration,
    limit: u32,
) -> Result<HeartbeatSessionReport, HeartbeatDriverError>
where
    A: FnMut() -> AFut,
    AFut: Future<Output = Result<HeartbeatAttemptOutcome, HeartbeatDriverError>>,
    S: Future<Output = ()>,
{
    run_bounded_heartbeat_session_after(attempt, stop, spacing, limit, std::time::Duration::ZERO)
        .await
}

// Stop is checked before every attempt and while waiting between ACKs. Never
// cancel an in-flight attempt: its exact ACK or uncertain state must persist.
pub(crate) async fn run_bounded_heartbeat_session_after<A, AFut, S>(
    mut attempt: A,
    stop: S,
    spacing: std::time::Duration,
    limit: u32,
    initial_delay: std::time::Duration,
) -> Result<HeartbeatSessionReport, HeartbeatDriverError>
where
    A: FnMut() -> AFut,
    AFut: Future<Output = Result<HeartbeatAttemptOutcome, HeartbeatDriverError>>,
    S: Future<Output = ()>,
{
    tokio::pin!(stop);
    let mut accepted = 0;
    loop {
        if accepted == limit {
            return Ok(HeartbeatSessionReport {
                accepted,
                end: HeartbeatSessionEnd::LimitReached,
            });
        }
        let delay = if accepted == 0 {
            initial_delay
        } else {
            spacing
        };
        tokio::select! {
            biased;
            _ = &mut stop => return Ok(HeartbeatSessionReport {
                accepted,
                end: HeartbeatSessionEnd::Stopped,
            }),
            _ = tokio::time::sleep(delay) => {}
        }
        let outcome = attempt().await?;
        if outcome != HeartbeatAttemptOutcome::Accepted {
            return Ok(HeartbeatSessionReport {
                accepted,
                end: HeartbeatSessionEnd::Refused(outcome),
            });
        }
        accepted += 1;
    }
}

#[cfg(test)]
mod session_tests {
    use super::*;
    use std::cell::Cell;
    use std::time::Duration;

    #[tokio::test]
    async fn initial_cadence_wait_is_cancellable_and_does_not_count_as_ack() {
        let stopped = run_bounded_heartbeat_session_after(
            || async { panic!("cancelled wait must not attempt") },
            std::future::ready(()),
            Duration::from_secs(30),
            12,
            Duration::from_secs(29),
        )
        .await
        .unwrap();
        assert_eq!(stopped.accepted, 0);
        assert_eq!(stopped.end, HeartbeatSessionEnd::Stopped);

        let started = tokio::time::Instant::now();
        let delay = Duration::from_millis(20);
        let report = run_bounded_heartbeat_session_after(
            || async {
                assert!(started.elapsed() >= delay);
                Ok(HeartbeatAttemptOutcome::Accepted)
            },
            std::future::pending(),
            Duration::from_secs(30),
            1,
            delay,
        )
        .await
        .unwrap();
        assert_eq!(report.accepted, 1);
        assert_eq!(report.end, HeartbeatSessionEnd::LimitReached);
    }

    #[tokio::test]
    async fn bounded_session_requires_exact_ack_and_never_retries_refusal() {
        let calls = Cell::new(0);
        let report = run_bounded_heartbeat_session(
            || {
                calls.set(calls.get() + 1);
                async {
                    Ok(if calls.get() == 1 {
                        HeartbeatAttemptOutcome::Accepted
                    } else {
                        HeartbeatAttemptOutcome::Halted(HeartbeatHalt::Quarantine)
                    })
                }
            },
            std::future::pending(),
            Duration::ZERO,
            12,
        )
        .await
        .unwrap();
        assert_eq!(calls.get(), 2);
        assert_eq!(report.accepted, 1);
        assert_eq!(
            report.end,
            HeartbeatSessionEnd::Refused(HeartbeatAttemptOutcome::Halted(
                HeartbeatHalt::Quarantine
            ))
        );
    }

    #[tokio::test]
    async fn session_cap_and_stop_before_first_attempt() {
        let report = run_bounded_heartbeat_session(
            || async { Ok(HeartbeatAttemptOutcome::Accepted) },
            std::future::pending(),
            Duration::ZERO,
            2,
        )
        .await
        .unwrap();
        assert_eq!(report.accepted, 2);
        assert_eq!(report.end, HeartbeatSessionEnd::LimitReached);
        let report = run_bounded_heartbeat_session(
            || async { panic!("stopped session must not attempt") },
            std::future::ready(()),
            Duration::ZERO,
            12,
        )
        .await
        .unwrap();
        assert_eq!(report.accepted, 0);
        assert_eq!(report.end, HeartbeatSessionEnd::Stopped);
    }

    #[tokio::test]
    async fn stop_during_attempt_waits_for_outcome_and_does_not_restart() {
        let (tx, rx) = tokio::sync::oneshot::channel();
        let mut tx = Some(tx);
        let completed = Cell::new(false);
        let report = run_bounded_heartbeat_session(
            || {
                tx.take().unwrap().send(()).unwrap();
                let completed = &completed;
                async move {
                    tokio::task::yield_now().await;
                    completed.set(true);
                    Ok(HeartbeatAttemptOutcome::Accepted)
                }
            },
            async { rx.await.unwrap() },
            Duration::from_secs(30),
            12,
        )
        .await
        .unwrap();
        assert!(completed.get());
        assert_eq!(report.accepted, 1);
        assert_eq!(report.end, HeartbeatSessionEnd::Stopped);
    }

    #[tokio::test]
    async fn transport_error_terminates_without_retry() {
        let calls = Cell::new(0);
        let result = run_bounded_heartbeat_session(
            || {
                calls.set(calls.get() + 1);
                async { Err(TransportError::InvalidAcknowledgement.into()) }
            },
            std::future::pending(),
            Duration::ZERO,
            12,
        )
        .await;
        assert!(matches!(result, Err(HeartbeatDriverError::Transport(_))));
        assert_eq!(calls.get(), 1);
    }
}

#[cfg(test)]
mod reviewed_tests {
    use super::*;
    use crate::first_pin_review::OfflineFirstPinReview;
    use crate::transport::CurrentCredentialEpoch;
    use ring::rand::SystemRandom;
    use ring::signature::{Ed25519KeyPair, KeyPair};
    use sha2::{Digest, Sha256};
    use std::cell::Cell;

    async fn fixture(store: &OutboxStore) -> (CurrentCredentialEpoch, String) {
        let pkcs8 = Ed25519KeyPair::generate_pkcs8(&SystemRandom::new()).unwrap();
        let signer = Ed25519KeyPair::from_pkcs8(pkcs8.as_ref()).unwrap();
        let key = signer.public_key().as_ref();
        let epoch = CurrentCredentialEpoch {
            device_id: Uuid::now_v7(),
            credential_epoch_id: Uuid::now_v7(),
            cert_sha256_fingerprint: "a".repeat(64),
        };
        store
            .initialize_offline_reviewer_public_key(epoch.device_id, key)
            .await
            .unwrap();
        let mut review = OfflineFirstPinReview {
            schema_version: 1,
            device_id: epoch.device_id,
            credential_epoch_id: epoch.credential_epoch_id,
            cert_sha256_fingerprint: epoch.cert_sha256_fingerprint.clone(),
            review_id: Uuid::now_v7(),
            not_before_unix: 1_000,
            expires_at_unix: 1_300,
            signature_hex: String::new(),
        };
        review.signature_hex =
            hex::encode(signer.sign(&review.signing_payload().unwrap()).as_ref());
        store
            .install_first_pin_with_offline_review(&review, &epoch, 1_010)
            .await
            .unwrap();
        (epoch, format!("{:x}", Sha256::digest(key)))
    }

    #[tokio::test]
    async fn reviewer_and_epoch_mismatch_cannot_send_or_write() {
        let dir = tempfile::tempdir().unwrap();
        let store = OutboxStore::open(&dir.path().join("reviewed.sqlite"))
            .await
            .unwrap();
        let (epoch, reviewer) = fixture(&store).await;
        let lookups = Cell::new(0);
        let sends = Cell::new(0);
        let bad = run_reviewed_heartbeat_once(
            &store,
            epoch.device_id,
            &"0".repeat(64),
            1_000,
            30,
            |_| {
                lookups.set(lookups.get() + 1);
                async { Ok(CredentialEpochDisposition::ObservedOnly(epoch.clone())) }
            },
            |_| {
                sends.set(sends.get() + 1);
                async { Ok(DeliveryDisposition::Accepted) }
            },
        )
        .await;
        assert!(matches!(
            bad,
            Err(HeartbeatDriverError::Store(StoreError::HeartbeatConflict))
        ));
        assert_eq!(lookups.get(), 0);
        let mut wrong = epoch.clone();
        wrong.credential_epoch_id = Uuid::now_v7();
        let bad = run_reviewed_heartbeat_once(
            &store,
            epoch.device_id,
            &reviewer,
            1_000,
            30,
            |_| async { Ok(CredentialEpochDisposition::ObservedOnly(wrong)) },
            |_| {
                sends.set(sends.get() + 1);
                async { Ok(DeliveryDisposition::Accepted) }
            },
        )
        .await;
        assert!(matches!(
            bad,
            Err(HeartbeatDriverError::IdentityNotVerified)
        ));
        assert_eq!(sends.get(), 0);
        assert_eq!(
            store
                .load_heartbeat_schedule_recovery(epoch.device_id)
                .await
                .unwrap()
                .generation,
            0
        );
    }

    #[tokio::test]
    async fn pending_before_send_and_uncertain_ack_stays_held_across_restart() {
        let dir = tempfile::tempdir().unwrap();
        let path = dir.path().join("reviewed.sqlite");
        let store = OutboxStore::open(&path).await.unwrap();
        let (epoch, reviewer) = fixture(&store).await;
        let request = Cell::new(Uuid::nil());
        let result = run_reviewed_heartbeat_once(
            &store,
            epoch.device_id,
            &reviewer,
            1_000,
            30,
            |_| async { Ok(CredentialEpochDisposition::ObservedOnly(epoch.clone())) },
            |id| {
                let store = &store;
                let request = &request;
                let device_id = epoch.device_id;
                async move {
                    request.set(id);
                    let saved = store
                        .load_heartbeat_schedule_recovery(device_id)
                        .await
                        .unwrap();
                    assert_eq!(saved.generation, 1);
                    assert_eq!(saved.checkpoint.unwrap().pending_request_id, Some(id));
                    Err(TransportError::InvalidAcknowledgement)
                }
            },
        )
        .await;
        assert!(matches!(result, Err(HeartbeatDriverError::Transport(_))));
        store.close().await;
        let store = OutboxStore::open(&path).await.unwrap();
        let saved = store
            .load_heartbeat_schedule_recovery(epoch.device_id)
            .await
            .unwrap();
        assert_eq!(saved.generation, 2);
        let checkpoint = saved.checkpoint.unwrap();
        assert_eq!(checkpoint.pending_request_id, Some(request.get()));
        assert_eq!(checkpoint.halted, Some(HeartbeatHalt::Quarantine));
        let again = run_reviewed_heartbeat_once(
            &store,
            epoch.device_id,
            &reviewer,
            100_000,
            30,
            |_| async { panic!("halted state must not perform GET") },
            |_| async { panic!("halted state must not send") },
        )
        .await
        .unwrap();
        assert_eq!(
            again,
            HeartbeatAttemptOutcome::Halted(HeartbeatHalt::Quarantine)
        );
    }

    #[tokio::test]
    async fn concurrent_checkpoint_change_during_epoch_lookup_denies_stale_send() {
        let dir = tempfile::tempdir().unwrap();
        let store = OutboxStore::open(&dir.path().join("reviewed.sqlite"))
            .await
            .unwrap();
        let (epoch, reviewer) = fixture(&store).await;
        let pin = store
            .load_reviewed_heartbeat_pin(epoch.device_id, &reviewer)
            .await
            .unwrap();
        let competing_id = Uuid::now_v7();
        let result = run_reviewed_heartbeat_once(
            &store,
            epoch.device_id,
            &reviewer,
            1_000,
            30,
            |_| async {
                let mut competing = HeartbeatCheckpoint::initial(epoch.device_id).unwrap();
                competing.begin(true, 1_000, 30, competing_id).unwrap();
                store
                    .save_reviewed_heartbeat_checkpoint(&competing, 0, &pin, &reviewer)
                    .await
                    .unwrap();
                Ok(CredentialEpochDisposition::ObservedOnly(epoch.clone()))
            },
            |_| async { panic!("stale generation must not send") },
        )
        .await;
        assert!(matches!(
            result,
            Err(HeartbeatDriverError::Store(StoreError::HeartbeatConflict))
        ));
        let saved = store
            .load_heartbeat_schedule_recovery(epoch.device_id)
            .await
            .unwrap();
        assert_eq!(saved.generation, 1);
        assert_eq!(
            saved.checkpoint.unwrap().pending_request_id,
            Some(competing_id)
        );
    }
}
