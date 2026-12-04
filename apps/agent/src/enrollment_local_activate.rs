//! Independently approved one-shot development activation. No service launch,
//! arbitrary destination, trust provisioning, automatic retry or key replacement.
use crate::{
    enrollment_execution::EnrollmentExecution,
    enrollment_linux::{private_material, reopen_pending_receipt},
    enrollment_local_review::{
        DevelopmentWriteBinding, current_seconds, digest, permits_local_write,
        read_protected_material,
    },
    enrollment_status::{
        EnrollmentStatus, ReviewedTrust, inspect_enrollment_status, local_bundle_path,
    },
};
use serde::Deserialize;
use sha2::{Digest, Sha256};
use std::{
    ffi::OsStr,
    fs,
    io::Read,
    os::unix::{ffi::OsStrExt, fs::MetadataExt},
    path::Path,
};

const APPROVAL: &str = "/etc/lanveriq-agent/enrollment-activate-loopback.json";
const SERVER_CA: &str = "/etc/lanveriq-agent/enrollment-activate-server-ca.pem";
const MAX_REMAINING_SECONDS: u64 = 300;

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct ActivationApproval {
    schema_version: u32,
    uid: u32,
    device_id: uuid::Uuid,
    bundle_path_sha256: String,
    leaf_sha256: String,
    issuer_pem_sha256: String,
    server_ca_sha256: String,
    expires_unix: u64,
    #[serde(default)]
    development: Option<DevelopmentWriteBinding>,
}

fn sha(bytes: &[u8]) -> String {
    format!("{:x}", Sha256::digest(bytes))
}

fn parse_approval(bytes: &[u8], owner: u32, bundle: &Path, now: u64) -> Option<ActivationApproval> {
    if bytes.len() > 4096 || bytes.iter().copied().find(|b| !b.is_ascii_whitespace()) != Some(b'{')
    {
        return None;
    }
    let approval: ActivationApproval = serde_json::from_slice(bytes).ok()?;
    if owner == 0
        || owner == u32::MAX
        || approval.uid != owner
        || !matches!(
            (approval.schema_version, &approval.development),
            (1, None) | (2, Some(_))
        )
        || approval.device_id.get_version_num() != 7
        || approval.device_id.get_variant() != uuid::Variant::RFC4122
        || approval.development.as_ref().is_some_and(|binding| {
            !binding.valid("development-activate", owner, approval.expires_unix, now)
        })
        || !bundle.is_absolute()
        || approval.bundle_path_sha256 != sha(bundle.as_os_str().as_bytes())
        || !digest(&approval.leaf_sha256)
        || !digest(&approval.issuer_pem_sha256)
        || !digest(&approval.server_ca_sha256)
        || approval.expires_unix <= now
        || approval.expires_unix - now > MAX_REMAINING_SECONDS
    {
        return None;
    }
    Some(approval)
}

impl ActivationApproval {
    fn permits(&self, bundle: &Path, issuer: &Path, server_ca: &[u8], now: u64) -> bool {
        self.expires_unix > now
            && !server_ca.is_empty()
            && server_ca.len() <= 16384
            && sha(server_ca) == self.server_ca_sha256
            && private_material(issuer, self.uid, 16384)
                .is_ok_and(|bytes| sha(&bytes) == self.issuer_pem_sha256)
            && reopen_pending_receipt(bundle)
                .is_ok_and(|pending| pending.device_id == self.device_id)
            && inspect_enrollment_status(
                bundle,
                Some(ReviewedTrust {
                    issuer,
                    fingerprint: &self.leaf_sha256,
                }),
            ) == EnrollmentStatus::ReviewedLeaf
    }
}

// The input is a fixed operation acknowledgement, not another trust source.
// Reject surplus bytes and require EOF; the trusted caller owns the deadline.
fn exact_activation_frame(reader: impl Read) -> bool {
    let mut frame = Vec::new();
    reader.take(10).read_to_end(&mut frame).is_ok() && frame == b"ACTIVATE\n"
}

async fn activate_approved(
    bundle: &Path,
    approval: &ActivationApproval,
    server_ca: &[u8],
    reader: impl Read,
    now: impl Fn() -> Option<u64>,
    approval_current: impl FnOnce() -> bool,
) -> Option<()> {
    let issuer = bundle.parent()?.join("reviewed-client-ca.pem");
    if !approval.permits(bundle, &issuer, server_ca, now()?)
        || !exact_activation_frame(reader)
        || !approval_current()
        || !approval.permits(bundle, &issuer, server_ca, now()?)
    {
        return None;
    }
    // The shared executor validates the client identity and TLS material,
    // then durably publishes an exclusive intent before sending one mTLS
    // request. An intent-only outcome must never be retried automatically.
    EnrollmentExecution::new(bundle)
        .activate_synthetic_once(
            true,
            ReviewedTrust {
                issuer: &issuer,
                fingerprint: &approval.leaf_sha256,
            },
            server_ca,
        )
        .await
        .ok()
}

