//! First heartbeat for a new, independently approved local enrollment.
//! No service, automatic retries, credential replacement or host sampling.
use crate::{
    enrollment_linux::{local_identity_transport, private_material, reopen_pending_receipt},
    enrollment_local_review::{current_seconds, digest, read_protected_material},
    enrollment_status::{
        EnrollmentStatus, ReviewedTrust, existing_runtime_namespaces_absent,
        inspect_enrollment_status, local_bundle_path, private_directory,
    },
    heartbeat_runtime::{HeartbeatAttemptOutcome, run_explicit_heartbeat_once},
    store::OutboxStore,
    transport::{CredentialEpochDisposition, TransportError},
};
use serde::Deserialize;
use sha2::{Digest, Sha256};
use std::{
    fs::{self, DirBuilder, File, OpenOptions},
    io::IsTerminal,
    os::unix::{
        ffi::OsStrExt,
        fs::{DirBuilderExt, MetadataExt, OpenOptionsExt},
    },
    path::{Path, PathBuf},
};
use uuid::Uuid;

const APPROVAL: &str = "/etc/lanveriq-agent/enrollment-heartbeat-loopback.json";
const SERVER_CA: &str = "/etc/lanveriq-agent/enrollment-heartbeat-server-ca.pem";
const DENIED: &str = "FIRST_HEARTBEAT_APPROVAL_REQUIRED";
const PROTECTED: &str = "EXISTING_OR_UNSAFE_LAYOUT";
const RECONCILE: &str = "FIRST_HEARTBEAT_RECONCILIATION_REQUIRED";

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Approval {
    schema_version: u32,
    purpose: String,
    uid: u32,
    bundle_path_sha256: String,
    device_id: Uuid,
    credential_epoch_id: Uuid,
    leaf_sha256: String,
    issuer_pem_sha256: String,
    server_ca_sha256: String,
    policy_version: i64,
    issued_unix: u64,
    expires_unix: u64,
}

fn sha(bytes: &[u8]) -> String {
    format!("{:x}", Sha256::digest(bytes))
}

impl Approval {
    fn current(&self, now: u64) -> bool {
        self.issued_unix > 0
            && self.issued_unix <= now
            && now < self.expires_unix
            && self.expires_unix - self.issued_unix <= 120
    }

    fn parse(bytes: &[u8], uid: u32, bundle: &Path, now: u64) -> Option<Self> {
        let grant: Self = serde_json::from_slice(bytes).ok()?;
        (grant.schema_version == 1
            && grant.purpose == "first-heartbeat-loopback"
            && uid != 0
            && uid != u32::MAX
            && grant.uid == uid
            && bundle.is_absolute()
            && grant.bundle_path_sha256 == sha(bundle.as_os_str().as_bytes())
            && [grant.device_id, grant.credential_epoch_id]
                .iter()
                .all(|id| id.get_version_num() == 7 && id.get_variant() == uuid::Variant::RFC4122)
            && grant.device_id != grant.credential_epoch_id
            && digest(&grant.leaf_sha256)
            && digest(&grant.issuer_pem_sha256)
            && digest(&grant.server_ca_sha256)
            && grant.policy_version > 0
            && grant.current(now))
        .then_some(grant)
    }

    fn matches_identity(&self, bundle: &Path, issuer: &Path) -> bool {
        private_material(issuer, self.uid, 16384)
            .is_ok_and(|pem| sha(&pem) == self.issuer_pem_sha256)
            && reopen_pending_receipt(bundle).is_ok_and(|r| r.device_id == self.device_id)
            && inspect_enrollment_status(
                bundle,
                Some(ReviewedTrust {
                    issuer,
                    fingerprint: &self.leaf_sha256,
                }),
            ) == EnrollmentStatus::HistoricalAcceptance
    }
}

// The atomic mkdir is the single-use reservation, including across crashes.
// Never open an existing DB, remove a failed attempt or reuse a legacy store.
fn reserve_store(root: &Path) -> std::io::Result<PathBuf> {
    let dir = root.join("agent");
    DirBuilder::new().mode(0o700).create(&dir)?;
    File::open(root)?.sync_all()?;
    let db = dir.join("outbox.sqlite");
    OpenOptions::new()
        .write(true)
        .create_new(true)
        .mode(0o600)
        .open(&db)?
        .sync_all()?;
    File::open(dir)?.sync_all()?;
    Ok(db)
}

