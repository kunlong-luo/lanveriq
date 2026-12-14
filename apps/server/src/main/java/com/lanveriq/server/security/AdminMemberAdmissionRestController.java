package com.lanveriq.server.security;

import io.swagger.v3.oas.annotations.Operation;
import io.swagger.v3.oas.annotations.security.SecurityRequirement;
import jakarta.servlet.http.HttpServletRequest;
import java.io.IOException;
import java.nio.ByteBuffer;
import java.nio.charset.StandardCharsets;
import java.util.Collections;
import java.util.UUID;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.boot.autoconfigure.condition.ConditionalOnWebApplication;
import org.springframework.context.annotation.Profile;
import org.springframework.http.CacheControl;
import org.springframework.http.ResponseEntity;
import org.springframework.security.access.AccessDeniedException;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RestController;
import tools.jackson.core.JacksonException;
import tools.jackson.core.StreamReadFeature;
import tools.jackson.databind.DeserializationFeature;
import tools.jackson.databind.json.JsonMapper;

/** Exact command boundary, independently default OFF. No account lookup,
 * invitation enumeration, global privileges or production profile access.
 * The existing management chain owns Origin/CSRF/current-session checks.
 */
@RestController
@Profile("!prod")
@ConditionalOnWebApplication(type=ConditionalOnWebApplication.Type.SERVLET)
@ConditionalOnProperty(name={"lanveriq.console.auth.enabled","lanveriq.device-directory.enabled",
        "lanveriq.device-directory.http-enabled","lanveriq.admin-management.http-enabled",
        "lanveriq.admin-management.member-admission-enabled",
        "lanveriq.admin-management.member-admission-http-enabled"},havingValue="true")
@SecurityRequirement(name="consoleSession")
public class AdminMemberAdmissionRestController {
    private static final String PREFIX="/api/v1/admin/member-admissions/";
    private static final int MAX_BYTES=1024;
    private static final String CONFIRM="X-Lanveriq-Confirm-Member-Admission";
    private final AdminMemberAdmissionService service;
    private final JsonMapper wire=JsonMapper.builder()
            .enable(StreamReadFeature.STRICT_DUPLICATE_DETECTION)
            .enable(DeserializationFeature.FAIL_ON_UNKNOWN_PROPERTIES)
            .enable(DeserializationFeature.FAIL_ON_TRAILING_TOKENS).build();

    AdminMemberAdmissionRestController(AdminMemberAdmissionService service) {
        this.service=service;
    }

    public record Request(UUID group,UUID target,String role) {}
    public record Receipt(UUID id) {}
    public record Acceptance(AdminMemberAdmissionService.Binding binding,UUID approver) {}

    @Operation(operationId="adminRequestMemberAdmission",summary="Request an exact ordinary-group member invitation")
    @PostMapping(path=PREFIX+"request",consumes="application/json",produces="application/json")
    ResponseEntity<AdminMemberAdmissionService.Binding> request(HttpServletRequest http) {
        var command=read(http,"request",Request.class);
        return ResponseEntity.ok().cacheControl(CacheControl.noStore())
                .body(service.request(command.group(),command.target(),command.role()));
    }

    @Operation(operationId="adminInspectMemberAdmission",summary="Read an exact invitation with current participant authorization")
    @PostMapping(path=PREFIX+"inspect",consumes="application/json",produces="application/json")
    ResponseEntity<AdminMemberAdmissionService.ReceiptView> inspect(HttpServletRequest http) {
        var command=read(http,"inspect",Receipt.class);
        return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(service.inspect(command.id()));
    }

    @Operation(operationId="adminApproveMemberAdmission",summary="Independent Owner approves the exact invitation")
    @PostMapping(path=PREFIX+"approve",consumes="application/json")
    ResponseEntity<Void> approve(HttpServletRequest http) {
        service.approve(read(http,"approve",AdminMemberAdmissionService.Binding.class));
        return done();
    }

    @Operation(operationId="adminAcceptMemberAdmission",summary="Target accepts the exact invitation and approver")
    @PostMapping(path=PREFIX+"accept",consumes="application/json")
    ResponseEntity<Void> accept(HttpServletRequest http) {
        var command=read(http,"accept",Acceptance.class);
        service.accept(command.binding(),command.approver());
        return done();
    }

    @Operation(operationId="adminRevokeMemberAdmission",summary="Participant withdraws the exact invitation")
    @PostMapping(path=PREFIX+"revoke",consumes="application/json")
    ResponseEntity<Void> revoke(HttpServletRequest http) {
        service.revoke(read(http,"revoke",AdminMemberAdmissionService.Binding.class));
        return done();
    }

    private <T> T read(HttpServletRequest http,String action,Class<T> type) {
        if (!http.isSecure()) throw new AccessDeniedException("Management HTTPS required");
        var confirmation=Collections.list(http.getHeaders(CONFIRM));
        long length=http.getContentLengthLong();
        if (confirmation.size()!=1 || !action.equals(confirmation.getFirst())
                || http.getQueryString()!=null || length<1 || length>MAX_BYTES
                || http.getHeader("Transfer-Encoding")!=null
                || http.getHeader("Content-Encoding")!=null)
            throw new IllegalArgumentException("Invalid invitation command");
        try {
            byte[] bytes=http.getInputStream().readNBytes(MAX_BYTES+1);
            if (bytes.length!=length) throw new IllegalArgumentException("Invalid invitation command");
            String json=StandardCharsets.UTF_8.newDecoder().decode(ByteBuffer.wrap(bytes)).toString();
            T command=wire.readValue(json,type);
            if (command==null) throw new IllegalArgumentException("Invalid invitation command");
            return command;
        } catch (IOException | JacksonException invalid) {
            throw new IllegalArgumentException("Invalid invitation command");
        }
    }

    private static ResponseEntity<Void> done() {
        return ResponseEntity.noContent().cacheControl(CacheControl.noStore()).build();
    }

    @ExceptionHandler(IllegalArgumentException.class)
    ResponseEntity<Void> invalid() {
        return ResponseEntity.badRequest().cacheControl(CacheControl.noStore()).build();
    }
    @ExceptionHandler(AccessDeniedException.class)
    ResponseEntity<Void> denied() {
        return ResponseEntity.status(403).cacheControl(CacheControl.noStore()).build();
    }
}