/// Separate OS-managed approval; an import approval alone cannot activate.
/// Pipe shape is not peer authentication. No approval is created here.
/// Assumes exclusive same-user custody and trusted concurrent root updates.
pub async fn activate_local_loopback(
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
    let Some(bundle) = local_bundle_path(data_home, home) else {
        return false;
    };
    let Some(bytes) = read_protected_material(Path::new(APPROVAL), 4096) else {
        return false;
    };
    let Some(now) = current_seconds() else {
        return false;
    };
    let Some(approval) = parse_approval(&bytes, meta.uid(), &bundle, now) else {
        return false;
    };
    let Some(ca) = read_protected_material(Path::new(SERVER_CA), 16384) else {
        return false;
    };
    let permits = || {
        current_seconds().is_some_and(|now| {
            permits_local_write(
                &bundle,
                meta.uid(),
                approval.development.as_ref(),
                "development-activate",
                approval.expires_unix,
                now,
            )
        })
    };
    if !permits() {
        return false;
    }
    activate_approved(&bundle, &approval, &ca, reader, current_seconds, || {
        permits()
            && read_protected_material(Path::new(APPROVAL), 4096)
                .is_some_and(|value| value == bytes)
            && read_protected_material(Path::new(SERVER_CA), 16384).is_some_and(|value| value == ca)
    })
    .await
    .is_some()
}

#[cfg(test)]
mod tests {
    use super::*;

    struct Unreadable;
    impl Read for Unreadable {
        fn read(&mut self, _: &mut [u8]) -> std::io::Result<usize> {
            panic!("denied activation must not read input")
        }
    }

    fn wire(bundle: &Path) -> serde_json::Value {
        serde_json::json!({
            "schema_version": 1, "uid": 1000, "device_id": uuid::Uuid::now_v7(),
            "bundle_path_sha256": sha(bundle.as_os_str().as_bytes()),
            "leaf_sha256": "a".repeat(64),
            "issuer_pem_sha256": "b".repeat(64),
            "server_ca_sha256": sha(b"invalid certificate"),
            "expires_unix": 200
        })
    }

    #[test]
    fn activation_approval_is_distinct_and_strict() {
        let bundle = Path::new("/synthetic/enrollment/agent");
        let valid = wire(bundle);
        let bytes = serde_json::to_vec(&valid).unwrap();
        assert!(parse_approval(&bytes, 1000, bundle, 100).is_some());
        assert!(parse_approval(&bytes, 0, bundle, 100).is_none());
        assert!(parse_approval(&bytes, 1001, bundle, 100).is_none());
        assert!(parse_approval(&bytes, 1000, bundle, 200).is_none());
        assert!(parse_approval(&bytes, 1000, Path::new("/other/agent"), 100).is_none());
        for (key, value) in [
            ("schema_version", serde_json::json!(2)),
            ("device_id", serde_json::json!(uuid::Uuid::nil())),
            ("leaf_sha256", serde_json::json!("A".repeat(64))),
            ("issuer_pem_sha256", serde_json::json!("short")),
            ("server_ca_sha256", serde_json::json!("")),
            ("expires_unix", serde_json::json!(401)),
            ("origin", serde_json::json!("https://other.example")),
        ] {
            let mut invalid = valid.clone();
            invalid[key] = value;
            assert!(
                parse_approval(&serde_json::to_vec(&invalid).unwrap(), 1000, bundle, 100).is_none()
            );
        }
        let mut import_only = valid;
        import_only
            .as_object_mut()
            .unwrap()
            .remove("server_ca_sha256");
        assert!(
            parse_approval(
                &serde_json::to_vec(&import_only).unwrap(),
                1000,
                bundle,
                100
            )
            .is_none()
        );
    }

    #[test]
    fn activation_frame_is_exact_and_bounded() {
        assert!(exact_activation_frame(&b"ACTIVATE\n"[..]));
        for invalid in [
            &b""[..],
            &b"ACTIVATE"[..],
            &b"ACTIVATE\r\n"[..],
            &b"ACTIVATE\nextra"[..],
        ] {
            assert!(!exact_activation_frame(invalid));
        }
    }

    #[tokio::test]
    async fn missing_reviewed_identity_or_consent_never_creates_a_bundle() {
        let root = tempfile::tempdir().unwrap();
        let bundle = root.path().join("agent");
        let bytes = serde_json::to_vec(&wire(&bundle)).unwrap();
        let approval = parse_approval(&bytes, 1000, &bundle, 100).unwrap();
        assert!(!activate_local_loopback(false, None, None, Unreadable).await);
        assert!(
            activate_approved(
                &bundle,
                &approval,
                b"invalid certificate",
                Unreadable,
                || Some(100),
                || true,
            )
            .await
            .is_none()
        );
        assert!(!bundle.exists());
    }
}