/// A separate OS-protected, purpose-bound approval and explicit terminal
/// consent are both mandatory. Historical observation is never a grant.
pub async fn send_first_heartbeat(confirm: bool) -> Result<(), &'static str> {
    if !confirm || !std::io::stdin().is_terminal() {
        return Err("EXPLICIT_OWNER_TERMINAL_REQUIRED");
    }
    let uid = fs::metadata("/proc/self").map_err(|_| DENIED)?.uid();
    let bundle = local_bundle_path(
        std::env::var_os("XDG_DATA_HOME").as_deref(),
        std::env::var_os("HOME").as_deref(),
    )
    .ok_or(PROTECTED)?;
    let parent = bundle.parent().ok_or(PROTECTED)?;
    let root = parent.parent().ok_or(PROTECTED)?;
    if uid == 0 || !private_directory(root, uid) || !existing_runtime_namespaces_absent(&bundle) {
        return Err(PROTECTED);
    }
    let bytes = read_protected_material(Path::new(APPROVAL), 4096).ok_or(DENIED)?;
    let grant =
        Approval::parse(&bytes, uid, &bundle, current_seconds().ok_or(DENIED)?).ok_or(DENIED)?;
    let ca = read_protected_material(Path::new(SERVER_CA), 16384).ok_or(DENIED)?;
    let authorized = || {
        current_seconds().is_some_and(|now| grant.current(now))
            && read_protected_material(Path::new(APPROVAL), 4096).as_ref() == Some(&bytes)
            && read_protected_material(Path::new(SERVER_CA), 16384).as_ref() == Some(&ca)
    };
    let issuer = parent.join("reviewed-client-ca.pem");
    if sha(&ca) != grant.server_ca_sha256 || !grant.matches_identity(&bundle, &issuer) {
        return Err(DENIED);
    }
    let client =
        local_identity_transport(&bundle, uid, &ca, &grant.leaf_sha256).map_err(|_| DENIED)?;
    if !authorized() {
        return Err(DENIED);
    }
    // Current credential comes from the same fixed loopback mTLS client.
    // No POST, durable reservation or first-use pin based on a local receipt.
    let observed = client
        .observe_current_credential_epoch(grant.device_id)
        .await
        .map_err(|_| "CREDENTIAL_EPOCH_UNAVAILABLE")?;
    if !matches!(observed, CredentialEpochDisposition::ObservedOnly(epoch)
        if epoch.device_id == grant.device_id && epoch.credential_epoch_id == grant.credential_epoch_id
           && epoch.cert_sha256_fingerprint == grant.leaf_sha256)
    {
        return Err("CREDENTIAL_EPOCH_REJECTED");
    }
    if !grant.matches_identity(&bundle, &issuer)
        || !authorized()
        || !existing_runtime_namespaces_absent(&bundle)
    {
        return Err(DENIED);
    }
    let path = reserve_store(root).map_err(|_| RECONCILE)?;
    let store = OutboxStore::open(&path).await.map_err(|_| RECONCILE)?;
    let result = async {
        let mut heartbeat = store
            .first_enrollment_heartbeat(grant.device_id, grant.policy_version)
            .await
            .map_err(|_| RECONCILE)?;
        let outcome = run_explicit_heartbeat_once(
            &store,
            grant.device_id,
            true,
            current_seconds().ok_or(RECONCILE)?,
            30,
            |request_id| async move {
                heartbeat.request_id = request_id;
                if !authorized() {
                    return Err(TransportError::InvalidTlsMaterial);
                }
                client.send_heartbeat(&heartbeat).await
            },
        )
        .await
        .map_err(|_| RECONCILE)?;
        (outcome == HeartbeatAttemptOutcome::Accepted)
            .then_some(())
            .ok_or(RECONCILE)
    }
    .await;
    store.close().await;
    result
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn short_lived_authority_is_specific_to_this_action_identity_and_location() {
        let path = Path::new("/data/lanveriq/enrollment/agent");
        let device = Uuid::now_v7();
        let grant = serde_json::json!({
            "schema_version":1,"purpose":"first-heartbeat-loopback","uid":1001,
            "bundle_path_sha256":sha(path.as_os_str().as_bytes()),"device_id":device,
            "credential_epoch_id":Uuid::now_v7(),"leaf_sha256":"a".repeat(64),
            "issuer_pem_sha256":"b".repeat(64),"server_ca_sha256":"c".repeat(64),
            "policy_version":1,"issued_unix":100,"expires_unix":220
        });
        let valid = |value: &serde_json::Value, now| {
            Approval::parse(&serde_json::to_vec(value).unwrap(), 1001, path, now).is_some()
        };
        assert!(valid(&grant, 100) && valid(&grant, 219));
        assert!(!valid(&grant, 99) && !valid(&grant, 220));
        for (key, bad) in serde_json::json!({
            "purpose":"historical-observation","uid":0,"device_id":Uuid::nil(),
            "bundle_path_sha256":"0".repeat(64),"credential_epoch_id":device,
            "leaf_sha256":"bad","issuer_pem_sha256":"BAD","server_ca_sha256":"",
            "schema_version":2,"policy_version":0,"expires_unix":221,"extra":true
        })
        .as_object()
        .unwrap()
        {
            let mut modified = grant.clone();
            modified[key] = bad.clone();
            assert!(!valid(&modified, 100), "{key}");
        }
    }

    #[tokio::test]
    async fn empty_store_is_exclusive_and_does_not_fake_inventory_or_enable_old_sessions() {
        let tmp = tempfile::tempdir().unwrap();
        let path = reserve_store(tmp.path()).unwrap();
        assert!(reserve_store(tmp.path()).is_err());
        let store = OutboxStore::open(&path).await.unwrap();
        let device = Uuid::now_v7();
        assert!(store.local_idle_heartbeat(device, 1).await.is_err());
        let pulse = store.first_enrollment_heartbeat(device, 1).await.unwrap();
        assert!(pulse.host_metrics.is_none());
        assert!(pulse.capabilities.values().all(|v| v == "not_collected"));
        assert_eq!(pulse.queue_count, 0);
        let outcome = run_explicit_heartbeat_once(&store, device, true, 500, 30, |_| async {
            Err(TransportError::InvalidAcknowledgement)
        })
        .await;
        assert!(outcome.is_err());
        store.close().await;
        assert!(reserve_store(tmp.path()).is_err());
        let reopened = OutboxStore::open_existing_heartbeat_store(&path)
            .await
            .unwrap();
        assert!(
            reopened
                .first_enrollment_heartbeat(device, 1)
                .await
                .is_err()
        );
        assert!(
            reopened
                .load_heartbeat_schedule_recovery(device)
                .await
                .unwrap()
                .checkpoint
                .unwrap()
                .pending_request_id
                .is_some()
        );
        reopened.close().await;
    }
}
