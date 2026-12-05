//! Explicit development-only loopback pairing in the actual Agent binary.
//! Independent root approval is required before reading a one-time token.
//! Never provisions trust, starts a daemon, or enables non-loopback networking.
use crate::{
    enrollment_input::PairingToken,
    enrollment_linux::{
        prepare_development_identity, reopen_prepared_development,
        reserve_development_pair_attempt, save_pending_receipt,
    },
    enrollment_local_review::{current_seconds, digest, read_protected_material},
    enrollment_status::{
        EnrollmentStatus, existing_runtime_namespaces_absent, inspect_enrollment_status,
        local_bundle_path,
    },
    transport::SyntheticPairingTransport,
};
use serde::Deserialize;
use sha2::{Digest, Sha256};
use std::{
    ffi::OsStr,
    fs,
    io::Read,
    os::unix::ffi::OsStrExt,
    os::unix::fs::{FileTypeExt, MetadataExt},
    path::Path,
};

const PREPARE_APPROVAL: &str = "/etc/lanveriq-agent/enrollment-prepare.json";
const APPROVAL: &str = "/etc/lanveriq-agent/enrollment-pair-loopback.json";
const SERVER_CA: &str = "/etc/lanveriq-agent/enrollment-pair-server-ca.pem";
const APPROVAL_LIMIT: usize = 4096;
const CA_LIMIT: usize = 16384;
const MAX_ACTION_SECONDS: u64 = 120;

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct PrepareApproval {
    schema_version: u32,
    purpose: String,
    uid: u32,
    original_uid: u32,
    bundle_path_sha256: String,
    approval_id: uuid::Uuid,
    not_before_unix: u64,
    expires_unix: u64,
}

fn valid_uuid(id: uuid::Uuid) -> bool {
    id.get_version_num() == 7 && id.get_variant() == uuid::Variant::RFC4122
}

fn isolated_uid(owner: u32, original: u32) -> bool {
    owner != 0 && owner != u32::MAX && original != 0 && original != u32::MAX && owner != original
}

fn active_window(start: u64, end: u64, now: u64) -> bool {
    start > 0 && start <= now && now < end && end - start <= MAX_ACTION_SECONDS
}

fn parse_prepare(bytes: &[u8], owner: u32, bundle: &Path, now: u64) -> Option<PrepareApproval> {
    if bytes.len() > APPROVAL_LIMIT {
        return None;
    }
    let a: PrepareApproval = serde_json::from_slice(bytes).ok()?;
    if a.schema_version != 1
        || a.purpose != "development-prepare"
        || a.uid != owner
        || !isolated_uid(owner, a.original_uid)
        || !valid_uuid(a.approval_id)
        || !bundle.is_absolute()
        || a.bundle_path_sha256 != sha(bundle.as_os_str().as_bytes())
        || !active_window(a.not_before_unix, a.expires_unix, now)
    {
        return None;
    }
    Some(a)
}

/// Explicit offline preparation under a dedicated, root-reviewed UID and
/// private data root. No token, network, trust installation or service start.
pub fn prepare_local_identity(
    confirmed: bool,
    data_home: Option<&OsStr>,
    home: Option<&OsStr>,
) -> bool {
    let result = (|| {
        if !confirmed {
            return None;
        }
        let owner = fs::metadata("/proc/self").ok()?.uid();
        let bundle = local_bundle_path(data_home, home)?;
        if !existing_runtime_namespaces_absent(&bundle)
            || inspect_enrollment_status(&bundle, None) != EnrollmentStatus::NotPrepared
        {
            return None;
        }
        let bytes = read_protected_material(Path::new(PREPARE_APPROVAL), APPROVAL_LIMIT)?;
        let a = parse_prepare(&bytes, owner, &bundle, current_seconds()?)?;
        if !existing_runtime_namespaces_absent(&bundle)
            || read_protected_material(Path::new(PREPARE_APPROVAL), APPROVAL_LIMIT).as_deref()
                != Some(bytes.as_slice())
            || !active_window(a.not_before_unix, a.expires_unix, current_seconds()?)
        {
            return None;
        }
        prepare_development_identity(&bundle, a.approval_id, owner, a.original_uid).ok()?;
        Some(())
    })();
    result.is_some()
}

