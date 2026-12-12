//! AGT-03 opt-in (NOT service-wired) HTTPS/mTLS adapter.
//! No local plaintext fallback, no arbitrary redirect/proxy, and no ACK
//! unless the signed-in server response names EXACTLY every sent sequence.
//! The *server* must additionally bind Caddy-verified mTLS fingerprint to
//! an active PostgreSQL device; this module cannot grant that trust.
use crate::heartbeat_runtime::{
    HeartbeatAttemptOutcome, HeartbeatDriverError, HeartbeatSessionEnd, HeartbeatSessionReport,
    local_restart_delay, run_bounded_heartbeat_session, run_bounded_heartbeat_session_after,
    run_local_development_once, run_reviewed_heartbeat_once,
};
use crate::store::{OutboxStore, PendingEvent, PendingInventory, PreparedBatch, StoreError};
use reqwest::header::{CONTENT_TYPE, RETRY_AFTER};
use rustls_pki_types::{CertificateDer, pem::PemObject};
use serde::{Deserialize, Serialize};
use std::{collections::HashSet, time::Duration};
use thiserror::Error;
use uuid::Uuid;

const AGENT_ORIGIN: &str = "https://agent.lanveriq.internal";
const MAX_RESPONSE_BYTES: usize = 4096;
const MAX_BATCH_BYTES: usize = 512 * 1024;
const MAX_BATCH_EVENTS: usize = 100;
const MAX_RETRY_AFTER_SECONDS: u64 = 300;

