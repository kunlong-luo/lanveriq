//! Linux-only, explicit and offline P-256 enrollment preparation.
//!
//! Uses the installed, supported OpenSSL CLI rather than implementing
//! ECDSA, PKCS#8, or PKCS#10 ASN.1 internally. No service/scheduler calls
//! this function; no endpoint, token, network or employee data is accessed.
//! A dedicated service-owned parent directory and OpenSSL 3 are prerequisites.
//! This is mode-0600 file custody, NOT a hardware-backed/non-exportable key.
use crate::transport::{
    ActivationRequest, AgentTlsTransport, DeliveryDisposition, PendingPairingReceipt,
    parse_pairing_receipt,
};
use rustls_pki_types::{CertificateDer, pem::PemObject};
use serde::{Deserialize, Serialize};
use sha2::Digest;
use std::fs::{self, DirBuilder, File, OpenOptions};
use std::io::Write;
use std::os::unix::fs::{DirBuilderExt, MetadataExt, OpenOptionsExt};
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use thiserror::Error;

const OPENSSL: &str = "/usr/bin/openssl";
const MAX_CSR_BYTES: u64 = 16 * 1024;
const MAX_KEY_BYTES: u64 = 16 * 1024;
const KEY_NAME: &str = "device-p256-private.pem";
const CSR_NAME: &str = "device-p256-request.pem";

/// A freshly created offline bundle; the key itself never enters Rust memory.
pub struct PendingCsr {
    pub public_csr_pem: String,
    pub private_key_path: PathBuf,
}

impl std::fmt::Debug for PendingCsr {
    fn fmt(&self, formatter: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        formatter.write_str("PendingCsr[REDACTED]")
    }
}

#[derive(Debug, Error)]
pub enum CsrProvisionError {
    #[error("absolute, private, non-symlink parent and new simple bundle name required")]
    UnsafeDirectory,
    #[error("offline key bundle could not be created")]
    Io,
    #[error("trusted system OpenSSL 3 could not generate or verify P-256 CSR")]
    Crypto,
    #[error("invalid or oversized public CSR/private key material")]
    InvalidMaterial,
}

/// One explicit call on Linux, never during service boot.
///
/// The caller must provide a NEW path beneath an existing *owner-private*,
/// locally managed directory. We refuse an existing bundle rather than
/// overwriting an installed key, and on failure remove only the newly
/// created bundle. Never provide the private-key path to users via CLI,
/// logs or a web API; the returned path is for the future reviewed key store.
pub fn create_offline_p256_csr(bundle_dir: &Path) -> Result<PendingCsr, CsrProvisionError> {
    let parent = bundle_dir
        .parent()
        .ok_or(CsrProvisionError::UnsafeDirectory)?;
    let name = bundle_dir
        .file_name()
        .and_then(|v| v.to_str())
        .ok_or(CsrProvisionError::UnsafeDirectory)?;
    if !bundle_dir.is_absolute()
        || name.len() > 64
        || name.is_empty()
        || name == "."
        || name == ".."
        || !name
            .bytes()
            .all(|c| c.is_ascii_alphanumeric() || matches!(c, b'.' | b'_' | b'-'))
        || !name.as_bytes()[0].is_ascii_alphanumeric()
    {
        return Err(CsrProvisionError::UnsafeDirectory);
    }

    // Refuse symlinked *ancestors* and dot-dot aliases as well as a direct
    // parent symlink. A unique lexical path is required before creating keys.
    let canonical_parent =
        fs::canonicalize(parent).map_err(|_| CsrProvisionError::UnsafeDirectory)?;
    if canonical_parent != parent {
        return Err(CsrProvisionError::UnsafeDirectory);
    }
    let metadata = fs::symlink_metadata(parent).map_err(|_| CsrProvisionError::UnsafeDirectory)?;
    if !metadata.file_type().is_dir()
        || metadata.file_type().is_symlink()
        || metadata.mode() & 0o077 != 0
        || metadata.mode() & 0o700 != 0o700
    {
        return Err(CsrProvisionError::UnsafeDirectory);
    }
    // Explicit creation excludes an existing bundle and any symlink at it.
    // A mode-0700 directory is private at creation, not chmod'ed afterward.
    DirBuilder::new()
        .mode(0o700)
        .create(bundle_dir)
        .map_err(|_| CsrProvisionError::UnsafeDirectory)?;

    let output = create_inner(bundle_dir).and_then(|csr| {
        for path in [
            bundle_dir.join(KEY_NAME),
            bundle_dir.join(CSR_NAME),
            bundle_dir.to_path_buf(),
            parent.to_path_buf(),
        ] {
            File::open(path)
                .and_then(|file| file.sync_all())
                .map_err(|_| CsrProvisionError::Io)?;
        }
        Ok(csr)
    });
    if output.is_err() {
        // No other process should access this freshly created private bundle.
        // Never delete the parent or a path that pre-existed this call.
        let _ = fs::remove_dir_all(bundle_dir);
    }
    output
}

