package com.lanveriq.server.enrollment;

import java.util.UUID;

/**
 * An atomic, PostgreSQL-backed one-use token + pending-device transition.
 * There is intentionally no public consume-token-only API.
 */
interface PendingEnrollmentRepository {
    PendingDevice consumeAndRegister(byte[] verifier, long policyNoticeVersion,
                                     CertificateSigningRequestValidator.ValidatedCsr csr);

    default void lockApprovedPair(DevelopmentEnrollmentApproval.PairApproval approval, byte[] verifier) {
        throw new org.springframework.security.access.AccessDeniedException("Development pairing not authorized");
    }

    default PendingDevice registerApprovedPair(DevelopmentEnrollmentApproval.PairApproval approval,
            byte[] verifier, CertificateSigningRequestValidator.ValidatedCsr csr) {
        throw new org.springframework.security.access.AccessDeniedException("Development pairing not authorized");
    }

    record PendingDevice(UUID deviceId, UUID deviceGroupId) {
    }
}
