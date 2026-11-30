package com.lanveriq.server.devices;

import java.time.Instant;
import java.util.UUID;

/**
 * Health-only V0.1 device projection for a future scoped console API.
 * Deliberately contains no MAC, IP, NIC, asset tag, event or credential data.
 * Missing heartbeat/inventory is null, NEVER a fabricated zero or "online".
 */
public record DeviceDirectoryEntry(
        UUID deviceId, UUID groupId, String groupName, String label,
        String enrollmentState, Instant lastSeenAt,
        Instant heartbeatReceivedAt, String agentVersion,
        Long queueCount, Long queueBytes,
        String osFamily, String osName, String osVersion, String cpuModel,
        Long memoryTotalBytes, Instant inventoryReceivedAt, String connectivityStatus) {
    /** Older internal fixtures have no server-derived status evidence. */
    public DeviceDirectoryEntry(UUID deviceId, UUID groupId, String groupName, String label,
            String enrollmentState, Instant lastSeenAt, Instant heartbeatReceivedAt,
            String agentVersion, Long queueCount, Long queueBytes, String osFamily,
            String osName, String osVersion, String cpuModel, Long memoryTotalBytes,
            Instant inventoryReceivedAt) {
        this(deviceId, groupId, groupName, label, enrollmentState, lastSeenAt,
                heartbeatReceivedAt, agentVersion, queueCount, queueBytes, osFamily,
                osName, osVersion, cpuModel, memoryTotalBytes, inventoryReceivedAt, "unknown");
    }
}
