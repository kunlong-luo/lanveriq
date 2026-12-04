//! Explicit offline import candidate. The independent OS-managed approval
//! is not derived from the Web handoff or from a user-supplied CA.
//! No code here provisions approval, starts a service or opens a network.
use crate::{
    enrollment_execution::EnrollmentExecution,
    enrollment_input::{ReviewInput, ReviewOperation},
    enrollment_linux::{
        development_markers_absent, private_material, reopen_development_pair_lineage,
        reopen_pending_receipt,
    },
    enrollment_status::{
        EnrollmentStatus, ReviewedTrust, existing_runtime_namespaces_absent,
        inspect_enrollment_status, local_bundle_path,
    },
};
use serde::Deserialize;
use sha2::{Digest, Sha256};
use std::{
    ffi::OsStr,
    fs,
    io::Read,
    os::unix::ffi::OsStrExt,
    os::unix::fs::MetadataExt,
    path::Path,
    time::{SystemTime, UNIX_EPOCH},
};

const APPROVAL_PATH: &str = "/etc/lanveriq-agent/enrollment-review.json";
const ISSUER_NAME: &str = "reviewed-client-ca.pem";
const MAX_APPROVAL_BYTES: usize = 4096;
const MAX_APPROVAL_SECONDS: u64 = 86400;
const HISTORY_PATH: &str = "/etc/lanveriq-agent/enrollment-history.json";
// Development candidate only; never extends an action approval.
const MAX_HISTORY_SECONDS: u64 = 30 * 24 * 60 * 60;

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Approval {
    schema_version: u32,
    uid: u32,
    device_id: uuid::Uuid,
    leaf_sha256: String,
    issuer_pem_sha256: String,
    expires_unix: u64,
    #[serde(default)]
    development: Option<DevelopmentWriteBinding>,
}

/// V2 local write records bind the prepared identity and actual pair attempt.
/// Separate action purposes prevent importing with activation authority.
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct DevelopmentWriteBinding {
    purpose: String,
    approval_id: uuid::Uuid,
    prepare_approval_id: uuid::Uuid,
    pair_approval_id: uuid::Uuid,
    original_uid: u32,
    bundle_path_sha256: String,
    csr_sha256: String,
    spki_sha256: String,
    not_before_unix: u64,
}

impl DevelopmentWriteBinding {
    pub(crate) fn valid(&self, purpose: &str, uid: u32, expires: u64, now: u64) -> bool {
        let ids = [
            self.approval_id,
            self.prepare_approval_id,
            self.pair_approval_id,
        ];
        self.purpose == purpose
            && uid != 0
            && uid != u32::MAX
            && self.original_uid != 0
            && self.original_uid != u32::MAX
            && self.original_uid != uid
            && ids
                .iter()
                .all(|id| id.get_version_num() == 7 && id.get_variant() == uuid::Variant::RFC4122)
            && ids[0] != ids[1]
            && ids[0] != ids[2]
            && ids[1] != ids[2]
            && digest(&self.bundle_path_sha256)
            && digest(&self.csr_sha256)
            && digest(&self.spki_sha256)
            && self.not_before_unix > 0
            && self.not_before_unix <= now
            && now < expires
            && expires - self.not_before_unix <= 120
    }

    fn matches(&self, bundle: &Path, uid: u32) -> bool {
        bundle.is_absolute()
            && self.bundle_path_sha256
                == format!("{:x}", Sha256::digest(bundle.as_os_str().as_bytes()))
            && reopen_development_pair_lineage(bundle).is_ok_and(|(prepared, pair)| {
                prepared.uid == uid
                    && prepared.original_uid == self.original_uid
                    && prepared.approval_id == self.prepare_approval_id
                    && pair == self.pair_approval_id
                    && prepared.csr_sha256 == self.csr_sha256
                    && prepared.spki_sha256 == self.spki_sha256
            })
    }
}