fn create_inner(dir: &Path) -> Result<PendingCsr, CsrProvisionError> {
    let key = dir.join(KEY_NAME);
    let csr = dir.join(CSR_NAME);
    reserve_owner_only_file(&key)?;

    // No passwords, private key bytes, token or notice version in argv/env.
    // Openssl writes the pre-created mode-0600 private key in our mode-0700
    // directory. CLI stderr and stdout are deliberately not surfaced.
    run(&[
        "genpkey",
        "-algorithm",
        "EC",
        "-pkeyopt",
        "ec_paramgen_curve:P-256",
        "-pkeyopt",
        "ec_param_enc:named_curve",
        "-out",
        key.to_str().ok_or(CsrProvisionError::UnsafeDirectory)?,
    ])?;

    reserve_owner_only_file(&csr)?;
    run(&[
        "req",
        "-new",
        "-sha256",
        "-key",
        key.to_str().ok_or(CsrProvisionError::UnsafeDirectory)?,
        "-subj",
        "/CN=Lanveriq Pending Device",
        "-out",
        csr.to_str().ok_or(CsrProvisionError::UnsafeDirectory)?,
    ])?;
    run(&[
        "req",
        "-in",
        csr.to_str().ok_or(CsrProvisionError::UnsafeDirectory)?,
        "-verify",
        "-noout",
    ])?;

    for (path, max) in [(&key, MAX_KEY_BYTES), (&csr, MAX_CSR_BYTES)] {
        let m = fs::symlink_metadata(path).map_err(|_| CsrProvisionError::InvalidMaterial)?;
        if !m.file_type().is_file()
            || m.file_type().is_symlink()
            || m.mode() & 0o077 != 0
            || m.len() == 0
            || m.len() > max
        {
            return Err(CsrProvisionError::InvalidMaterial);
        }
    }
    let public_csr_pem =
        fs::read_to_string(&csr).map_err(|_| CsrProvisionError::InvalidMaterial)?;
    if !public_csr_pem.starts_with("-----BEGIN CERTIFICATE REQUEST-----")
        || !public_csr_pem
            .trim_end()
            .ends_with("-----END CERTIFICATE REQUEST-----")
    {
        return Err(CsrProvisionError::InvalidMaterial);
    }
    Ok(PendingCsr {
        public_csr_pem,
        private_key_path: key,
    })
}

fn reserve_owner_only_file(path: &Path) -> Result<(), CsrProvisionError> {
    OpenOptions::new()
        .write(true)
        .create_new(true)
        .mode(0o600)
        .open(path)
        .map_err(|_| CsrProvisionError::Io)?;
    Ok(())
}

fn run(args: &[&str]) -> Result<(), CsrProvisionError> {
    let status = Command::new(OPENSSL)
        .args(args)
        .env_clear()
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .status()
        .map_err(|_| CsrProvisionError::Crypto)?;
    if !status.success() {
        return Err(CsrProvisionError::Crypto);
    }
    Ok(())
}

// The record is evidence of a previously observed pending response, not
// permission to activate, replace a key, or start the service.
const PENDING_NAME: &str = "pending-device.json";
const STAGE_NAME: &str = ".pending-device.staging";

#[derive(Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct PendingRecord {
    receipt: PendingPairingReceipt,
    csr_sha256: String,
}

#[derive(Debug, Error)]
pub enum PendingCustodyError {
    #[error("unsafe or inconsistent private enrollment bundle")]
    UnsafeBundle,
    #[error("pending receipt missing or unconfirmed; keep original key and reconcile")]
    Unconfirmed,
    #[error("pending receipt already exists or persistence interrupted")]
    AlreadyExists,
    #[error("pending receipt could not be durably saved")]
    Io,
}

fn private_bundle_owner(bundle: &Path) -> Result<u32, PendingCustodyError> {
    let meta = fs::symlink_metadata(bundle).map_err(|_| PendingCustodyError::UnsafeBundle)?;
    let owner = fs::metadata("/proc/self")
        .map_err(|_| PendingCustodyError::UnsafeBundle)?
        .uid();
    if !bundle.is_absolute()
        || fs::canonicalize(bundle).map_err(|_| PendingCustodyError::UnsafeBundle)? != bundle
        || !meta.is_dir()
        || meta.mode() & 0o777 != 0o700
        || meta.uid() != owner
    {
        return Err(PendingCustodyError::UnsafeBundle);
    }
    let parent = bundle.parent().ok_or(PendingCustodyError::UnsafeBundle)?;
    let meta = fs::symlink_metadata(parent).map_err(|_| PendingCustodyError::UnsafeBundle)?;
    if !meta.is_dir() || meta.uid() != owner || meta.mode() & 0o777 != 0o700 {
        return Err(PendingCustodyError::UnsafeBundle);
    }
    Ok(owner)
}

pub(crate) fn private_material(
    path: &Path,
    owner: u32,
    max: u64,
) -> Result<Vec<u8>, PendingCustodyError> {
    let meta = fs::symlink_metadata(path).map_err(|_| PendingCustodyError::UnsafeBundle)?;
    if !meta.is_file()
        || meta.uid() != owner
        || meta.mode() & 0o777 != 0o600
        || meta.nlink() != 1
        || meta.len() == 0
        || meta.len() > max
    {
        return Err(PendingCustodyError::UnsafeBundle);
    }
    let bytes = fs::read(path).map_err(|_| PendingCustodyError::UnsafeBundle)?;
    if bytes.is_empty() || bytes.len() as u64 > max {
        return Err(PendingCustodyError::UnsafeBundle);
    }
    Ok(bytes)
}

fn public_key(path: &Path, csr: bool) -> Result<Vec<u8>, PendingCustodyError> {
    let mut cmd = Command::new(OPENSSL);
    if csr {
        // Keep the verify diagnostic out of the public-key bytes compared below.
        run(&[
            "req",
            "-in",
            path.to_str().ok_or(PendingCustodyError::UnsafeBundle)?,
            "-verify",
            "-noout",
        ])
        .map_err(|_| PendingCustodyError::UnsafeBundle)?;
        cmd.args(["req", "-pubkey", "-noout", "-in"]);
    } else {
        cmd.args(["pkey", "-pubout", "-in"]);
    }
    let out = cmd
        .arg(path)
        .env_clear()
        .stdin(Stdio::null())
        .stderr(Stdio::null())
        .output()
        .map_err(|_| PendingCustodyError::UnsafeBundle)?;
    if !out.status.success() || out.stdout.is_empty() || out.stdout.len() > 4096 {
        return Err(PendingCustodyError::UnsafeBundle);
    }
    Ok(out.stdout)
}

