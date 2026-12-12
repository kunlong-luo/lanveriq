package com.lanveriq.server.events;

import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.time.format.DateTimeParseException;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.Set;
import java.util.UUID;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

/**
 * Strict operational telemetry only. Source coverage is NOT inferred from
 * transport connectivity. Arbitrary error text/IP/hostnames are not accepted.
 */
final class DeviceHeartbeatPolicy {

    private static final int MAX_BYTES = 16 * 1024;
    private static final Set<String> STATUS = Set.of("running", "degraded", "stopping");
    private static final Set<String> CAPABILITY = Set.of(
            "supported", "not_collected", "collecting", "paused_by_policy",
            "permission_required", "permission_denied", "degraded",
            "unsupported", "unavailable");
    private final JsonMapper mapper;
    private final Clock clock;
    private final boolean hostMetricsEnabled;

    DeviceHeartbeatPolicy(JsonMapper mapper, Clock clock) {
        this(mapper, clock, false);
    }

    DeviceHeartbeatPolicy(JsonMapper mapper, Clock clock, boolean hostMetricsEnabled) {
        this.mapper = Objects.requireNonNull(mapper);
        this.clock = Objects.requireNonNull(clock);
        this.hostMetricsEnabled = hostMetricsEnabled;
    }

    ValidHeartbeat validate(VerifiedDeviceCertificate identity, UUID pathId, DeviceHeartbeat body) {
        if (identity == null || pathId == null || body == null
                || !pathId.equals(identity.deviceId())
                || !pathId.equals(body.deviceId()) || body.schemaVersion() != 1
                || body.status() == null || !STATUS.contains(body.status())
                || body.agentVersion() == null
                || !body.agentVersion().matches("[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
                || body.policyVersion() <= 0 || body.queueCount() < 0
                || body.queueBytes() < 0 || body.droppedCount() < 0
                || body.capabilities() == null || body.capabilities().size() > 32
                || body.collectionErrors() == null || body.collectionErrors().size() > 16
                || body.requestId() == null || body.requestId().equals(new UUID(0L, 0L))) {
            throw invalid();
        }
        for (var entry : body.capabilities().entrySet()) {
            if (entry.getKey() == null || !entry.getKey().matches("[a-z][a-z0-9_]{0,63}")
                    || entry.getValue() == null || !CAPABILITY.contains(entry.getValue())) {
                throw invalid();
            }
        }
        for (String code : body.collectionErrors()) {
            if (code == null || !code.matches("[a-z][a-z0-9_]{0,63}")) {
                throw invalid();
            }
        }
        if (mapper.writeValueAsBytes(body).length > MAX_BYTES) {
            throw new DeviceHeartbeatRejection(DeviceHeartbeatRejection.Reason.REQUEST_TOO_LARGE);
        }
        var agentSentAt = checkedUtc(body.sentAt(), false);
        var oldestPendingAt = checkedUtc(body.oldestPendingAt(), true);
        var lastUploadAt = checkedUtc(body.lastSuccessfulUploadAt(), true);
        return new ValidHeartbeat(agentSentAt, body.agentVersion(), body.status(),
                body.policyVersion(), Map.copyOf(body.capabilities()),
                body.queueCount(), body.queueBytes(), oldestPendingAt, lastUploadAt,
                body.droppedCount(), body.integrityDegraded(),
                List.copyOf(body.collectionErrors()), body.requestId(),
                validateHostMetrics(body.hostMetrics(), agentSentAt));
    }

    // Strict field shape: no paths, names, process/user data or coerced
    // numeric strings. Missing values are absent rather than fabricated zero.
    private HostMetrics validateHostMetrics(JsonNode node, Instant sentAt) {
        if (node == null) {
            return null;
        }
        if (!hostMetricsEnabled || !node.isObject() || node.size() < 2 || node.size() > 5
                || node.get("sampled_at") == null || !node.get("sampled_at").isTextual()) {
            throw invalid();
        }
        var sampledAt = checkedUtc(node.get("sampled_at").asText(), false);
        var now = clock.instant();
        if (sampledAt.isAfter(sentAt)
                || Duration.between(sampledAt, sentAt).compareTo(Duration.ofSeconds(120)) > 0
                || sampledAt.isBefore(now.minusSeconds(120))
                || sampledAt.isAfter(now.plusSeconds(5))) {
            throw invalid();
        }
        Long cpu = metricValue(node, "cpu_usage_percent", 100);
        Long memory = metricValue(node, "memory_used_bytes", Long.MAX_VALUE);
        Long uptime = metricValue(node, "uptime_seconds", Long.MAX_VALUE);
        Long volume = metricValue(node, "system_volume_free_bytes", Long.MAX_VALUE);
        long present = java.util.stream.Stream.of(cpu, memory, uptime, volume)
                .filter(Objects::nonNull).count();
        if (present == 0 || node.size() != present + 1) {
            throw invalid();
        }
        return new HostMetrics(sampledAt, cpu, memory, uptime, volume);
    }

    private static Long metricValue(JsonNode node, String key, long max) {
        JsonNode value = node.get(key);
        if (value == null) {
            return null;
        }
        if (!value.isIntegralNumber() || !value.canConvertToLong()
                || value.longValue() < 0 || value.longValue() > max) {
            throw invalid();
        }
        return value.longValue();
    }

    private Instant checkedUtc(String timestamp, boolean nullable) {
        if (timestamp == null && nullable) {
            return null;
        }
        if (timestamp == null || timestamp.length() < 20 || timestamp.length() > 40
                || !timestamp.endsWith("Z")) {
            throw invalid();
        }
        try {
            Instant value = Instant.parse(timestamp);
            if (value.isBefore(Instant.EPOCH)
                    || value.isAfter(clock.instant().plusSeconds(86_400))) {
                throw invalid();
            }
            return value;
        } catch (DateTimeParseException error) {
            throw invalid();
        }
    }

    private static DeviceHeartbeatRejection invalid() {
        return new DeviceHeartbeatRejection(DeviceHeartbeatRejection.Reason.INVALID_SCHEMA);
    }

    record HostMetrics(Instant sampledAt, Long cpuUsagePercent, Long memoryUsedBytes,
                       Long uptimeSeconds, Long systemVolumeFreeBytes) {
    }

    record ValidHeartbeat(Instant agentSentAt, String agentVersion, String agentStatus,
                          long policyVersion, Map<String, String> capabilities,
                          long queueCount, long queueBytes, Instant oldestPendingAt,
                          Instant lastSuccessfulUploadAt, long droppedCount,
                          boolean integrityDegraded, List<String> collectionErrors, UUID requestId,
                          HostMetrics hostMetrics) {
        ValidHeartbeat(Instant agentSentAt, String agentVersion, String agentStatus,
                       long policyVersion, Map<String, String> capabilities,
                       long queueCount, long queueBytes, Instant oldestPendingAt,
                       Instant lastSuccessfulUploadAt, long droppedCount,
                       boolean integrityDegraded, List<String> collectionErrors, UUID requestId) {
            this(agentSentAt, agentVersion, agentStatus, policyVersion, capabilities,
                    queueCount, queueBytes, oldestPendingAt, lastSuccessfulUploadAt,
                    droppedCount, integrityDegraded, collectionErrors, requestId, null);
        }
    }
}
