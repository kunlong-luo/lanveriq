package com.lanveriq.server.enrollment;

import java.util.UUID;

/** One Spring transaction owns review, certificate registration and audit. */
interface DeviceCertificateRegistrationRepository {
    PendingReview lockPendingForScopedAdmin(UUID adminId, UUID deviceId);

    PendingCsr readPendingCsrForScopedAdmin(UUID adminId, UUID deviceId);

    void requireSessionVersion(UUID adminId, long sessionVersion);

    record PendingCsr(UUID deviceId, UUID groupId, String publicPem,
                      String csrSha256, String spkiSha256) {
        @Override
        public String toString() { return "PendingCsr[REDACTED]"; }
    }

    void registerReviewed(UUID adminId, UUID deviceId,
                          ClientCertificateProfileValidator.VerifiedLeaf signedLeaf);

    default PendingCsr lockDevelopmentLifecycle(DevelopmentEnrollmentApproval.LifecycleApproval approval) {
        throw new org.springframework.security.access.AccessDeniedException("Development lifecycle not authorized");
    }

    default void commitDevelopmentLifecycle(DevelopmentEnrollmentApproval.LifecycleApproval approval,
            ClientCertificateProfileValidator.VerifiedLeaf leaf) {
        throw new org.springframework.security.access.AccessDeniedException("Development lifecycle not authorized");
    }

    default boolean alreadyActivatedDevelopment(UUID device, String fingerprint) { return false; }
    default boolean alreadyActivatedDevelopment(UUID device,String fingerprint,String issuer) { return false; }

    record PendingReview(UUID deviceId, UUID groupId, String csrSpkiSha256) {
    }
}