fn bound_csr_digest(bundle: &Path, owner: u32) -> Result<String, PendingCustodyError> {
    let key = bundle.join(KEY_NAME);
    let csr = bundle.join(CSR_NAME);
    // Check private key metadata without reading key bytes into Rust.
    let meta = fs::symlink_metadata(&key).map_err(|_| PendingCustodyError::UnsafeBundle)?;
    if !meta.is_file()
        || meta.uid() != owner
        || meta.mode() & 0o777 != 0o600
        || meta.nlink() != 1
        || meta.len() == 0
        || meta.len() > MAX_KEY_BYTES
    {
        return Err(PendingCustodyError::UnsafeBundle);
    }
    let bytes = private_material(&csr, owner, MAX_CSR_BYTES)?;
    if public_key(&csr, true)? != public_key(&key, false)? {
        return Err(PendingCustodyError::UnsafeBundle);
    }
    Ok(format!("{:x}", sha2::Sha256::digest(bytes)))
}

// Development preparation is distinct from an attempted pairing. A crash
// before publishing the marker or after reserving an attempt is reconciliation,
// never permission to regenerate a key or automatically send again.
const PREPARED_NAME: &str = "development-prepared.json";
const PAIR_ATTEMPT: &str = "development-pair-attempt.json";

#[derive(Debug, Clone, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct PreparedBinding {
    pub schema_version: u32,
    pub approval_id: uuid::Uuid,
    pub uid: u32,
    pub original_uid: u32,
    pub csr_sha256: String,
    pub spki_sha256: String,
}

fn approved_identity_hashes(
    bundle: &Path,
    owner: u32,
) -> Result<(String, String), PendingCustodyError> {
    // Reuse the existing private-file and proof-of-possession checks. The
    // approval hashes use DER (the Server PKIX/CSR convention), NOT the
    // legacy pending receipt's PEM hash.
    bound_csr_digest(bundle, owner)?;
    let csr = bundle.join(CSR_NAME);
    let key = bundle.join(KEY_NAME);
    let csr_der = public_output(&[
        "req",
        "-in",
        csr.to_str().ok_or(PendingCustodyError::UnsafeBundle)?,
        "-outform",
        "DER",
    ])?;
    let spki_der = public_output(&[
        "pkey",
        "-in",
        key.to_str().ok_or(PendingCustodyError::UnsafeBundle)?,
        "-pubout",
        "-outform",
        "DER",
    ])?;
    if csr_der.is_empty() || spki_der.is_empty() {
        return Err(PendingCustodyError::UnsafeBundle);
    }
    Ok((
        format!("{:x}", sha2::Sha256::digest(csr_der)),
        format!("{:x}", sha2::Sha256::digest(spki_der)),
    ))
}

fn write_new_development_record<T: Serialize>(
    bundle: &Path,
    name: &str,
    value: &T,
) -> Result<(), PendingCustodyError> {
    let mut file = OpenOptions::new()
        .write(true)
        .create_new(true)
        .mode(0o600)
        .open(bundle.join(name))
        .map_err(|_| PendingCustodyError::AlreadyExists)?;
    serde_json::to_writer(&mut file, value).map_err(|_| PendingCustodyError::Io)?;
    file.write_all(b"\n")
        .and_then(|_| file.sync_all())
        .map_err(|_| PendingCustodyError::Io)?;
    File::open(bundle)
        .and_then(|f| f.sync_all())
        .map_err(|_| PendingCustodyError::Io)
}

/// Internal offline preparation after the root-managed action is observed.
/// Never replace an existing bundle. A failed publication retains the key.
pub(crate) fn prepare_development_identity(
    bundle: &Path,
    approval_id: uuid::Uuid,
    owner: u32,
    original_uid: u32,
) -> Result<PreparedBinding, PendingCustodyError> {
    let parent = bundle.parent().ok_or(PendingCustodyError::UnsafeBundle)?;
    let meta = fs::symlink_metadata(parent).map_err(|_| PendingCustodyError::UnsafeBundle)?;
    if owner == 0
        || original_uid == 0
        || owner == original_uid
        || owner == u32::MAX
        || original_uid == u32::MAX
        || approval_id.get_version_num() != 7
        || approval_id.get_variant() != uuid::Variant::RFC4122
        || fs::metadata("/proc/self")
            .map_err(|_| PendingCustodyError::UnsafeBundle)?
            .uid()
            != owner
        || !meta.is_dir()
        || meta.uid() != owner
        || meta.mode() & 0o777 != 0o700
    {
        return Err(PendingCustodyError::UnsafeBundle);
    }
    create_offline_p256_csr(bundle).map_err(|_| PendingCustodyError::UnsafeBundle)?;
    let (csr_sha256, spki_sha256) =
        approved_identity_hashes(bundle, private_bundle_owner(bundle)?)?;
    let prepared = PreparedBinding {
        schema_version: 1,
        approval_id,
        uid: owner,
        original_uid,
        csr_sha256,
        spki_sha256,
    };
    write_new_development_record(bundle, PREPARED_NAME, &prepared)?;
    Ok(prepared)
}

