//! Explicit offline enrollment status projection for a future trusted UI parent.
//! Never creates or replaces material, sends requests, or authorizes a service.
//! No UUID, fingerprint, filesystem path, key, or raw error in the projection.
//! An authorized caller must supply the independently trusted issuer and review
//! fingerprint; local receipt contents alone do not establish remote trust.

use crate::enrollment_linux::{
    inspect_activation_intent, inspect_activation_observation, inspect_reviewed_leaf,
    reopen_pending_receipt,
};
use std::{
    ffi::OsStr,
    fs, io,
    os::unix::fs::MetadataExt,
    path::{Path, PathBuf},
};

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum EnrollmentStatus {
    NotPrepared,
    AwaitingReview,
    ReviewedLeaf,
    ActivationUnconfirmed,
    HistoricalAcceptance,
    ReconciliationRequired,
}

impl EnrollmentStatus {
    pub const fn code(self) -> &'static str {
        match self {
            Self::NotPrepared => "NOT_PREPARED",
            Self::AwaitingReview => "AWAITING_REVIEW",
            Self::ReviewedLeaf => "REVIEWED_LEAF",
            Self::ActivationUnconfirmed => "ACTIVATION_UNCONFIRMED",
            Self::HistoricalAcceptance => "HISTORICAL_ACCEPTANCE",
            Self::ReconciliationRequired => "RECONCILIATION_REQUIRED",
        }
    }
}

/// Independently authenticated registration evidence. Never derive this
/// fingerprint from an untrusted local leaf or an activation-intent file.
pub struct ReviewedTrust<'a> {
    pub issuer: &'a Path,
    pub fingerprint: &'a str,
}

fn private_directory(path: &Path, owner: u32) -> bool {
    path.is_absolute()
        && fs::canonicalize(path).is_ok_and(|value| value == path)
        && fs::symlink_metadata(path)
            .is_ok_and(|m| m.is_dir() && m.uid() == owner && m.mode() & 0o777 == 0o700)
}

fn present(path: &Path) -> io::Result<bool> {
    match fs::symlink_metadata(path) {
        Ok(_) => Ok(true),
        Err(e) if e.kind() == io::ErrorKind::NotFound => Ok(false),
        Err(e) => Err(e),
    }
}

/// Historical observation only: not current registration or certificate
/// epoch, not proof of online status, and never an authorization decision.
/// The bundle must be exclusively owned by the same user, as in the existing
/// enrollment custody functions; hostile same-UID processes are out of scope.
pub fn inspect_enrollment_status(
    bundle: &Path,
    trust: Option<ReviewedTrust<'_>>,
) -> EnrollmentStatus {
    inspect(bundle, trust).unwrap_or(EnrollmentStatus::ReconciliationRequired)
}

// Fixed, development-local layout. No caller-supplied bundle path, search
// of other identities, migration, issuer, fingerprint, or network target.
pub(crate) fn local_bundle_path(
    data_home: Option<&OsStr>,
    home: Option<&OsStr>,
) -> Option<PathBuf> {
    let data = match data_home.filter(|value| !value.is_empty()) {
        Some(value) => PathBuf::from(value),
        None => Path::new(home?).join(".local/share"),
    };
    if !data.is_absolute() {
        return None;
    }
    Some(data.join("lanveriq/enrollment/agent"))
}

/// Explicit read-only CLI projection of the standard XDG enrollment store.
/// No independently reviewed trust is available here: an imported leaf or
/// acceptance record must not be elevated to an authenticated status.
/// Missing/unsafe parent is reconciliation, not proof that no identity exists.
pub fn inspect_local_enrollment_status(
    data_home: Option<&OsStr>,
    home: Option<&OsStr>,
) -> EnrollmentStatus {
    let Ok(owner) = fs::metadata("/proc/self").map(|meta| meta.uid()) else {
        return EnrollmentStatus::ReconciliationRequired;
    };
    if owner == 0 {
        return EnrollmentStatus::ReconciliationRequired;
    }
    let Some(bundle) = local_bundle_path(data_home, home) else {
        return EnrollmentStatus::ReconciliationRequired;
    };
    inspect_enrollment_status(&bundle, None)
}

