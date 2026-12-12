package com.lanveriq.server.events;

import jakarta.persistence.EntityManager;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.UUID;
import org.springframework.stereotype.Repository;
import tools.jackson.databind.json.JsonMapper;

/**
 * PostgreSQL 18 implementation. A row lock on the ACTIVE device serializes
 * all batches for that device (including duplicate retries). The credential
 * fingerprint is a value from an independently verified mTLS peer, never
 * request JSON/X-Forwarded-Client-Cert. All statements share one Spring TX.
 *
 * One INSERT .. ON CONFLICT DO NOTHING plus one set-based identity/digest
 * verification gives atomic identical duplicate ACK and full rollback on
 * conflict. PostgreSQL uniqueness protects both event_id and sequence.
 */
@Repository
class JpaEventIngestionRepository implements EventIngestionRepository {

    // Package-private so isolated PG18 diagnostics explain the exact product SQL.
    // Scalar lookup on the existing device/sequence unique key: missing rows
    // yield NULL, mismatches FALSE, and multiple rows fail rather than ACK.
    // Keep work tied to requested keys, not the entire device history.
    static final String VERIFY_BATCH_SQL = """
            SELECT COUNT(*)
            FROM jsonb_to_recordset(CAST(:events_json AS jsonb)) AS e (
                device_sequence bigint, event_id uuid, content_digest text
            )
            WHERE (
                SELECT stored.event_id = e.event_id
                   AND TRIM(stored.content_digest) = e.content_digest
                FROM endpoint_events AS stored
                WHERE stored.device_id = :device_id
                  AND stored.device_sequence = e.device_sequence
            ) IS TRUE
            """;

    private final EntityManager entityManager;
    private final JsonMapper mapper;

    JpaEventIngestionRepository(EntityManager entityManager, JsonMapper mapper) {
        this.entityManager = Objects.requireNonNull(entityManager);
        this.mapper = Objects.requireNonNull(mapper);
    }

    @Override
    public void appendOrVerify(VerifiedDeviceCertificate identity,
                               List<DeviceEventBatchPolicy.CanonicalEvent> events) {
        Objects.requireNonNull(identity);
        if (events == null || events.isEmpty() || events.size() > 100) {
            throw new DeviceBatchRejection(DeviceBatchRejection.Reason.INVALID_SCHEMA);
        }

        if (!JpaActiveDeviceCredentialGuard.lock(
                entityManager, identity, identity.deviceId())) {
            // Never distinguish whether a device ID or fingerprint exists.
            throw new DeviceBatchRejection(DeviceBatchRejection.Reason.REVOKED_DEVICE);
        }

        // Bulk PostgreSQL JSONB expansion, not a hand-written JDBC loop.
        // The typed prevalidated content is the only source of query values.
        var rows = new ArrayList<Map<String, Object>>(events.size());
        for (var event : events) {
            var row = new HashMap<String, Object>();
            row.put("event_id", event.eventId().toString());
            row.put("device_sequence", event.deviceSequence());
            row.put("schema_version", event.schemaVersion());
            row.put("source", event.source());
            row.put("event_type", event.eventType());
            row.put("occurred_at", event.occurredAt().toString());
            row.put("policy_version", event.policyVersion());
            row.put("payload_json", event.payload());
            row.put("content_digest", event.digest());
            rows.add(row);
        }
        String json = mapper.writeValueAsString(rows);
        entityManager.createNativeQuery("""
                INSERT INTO endpoint_events
                    (device_id, device_sequence, event_id, schema_version, source,
                     event_type, occurred_at, policy_version, payload_json,
                     content_digest)
                SELECT :device_id, e.device_sequence, e.event_id, e.schema_version,
                       e.source, e.event_type, e.occurred_at, e.policy_version,
                       e.payload_json, e.content_digest
                FROM jsonb_to_recordset(CAST(:events_json AS jsonb)) AS e (
                    device_sequence bigint, event_id uuid, schema_version integer,
                    source text, event_type text, occurred_at timestamptz,
                    policy_version bigint, payload_json jsonb, content_digest text
                )
                ON CONFLICT DO NOTHING
                """)
                .setParameter("device_id", identity.deviceId())
                .setParameter("events_json", json)
                .executeUpdate();

        // Both device-scoped unique keys are enforced by PostgreSQL. A
        // requested row matches only when sequence AND event ID resolve to
        // the same immutable row with exactly the same canonical digest.
        // The input policy guarantees unique sequences and IDs in the batch.
        // Keep this a separate statement after INSERT (fresh TX snapshot).
        // Any missing or conflicting row rolls back ALL inserts in this TX.
        long verified = ((Number) entityManager.createNativeQuery(VERIFY_BATCH_SQL)
                .setParameter("device_id", identity.deviceId())
                .setParameter("events_json", json)
                .getSingleResult()).longValue();
        if (verified != events.size()) {
            throw new DeviceBatchRejection(DeviceBatchRejection.Reason.SEQUENCE_CONFLICT);
        }
    }
}