/// Reopen only an untouched, explicitly prepared bundle. A legacy key or an
/// attempt marker without a receipt cannot become a fresh pairing candidate.
pub(crate) fn reopen_prepared_development(
    bundle: &Path,
) -> Result<(PreparedBinding, String), PendingCustodyError> {
    let owner = private_bundle_owner(bundle)?;
    let mut count = 0;
    for entry in fs::read_dir(bundle).map_err(|_| PendingCustodyError::UnsafeBundle)? {
        let entry = entry.map_err(|_| PendingCustodyError::UnsafeBundle)?;
        let name = entry.file_name();
        if ![KEY_NAME, CSR_NAME, PREPARED_NAME]
            .iter()
            .any(|value| name == std::ffi::OsStr::new(value))
        {
            return Err(PendingCustodyError::Unconfirmed);
        }
        count += 1;
    }
    if count != 3 {
        return Err(PendingCustodyError::Unconfirmed);
    }
    let prepared: PreparedBinding =
        serde_json::from_slice(&private_material(&bundle.join(PREPARED_NAME), owner, 4096)?)
            .map_err(|_| PendingCustodyError::Unconfirmed)?;
    let (csr_sha256, spki_sha256) = approved_identity_hashes(bundle, owner)?;
    if prepared.schema_version != 1
        || owner == 0
        || prepared.uid != owner
        || prepared.original_uid == 0
        || prepared.original_uid == owner
        || prepared.original_uid == u32::MAX
        || prepared.approval_id.get_version_num() != 7
        || prepared.approval_id.get_variant() != uuid::Variant::RFC4122
        || prepared.csr_sha256 != csr_sha256
        || prepared.spki_sha256 != spki_sha256
    {
        return Err(PendingCustodyError::Unconfirmed);
    }
    let pem = String::from_utf8(private_material(
        &bundle.join(CSR_NAME),
        owner,
        MAX_CSR_BYTES,
    )?)
    .map_err(|_| PendingCustodyError::UnsafeBundle)?;
    Ok((prepared, pem))
}

/// Reserve exactly one submission before network I/O. No token is stored.
/// The marker is retained on denial, timeout or uncertain response.
pub(crate) fn reserve_development_pair_attempt(
    bundle: &Path,
    expected: &PreparedBinding,
    approval_id: uuid::Uuid,
) -> Result<String, PendingCustodyError> {
    let (observed, pem) = reopen_prepared_development(bundle)?;
    if &observed != expected
        || approval_id == expected.approval_id
        || approval_id.get_version_num() != 7
        || approval_id.get_variant() != uuid::Variant::RFC4122
    {
        return Err(PendingCustodyError::Unconfirmed);
    }
    write_new_development_record(
        bundle,
        PAIR_ATTEMPT,
        &serde_json::json!({
            "schema_version": 1, "approval_id": approval_id, "preparation": expected
        }),
    )?;
    Ok(pem)
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct DevelopmentPairAttempt {
    schema_version: u32,
    approval_id: uuid::Uuid,
    preparation: PreparedBinding,
}

/// Read-only reobservation of the exact prepared identity and its durable
/// submission marker, after a validated pending receipt has been published.
pub(crate) fn reopen_development_pair_lineage(
    bundle: &Path,
) -> Result<(PreparedBinding, uuid::Uuid), PendingCustodyError> {
    let owner = private_bundle_owner(bundle)?;
    reopen_pending_receipt(bundle)?;
    let prepared: PreparedBinding =
        serde_json::from_slice(&private_material(&bundle.join(PREPARED_NAME), owner, 4096)?)
            .map_err(|_| PendingCustodyError::Unconfirmed)?;
    let attempt: DevelopmentPairAttempt =
        serde_json::from_slice(&private_material(&bundle.join(PAIR_ATTEMPT), owner, 4096)?)
            .map_err(|_| PendingCustodyError::Unconfirmed)?;
    let (csr, spki) = approved_identity_hashes(bundle, owner)?;
    if prepared.schema_version != 1
        || attempt.schema_version != 1
        || owner == 0
        || owner == u32::MAX
        || prepared.uid != owner
        || prepared.original_uid == 0
        || prepared.original_uid == u32::MAX
        || prepared.original_uid == owner
        || prepared.approval_id.get_version_num() != 7
        || prepared.approval_id.get_variant() != uuid::Variant::RFC4122
        || attempt.approval_id.get_version_num() != 7
        || attempt.approval_id.get_variant() != uuid::Variant::RFC4122
        || attempt.approval_id == prepared.approval_id
        || attempt.preparation != prepared
        || prepared.csr_sha256 != csr
        || prepared.spki_sha256 != spki
    {
        return Err(PendingCustodyError::Unconfirmed);
    }
    Ok((prepared, attempt.approval_id))
}

/// A partial, corrupt or inaccessible marker is not legacy compatibility.
pub(crate) fn development_markers_absent(bundle: &Path) -> bool {
    [PREPARED_NAME, PAIR_ATTEMPT].iter().all(|name| {
        matches!(fs::symlink_metadata(bundle.join(name)),
            Err(error) if error.kind() == std::io::ErrorKind::NotFound)
    })
}

/// Publish a complete validated receipt without replacing an existing file.
/// The fixed staging name is reserved exclusively; interruption fails closed.
/// Same-UID hostile processes are outside the owner-private file boundary.
pub fn save_pending_receipt(
    bundle: &Path,
    receipt: &PendingPairingReceipt,
) -> Result<(), PendingCustodyError> {
    let owner = private_bundle_owner(bundle)?;
    let bytes = serde_json::to_vec(receipt).map_err(|_| PendingCustodyError::Unconfirmed)?;
    let validated =
        parse_pairing_receipt(202, &bytes).map_err(|_| PendingCustodyError::Unconfirmed)?;
    let record = PendingRecord {
        receipt: validated,
        csr_sha256: bound_csr_digest(bundle, owner)?,
    };
    let target = bundle.join(PENDING_NAME);
    let stage = bundle.join(STAGE_NAME);
    if fs::symlink_metadata(&target).is_ok() {
        return Err(PendingCustodyError::AlreadyExists);
    }
    let mut file = OpenOptions::new()
        .write(true)
        .create_new(true)
        .mode(0o600)
        .open(&stage)
        .map_err(|_| PendingCustodyError::AlreadyExists)?;
    serde_json::to_writer(&mut file, &record).map_err(|_| PendingCustodyError::Io)?;
    file.write_all(b"\n")
        .and_then(|_| file.sync_all())
        .map_err(|_| PendingCustodyError::Io)?;
    // POSIX hard-link creation never replaces the destination; staging and
    // destination are on the same filesystem. Never remove an old identity.
    fs::hard_link(&stage, &target).map_err(|_| PendingCustodyError::AlreadyExists)?;
    fs::remove_file(&stage).map_err(|_| PendingCustodyError::Io)?;
    File::open(bundle)
        .and_then(|f| f.sync_all())
        .map_err(|_| PendingCustodyError::Io)?;
    Ok(())
}

/// Explicit offline reopen. Missing/partial/interrupted state never creates
/// a new key or retries enrollment. The receipt remains pending even if the
/// remote device has since activated; it is not current remote state.
pub fn reopen_pending_receipt(bundle: &Path) -> Result<PendingPairingReceipt, PendingCustodyError> {
    let owner = private_bundle_owner(bundle)?;
    match fs::symlink_metadata(bundle.join(STAGE_NAME)) {
        Err(e) if e.kind() == std::io::ErrorKind::NotFound => {}
        _ => return Err(PendingCustodyError::Unconfirmed),
    }
    let bytes = private_material(&bundle.join(PENDING_NAME), owner, 4096)
        .map_err(|_| PendingCustodyError::Unconfirmed)?;
    let record: PendingRecord =
        serde_json::from_slice(&bytes).map_err(|_| PendingCustodyError::Unconfirmed)?;
    if record.csr_sha256 != bound_csr_digest(bundle, owner)? {
        return Err(PendingCustodyError::Unconfirmed);
    }
    let wire = serde_json::to_vec(&record.receipt).map_err(|_| PendingCustodyError::Unconfirmed)?;
    parse_pairing_receipt(202, &wire).map_err(|_| PendingCustodyError::Unconfirmed)
}

const LEAF_NAME: &str = "client-leaf.pem";
const LEAF_STAGE: &str = ".client-leaf.staging";

fn leaf_digest(pem: &[u8]) -> Result<String, PendingCustodyError> {
    let text = std::str::from_utf8(pem).map_err(|_| PendingCustodyError::UnsafeBundle)?;
    if pem.len() > 16384
        || !text.starts_with("-----BEGIN CERTIFICATE-----")
        || !text.trim_end().ends_with("-----END CERTIFICATE-----")
        || text.matches("-----BEGIN ").count() != 1
        || text.matches("-----END ").count() != 1
        || text.contains("PRIVATE KEY")
    {
        return Err(PendingCustodyError::UnsafeBundle);
    }
    let der = CertificateDer::from_pem_slice(pem).map_err(|_| PendingCustodyError::UnsafeBundle)?;
    // PEM decoding alone does not validate the enclosed X.509 object.
    // Require the existing system parser to read the exact same DER bytes.
    let mut child = Command::new(OPENSSL)
        .args(["x509", "-inform", "PEM", "-outform", "DER"])
        .env_clear()
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::null())
        .spawn()
        .map_err(|_| PendingCustodyError::UnsafeBundle)?;
    let written = child
        .stdin
        .take()
        .ok_or(PendingCustodyError::UnsafeBundle)?
        .write_all(pem);
    let output = child
        .wait_with_output()
        .map_err(|_| PendingCustodyError::UnsafeBundle)?;
    if written.is_err() || !output.status.success() || output.stdout != der.as_ref() {
        return Err(PendingCustodyError::UnsafeBundle);
    }
    Ok(format!("{:x}", sha2::Sha256::digest(der.as_ref())))
}

