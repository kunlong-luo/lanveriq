package com.lanveriq.server.security;

import jakarta.servlet.http.HttpServletRequest;
import java.io.IOException;
import java.nio.ByteBuffer;
import java.nio.charset.CharacterCodingException;
import java.nio.charset.CodingErrorAction;
import java.nio.charset.StandardCharsets;
import java.util.Collections;
import java.util.UUID;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.boot.autoconfigure.condition.ConditionalOnWebApplication;
import org.springframework.http.CacheControl;
import org.springframework.http.ResponseEntity;
import org.springframework.security.access.AccessDeniedException;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

@RestController
@ConditionalOnWebApplication(type = ConditionalOnWebApplication.Type.SERVLET)
@ConditionalOnProperty(name = {"lanveriq.console.auth.enabled",
        "lanveriq.device-directory.enabled", "lanveriq.device-directory.http-enabled",
        "lanveriq.admin-management.http-enabled"}, havingValue = "true")
@io.swagger.v3.oas.annotations.security.SecurityRequirement(name = "consoleSession")
public class AdminManagementRestController {
    private final AdminManagementService management;
    private final AdminSessionRevocationService sessions;

    AdminManagementRestController(AdminManagementService management, AdminSessionRevocationService sessions) {
        this.management = management;
        this.sessions = sessions;
    }

    @GetMapping("/api/v1/admin/groups")
    ResponseEntity<AdminManagementService.Page<AdminManagementService.Group>> groups(
            @RequestParam(name="cursor", required=false) UUID cursor,
            @RequestParam(name="limit", defaultValue="50") int limit, HttpServletRequest request) {
        requireHttps(request);
        return noStore(management.groups(cursor, limit));
    }

    @GetMapping("/api/v1/admin/groups/{group}/members")
    ResponseEntity<AdminManagementService.Page<AdminManagementService.Member>> members(
            @PathVariable("group") UUID group, @RequestParam(name="cursor", required=false) UUID cursor,
            @RequestParam(name="limit", defaultValue="50") int limit, HttpServletRequest request) {
        requireHttps(request);
        return noStore(management.members(group, cursor, limit));
    }

    @GetMapping("/api/v1/admin/groups/{group}/audit")
    ResponseEntity<AdminManagementService.Page<AdminManagementService.Audit>> audit(
            @PathVariable("group") UUID group, @RequestParam(name="cursor", required=false) UUID cursor,
            @RequestParam(name="limit", defaultValue="50") int limit, HttpServletRequest request) {
        requireHttps(request);
        if (!exact(request, "X-Lanveriq-Audit-Read", "management")) throw new IllegalArgumentException();
        return noStore(management.audit(group, cursor, limit));
    }

    @PostMapping("/api/v1/admin/groups/{group}/members/{target}/roles/{role}/{operation}")
    ResponseEntity<Void> role(@PathVariable("group") UUID group, @PathVariable("target") UUID target,
            @PathVariable("role") String role, @PathVariable("operation") String operation,
            HttpServletRequest request) throws IOException {
        if (!request.isSecure() || !("grant".equals(operation) || "revoke".equals(operation))
                || !exact(request, "X-Lanveriq-Confirm-Role", group + "/" + target + "/" + role + "/" + operation)
                || request.getQueryString() != null || request.getContentLengthLong() > 0
                || request.getHeader("Transfer-Encoding") != null || request.getInputStream().read() != -1) {
            throw new IllegalArgumentException("Invalid management confirmation");
        }
        management.changeRole(group, target, role, "grant".equals(operation));
        return ResponseEntity.noContent().cacheControl(CacheControl.noStore()).build();
    }

    @PostMapping(path="/api/v1/admin/groups/{group}/rename", consumes="text/plain")
    ResponseEntity<Void> rename(@PathVariable("group") UUID group, HttpServletRequest request)
            throws IOException {
        requireHttps(request);
        var revisions = Collections.list(request.getHeaders("X-Lanveriq-Expected-Name-Sha256"));
        long length = request.getContentLengthLong();
        if (!exact(request, "X-Lanveriq-Confirm-Group", group.toString())
                || revisions.size() != 1 || request.getQueryString() != null
                || length < 1 || length > 480 || request.getHeader("Transfer-Encoding") != null)
            throw new IllegalArgumentException("Invalid rename confirmation");
        byte[] body = request.getInputStream().readNBytes(481);
        if (body.length != length) throw new IllegalArgumentException("Invalid rename body");
        String name;
        try {
            name = StandardCharsets.UTF_8.newDecoder()
                    .onMalformedInput(CodingErrorAction.REPORT)
                    .onUnmappableCharacter(CodingErrorAction.REPORT)
                    .decode(ByteBuffer.wrap(body)).toString();
        } catch (CharacterCodingException invalid) {
            throw new IllegalArgumentException("Invalid group name");
        }
        management.renameGroup(group, revisions.getFirst(), name);
        return ResponseEntity.noContent().cacheControl(CacheControl.noStore()).build();
    }

    @PostMapping("/api/v1/admin/groups/{group}/members/{target}/revoke-sessions")
    ResponseEntity<Void> revokeSessions(@PathVariable("group") UUID group,
            @PathVariable("target") UUID target, HttpServletRequest request) throws IOException {
        requireHttps(request);
        if (!exact(request, "X-Lanveriq-Confirm-Sessions", group + "/" + target)
                || request.getQueryString() != null || request.getContentLengthLong() > 0
                || request.getHeader("Transfer-Encoding") != null || request.getInputStream().read() != -1)
            throw new IllegalArgumentException("Invalid session revocation confirmation");
        sessions.revokeAll(target, group);
        // Never expose the account epoch. This is an explicit non-idempotent
        // action; the client must not automatically retry an ambiguous result.
        return ResponseEntity.noContent().cacheControl(CacheControl.noStore()).build();
    }

    private static void requireHttps(HttpServletRequest request) {
        if (!request.isSecure()) throw new AccessDeniedException("Management HTTPS required");
    }

    private static boolean exact(HttpServletRequest request, String name, String expected) {
        var values = Collections.list(request.getHeaders(name));
        return values.size() == 1 && expected.equals(values.getFirst());
    }

    private static <T> ResponseEntity<T> noStore(T body) {
        return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(body);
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
