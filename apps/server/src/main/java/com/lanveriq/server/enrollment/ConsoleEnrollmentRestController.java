package com.lanveriq.server.enrollment;

import com.fasterxml.jackson.annotation.JsonProperty;
import io.swagger.v3.oas.annotations.Operation;
import io.swagger.v3.oas.annotations.Parameter;
import io.swagger.v3.oas.annotations.enums.ParameterIn;
import io.swagger.v3.oas.annotations.media.Content;
import io.swagger.v3.oas.annotations.media.Schema;
import io.swagger.v3.oas.annotations.responses.ApiResponse;
import io.swagger.v3.oas.annotations.security.SecurityRequirement;
import java.time.Duration;
import java.util.UUID;
import java.util.Collections;
import jakarta.servlet.http.HttpServletRequest;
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
@SecurityRequirement(name = "consoleSession")
@ConditionalOnWebApplication(type = ConditionalOnWebApplication.Type.SERVLET)
@ConditionalOnProperty(name = {"lanveriq.console.auth.enabled",
        "lanveriq.enrollment.console-http-enabled",
        "lanveriq.client-cert-registration.enabled"}, havingValue = "true")
public final class ConsoleEnrollmentRestController {
    public static final String PREPARE_HEADER="X-Lanveriq-Enrollment-Prepare";
    private final AuthenticatedEnrollmentTokenIssuer tokens;
    private final ReviewedDeviceCertificateRegistrationService registration;
    private final long noticeVersion;
    private final EnrollmentSelectionService selection;
    private final Environment environment;

    ConsoleEnrollmentRestController(AuthenticatedEnrollmentTokenIssuer tokens,
            ReviewedDeviceCertificateRegistrationService registration, EnrollmentSelectionService selection,
            Environment environment) {
        this.tokens = tokens;
        this.registration = registration;
        this.selection = selection;
        this.environment = environment;
        this.noticeVersion = environment.getRequiredProperty("lanveriq.enrollment.notice-version", Long.class);
        if (noticeVersion < 1) throw new IllegalArgumentException("Approved notice version required");
    }

    @Schema(name = "EnrollmentIssueRequest")
    public record IssueRequest(
            @JsonProperty("group_id") @Schema(requiredMode = Schema.RequiredMode.REQUIRED) UUID groupId) {}
    @Schema(name = "EnrollmentIssueReceipt")
    public record IssueReceipt(
            @JsonProperty("token_id") @Schema(requiredMode = Schema.RequiredMode.REQUIRED) UUID tokenId,
            @Schema(requiredMode = Schema.RequiredMode.REQUIRED, pattern = "[A-Za-z0-9_-]{42}[AEIMQUYcgkosw048]",
                    minLength = 43, maxLength = 43, description = "One-time secret; no logging or persistence") String token,
            @JsonProperty("policy_notice_version") @Schema(requiredMode = Schema.RequiredMode.REQUIRED) long noticeVersion,
            @JsonProperty("expires_in_seconds") @Schema(requiredMode = Schema.RequiredMode.REQUIRED) long expiresInSeconds) {
        @Override public String toString() { return "IssueReceipt[REDACTED]"; }
    }

    @Schema(name = "EnrollmentCertificateRequest")
    public record CertificateRequest(
            @JsonProperty("csr_sha256") @Schema(requiredMode = Schema.RequiredMode.REQUIRED, pattern = "[0-9a-f]{64}") String csrSha256,
            @JsonProperty("certificate_chain_pem") @Schema(requiredMode = Schema.RequiredMode.REQUIRED,
                    maxLength = 32768, description = "Reviewed public certificate chain only; never private key or trust root") String certificateChainPem) {
        @Override public String toString() { return "CertificateRequest[REDACTED]"; }
    }