fn public_output(args: &[&str]) -> Result<Vec<u8>, PendingCustodyError> {
    let out = Command::new(OPENSSL)
        .args(args)
        .env_clear()
        .stdin(Stdio::null())
        .stderr(Stdio::null())
        .output()
        .map_err(|_| PendingCustodyError::UnsafeBundle)?;
    if !out.status.success() || out.stdout.len() > 4096 {
        return Err(PendingCustodyError::UnsafeBundle);
    }
    Ok(out.stdout)
}

fn check_reviewed_leaf(
    bundle: &Path,
    leaf: &Path,
    trusted_ca: &Path,
    expected_fingerprint: &str,
) -> Result<(), PendingCustodyError> {
    let pending = reopen_pending_receipt(bundle)?;
    let owner = private_bundle_owner(bundle)?;
    let pem = private_material(leaf, owner, 16384)?;
    if leaf_digest(&pem)? != expected_fingerprint {
        return Err(PendingCustodyError::UnsafeBundle);
    }
    // The caller provisions the issuer independently. Never trust a CA
    // bundled with the reviewed leaf or obtained from its HTTP response.
    let ca = private_material(trusted_ca, owner, 16384)?;
    leaf_digest(&ca)?;
    if !trusted_ca.is_absolute()
        || fs::canonicalize(trusted_ca).map_err(|_| PendingCustodyError::UnsafeBundle)?
            != trusted_ca
    {
        return Err(PendingCustodyError::UnsafeBundle);
    }
    let ca_path = trusted_ca
        .to_str()
        .ok_or(PendingCustodyError::UnsafeBundle)?;
    let leaf_path = leaf.to_str().ok_or(PendingCustodyError::UnsafeBundle)?;
    run(&[
        "verify",
        "-purpose",
        "sslclient",
        "-CAfile",
        ca_path,
        "-no-CApath",
        "-no-CAstore",
        leaf_path,
    ])
    .map_err(|_| PendingCustodyError::UnsafeBundle)?;
    let san = public_output(&["x509", "-in", leaf_path, "-noout", "-ext", "subjectAltName"])?;
    let expected_san = format!(
        "X509v3 Subject Alternative Name:\nURI:urn:uuid:{}",
        pending.device_id
    );
    let actual_san = std::str::from_utf8(&san)
        .map_err(|_| PendingCustodyError::UnsafeBundle)?
        .lines()
        .map(str::trim)
        .collect::<Vec<_>>()
        .join("\n");
    if actual_san != expected_san
        || public_output(&["x509", "-in", leaf_path, "-pubkey", "-noout"])?
            != public_key(&bundle.join(KEY_NAME), false)?
    {
        return Err(PendingCustodyError::UnsafeBundle);
    }
    Ok(())
}