/// Only unmarked legacy synthetic candidates may retain v1 compatibility.
/// A v2 approval cannot be downgraded or attached to an unprepared bundle.
pub(crate) fn permits_local_write(
    bundle: &Path,
    uid: u32,
    development: Option<&DevelopmentWriteBinding>,
    purpose: &str,
    expires: u64,
    now: u64,
) -> bool {
    existing_runtime_namespaces_absent(bundle)
        && match development {
            Some(binding) => {
                binding.valid(purpose, uid, expires, now) && binding.matches(bundle, uid)
            }
            None => development_markers_absent(bundle) && now < expires,
        }
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct HistoryApproval {
    schema_version: u32,
    purpose: String,
    uid: u32,
    device_id: uuid::Uuid,
    bundle_path_sha256: String,
    leaf_sha256: String,
    issuer_pem_sha256: String,
    issued_unix: u64,
    expires_unix: u64,
}

fn history_current(approval: &HistoryApproval, now: u64) -> bool {
    approval.issued_unix > 0
        && approval.issued_unix <= now
        && approval.expires_unix > now
        && approval.expires_unix - approval.issued_unix <= MAX_HISTORY_SECONDS
}

fn parse_history(bytes: &[u8], owner: u32, bundle: &Path, now: u64) -> Option<HistoryApproval> {
    if bytes.len() > MAX_APPROVAL_BYTES
        || bytes.iter().copied().find(|b| !b.is_ascii_whitespace()) != Some(b'{')
    {
        return None;
    }
    let approval: HistoryApproval = serde_json::from_slice(bytes).ok()?;
    if approval.schema_version != 1
        || approval.purpose != "historical-observation"
        || owner == 0
        || approval.uid != owner
        || !bundle.is_absolute()
        || approval.bundle_path_sha256
            != format!("{:x}", Sha256::digest(bundle.as_os_str().as_bytes()))
        || approval.device_id.get_version_num() != 7
        || !digest(&approval.leaf_sha256)
        || !digest(&approval.issuer_pem_sha256)
        || !history_current(&approval, now)
    {
        return None;
    }
    Some(approval)
}

pub(crate) fn digest(value: &str) -> bool {
    value.len() == 64
        && value
            .bytes()
            .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
}

fn parse_approval(bytes: &[u8], owner: u32, now: u64) -> Option<Approval> {
    if bytes.len() > MAX_APPROVAL_BYTES
        || bytes.iter().copied().find(|b| !b.is_ascii_whitespace()) != Some(b'{')
    {
        return None;
    }
    let approval: Approval = serde_json::from_slice(bytes).ok()?;
    if !matches!(
        (approval.schema_version, &approval.development),
        (1, None) | (2, Some(_))
    ) || owner == 0
        || owner == u32::MAX
        || approval.uid != owner
        || approval.device_id.get_version_num() != 7
        || approval.device_id.get_variant() != uuid::Variant::RFC4122
        || approval.development.as_ref().is_some_and(|binding| {
            !binding.valid("development-import", owner, approval.expires_unix, now)
        })
        || !digest(&approval.leaf_sha256)
        || !digest(&approval.issuer_pem_sha256)
        || approval.expires_unix <= now
        || approval.expires_unix - now > MAX_APPROVAL_SECONDS
    {
        return None;
    }
    Some(approval)
}

fn read_protected_approval(path: &Path) -> Option<Vec<u8>> {
    read_protected_material(path, MAX_APPROVAL_BYTES)
}

pub(crate) fn read_protected_material(path: &Path, limit: usize) -> Option<Vec<u8>> {
    if !path.is_absolute() || fs::canonicalize(path).ok()? != path {
        return None;
    }
    for (index, component) in path.ancestors().enumerate() {
        let meta = fs::symlink_metadata(component).ok()?;
        if meta.uid() != 0 || meta.mode() & 0o022 != 0 {
            return None;
        }
        if index == 0 {
            if !meta.is_file()
                || meta.nlink() != 1
                || !matches!(meta.mode() & 0o7777, 0o644 | 0o444)
                || meta.len() == 0
                || meta.len() > limit as u64
            {
                return None;
            }
        } else if !meta.is_dir() {
            return None;
        }
    }
    let before = fs::symlink_metadata(path).ok()?;
    let file = fs::File::open(path).ok()?;
    let same = |a: &fs::Metadata, b: &fs::Metadata| {
        a.is_file()
            && b.is_file()
            && a.uid() == 0
            && b.uid() == 0
            && a.dev() == b.dev()
            && a.ino() == b.ino()
            && a.mode() == b.mode()
            && a.nlink() == 1
            && b.nlink() == 1
            && a.len() == b.len()
            && a.mtime() == b.mtime()
            && a.mtime_nsec() == b.mtime_nsec()
            && a.ctime() == b.ctime()
            && a.ctime_nsec() == b.ctime_nsec()
            && matches!(a.mode() & 0o7777, 0o644 | 0o444)
    };
    if !same(&before, &file.metadata().ok()?) {
        return None;
    }
    let mut bytes = Vec::new();
    (&file)
        .take(limit as u64 + 1)
        .read_to_end(&mut bytes)
        .ok()?;
    let after = file.metadata().ok()?;
    (bytes.len() <= limit
        && bytes.len() as u64 == before.len()
        && same(&before, &after)
        && same(&after, &fs::symlink_metadata(path).ok()?))
    .then_some(bytes)
}

pub(crate) fn current_seconds() -> Option<u64> {
    Some(SystemTime::now().duration_since(UNIX_EPOCH).ok()?.as_secs())
}

// The caller must have authenticated the approval before entering this
// helper. Reuse existing custody, issuer verification and atomic publish.
// Same-UID custody remains exclusive; malicious root is out of scope.
fn import_approved(
    bundle: &Path,
    approval: &Approval,
    owner: u32,
    reader: impl Read,
    now: impl Fn() -> Option<u64>,
    approval_current: impl FnOnce() -> bool,
) -> Option<()> {
    if approval.uid != owner || approval.expires_unix <= now()? {
        return None;
    }
    if inspect_enrollment_status(bundle, None) != EnrollmentStatus::AwaitingReview {
        return None;
    }
    let pending = reopen_pending_receipt(bundle).ok()?;
    if pending.device_id != approval.device_id {
        return None;
    }
    let issuer = bundle.parent()?.join(ISSUER_NAME);
    let ca = private_material(&issuer, owner, 16384).ok()?;
    if format!("{:x}", Sha256::digest(&ca)) != approval.issuer_pem_sha256 {
        return None;
    }
    // Read the untrusted handoff only after independent approval, local
    // identity and issuer custody have all been checked.
    let ReviewInput::Import(input) = ReviewOperation::Import.read(reader).ok()? else {
        return None;
    };
    if input.fingerprint != approval.leaf_sha256
        || approval.expires_unix <= now()?
        || !approval_current()
    {
        return None;
    }
    // Recheck the independently pinned issuer after waiting for input.
    // This does not serialize concurrent root changes with publication.
    let ca = private_material(&issuer, owner, 16384).ok()?;
    if format!("{:x}", Sha256::digest(&ca)) != approval.issuer_pem_sha256 {
        return None;
    }
    EnrollmentExecution::new(bundle)
        .import_leaf(
            true,
            input.pem.as_bytes(),
            ReviewedTrust {
                issuer: &issuer,
                fingerprint: &approval.leaf_sha256,
            },
        )
        .ok()?;
    Some(())
}

// Recovery uses the existing independent, time-limited review approval.
// It does not renew it or treat the local receipt as a trust root.
fn observe_approved(
    bundle: &Path,
    approval: &Approval,
    owner: u32,
    now: impl Fn() -> Option<u64>,
    approval_current: impl FnOnce() -> bool,
) -> Option<EnrollmentStatus> {
    let issuer = bundle.parent()?.join(ISSUER_NAME);
    let matches_identity = || {
        reopen_pending_receipt(bundle).is_ok_and(|pending| pending.device_id == approval.device_id)
            && private_material(&issuer, owner, 16384)
                .is_ok_and(|ca| format!("{:x}", Sha256::digest(&ca)) == approval.issuer_pem_sha256)
    };
    if approval.uid != owner || approval.expires_unix <= now()? || !matches_identity() {
        return None;
    }
    let status = inspect_enrollment_status(
        bundle,
        Some(ReviewedTrust {
            issuer: &issuer,
            fingerprint: &approval.leaf_sha256,
        }),
    );
    if !matches!(
        status,
        EnrollmentStatus::ReviewedLeaf
            | EnrollmentStatus::ActivationUnconfirmed
            | EnrollmentStatus::HistoricalAcceptance
    ) || !approval_current()
        || !matches_identity()
        || approval.expires_unix <= now()?
    {
        return None;
    }
    Some(status)
}

/// Fixed, non-root offline recovery. The existing conservative status
/// command is unchanged. A current independently managed review approval
/// is required even for historical observations; expiry or missing trust
/// requires reconciliation, not a new identity or a network request.
pub fn inspect_local_reviewed_status(
    data_home: Option<&OsStr>,
    home: Option<&OsStr>,
) -> EnrollmentStatus {
    let result = (|| {
        let owner = fs::metadata("/proc/self").ok()?.uid();
        let bundle = local_bundle_path(data_home, home)?;
        let bytes = read_protected_approval(Path::new(APPROVAL_PATH))?;
        let approval = parse_approval(&bytes, owner, current_seconds()?)?;
        observe_approved(&bundle, &approval, owner, current_seconds, || {
            read_protected_approval(Path::new(APPROVAL_PATH)).is_some_and(|value| value == bytes)
        })
    })();
    result.unwrap_or(EnrollmentStatus::ReconciliationRequired)
}

/// Independent observation-only approval. Never interpret a historical
/// record as import/activation approval or promote a pending identity.
pub fn inspect_local_historical_status(
    data_home: Option<&OsStr>,
    home: Option<&OsStr>,
) -> EnrollmentStatus {
    let result = (|| {
        let owner = fs::metadata("/proc/self").ok()?.uid();
        let bundle = local_bundle_path(data_home, home)?;
        let bytes = read_protected_approval(Path::new(HISTORY_PATH))?;
        let approval = parse_history(&bytes, owner, &bundle, current_seconds()?)?;
        let issuer = bundle.parent()?.join(ISSUER_NAME);
        let matches_identity = || {
            reopen_pending_receipt(&bundle)
                .is_ok_and(|pending| pending.device_id == approval.device_id)
                && private_material(&issuer, owner, 16384).is_ok_and(|ca| {
                    format!("{:x}", Sha256::digest(&ca)) == approval.issuer_pem_sha256
                })
        };
        if !matches_identity()
            || inspect_enrollment_status(
                &bundle,
                Some(ReviewedTrust {
                    issuer: &issuer,
                    fingerprint: &approval.leaf_sha256,
                }),
            ) != EnrollmentStatus::HistoricalAcceptance
            || !matches_identity()
            || !history_current(&approval, current_seconds()?)
            || !read_protected_approval(Path::new(HISTORY_PATH)).is_some_and(|value| value == bytes)
        {
            return None;
        }
        Some(EnrollmentStatus::HistoricalAcceptance)
    })();
    result.unwrap_or(EnrollmentStatus::ReconciliationRequired)
}

/// Fixed-path Linux adapter, explicit non-root operation. No argument or
/// environment override for approval, issuer, device, fingerprint or endpoint.
/// The parent owns stdin EOF/deadline and exclusive same-user custody.
/// A successful import is offline evidence, not remote registration.
pub fn import_local_reviewed_leaf(
    confirmed: bool,
    data_home: Option<&OsStr>,
    home: Option<&OsStr>,
    reader: impl Read,
) -> bool {
    if !confirmed {
        return false;
    }
    let result = (|| {
        let owner = fs::metadata("/proc/self").ok()?.uid();
        if owner == 0 {
            return None;
        }
        let bundle = local_bundle_path(data_home, home)?;
        let bytes = read_protected_approval(Path::new(APPROVAL_PATH))?;
        let approval = parse_approval(&bytes, owner, current_seconds()?)?;
        let permits = || {
            current_seconds().is_some_and(|now| {
                permits_local_write(
                    &bundle,
                    owner,
                    approval.development.as_ref(),
                    "development-import",
                    approval.expires_unix,
                    now,
                )
            })
        };
        if !permits() {
            return None;
        }
        import_approved(&bundle, &approval, owner, reader, current_seconds, || {
            permits()
                && read_protected_approval(Path::new(APPROVAL_PATH))
                    .is_some_and(|value| value == bytes)
        })
    })();
    result.is_some()
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{
        enrollment_linux::{create_offline_p256_csr, save_pending_receipt},
        transport::PendingPairingReceipt,
    };
    use std::{os::unix::fs::PermissionsExt, process::Command};

    struct Unreadable;
    impl Read for Unreadable {
        fn read(&mut self, _: &mut [u8]) -> std::io::Result<usize> {
            panic!("denied operation must not read input")
        }
    }

    #[test]
    fn approval_is_strictly_bound_and_short_lived() {
        let wire = serde_json::json!({
            "schema_version": 1, "uid": 1000, "device_id": uuid::Uuid::now_v7(),
            "leaf_sha256": "a".repeat(64), "issuer_pem_sha256": "b".repeat(64),
            "expires_unix": 200
        });
        let bytes = serde_json::to_vec(&wire).unwrap();
        assert!(parse_approval(&bytes, 1000, 100).is_some());
        assert!(parse_approval(&bytes, 1001, 100).is_none());
        assert!(parse_approval(&bytes, 0, 100).is_none());
        assert!(parse_approval(&bytes, 1000, 200).is_none());
        for (key, value) in [
            ("schema_version", serde_json::json!(2)),
            ("device_id", serde_json::json!(uuid::Uuid::nil())),
            ("leaf_sha256", serde_json::json!("B".repeat(64))),
            ("issuer_pem_sha256", serde_json::json!("short")),
            (
                "expires_unix",
                serde_json::json!(100 + MAX_APPROVAL_SECONDS + 1),
            ),
            ("path", serde_json::json!("/tmp/other")),
        ] {
            let mut invalid = wire.clone();
            invalid[key] = value;
            assert!(parse_approval(&serde_json::to_vec(&invalid).unwrap(), 1000, 100).is_none());
        }
        assert!(parse_approval(b"[]", 1000, 100).is_none());
        assert!(!import_local_reviewed_leaf(false, None, None, Unreadable));
        assert!(read_protected_approval(Path::new("relative")).is_none());
        assert!(read_protected_approval(Path::new("/dev/null")).is_none());
    }

    #[test]
    fn development_import_requires_exact_durable_pair_lineage() {
        use crate::enrollment_linux::{
            prepare_development_identity, reserve_development_pair_attempt,
        };
        let owner = fs::metadata("/proc/self").unwrap().uid();
        if owner == 0 {
            return;
        }
        let data = tempfile::tempdir().unwrap();
        let parent = data.path().join("lanveriq/enrollment");
        fs::create_dir_all(&parent).unwrap();
        fs::set_permissions(&parent, fs::Permissions::from_mode(0o700)).unwrap();
        let bundle = parent.join("agent");
        let original = if owner == 65534 { 1000 } else { 65534 };
        let prep = uuid::Uuid::now_v7();
        let pair = uuid::Uuid::now_v7();
        let prepared = prepare_development_identity(&bundle, prep, owner, original).unwrap();
        reserve_development_pair_attempt(&bundle, &prepared, pair).unwrap();
        let device = uuid::Uuid::now_v7();
        let receipt: PendingPairingReceipt = serde_json::from_value(serde_json::json!({
            "schema_version":1, "device_id":device, "request_id":uuid::Uuid::now_v7(),
            "enrollment_state":"pending_certificate", "server_time":"2026-12-02T00:00:00Z"
        }))
        .unwrap();
        let wire = serde_json::json!({
            "schema_version":2, "uid":owner, "device_id":device,
            "leaf_sha256":"a".repeat(64), "issuer_pem_sha256":"b".repeat(64),
            "expires_unix":220,
            "development":{
                "purpose":"development-import", "approval_id":uuid::Uuid::now_v7(),
                "prepare_approval_id":prep, "pair_approval_id":pair, "original_uid":original,
                "bundle_path_sha256":format!("{:x}", Sha256::digest(bundle.as_os_str().as_bytes())),
                "csr_sha256":prepared.csr_sha256, "spki_sha256":prepared.spki_sha256,
                "not_before_unix":100
            }
        });
        let parsed = parse_approval(&serde_json::to_vec(&wire).unwrap(), owner, 100).unwrap();
        let valid = |a: &Approval, now| {
            permits_local_write(
                &bundle,
                owner,
                a.development.as_ref(),
                "development-import",
                a.expires_unix,
                now,
            )
        };
        assert!(!valid(&parsed, 100)); // attempt alone is not a pairing receipt
        save_pending_receipt(&bundle, &receipt).unwrap();
        let key = fs::read(bundle.join("device-p256-private.pem")).unwrap();
        assert!(valid(&parsed, 100));
        assert!(!valid(&parsed, 220));
        assert!(!permits_local_write(
            &bundle,
            owner,
            None,
            "development-import",
            220,
            100
        ));
        assert!(!permits_local_write(
            &bundle,
            owner,
            parsed.development.as_ref(),
            "development-activate",
            220,
            100
        ));
        for (field, value) in [
            ("pair_approval_id", serde_json::json!(uuid::Uuid::now_v7())),
            ("csr_sha256", serde_json::json!("0".repeat(64))),
            ("spki_sha256", serde_json::json!("0".repeat(64))),
            ("bundle_path_sha256", serde_json::json!("0".repeat(64))),
        ] {
            let mut wrong = wire.clone();
            wrong["development"][field] = value;
            let bad = parse_approval(&serde_json::to_vec(&wrong).unwrap(), owner, 100).unwrap();
            assert!(!valid(&bad, 100));
        }
        let legacy = data.path().join("lanveriq/pki");
        fs::create_dir(&legacy).unwrap();
        let marker = legacy.join("original-marker");
        fs::write(&marker, b"original").unwrap();
        assert!(!valid(&parsed, 100));
        assert_eq!(fs::read(&marker).unwrap(), b"original");
        assert_eq!(
            fs::read(bundle.join("device-p256-private.pem")).unwrap(),
            key
        );
    }

    #[test]
    fn history_is_bounded_and_cannot_be_used_as_import_approval() {
        let bundle = Path::new("/data/lanveriq/enrollment/agent");
        let wire = serde_json::json!({
            "schema_version": 1, "purpose": "historical-observation", "uid": 1000,
            "device_id": uuid::Uuid::now_v7(),
            "bundle_path_sha256": format!("{:x}", Sha256::digest(bundle.as_os_str().as_bytes())),
            "leaf_sha256": "a".repeat(64), "issuer_pem_sha256": "b".repeat(64),
            "issued_unix": 100, "expires_unix": 100 + MAX_HISTORY_SECONDS
        });
        let bytes = serde_json::to_vec(&wire).unwrap();
        assert!(parse_history(&bytes, 1000, bundle, 100).is_some());
        assert!(parse_approval(&bytes, 1000, 100).is_none());
        assert!(parse_history(&bytes, 0, bundle, 100).is_none());
        assert!(parse_history(&bytes, 1001, bundle, 100).is_none());
        assert!(parse_history(&bytes, 1000, Path::new("/other"), 100).is_none());
        for (key, value) in [
            ("purpose", serde_json::json!("import")),
            ("schema_version", serde_json::json!(2)),
            ("device_id", serde_json::json!(uuid::Uuid::nil())),
            ("leaf_sha256", serde_json::json!("A".repeat(64))),
            ("issuer_pem_sha256", serde_json::json!("short")),
            ("issued_unix", serde_json::json!(101)),
            ("expires_unix", serde_json::json!(100)),
            ("expires_unix", serde_json::json!(101 + MAX_HISTORY_SECONDS)),
            ("extra", serde_json::json!(true)),
        ] {
            let mut invalid = wire.clone();
            invalid[key] = value;
            assert!(
                parse_history(&serde_json::to_vec(&invalid).unwrap(), 1000, bundle, 100).is_none()
            );
        }
    }

    fn openssl(args: &[&str]) {
        let out = Command::new("/usr/bin/openssl")
            .args(args)
            .env_clear()
            .output()
            .unwrap();
        assert!(out.status.success());
    }

    #[test]
    fn independent_approval_imports_only_the_original_reviewed_leaf() {
        let owner = fs::metadata("/proc/self").unwrap().uid();
        let parent = tempfile::tempdir().unwrap();
        fs::set_permissions(parent.path(), fs::Permissions::from_mode(0o700)).unwrap();
        let bundle = parent.path().join("agent");
        create_offline_p256_csr(&bundle).unwrap();
        let device = uuid::Uuid::now_v7();
        let receipt: PendingPairingReceipt = serde_json::from_value(serde_json::json!({
            "schema_version": 1, "device_id": device, "request_id": uuid::Uuid::now_v7(),
            "enrollment_state": "pending_certificate", "server_time": "2026-12-02T00:00:00Z"
        }))
        .unwrap();
        save_pending_receipt(&bundle, &receipt).unwrap();
        let issuer = parent.path().join(ISSUER_NAME);
        let issuer_key = parent.path().join("ca-key.pem");
        let leaf = parent.path().join("leaf.pem");
        let extensions = parent.path().join("ext");
        let csr = bundle.join("device-p256-request.pem");
        fs::write(
            &extensions,
            format!("basicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature\nextendedKeyUsage=clientAuth\nsubjectAltName=URI:urn:uuid:{device}\n"),
        )
        .unwrap();
        openssl(&[
            "req",
            "-x509",
            "-newkey",
            "ec",
            "-pkeyopt",
            "ec_paramgen_curve:P-256",
            "-nodes",
            "-sha256",
            "-days",
            "1",
            "-subj",
            "/CN=Synthetic Review Issuer",
            "-keyout",
            issuer_key.to_str().unwrap(),
            "-out",
            issuer.to_str().unwrap(),
            "-addext",
            "basicConstraints=critical,CA:TRUE",
            "-addext",
            "keyUsage=critical,keyCertSign,cRLSign",
        ]);
        fs::set_permissions(&issuer, fs::Permissions::from_mode(0o600)).unwrap();
        openssl(&[
            "x509",
            "-req",
            "-in",
            csr.to_str().unwrap(),
            "-CA",
            issuer.to_str().unwrap(),
            "-CAkey",
            issuer_key.to_str().unwrap(),
            "-set_serial",
            "1",
            "-days",
            "1",
            "-sha256",
            "-extfile",
            extensions.to_str().unwrap(),
            "-out",
            leaf.to_str().unwrap(),
        ]);
        let pem = fs::read_to_string(&leaf).unwrap();
        let leaf_der = Command::new("/usr/bin/openssl")
            .args(["x509", "-outform", "DER", "-in"])
            .arg(&leaf)
            .env_clear()
            .output()
            .unwrap();
        assert!(leaf_der.status.success());
        let mut approval = Approval {
            schema_version: 1,
            uid: owner,
            device_id: device,
            leaf_sha256: format!("{:x}", Sha256::digest(&leaf_der.stdout)),
            issuer_pem_sha256: format!("{:x}", Sha256::digest(fs::read(&issuer).unwrap())),
            expires_unix: 200,
            development: None,
        };
        let wire = serde_json::to_vec(&serde_json::json!({
            "fingerprint": approval.leaf_sha256, "pem": pem
        }))
        .unwrap();
        let target = bundle.join("client-leaf.pem");
        let key = bundle.join("device-p256-private.pem");
        let key_before = fs::read(&key).unwrap();
        let pending_before = fs::read(bundle.join("pending-device.json")).unwrap();
        approval.device_id = uuid::Uuid::now_v7();
        assert!(
            import_approved(&bundle, &approval, owner, Unreadable, || Some(100), || true).is_none()
        );
        approval.device_id = device;
        let saved = approval.issuer_pem_sha256.clone();
        approval.issuer_pem_sha256 = "0".repeat(64);
        assert!(
            import_approved(&bundle, &approval, owner, Unreadable, || Some(100), || true).is_none()
        );
        approval.issuer_pem_sha256 = saved;
        let mut wrong = serde_json::from_slice::<serde_json::Value>(&wire).unwrap();
        wrong["fingerprint"] = serde_json::json!("0".repeat(64));
        assert!(
            import_approved(
                &bundle,
                &approval,
                owner,
                &serde_json::to_vec(&wrong).unwrap()[..],
                || Some(100),
                || true,
            )
            .is_none()
        );
        assert!(
            import_approved(&bundle, &approval, owner, Unreadable, || Some(200), || true).is_none()
        );
        assert!(!target.exists());
        // Approval disappeared while the handoff was being read.
        assert!(
            import_approved(&bundle, &approval, owner, &wire[..], || Some(100), || false).is_none()
        );
        let clock = std::cell::Cell::new(100);
        assert!(
            import_approved(
                &bundle,
                &approval,
                owner,
                &wire[..],
                || Some(clock.replace(200)),
                || true,
            )
            .is_none()
        );
        assert!(!target.exists());
        assert!(
            import_approved(&bundle, &approval, owner, &wire[..], || Some(100), || true).is_some()
        );
        assert_eq!(fs::read_to_string(&target).unwrap(), pem);
        assert_eq!(
            observe_approved(&bundle, &approval, owner, || Some(100), || true),
            Some(EnrollmentStatus::ReviewedLeaf)
        );
        assert!(observe_approved(&bundle, &approval, owner, || Some(200), || true).is_none());
        assert!(observe_approved(&bundle, &approval, owner, || Some(100), || false).is_none());
        let clock = std::cell::Cell::new(100);
        assert!(
            observe_approved(
                &bundle,
                &approval,
                owner,
                || Some(clock.replace(200)),
                || true
            )
            .is_none()
        );
        let approved_device = approval.device_id;
        approval.device_id = uuid::Uuid::now_v7();
        assert!(observe_approved(&bundle, &approval, owner, || Some(100), || true).is_none());
        approval.device_id = approved_device;
        assert_eq!(
            inspect_enrollment_status(&bundle, None),
            EnrollmentStatus::ReconciliationRequired
        );
        assert!(
            import_approved(&bundle, &approval, owner, Unreadable, || Some(100), || true).is_none()
        );
        assert_eq!(fs::read(key).unwrap(), key_before);
        assert_eq!(
            fs::read(bundle.join("pending-device.json")).unwrap(),
            pending_before
        );
        assert!(!bundle.join("activation-intent.json").exists());
    }
}
