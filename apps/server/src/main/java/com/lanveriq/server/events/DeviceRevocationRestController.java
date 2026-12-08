package com.lanveriq.server.events;

import io.swagger.v3.oas.annotations.Operation;
import io.swagger.v3.oas.annotations.Parameter;
import io.swagger.v3.oas.annotations.enums.ParameterIn;
import io.swagger.v3.oas.annotations.media.Content;
import io.swagger.v3.oas.annotations.media.Schema;
import io.swagger.v3.oas.annotations.responses.ApiResponse;
import io.swagger.v3.oas.annotations.security.SecurityRequirement;
import jakarta.servlet.http.HttpServletRequest;
import java.io.IOException;
import java.util.Collections;
import java.util.UUID;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.boot.autoconfigure.condition.ConditionalOnWebApplication;
import org.springframework.http.CacheControl;
import org.springframework.http.ResponseEntity;
import org.springframework.security.access.AccessDeniedException;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RestController;

/** Explicitly gated console adapter; never an Agent or independent pairing close route. */
@RestController
@ConditionalOnWebApplication(type = ConditionalOnWebApplication.Type.SERVLET)
@ConditionalOnProperty(name = {"lanveriq.console.auth.enabled",
        "lanveriq.device-directory.enabled", "lanveriq.device-directory.http-enabled",
        "lanveriq.device-revocation.enabled", "lanveriq.device-revocation.http-enabled"},
        havingValue = "true")
@SecurityRequirement(name = "consoleSession")
public class DeviceRevocationRestController {
    private final DeviceRevocationService revocation;

    public DeviceRevocationRestController(DeviceRevocationService revocation) {
        this.revocation = revocation;
    }

    @Operation(operationId = "adminRevokeDevice", summary = "Explicit terminal revocation of an ordinary scoped device",
            description = "Requires live console session, CSRF and exact X-Lanveriq-Confirm-Device UUID; no body. Independent development pairing is excluded.",
            parameters = {@Parameter(name = "Origin", in = ParameterIn.HEADER, required = true, schema = @Schema(type = "string")), @Parameter(name = "X-CSRF-TOKEN", in = ParameterIn.HEADER, required = true, schema = @Schema(type = "string")), @Parameter(name = "X-Lanveriq-Confirm-Device", in = ParameterIn.HEADER, required = true, schema = @Schema(type = "string"))})
    @ApiResponse(responseCode = "204", description = "Revoked or authorized idempotent retry", content = @Content)
    @ApiResponse(responseCode = "400", description = "Invalid explicit confirmation", content = @Content)
    @ApiResponse(responseCode = "401", description = "Current session required", content = @Content)
    @ApiResponse(responseCode = "403", description = "Not authorized", content = @Content)
    @PostMapping("/api/v1/devices/{deviceId}/revoke")
    ResponseEntity<Void> revoke(@PathVariable("deviceId") String rawId,
                                HttpServletRequest request) throws IOException {
        if (!request.isSecure()) return result(403);
        UUID deviceId;
        try {
            deviceId = UUID.fromString(rawId);
        } catch (IllegalArgumentException invalid) {
            return result(400);
        }
        var confirmation = Collections.list(request.getHeaders("X-Lanveriq-Confirm-Device"));
        if (!deviceId.toString().equals(rawId) || deviceId.equals(new UUID(0, 0))
                || confirmation.size() != 1 || !rawId.equals(confirmation.getFirst())
                || request.getQueryString() != null || request.getContentLengthLong() > 0
                || request.getHeader("Transfer-Encoding") != null
                || request.getInputStream().read() != -1) {
            return result(400);
        }
        try {
            revocation.revoke(deviceId);
            return result(204);
        } catch (AccessDeniedException denied) {
            return result(403);
        }
    }

    private static ResponseEntity<Void> result(int status) {
        return ResponseEntity.status(status).cacheControl(CacheControl.noStore()).build();
    }
}