/// Explicit, offline public-leaf import. The expected fingerprint must come
/// from independently authenticated administrator review, and trusted_ca
/// from separate local issuer custody. This function authenticates neither
/// the administrator nor the initial CA provisioning. No activation or send.
pub fn import_reviewed_leaf(
    bundle: &Path,
    pem: &[u8],
    trusted_ca: &Path,
    expected_fingerprint: &str,
) -> Result<(), PendingCustodyError> {
    private_bundle_owner(bundle)?;
    reopen_pending_receipt(bundle)?;
    if leaf_digest(pem)? != expected_fingerprint {
        return Err(PendingCustodyError::UnsafeBundle);
    }
    let stage = bundle.join(LEAF_STAGE);
    let target = bundle.join(LEAF_NAME);
    if fs::symlink_metadata(&target).is_ok() {
        return Err(PendingCustodyError::AlreadyExists);
    }
    let mut file = OpenOptions::new()
        .write(true)
        .create_new(true)
        .mode(0o600)
        .open(&stage)
        .map_err(|_| PendingCustodyError::AlreadyExists)?;
    file.write_all(pem)
        .and_then(|_| file.sync_all())
        .map_err(|_| PendingCustodyError::Io)?;
    drop(file);
    if let Err(error) = check_reviewed_leaf(bundle, &stage, trusted_ca, expected_fingerprint) {
        fs::remove_file(&stage).map_err(|_| PendingCustodyError::Io)?;
        File::open(bundle)
            .and_then(|f| f.sync_all())
            .map_err(|_| PendingCustodyError::Io)?;
        return Err(error);
    }
    fs::hard_link(&stage, &target).map_err(|_| PendingCustodyError::AlreadyExists)?;
    fs::remove_file(&stage).map_err(|_| PendingCustodyError::Io)?;
    File::open(bundle)
        .and_then(|f| f.sync_all())
        .map_err(|_| PendingCustodyError::Io)?;
    Ok(())
}

/// Recheck the original pending key, receipt and imported public leaf on
/// demand. Does not claim that an activated credential is currently valid
/// on the server. Interrupted imports require administrator reconciliation.
pub fn inspect_reviewed_leaf(
    bundle: &Path,
    trusted_ca: &Path,
    expected_fingerprint: &str,
) -> Result<(), PendingCustodyError> {
    private_bundle_owner(bundle)?;
    match fs::symlink_metadata(bundle.join(LEAF_STAGE)) {
        Err(e) if e.kind() == std::io::ErrorKind::NotFound => {}
        _ => return Err(PendingCustodyError::Unconfirmed),
    }
    check_reviewed_leaf(
        bundle,
        &bundle.join(LEAF_NAME),
        trusted_ca,
        expected_fingerprint,
    )
}

const ACTIVATION_INTENT: &str = "activation-intent.json";
const ACTIVATION_ACCEPTED: &str = "activation-accepted.json";
const INTENT_STAGE: &str = ".activation-intent.staging";
const ACCEPTED_STAGE: &str = ".activation-accepted.staging";

#[derive(Debug, Serialize, Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
struct ActivationObservation {
    schema_version: u32,
    device_id: uuid::Uuid,
    request_id: uuid::Uuid,
    leaf_sha256: String,
}

fn require_absent(path: &Path) -> Result<(), PendingCustodyError> {
    match fs::symlink_metadata(path) {
        Err(e) if e.kind() == std::io::ErrorKind::NotFound => Ok(()),
        _ => Err(PendingCustodyError::AlreadyExists),
    }
}

fn publish_activation_record(
    bundle: &Path,
    name: &str,
    stage_name: &str,
    record: &ActivationObservation,
) -> Result<(), PendingCustodyError> {
    let target = bundle.join(name);
    let stage = bundle.join(stage_name);
    require_absent(&target)?;
    let mut file = OpenOptions::new()
        .write(true)
        .create_new(true)
        .mode(0o600)
        .open(&stage)
        .map_err(|_| PendingCustodyError::AlreadyExists)?;
    serde_json::to_writer(&mut file, record).map_err(|_| PendingCustodyError::Io)?;
    file.write_all(b"\n")
        .and_then(|_| file.sync_all())
        .map_err(|_| PendingCustodyError::Io)?;
    fs::hard_link(&stage, &target).map_err(|_| PendingCustodyError::AlreadyExists)?;
    fs::remove_file(&stage).map_err(|_| PendingCustodyError::Io)?;
    File::open(bundle)
        .and_then(|f| f.sync_all())
        .map_err(|_| PendingCustodyError::Io)?;
    Ok(())
}

/// Use the original device key in memory only. Callers first verify the
/// approved issuer, matching public leaf and the relevant custody records.
pub(crate) fn local_identity_transport(
    bundle: &Path,
    owner: u32,
    server_ca: &[u8],
    expected_fingerprint: &str,
) -> Result<AgentTlsTransport, PendingCustodyError> {
    let mut identity = private_material(&bundle.join(LEAF_NAME), owner, 16384)?;
    identity.push(b'\n');
    identity.extend(private_material(
        &bundle.join(KEY_NAME),
        owner,
        MAX_KEY_BYTES,
    )?);
    AgentTlsTransport::local_activation(server_ca, &identity, expected_fingerprint)
        .map_err(|_| PendingCustodyError::UnsafeBundle)
}

