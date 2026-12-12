package com.lanveriq.server.devices;

import com.fasterxml.jackson.annotation.JsonProperty;
import io.swagger.v3.oas.annotations.media.Schema;
import java.time.Instant;
import java.util.List;
import java.util.UUID;

/**
 * Scoped V0.1 health projection with optional single-device asset detail.
 * Deliberately contains no raw MAC/IP, asset tag, event or credential data.
 * Missing heartbeat/inventory is null, NEVER a fabricated zero or "online".
 */
public record DeviceDirectoryEntry(
        UUID deviceId, UUID groupId, String groupName, String label,
        String enrollmentState, Instant lastSeenAt,
        Instant heartbeatReceivedAt, String agentVersion,
        Long queueCount, Long queueBytes,
        String osFamily, String osName, String osVersion, String cpuModel,
        Long memoryTotalBytes, Instant inventoryReceivedAt, String connectivityStatus,
        AssetDetail inventory, String dataGapStatus, HostMetricDetail hostMetrics) {
    public DeviceDirectoryEntry(UUID deviceId, UUID groupId, String groupName, String label,
            String enrollmentState, Instant lastSeenAt, Instant heartbeatReceivedAt,
            String agentVersion, Long queueCount, Long queueBytes, String osFamily,
            String osName, String osVersion, String cpuModel, Long memoryTotalBytes,
            Instant inventoryReceivedAt, String connectivityStatus, AssetDetail inventory,
            String dataGapStatus) {
        this(deviceId, groupId, groupName, label, enrollmentState, lastSeenAt,
                heartbeatReceivedAt, agentVersion, queueCount, queueBytes, osFamily,
                osName, osVersion, cpuModel, memoryTotalBytes, inventoryReceivedAt,
                connectivityStatus, inventory, dataGapStatus, null);
    }
    public DeviceDirectoryEntry(UUID deviceId, UUID groupId, String groupName, String label,
            String enrollmentState, Instant lastSeenAt, Instant heartbeatReceivedAt,
            String agentVersion, Long queueCount, Long queueBytes, String osFamily,
            String osName, String osVersion, String cpuModel, Long memoryTotalBytes,
            Instant inventoryReceivedAt, String connectivityStatus, AssetDetail inventory) {
        this(deviceId, groupId, groupName, label, enrollmentState, lastSeenAt,
                heartbeatReceivedAt, agentVersion, queueCount, queueBytes, osFamily,
                osName, osVersion, cpuModel, memoryTotalBytes, inventoryReceivedAt,
                connectivityStatus, inventory, "unknown");
    }
    public DeviceDirectoryEntry(UUID deviceId, UUID groupId, String groupName, String label,
            String enrollmentState, Instant lastSeenAt, Instant heartbeatReceivedAt,
            String agentVersion, Long queueCount, Long queueBytes, String osFamily,
            String osName, String osVersion, String cpuModel, Long memoryTotalBytes,
            Instant inventoryReceivedAt, String connectivityStatus) {
        this(deviceId, groupId, groupName, label, enrollmentState, lastSeenAt,
                heartbeatReceivedAt, agentVersion, queueCount, queueBytes, osFamily,
                osName, osVersion, cpuModel, memoryTotalBytes, inventoryReceivedAt,
                connectivityStatus, null);
    }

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

    /** Detail-only, authorization-gated latest sample, not live OS probing. */
    @Schema(name = "DeviceHostMetricDetail")
    public record HostMetricDetail(
            String source,
            @JsonProperty("sampled_at") String sampledAt,
            @JsonProperty("received_at") String receivedAt,
            @Schema(allowableValues = {"fresh", "stale"}) String freshness,
            @JsonProperty("cpu_usage_percent") Integer cpuUsagePercent,
            @JsonProperty("memory_used_bytes") String memoryUsedBytes,
            @JsonProperty("uptime_seconds") String uptimeSeconds,
            @JsonProperty("system_volume_free_bytes") String systemVolumeFreeBytes) {}

    /** Explicit wire whitelist; decimal strings preserve BIGINT precision in JS. */
    @Schema(name = "DeviceAssetDetail")
    public record AssetDetail(
            String source, String revision,
            @JsonProperty("observed_at") String observedAt,
            @JsonProperty("received_at") String receivedAt,
            String manufacturer, String model,
            @JsonProperty("cpu_arch") String cpuArch,
            @JsonProperty("physical_cores") Integer physicalCores,
            @JsonProperty("logical_cores") Integer logicalCores,
            @JsonProperty("os_family") String osFamily,
            @JsonProperty("os_build") String osBuild,
            @JsonProperty("kernel_release") String kernelRelease,
            @JsonProperty("os_arch") String osArch,
            @JsonProperty("hardware_state") String hardwareState,
            @JsonProperty("manufacturer_state") String manufacturerState,
            @JsonProperty("desktop_state") String desktopState,
            OperationalAssetDetail operational) {}

    @Schema(name = "DeviceOperationalAssetDetail")
    public record OperationalAssetDetail(
            @JsonProperty("volume_state") String volumeState,
            @JsonProperty("network_state") String networkState,
            List<VolumeDetail> volumes, List<InterfaceDetail> interfaces) {
        public OperationalAssetDetail {
            volumes = List.copyOf(volumes);
            interfaces = List.copyOf(interfaces);
            if (volumes.size() > 64 || interfaces.size() > 32) {
                throw new IllegalArgumentException("Invalid inventory projection bounds");
            }
        }
    }

    @Schema(name = "DeviceAssetVolume")
    public record VolumeDetail(String key,
            @JsonProperty("mount_point") String mountPoint,
            String filesystem, @JsonProperty("total_bytes") String totalBytes,
            @JsonProperty("free_bytes") String freeBytes,
            @JsonProperty("is_system") Boolean system) {}

    @Schema(name = "DeviceAssetInterface")
    public record InterfaceDetail(String key, String name, String kind,
            @JsonProperty("link_state") String linkState,
            @JsonProperty("is_virtual") Boolean virtual,
            @JsonProperty("address_count") Integer addressCount) {}

    /**
     * Separate restricted read model; never a field of DeviceDirectoryEntry.
     * No implicit serialization through the existing health controller.
     * Do not include sensitive values in generated record toString output.
     */
    @Schema(name = "RestrictedNetworkDetail")
    public record NetworkDetail(
            @JsonProperty("device_id") UUID deviceId,
            String revision, String source,
            @JsonProperty("observed_at") String observedAt,
            @JsonProperty("received_at") String receivedAt,
            @JsonProperty("network_state") String networkState,
            List<NetworkInterfaceDetail> interfaces) {
        public NetworkDetail {
            interfaces = List.copyOf(interfaces);
            if (interfaces.size() > 32) {
                throw new IllegalArgumentException("Invalid network projection bounds");
            }
        }

        @Override
        public String toString() {
            return "NetworkDetail[restricted]";
        }
    }

    @Schema(name = "RestrictedNetworkInterface")
    public record NetworkInterfaceDetail(
            String key, String name,
            @JsonProperty("mac_address") String macAddress,
            List<NetworkAddressDetail> addresses) {
        public NetworkInterfaceDetail {
            addresses = List.copyOf(addresses);
            if (addresses.size() > 16) {
                throw new IllegalArgumentException("Invalid address projection bounds");
            }
        }

        @Override
        public String toString() {
            return "NetworkInterfaceDetail[restricted]";
        }
    }

    @Schema(name = "RestrictedNetworkAddress")
    public record NetworkAddressDetail(String ip,
            @JsonProperty("prefix_length") int prefixLength,
            String family, String scope) {
        @Override
        public String toString() {
            return "NetworkAddressDetail[restricted]";
        }
    }
}
