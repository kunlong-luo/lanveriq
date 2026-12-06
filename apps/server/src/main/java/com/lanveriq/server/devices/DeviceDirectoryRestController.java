package com.lanveriq.server.devices;

import io.swagger.v3.oas.annotations.Operation;
import io.swagger.v3.oas.annotations.Parameter;
import io.swagger.v3.oas.annotations.responses.ApiResponse;
import io.swagger.v3.oas.annotations.security.SecurityRequirement;
import io.swagger.v3.oas.annotations.security.SecurityScheme;
import io.swagger.v3.oas.annotations.enums.SecuritySchemeIn;
import io.swagger.v3.oas.annotations.enums.SecuritySchemeType;
import java.util.UUID;
import jakarta.servlet.http.HttpServletRequest;
import io.swagger.v3.oas.annotations.media.Content;
import io.swagger.v3.oas.annotations.media.Schema;
import org.springframework.web.bind.annotation.RequestHeader;
import org.springframework.web.bind.MissingRequestHeaderException;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.boot.autoconfigure.condition.ConditionalOnWebApplication;
import org.springframework.http.CacheControl;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

/**
 * Staged console-only read path. Three independent explicit switches are
 * required. Spring Security has a separate matching chain; it rejects
 * unauthenticated sessions and non-console Host/Origin even after opt-in.
 *
 * NOT permission to expose a production endpoint before TLS/PG/manual gates.
 */
@RestController
@SecurityScheme(name = "consoleSession", type = SecuritySchemeType.APIKEY,
        in = SecuritySchemeIn.COOKIE, paramName = "__Host-lanveriq-session")
@SecurityRequirement(name = "consoleSession")
@ConditionalOnWebApplication(type = ConditionalOnWebApplication.Type.SERVLET)
@ConditionalOnProperty(
        name = {"lanveriq.console.auth.enabled",
                "lanveriq.device-directory.enabled",
                "lanveriq.device-directory.http-enabled"},
        havingValue = "true")
public class DeviceDirectoryRestController {
    private final DeviceDirectoryService directory;

    DeviceDirectoryRestController(DeviceDirectoryService directory) {
        this.directory = directory;
    }

    @Operation(summary = "List current group-authorized device health summaries",
            description = "UUID ascending keyset only; optional group_id and literal label_prefix are"
                    + " intersected with live role/group scope. No global name sort or totals.")
    @ApiResponse(responseCode = "200", description = "Scoped device page")
    @ApiResponse(responseCode = "401", description = "Authentication required or revoked session")
    @ApiResponse(responseCode = "403", description = "Invalid console origin/host")
    @GetMapping(path = "/api/v1/devices", produces = MediaType.APPLICATION_JSON_VALUE)
    ResponseEntity<DeviceDirectoryRestResponse.Page> list(
            @Parameter(description = "Last returned device ID, for UUID keyset pagination")
            @RequestParam(name = "cursor", required = false) UUID cursor,
            @Parameter(description = "Maximum results per page, 1 to 100")
            @RequestParam(name = "limit", defaultValue = "50") int limit,
            @Parameter(description = "Optional additional group intersection, never a grant")
            @RequestParam(name = "group_id", required = false) UUID groupId,
            @Parameter(description = "Optional literal case-insensitive device label prefix, 1-64 characters")
            @RequestParam(name = "label_prefix", required = false) String labelPrefix,
            @Parameter(description = "Only device_id_asc is supported with UUID cursor")
            @RequestParam(name = "sort", defaultValue = "device_id_asc") String sort) {
        var query = new DeviceDirectoryListQuery(groupId, labelPrefix, sort);
        // Preserve the already accepted no-filter controller/service contract
        // for existing session and browser tests; both paths use the same
        // scoped JPA implementation. Invalid sort never reaches this branch.
        DeviceDirectoryPage page = query.hasFilters()
                ? directory.list(cursor, limit, query)
                : directory.list(cursor, limit);
        return ResponseEntity.ok().cacheControl(CacheControl.noStore())
                .body(DeviceDirectoryRestResponse.Page.from(page));
    }

    @Operation(summary = "Read one group-authorized device health and asset detail",
            description = "Unknown and out-of-scope identifiers are indistinguishable; operational asset summaries require a live data-category grant")
    @ApiResponse(responseCode = "200", description = "Scoped health and asset detail")
    @ApiResponse(responseCode = "404", description = "No visible device with this identifier")
    @GetMapping(path = "/api/v1/devices/{deviceId}",
            produces = MediaType.APPLICATION_JSON_VALUE)
    ResponseEntity<DeviceDirectoryRestResponse.DeviceItem> find(
            @PathVariable("deviceId") UUID deviceId) {
        return directory.find(deviceId)
                .map(DeviceDirectoryRestResponse.DeviceItem::from)
                .map(value -> ResponseEntity.ok().cacheControl(CacheControl.noStore())
                        .body(value))
                .orElseGet(() -> ResponseEntity.status(HttpStatus.NOT_FOUND)
                        .cacheControl(CacheControl.noStore()).build());
    }

    @Operation(summary = "Explicit audited network inventory read",
            description = "Current same-group network role and live internal_operational grant; metadata audit commits before response")
    @ApiResponse(responseCode = "200", description = "Restricted current network revision",
            content = @Content(mediaType = "application/json",
                    schema = @Schema(implementation = DeviceDirectoryEntry.NetworkDetail.class)))
    @ApiResponse(responseCode = "400", description = "Missing or invalid explicit read header", content = @Content)
    @ApiResponse(responseCode = "401", description = "Authentication required", content = @Content)
    @ApiResponse(responseCode = "403", description = "Console perimeter rejected", content = @Content)
    @ApiResponse(responseCode = "404", description = "No authorized audited network detail", content = @Content)
    @GetMapping(path = "/api/v1/devices/{deviceId}/network", produces = MediaType.APPLICATION_JSON_VALUE)
    ResponseEntity<DeviceDirectoryEntry.NetworkDetail> findNetwork(
            @PathVariable("deviceId") UUID deviceId,
            @RequestHeader("X-Lanveriq-Asset-Read") String explicitRead,
            HttpServletRequest request) {
        if (!"network".equals(explicitRead) || request.getQueryString() != null
                || java.util.Collections.list(request.getHeaders("X-Lanveriq-Asset-Read")).size() != 1) {
            throw new IllegalArgumentException("Explicit network read required");
        }
        return directory.findNetwork(deviceId)
                .map(value -> ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(value))
                .orElseGet(() -> ResponseEntity.status(HttpStatus.NOT_FOUND)
                        .cacheControl(CacheControl.noStore()).build());
    }

    @ExceptionHandler({IllegalArgumentException.class, MissingRequestHeaderException.class})
    ResponseEntity<Void> invalidQuery() {
        return ResponseEntity.badRequest().cacheControl(CacheControl.noStore()).build();
    }
}
