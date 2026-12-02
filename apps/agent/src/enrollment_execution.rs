//! Shared enrollment orchestration; no process, IPC or production authority.
//! The trusted caller provisions the private bundle and separate trust inputs.
//! Network operations remain restricted to the existing synthetic transports.
//! A consent flag is a fail-closed precondition, not proof of OS authorization.

use crate::{
    enrollment_linux::{
        CsrProvisionError, PendingCustodyError, activate_reviewed_identity_once,
        create_offline_p256_csr, import_reviewed_leaf, inspect_activation_observation,
        inspect_reviewed_leaf, reopen_pending_receipt, save_pending_receipt,
    },
    enrollment_status::{EnrollmentStatus, ReviewedTrust, inspect_enrollment_status},
    transport::{PairingError, SyntheticPairingTransport, valid_pairing_token},
};
use std::path::Path;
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
        for (value, notice) in [("short", 1), (&token[..], 0), ("invalid!", 1)] {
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
}
