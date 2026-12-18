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
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Isolation;
import org.springframework.beans.factory.annotation.Autowired;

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
    private final EnrollmentSelectionService selection;

    @Autowired
    ReviewedDeviceCertificateRegistrationService(DeviceCertificateRegistrationRepository repository,
            ClientCertificateProfileValidator validator, EnrollmentSelectionService selection) {
        this.repository=Objects.requireNonNull(repository);
        this.validator=Objects.requireNonNull(validator);
        this.selection=Objects.requireNonNull(selection);
    }

    ReviewedDeviceCertificateRegistrationService(
            DeviceCertificateRegistrationRepository repository,
            ClientCertificateProfileValidator validator) {
        this.repository = Objects.requireNonNull(repository);
        this.validator = Objects.requireNonNull(validator);
        this.selection = null;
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

    @Transactional
    public RegisteredCertificate registerForSingleOwnerCsr(UUID configuredOwner, UUID deviceId,
            String expectedCsrSha256, String signedPublicChainPem) {
        if (expectedCsrSha256 == null || !expectedCsrSha256.matches("[0-9a-f]{64}")) {
            throw new IllegalArgumentException("Invalid CSR digest");
        }
        var principal = authenticatedAdmin();
        // The existing audited CSR read holds the device, CSR, actor and exact grant locks.
        // The epoch is read again under those locks before the registration can commit.
        var review = prepareReview(deviceId);
        if (!principal.userId().equals(configuredOwner) || !review.csrSha256().equals(expectedCsrSha256)) {
            throw new AccessDeniedException("Single Owner registration binding mismatch");
        }
        repository.requireSessionVersion(principal.userId(), principal.sessionVersion());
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

    /** Dedicated internal review; the audit and exact CSR review commit together. */
    @Transactional(propagation=Propagation.REQUIRES_NEW,isolation=Isolation.READ_COMMITTED)
    public ReviewRequest prepareApprovedDevelopmentReview(UUID device) {
        var a=approved(DevelopmentEnrollmentApproval.Action.REVIEW,device,true);
        var csr=validatedDevelopmentCsr(a);
        finalObservation(a);
        repository.commitDevelopmentLifecycle(a,null);
        return new ReviewRequest(device,a.baseline().group(),csr.publicPem(),csr.csrSha256Digest(),csr.spkiSha256Digest());
    }

    /** Dedicated internal registration, never silently spends a review approval. */
    @Transactional(propagation=Propagation.REQUIRES_NEW,isolation=Isolation.READ_COMMITTED)
    public RegisteredCertificate registerApprovedDevelopment(UUID device,String signedPublicChainPem) {
        return registerDevelopment(device,null,signedPublicChainPem,null);
    }

    /** HTTP requires the reviewed digest and the separately pinned issuer. */
    @Transactional(propagation=Propagation.REQUIRES_NEW,isolation=Isolation.READ_COMMITTED)
    public RegisteredCertificate registerApprovedDevelopment(UUID device,String expectedCsr,
            String signedPublicChainPem,String expectedIssuer) {
        if (expectedCsr==null || !expectedCsr.matches("[0-9a-f]{64}")
                || expectedIssuer==null || !expectedIssuer.matches("[0-9a-f]{64}")) throw developmentDenied();
        return registerDevelopment(device,expectedCsr,signedPublicChainPem,expectedIssuer);
    }

    private RegisteredCertificate registerDevelopment(UUID device,String expectedCsr,String signedPublicChainPem,
            String expectedIssuer) {
        var a=approved(DevelopmentEnrollmentApproval.Action.REGISTER,device,true);
        if (expectedCsr!=null && !expectedCsr.equals(a.csrSha256())
                || expectedIssuer!=null && !expectedIssuer.equals(a.issuer())) throw developmentDenied();
        var csr=validatedDevelopmentCsr(a);
        var leaf=validator.validate(signedPublicChainPem,device,csr.spkiSha256Digest());
        if (!a.fingerprint().equals(leaf.fingerprint()) || !a.issuer().equals(leaf.issuerId())) throw developmentDenied();
        finalObservation(a);
        repository.commitDevelopmentLifecycle(a,leaf);
        return new RegisteredCertificate(device,leaf.fingerprint(),leaf.expiresAt());
    }

    /**
     * Internal only, invoked by the typed verified-peer activation service.
     * These primitives do not themselves establish a TLS identity; the
     * independent ingress must have validated the verified peer first.
     * Exact previously committed active replay is a read-only snapshot, not
     * a current authorization for another endpoint or a new business write.
     */
    @Transactional(propagation=Propagation.REQUIRES_NEW,isolation=Isolation.READ_COMMITTED)
    public void activateApprovedDevelopment(UUID device,String verifiedFingerprint,String issuer) {
        if (selection==null || device==null || verifiedFingerprint==null
                || !verifiedFingerprint.matches("[0-9a-f]{64}") || issuer==null || !issuer.matches("[0-9a-f]{64}")) throw developmentDenied();
        selection.requireApprovedDevelopmentRuntime();
        if (repository.alreadyActivatedDevelopment(device,verifiedFingerprint,issuer)) return;
        var a=approved(DevelopmentEnrollmentApproval.Action.ACTIVATE,device,false);
        if (!a.fingerprint().equals(verifiedFingerprint) || !a.issuer().equals(issuer)) throw developmentDenied();
        validatedDevelopmentCsr(a);
        finalObservation(a);
        repository.commitDevelopmentLifecycle(a,null);
    }

    private DevelopmentEnrollmentApproval.LifecycleApproval approved(
            DevelopmentEnrollmentApproval.Action action,UUID device,boolean requireAdmin) {
        if (selection==null) throw developmentDenied();
        var a=DevelopmentEnrollmentApproval.currentLifecycle(action,device)
                .orElseThrow(ReviewedDeviceCertificateRegistrationService::developmentDenied);
        if (requireAdmin) {
            UUID actor=authenticatedAdminId();
            var principal=(AdminPrincipal)SecurityContextHolder.getContext().getAuthentication().getPrincipal();
            if (!actor.equals(a.baseline().admin()) || principal.sessionVersion()!=a.baseline().sessionVersion())
                throw developmentDenied();
        }
        selection.requireFreshDevelopmentIssueTimer();
        selection.applyDevelopmentLifecycleBudget(a);
        selection.requireApprovedDevelopmentRuntime();
        return a;
    }

    private CertificateSigningRequestValidator.ValidatedCsr validatedDevelopmentCsr(
            DevelopmentEnrollmentApproval.LifecycleApproval a) {
        var stored=repository.lockDevelopmentLifecycle(a);
        var csr=new CertificateSigningRequestValidator().validate(stored.publicPem());
        if (!a.csrSha256().equals(csr.csrSha256Digest()) || !a.spkiSha256().equals(csr.spkiSha256Digest())
                || !stored.csrSha256().equals(csr.csrSha256Digest()) || !stored.spkiSha256().equals(csr.spkiSha256Digest()))
            throw developmentDenied();
        return csr;
    }

    private void finalObservation(DevelopmentEnrollmentApproval.LifecycleApproval a) {
        if (DevelopmentEnrollmentApproval.currentLifecycle(a.action(),a.deviceId()).filter(a::equals).isEmpty())
            throw developmentDenied();
        selection.requireApprovedDevelopmentRuntime();
        selection.requireDevelopmentWindow(a.notBefore(),a.expires());
    }

    private static AccessDeniedException developmentDenied() {
        return new AccessDeniedException("Development lifecycle not authorized");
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
        return authenticatedAdmin().userId();
    }

    private static AdminPrincipal authenticatedAdmin() {
        var authentication = SecurityContextHolder.getContext().getAuthentication();
        if (authentication == null || !authentication.isAuthenticated()
                || !(authentication.getPrincipal() instanceof AdminPrincipal principal)
                || !principal.isEnabled()) {
            throw new AccessDeniedException("Authenticated security administrator required");
        }
        return principal;
    }

    @Schema(name = "EnrollmentCertificateReceipt")
    public record RegisteredCertificate(
            @Schema(requiredMode = Schema.RequiredMode.REQUIRED) UUID deviceId,
            @Schema(requiredMode = Schema.RequiredMode.REQUIRED, pattern = "[0-9a-f]{64}") String fingerprint,
            @Schema(requiredMode = Schema.RequiredMode.REQUIRED) Instant expiresAt) {
    }
}
