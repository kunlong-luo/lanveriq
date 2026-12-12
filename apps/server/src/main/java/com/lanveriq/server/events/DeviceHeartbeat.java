package com.lanveriq.server.events;

import com.fasterxml.jackson.annotation.JsonInclude;
import com.fasterxml.jackson.annotation.JsonProperty;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import tools.jackson.databind.JsonNode;

/**
 * D0 V0.1 Agent heartbeat wire shape. Never authenticate using deviceId or
 * sentAt from this DTO; only a separately verified mTLS peer may supply identity.
 * The heartbeat HTTP route is default-OFF and requires two independent flags.
 * request_id is an Agent-generated single-attempt correlation ID, never an identity credential.
 */
public record DeviceHeartbeat(
        @JsonProperty("schema_version") int schemaVersion,
        @JsonProperty("device_id") UUID deviceId,
        @JsonProperty("sent_at") String sentAt,
        @JsonProperty("agent_version") String agentVersion,
        @JsonProperty("policy_version") long policyVersion,
        @JsonProperty("status") String status,
        @JsonProperty("capabilities") Map<String, String> capabilities,
        @JsonProperty("queue_count") long queueCount,
        @JsonProperty("queue_bytes") long queueBytes,
        @JsonProperty("oldest_pending_at") String oldestPendingAt,
        @JsonProperty("last_successful_upload_at") String lastSuccessfulUploadAt,
        @JsonProperty("dropped_count") long droppedCount,
        @JsonProperty("integrity_degraded") boolean integrityDegraded,
        @JsonProperty("collection_errors") List<String> collectionErrors,
        @JsonProperty("request_id") UUID requestId,
        @JsonProperty("host_metrics")
        @JsonInclude(JsonInclude.Include.NON_NULL) JsonNode hostMetrics) {

    // Keep the existing V1 callers and absent-field wire contract compatible.
    public DeviceHeartbeat(int schemaVersion, UUID deviceId, String sentAt,
                           String agentVersion, long policyVersion, String status,
                           Map<String, String> capabilities, long queueCount,
                           long queueBytes, String oldestPendingAt,
                           String lastSuccessfulUploadAt, long droppedCount,
                           boolean integrityDegraded, List<String> collectionErrors,
                           UUID requestId) {
        this(schemaVersion, deviceId, sentAt, agentVersion, policyVersion, status,
                capabilities, queueCount, queueBytes, oldestPendingAt,
                lastSuccessfulUploadAt, droppedCount, integrityDegraded,
                collectionErrors, requestId, null);
    }
}
