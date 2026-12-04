//! Explicit development-only loopback pairing in the actual Agent binary.
//! Independent root approval is required before reading a one-time token.
//! Never provisions trust, starts a daemon, or enables non-loopback networking.
use crate::{
    enrollment_execution::EnrollmentExecution,
    enrollment_input::PairingToken,
    enrollment_local_review::{current_seconds, digest, read_protected_material},
    enrollment_status::{
        EnrollmentStatus, existing_runtime_namespaces_absent, inspect_enrollment_status,
        local_bundle_path,
    },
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

const APPROVAL: &str = "/etc/lanveriq-agent/enrollment-pair-loopback.json";
const SERVER_CA: &str = "/etc/lanveriq-agent/enrollment-pair-server-ca.pem";
const APPROVAL_LIMIT: usize = 4096;
const CA_LIMIT: usize = 16384;
const MAX_REMAINING_SECONDS: u64 = 300;

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct PairApproval {
    schema_version: u32,
    uid: u32,
    bundle_path_sha256: String,
    token_sha256: String,
    server_ca_sha256: String,
    policy_notice_version: i64,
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
    if owner == 0
        || approval.uid != owner
        || approval.schema_version != 1
        || !bundle.is_absolute()
        || approval.bundle_path_sha256 != sha(bundle.as_os_str().as_bytes())
        || !digest(&approval.token_sha256)
        || !digest(&approval.server_ca_sha256)
        || approval.policy_notice_version < 1
        || approval.expires_unix <= now
        || approval.expires_unix - now > MAX_REMAINING_SECONDS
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

// No preparation before independent approval, exact token and CA validation.
// Exclusive same-user custody and trusted root/package updates are assumed.
async fn pair_approved(
    bundle: &Path,
    approval: &PairApproval,
    ca: &[u8],
    reader: impl Read,
    now: impl Fn() -> Option<u64>,
    approval_current: impl FnOnce() -> bool,
) -> Option<()> {
    if approval.expires_unix <= now()?
        || ca.is_empty()
        || ca.len() > CA_LIMIT
        || sha(ca) != approval.server_ca_sha256
        || inspect_enrollment_status(bundle, None) != EnrollmentStatus::NotPrepared
    {
        return None;
    }
    let token = PairingToken::read(reader).ok()?;
    if sha(token.as_str().as_bytes()) != approval.token_sha256
        || approval.expires_unix <= now()?
        || !approval_current()
        || inspect_enrollment_status(bundle, None) != EnrollmentStatus::NotPrepared
    {
        return None;
    }
    // Reuse the existing TLS1.3 synthetic transport, hard-resolved to
    // 127.0.0.1:443; no system CA fallback, proxy, redirect or retry.
    EnrollmentExecution::new(bundle)
        .pair_synthetic_once(true, token.as_str(), approval.policy_notice_version, ca)
        .await
        .ok()?;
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
            "schema_version": 1,
            "uid": 1000,
            "bundle_path_sha256": sha(bundle.as_os_str().as_bytes()),
            "token_sha256": sha("A".repeat(43).as_bytes()),
            "server_ca_sha256": sha(b"invalid certificate"),
            "policy_notice_version": 1,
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
            ("schema_version", serde_json::json!(2)),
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
