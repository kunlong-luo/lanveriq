//! Unified read-only candidate review, NOT an approved authority provider.
use crate::host_state::{self, HostEvidence};
use crate::release::{ArchiveEvidence, Bundle, CandidateAnchor, verify_package_candidate};
use crate::transaction::{Authorization, Plan, Unverified};

pub struct ReviewInput<'a> {
    pub anchor: &'a CandidateAnchor,
    pub bundle: Bundle<'a>,
    pub packages: &'a [u8],
}

/// Non-authoritative evidence; no public constructor or transaction conversion.
#[derive(Debug)]
pub struct ReviewEvidence {
    target: ArchiveEvidence,
    historical: Option<ArchiveEvidence>,
    host: HostEvidence,
}

impl ReviewEvidence {
    pub fn target(&self) -> &ArchiveEvidence {
        &self.target
    }

    pub fn historical(&self) -> Option<&ArchiveEvidence> {
        self.historical.as_ref()
    }

    pub fn host(&self) -> &HostEvidence {
        &self.host
    }
}

// Until rotation and historical-expiry policy is independently approved,
// require identical candidate roots and clock for both signed receipts.
fn compatible_history(current: &CandidateAnchor, prior: &CandidateAnchor) -> bool {
    current.publisher_keyring_sha256 == prior.publisher_keyring_sha256
        && current.witness_keyring_sha256 == prior.witness_keyring_sha256
        && current.publisher_fingerprint == prior.publisher_fingerprint
        && current.witness_fingerprint == prior.witness_fingerprint
        && current.trusted_epoch_candidate == prior.trusted_epoch_candidate
        && prior.exact_high_water > 0
        && prior.exact_high_water < current.exact_high_water
        && prior.approved_witness_sha256 != current.approved_witness_sha256
}

pub(crate) fn verify_set(
    current: ReviewInput<'_>,
    prior: Option<ReviewInput<'_>>,
) -> Result<(ArchiveEvidence, Option<ArchiveEvidence>), Unverified> {
    if prior.as_ref().is_some_and(|p| !compatible_history(current.anchor, p.anchor)) {
        return Err(Unverified);
    }
    let target = verify_package_candidate(current.anchor, current.bundle, current.packages)?;
    let historical = prior
        .map(|p| verify_package_candidate(p.anchor, p.bundle, p.packages))
        .transpose()?;
    host_state::check_history(&target, historical.as_ref())?;
    Ok((target, historical))
}

/// Source-only root-side review, not exposed through PackageApi.
/// A successful review is not independent approval, an OS grant, or a Plan.
pub fn inspect_signed_candidate(
    current: ReviewInput<'_>,
    prior: Option<ReviewInput<'_>>,
) -> Result<ReviewEvidence, Unverified> {
    host_state::root_worker()?;
    let (target, historical) = verify_set(current, prior)?;
    let host = host_state::inspect_with_history(&target, historical.as_ref())?;
    Ok(ReviewEvidence { target, historical, host })
}

/// Nonrelease authorization port for a dedicated coordinator worker.
/// Only the receiving system-bus connection is acceptable to the caller;
/// this is not a public D-Bus method or a positive execution authority.
/// The current adapter can only deny, cancel or report uncertainty.
pub async fn authorize_nonrelease(
    connection: &zbus::Connection,
    plan: &Plan,
) -> Result<Authorization, Unverified> {
    host_state::root_worker()?;
    let cancellation_id = format!("lanveriq-{}", hex::encode(plan.id()));
    let observation = crate::policy::review_plan(connection, plan, &cancellation_id).await?;
    crate::policy::coordinator_result(observation)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn anchor(sequence: u64, witness: u8) -> CandidateAnchor {
        CandidateAnchor {
            publisher_keyring_sha256: [1; 32],
            witness_keyring_sha256: [2; 32],
            publisher_fingerprint: "A".repeat(40),
            witness_fingerprint: "B".repeat(40),
            approved_witness_sha256: [witness; 32],
            exact_high_water: sequence,
            trusted_epoch_candidate: 1500,
        }
    }

    #[test]
    fn historical_candidate_requires_same_roots_clock_and_distinct_older_witness() {
        let current = anchor(2, 4);
        assert!(compatible_history(&current, &anchor(1, 3)));
        assert!(!compatible_history(&current, &anchor(2, 3)));
        assert!(!compatible_history(&current, &anchor(1, 4)));
        assert!(!compatible_history(&current, &anchor(0, 3)));
        for n in 0..5 {
            let mut bad = anchor(1, 3);
            match n {
                0 => bad.publisher_keyring_sha256 = [8; 32],
                1 => bad.witness_keyring_sha256 = [8; 32],
                2 => bad.publisher_fingerprint = "C".repeat(40),
                3 => bad.witness_fingerprint = "C".repeat(40),
                _ => bad.trusted_epoch_candidate += 1,
            }
            assert!(!compatible_history(&current, &bad));
        }
    }
}
