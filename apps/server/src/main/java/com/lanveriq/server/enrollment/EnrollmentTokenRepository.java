package com.lanveriq.server.enrollment;

import java.util.UUID;

/**
 * Deliberately no standalone consume() operation: pairing must consume the
 * verifier AND persist its validated pending CSR/device in one transaction.
 */
interface EnrollmentTokenRepository {
    UUID insertForScopedAdmin(
            UUID authenticatedAdminId,
            UUID deviceGroupId,
            long policyNoticeVersion,
            int lifetimeSeconds,
            byte[] tokenVerifier);

    // Default denial retains the old single-method test adapters and prevents
    // an implementation that has no receipt support from issuing approved tokens.
    default UUID insertApprovedDevelopment(
            DevelopmentEnrollmentApproval.IssueTokenApproval approval, byte[] tokenVerifier) {
        throw new org.springframework.security.access.AccessDeniedException(
                "Development enrollment scope not ready");
    }
}
