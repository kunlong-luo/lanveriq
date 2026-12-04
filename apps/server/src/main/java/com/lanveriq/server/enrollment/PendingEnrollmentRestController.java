package com.lanveriq.server.enrollment;

import com.fasterxml.jackson.annotation.JsonProperty;
import java.time.Instant;
import java.util.Map;
import java.util.UUID;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.boot.autoconfigure.condition.ConditionalOnWebApplication;
import org.springframework.core.env.Environment;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.http.CacheControl;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.security.access.AccessDeniedException;
import org.springframework.web.bind.annotation.*;

/** Pre-enrollment accepts public CSR and a one-use secret only on its guarded ingress. */
@RestController
@ConditionalOnWebApplication(type = ConditionalOnWebApplication.Type.SERVLET)
@ConditionalOnProperty(name = "lanveriq.enrollment.pairing-http-enabled", havingValue = "true")
public class PendingEnrollmentRestController {
    private final PendingEnrollmentService enrollment;
    private final long noticeVersion;
    private final Environment environment;

    PendingEnrollmentRestController(PendingEnrollmentService enrollment, Environment env) {
        this.enrollment = enrollment;
        this.environment = env;
        this.noticeVersion = env.getRequiredProperty("lanveriq.enrollment.notice-version", Long.class);
        if (noticeVersion < 1) throw new IllegalArgumentException("Approved notice version required");
    }

    public record Platform(String family, String arch) {}
    public record Request(@JsonProperty("schema_version") int schemaVersion, String token,
                          @JsonProperty("agent_version") String agentVersion, Platform os,
                          Map<String, String> capabilities,
                          @JsonProperty("csr_pem") String csrPem,
                          @JsonProperty("policy_notice_version") long noticeVersion) {
        @Override public String toString() { return "EnrollmentRequest[REDACTED]"; }
    }
    public record Receipt(@JsonProperty("schema_version") int schemaVersion,
                          @JsonProperty("device_id") UUID deviceId,
                          @JsonProperty("enrollment_state") String enrollmentState,
                          @JsonProperty("server_time") Instant serverTime,
                          @JsonProperty("request_id") UUID requestId) {}

    @PostMapping(path = EnrollmentIngressGuard.PATH, consumes = MediaType.APPLICATION_JSON_VALUE,
            produces = MediaType.APPLICATION_JSON_VALUE)
    ResponseEntity<Receipt> enroll(jakarta.servlet.http.HttpServletRequest request,@RequestBody Request body) {
        if (body == null || body.schemaVersion() != 1 || body.noticeVersion() != noticeVersion
                || body.token() == null || !body.token().matches("[A-Za-z0-9_-]{43}")
                || body.csrPem() == null || body.csrPem().length() > CertificateSigningRequestValidator.MAX_PEM_BYTES
                || body.agentVersion() == null || !body.agentVersion().matches("[0-9A-Za-z.+-]{1,64}")
                || body.os() == null || !"linux".equals(body.os().family())
                || !("x86_64".equals(body.os().arch()) || "aarch64".equals(body.os().arch()))
                || body.capabilities() == null || body.capabilities().size() > 8
                || body.capabilities().entrySet().stream().anyMatch(e ->
                    e.getKey() == null || !e.getKey().matches("[a-z_]{1,48}") || e.getValue() == null
                    || !java.util.Set.of("supported", "unavailable", "unsupported").contains(e.getValue()))) {
            throw new IllegalArgumentException("Invalid enrollment request");
        }
        // Platform/capability declarations are not trusted inventory and are not persisted.
        boolean development=DevelopmentEnrollmentHttpMode.enabled(environment);
        if (development) DevelopmentEnrollmentHttpMode.require(environment,request,DevelopmentEnrollmentHttpMode.Route.PAIR);
        var pending = development?enrollment.registerApprovedDevelopment(body.token(),noticeVersion,body.csrPem())
                :enrollment.register(body.token(), noticeVersion, body.csrPem());
        return ResponseEntity.status(HttpStatus.ACCEPTED).cacheControl(CacheControl.noStore())
                .body(new Receipt(1, pending.deviceId(), "pending_certificate", Instant.now(), UUID.randomUUID()));
    }

    @ExceptionHandler({AccessDeniedException.class, DataIntegrityViolationException.class})
    ResponseEntity<Void> denied() {
        return ResponseEntity.status(HttpStatus.FORBIDDEN).cacheControl(CacheControl.noStore()).build();
    }
    @ExceptionHandler({IllegalArgumentException.class,
            org.springframework.http.converter.HttpMessageNotReadableException.class})
    ResponseEntity<Void> invalid() {
        return ResponseEntity.badRequest().cacheControl(CacheControl.noStore()).build();
    }
}
