//! Shared enrollment orchestration; no process, IPC or production authority.
//! The trusted caller provisions the private bundle and separate trust inputs.
//! Network operations remain restricted to the existing synthetic transports.
//! A consent flag is a fail-closed precondition, not proof of OS authorization.

use crate::{
    enrollment_input::{EnrollmentInputError, PairingToken, ReviewInput, ReviewOperation},
    enrollment_linux::{
        CsrProvisionError, PendingCustodyError, activate_reviewed_identity_once,
        create_offline_p256_csr, import_reviewed_leaf, inspect_activation_observation,
        inspect_reviewed_leaf, reopen_pending_receipt, save_pending_receipt,
    },
    enrollment_status::{EnrollmentStatus, ReviewedTrust, inspect_enrollment_status},
    transport::{PairingError, SyntheticPairingTransport, valid_pairing_token},
};
use std::{ffi::OsStr, fs, io::Read, path::Path};
use thiserror::Error;

#[derive(Debug, Error)]
pub enum EnrollmentExecutionError {
    #[error("explicit enrollment operation approval required")]
    ApprovalRequired,
    #[error(transparent)]
    Pairing(#[from] PairingError),
    #[error(transparent)]
    Preparation(#[from] CsrProvisionError),
    #[error(transparent)]
    Custody(#[from] PendingCustodyError),
    #[error(transparent)]
    Input(#[from] EnrollmentInputError),
    #[error("invalid enrollment operation")]
    InvalidOperation,
    #[error("enrollment server trust unavailable")]
    TrustUnavailable,
}

/// One owner-managed bundle, fixed by the caller rather than a UI request.
/// Construction does not authorize an operation or access the filesystem.
/// Exclusive same-user custody remains required by the domain functions.
pub struct EnrollmentExecution<'a> {
    bundle: &'a Path,
}

impl<'a> EnrollmentExecution<'a> {
    pub const fn new(bundle: &'a Path) -> Self {
        Self { bundle }
    }

    fn require_approval(approved: bool) -> Result<(), EnrollmentExecutionError> {
        if !approved {
            return Err(EnrollmentExecutionError::ApprovalRequired);
        }
        Ok(())
    }

    /// Reject invalid consent, token, notice or TLS material BEFORE generating
    /// an identity. After preparation, any uncertain result retains the key;
    /// never retry or replace it here. No token is returned or stored.
    pub async fn pair_synthetic_once(
        &self,
        approved: bool,
        token: &str,
        notice: i64,
        server_ca: &[u8],
    ) -> Result<(), EnrollmentExecutionError> {
        Self::require_approval(approved)?;
        if !valid_pairing_token(token) || notice < 1 {
            return Err(PairingError::InvalidRequest.into());
        }
        let transport =
            SyntheticPairingTransport::new("https://enroll.lanveriq.internal", server_ca)?;
        let csr = create_offline_p256_csr(self.bundle)?;
        let receipt = transport
            .submit(approved, token, notice, &csr.public_csr_pem)
            .await?;
        save_pending_receipt(self.bundle, &receipt)?;
        Ok(())
    }

    pub fn import_leaf(
        &self,
        approved: bool,
        pem: &[u8],
        trust: ReviewedTrust<'_>,
    ) -> Result<(), EnrollmentExecutionError> {
        Self::require_approval(approved)?;
        import_reviewed_leaf(self.bundle, pem, trust.issuer, trust.fingerprint)?;
        Ok(())
    }

    pub async fn activate_synthetic_once(
        &self,
        approved: bool,
        trust: ReviewedTrust<'_>,
        server_ca: &[u8],
    ) -> Result<(), EnrollmentExecutionError> {
        Self::require_approval(approved)?;
        activate_reviewed_identity_once(
            approved,
            self.bundle,
            trust.issuer,
            server_ca,
            trust.fingerprint,
        )
        .await?;
        Ok(())
    }

    pub fn inspect_pending(&self) -> Result<(), PendingCustodyError> {
        reopen_pending_receipt(self.bundle).map(|_| ())
    }

    pub fn inspect_leaf(&self, trust: ReviewedTrust<'_>) -> Result<(), PendingCustodyError> {
        inspect_reviewed_leaf(self.bundle, trust.issuer, trust.fingerprint)
    }

    pub fn inspect_acceptance(&self, trust: ReviewedTrust<'_>) -> Result<(), PendingCustodyError> {
        inspect_activation_observation(self.bundle, trust.issuer, trust.fingerprint)
    }

    /// Read-only historical projection, never current online state or consent.
    pub fn status(&self, trust: Option<ReviewedTrust<'_>>) -> EnrollmentStatus {
        inspect_enrollment_status(self.bundle, trust)
    }
}

/// Exact operations selected by the trusted adapter, never from credential
/// input. Network operations remain synthetic and cannot start the Agent.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum EnrollmentOperation {
    Pair,
    InspectPending,
    ImportLeaf,
    InspectLeaf,
    Activate,
    InspectAcceptance,
    Recover,
}

impl EnrollmentOperation {
    pub fn from_mode(mode: Option<&OsStr>) -> Result<Self, EnrollmentExecutionError> {
        match mode {
            None => Ok(Self::Pair),
            Some(value) => match value.to_str() {
                Some("--inspect") => Ok(Self::InspectPending),
                Some("--import-leaf") => Ok(Self::ImportLeaf),
                Some("--inspect-leaf") => Ok(Self::InspectLeaf),
                Some("--activate") => Ok(Self::Activate),
                Some("--inspect-activation") => Ok(Self::InspectAcceptance),
                Some("--status") => Ok(Self::Recover),
                _ => Err(EnrollmentExecutionError::InvalidOperation),
            },
        }
    }
}

/// Non-sensitive result, not a current remote or online assertion.
pub enum EnrollmentOutcome {
    Pending,
    PendingInspected,
    LeafVerified,
    Accepted,
    AcceptanceInspected,
    Recovered(EnrollmentStatus),
}

/// One operation against caller-provisioned local trust. No external authority
/// is established by construction: the caller must authenticate the parent,
/// obtain explicit consent and enforce the process deadline. Not Clone/Copy.
pub struct EnrollmentSession<'a> {
    execution: EnrollmentExecution<'a>,
    operation: EnrollmentOperation,
    issuer: &'a Path,
    server_ca: &'a Path,
}

impl<'a> EnrollmentSession<'a> {
    pub const fn new(
        bundle: &'a Path,
        operation: EnrollmentOperation,
        issuer: &'a Path,
        server_ca: &'a Path,
    ) -> Self {
        Self {
            execution: EnrollmentExecution::new(bundle),
            operation,
            issuer,
            server_ca,
        }
    }

