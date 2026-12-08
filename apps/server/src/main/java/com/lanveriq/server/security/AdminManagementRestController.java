package com.lanveriq.server.security;

import io.swagger.v3.oas.annotations.Operation;
import io.swagger.v3.oas.annotations.Parameter;
import io.swagger.v3.oas.annotations.enums.ParameterIn;
import io.swagger.v3.oas.annotations.media.Content;
import io.swagger.v3.oas.annotations.media.Schema;
import io.swagger.v3.oas.annotations.responses.ApiResponse;
import java.util.List;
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

    @Schema(name = "AdminManagedGroupPage")
    public record GroupPage(@Schema(requiredMode = Schema.RequiredMode.REQUIRED) List<AdminManagementService.Group> items,
                            @Schema(nullable = true, requiredMode = Schema.RequiredMode.NOT_REQUIRED) UUID nextCursor) {}
    @Schema(name = "AdminManagedMemberPage")
    public record MemberPage(@Schema(requiredMode = Schema.RequiredMode.REQUIRED) List<AdminManagementService.Member> items,
                             @Schema(nullable = true, requiredMode = Schema.RequiredMode.NOT_REQUIRED) UUID nextCursor) {}
    @Schema(name = "AdminManagementAuditPage")
    public record AuditPage(@Schema(requiredMode = Schema.RequiredMode.REQUIRED) List<AdminManagementService.Audit> items,
                            @Schema(nullable = true, requiredMode = Schema.RequiredMode.NOT_REQUIRED) UUID nextCursor) {}

    @Operation(operationId = "adminManagedGroups", summary = "List currently owned groups")
    @ApiResponse(responseCode = "200", description = "Scoped page",
            content = @Content(mediaType = "application/json", schema = @Schema(implementation = GroupPage.class)))
    @ApiResponse(responseCode = "400", description = "Invalid page", content = @Content)
    @ApiResponse(responseCode = "401", description = "Current session required", content = @Content)
    @ApiResponse(responseCode = "403", description = "Denied", content = @Content)
    @GetMapping(path = "/api/v1/admin/groups", produces = "application/json")
    ResponseEntity<GroupPage> groups(
            @RequestParam(name="cursor", required=false) UUID cursor,
            @RequestParam(name="limit", defaultValue="50") int limit, HttpServletRequest request) {
        requireHttps(request);
        var page = management.groups(cursor, limit);
        return noStore(new GroupPage(page.items(), page.nextCursor()));
    }

    @Operation(operationId = "adminManagedMembers", summary = "List current group members")
    @ApiResponse(responseCode = "200", description = "Scoped page",
            content = @Content(mediaType = "application/json", schema = @Schema(implementation = MemberPage.class)))
    @ApiResponse(responseCode = "400", description = "Invalid page", content = @Content)
    @ApiResponse(responseCode = "401", description = "Current session required", content = @Content)
    @ApiResponse(responseCode = "403", description = "Denied", content = @Content)
    @GetMapping(path = "/api/v1/admin/groups/{group}/members", produces = "application/json")
    ResponseEntity<MemberPage> members(
            @PathVariable("group") UUID group, @RequestParam(name="cursor", required=false) UUID cursor,
            @RequestParam(name="limit", defaultValue="50") int limit, HttpServletRequest request) {
        requireHttps(request);
        var page = management.members(group, cursor, limit);
        return noStore(new MemberPage(page.items(), page.nextCursor()));
    }

    @Operation(operationId = "adminManagementAudit", summary = "Explicit audited management metadata read",
            parameters = {@Parameter(name = "X-Lanveriq-Audit-Read", in = ParameterIn.HEADER, required = true, schema = @Schema(type = "string", allowableValues = {"management"}))})
    @ApiResponse(responseCode = "200", description = "Scoped page after audit commit",
            content = @Content(mediaType = "application/json", schema = @Schema(implementation = AuditPage.class)))
    @ApiResponse(responseCode = "400", description = "Invalid page or missing explicit header", content = @Content)
    @ApiResponse(responseCode = "401", description = "Current session required", content = @Content)
    @ApiResponse(responseCode = "403", description = "Denied", content = @Content)
    @GetMapping(path = "/api/v1/admin/groups/{group}/audit", produces = "application/json")
    ResponseEntity<AuditPage> audit(
            @PathVariable("group") UUID group, @RequestParam(name="cursor", required=false) UUID cursor,
            @RequestParam(name="limit", defaultValue="50") int limit, HttpServletRequest request) {
        requireHttps(request);
        if (!exact(request, "X-Lanveriq-Audit-Read", "management")) throw new IllegalArgumentException();
        var page = management.audit(group, cursor, limit);
        return noStore(new AuditPage(page.items(), page.nextCursor()));
    }

    @Operation(operationId = "adminChangeRole", summary = "Explicit bounded same-group role grant or revoke",
            parameters = {
                    @Parameter(name = "Origin", in = ParameterIn.HEADER, required = true, schema = @Schema(type = "string")),
                    @Parameter(name = "X-CSRF-TOKEN", in = ParameterIn.HEADER, required = true, schema = @Schema(type = "string")),
                    @Parameter(name = "X-Lanveriq-Confirm-Role", in = ParameterIn.HEADER, required = true, schema = @Schema(type = "string"))
            })
    @ApiResponse(responseCode = "204", description = "Confirmed operation; no body", content = @Content)
    @ApiResponse(responseCode = "400", description = "Invalid request or confirmation", content = @Content)
    @ApiResponse(responseCode = "401", description = "Current session required", content = @Content)
    @ApiResponse(responseCode = "403", description = "Denied", content = @Content)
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

    @Operation(operationId = "adminRenameGroup", summary = "Rename with current name digest and atomic audit",
            parameters = {
                    @Parameter(name = "Origin", in = ParameterIn.HEADER, required = true, schema = @Schema(type = "string")),
                    @Parameter(name = "X-CSRF-TOKEN", in = ParameterIn.HEADER, required = true, schema = @Schema(type = "string")),
                    @Parameter(name = "X-Lanveriq-Confirm-Group", in = ParameterIn.HEADER, required = true, schema = @Schema(type = "string")),
                    @Parameter(name = "X-Lanveriq-Expected-Name-Sha256", in = ParameterIn.HEADER, required = true, schema = @Schema(type = "string", pattern = "[0-9a-f]{64}"))
            }, requestBody = @io.swagger.v3.oas.annotations.parameters.RequestBody(required = true,
                    content = @Content(mediaType = "text/plain",
                            schema = @Schema(type = "string", minLength = 1, maxLength = 120,
                                    description = "Strict UTF-8, at most 480 bytes; no control/format characters"))))
    @ApiResponse(responseCode = "204", description = "Confirmed operation; no body", content = @Content)
    @ApiResponse(responseCode = "400", description = "Invalid request or confirmation", content = @Content)
    @ApiResponse(responseCode = "401", description = "Current session required", content = @Content)
    @ApiResponse(responseCode = "403", description = "Denied", content = @Content)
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

    @Operation(operationId = "adminRevokeSessions", summary = "Rotate all sessions of an eligible same-group account",
            parameters = {
                    @Parameter(name = "Origin", in = ParameterIn.HEADER, required = true, schema = @Schema(type = "string")),
                    @Parameter(name = "X-CSRF-TOKEN", in = ParameterIn.HEADER, required = true, schema = @Schema(type = "string")),
                    @Parameter(name = "X-Lanveriq-Confirm-Sessions", in = ParameterIn.HEADER, required = true, schema = @Schema(type = "string"))
            })
    @ApiResponse(responseCode = "204", description = "Confirmed operation; no body", content = @Content)
    @ApiResponse(responseCode = "400", description = "Invalid request or confirmation", content = @Content)
    @ApiResponse(responseCode = "401", description = "Current session required", content = @Content)
    @ApiResponse(responseCode = "403", description = "Denied", content = @Content)
    @ApiResponse(responseCode = "429", description = "Rate limited; do not automatically retry", content = @Content)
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

    @Operation(operationId = "adminRemoveMember", summary = "Explicit group-local member offboarding",
            parameters = {
                    @Parameter(name = "Origin", in = ParameterIn.HEADER, required = true, schema = @Schema(type = "string")),
                    @Parameter(name = "X-CSRF-TOKEN", in = ParameterIn.HEADER, required = true, schema = @Schema(type = "string")),
                    @Parameter(name = "X-Lanveriq-Confirm-Member-Removal", in = ParameterIn.HEADER, required = true, schema = @Schema(type = "string"))
            })
    @ApiResponse(responseCode = "204", description = "Membership removed; no body", content = @Content)
    @ApiResponse(responseCode = "400", description = "Invalid confirmation", content = @Content)
    @ApiResponse(responseCode = "401", description = "Current session required", content = @Content)
    @ApiResponse(responseCode = "403", description = "Denied", content = @Content)
    @PostMapping("/api/v1/admin/groups/{group}/members/{target}/remove")
    ResponseEntity<Void> removeMember(@PathVariable("group") UUID group,
            @PathVariable("target") UUID target, HttpServletRequest request) throws IOException {
        requireHttps(request);
        if (!exact(request, "X-Lanveriq-Confirm-Member-Removal", group + "/" + target)
                || request.getQueryString() != null || request.getContentLengthLong() > 0
                || request.getHeader("Transfer-Encoding") != null || request.getInputStream().read() != -1)
            throw new IllegalArgumentException("Invalid membership confirmation");
        management.removeMember(group, target);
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
