package com.lanveriq.server.enrollment;

import com.lanveriq.server.security.AdminPrincipal;
import io.swagger.v3.oas.annotations.media.Schema;
import java.time.Instant;
import java.util.Objects;
import java.util.UUID;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.security.access.AccessDeniedException;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/**
 * Strictly opt-in registrar. It is not a certificate authority.
 * Only an authenticated server-side admin principal can review/register a
 * signed public leaf against an independently provisioned client CA.
 * Only a separately gated console adapter may call it. Never accept the trust root from request JSON.
 */
@Service
@ConditionalOnProperty(prefix = "lanveriq.client-cert-registration", name = "enabled",
        havingValue = "true")
public class ReviewedDeviceCertificateRegistrationService {
    private final DeviceCertificateRegistrationRepository repository;
    private final ClientCertificateProfileValidator validator;

    ReviewedDeviceCertificateRegistrationService(
            DeviceCertificateRegistrationRepository repository,
            ClientCertificateProfileValidator validator) {
        this.repository = Objects.requireNonNull(repository);
        this.validator = Objects.requireNonNull(validator);
    }

    @Transactional
    public RegisteredCertificate register(UUID deviceId, String signedPublicChainPem) {
        if (deviceId == null || signedPublicChainPem == null) {
            throw new IllegalArgumentException("Device and signed public leaf required");
        }
        UUID adminId = authenticatedAdminId();
        var pending = repository.lockPendingForScopedAdmin(adminId, deviceId);
        var verified = validator.validate(signedPublicChainPem, deviceId,
                pending.csrSpkiSha256());
        repository.registerReviewed(adminId, deviceId, verified);
        return new RegisteredCertificate(deviceId, verified.fingerprint(),
                verified.expiresAt());
    }

    /** Bind the submitted leaf to the exact public CSR independently reviewed by the operator. */
    @Transactional
    public RegisteredCertificate registerForReviewedCsr(UUID deviceId, String expectedCsrSha256,
                                                        String signedPublicChainPem) {
        if (expectedCsrSha256 == null || !expectedCsrSha256.matches("[0-9a-f]{64}")) {
            throw new IllegalArgumentException("Invalid CSR digest");
        }
        var review = prepareReview(deviceId);
        if (!review.csrSha256().equals(expectedCsrSha256)) {
            throw new AccessDeniedException("CSR review binding mismatch");
        }
        return register(deviceId, signedPublicChainPem);
    }

    /** Internal, audited public CSR handoff to the scoped offline reviewer. */
    @Transactional
    public ReviewRequest prepareReview(UUID deviceId) {
        if (deviceId == null) {
            throw new IllegalArgumentException("Device required");
        }
        var stored = repository.readPendingCsrForScopedAdmin(authenticatedAdminId(), deviceId);
        var csr = new CertificateSigningRequestValidator().validate(stored.publicPem());
        if (!csr.csrSha256Digest().equals(stored.csrSha256())
                || !csr.spkiSha256Digest().equals(stored.spkiSha256())) {
            throw new AccessDeniedException("Stored CSR integrity verification failed");
        }
        return new ReviewRequest(stored.deviceId(), stored.groupId(),
                csr.publicPem(), csr.csrSha256Digest(), csr.spkiSha256Digest());
    }

    @Schema(name = "EnrollmentCsrReview")
    public record ReviewRequest(
            @Schema(requiredMode = Schema.RequiredMode.REQUIRED) UUID deviceId,
            @Schema(requiredMode = Schema.RequiredMode.REQUIRED) UUID groupId,
            @Schema(requiredMode = Schema.RequiredMode.REQUIRED) String publicPem,
            @Schema(requiredMode = Schema.RequiredMode.REQUIRED, pattern = "[0-9a-f]{64}") String csrSha256,
            @Schema(requiredMode = Schema.RequiredMode.REQUIRED, pattern = "[0-9a-f]{64}") String spkiSha256) {
        @Override
        public String toString() { return "ReviewRequest[REDACTED]"; }
    }

    private static UUID authenticatedAdminId() {
        var authentication = SecurityContextHolder.getContext().getAuthentication();
        if (authentication == null || !authentication.isAuthenticated()
                || !(authentication.getPrincipal() instanceof AdminPrincipal principal)
                || !principal.isEnabled()) {
            throw new AccessDeniedException("Authenticated security administrator required");
        }
        return principal.userId();
    }

    @Schema(name = "EnrollmentCertificateReceipt")
    public record RegisteredCertificate(
            @Schema(requiredMode = Schema.RequiredMode.REQUIRED) UUID deviceId,
            @Schema(requiredMode = Schema.RequiredMode.REQUIRED, pattern = "[0-9a-f]{64}") String fingerprint,
            @Schema(requiredMode = Schema.RequiredMode.REQUIRED) Instant expiresAt) {
    }
}