    @Operation(operationId = "enrollmentSelection", summary = "List scoped enrollment choices",
            description = "Live owner scope; at most 100 groups and 100 pending devices in the current group page. Advance using the last returned UUID when truncated; reset pending cursor when advancing groups. No URL query or snapshot across pages.",
            parameters = {
                    @Parameter(name = "X-Enrollment-Groups-After", in = ParameterIn.HEADER,
                            schema = @Schema(type = "string", format = "uuid")),
                    @Parameter(name = "X-Enrollment-Pending-After", in = ParameterIn.HEADER,
                            schema = @Schema(type = "string", format = "uuid"))
            })
    @ApiResponse(responseCode = "400", description = "Malformed or duplicate cursor", content = @Content)
    @ApiResponse(responseCode = "200", description = "Confirmed response",
            content = @Content(mediaType = MediaType.APPLICATION_JSON_VALUE,
                    schema = @Schema(implementation = EnrollmentSelectionService.Selection.class)))
    @ApiResponse(responseCode = "401", description = "Authentication required", content = @Content)
    @ApiResponse(responseCode = "403", description = "Console perimeter rejected", content = @Content)
    @ApiResponse(responseCode = "404", description = "Unknown or outside current scope", content = @Content)
    @ApiResponse(responseCode = "429", description = "Enrollment rate limit", content = @Content)
    @GetMapping(path = "/api/v1/enrollments/selection", produces = MediaType.APPLICATION_JSON_VALUE)
    ResponseEntity<EnrollmentSelectionService.Selection> selection(HttpServletRequest request) {
        UUID groupsAfter = cursor(request, "X-Enrollment-Groups-After");
        UUID pendingAfter = cursor(request, "X-Enrollment-Pending-After");
        if (DevelopmentEnrollmentHttpMode.enabled(environment)) {
            DevelopmentEnrollmentHttpMode.require(environment,request,DevelopmentEnrollmentHttpMode.Route.CONSOLE);
            return ResponseEntity.ok().cacheControl(CacheControl.noStore()).header(DevelopmentEnrollmentHttpMode.HEADER,"development")
                    .body(selection.developmentPage(groupsAfter,pendingAfter));
        }
        return ResponseEntity.ok().cacheControl(CacheControl.noStore())
                .body(selection.page(groupsAfter, pendingAfter));
    }

    private static UUID cursor(HttpServletRequest request, String name) {
        var values = Collections.list(request.getHeaders(name));
        if (values.isEmpty()) return null;
        if (values.size() != 1 || values.getFirst().length() != 36)
            throw new IllegalArgumentException("Invalid cursor");
        String raw = values.getFirst();
        UUID parsed = UUID.fromString(raw);
        if (!parsed.toString().equals(raw) || parsed.equals(new UUID(0, 0)))
            throw new IllegalArgumentException("Invalid cursor");
        return parsed;
    }

    @Operation(operationId = "issueEnrollment", summary = "Issue one scoped enrollment secret",
            description = "Explicit operator action; five-minute single-use token; no automatic retry or URL secrets.",
            parameters = {
                    @Parameter(name = "Origin", in = ParameterIn.HEADER, required = true,
                            description = "Exact HTTPS console origin", schema = @Schema(type = "string")),
                    @Parameter(name = "X-CSRF-TOKEN", in = ParameterIn.HEADER, required = true,
                            description = "Fresh token for the same session", schema = @Schema(type = "string"))
            })
    @ApiResponse(responseCode = "201", description = "Confirmed response",
            content = @Content(mediaType = MediaType.APPLICATION_JSON_VALUE,
                    schema = @Schema(implementation = IssueReceipt.class)))
    @ApiResponse(responseCode = "400", description = "Invalid request", content = @Content)
    @ApiResponse(responseCode = "401", description = "Authentication required", content = @Content)
    @ApiResponse(responseCode = "403", description = "Console perimeter rejected", content = @Content)
    @ApiResponse(responseCode = "404", description = "Unknown or outside current scope", content = @Content)
    @ApiResponse(responseCode = "429", description = "Enrollment rate limit", content = @Content)
    @ApiResponse(responseCode = "413", description = "Missing or oversized fixed-length body", content = @Content)
    @PostMapping(path = "/api/v1/enrollments", consumes = MediaType.APPLICATION_JSON_VALUE,
            produces = MediaType.APPLICATION_JSON_VALUE, headers="!"+PREPARE_HEADER)
    ResponseEntity<IssueReceipt> issue(HttpServletRequest transport,@RequestBody IssueRequest request) {
        if (request == null || request.groupId() == null) throw new IllegalArgumentException("Group required");
        DevelopmentEnrollmentHttpMode.requireConsoleMode(environment,transport);
        boolean development=DevelopmentEnrollmentHttpMode.enabled(environment);
        if (development) DevelopmentEnrollmentHttpMode.require(environment,transport,DevelopmentEnrollmentHttpMode.Route.CONSOLE);
        var issued = development?tokens.issueApprovedDevelopment(request.groupId(),noticeVersion,Duration.ofMinutes(5))
                :tokens.issue(request.groupId(), noticeVersion, Duration.ofMinutes(5));
        var response=ResponseEntity.status(HttpStatus.CREATED).cacheControl(CacheControl.noStore());
        if (development) response.header(DevelopmentEnrollmentHttpMode.HEADER,"development");
        return response.body(new IssueReceipt(issued.id(),issued.plaintext(),noticeVersion,issued.lifetime().toSeconds()));
    }

