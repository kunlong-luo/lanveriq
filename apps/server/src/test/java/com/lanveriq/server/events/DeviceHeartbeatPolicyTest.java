package com.lanveriq.server.events;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.time.Clock;
import java.time.Instant;
import java.time.ZoneOffset;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import org.junit.jupiter.api.Test;
import tools.jackson.databind.json.JsonMapper;

class DeviceHeartbeatPolicyTest {

    private static final Clock CLOCK = Clock.fixed(
            Instant.parse("2026-10-31T00:00:00Z"), ZoneOffset.UTC);
    private final UUID deviceId = UUID.randomUUID();
    private final VerifiedDeviceCertificate identity =
            new VerifiedDeviceCertificate(deviceId, "a".repeat(64));
    private final DeviceHeartbeatPolicy policy =
            new DeviceHeartbeatPolicy(JsonMapper.builder().build(), CLOCK);

    private DeviceHeartbeat heartbeat() {
        return new DeviceHeartbeat(1, deviceId, "2026-10-30T23:59:00Z",
                "0.1.0", 1, "running",
                Map.of("hardware_inventory", "not_collected", "app_activity", "unsupported"),
                0, 0, null, null, 0, false, List.of(), UUID.randomUUID());
    }

    private DeviceHeartbeat withMetrics(String json) {
        var h = heartbeat();
        return new DeviceHeartbeat(h.schemaVersion(), h.deviceId(), h.sentAt(),
                h.agentVersion(), h.policyVersion(), h.status(), h.capabilities(),
                h.queueCount(), h.queueBytes(), h.oldestPendingAt(),
                h.lastSuccessfulUploadAt(), h.droppedCount(), h.integrityDegraded(),
                h.collectionErrors(), h.requestId(), JsonMapper.builder().build().readTree(json));
    }

    @Test
    void hostMetricFieldsRequireOptInAndPreserveUnknownVersusZero() {
        var valid = withMetrics("""
                {"sampled_at":"2026-10-30T23:58:50Z",
                 "cpu_usage_percent":17,"uptime_seconds":0,"memory_used_bytes":4096}
                """);
        assertThrows(DeviceHeartbeatRejection.class,
                () -> policy.validate(identity, deviceId, valid));
        var enabled = new DeviceHeartbeatPolicy(JsonMapper.builder().build(), CLOCK, true);
        var metrics = enabled.validate(identity, deviceId, valid).hostMetrics();
        assertEquals(17L, metrics.cpuUsagePercent().longValue());
        assertEquals(0L, metrics.uptimeSeconds().longValue());
        assertEquals(4096L, metrics.memoryUsedBytes().longValue());
        assertNull(metrics.systemVolumeFreeBytes());
        assertNull(enabled.validate(identity, deviceId, heartbeat()).hostMetrics());
    }

    @Test
    void invalidHostMetricsRejectCoercionPrivateFieldsAndStaleOrFutureSamples() {
        var enabled = new DeviceHeartbeatPolicy(JsonMapper.builder().build(), CLOCK, true);
        for (String fields : List.of(
                "\"cpu_usage_percent\":101", "\"cpu_usage_percent\":\"17\"",
                "\"cpu_usage_percent\":17.5", "\"memory_used_bytes\":-1",
                "\"memory_used_bytes\":9223372036854775808",
                "\"uptime_seconds\":null", "\"mount_path\":\"/private\"",
                "\"cpu_usage_percent\":17,\"user\":\"private\"")) {
            var bad = withMetrics("{\"sampled_at\":\"2026-10-30T23:58:50Z\"," + fields + "}");
            assertThrows(DeviceHeartbeatRejection.class,
                    () -> enabled.validate(identity, deviceId, bad));
        }
        for (String time : List.of("2026-10-30T23:57:00Z", "2026-10-30T23:59:01Z",
                "not-a-time")) {
            var bad = withMetrics("{\"sampled_at\":\"" + time + "\",\"uptime_seconds\":1}");
            assertThrows(DeviceHeartbeatRejection.class,
                    () -> enabled.validate(identity, deviceId, bad));
        }
    }

    @Test
    void missingOrNilRequestUuidIsRejectedBeforeDatabaseWrite() {
        var original = heartbeat();
        for (UUID id : java.util.Arrays.asList(null, new UUID(0L, 0L))) {
            var invalid = new DeviceHeartbeat(
                    original.schemaVersion(), original.deviceId(), original.sentAt(),
                    original.agentVersion(), original.policyVersion(), original.status(),
                    original.capabilities(), original.queueCount(), original.queueBytes(),
                    original.oldestPendingAt(), original.lastSuccessfulUploadAt(),
                    original.droppedCount(), original.integrityDegraded(),
                    original.collectionErrors(), id);
            assertEquals(DeviceHeartbeatRejection.Reason.INVALID_SCHEMA,
                    assertThrows(DeviceHeartbeatRejection.class, () ->
                            policy.validate(identity, deviceId, invalid)).reason());
        }
    }

    @Test
    void validHeartbeatPreservesUnknownCoverageAndMissingTimestamps() {
        var state = policy.validate(identity, deviceId, heartbeat());
        assertEquals("not_collected", state.capabilities().get("hardware_inventory"));
        assertEquals("unsupported", state.capabilities().get("app_activity"));
        assertNull(state.oldestPendingAt());
        assertNull(state.lastSuccessfulUploadAt());
        assertEquals(0, state.queueCount());
    }