    // Consumes this session even if input is rejected or execution fails.
    // No retry, fallback operation, or second invocation on this session.
    pub async fn run(
        self,
        approved: bool,
        notice: i64,
        reader: impl Read,
    ) -> Result<EnrollmentOutcome, EnrollmentExecutionError> {
        EnrollmentExecution::require_approval(approved)?;
        match self.operation {
            EnrollmentOperation::Pair => {
                let token = PairingToken::read(reader)?;
                let ca = self.read_server_ca()?;
                self.execution
                    .pair_synthetic_once(approved, token.as_str(), notice, &ca)
                    .await?;
                Ok(EnrollmentOutcome::Pending)
            }
            EnrollmentOperation::InspectPending => {
                self.execution.inspect_pending()?;
                Ok(EnrollmentOutcome::PendingInspected)
            }
            EnrollmentOperation::Recover => {
                let ReviewInput::Recovery(input) = ReviewOperation::Recovery.read(reader)? else {
                    return Err(EnrollmentExecutionError::InvalidOperation);
                };
                let trust = input
                    .fingerprint
                    .as_deref()
                    .map(|fingerprint| ReviewedTrust {
                        issuer: self.issuer,
                        fingerprint,
                    });
                Ok(EnrollmentOutcome::Recovered(self.execution.status(trust)))
            }
            EnrollmentOperation::ImportLeaf => {
                let ReviewInput::Import(input) = ReviewOperation::Import.read(reader)? else {
                    return Err(EnrollmentExecutionError::InvalidOperation);
                };
                let trust = ReviewedTrust {
                    issuer: self.issuer,
                    fingerprint: &input.fingerprint,
                };
                self.execution
                    .import_leaf(approved, input.pem.as_bytes(), trust)?;
                Ok(EnrollmentOutcome::LeafVerified)
            }
            EnrollmentOperation::InspectLeaf
            | EnrollmentOperation::Activate
            | EnrollmentOperation::InspectAcceptance => {
                let ReviewInput::Inspect(input) = ReviewOperation::Inspect.read(reader)? else {
                    return Err(EnrollmentExecutionError::InvalidOperation);
                };
                let trust = ReviewedTrust {
                    issuer: self.issuer,
                    fingerprint: &input.fingerprint,
                };
                match self.operation {
                    EnrollmentOperation::Activate => {
                        let ca = self.read_server_ca()?;
                        self.execution
                            .activate_synthetic_once(approved, trust, &ca)
                            .await?;
                        Ok(EnrollmentOutcome::Accepted)
                    }
                    EnrollmentOperation::InspectAcceptance => {
                        self.execution.inspect_acceptance(trust)?;
                        Ok(EnrollmentOutcome::AcceptanceInspected)
                    }
                    EnrollmentOperation::InspectLeaf => {
                        self.execution.inspect_leaf(trust)?;
                        Ok(EnrollmentOutcome::LeafVerified)
                    }
                    _ => Err(EnrollmentExecutionError::InvalidOperation),
                }
            }
        }
    }