    // Same protected POST perimeter, never an alternate ordinary issue path.
    // The discriminator can only request preparation; it cannot enable mode
    // or convey approval. The response contains no token or approval ID.
    @io.swagger.v3.oas.annotations.Hidden
    @PostMapping(path="/api/v1/enrollments",consumes=MediaType.APPLICATION_JSON_VALUE,
            produces=MediaType.APPLICATION_JSON_VALUE,headers=PREPARE_HEADER)
    ResponseEntity<EnrollmentTokenIssuer.PreparedIssue> prepareIssue(
            HttpServletRequest transport,@RequestBody IssueRequest request) {
        var values=Collections.list(transport.getHeaders(PREPARE_HEADER));
        if (values.size()!=1 || !"1".equals(values.getFirst())
                || !DevelopmentEnrollmentHttpMode.enabled(environment))
            throw new AccessDeniedException("Development preparation not authorized");
        if (request==null || request.groupId()==null) throw new IllegalArgumentException("Group required");
        DevelopmentEnrollmentHttpMode.requireConsoleMode(environment,transport);
        DevelopmentEnrollmentHttpMode.require(environment,transport,DevelopmentEnrollmentHttpMode.Route.CONSOLE);
        return ResponseEntity.ok().cacheControl(CacheControl.noStore())
                .header(DevelopmentEnrollmentHttpMode.HEADER,"development")
                .body(tokens.prepareApprovedDevelopment(request.groupId(),noticeVersion,Duration.ofMinutes(5)));
    }

    @Operation(operationId = "reviewEnrollmentCsr", summary = "Read a scoped public CSR",
            description = "Current scope, pending expiry and CSR integrity are rechecked; no private key.")
    @ApiResponse(responseCode = "200", description = "Confirmed response",
            content = @Content(mediaType = MediaType.APPLICATION_JSON_VALUE,
                    schema = @Schema(implementation = ReviewedDeviceCertificateRegistrationService.ReviewRequest.class)))
    @ApiResponse(responseCode = "401", description = "Authentication required", content = @Content)
    @ApiResponse(responseCode = "403", description = "Console perimeter rejected", content = @Content)
    @ApiResponse(responseCode = "404", description = "Unknown or outside current scope", content = @Content)
    @ApiResponse(responseCode = "429", description = "Enrollment rate limit", content = @Content)
    @GetMapping(path = "/api/v1/devices/{deviceId}/enrollment-csr",
            produces = MediaType.APPLICATION_JSON_VALUE)
    ResponseEntity<ReviewedDeviceCertificateRegistrationService.ReviewRequest> review(
            @PathVariable("deviceId") UUID deviceId) {
        if (DevelopmentEnrollmentHttpMode.enabled(environment)) throw new AccessDeniedException("Explicit review POST required");
        return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(registration.prepareReview(deviceId));
    }

