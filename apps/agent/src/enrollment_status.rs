//! Explicit offline enrollment status projection for a future trusted UI parent.
//! Never creates or replaces material, sends requests, or authorizes a service.
//! No UUID, fingerprint, filesystem path, key, or raw error in the projection.
//! An authorized caller must supply the independently trusted issuer and review
//! fingerprint; local receipt contents alone do not establish remote trust.

use crate::enrollment_linux::{
    inspect_activation_intent, inspect_activation_observation, inspect_reviewed_leaf,
    reopen_pending_receipt, reopen_prepared_development,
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
    PreparedCsr,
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
            Self::PreparedCsr => "CSR_PREPARED",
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

pub(crate) fn private_directory(path: &Path, owner: u32) -> bool {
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

// The ordinary XDG enrollment bundle and the existing local runtime store
// are different layouts. An empty new bundle must not imply that an
// existing data root is safe to pair. Check fixed sibling namespaces only;
// never read, copy, migrate or delete legacy credentials or queues.
// This is a selected-data-root refusal, not a host-wide inventory or grant.
pub(crate) fn existing_runtime_namespaces_absent(bundle: &Path) -> bool {
    let Some(parent) = bundle.parent() else {
        return false;
    };
    let Some(root) = parent.parent() else {
        return false;
    };
    if bundle != root.join("enrollment/agent")
        || root.file_name() != Some(OsStr::new("lanveriq"))
        || !root.is_absolute()
        || fs::canonicalize(root).ok().as_deref() != Some(root)
    {
        return false;
    }
    ["agent", "pki"]
        .iter()
        .all(|name| matches!(present(&root.join(name)), Ok(false)))
}

fn inspect_ordinary_pairing_candidate(bundle: &Path) -> EnrollmentStatus {
    let status = inspect_enrollment_status(bundle, None);
    if matches!(
        status,
        EnrollmentStatus::NotPrepared | EnrollmentStatus::PreparedCsr
    ) && !existing_runtime_namespaces_absent(bundle)
    {
        EnrollmentStatus::ReconciliationRequired
    } else {
        status
    }
}

/// Metadata only, for a first enrollment. A successful result means only
/// that the selected private layout is empty, never authority to prepare.
pub fn diagnose_local_layout(
    data_home: Option<&OsStr>,
    home: Option<&OsStr>,
) -> Result<(), &'static str> {
    const UNSAFE: &str = "UNSAFE_ENROLLMENT_LAYOUT";
    const MISSING: &str = "ENROLLMENT_PARENT_MISSING";
    let owner = fs::metadata("/proc/self").map_err(|_| UNSAFE)?.uid();
    if owner == 0 {
        return Err("ORDINARY_USER_REQUIRED");
    }
    let bundle = local_bundle_path(data_home, home).ok_or(UNSAFE)?;
    let parent = bundle.parent().ok_or(UNSAFE)?;
    let root = parent.parent().ok_or(UNSAFE)?;
    if !present(root).map_err(|_| UNSAFE)? {
        return Err(MISSING);
    }
    if !private_directory(root, owner) {
        return Err(UNSAFE);
    }
    if !existing_runtime_namespaces_absent(&bundle) {
        return Err("EXISTING_RUNTIME_PROTECTED");
    }
    if !present(parent).map_err(|_| UNSAFE)? {
        return Err(MISSING);
    }
    if !private_directory(parent, owner) {
        return Err(UNSAFE);
    }
    if present(&bundle).map_err(|_| UNSAFE)? {
        return Err("ENROLLMENT_MATERIAL_PROTECTED");
    }
    Ok(())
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
    inspect_ordinary_pairing_candidate(&bundle)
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
    if !present(&bundle.join("pending-device.json")).ok()? {
        return reopen_prepared_development(bundle)
            .ok()
            .map(|_| PreparedCsr);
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
    fn ordinary_empty_bundle_does_not_override_existing_runtime_namespaces() {
        let dir = root();
        let runtime_root = dir.path().join("lanveriq");
        let parent = runtime_root.join("enrollment");
        fs::create_dir_all(&parent).unwrap();
        fs::set_permissions(&parent, fs::Permissions::from_mode(0o700)).unwrap();
        let bundle = parent.join("agent");
        assert!(existing_runtime_namespaces_absent(&bundle));
        assert_eq!(
            inspect_ordinary_pairing_candidate(&bundle),
            EnrollmentStatus::NotPrepared
        );
        let legacy = runtime_root.join("agent");
        fs::create_dir(&legacy).unwrap();
        let marker = legacy.join("device-id.txt");
        fs::write(&marker, b"existing-runtime-marker").unwrap();
        assert!(!existing_runtime_namespaces_absent(&bundle));
        assert_eq!(
            inspect_ordinary_pairing_candidate(&bundle),
            EnrollmentStatus::ReconciliationRequired
        );
        assert_eq!(fs::read(&marker).unwrap(), b"existing-runtime-marker");
        assert!(!bundle.exists());

        // A dangling legacy PKI symlink is presence, never proof of absence.
        fs::remove_file(&marker).unwrap();
        fs::remove_dir(&legacy).unwrap();
        symlink(runtime_root.join("missing"), runtime_root.join("pki")).unwrap();
        assert!(!existing_runtime_namespaces_absent(&bundle));
        assert_eq!(
            inspect_ordinary_pairing_candidate(&bundle),
            EnrollmentStatus::ReconciliationRequired
        );
        assert!(fs::symlink_metadata(runtime_root.join("pki")).is_ok());
        assert!(!bundle.exists());
    }

    #[test]
    fn existing_runtime_refusal_does_not_hide_valid_pending_observation() {
        let dir = root();
        let runtime_root = dir.path().join("lanveriq");
        let parent = runtime_root.join("enrollment");
        fs::create_dir_all(&parent).unwrap();
        fs::set_permissions(&parent, fs::Permissions::from_mode(0o700)).unwrap();
        let bundle = parent.join("agent");
        pending(&bundle);
        fs::create_dir(runtime_root.join("agent")).unwrap();
        assert!(!existing_runtime_namespaces_absent(&bundle));
        assert_eq!(
            inspect_ordinary_pairing_candidate(&bundle),
            EnrollmentStatus::AwaitingReview
        );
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