/// Explicit read-only handoff for the independent approver. The fixed XDG
/// bundle and its exact prepared lineage are reopened; no secret, CSR PEM,
/// token, path, new approval or network operation is returned.
pub fn prepared_local_handoff(data_home: Option<&OsStr>, home: Option<&OsStr>) -> Option<String> {
    let owner = fs::metadata("/proc/self").ok()?.uid();
    let bundle = local_bundle_path(data_home, home)?;
    if owner == 0 || owner == u32::MAX || !existing_runtime_namespaces_absent(&bundle) {
        return None;
    }
    prepared_handoff(&bundle)
}

fn prepared_handoff(bundle: &Path) -> Option<String> {
    let (binding, _) = reopen_prepared_development(bundle).ok()?;
    Some(format!(
        "schema_version=1\npurpose=prepared-enrollment-observation\nuid={}\noriginal_uid={}\nprepare_approval_id={}\nbundle_path_sha256={}\ncsr_sha256={}\nspki_sha256={}\n",
        binding.uid,
        binding.original_uid,
        binding.approval_id,
        sha(bundle.as_os_str().as_bytes()),
        binding.csr_sha256,
        binding.spki_sha256
    ))
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct PairApproval {
    schema_version: u32,
    purpose: String,
    uid: u32,
    original_uid: u32,
    bundle_path_sha256: String,
    approval_id: uuid::Uuid,
    prepare_approval_id: uuid::Uuid,
    csr_sha256: String,
    spki_sha256: String,
    token_sha256: String,
    server_ca_sha256: String,
    policy_notice_version: i64,
    not_before_unix: u64,
    expires_unix: u64,
}

fn sha(bytes: &[u8]) -> String {
    format!("{:x}", Sha256::digest(bytes))
}

fn parse_approval(bytes: &[u8], owner: u32, bundle: &Path, now: u64) -> Option<PairApproval> {
    if bytes.len() > APPROVAL_LIMIT
        || bytes.iter().copied().find(|b| !b.is_ascii_whitespace()) != Some(b'{')
    {
        return None;
    }
    let approval: PairApproval = serde_json::from_slice(bytes).ok()?;
    if !isolated_uid(owner, approval.original_uid)
        || approval.uid != owner
        || approval.schema_version != 2
        || approval.purpose != "development-pair"
        || !valid_uuid(approval.approval_id)
        || !valid_uuid(approval.prepare_approval_id)
        || approval.approval_id == approval.prepare_approval_id
        || !digest(&approval.csr_sha256)
        || !digest(&approval.spki_sha256)
        || !bundle.is_absolute()
        || approval.bundle_path_sha256 != sha(bundle.as_os_str().as_bytes())
        || !digest(&approval.token_sha256)
        || !digest(&approval.server_ca_sha256)
        || approval.policy_notice_version < 1
        || !active_window(approval.not_before_unix, approval.expires_unix, now)
    {
        return None;
    }
    Some(approval)
}

// Pipe shape is not peer authentication. Root-managed approval and explicit
// consent are independent requirements. The caller must own EOF/deadline.
pub fn distinct_anonymous_pipes() -> bool {
    let pipe = |fd: &str| {
        let target = fs::read_link(fd).ok()?;
        if !fs::metadata(fd).ok()?.file_type().is_fifo()
            || !target.to_string_lossy().starts_with("pipe:[")
        {
            return None;
        }
        Some(target)
    };
    matches!(
        (pipe("/proc/self/fd/0"), pipe("/proc/self/fd/1")),
        (Some(input), Some(output)) if input != output
    )
}

// Pairing cannot generate a key. The independently approved CSR must
// already exist and match the Server's DER digest convention.
async fn pair_approved(
    bundle: &Path,
    approval: &PairApproval,
    ca: &[u8],
    reader: impl Read,
    now: impl Fn() -> Option<u64>,
    approval_current: impl FnOnce() -> bool,
) -> Option<()> {
    if !active_window(approval.not_before_unix, approval.expires_unix, now()?)
        || ca.is_empty()
        || ca.len() > CA_LIMIT
        || sha(ca) != approval.server_ca_sha256
    {
        return None;
    }
    let (binding, _) = reopen_prepared_development(bundle).ok()?;
    if binding.uid != approval.uid
        || binding.original_uid != approval.original_uid
        || binding.approval_id != approval.prepare_approval_id
        || binding.csr_sha256 != approval.csr_sha256
        || binding.spki_sha256 != approval.spki_sha256
    {
        return None;
    }
    let transport = SyntheticPairingTransport::new("https://enroll.lanveriq.internal", ca).ok()?;
    let token = PairingToken::read(reader).ok()?;
    if sha(token.as_str().as_bytes()) != approval.token_sha256
        || !active_window(approval.not_before_unix, approval.expires_unix, now()?)
        || !approval_current()
    {
        return None;
    }
    let csr = reserve_development_pair_attempt(bundle, &binding, approval.approval_id).ok()?;
    if !active_window(approval.not_before_unix, approval.expires_unix, now()?) {
        return None;
    }
    let receipt = transport
        .submit(true, token.as_str(), approval.policy_notice_version, &csr)
        .await
        .ok()?;
    save_pending_receipt(bundle, &receipt).ok()?;
    Some(())
}

/// Actual Linux Agent candidate; no arbitrary trust, token on argv, or
/// endpoint override. A lost response keeps the original prepared bundle.
/// Only separately authorized disposable development may provision this policy.
pub async fn pair_local_loopback(
    confirmed: bool,
    data_home: Option<&OsStr>,
    home: Option<&OsStr>,
    reader: impl Read,
) -> bool {
    if !confirmed {
        return false;
    }
    let Ok(meta) = fs::metadata("/proc/self") else {
        return false;
    };
    let owner = meta.uid();
    let Some(bundle) = local_bundle_path(data_home, home) else {
        return false;
    };
    // Never start a fresh ordinary pairing in a selected data root with
    // legacy runtime state, even when the new enrollment bundle is absent.
    if !existing_runtime_namespaces_absent(&bundle) {
        return false;
    }
    let Some(bytes) = read_protected_material(Path::new(APPROVAL), APPROVAL_LIMIT) else {
        return false;
    };
    let Some(now) = current_seconds() else {
        return false;
    };
    let Some(approval) = parse_approval(&bytes, owner, &bundle, now) else {
        return false;
    };
    let Some(ca) = read_protected_material(Path::new(SERVER_CA), CA_LIMIT) else {
        return false;
    };
    pair_approved(&bundle, &approval, &ca, reader, current_seconds, || {
        existing_runtime_namespaces_absent(&bundle)
            && read_protected_material(Path::new(APPROVAL), APPROVAL_LIMIT)
                .is_some_and(|value| value == bytes)
            && read_protected_material(Path::new(SERVER_CA), CA_LIMIT)
                .is_some_and(|value| value == ca)
    })
    .await
    .is_some()
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::os::unix::fs::PermissionsExt;

    struct Unreadable;
    impl Read for Unreadable {
        fn read(&mut self, _: &mut [u8]) -> std::io::Result<usize> {
            panic!("denied pairing must not read input")
        }
    }

    fn wire(bundle: &Path) -> serde_json::Value {
        serde_json::json!({
            "schema_version": 2,
            "purpose": "development-pair",
            "uid": 1000,
            "original_uid": 1001,
            "approval_id": "018f0000-0000-7000-8000-000000000001",
            "prepare_approval_id": "018f0000-0000-7000-8000-000000000002",
            "csr_sha256": "a".repeat(64),
            "spki_sha256": "b".repeat(64),
            "bundle_path_sha256": sha(bundle.as_os_str().as_bytes()),
            "token_sha256": sha("A".repeat(43).as_bytes()),
            "server_ca_sha256": sha(b"invalid certificate"),
            "policy_notice_version": 1,
            "not_before_unix": 100,
            "expires_unix": 200
        })
    }

    #[test]
    fn loopback_approval_is_strict_and_bound_to_exact_bundle() {
        let bundle = Path::new("/synthetic/enrollment/agent");
        let valid = wire(bundle);
        let bytes = serde_json::to_vec(&valid).unwrap();
        assert!(parse_approval(&bytes, 1000, bundle, 100).is_some());
        assert!(parse_approval(&bytes, 1001, bundle, 100).is_none());
        assert!(parse_approval(&bytes, 0, bundle, 100).is_none());
        assert!(parse_approval(&bytes, 1000, bundle, 200).is_none());
        assert!(parse_approval(&bytes, 1000, Path::new("/other/agent"), 100).is_none());
        for (key, value) in [
            ("schema_version", serde_json::json!(1)),
            ("original_uid", serde_json::json!(1000)),
            ("purpose", serde_json::json!("historical-observation")),
            ("csr_sha256", serde_json::json!("short")),
            ("spki_sha256", serde_json::json!("A".repeat(64))),
            (
                "prepare_approval_id",
                serde_json::json!("018f0000-0000-7000-8000-000000000001"),
            ),
            ("bundle_path_sha256", serde_json::json!("a".repeat(64))),
            ("token_sha256", serde_json::json!("A".repeat(64))),
            ("server_ca_sha256", serde_json::json!("short")),
            ("policy_notice_version", serde_json::json!(0)),
            ("expires_unix", serde_json::json!(401)),
            ("origin", serde_json::json!("https://other.example")),
        ] {
            let mut invalid = valid.clone();
            invalid[key] = value;
            assert!(
                parse_approval(&serde_json::to_vec(&invalid).unwrap(), 1000, bundle, 100).is_none()
            );
        }
        assert!(parse_approval(b"[]", 1000, bundle, 100).is_none());
    }

    #[test]
    fn preparation_approval_requires_independent_uid_and_exact_short_scope() {
        let bundle = Path::new("/synthetic/enrollment/agent");
        let wire = serde_json::json!({
            "schema_version": 1, "purpose": "development-prepare", "uid": 1000,
            "original_uid": 1001, "bundle_path_sha256": sha(bundle.as_os_str().as_bytes()),
            "approval_id": "018f0000-0000-7000-8000-000000000002",
            "not_before_unix": 100, "expires_unix": 220
        });
        let bytes = serde_json::to_vec(&wire).unwrap();
        assert!(parse_prepare(&bytes, 1000, bundle, 100).is_some());
        assert!(parse_prepare(&bytes, 1000, bundle, 220).is_none());
        assert!(parse_prepare(&bytes, 0, bundle, 100).is_none());
        assert!(parse_prepare(&bytes, 1001, bundle, 100).is_none());
        for (key, value) in [
            ("original_uid", serde_json::json!(1000)),
            ("expires_unix", serde_json::json!(221)),
            ("purpose", serde_json::json!("development-pair")),
            ("bundle_path_sha256", serde_json::json!("0".repeat(64))),
        ] {
            let mut bad = wire.clone();
            bad[key] = value;
            assert!(parse_prepare(&serde_json::to_vec(&bad).unwrap(), 1000, bundle, 100).is_none());
        }
        assert!(!prepare_local_identity(false, None, None));
    }

    #[test]
    fn preparation_preserves_exact_der_identity_and_reserves_only_one_attempt() {
        let owner = fs::metadata("/proc/self").unwrap().uid();
        if owner == 0 {
            return;
        }
        let parent = tempfile::tempdir().unwrap();
        fs::set_permissions(parent.path(), fs::Permissions::from_mode(0o700)).unwrap();
        let bundle = parent.path().join("agent");
        let prep = uuid::Uuid::now_v7();
        assert!(prepare_development_identity(&bundle, prep, owner, owner).is_err());
        assert!(!bundle.exists());
        let binding = prepare_development_identity(
            &bundle,
            prep,
            owner,
            if owner == 65534 { 1000 } else { 65534 },
        )
        .unwrap();
        let key = fs::read(bundle.join("device-p256-private.pem")).unwrap();
        let (observed, pem) = reopen_prepared_development(&bundle).unwrap();
        assert_eq!(observed, binding);
        assert!(digest(&binding.csr_sha256) && digest(&binding.spki_sha256));
        let handoff = prepared_handoff(&bundle).unwrap();
        assert_eq!(
            handoff,
            format!(
                "schema_version=1\npurpose=prepared-enrollment-observation\nuid={}\noriginal_uid={}\nprepare_approval_id={}\nbundle_path_sha256={}\ncsr_sha256={}\nspki_sha256={}\n",
                owner,
                binding.original_uid,
                prep,
                sha(bundle.as_os_str().as_bytes()),
                binding.csr_sha256,
                binding.spki_sha256
            )
        );
        assert!(!handoff.contains("PRIVATE KEY") && !handoff.contains("CERTIFICATE REQUEST"));
        assert!(!handoff.contains(bundle.to_str().unwrap()));
        assert_eq!(
            fs::read(bundle.join("device-p256-private.pem")).unwrap(),
            key
        );
        assert!(
            prepare_development_identity(
                &bundle,
                uuid::Uuid::now_v7(),
                owner,
                binding.original_uid
            )
            .is_err()
        );
        let mut wrong = binding.clone();
        wrong.csr_sha256 = "0".repeat(64);
        assert!(reserve_development_pair_attempt(&bundle, &wrong, uuid::Uuid::now_v7()).is_err());
        assert!(reserve_development_pair_attempt(&bundle, &binding, prep).is_err());
        assert_eq!(
            reserve_development_pair_attempt(&bundle, &binding, uuid::Uuid::now_v7()).unwrap(),
            pem
        );
        assert!(reopen_prepared_development(&bundle).is_err());
        assert!(prepared_handoff(&bundle).is_none());
        assert!(reserve_development_pair_attempt(&bundle, &binding, uuid::Uuid::now_v7()).is_err());
        assert_eq!(
            fs::read(bundle.join("device-p256-private.pem")).unwrap(),
            key
        );
        assert_eq!(
            inspect_enrollment_status(&bundle, None),
            EnrollmentStatus::ReconciliationRequired
        );
    }

    #[tokio::test]
    async fn ordinary_pairing_refuses_existing_runtime_namespace_before_input() {
        let parent = tempfile::tempdir().unwrap();
        let runtime_root = parent.path().join("lanveriq");
        let enrollment = runtime_root.join("enrollment");
        fs::create_dir_all(&enrollment).unwrap();
        fs::set_permissions(&enrollment, fs::Permissions::from_mode(0o700)).unwrap();
        let legacy = runtime_root.join("agent");
        fs::create_dir(&legacy).unwrap();
        let marker = legacy.join("device-id.txt");
        fs::write(&marker, b"existing-runtime-marker").unwrap();
        assert!(
            !pair_local_loopback(true, Some(parent.path().as_os_str()), None, Unreadable).await
        );
        assert!(!enrollment.join("agent").exists());
        assert_eq!(fs::read(&marker).unwrap(), b"existing-runtime-marker");
    }

    #[tokio::test]
    async fn denied_or_invalid_pairing_never_creates_identity() {
        let parent = tempfile::tempdir().unwrap();
        fs::set_permissions(parent.path(), fs::Permissions::from_mode(0o700)).unwrap();
        let bundle = parent.path().join("agent");
        let ca = b"invalid certificate";
        let bytes = serde_json::to_vec(&wire(&bundle)).unwrap();
        let approval = parse_approval(&bytes, 1000, &bundle, 100).unwrap();
        let frame = format!("{}\n", "A".repeat(43));
        let wrong = format!("{}\n", "B".repeat(42) + "A");
        assert!(!pair_local_loopback(false, None, None, Unreadable).await);
        assert!(
            pair_approved(
                &bundle,
                &approval,
                b"wrong CA",
                Unreadable,
                || Some(100),
                || true
            )
            .await
            .is_none()
        );
        assert!(
            pair_approved(&bundle, &approval, ca, Unreadable, || Some(200), || true)
                .await
                .is_none()
        );
        for (body, current) in [
            (&wrong[..], true),
            ("invalid", true),
            (&frame[..], false),
            (&frame[..], true),
        ] {
            assert!(
                pair_approved(
                    &bundle,
                    &approval,
                    ca,
                    body.as_bytes(),
                    || Some(100),
                    || current
                )
                .await
                .is_none()
            );
            assert!(!bundle.exists());
        }
        let clock = std::cell::Cell::new(100);
        assert!(
            pair_approved(
                &bundle,
                &approval,
                ca,
                frame.as_bytes(),
                || Some(clock.replace(200)),
                || true,
            )
            .await
            .is_none()
        );
        assert!(!bundle.exists());
    }
}
