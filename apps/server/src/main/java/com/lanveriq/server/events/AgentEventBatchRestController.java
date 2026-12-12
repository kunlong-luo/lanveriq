package com.lanveriq.server.events;

import jakarta.servlet.http.HttpServletRequest;
import java.io.IOException;
import java.nio.ByteBuffer;
import java.nio.charset.StandardCharsets;
import java.util.Objects;
import java.util.UUID;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.boot.autoconfigure.condition.ConditionalOnWebApplication;
import org.springframework.context.annotation.Profile;
import org.springframework.http.CacheControl;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RestController;
import tools.jackson.core.JacksonException;
import tools.jackson.core.StreamReadFeature;
import tools.jackson.databind.DeserializationFeature;
import tools.jackson.databind.json.JsonMapper;

/**
 * Optional development-only event-batch ingress. No route is mounted in
 * default or prod profiles. The existing Spring transaction remains the sole
 * writer/ACK authority; synthetic fixture policy is never enabled here.
 */
@RestController
@Profile("mtls & !prod")
@ConditionalOnWebApplication(type = ConditionalOnWebApplication.Type.SERVLET)
@ConditionalOnProperty(name = {
        "lanveriq.agent.ingress.assertions-enabled",
        "lanveriq.agent.event-batches.http-enabled"}, havingValue = "true")
final class AgentEventBatchRestController {
    private final AgentIngressAssertionPolicy ingress;
    private final DeviceEventIngestionService ingestion;
    private final JsonMapper wireMapper = JsonMapper.builder()
            .enable(StreamReadFeature.STRICT_DUPLICATE_DETECTION)
            .enable(DeserializationFeature.FAIL_ON_UNKNOWN_PROPERTIES)
            .enable(DeserializationFeature.FAIL_ON_TRAILING_TOKENS)
            .build();

    AgentEventBatchRestController(AgentIngressAssertionPolicy ingress,
                                  DeviceEventIngestionService ingestion) {
        this.ingress = Objects.requireNonNull(ingress);
        this.ingestion = Objects.requireNonNull(ingestion);
    }

    @PostMapping(path = "/api/v1/devices/{deviceId}/event-batches",
            consumes = MediaType.APPLICATION_JSON_VALUE,
            produces = MediaType.APPLICATION_JSON_VALUE)
    ResponseEntity<DeviceBatchAcknowledgement> accept(
            HttpServletRequest request, @PathVariable UUID deviceId) {
        // Reject forged ingress BEFORE reading an attacker-controlled body.
        var peer = ingress.resolve(request, deviceId, "event-batches");
        var body = readBoundedBatch(request);
        // The injected transactional proxy returns only after DB commit.
        return ResponseEntity.ok().cacheControl(CacheControl.noStore())
                .body(ingestion.ingest(peer, deviceId, body));
    }

    private DeviceEventBatch readBoundedBatch(HttpServletRequest request) {
        int max = DeviceEventBatchPolicy.MAX_BYTES;
        if (request.getContentLengthLong() > max) {
            throw new DeviceBatchRejection(DeviceBatchRejection.Reason.REQUEST_TOO_LARGE);
        }
        String encoding = request.getHeader("Content-Encoding");
        if (encoding != null && !"identity".equalsIgnoreCase(encoding)) {
            throw invalid();
        }
        try {
            // Content-Length is only a hint. Bound actual reads, including
            // unknown-length/chunked requests; never deserialize a prefix.
            byte[] bytes = request.getInputStream().readNBytes(max + 1);
            if (bytes.length > max) {
                throw new DeviceBatchRejection(DeviceBatchRejection.Reason.REQUEST_TOO_LARGE);
            }
            String json = StandardCharsets.UTF_8.newDecoder()
                    .decode(ByteBuffer.wrap(bytes)).toString();
            var body = wireMapper.readValue(json, DeviceEventBatch.class);
            if (body == null) {
                throw invalid();
            }
            return body;
        } catch (IOException | JacksonException error) {
            // Do not include untrusted payload, parser messages or device
            // metadata in the response or application log.
            throw invalid();
        }
    }

    private static DeviceBatchRejection invalid() {
        return new DeviceBatchRejection(DeviceBatchRejection.Reason.INVALID_SCHEMA);
    }

    @ExceptionHandler(SecurityException.class)
    ResponseEntity<Void> untrustedIngress(SecurityException ignored) {
        return ResponseEntity.status(HttpStatus.FORBIDDEN)
                .cacheControl(CacheControl.noStore()).build();
    }

    @ExceptionHandler(DeviceBatchRejection.class)
    ResponseEntity<Void> rejectedBatch(DeviceBatchRejection error) {
        var status = switch (error.reason()) {
            case INVALID_SCHEMA -> HttpStatus.BAD_REQUEST;
            case REQUEST_TOO_LARGE -> HttpStatus.PAYLOAD_TOO_LARGE;
            case SEQUENCE_CONFLICT -> HttpStatus.CONFLICT;
            case REVOKED_DEVICE -> HttpStatus.FORBIDDEN;
        };
        return ResponseEntity.status(status).cacheControl(CacheControl.noStore()).build();
    }
}
