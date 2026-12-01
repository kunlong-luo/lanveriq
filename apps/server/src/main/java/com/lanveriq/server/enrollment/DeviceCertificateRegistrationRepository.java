package com.lanveriq.server.enrollment;

import java.util.UUID;

/** One Spring transaction owns review, certificate registration and audit. */
interface DeviceCertificateRegistrationRepository {
    PendingReview lockPendingForScopedAdmin(UUID adminId, UUID deviceId);

    PendingCsr readPendingCsrForScopedAdmin(UUID adminId, UUID deviceId);

    record PendingCsr(UUID deviceId, UUID groupId, String publicPem,
                      String csrSha256, String spkiSha256) {
        @Override
        public String toString() { return "PendingCsr[REDACTED]"; }
    }

    void registerReviewed(UUID adminId, UUID deviceId,
                          ClientCertificateProfileValidator.VerifiedLeaf signedLeaf);

    record PendingReview(UUID deviceId, UUID groupId, String csrSpkiSha256) {
    }
}