    // Development-only action, excluded from the ordinary public contract.
    @io.swagger.v3.oas.annotations.Hidden
    @PostMapping(path="/api/v1/devices/{deviceId}/enrollment-csr",consumes=MediaType.APPLICATION_JSON_VALUE,
            produces=MediaType.APPLICATION_JSON_VALUE)
    ResponseEntity<ReviewedDeviceCertificateRegistrationService.ReviewRequest> reviewDevelopment(
            HttpServletRequest request,@PathVariable("deviceId") UUID deviceId,@RequestBody java.util.Map<String,Object> body) {
        if (body==null || !body.isEmpty()) throw new IllegalArgumentException("Empty review body required");
        DevelopmentEnrollmentHttpMode.requireConsoleMode(environment,request);
        DevelopmentEnrollmentHttpMode.require(environment,request,DevelopmentEnrollmentHttpMode.Route.CONSOLE);
        return ResponseEntity.ok().cacheControl(CacheControl.noStore()).header(DevelopmentEnrollmentHttpMode.HEADER,"development")
                .body(registration.prepareApprovedDevelopmentReview(deviceId));
    }

    @Operation(operationId = "registerReviewedCertificate", summary = "Register reviewed public certificate",
            description = "Binds exact CSR digest, current scope and independently trusted issuer; does not activate the device.",
            parameters = {
                    @Parameter(name = "Origin", in = ParameterIn.HEADER, required = true,
                            description = "Exact HTTPS console origin", schema = @Schema(type = "string")),
                    @Parameter(name = "X-CSRF-TOKEN", in = ParameterIn.HEADER, required = true,
                            description = "Fresh token for the same session", schema = @Schema(type = "string"))
            })
    @ApiResponse(responseCode = "201", description = "Confirmed response",
            content = @Content(mediaType = MediaType.APPLICATION_JSON_VALUE,
                    schema = @Schema(implementation = ReviewedDeviceCertificateRegistrationService.RegisteredCertificate.class)))
    @ApiResponse(responseCode = "400", description = "Invalid request", content = @Content)
    @ApiResponse(responseCode = "401", description = "Authentication required", content = @Content)
    @ApiResponse(responseCode = "403", description = "Console perimeter rejected", content = @Content)
    @ApiResponse(responseCode = "404", description = "Unknown or outside current scope", content = @Content)
    @ApiResponse(responseCode = "429", description = "Enrollment rate limit", content = @Content)
    @ApiResponse(responseCode = "413", description = "Missing or oversized fixed-length body", content = @Content)
    @PostMapping(path = "/api/v1/devices/{deviceId}/client-certificates",
            consumes = MediaType.APPLICATION_JSON_VALUE, produces = MediaType.APPLICATION_JSON_VALUE)
    ResponseEntity<ReviewedDeviceCertificateRegistrationService.RegisteredCertificate> register(
            HttpServletRequest transport,@PathVariable("deviceId") UUID deviceId, @RequestBody CertificateRequest request) {
        if (request == null || request.certificateChainPem() == null
                || request.certificateChainPem().length() > 32768) {
            throw new IllegalArgumentException("Invalid certificate chain");
        }
        DevelopmentEnrollmentHttpMode.requireConsoleMode(environment,transport);
        if (DevelopmentEnrollmentHttpMode.enabled(environment)) {
            String issuer=DevelopmentEnrollmentHttpMode.require(environment,transport,DevelopmentEnrollmentHttpMode.Route.CONSOLE);
            return ResponseEntity.status(HttpStatus.CREATED).cacheControl(CacheControl.noStore())
                    .header(DevelopmentEnrollmentHttpMode.HEADER,"development")
                    .body(registration.registerApprovedDevelopment(deviceId,request.csrSha256(),request.certificateChainPem(),issuer));
        }
        return ResponseEntity.status(HttpStatus.CREATED).cacheControl(CacheControl.noStore())
                .body(registration.registerForSingleOwnerCsr(
                        SingleOwnerRegistrationHttpMode.requireOwner(environment, transport),
                        deviceId, request.csrSha256(), request.certificateChainPem()));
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
