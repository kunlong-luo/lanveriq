package com.lanveriq.server.security;

import java.nio.charset.StandardCharsets;
import java.time.Instant;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import tools.jackson.core.StreamReadFeature;
import tools.jackson.databind.DeserializationFeature;
import tools.jackson.databind.json.JsonMapper;

/** Bounded v1 read-only subscription protocol. No credentials or commands. */
final class MonitoringSocketProtocol {
    static final int MAX_FRAME_BYTES = 4096;
    static final int MAX_DEVICES = 10;
    private static final UUID ZERO = new UUID(0, 0);
    private static final JsonMapper JSON = JsonMapper.builder()
            .enable(StreamReadFeature.STRICT_DUPLICATE_DETECTION)
            .enable(DeserializationFeature.FAIL_ON_TRAILING_TOKENS).build();
    private static final Set<String> FIELDS = Set.of(
            "protocol_version", "type", "request_id", "device_ids");

    record Request(String type, String requestId, Set<UUID> deviceIds) {}

    static Request parse(String raw) {
        if (raw == null || raw.length() > MAX_FRAME_BYTES ||
                raw.getBytes(StandardCharsets.UTF_8).length > MAX_FRAME_BYTES) {
            throw new IllegalArgumentException("Invalid subscription frame");
        }
        try {
            Map<?, ?> frame = JSON.readValue(raw, Map.class);
            if (frame == null || !frame.keySet().equals(FIELDS)
                    || !Integer.valueOf(1).equals(frame.get("protocol_version"))
                    || !(frame.get("type") instanceof String type)
                    || !Set.of("subscribe", "unsubscribe").contains(type)
                    || !(frame.get("request_id") instanceof String requestId)
                    || !requestId.matches("[A-Za-z0-9_-]{1,64}")
                    || !(frame.get("device_ids") instanceof List<?> ids)
                    || ids.size() > MAX_DEVICES) {
                throw new IllegalArgumentException("Invalid subscription frame");
            }
            Set<UUID> devices = new LinkedHashSet<>();
            for (Object value : ids) {
                if (!(value instanceof String id)) throw new IllegalArgumentException();
                UUID parsed = UUID.fromString(id);
                if (!parsed.toString().equals(id) || ZERO.equals(parsed) || !devices.add(parsed)) {
                    throw new IllegalArgumentException();
                }
            }
            return new Request(type, requestId, Set.copyOf(devices));
        } catch (RuntimeException invalid) {
            throw new IllegalArgumentException("Invalid subscription frame");
        }
    }

    static String response(String type, Map<String, ?> payload) {
        return JSON.writeValueAsString(Map.of("protocol_version", 1, "type", type,
                "notification_id", UUID.randomUUID().toString(),
                "server_time", Instant.now().toString(), "payload", payload));
    }

    private MonitoringSocketProtocol() {}
}