    fn read_server_ca(&self) -> Result<Vec<u8>, EnrollmentExecutionError> {
        let mut bytes = Vec::new();
        fs::File::open(self.server_ca)
            .and_then(|file| file.take(16385).read_to_end(&mut bytes))
            .map_err(|_| EnrollmentExecutionError::TrustUnavailable)?;
        if bytes.is_empty() || bytes.len() > 16384 {
            return Err(EnrollmentExecutionError::TrustUnavailable);
        }
        Ok(bytes)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::{fs, os::unix::fs::PermissionsExt};

    #[tokio::test]
    async fn rejected_preconditions_do_not_prepare_an_identity() {
        let parent = tempfile::tempdir().unwrap();
        fs::set_permissions(parent.path(), fs::Permissions::from_mode(0o700)).unwrap();
        let bundle = parent.path().join("agent");
        let execution = EnrollmentExecution::new(&bundle);
        let token = "A".repeat(43);
        assert!(matches!(
            execution.pair_synthetic_once(false, &token, 1, b"").await,
            Err(EnrollmentExecutionError::ApprovalRequired)
        ));
        let noncanonical = format!("{}B", "A".repeat(42));
        for (value, notice) in [
            ("short", 1),
            (&token[..], 0),
            ("invalid!", 1),
            (&noncanonical[..], 1),
        ] {
            assert!(matches!(
                execution
                    .pair_synthetic_once(true, value, notice, b"")
                    .await,
                Err(EnrollmentExecutionError::Pairing(
                    PairingError::InvalidRequest
                ))
            ));
        }
        assert!(matches!(
            execution.pair_synthetic_once(true, &token, 1, b"").await,
            Err(EnrollmentExecutionError::Pairing(
                PairingError::InvalidTrust
            ))
        ));
        for invalid_ca in [
            &b"invalid certificate"[..],
            &b"-----BEGIN CERTIFICATE-----\nAQID\n-----END CERTIFICATE-----\n"[..],
        ] {
            assert!(matches!(
                execution
                    .pair_synthetic_once(true, &token, 1, invalid_ca)
                    .await,
                Err(EnrollmentExecutionError::Pairing(
                    PairingError::InvalidTrust
                ))
            ));
            assert!(!bundle.exists());
        }
        assert!(!bundle.exists());
        assert_eq!(execution.status(None), EnrollmentStatus::NotPrepared);
    }

    #[tokio::test]
    async fn unapproved_mutations_preserve_existing_identity() {
        let parent = tempfile::tempdir().unwrap();
        fs::set_permissions(parent.path(), fs::Permissions::from_mode(0o700)).unwrap();
        let bundle = parent.path().join("agent");
        fs::create_dir(&bundle).unwrap();
        fs::set_permissions(&bundle, fs::Permissions::from_mode(0o700)).unwrap();
        let sentinel = bundle.join("existing");
        fs::write(&sentinel, b"original").unwrap();
        let execution = EnrollmentExecution::new(&bundle);
        let issuer = parent.path().join("issuer");
        let trust = || ReviewedTrust {
            issuer: &issuer,
            fingerprint: "invalid",
        };
        assert!(matches!(
            execution.import_leaf(false, b"", trust()),
            Err(EnrollmentExecutionError::ApprovalRequired)
        ));
        assert!(matches!(
            execution.activate_synthetic_once(false, trust(), b"").await,
            Err(EnrollmentExecutionError::ApprovalRequired)
        ));
        assert_eq!(fs::read(&sentinel).unwrap(), b"original");
        assert_eq!(fs::read_dir(&bundle).unwrap().count(), 1);
        assert_eq!(
            execution.status(None),
            EnrollmentStatus::ReconciliationRequired
        );
    }
    #[tokio::test]
    async fn denied_session_does_not_read_input_or_access_trust() {
        struct Unreadable;
        impl Read for Unreadable {
            fn read(&mut self, _: &mut [u8]) -> std::io::Result<usize> {
                panic!("denied session must not read input")
            }
        }
        let parent = tempfile::tempdir().unwrap();
        let bundle = parent.path().join("agent");
        let ca = parent.path().join("missing");
        let session = EnrollmentSession::new(&bundle, EnrollmentOperation::Pair, &ca, &ca);
        assert!(matches!(
            session.run(false, 1, Unreadable).await,
            Err(EnrollmentExecutionError::ApprovalRequired)
        ));
        assert!(!bundle.exists());
    }

    #[test]
    fn operation_selector_rejects_unknown_or_combined_modes() {
        assert_eq!(
            EnrollmentOperation::from_mode(None).unwrap(),
            EnrollmentOperation::Pair
        );
        assert_eq!(
            EnrollmentOperation::from_mode(Some(OsStr::new("--status"))).unwrap(),
            EnrollmentOperation::Recover
        );
        for invalid in ["", "--activate --status", "--activate=true", "--install"] {
            assert!(EnrollmentOperation::from_mode(Some(OsStr::new(invalid))).is_err());
        }
    }
}