/// An explicit isolated one-shot activation of the already reviewed leaf.
/// Trust roots and the authenticated fingerprint are independently provided
/// by the authorized caller. A durable intent is reserved BEFORE sending.
/// Any failed or uncertain send requires reconciliation; never resend here.
pub async fn activate_reviewed_identity_once(
    approved: bool,
    bundle: &Path,
    issuer_ca: &Path,
    server_ca: &[u8],
    expected_fingerprint: &str,
) -> Result<(), PendingCustodyError> {
    if !approved {
        return Err(PendingCustodyError::Unconfirmed);
    }
    let owner = private_bundle_owner(bundle)?;
    inspect_reviewed_leaf(bundle, issuer_ca, expected_fingerprint)?;
    for name in [
        ACTIVATION_INTENT,
        ACTIVATION_ACCEPTED,
        INTENT_STAGE,
        ACCEPTED_STAGE,
    ] {
        require_absent(&bundle.join(name))?;
    }
    let pending = reopen_pending_receipt(bundle)?;
    let request = ActivationRequest::synthetic(pending.device_id);
    let transport = local_identity_transport(bundle, owner, server_ca, expected_fingerprint)?;
    let record = ActivationObservation {
        schema_version: 1,
        device_id: request.device_id,
        request_id: request.request_id,
        leaf_sha256: expected_fingerprint.to_owned(),
    };
    publish_activation_record(bundle, ACTIVATION_INTENT, INTENT_STAGE, &record)?;
    if !matches!(
        transport.send_activation(&request).await,
        Ok(DeliveryDisposition::Accepted)
    ) {
        return Err(PendingCustodyError::Unconfirmed);
    }
    publish_activation_record(bundle, ACTIVATION_ACCEPTED, ACCEPTED_STAGE, &record)
}

fn read_activation_record(
    bundle: &Path,
    name: &str,
    owner: u32,
    device_id: uuid::Uuid,
    expected_fingerprint: &str,
) -> Result<ActivationObservation, PendingCustodyError> {
    let bytes = private_material(&bundle.join(name), owner, 4096)?;
    let record: ActivationObservation =
        serde_json::from_slice(&bytes).map_err(|_| PendingCustodyError::Unconfirmed)?;
    if record.schema_version != 1
        || record.device_id != device_id
        || record.request_id.get_version_num() != 7
        || record.leaf_sha256 != expected_fingerprint
    {
        return Err(PendingCustodyError::Unconfirmed);
    }
    Ok(record)
}

/// A valid local intent without an accepted observation is uncertain, not
/// permission to retry. No network, repair or credential replacement.
pub fn inspect_activation_intent(
    bundle: &Path,
    issuer_ca: &Path,
    expected_fingerprint: &str,
) -> Result<(), PendingCustodyError> {
    let owner = private_bundle_owner(bundle)?;
    inspect_reviewed_leaf(bundle, issuer_ca, expected_fingerprint)?;
    for name in [ACTIVATION_ACCEPTED, INTENT_STAGE, ACCEPTED_STAGE] {
        require_absent(&bundle.join(name))?;
    }
    let pending = reopen_pending_receipt(bundle)?;
    read_activation_record(
        bundle,
        ACTIVATION_INTENT,
        owner,
        pending.device_id,
        expected_fingerprint,
    )?;
    Ok(())
}