fn inspect(bundle: &Path, trust: Option<ReviewedTrust<'_>>) -> Option<EnrollmentStatus> {
    use EnrollmentStatus::*;
    let owner = fs::metadata("/proc/self").ok()?.uid();
    let parent = bundle.parent()?;
    // A missing bundle is not evidence of an empty identity store unless
    // the caller's exact, canonical owner-private parent is accessible.
    if !bundle.is_absolute() || !private_directory(parent, owner) {
        return None;
    }
    let name = bundle.file_name()?.to_str()?;
    if name.is_empty()
        || name.len() > 64
        || !name.as_bytes()[0].is_ascii_alphanumeric()
        || !name
            .bytes()
            .all(|c| c.is_ascii_alphanumeric() || matches!(c, b'.' | b'_' | b'-'))
        || bundle != parent.join(name)
    {
        return None;
    }
    if !present(bundle).ok()? {
        return Some(NotPrepared);
    }
    if !private_directory(bundle, owner) {
        return None;
    }
    // Presence is never treated as validity. Fixed staging residues denote
    // interrupted custody even when a published target also exists.
    for name in [
        ".pending-device.staging",
        ".client-leaf.staging",
        ".activation-intent.staging",
        ".activation-accepted.staging",
    ] {
        if present(&bundle.join(name)).ok()? {
            return None;
        }
    }
    reopen_pending_receipt(bundle).ok()?;
    let leaf = present(&bundle.join("client-leaf.pem")).ok()?;
    let intent = present(&bundle.join("activation-intent.json")).ok()?;
    let accepted = present(&bundle.join("activation-accepted.json")).ok()?;
    if !leaf {
        return if intent || accepted {
            None
        } else {
            Some(AwaitingReview)
        };
    }
    let trust = trust?;
    match (intent, accepted) {
        (false, false) => {
            inspect_reviewed_leaf(bundle, trust.issuer, trust.fingerprint).ok()?;
            Some(ReviewedLeaf)
        }
        (true, false) => {
            inspect_activation_intent(bundle, trust.issuer, trust.fingerprint).ok()?;
            Some(ActivationUnconfirmed)
        }
        (false, true) => None,
        (true, true) => {
            inspect_activation_observation(bundle, trust.issuer, trust.fingerprint).ok()?;
            Some(HistoricalAcceptance)
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{
        enrollment_linux::{create_offline_p256_csr, save_pending_receipt},
        transport::parse_pairing_receipt,
    };
    use std::os::unix::fs::{PermissionsExt, symlink};

    fn root() -> tempfile::TempDir {
        let root = tempfile::tempdir().unwrap();
        fs::set_permissions(root.path(), fs::Permissions::from_mode(0o700)).unwrap();
        root
    }

    fn pending(bundle: &Path) {
        create_offline_p256_csr(bundle).unwrap();
        let wire = serde_json::json!({
            "schema_version": 1,
            "device_id": uuid::Uuid::now_v7(),
            "request_id": uuid::Uuid::now_v7(),
            "enrollment_state": "pending_certificate",
            "server_time": "2026-12-02T03:00:00Z"
        });
        let receipt = parse_pairing_receipt(202, &serde_json::to_vec(&wire).unwrap()).unwrap();
        save_pending_receipt(bundle, &receipt).unwrap();
    }

    #[test]
    fn standard_bundle_path_is_fixed_and_absolute() {
        assert_eq!(
            local_bundle_path(Some(OsStr::new("/data")), Some(OsStr::new("/home/user"))),
            Some(PathBuf::from("/data/lanveriq/enrollment/agent"))
        );
        assert_eq!(
            local_bundle_path(None, Some(OsStr::new("/home/user"))),
            Some(PathBuf::from(
                "/home/user/.local/share/lanveriq/enrollment/agent"
            ))
        );
        assert!(local_bundle_path(Some(OsStr::new("relative")), None).is_none());
        assert!(local_bundle_path(None, Some(OsStr::new("relative"))).is_none());
        assert!(local_bundle_path(None, None).is_none());
    }

    #[test]
    fn missing_bundle_is_distinct_from_unknown_existing_identity() {
        let root = root();
        let bundle = root.path().join("agent");
        assert_eq!(
            inspect_enrollment_status(&bundle, None),
            EnrollmentStatus::NotPrepared
        );
        create_offline_p256_csr(&bundle).unwrap();
        assert_eq!(
            inspect_enrollment_status(&bundle, None),
            EnrollmentStatus::ReconciliationRequired
        );
        assert!(bundle.join("device-p256-private.pem").is_file());
        assert!(!bundle.join("pending-device.json").exists());
    }

    #[test]
    fn pending_observation_requires_original_csr_and_no_interrupted_staging() {
        let root = root();
        let bundle = root.path().join("agent");
        pending(&bundle);
        let before = fs::read(bundle.join("pending-device.json")).unwrap();
        assert_eq!(
            inspect_enrollment_status(&bundle, None),
            EnrollmentStatus::AwaitingReview
        );
        fs::write(bundle.join(".activation-intent.staging"), b"partial").unwrap();
        assert_eq!(
            inspect_enrollment_status(&bundle, None),
            EnrollmentStatus::ReconciliationRequired
        );
        assert_eq!(
            fs::read(bundle.join("pending-device.json")).unwrap(),
            before
        );
        assert!(bundle.join(".activation-intent.staging").is_file());
    }

    #[test]
    fn untrusted_leaf_or_orphan_accepted_record_never_claims_activation() {
        let root = root();
        let bundle = root.path().join("agent");
        pending(&bundle);
        let accepted = bundle.join("activation-accepted.json");
        fs::write(&accepted, b"{}").unwrap();
        assert_eq!(
            inspect_enrollment_status(&bundle, None),
            EnrollmentStatus::ReconciliationRequired
        );
        fs::remove_file(accepted).unwrap();
        fs::write(bundle.join("client-leaf.pem"), b"unverified").unwrap();
        assert_eq!(
            inspect_enrollment_status(&bundle, None),
            EnrollmentStatus::ReconciliationRequired
        );
    }

    #[test]
    fn unsafe_or_aliased_location_never_reports_empty() {
        let root = root();
        let bundle = root.path().join("agent");
        symlink(root.path().join("missing"), &bundle).unwrap();
        assert_eq!(
            inspect_enrollment_status(&bundle, None),
            EnrollmentStatus::ReconciliationRequired
        );
        assert_eq!(
            inspect_enrollment_status(&root.path().join("unknown/agent"), None),
            EnrollmentStatus::ReconciliationRequired
        );
        fs::set_permissions(root.path(), fs::Permissions::from_mode(0o755)).unwrap();
        assert_eq!(
            inspect_enrollment_status(&root.path().join("empty"), None),
            EnrollmentStatus::ReconciliationRequired
        );
    }
}