    @Test
    void doesNotTrustUnboundDeviceOrUnrecognizedSchema() {
        assertEquals(DeviceHeartbeatRejection.Reason.INVALID_SCHEMA,
                assertThrows(DeviceHeartbeatRejection.class, () ->
                        policy.validate(identity, UUID.randomUUID(), heartbeat())).reason());
        var other = new DeviceHeartbeat(2, deviceId, "2026-10-30T23:59:00Z",
                "0.1.0", 1, "running", Map.of(), 0, 0, null, null, 0, false, List.of(), UUID.randomUUID());
        assertEquals(DeviceHeartbeatRejection.Reason.INVALID_SCHEMA,
                assertThrows(DeviceHeartbeatRejection.class, () ->
                        policy.validate(identity, deviceId, other)).reason());
    }

    @Test
    void rejectsArbitraryErrorTextRatherThanStoringSensitiveInformation() {
        var original = heartbeat();
        var unsafe = new DeviceHeartbeat(1, deviceId, original.sentAt(), "0.1.0", 1,
                "running", Map.of("hardware_inventory", "supported"),
                0, 0, null, null, 0, false,
                List.of("file /home/private_user/secret.txt could not be opened"), UUID.randomUUID());
        assertEquals(DeviceHeartbeatRejection.Reason.INVALID_SCHEMA,
                assertThrows(DeviceHeartbeatRejection.class, () ->
                        policy.validate(identity, deviceId, unsafe)).reason());
    }

    @Test
    void rejectsNegativeCountsFakeCapabilityAndFutureDeviceClock() {
        var negative = new DeviceHeartbeat(1, deviceId, "2026-10-30T23:59:00Z",
                "0.1.0", 1, "running", Map.of(), -1, 0, null, null, 0, false, List.of(), UUID.randomUUID());
        var invented = new DeviceHeartbeat(1, deviceId, "2026-10-30T23:59:00Z",
                "0.1.0", 1, "running", Map.of("app_activity", "fully_monitored"),
                0, 0, null, null, 0, false, List.of(), UUID.randomUUID());
        var future = new DeviceHeartbeat(1, deviceId, "2026-11-02T00:00:00Z",
                "0.1.0", 1, "running", Map.of(), 0, 0, null, null, 0, false, List.of(), UUID.randomUUID());
        for (var invalid : List.of(negative, invented, future)) {
            assertEquals(DeviceHeartbeatRejection.Reason.INVALID_SCHEMA,
                    assertThrows(DeviceHeartbeatRejection.class, () ->
                            policy.validate(identity, deviceId, invalid)).reason());
        }
    }

    @Test
    void missingStatusOrCapabilityValueFailClosed() {
        var missingStatus = new DeviceHeartbeat(1, deviceId, "2026-10-30T23:59:00Z",
                "0.1.0", 1, null, Map.of(), 0, 0, null, null, 0, false, List.of(), UUID.randomUUID());
        var missingCapability = new java.util.HashMap<String, String>();
        missingCapability.put("hardware_inventory", null);
        var invalidValue = new DeviceHeartbeat(1, deviceId, "2026-10-30T23:59:00Z",
                "0.1.0", 1, "running", missingCapability, 0, 0,
                null, null, 0, false, List.of(), UUID.randomUUID());
        for (var invalid : List.of(missingStatus, invalidValue)) {
            assertEquals(DeviceHeartbeatRejection.Reason.INVALID_SCHEMA,
                    assertThrows(DeviceHeartbeatRejection.class, () ->
                            policy.validate(identity, deviceId, invalid)).reason());
        }
    }

    @Test
    void rejectsWrongCertificateIdentityEvenWhenBodyAndPathAgree() {
        var differentIdentity = new VerifiedDeviceCertificate(
                UUID.randomUUID(), "b".repeat(64));
        assertEquals(DeviceHeartbeatRejection.Reason.INVALID_SCHEMA,
                assertThrows(DeviceHeartbeatRejection.class, () ->
                        policy.validate(differentIdentity, deviceId, heartbeat())).reason());
        assertEquals(DeviceHeartbeatRejection.Reason.INVALID_SCHEMA,
                assertThrows(DeviceHeartbeatRejection.class, () ->
                        policy.validate(null, deviceId, heartbeat())).reason());
    }

    @Test
    void rejectsMalformedOptionalTimestampsWithoutTreatingThemAsUnknown() {
        var original = heartbeat();
        for (String bad : List.of("2026-10-30T23:59:00+00:00",
                "2026-11-02T00:00:00Z", "not-a-time")) {
            var invalid = new DeviceHeartbeat(1, deviceId, original.sentAt(),
                    original.agentVersion(), original.policyVersion(), original.status(),
                    original.capabilities(), 0, 0, bad, null, 0, false,
                    List.of(), UUID.randomUUID());
            assertEquals(DeviceHeartbeatRejection.Reason.INVALID_SCHEMA,
                    assertThrows(DeviceHeartbeatRejection.class, () ->
                            policy.validate(identity, deviceId, invalid)).reason());
        }
    }

    @Test
    void rejectsOversizedCapabilitiesBeforeAnyDatabaseWrite() {
        var many = new java.util.HashMap<String, String>();
        for (int i = 0; i < 33; i++) {
            many.put("cap_" + i, "not_collected");
        }
        var invalid = new DeviceHeartbeat(1, deviceId, "2026-10-30T23:59:00Z",
                "0.1.0", 1, "running", many, 0, 0, null, null, 0, false, List.of(), UUID.randomUUID());
        assertEquals(DeviceHeartbeatRejection.Reason.INVALID_SCHEMA,
                assertThrows(DeviceHeartbeatRejection.class, () ->
                        policy.validate(identity, deviceId, invalid)).reason());
    }
}
