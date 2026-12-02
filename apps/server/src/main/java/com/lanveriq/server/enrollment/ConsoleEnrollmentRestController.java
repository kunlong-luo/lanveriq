package com.lanveriq.server.enrollment;

import com.fasterxml.jackson.annotation.JsonProperty;
import java.time.Duration;
import java.util.UUID;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.boot.autoconfigure.condition.ConditionalOnWebApplication;
import org.springframework.core.env.Environment;
import org.springframework.http.CacheControl;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.security.access.AccessDeniedException;
import org.springframework.web.bind.annotation.*;

/** PF-01 console adapter. No signer, private key, public pairing or activation capability. */
@RestController
@ConditionalOnWebApplication(type = ConditionalOnWebApplication.Type.SERVLET)
@ConditionalOnProperty(name = {"lanveriq.console.auth.enabled",
        "lanveriq.enrollment.console-http-enabled",
        "lanveriq.client-cert-registration.enabled"}, havingValue = "true")
public final class ConsoleEnrollmentRestController {
    private final AuthenticatedEnrollmentTokenIssuer tokens;
    private final ReviewedDeviceCertificateRegistrationService registration;
    private final long noticeVersion;
    private final EnrollmentSelectionService selection;

    ConsoleEnrollmentRestController(AuthenticatedEnrollmentTokenIssuer tokens,
            ReviewedDeviceCertificateRegistrationService registration, EnrollmentSelectionService selection,
            Environment environment) {
        this.tokens = tokens;
        this.registration = registration;
        this.selection = selection;
        this.noticeVersion = environment.getRequiredProperty("lanveriq.enrollment.notice-version", Long.class);
        if (noticeVersion < 1) throw new IllegalArgumentException("Approved notice version required");
    }

    public record IssueRequest(@JsonProperty("group_id") UUID groupId) {}
    public record IssueReceipt(@JsonProperty("token_id") UUID tokenId,
                               String token,
                               @JsonProperty("policy_notice_version") long noticeVersion,
                               @JsonProperty("expires_in_seconds") long expiresInSeconds) {
        @Override public String toString() { return "IssueReceipt[REDACTED]"; }
    }

    public record CertificateRequest(@JsonProperty("csr_sha256") String csrSha256,
                                     @JsonProperty("certificate_chain_pem") String certificateChainPem) {
        @Override public String toString() { return "CertificateRequest[REDACTED]"; }
    }

    @GetMapping(path = "/api/v1/enrollments/selection", produces = MediaType.APPLICATION_JSON_VALUE)
    ResponseEntity<EnrollmentSelectionService.Selection> selection() {
        return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(selection.current());
    }

    @PostMapping(path = "/api/v1/enrollments", consumes = MediaType.APPLICATION_JSON_VALUE,
            produces = MediaType.APPLICATION_JSON_VALUE)
    ResponseEntity<IssueReceipt> issue(@RequestBody IssueRequest request) {
        if (request == null || request.groupId() == null) throw new IllegalArgumentException("Group required");
        var issued = tokens.issue(request.groupId(), noticeVersion, Duration.ofMinutes(5));
        return ResponseEntity.status(HttpStatus.CREATED).cacheControl(CacheControl.noStore())
                .body(new IssueReceipt(issued.id(), issued.plaintext(), noticeVersion,
                        issued.lifetime().toSeconds()));
    }

    @GetMapping(path = "/api/v1/devices/{deviceId}/enrollment-csr",
            produces = MediaType.APPLICATION_JSON_VALUE)
    ResponseEntity<ReviewedDeviceCertificateRegistrationService.ReviewRequest> review(
            @PathVariable("deviceId") UUID deviceId) {
        return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(registration.prepareReview(deviceId));
    }

    @PostMapping(path = "/api/v1/devices/{deviceId}/client-certificates",
            consumes = MediaType.APPLICATION_JSON_VALUE, produces = MediaType.APPLICATION_JSON_VALUE)
    ResponseEntity<ReviewedDeviceCertificateRegistrationService.RegisteredCertificate> register(
            @PathVariable("deviceId") UUID deviceId, @RequestBody CertificateRequest request) {
        if (request == null || request.certificateChainPem() == null
                || request.certificateChainPem().length() > 32768) {
            throw new IllegalArgumentException("Invalid certificate chain");
        }
        return ResponseEntity.status(HttpStatus.CREATED).cacheControl(CacheControl.noStore())
                .body(registration.registerForReviewedCsr(deviceId, request.csrSha256(),
                        request.certificateChainPem()));
    }

    // Uniform non-enumerating denial; do not echo request data or exception text.
    @ExceptionHandler(AccessDeniedException.class)
    ResponseEntity<Void> denied() {
        return ResponseEntity.status(HttpStatus.NOT_FOUND).cacheControl(CacheControl.noStore()).build();
    }

    @ExceptionHandler({IllegalArgumentException.class,
            org.springframework.http.converter.HttpMessageNotReadableException.class})
    ResponseEntity<Void> invalid() {
        return ResponseEntity.badRequest().cacheControl(CacheControl.noStore()).build();
    }
}
