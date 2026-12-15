package com.lanveriq.server.security;

import io.swagger.v3.oas.annotations.Operation;
import io.swagger.v3.oas.annotations.Parameter;
import io.swagger.v3.oas.annotations.enums.ParameterIn;
import io.swagger.v3.oas.annotations.media.Content;
import io.swagger.v3.oas.annotations.media.Schema;
import io.swagger.v3.oas.annotations.responses.ApiResponse;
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
    private static final org.slf4j.Logger LOG = org.slf4j.LoggerFactory.getLogger(AdminMemberAdmissionRestController.class);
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

    @Schema(name="AdminMemberAdmissionRequest")
    public record Request(@Schema(requiredMode=Schema.RequiredMode.REQUIRED) UUID group,@Schema(requiredMode=Schema.RequiredMode.REQUIRED) UUID target,
                          @Schema(requiredMode=Schema.RequiredMode.REQUIRED,allowableValues={"it_operator","security_auditor"}) String role) {}
    @Schema(name="AdminMemberAdmissionReceiptId")
    public record Receipt(@Schema(requiredMode=Schema.RequiredMode.REQUIRED) UUID id) {}
    @Schema(name="AdminMemberAdmissionAcceptance")
    public record Acceptance(@Schema(requiredMode=Schema.RequiredMode.REQUIRED) AdminMemberAdmissionService.Binding binding,@Schema(requiredMode=Schema.RequiredMode.REQUIRED) UUID approver) {}
    @Schema(name="AdminMemberAdmissionSelf")
    public record Self(@Schema(requiredMode=Schema.RequiredMode.REQUIRED) UUID id) {}

    @Operation(operationId="adminRequestMemberAdmission",summary="Request an exact ordinary-group member invitation",parameters={
            @Parameter(name="Origin",in=ParameterIn.HEADER,required=true,schema=@Schema(type="string")),
            @Parameter(name="X-CSRF-TOKEN",in=ParameterIn.HEADER,required=true,schema=@Schema(type="string")),
            @Parameter(name=CONFIRM,in=ParameterIn.HEADER,required=true,schema=@Schema(type="string",allowableValues={"request"}))},
            requestBody=@io.swagger.v3.oas.annotations.parameters.RequestBody(required=true,
                content=@Content(mediaType="application/json",schema=@Schema(implementation=Request.class))))
    @ApiResponse(responseCode="200",description="Confirmed command",content=@Content(mediaType="application/json",schema=@Schema(implementation=AdminMemberAdmissionService.Binding.class)))
    @ApiResponse(responseCode="400",description="Invalid command",content=@Content)
    @ApiResponse(responseCode="401",description="Current session required",content=@Content)
    @ApiResponse(responseCode="403",description="Denied",content=@Content)
    @ApiResponse(responseCode="429",description="Rate limited; no automatic retry",content=@Content)
    @PostMapping(path=PREFIX+"request",consumes="application/json",produces="application/json")
    ResponseEntity<AdminMemberAdmissionService.Binding> request(HttpServletRequest http) {
        var command=read(http,"request",Request.class);
        return ResponseEntity.ok().cacheControl(CacheControl.noStore())
                .body(service.request(command.group(),command.target(),command.role()));
    }

    @Operation(operationId="adminInspectMemberAdmission",summary="Read an exact invitation with current participant authorization",parameters={
            @Parameter(name="Origin",in=ParameterIn.HEADER,required=true,schema=@Schema(type="string")),
            @Parameter(name="X-CSRF-TOKEN",in=ParameterIn.HEADER,required=true,schema=@Schema(type="string")),
            @Parameter(name=CONFIRM,in=ParameterIn.HEADER,required=true,schema=@Schema(type="string",allowableValues={"inspect"}))},
            requestBody=@io.swagger.v3.oas.annotations.parameters.RequestBody(required=true,
                content=@Content(mediaType="application/json",schema=@Schema(implementation=Receipt.class))))
    @ApiResponse(responseCode="200",description="Confirmed command",content=@Content(mediaType="application/json",schema=@Schema(implementation=AdminMemberAdmissionService.ReceiptView.class)))
    @ApiResponse(responseCode="400",description="Invalid command",content=@Content)
    @ApiResponse(responseCode="401",description="Current session required",content=@Content)
    @ApiResponse(responseCode="403",description="Denied",content=@Content)
    @ApiResponse(responseCode="429",description="Rate limited; no automatic retry",content=@Content)
    @PostMapping(path=PREFIX+"inspect",consumes="application/json",produces="application/json")
    ResponseEntity<AdminMemberAdmissionService.ReceiptView> inspect(HttpServletRequest http) {
        var command=read(http,"inspect",Receipt.class);
        return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(service.inspect(command.id()));
    }

    @Operation(operationId="adminApproveMemberAdmission",summary="Independent Owner approves the exact invitation",parameters={
            @Parameter(name="Origin",in=ParameterIn.HEADER,required=true,schema=@Schema(type="string")),
            @Parameter(name="X-CSRF-TOKEN",in=ParameterIn.HEADER,required=true,schema=@Schema(type="string")),
            @Parameter(name=CONFIRM,in=ParameterIn.HEADER,required=true,schema=@Schema(type="string",allowableValues={"approve"}))},
            requestBody=@io.swagger.v3.oas.annotations.parameters.RequestBody(required=true,
                content=@Content(mediaType="application/json",schema=@Schema(implementation=AdminMemberAdmissionService.Binding.class))))
    @ApiResponse(responseCode="204",description="Confirmed command",content=@Content)
    @ApiResponse(responseCode="400",description="Invalid command",content=@Content)
    @ApiResponse(responseCode="401",description="Current session required",content=@Content)
    @ApiResponse(responseCode="403",description="Denied",content=@Content)
    @ApiResponse(responseCode="429",description="Rate limited; no automatic retry",content=@Content)
    @PostMapping(path=PREFIX+"approve",consumes="application/json")
    ResponseEntity<Void> approve(HttpServletRequest http) {
        service.approve(read(http,"approve",AdminMemberAdmissionService.Binding.class));
        return done();
    }

    @Operation(operationId="adminAcceptMemberAdmission",summary="Target accepts the exact invitation and approver",parameters={
            @Parameter(name="Origin",in=ParameterIn.HEADER,required=true,schema=@Schema(type="string")),
            @Parameter(name="X-CSRF-TOKEN",in=ParameterIn.HEADER,required=true,schema=@Schema(type="string")),
            @Parameter(name=CONFIRM,in=ParameterIn.HEADER,required=true,schema=@Schema(type="string",allowableValues={"accept"}))},
            requestBody=@io.swagger.v3.oas.annotations.parameters.RequestBody(required=true,
                content=@Content(mediaType="application/json",schema=@Schema(implementation=Acceptance.class))))
    @ApiResponse(responseCode="204",description="Confirmed command",content=@Content)
    @ApiResponse(responseCode="400",description="Invalid command",content=@Content)
    @ApiResponse(responseCode="401",description="Current session required",content=@Content)
    @ApiResponse(responseCode="403",description="Denied",content=@Content)
    @ApiResponse(responseCode="429",description="Rate limited; no automatic retry",content=@Content)
    @PostMapping(path=PREFIX+"accept",consumes="application/json")
    ResponseEntity<Void> accept(HttpServletRequest http) {
        var command=read(http,"accept",Acceptance.class);
        service.accept(command.binding(),command.approver());
        return done();
    }

    @Operation(operationId="adminRevokeMemberAdmission",summary="Participant withdraws the exact invitation",parameters={
            @Parameter(name="Origin",in=ParameterIn.HEADER,required=true,schema=@Schema(type="string")),
            @Parameter(name="X-CSRF-TOKEN",in=ParameterIn.HEADER,required=true,schema=@Schema(type="string")),
            @Parameter(name=CONFIRM,in=ParameterIn.HEADER,required=true,schema=@Schema(type="string",allowableValues={"revoke"}))},
            requestBody=@io.swagger.v3.oas.annotations.parameters.RequestBody(required=true,
                content=@Content(mediaType="application/json",schema=@Schema(implementation=AdminMemberAdmissionService.Binding.class))))
    @ApiResponse(responseCode="204",description="Confirmed command",content=@Content)
    @ApiResponse(responseCode="400",description="Invalid command",content=@Content)
    @ApiResponse(responseCode="401",description="Current session required",content=@Content)
    @ApiResponse(responseCode="403",description="Denied",content=@Content)
    @ApiResponse(responseCode="429",description="Rate limited; no automatic retry",content=@Content)
    @PostMapping(path=PREFIX+"revoke",consumes="application/json")
    ResponseEntity<Void> revoke(HttpServletRequest http) {
        service.revoke(read(http,"revoke",AdminMemberAdmissionService.Binding.class));
        return done();
    }

    @Operation(operationId="adminMemberAdmissionSelf",summary="Read only the current authenticated account UUID",parameters={
            @Parameter(name="Origin",in=ParameterIn.HEADER,required=true,schema=@Schema(type="string")),
            @Parameter(name="X-CSRF-TOKEN",in=ParameterIn.HEADER,required=true,schema=@Schema(type="string")),
            @Parameter(name=CONFIRM,in=ParameterIn.HEADER,required=true,schema=@Schema(type="string",allowableValues={"self"}))})
    @ApiResponse(responseCode="200",description="Confirmed command",content=@Content(mediaType="application/json",schema=@Schema(implementation=Self.class)))
    @ApiResponse(responseCode="400",description="Invalid command",content=@Content)
    @ApiResponse(responseCode="401",description="Current session required",content=@Content)
    @ApiResponse(responseCode="403",description="Denied",content=@Content)
    @ApiResponse(responseCode="429",description="Rate limited; no automatic retry",content=@Content)
    @PostMapping(path=PREFIX+"self",produces="application/json")
    ResponseEntity<Self> self(HttpServletRequest http) throws IOException {
        requireCommand(http,"self");
        if (http.getContentLengthLong()>0 || http.getInputStream().read()!=-1)
            throw new IllegalArgumentException("Invalid identity command");
        return ResponseEntity.ok().cacheControl(CacheControl.noStore())
                .body(new Self(AdminManagementService.principal().userId()));
    }

    private void requireCommand(HttpServletRequest http,String action) {
        if (!http.isSecure()) throw new AccessDeniedException("Management HTTPS required");
        var confirmation=Collections.list(http.getHeaders(CONFIRM));
        if (confirmation.size()!=1 || !action.equals(confirmation.getFirst())
                || http.getQueryString()!=null || http.getHeader("Transfer-Encoding")!=null
                || http.getHeader("Content-Encoding")!=null)
            throw new IllegalArgumentException("Invalid invitation command");
    }

    private <T> T read(HttpServletRequest http,String action,Class<T> type) {
        requireCommand(http,action);
        long length=http.getContentLengthLong();
        if (length<1 || length>MAX_BYTES) throw new IllegalArgumentException("Invalid invitation command");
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
    ResponseEntity<Void> denied(HttpServletRequest http) {
        // This handler runs after the transactional service has rolled back.
        // Only a constant route action is used, never the submitted target
        // or receipt. Security-filter and malformed-request denials remain
        // distinct and are not covered by this business-denial audit.
        String path=http.getServletPath().isEmpty()?http.getRequestURI():http.getServletPath();
        if (path.startsWith(PREFIX)) {
            String command=path.substring(PREFIX.length());
            try {
                service.recordHttpDenial(command);
            } catch (RuntimeException unavailable) {
                // Fixed diagnostic: no exception/body/identifier is logged.
                LOG.warn("LANVERIQ_MEMBER_ADMISSION_DENIAL_AUDIT_UNAVAILABLE");
            }
        }
        return ResponseEntity.status(403).cacheControl(CacheControl.noStore()).build();
    }
}