#[derive(Debug, Error)]
pub enum TransportError {
    #[error("only the approved HTTPS Agent hostname on port 443 is permitted")]
    InvalidOrigin,
    #[error("valid nonempty trusted server CA and client certificate/private key are required")]
    InvalidTlsMaterial,
    #[error("TLS client could not be built")]
    Tls(#[source] reqwest::Error),
    #[error("request failed; local outbox has not been acknowledged")]
    Network(#[source] reqwest::Error),
    #[error("response exceeded the bounded protocol size")]
    OversizedResponse,
    #[error("invalid or incomplete signed-in server ACK; local outbox retained")]
    InvalidAcknowledgement,
    #[error("invalid outbound event envelope")]
    InvalidEvent,
    #[error("invalid typed inventory payload or device identity")]
    InvalidInventory,
    #[error("local SQLite operation failed")]
    Store(#[from] StoreError),
    #[error("event envelope could not be serialized")]
    Json(#[from] serde_json::Error),
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum DeliveryDisposition {
    Accepted,
    Retry { after: Duration },
    PauseIdentity,
    Quarantine,
}

#[derive(Debug, Serialize)]
pub struct EventBatch {
    schema_version: u32,
    batch_id: Uuid,
    device_id: Uuid,
    events: Vec<EventWire>,
}

#[derive(Debug, Serialize)]
pub struct EventWire {
    event_id: Uuid,
    device_sequence: i64,
    schema_version: u32,
    source: &'static str,
    event_type: &'static str,
    policy_version: i64,
    occurred_at: String,
    payload: serde_json::Value,
}

/// Batch A2: one device activation attempt against the separately gated
/// Spring POST route. This carries only a correlation UUID; it never conveys
/// authorization, enrollment tokens, CSR private keys or real device data.
#[derive(Debug, Serialize)]
pub struct ActivationRequest {
    pub schema_version: u32,
    pub device_id: Uuid,
    pub agent_version: String,
    pub request_id: Uuid,
}

impl ActivationRequest {
    /// Synthetic-only constructor; the running Agent does not call this.
    pub fn synthetic(device_id: Uuid) -> Self {
        Self {
            schema_version: 1,
            device_id,
            agent_version: "0.1.0".into(),
            request_id: Uuid::now_v7(),
        }
    }

    fn is_valid(&self) -> bool {
        let bytes = self.agent_version.as_bytes();
        self.schema_version == 1
            && !self.device_id.is_nil()
            && !self.request_id.is_nil()
            && !bytes.is_empty()
            && bytes.len() <= 64
            && bytes[0].is_ascii_alphanumeric()
            && bytes[1..]
                .iter()
                .all(|c| c.is_ascii_alphanumeric() || matches!(*c, b'.' | b'_' | b'-'))
    }
}

/// The exact five-field Spring activation receipt, decoded fail-closed.
#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
struct ActivationAck {
    schema_version: u32,
    device_id: Uuid,
    enrollment_state: String,
    server_time: String,
    request_id: Uuid,
}

/// Returns Accepted only for a 200 receipt bound to this device and attempt.
/// A raw 200, unrelated UUID or success-shaped response is never approval.
pub fn classify_activation_response(
    status: u16,
    body: &[u8],
    expected_device_id: Uuid,
    expected_request_id: Uuid,
    retry_after: Option<&str>,
) -> Result<DeliveryDisposition, TransportError> {
    if expected_device_id.is_nil() || expected_request_id.is_nil() {
        return Err(TransportError::InvalidEvent);
    }
    if status != 200 {
        return Ok(classify_error_status(status, retry_after));
    }
    if body.len() > MAX_RESPONSE_BYTES {
        return Err(TransportError::OversizedResponse);
    }
    let ack: ActivationAck =
        serde_json::from_slice(body).map_err(|_| TransportError::InvalidAcknowledgement)?;
    if ack.schema_version != 1
        || ack.device_id != expected_device_id
        || ack.request_id != expected_request_id
        || ack.enrollment_state != "active"
        || !is_utc_instant_shape(&ack.server_time)
    {
        return Err(TransportError::InvalidAcknowledgement);
    }
    Ok(DeliveryDisposition::Accepted)
}

/// Batch A: strict positive envelope for one explicit heartbeat attempt.
/// The server must echo the request UUID provided in the outbound envelope.
/// Heartbeats are still NOT scheduled by the Agent service binary.
#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
struct HeartbeatAck {
    server_time: String,
    request_id: Uuid,
}

/// Pure fail-closed check. Never interpret a malformed 200 response as an ACK.
pub fn classify_heartbeat_response(
    status: u16,
    body: &[u8],
    expected_request_id: Uuid,
    retry_after: Option<&str>,
) -> Result<DeliveryDisposition, TransportError> {
    if expected_request_id.is_nil() {
        return Err(TransportError::InvalidEvent);
    }
    if status != 200 {
        return Ok(classify_error_status(status, retry_after));
    }
    if body.len() > MAX_RESPONSE_BYTES {
        return Err(TransportError::OversizedResponse);
    }
    let ack: HeartbeatAck =
        serde_json::from_slice(body).map_err(|_| TransportError::InvalidAcknowledgement)?;
    if ack.request_id != expected_request_id || !is_utc_instant_shape(&ack.server_time) {
        return Err(TransportError::InvalidAcknowledgement);
    }
    Ok(DeliveryDisposition::Accepted)
}

/// Strict type for one CURRENT-credential mTLS read of the committed request
/// ledger. The verified positive is proof of durable ID membership, not of a
/// new heartbeat POST or an original response timestamp.
#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
struct HeartbeatLookupReceipt {
    schema_version: u32,
    device_id: Uuid,
    request_id: Uuid,
    committed: bool,
    server_time: String,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum HeartbeatLookupDisposition {
    Committed,
    /// 404 and transient errors cannot prove a request was never committed.
    Unresolved,
    PauseIdentity,
    Quarantine,
}

/// A missing row is never permission to retry or mint a new request UUID.
pub fn classify_heartbeat_lookup_response(
    status: u16,
    body: &[u8],
    device_id: Uuid,
    request_id: Uuid,
) -> Result<HeartbeatLookupDisposition, TransportError> {
    if device_id.is_nil() || request_id.is_nil() {
        return Err(TransportError::InvalidEvent);
    }
    match status {
        200 => {
            if body.len() > MAX_RESPONSE_BYTES {
                return Err(TransportError::OversizedResponse);
            }
            let receipt: HeartbeatLookupReceipt =
                serde_json::from_slice(body).map_err(|_| TransportError::InvalidAcknowledgement)?;
            if receipt.schema_version != 1
                || receipt.device_id != device_id
                || receipt.request_id != request_id
                || !receipt.committed
                || !is_utc_instant_shape(&receipt.server_time)
            {
                return Err(TransportError::InvalidAcknowledgement);
            }
            Ok(HeartbeatLookupDisposition::Committed)
        }
        404 | 429 | 500..=599 => Ok(HeartbeatLookupDisposition::Unresolved),
        401 | 403 => Ok(HeartbeatLookupDisposition::PauseIdentity),
        _ => Ok(HeartbeatLookupDisposition::Quarantine),
    }
}

/// Read-only CURRENT certificate observation; not a signed authorization
/// token or permission to initialize SQLite pin or resend any old request.
#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
struct CredentialEpochReceipt {
    schema_version: u32,
    device_id: Uuid,
    credential_epoch_id: Uuid,
    client_cert_sha256_fingerprint: String,
    server_time: String,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct CurrentCredentialEpoch {
    pub device_id: Uuid,
    pub credential_epoch_id: Uuid,
    pub cert_sha256_fingerprint: String,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum CredentialEpochDisposition {
    ObservedOnly(CurrentCredentialEpoch),
    Unresolved,
    PauseIdentity,
    Quarantine,
}

/// Local MVP observation only: no transport handle, store, ACK or trust grant.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum LocalConnectionOutcome {
    Observed,
    Rejected,
    Timeout,
    Unreachable,
}

/// Explicitly approved CA DER fingerprint, exactly one certificate. This is a
/// consistency check against an independently reviewed pin, not CA approval.
pub(crate) fn local_probe_ca_matches(ca_pem: &[u8], approved_ca_sha256: &str) -> bool {
    if approved_ca_sha256.len() != 64 || ca_pem.len() > 256 * 1024 {
        return false;
    }
    let mut certs = CertificateDer::pem_slice_iter(ca_pem);
    let Some(Ok(cert)) = certs.next() else {
        return false;
    };
    certs.next().is_none()
        && format!("{:x}", sha2::Sha256::digest(cert.as_ref())) == approved_ca_sha256
}

/// One manual, fixed-loopback GET to the existing credential-epoch endpoint.
/// The TLS hostname remains unchanged; no DNS, proxies, redirects, retry,
/// client identity disclosure in output, enrollment, or database writes here.
/// Only the owner-approved local development caller may supply test material.
pub async fn probe_local_connection(
    origin: &str,
    ca_pem: &[u8],
    approved_ca_sha256: &str,
    identity_pem: &[u8],
    device_id: Uuid,
) -> LocalConnectionOutcome {
    if origin != AGENT_ORIGIN
        || device_id.is_nil()
        || identity_pem.len() > 256 * 1024
        || !local_probe_ca_matches(ca_pem, approved_ca_sha256)
    {
        return LocalConnectionOutcome::Rejected;
    }
    let Ok(transport) = AgentTlsTransport::build(origin, ca_pem, identity_pem, true) else {
        return LocalConnectionOutcome::Rejected;
    };
    match tokio::time::timeout(
        Duration::from_secs(12),
        transport.observe_current_credential_epoch(device_id),
    )
    .await
    {
        Ok(Ok(CredentialEpochDisposition::ObservedOnly(_))) => LocalConnectionOutcome::Observed,
        Err(_) => LocalConnectionOutcome::Timeout,
        Ok(Err(TransportError::Network(error))) if error.is_timeout() => {
            LocalConnectionOutcome::Timeout
        }
        Ok(Err(TransportError::Network(_))) => LocalConnectionOutcome::Unreachable,
        _ => LocalConnectionOutcome::Rejected,
    }
}

/// Candidate local-only one-shot authorization inputs. The caller must
/// independently obtain both approved digests and explicit per-attempt
/// consent. Digest equality is NOT proof of organizational key custody.
/// No CLI, service, timer, enrollment or trust installation uses this API.
#[derive(Clone, Copy)]
pub struct LocalHeartbeatApproval<'a> {
    pub approved_ca_sha256: &'a str,
    pub approved_reviewer_sha256: &'a str,
}

/// Explicit local-development candidate; not a production sender. Reuses
/// the fixed loopback TLS1.3/no-retry transport for both the current epoch
/// GET and exactly one POST. The caller must supply truthful, authorized
/// heartbeat fields; this function does not collect or invent telemetry.
pub async fn send_local_reviewed_heartbeat_once(
    store: &OutboxStore,
    approval: Option<LocalHeartbeatApproval<'_>>,
    ca_pem: &[u8],
    identity_pem: &[u8],
    mut heartbeat: Heartbeat,
) -> Result<HeartbeatAttemptOutcome, HeartbeatDriverError> {
    let Some(approval) = approval else {
        return Ok(HeartbeatAttemptOutcome::Disabled);
    };
    if heartbeat.device_id.is_nil()
        || identity_pem.len() > 256 * 1024
        || !local_probe_ca_matches(ca_pem, approval.approved_ca_sha256)
    {
        return Err(TransportError::InvalidTlsMaterial.into());
    }
    let transport = AgentTlsTransport::build(AGENT_ORIGIN, ca_pem, identity_pem, true)?;
    let now = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map_err(|_| HeartbeatDriverError::IdentityNotVerified)?
        .as_secs();
    let client = &transport;
    run_reviewed_heartbeat_once(
        store,
        heartbeat.device_id,
        approval.approved_reviewer_sha256,
        now,
        30,
        |id| client.observe_current_credential_epoch(id),
        |id| {
            heartbeat.request_id = id;
            async move { client.send_heartbeat(&heartbeat).await }
        },
    )
    .await
}

/// Explicit foreground development session candidate. The owner must consent
/// to at most twelve attempts on this same device, with at least 30 seconds
/// after each exact ACK. No implicit reconnect, recovery or service startup.
/// The trusted caller supplies fresh, truthful, already authorized fields;
/// the session neither collects host data nor manufactures reviewer approval.
pub async fn run_local_reviewed_heartbeat_session<F, Fut, S>(
    store: &OutboxStore,
    approval: Option<LocalHeartbeatApproval<'_>>,
    ca_pem: &[u8],
    identity_pem: &[u8],
    device_id: Uuid,
    mut build_heartbeat: F,
    stop: S,
) -> Result<HeartbeatSessionReport, HeartbeatDriverError>
where
    F: FnMut() -> Fut,
    Fut: std::future::Future<Output = Result<Heartbeat, HeartbeatDriverError>>,
    S: std::future::Future<Output = ()>,
{
    let Some(approval) = approval else {
        return Ok(HeartbeatSessionReport {
            accepted: 0,
            end: HeartbeatSessionEnd::Disabled,
        });
    };
    if device_id.is_nil()
        || identity_pem.len() > 256 * 1024
        || !local_probe_ca_matches(ca_pem, approval.approved_ca_sha256)
    {
        return Err(TransportError::InvalidTlsMaterial.into());
    }
    store
        .load_reviewed_heartbeat_pin(device_id, approval.approved_reviewer_sha256)
        .await?;
    run_bounded_heartbeat_session(
        || {
            let fields = build_heartbeat();
            async move {
                let heartbeat = fields.await?;
                if heartbeat.device_id != device_id {
                    return Err(TransportError::InvalidEvent.into());
                }
                send_local_reviewed_heartbeat_once(
                    store,
                    Some(approval),
                    ca_pem,
                    identity_pem,
                    heartbeat,
                )
                .await
            }
        },
        stop,
        Duration::from_secs(30),
        12,
    )
    .await
}

/// Plan A: one explicitly authorized, nonrelease, owner-local foreground
/// session, fixed loopback only. The approved CA digest is not obtained
/// from the network. The registered TLS leaf and PG18 current epoch bind
/// the separate durable development history; this never creates a formal
/// reviewer key or trust pin. Caller must verify owner custody and consent.
pub async fn run_local_development_heartbeat_session<S>(
    store: &OutboxStore,
    approved_ca_sha256: Option<&str>,
    ca_pem: &[u8],
    identity_pem: &[u8],
    device_id: Uuid,
    policy_version: i64,
    stop: S,
) -> Result<HeartbeatSessionReport, HeartbeatDriverError>
where
    S: std::future::Future<Output = ()>,
{
    run_local_development_heartbeat_session_observed(
        store,
        approved_ca_sha256,
        ca_pem,
        identity_pem,
        device_id,
        policy_version,
        (stop, || {}, |_: &str| Ok(None)),
    )
    .await
}

/// Explicit source injection for the existing approved foreground session.
/// The caller owns approval for the supplied values; no automatic sampler.
pub async fn run_local_development_heartbeat_session_with_metrics<S, M>(
    store: &OutboxStore,
    approved_ca_sha256: Option<&str>,
    ca_pem: &[u8],
    identity_pem: &[u8],
    device_id: Uuid,
    policy_version: i64,
    control: (S, M),
) -> Result<HeartbeatSessionReport, HeartbeatDriverError>
where
    S: std::future::Future<Output = ()>,
    M: FnMut(&str) -> Result<Option<HostMetricSample>, TransportError>,
{
    let (stop, source) = control;
    run_local_development_heartbeat_session_observed(
        store,
        approved_ca_sha256,
        ca_pem,
        identity_pem,
        device_id,
        policy_version,
        (stop, || {}, source),
    )
    .await
}

/// Observation follows the exact ACK and durable checkpoint commit.
pub(crate) async fn run_local_development_heartbeat_session_observed<S, F, M>(
    store: &OutboxStore,
    approved_ca_sha256: Option<&str>,
    ca_pem: &[u8],
    identity_pem: &[u8],
    device_id: Uuid,
    policy_version: i64,
    control: (S, F, M),
) -> Result<HeartbeatSessionReport, HeartbeatDriverError>
where
    S: std::future::Future<Output = ()>,
    F: Fn(),
    M: FnMut(&str) -> Result<Option<HostMetricSample>, TransportError>,
{
    let (stop, observed, source) = control;
    let Some(ca_sha256) = approved_ca_sha256 else {
        return Ok(HeartbeatSessionReport {
            accepted: 0,
            end: HeartbeatSessionEnd::Disabled,
        });
    };
    if device_id.is_nil()
        || identity_pem.len() > 256 * 1024
        || !local_probe_ca_matches(ca_pem, ca_sha256)
    {
        return Err(TransportError::InvalidTlsMaterial.into());
    }
    let prior = store
        .load_local_development_heartbeat(device_id, ca_sha256)
        .await?;
    let now = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map_err(|_| HeartbeatDriverError::IdentityNotVerified)?
        .as_secs();
    let initial_delay =
        local_restart_delay(prior.as_ref().map(|(_, checkpoint, _)| checkpoint), now)?;
    let transport = AgentTlsTransport::build(AGENT_ORIGIN, ca_pem, identity_pem, true)?;
    let client = &transport;
    let metric_source = std::cell::RefCell::new(source);
    run_bounded_heartbeat_session_after(
        || async {
            let mut heartbeat = store
                .local_idle_heartbeat(device_id, policy_version)
                .await?;
            let now = std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .map_err(|_| HeartbeatDriverError::IdentityNotVerified)?
                .as_secs();
            let outcome = run_local_development_once(
                store,
                device_id,
                ca_sha256,
                now,
                |id| client.observe_current_credential_epoch(id),
                |id| {
                    heartbeat.request_id = id;
                    // Only after current epoch and durable pending CAS.
                    // Use this attempt's UTC timestamp as the start of the
                    // observation; no independent wall-clock trust.
                    let metrics = metric_source.borrow_mut()(&heartbeat.sent_at);
                    async move {
                        heartbeat.host_metrics = metrics?;
                        client.send_heartbeat(&heartbeat).await
                    }
                },
            )
            .await?;
            if outcome == HeartbeatAttemptOutcome::Accepted {
                observed();
            }
            Ok(outcome)
        },
        async {
            tokio::select! {
                _ = stop => {},
                _ = tokio::time::sleep(Duration::from_secs(600)) => {},
            }
        },
        Duration::from_secs(30),
        12,
        initial_delay,
    )
    .await
}

#[cfg(test)]
mod local_connection_tests {
    use super::*;

    #[tokio::test]
    async fn session_without_approval_never_builds_telemetry_or_transport() {
        let dir = tempfile::tempdir().unwrap();
        let store = OutboxStore::open(&dir.path().join("disabled.sqlite"))
            .await
            .unwrap();
        let report = run_local_reviewed_heartbeat_session(
            &store,
            None,
            b"bad-ca",
            b"bad-identity",
            Uuid::nil(),
            || async { panic!("disabled session must not build telemetry") },
            std::future::pending(),
        )
        .await
        .unwrap();
        assert_eq!(report.accepted, 0);
        assert_eq!(report.end, HeartbeatSessionEnd::Disabled);
    }

    #[tokio::test]
    async fn disabled_metric_session_never_invokes_source() {
        let dir = tempfile::tempdir().unwrap();
        let store = OutboxStore::open(&dir.path().join("disabled.sqlite"))
            .await
            .unwrap();
        let report = run_local_development_heartbeat_session_with_metrics(
            &store,
            None,
            b"invalid",
            b"invalid",
            Uuid::nil(),
            1,
            (std::future::pending(), |_: &str| panic!("disabled source")),
        )
        .await
        .unwrap();
        assert_eq!(report.accepted, 0);
        assert_eq!(report.end, HeartbeatSessionEnd::Disabled);
    }

    #[tokio::test]
    async fn heartbeat_without_explicit_approval_never_opens_transport() {
        let dir = tempfile::tempdir().unwrap();
        let store = OutboxStore::open(&dir.path().join("disabled.sqlite"))
            .await
            .unwrap();
        let id = Uuid::now_v7();
        let outcome = send_local_reviewed_heartbeat_once(
            &store,
            None,
            b"bad-ca",
            b"bad-identity",
            Heartbeat::synthetic(id, "2026-11-30T00:00:00Z".into()),
        )
        .await
        .unwrap();
        assert_eq!(outcome, HeartbeatAttemptOutcome::Disabled);
        assert_eq!(
            store
                .load_heartbeat_schedule_recovery(id)
                .await
                .unwrap()
                .generation,
            0
        );
    }

    #[tokio::test]
    async fn unapproved_inputs_never_reach_network() {
        for origin in [
            "http://agent.lanveriq.internal",
            "https://wrong.lanveriq.internal",
            "https://agent.lanveriq.internal:443",
            AGENT_ORIGIN,
        ] {
            assert_eq!(
                probe_local_connection(
                    origin,
                    b"bad-ca",
                    &"0".repeat(64),
                    b"bad-key",
                    Uuid::now_v7(),
                )
                .await,
                LocalConnectionOutcome::Rejected
            );
        }
    }
}

/// Pure response classifier, not an HTTP call. A mismatched/extra field,
/// unknown epoch or inconsistent fingerprint can never become identity.
/// HTTP 404/429/5xx are unresolved, not permission to create a new pin.
pub fn classify_credential_epoch_response(
    status: u16,
    body: &[u8],
    expected_device_id: Uuid,
    expected_fingerprint: &str,
) -> Result<CredentialEpochDisposition, TransportError> {
    if expected_device_id.is_nil()
        || expected_fingerprint.len() != 64
        || !expected_fingerprint
            .bytes()
            .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
    {
        return Err(TransportError::InvalidEvent);
    }
    match status {
        200 => {
            if body.len() > MAX_RESPONSE_BYTES {
                return Err(TransportError::OversizedResponse);
            }
            let reply: CredentialEpochReceipt =
                serde_json::from_slice(body).map_err(|_| TransportError::InvalidAcknowledgement)?;
            if reply.schema_version != 1
                || reply.device_id != expected_device_id
                || reply.credential_epoch_id.is_nil()
                || reply.credential_epoch_id.as_bytes()[6] >> 4 != 7
                || reply.client_cert_sha256_fingerprint != expected_fingerprint
                || !is_utc_instant_shape(&reply.server_time)
            {
                return Err(TransportError::InvalidAcknowledgement);
            }
            Ok(CredentialEpochDisposition::ObservedOnly(
                CurrentCredentialEpoch {
                    device_id: reply.device_id,
                    credential_epoch_id: reply.credential_epoch_id,
                    cert_sha256_fingerprint: reply.client_cert_sha256_fingerprint,
                },
            ))
        }
        401 | 403 => Ok(CredentialEpochDisposition::PauseIdentity),
        404 | 429 | 500..=599 => Ok(CredentialEpochDisposition::Unresolved),
        _ => Ok(CredentialEpochDisposition::Quarantine),
    }
}

/// UTC ISO-8601 shape only. Server/database time is authoritative; do not
/// interpret a client-parsed string as evidence about device online status.
fn is_utc_instant_shape(value: &str) -> bool {
    let bytes = value.as_bytes();
    if bytes.len() < 20 || bytes.len() > 40 || !value.ends_with('Z') {
        return false;
    }
    for (index, expected) in [(4, b'-'), (7, b'-'), (10, b'T'), (13, b':'), (16, b':')] {
        if bytes[index] != expected {
            return false;
        }
    }
    for (begin, end) in [(0, 4), (5, 7), (8, 10), (11, 13), (14, 16), (17, 19)] {
        if !bytes[begin..end].iter().all(u8::is_ascii_digit) {
            return false;
        }
    }
    let fraction = &bytes[19..bytes.len() - 1];
    fraction.is_empty()
        || (fraction.len() >= 2
            && fraction[0] == b'.'
            && fraction[1..].iter().all(u8::is_ascii_digit))
}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
struct EventAck {
    schema_version: u32,
    accepted_sequences: Vec<i64>,
    server_time: String,
    request_id: Uuid,
}

/// Exact internal Spring V0.1 inventory receipt, not an event-batch ACK.
#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
struct InventoryAck {
    schema_version: u32,
    device_id: Uuid,
    snapshot_id: Uuid,
    inventory_revision: i64,
    outcome: InventoryOutcome,
    server_time: String,
}

#[derive(Debug, Deserialize)]
#[serde(rename_all = "snake_case")]
enum InventoryOutcome {
    Applied,
    Duplicate,
    StaleIgnored,
}

/// Optional, bounded host summary, not an inventory snapshot or activity event.
/// Missing observations remain absent. Whole-percent CPU avoids float/NaN
/// coercion and keeps the wire type independent of the platform sampler.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct HostMetricSample {
    pub sampled_at: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub cpu_usage_percent: Option<u8>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub memory_used_bytes: Option<u64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub uptime_seconds: Option<u64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub system_volume_free_bytes: Option<u64>,
}

impl HostMetricSample {
    pub(crate) fn valid(&self) -> bool {
        is_utc_instant_shape(&self.sampled_at)
            && self.cpu_usage_percent.is_none_or(|value| value <= 100)
            && [
                self.memory_used_bytes,
                self.uptime_seconds,
                self.system_volume_free_bytes,
            ]
            .into_iter()
            .flatten()
            .all(|value| value <= i64::MAX as u64)
            && (self.cpu_usage_percent.is_some()
                || self.memory_used_bytes.is_some()
                || self.uptime_seconds.is_some()
                || self.system_volume_free_bytes.is_some())
    }
}

/// V0.1 heartbeat fields. This explicit type is deliberately NOT generated
/// from arbitrary hardware collection; call only after device activation.
#[derive(Debug, Serialize)]
pub struct Heartbeat {
    pub schema_version: u32,
    pub device_id: Uuid,
    /// Unique ID for this attempt, generated locally and echoed after commit.
    pub request_id: Uuid,
    pub sent_at: String,
    pub agent_version: String,
    pub policy_version: i64,
    pub status: &'static str,
    pub capabilities: std::collections::BTreeMap<String, String>,
    pub queue_count: i64,
    pub queue_bytes: i64,
    pub oldest_pending_at: Option<String>,
    pub last_successful_upload_at: Option<String>,
    pub dropped_count: i64,
    pub integrity_degraded: bool,
    pub collection_errors: Vec<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub host_metrics: Option<HostMetricSample>,
}

impl Heartbeat {
    /// Synthetic test status only; no claim that hardware is supported.
    pub fn synthetic(device_id: Uuid, sent_at: String) -> Self {
        Self {
            schema_version: 1,
            device_id,
            request_id: Uuid::now_v7(),
            sent_at,
            agent_version: "0.1.0".into(),
            policy_version: 1,
            status: "running",
            capabilities: [
                ("hardware_inventory".into(), "not_collected".into()),
                ("app_activity".into(), "not_collected".into()),
            ]
            .into_iter()
            .collect(),
            queue_count: 0,
            queue_bytes: 0,
            oldest_pending_at: None,
            last_successful_upload_at: None,
            dropped_count: 0,
            integrity_degraded: false,
            collection_errors: Vec::new(),
            host_metrics: None,
        }
    }
}

impl EventBatch {
    pub fn from_pending(
        device_id: Uuid,
        batch_id: Uuid,
        pending: &[PendingEvent],
    ) -> Result<Self, TransportError> {
        Self::from_pending_kind(device_id, batch_id, pending, false)
    }

    fn from_pending_kind(
        device_id: Uuid,
        batch_id: Uuid,
        pending: &[PendingEvent],
        operational: bool,
    ) -> Result<Self, TransportError> {
        if device_id.is_nil()
            || batch_id.is_nil()
            || pending.is_empty()
            || pending.len() > MAX_BATCH_EVENTS
        {
            return Err(TransportError::InvalidEvent);
        }
        let mut seen = HashSet::with_capacity(pending.len());
        let mut previous = 0;
        let mut events = Vec::with_capacity(pending.len());
        for event in pending {
            if event.sequence <= previous
                || !seen.insert(event.sequence)
                || event.policy_version < 1
            {
                return Err(TransportError::InvalidEvent);
            }
            previous = event.sequence;
            if format!("{:x}", sha2::Sha256::digest(event.payload_json.as_bytes()))
                != event.content_digest
            {
                return Err(TransportError::InvalidEvent);
            }
            let payload: serde_json::Value = serde_json::from_str(&event.payload_json)?;
            if !payload.is_object()
                || event.occurred_at_utc.len() < 20
                || !event.occurred_at_utc.ends_with('Z')
            {
                return Err(TransportError::InvalidEvent);
            }
            if event.event_id.is_nil() {
                return Err(TransportError::InvalidEvent);
            }
            if operational
                && (payload.as_object().is_none_or(|object| object.len() != 4)
                    || payload["affected_source"] != "agent_transport"
                    || payload["reason"] != "quota_exceeded"
                    || !payload["range_start"]
                        .as_str()
                        .is_some_and(is_utc_instant_shape)
                    || !payload["range_end"]
                        .as_str()
                        .is_some_and(is_utc_instant_shape)
                    || payload["range_start"].as_str() > payload["range_end"].as_str())
            {
                return Err(TransportError::InvalidEvent);
            }
            events.push(EventWire {
                event_id: event.event_id,
                device_sequence: event.sequence,
                schema_version: 1,
                source: if operational {
                    "agent_transport"
                } else {
                    "synthetic_test"
                },
                event_type: if operational {
                    "collection_gap"
                } else {
                    "protocol_fixture"
                },
                policy_version: event.policy_version,
                occurred_at: event.occurred_at_utc.clone(),
                payload,
            });
        }
        let batch = Self {
            schema_version: 1,
            batch_id,
            device_id,
            events,
        };
        if serde_json::to_vec(&batch)?.len() > MAX_BATCH_BYTES {
            return Err(TransportError::InvalidEvent);
        }
        Ok(batch)
    }

    pub fn sequences(&self) -> Vec<i64> {
        self.events
            .iter()
            .map(|event| event.device_sequence)
            .collect()
    }
}

use sha2::Digest;

/// Validates a complete all-or-nothing ACK. Never accept a partial,
/// duplicate, invented or version-mismatched server response.
pub fn classify_batch_response(
    status: u16,
    response: &[u8],
    expected: &[i64],
    retry_after: Option<&str>,
) -> Result<DeliveryDisposition, TransportError> {
    if expected.is_empty()
        || expected.len() > MAX_BATCH_EVENTS
        || expected.iter().any(|s| *s <= 0)
        || expected.iter().copied().collect::<HashSet<_>>().len() != expected.len()
    {
        return Err(TransportError::InvalidEvent);
    }
    if status != 200 {
        return Ok(classify_error_status(status, retry_after));
    }
    if response.len() > MAX_RESPONSE_BYTES {
        return Err(TransportError::OversizedResponse);
    }
    let ack: EventAck =
        serde_json::from_slice(response).map_err(|_| TransportError::InvalidAcknowledgement)?;
    if ack.schema_version != 1
        || !is_utc_instant_shape(&ack.server_time)
        || ack.request_id.is_nil()
        || ack.accepted_sequences.len() != expected.len()
        || ack
            .accepted_sequences
            .iter()
            .copied()
            .collect::<HashSet<_>>()
            != expected.iter().copied().collect::<HashSet<_>>()
    {
        return Err(TransportError::InvalidAcknowledgement);
    }
    Ok(DeliveryDisposition::Accepted)
}

/// Only an exact authenticated HTTP 200 receipt for the sent tuple is
/// eligible for removal from the local outbox. A stale_ignored response
/// refers to a newer server state and must not be treated as an exact ACK.
pub fn classify_inventory_response(
    status: u16,
    response: &[u8],
    device_id: Uuid,
    expected: &PendingInventory,
    retry_after: Option<&str>,
) -> Result<DeliveryDisposition, TransportError> {
    if device_id.is_nil()
        || expected.snapshot_id.is_nil()
        || expected.revision < 1
        || expected.body_json.is_empty()
        || expected.body_json.len() > 128 * 1024
    {
        return Err(TransportError::InvalidInventory);
    }
    if status != 200 {
        return Ok(classify_error_status(status, retry_after));
    }
    if response.len() > MAX_RESPONSE_BYTES {
        return Err(TransportError::OversizedResponse);
    }
    let ack: InventoryAck =
        serde_json::from_slice(response).map_err(|_| TransportError::InvalidAcknowledgement)?;
    if ack.schema_version != 1
        || ack.device_id != device_id
        || ack.snapshot_id.is_nil()
        || ack.inventory_revision < 1
        || ack.server_time.len() < 20
        || ack.server_time.len() > 40
        || !ack.server_time.ends_with('Z')
    {
        return Err(TransportError::InvalidAcknowledgement);
    }
    if matches!(ack.outcome, InventoryOutcome::StaleIgnored) {
        // Server reports a *newer current snapshot*, not the submitted ID.
        // Never delete or retry indefinitely without an operator reconciliation.
        return Ok(DeliveryDisposition::Quarantine);
    }
    if ack.snapshot_id != expected.snapshot_id || ack.inventory_revision != expected.revision {
        return Err(TransportError::InvalidAcknowledgement);
    }
    Ok(DeliveryDisposition::Accepted)
}

pub fn classify_error_status(status: u16, retry_after: Option<&str>) -> DeliveryDisposition {
    match status {
        401 | 403 => DeliveryDisposition::PauseIdentity,
        429 | 500..=599 => {
            let seconds = retry_after
                .and_then(|s| s.parse::<u64>().ok())
                .map(|s| s.clamp(1, MAX_RETRY_AFTER_SECONDS))
                .unwrap_or(30);
            DeliveryDisposition::Retry {
                after: Duration::from_secs(seconds),
            }
        }
        _ => DeliveryDisposition::Quarantine,
    }
}

/// Builder requires a specifically approved trust root and mTLS client key.
/// Caller is responsible for secure OS key custody and certificate activation.
/// PF-01 disposable loopback pairing only, never an Agent runtime capability.
/// The private key remains in the existing owner-private offline CSR bundle.
const ENROLL_ORIGIN: &str = "https://enroll.lanveriq.internal";

pub(crate) fn valid_pairing_token(token: &str) -> bool {
    // A canonical unpadded base64url encoding of 32 bytes has 43 symbols.
    // The final symbol has two zero pad bits, matching EnrollmentTokenCodec.
    token.len() == 43
        && token
            .bytes()
            .all(|c| c.is_ascii_alphanumeric() || c == b'-' || c == b'_')
        && b"AEIMQUYcgkosw048".contains(&token.as_bytes()[42])
}

#[derive(Debug, Error)]
pub enum PairingError {
    #[error("explicit isolated pairing approval, notice and public CSR required")]
    InvalidRequest,
    #[error("invalid dedicated enrollment TLS trust material")]
    InvalidTrust,
    #[error("pairing rejected; a new approved attempt is required")]
    Rejected,
    #[error("pairing result unconfirmed; do not automatically retry or replace the key")]
    Unconfirmed,
}

/// Only a server-created pending identity, not a certificate or activation.
#[derive(Debug, Serialize, Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
pub struct PendingPairingReceipt {
    schema_version: u32,
    pub device_id: Uuid,
    enrollment_state: String,
    pub server_time: String,
    pub request_id: Uuid,
}

pub(crate) fn parse_pairing_receipt(
    status: u16,
    bytes: &[u8],
) -> Result<PendingPairingReceipt, PairingError> {
    if status == 403 || status == 400 {
        return Err(PairingError::Rejected);
    }
    if status != 202 || bytes.len() > MAX_RESPONSE_BYTES {
        return Err(PairingError::Unconfirmed);
    }
    let receipt: PendingPairingReceipt =
        serde_json::from_slice(bytes).map_err(|_| PairingError::Unconfirmed)?;
    if receipt.schema_version != 1
        || receipt.device_id.get_version_num() != 7
        || receipt.enrollment_state != "pending_certificate"
        || receipt.request_id.is_nil()
        || !is_utc_instant_shape(&receipt.server_time)
    {
        return Err(PairingError::Unconfirmed);
    }
    Ok(receipt)
}

/// Dedicated non-mTLS first hop for disposable local acceptance only.
/// No system roots, ambient proxy, redirect, retry, external DNS or Agent identity.
/// A separate Caddy-to-Spring TLS client certificate remains mandatory on the backend.
pub struct SyntheticPairingTransport {
    client: reqwest::Client,
}

fn single_loopback_ca(ca_pem: &[u8]) -> Result<reqwest::Certificate, ()> {
    if ca_pem.is_empty() || ca_pem.len() > 16384 {
        return Err(());
    }
    // The Reqwest PEM constructor alone can accept a document with no
    // certificate entries. Require exactly one decoded certificate
    // before creating any CSR or private identity. Use the maintained
    // Rustls PEM reader and Reqwest/Rustls DER trust-anchor validation.
    let text = std::str::from_utf8(ca_pem).map_err(|_| ())?;
    let text = text.trim();
    if !text.starts_with("-----BEGIN CERTIFICATE-----")
        || !text.ends_with("-----END CERTIFICATE-----")
        || text.matches("-----BEGIN ").count() != 1
        || text.matches("-----END ").count() != 1
    {
        return Err(());
    }
    let mut certs = CertificateDer::pem_slice_iter(text.as_bytes());
    let der = certs.next().ok_or(())?.map_err(|_| ())?;
    if der.is_empty() || certs.next().is_some() {
        return Err(());
    }
    reqwest::Certificate::from_der(der.as_ref()).map_err(|_| ())
}

impl SyntheticPairingTransport {
    pub fn new(origin: &str, ca_pem: &[u8]) -> Result<Self, PairingError> {
        if origin != ENROLL_ORIGIN || ca_pem.is_empty() || ca_pem.len() > 16384 {
            return Err(PairingError::InvalidTrust);
        }
        let ca = single_loopback_ca(ca_pem).map_err(|_| PairingError::InvalidTrust)?;
        let client = reqwest::Client::builder()
            .tls_backend_rustls()
            .tls_certs_only([ca])
            .https_only(true)
            .redirect(reqwest::redirect::Policy::none())
            .no_proxy()
            .tls_version_min(reqwest::tls::Version::TLS_1_3)
            .tls_version_max(reqwest::tls::Version::TLS_1_3)
            .resolve(
                "enroll.lanveriq.internal",
                std::net::SocketAddr::from(([127, 0, 0, 1], 443)),
            )
            .retry(reqwest::retry::never())
            .connect_timeout(Duration::from_secs(5))
            .timeout(Duration::from_secs(12))
            .pool_max_idle_per_host(0)
            .build()
            .map_err(|_| PairingError::InvalidTrust)?;
        Ok(Self { client })
    }

    /// One deliberate submission. No persistence or automatic token replay.
    /// A lost response may already have consumed the token; preserve the
    /// original private bundle and reconcile with the administrator instead.
    pub async fn submit(
        self,
        approved: bool,
        token: &str,
        notice: i64,
        public_csr: &str,
    ) -> Result<PendingPairingReceipt, PairingError> {
        if !approved
            || notice < 1
            || !valid_pairing_token(token)
            || public_csr.len() > 16384
            || !public_csr.starts_with("-----BEGIN CERTIFICATE REQUEST-----")
            || !public_csr
                .trim_end()
                .ends_with("-----END CERTIFICATE REQUEST-----")
            || public_csr.contains("PRIVATE KEY")
            || std::env::consts::OS != "linux"
            || !matches!(std::env::consts::ARCH, "x86_64" | "aarch64")
        {
            return Err(PairingError::InvalidRequest);
        }
        let body = serde_json::to_vec(&serde_json::json!({
            "schema_version": 1, "token": token, "policy_notice_version": notice,
            "csr_pem": public_csr, "agent_version": env!("CARGO_PKG_VERSION"),
            "os": {"family":"linux", "arch":std::env::consts::ARCH},
            "capabilities": {}
        }))
        .map_err(|_| PairingError::InvalidRequest)?;
        if body.len() > 32768 {
            return Err(PairingError::InvalidRequest);
        }
        let mut response = self
            .client
            .post(format!("{ENROLL_ORIGIN}/api/v1/devices/enroll"))
            .header(CONTENT_TYPE, "application/json")
            .body(body)
            .send()
            .await
            .map_err(|_| PairingError::Unconfirmed)?;
        let status = response.status().as_u16();
        if status == 400 || status == 403 {
            return Err(PairingError::Rejected);
        }
        if status != 202
            || !response
                .headers()
                .get(CONTENT_TYPE)
                .and_then(|v| v.to_str().ok())
                .is_some_and(|v| v.starts_with("application/json"))
            || !response
                .headers()
                .get(reqwest::header::CACHE_CONTROL)
                .and_then(|v| v.to_str().ok())
                .is_some_and(|v| {
                    v.split(',')
                        .any(|p| p.trim().eq_ignore_ascii_case("no-store"))
                })
        {
            return Err(PairingError::Unconfirmed);
        }
        let mut bytes = Vec::new();
        while let Some(chunk) = response
            .chunk()
            .await
            .map_err(|_| PairingError::Unconfirmed)?
        {
            if bytes.len() + chunk.len() > MAX_RESPONSE_BYTES {
                return Err(PairingError::Unconfirmed);
            }
            bytes.extend_from_slice(&chunk);
        }
        parse_pairing_receipt(status, &bytes)
    }
}

#[cfg(test)]
mod pairing_receipt_tests {
    use super::*;
    #[test]
    fn only_pending_v7_receipt_is_accepted() {
        let device = Uuid::now_v7();
        let mut body = serde_json::json!({
            "schema_version":1, "device_id":device, "enrollment_state":"pending_certificate",
            "server_time":"2026-12-02T01:00:00Z", "request_id":Uuid::now_v7()
        });
        assert_eq!(
            parse_pairing_receipt(202, &serde_json::to_vec(&body).unwrap())
                .unwrap()
                .device_id,
            device
        );
        for status in [200, 201, 302, 400, 403, 429, 503] {
            assert!(parse_pairing_receipt(status, &serde_json::to_vec(&body).unwrap()).is_err());
        }
        body["enrollment_state"] = serde_json::json!("active");
        assert!(parse_pairing_receipt(202, &serde_json::to_vec(&body).unwrap()).is_err());
        body["enrollment_state"] = serde_json::json!("pending_certificate");
        body["device_id"] = serde_json::json!(Uuid::nil());
        assert!(parse_pairing_receipt(202, &serde_json::to_vec(&body).unwrap()).is_err());
    }
    #[test]
    fn pairing_rejects_missing_malformed_or_ambiguous_ca_before_connecting() {
        for invalid in [
            &b""[..],
            &b"invalid certificate"[..],
            &b"-----BEGIN CERTIFICATE-----\n-----END CERTIFICATE-----\n"[..],
            &b"-----BEGIN CERTIFICATE-----\nAQID\n-----END CERTIFICATE-----\n"[..],
            &b"-----BEGIN CERTIFICATE-----\n!\n-----END CERTIFICATE-----\n"[..],
            &b"-----BEGIN PRIVATE KEY-----\nAQID\n-----END PRIVATE KEY-----\n"[..],
            &b"-----BEGIN CERTIFICATE-----\nAQID\n-----END CERTIFICATE-----\n-----BEGIN CERTIFICATE-----\nAQID\n-----END CERTIFICATE-----\n"[..],
        ] {
            assert!(matches!(
                SyntheticPairingTransport::new(ENROLL_ORIGIN, invalid),
                Err(PairingError::InvalidTrust)
            ));
        }
    }

    #[test]
    fn no_arbitrary_or_plaintext_origin_is_accepted() {
        for origin in [
            "http://enroll.lanveriq.internal",
            "https://agent.lanveriq.internal",
            "https://evil.example",
        ] {
            assert!(matches!(
                SyntheticPairingTransport::new(origin, b"invalid"),
                Err(PairingError::InvalidTrust)
            ));
        }
    }
}

// Consume the owned serialization buffer; do not allocate a second Vec
// merely to hand the same bytes to Reqwest. The existing limit still applies
// before any request is constructed or sent.
fn bounded_json_body(body: Vec<u8>) -> Result<reqwest::Body, TransportError> {
    if body.is_empty() || body.len() > MAX_BATCH_BYTES {
        return Err(TransportError::InvalidEvent);
    }
    Ok(reqwest::Body::from(body))
}

pub struct AgentTlsTransport {
    client: reqwest::Client,
    // Derived once from the first certificate of the exact TLS identity PEM
    // loaded by Reqwest, never from JSON, headers or caller-supplied strings.
    client_leaf_sha256: String,
}

impl AgentTlsTransport {
    /// Fixed-loopback activation only for the explicit enrollment caller.
    /// Verify the fingerprint of the actual TLS identity before any send.
    #[cfg(target_os = "linux")]
    pub(crate) fn local_activation(
        ca_pem: &[u8],
        identity_pem: &[u8],
        expected_fingerprint: &str,
    ) -> Result<Self, TransportError> {
        if ca_pem.len() > 16384 || identity_pem.len() > 32769 {
            return Err(TransportError::InvalidTlsMaterial);
        }
        let transport = Self::build(AGENT_ORIGIN, ca_pem, identity_pem, true)?;
        if transport.client_leaf_sha256 != expected_fingerprint {
            return Err(TransportError::InvalidTlsMaterial);
        }
        Ok(transport)
    }

    pub fn new(
        origin: &str,
        ca_pem: &[u8],
        client_identity_pem: &[u8],
    ) -> Result<Self, TransportError> {
        Self::build(origin, ca_pem, client_identity_pem, false)
    }

    fn build(
        origin: &str,
        ca_pem: &[u8],
        client_identity_pem: &[u8],
        local_probe: bool,
    ) -> Result<Self, TransportError> {
        if origin != AGENT_ORIGIN {
            return Err(TransportError::InvalidOrigin);
        }
        if ca_pem.is_empty() || client_identity_pem.is_empty() {
            return Err(TransportError::InvalidTlsMaterial);
        }
        let ca = if local_probe {
            single_loopback_ca(ca_pem).map_err(|_| TransportError::InvalidTlsMaterial)?
        } else {
            reqwest::Certificate::from_pem(ca_pem)
                .map_err(|_| TransportError::InvalidTlsMaterial)?
        };
        let identity = reqwest::Identity::from_pem(client_identity_pem)
            .map_err(|_| TransportError::InvalidTlsMaterial)?;
        // The same PEM is handed to Rustls below. The first certificate
        // represents the client leaf; additional chain certificates are
        // allowed but cannot replace the locally observed leaf identity.
        // Use the maintained Rustls PEM/DER parser, not custom Base64 code.
        let leaf = CertificateDer::pem_slice_iter(client_identity_pem)
            .next()
            .ok_or(TransportError::InvalidTlsMaterial)?
            .map_err(|_| TransportError::InvalidTlsMaterial)?;
        let client_leaf_sha256 = format!("{:x}", sha2::Sha256::digest(leaf.as_ref()));
        let builder = reqwest::Client::builder()
            .tls_backend_rustls()
            .tls_certs_only([ca])
            .identity(identity)
            .https_only(true)
            .redirect(reqwest::redirect::Policy::none())
            .no_proxy()
            // Batch A P0: pin the external Agent hop to TLS 1.3 only.
            // This does not assert Caddy listener configuration or
            // prove a completed two-hop mTLS handshake; L2 must do that.
            .tls_version_min(reqwest::tls::Version::TLS_1_3)
            .tls_version_max(reqwest::tls::Version::TLS_1_3)
            .connect_timeout(Duration::from_secs(5))
            .timeout(Duration::from_secs(12))
            .pool_max_idle_per_host(1);
        let builder = if local_probe {
            builder
                .resolve(
                    "agent.lanveriq.internal",
                    std::net::SocketAddr::from(([127, 0, 0, 1], 443)),
                )
                .retry(reqwest::retry::never())
                .pool_max_idle_per_host(0)
        } else {
            builder
        };
        let client = builder.build().map_err(TransportError::Tls)?;
        Ok(Self {
            client,
            client_leaf_sha256,
        })
    }

    async fn post_json<T: Serialize>(
        &self,
        path: &str,
        payload: &T,
    ) -> Result<(u16, Vec<u8>, Option<String>), TransportError> {
        let body = serde_json::to_vec(payload)?;
        self.post_serialized_json(path, body).await
    }

    /// Pass serialized bytes unchanged, moving the owned buffer into Reqwest.
    /// Inventory callers retain their validated persisted payload for ACK checks.
    async fn post_serialized_json(
        &self,
        path: &str,
        body: Vec<u8>,
    ) -> Result<(u16, Vec<u8>, Option<String>), TransportError> {
        let body = bounded_json_body(body)?;
        // All paths are constructed below from a parsed UUID, never supplied
        // by a remote peer. Client is HTTPS-only, redirects and proxies off.
        let url = format!("{AGENT_ORIGIN}{path}");
        let mut response = self
            .client
            .post(url)
            .header(CONTENT_TYPE, "application/json")
            .body(body)
            .send()
            .await
            .map_err(TransportError::Network)?;
        let status = response.status().as_u16();
        let retry_after = response
            .headers()
            .get(RETRY_AFTER)
            .and_then(|v| v.to_str().ok())
            .map(str::to_owned);
        let mut bytes = Vec::new();
        while let Some(chunk) = response.chunk().await.map_err(TransportError::Network)? {
            if bytes.len() + chunk.len() > MAX_RESPONSE_BYTES {
                return Err(TransportError::OversizedResponse);
            }
            bytes.extend_from_slice(&chunk);
        }
        Ok((status, bytes, retry_after))
    }

    /// A single optional activation request for an already-approved identity.
    /// Neither the AGT-01 runtime nor installer calls this method. HTTP alone
    /// cannot issue, review or authorize a certificate; the server must verify
    /// both mTLS hops and the registered pending credential transactionally.
    pub async fn send_activation(
        &self,
        activation: &ActivationRequest,
    ) -> Result<DeliveryDisposition, TransportError> {
        if !activation.is_valid() {
            return Err(TransportError::InvalidEvent);
        }
        let path = format!("/api/v1/devices/{}/activate", activation.device_id);
        let (status, body, retry_after) = self.post_json(&path, activation).await?;
        classify_activation_response(
            status,
            &body,
            activation.device_id,
            activation.request_id,
            retry_after.as_deref(),
        )
    }

    /// Never called by AGT-01 service, and no live Agent authorization exists.
    pub async fn send_heartbeat(
        &self,
        heartbeat: &Heartbeat,
    ) -> Result<DeliveryDisposition, TransportError> {
        if heartbeat.schema_version != 1
            || heartbeat.policy_version < 1
            || heartbeat.queue_count < 0
            || heartbeat.queue_bytes < 0
            || heartbeat.dropped_count < 0
            || heartbeat.device_id.is_nil()
            || heartbeat.request_id.is_nil()
            || heartbeat
                .host_metrics
                .as_ref()
                .is_some_and(|sample| !sample.valid())
        {
            return Err(TransportError::InvalidEvent);
        }
        let path = format!("/api/v1/devices/{}/heartbeats", heartbeat.device_id);
        let (status, body, retry_after) = self.post_json(&path, heartbeat).await?;
        if status != 200 {
            return Ok(classify_error_status(status, retry_after.as_deref()));
        }
        classify_heartbeat_response(status, &body, heartbeat.request_id, retry_after.as_deref())
    }

    /// Read-only reconciliation of one previously persisted request UUID.
    /// Only a current registered mTLS credential may read accepted ledger
    /// membership. 404/5xx leave local pending state UNRESOLVED, not retried.
    /// No installed service calls this helper; no OS data is collected.
    pub async fn lookup_heartbeat_request(
        &self,
        device_id: Uuid,
        request_id: Uuid,
    ) -> Result<HeartbeatLookupDisposition, TransportError> {
        if device_id.is_nil() || request_id.is_nil() {
            return Err(TransportError::InvalidEvent);
        }
        let path = format!("/api/v1/devices/{device_id}/heartbeats/requests/{request_id}");
        let url = format!("{AGENT_ORIGIN}{path}");
        let mut response = self
            .client
            .get(url)
            .send()
            .await
            .map_err(TransportError::Network)?;
        let status = response.status().as_u16();
        let mut bytes = Vec::new();
        while let Some(chunk) = response.chunk().await.map_err(TransportError::Network)? {
            if bytes.len() + chunk.len() > MAX_RESPONSE_BYTES {
                return Err(TransportError::OversizedResponse);
            }
            bytes.extend_from_slice(&chunk);
        }
        classify_heartbeat_lookup_response(status, &bytes, device_id, request_id)
    }

    /// Explicit opt-in *observation* of the registered/current certificate
    /// generation. This has no caller-supplied fingerprint, state mutation,
    /// resume token, ACK or local pin write. Only an actual mTLS identity
    /// loaded by this transport can supply the expected fingerprint.
    /// The installed Agent service NEVER schedules or invokes this method.
    pub async fn observe_current_credential_epoch(
        &self,
        device_id: Uuid,
    ) -> Result<CredentialEpochDisposition, TransportError> {
        if device_id.is_nil() {
            return Err(TransportError::InvalidEvent);
        }
        let url = format!("{AGENT_ORIGIN}/api/v1/devices/{device_id}/heartbeats/credential-epoch");
        let mut response = self
            .client
            .get(url)
            .send()
            .await
            .map_err(TransportError::Network)?;
        let status = response.status().as_u16();
        let mut bytes = Vec::new();
        while let Some(chunk) = response.chunk().await.map_err(TransportError::Network)? {
            if bytes.len() + chunk.len() > MAX_RESPONSE_BYTES {
                return Err(TransportError::OversizedResponse);
            }
            bytes.extend_from_slice(&chunk);
        }
        classify_credential_epoch_response(status, &bytes, device_id, &self.client_leaf_sha256)
    }

    /// Staged opt-in inventory attempt. NEVER called by AGT-01 service.
    /// Read only the integrity-checked, device-bound SQLite wire payload.
    /// No internal retry loop, scheduler, OS probing, or service startup.
    pub async fn send_next_inventory(
        &self,
        store: &OutboxStore,
        device_id: Uuid,
    ) -> Result<Option<DeliveryDisposition>, TransportError> {
        if device_id.is_nil() {
            return Err(TransportError::InvalidInventory);
        }
        let Some(pending) = store.verified_pending_inventory(device_id).await? else {
            return Ok(None);
        };
        let path = format!("/api/v1/devices/{device_id}/inventory");
        let (status, response, retry_after) = self
            // Preserve the original pending payload for the exact ACK
            // classifier. This is the one intentional inventory copy.
            .post_serialized_json(&path, pending.body_json.as_bytes().to_vec())
            .await?;
        let disposition = classify_inventory_response(
            status,
            &response,
            device_id,
            &pending,
            retry_after.as_deref(),
        )?;
        if disposition == DeliveryDisposition::Accepted {
            // A newer local snapshot may supersede this one in flight.
            // Exact device+snapshot+revision CAS protects the replacement.
            let _ = store
                .acknowledge_inventory_snapshot(device_id, pending.snapshot_id, pending.revision)
                .await?;
        }
        Ok(Some(disposition))
    }

    /// One explicit attempt using SQLx's durable prepared batch identity.
    /// A network timeout returns without ACK and the next attempt reuses
    /// the exact same batch UUID and selected events.
    pub async fn send_next_synthetic_batch(
        &self,
        store: &OutboxStore,
        device_id: Uuid,
    ) -> Result<Option<DeliveryDisposition>, TransportError> {
        if device_id.is_nil() {
            return Err(TransportError::InvalidEvent);
        }
        let Some(prepared) = store.prepare_synthetic_batch().await? else {
            return Ok(None);
        };
        let batch = EventBatch::from_pending(device_id, prepared.batch_id, &prepared.events)?;
        self.send_synthetic_batch(store, &batch, &prepared)
            .await
            .map(Some)
    }

    /// One network attempt per call; caller schedules bounded retry/backoff.
    /// This method deletes local entries ONLY after full validated 200 ACK.
    async fn send_synthetic_batch(
        &self,
        store: &OutboxStore,
        batch: &EventBatch,
        prepared: &PreparedBatch,
    ) -> Result<DeliveryDisposition, TransportError> {
        if batch.schema_version != 1 || batch.device_id.is_nil() || batch.batch_id.is_nil() {
            return Err(TransportError::InvalidEvent);
        }
        let sequences = batch.sequences();
        if sequences.is_empty() || sequences.len() > MAX_BATCH_EVENTS {
            return Err(TransportError::InvalidEvent);
        }
        let path = format!("/api/v1/devices/{}/event-batches", batch.device_id);
        let (status, response, retry_after) = self.post_json(&path, batch).await?;
        let disposition =
            classify_batch_response(status, &response, &sequences, retry_after.as_deref())?;
        if disposition == DeliveryDisposition::Accepted {
            // Server committed all events and acknowledged every sequence.
            store.acknowledge_prepared(prepared).await?;
        }
        Ok(disposition)
    }
}

// This observation is not a grant: the server still locks and rechecks the
// actual credential in the independent event write transaction.
#[cfg(any(target_os = "linux", test))]
fn operational_epoch_refusal(
    pin: &crate::heartbeat_credential_pin::HeartbeatCredentialPin,
    observed: CredentialEpochDisposition,
) -> Option<DeliveryDisposition> {
    match observed {
        CredentialEpochDisposition::ObservedOnly(epoch)
            if epoch.device_id == pin.device_id
                && epoch.credential_epoch_id == pin.credential_epoch_id
                && epoch.cert_sha256_fingerprint == pin.cert_sha256_fingerprint =>
        {
            None
        }
        CredentialEpochDisposition::PauseIdentity => Some(DeliveryDisposition::PauseIdentity),
        CredentialEpochDisposition::Unresolved => Some(DeliveryDisposition::Retry {
            after: Duration::from_secs(30),
        }),
        CredentialEpochDisposition::ObservedOnly(_) | CredentialEpochDisposition::Quarantine => {
            Some(DeliveryDisposition::Quarantine)
        }
    }
}

/// One expressly approved development-only attempt, never installed runtime.
/// Exact local pin and CA must match the previously committed identity. Only
/// the fixed loopback client is used; no automatic retry, rebind or unpause.
#[cfg(target_os = "linux")]
pub async fn send_local_operational_batch(
    store: &OutboxStore,
    pin: &crate::heartbeat_credential_pin::HeartbeatCredentialPin,
    ca_pem: &[u8],
    identity_pem: &[u8],
    approved: bool,
) -> Result<Option<DeliveryDisposition>, TransportError> {
    if !approved {
        return Err(TransportError::InvalidEvent);
    }
    let client =
        AgentTlsTransport::local_activation(ca_pem, identity_pem, &pin.cert_sha256_fingerprint)?;
    let ca = CertificateDer::pem_slice_iter(ca_pem)
        .next()
        .ok_or(TransportError::InvalidTlsMaterial)?
        .map_err(|_| TransportError::InvalidTlsMaterial)?;
    let ca_sha256 = format!("{:x}", sha2::Sha256::digest(ca.as_ref()));
    let Some(prepared) = store.prepare_operational_batch(pin, &ca_sha256).await? else {
        return Ok(None);
    };
    // Persist the exact batch before the first network operation. A missing
    // or uncertain epoch cannot authorize POST, even with a matching PEM.
    let observed = match client.observe_current_credential_epoch(pin.device_id).await {
        Ok(observed) => observed,
        Err(
            error @ (TransportError::InvalidAcknowledgement | TransportError::OversizedResponse),
        ) => {
            store.halt_operational_batch(pin, &ca_sha256).await?;
            return Err(error);
        }
        Err(error) => return Err(error),
    };
    if let Some(refusal) = operational_epoch_refusal(pin, observed) {
        if !matches!(refusal, DeliveryDisposition::Retry { .. }) {
            store.halt_operational_batch(pin, &ca_sha256).await?;
        }
        return Ok(Some(refusal));
    }
    let current = store
        .prepare_operational_batch(pin, &ca_sha256)
        .await?
        .ok_or(StoreError::BatchConflict)?;
    if current.batch_id != prepared.batch_id || current.events != prepared.events {
        return Err(StoreError::BatchConflict.into());
    }
    let batch =
        EventBatch::from_pending_kind(pin.device_id, prepared.batch_id, &prepared.events, true)?;
    let path = format!("/api/v1/devices/{}/event-batches", pin.device_id);
    let (status, response, retry_after) = match client.post_json(&path, &batch).await {
        Ok(response) => response,
        Err(error @ TransportError::OversizedResponse) => {
            store.halt_operational_batch(pin, &ca_sha256).await?;
            return Err(error);
        }
        Err(error) => return Err(error),
    };
    let disposition = match classify_batch_response(
        status,
        &response,
        &batch.sequences(),
        retry_after.as_deref(),
    ) {
        Ok(disposition) => disposition,
        Err(error) => {
            store.halt_operational_batch(pin, &ca_sha256).await?;
            return Err(error);
        }
    };
    match disposition {
        DeliveryDisposition::Accepted => {
            store
                .acknowledge_operational_batch(&prepared, pin, &ca_sha256)
                .await?;
        }
        DeliveryDisposition::PauseIdentity | DeliveryDisposition::Quarantine => {
            store.halt_operational_batch(pin, &ca_sha256).await?;
        }
        DeliveryDisposition::Retry { .. } => {}
    }
    Ok(Some(disposition))
}

#[cfg(test)]
#[path = "transport_inventory_tests.rs"]
mod inventory_transport_tests;

#[cfg(test)]
#[path = "transport_heartbeat_tests.rs"]
mod heartbeat_transport_tests;

#[cfg(test)]
#[path = "transport_activation_tests.rs"]
mod activation_transport_tests;