/// Historical accepted observation only. No network, resend, new identity,
/// current-credential assertion, heartbeat permission or service launch.
pub fn inspect_activation_observation(
    bundle: &Path,
    issuer_ca: &Path,
    expected_fingerprint: &str,
) -> Result<(), PendingCustodyError> {
    let owner = private_bundle_owner(bundle)?;
    inspect_reviewed_leaf(bundle, issuer_ca, expected_fingerprint)?;
    require_absent(&bundle.join(INTENT_STAGE))?;
    require_absent(&bundle.join(ACCEPTED_STAGE))?;
    let pending = reopen_pending_receipt(bundle)?;
    let read_record =
        |name| read_activation_record(bundle, name, owner, pending.device_id, expected_fingerprint);
    if read_record(ACTIVATION_INTENT)? != read_record(ACTIVATION_ACCEPTED)? {
        return Err(PendingCustodyError::Unconfirmed);
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::os::unix::fs::PermissionsExt;

    fn private_tempdir() -> tempfile::TempDir {
        // tempfile 3.27 defaults to 0777 & umask for temp dirs; that may
        // yield 0755. Security is enforced at creation, not by later chmod.
        tempfile::Builder::new()
            .permissions(fs::Permissions::from_mode(0o700))
            .tempdir()
            .unwrap()
    }

    #[test]
    fn activation_intent_is_exclusive_and_cannot_replace_existing_record() {
        let root = private_tempdir();
        let record = ActivationObservation {
            schema_version: 1,
            device_id: uuid::Uuid::now_v7(),
            request_id: uuid::Uuid::now_v7(),
            leaf_sha256: "a".repeat(64),
        };
        publish_activation_record(root.path(), ACTIVATION_INTENT, INTENT_STAGE, &record).unwrap();
        assert!(
            publish_activation_record(root.path(), ACTIVATION_INTENT, INTENT_STAGE, &record)
                .is_err()
        );
        assert!(require_absent(&root.path().join(ACTIVATION_INTENT)).is_err());
        assert!(require_absent(&root.path().join(ACTIVATION_ACCEPTED)).is_ok());
    }

    #[test]
    fn malformed_or_private_pem_cannot_be_imported() {
        for pem in [
            &b""[..],
            &b"-----BEGIN PRIVATE KEY-----\nabc\n-----END PRIVATE KEY-----"[..],
            &b"-----BEGIN CERTIFICATE-----\ninvalid\n-----END CERTIFICATE-----"[..],
        ] {
            assert!(leaf_digest(pem).is_err());
        }
    }

    #[test]
    fn pending_receipt_reopens_only_with_original_key_and_csr() {
        let root = private_tempdir();
        let bundle = root.path().join("agent");
        create_offline_p256_csr(&bundle).unwrap();
        assert!(reopen_pending_receipt(&bundle).is_err());
        let body = serde_json::json!({
            "schema_version":1, "device_id":uuid::Uuid::now_v7(),
            "request_id":uuid::Uuid::now_v7(), "enrollment_state":"pending_certificate",
            "server_time":"2026-12-02T01:00:00Z"
        });
        let receipt = parse_pairing_receipt(202, &serde_json::to_vec(&body).unwrap()).unwrap();
        save_pending_receipt(&bundle, &receipt).unwrap();
        assert_eq!(reopen_pending_receipt(&bundle).unwrap(), receipt);
        assert!(save_pending_receipt(&bundle, &receipt).is_err());
        let other = root.path().join("other");
        create_offline_p256_csr(&other).unwrap();
        fs::copy(other.join(KEY_NAME), bundle.join(KEY_NAME)).unwrap();
        assert!(reopen_pending_receipt(&bundle).is_err());
    }

    #[test]
    fn interrupted_or_symlinked_pending_receipt_is_never_accepted() {
        let root = private_tempdir();
        let bundle = root.path().join("agent");
        create_offline_p256_csr(&bundle).unwrap();
        reserve_owner_only_file(&bundle.join(STAGE_NAME)).unwrap();
        assert!(reopen_pending_receipt(&bundle).is_err());
        fs::remove_file(bundle.join(STAGE_NAME)).unwrap();
        std::os::unix::fs::symlink(bundle.join(CSR_NAME), bundle.join(PENDING_NAME)).unwrap();
        assert!(reopen_pending_receipt(&bundle).is_err());
    }

    #[test]
    fn new_private_linux_bundle_has_signed_p256_csr_and_owner_only_key() {
        let root = private_tempdir();
        let bundle = root.path().join("pending-device-1");
        let result = create_offline_p256_csr(&bundle).unwrap();
        assert!(
            result
                .public_csr_pem
                .contains("-----BEGIN CERTIFICATE REQUEST-----")
        );
        assert_eq!(
            result.private_key_path.file_name().unwrap(),
            std::ffi::OsStr::new(KEY_NAME)
        );
        assert_eq!(
            fs::metadata(&bundle).unwrap().permissions().mode() & 0o777,
            0o700
        );
        assert_eq!(
            fs::metadata(&result.private_key_path)
                .unwrap()
                .permissions()
                .mode()
                & 0o777,
            0o600
        );
        assert!(!format!("{result:?}").contains("PRIVATE KEY"));
        assert!(!result.public_csr_pem.contains("PRIVATE KEY"));
        assert!(bundle.join(CSR_NAME).exists());

        let details = Command::new(OPENSSL)
            .args(["req", "-in"])
            .arg(bundle.join(CSR_NAME))
            .args(["-text", "-noout"])
            .output()
            .unwrap();
        assert!(details.status.success());
        let text = String::from_utf8(details.stdout).unwrap();
        assert!(text.contains("prime256v1"), "{text}");
        assert!(text.contains("ecdsa-with-SHA256"), "{text}");
        assert!(!text.contains("CA:TRUE"));
    }

    #[test]
    fn unique_attempts_use_different_keys_and_never_overwrite_existing_key() {
        let root = private_tempdir();
        let first = create_offline_p256_csr(&root.path().join("first")).unwrap();
        let second = create_offline_p256_csr(&root.path().join("second")).unwrap();
        assert_ne!(first.public_csr_pem, second.public_csr_pem);
        let first_key = fs::read(&first.private_key_path).unwrap();
        let second_key = fs::read(&second.private_key_path).unwrap();
        assert_ne!(first_key, second_key);
        assert!(matches!(
            create_offline_p256_csr(&root.path().join("first")),
            Err(CsrProvisionError::UnsafeDirectory)
        ));
        assert_eq!(fs::read(first.private_key_path).unwrap(), first_key);
    }

    #[test]
    fn refuses_public_parents_symlinks_relative_and_unsafe_names() {
        let root = tempfile::tempdir().unwrap();
        let open = root.path().join("public");
        fs::create_dir(&open).unwrap();
        fs::set_permissions(&open, fs::Permissions::from_mode(0o755)).unwrap();
        assert!(matches!(
            create_offline_p256_csr(&open.join("new")),
            Err(CsrProvisionError::UnsafeDirectory)
        ));
        let target = root.path().join("target");
        fs::create_dir(&target).unwrap();
        let alias = root.path().join("alias");
        std::os::unix::fs::symlink(&target, &alias).unwrap();
        assert!(matches!(
            create_offline_p256_csr(&alias.join("new")),
            Err(CsrProvisionError::UnsafeDirectory)
        ));
        // The *direct* parent appears as an ordinary private directory, but
        // an earlier path component is a symlink to a different target.
        let locked = private_tempdir();
        let real = locked.path().join("real");
        DirBuilder::new().mode(0o700).create(&real).unwrap();
        let deeper = real.join("child");
        DirBuilder::new().mode(0o700).create(&deeper).unwrap();
        let parent_alias = locked.path().join("linked");
        std::os::unix::fs::symlink(&real, &parent_alias).unwrap();
        assert!(matches!(
            create_offline_p256_csr(&parent_alias.join("child").join("pending")),
            Err(CsrProvisionError::UnsafeDirectory)
        ));
        for input in [
            Path::new("relative"),
            Path::new("../escape"),
            Path::new("/tmp/../unsafe"),
            Path::new("/tmp/has space"),
        ] {
            assert!(create_offline_p256_csr(input).is_err());
        }
        assert!(!open.join("new").exists());
    }
}
