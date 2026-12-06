package com.lanveriq.server.devices;

import com.lanveriq.server.security.AdminAction;
import jakarta.persistence.EntityManager;
import jakarta.persistence.Query;
import java.time.Instant;
import java.util.ArrayList;
import java.util.List;
import java.util.Objects;
import java.util.Optional;
import java.util.UUID;
import org.springframework.stereotype.Repository;
import tools.jackson.databind.json.JsonMapper;

/**
 * Single-statement scope-filtered projections. EXISTS avoids duplicates for
 * administrators with multiple roles in the same device group. List queries
 * never read network or volume tables. Detail uses a separate category check;
 * raw IP/MAC, credentials and source events are never selected.
 *
 * This is not a REST endpoint. Session/CSRF/Host/TLS gates remain separate.
 */
@Repository
class JpaDeviceDirectoryRepository implements DeviceDirectoryRepository {
    private static final JsonMapper ASSET_JSON = JsonMapper.builder().build();
    private static final String HEALTH_COLUMNS = """
            SELECT d.id, d.group_id, g.name,
                   COALESCE(NULLIF(d.device_label,''), 'Unlabeled device'),
                   d.enrollment_state,
                   CAST(EXTRACT(EPOCH FROM d.last_seen_at) AS BIGINT),
                   CAST(EXTRACT(EPOCH FROM h.received_at) AS BIGINT),
                   h.agent_version, h.queue_count, h.queue_bytes,
                   i.os_family, i.os_name, i.os_version, i.cpu_model, i.memory_total_bytes,
                   CAST(EXTRACT(EPOCH FROM i.received_at) AS BIGINT),
                   CASE
                       WHEN d.revoked_at IS NOT NULL OR d.enrollment_state='revoked' THEN 'revoked'
                       WHEN d.enrollment_state<>'active' THEN 'unknown'
                       WHEN h.received_at>statement_timestamp() THEN 'unknown'
                       WHEN h.received_at>=statement_timestamp()-INTERVAL '90 seconds' THEN 'online'
                       WHEN h.received_at>=statement_timestamp()-INTERVAL '300 seconds' THEN 'stale'
                       ELSE 'offline'
                   END
            """;
    private static final String SCOPED_FROM = """
            FROM devices AS d
            JOIN device_groups AS g ON g.id=d.group_id
            LEFT JOIN device_heartbeat_latest AS h ON h.device_id=d.id
            LEFT JOIN device_inventory_current AS i ON i.device_id=d.id
            WHERE EXISTS (
                SELECT 1 FROM users AS u
                JOIN user_role_scopes AS s ON s.user_id=u.id
                JOIN roles AS r ON r.id=s.role_id
                WHERE u.id=:admin_id AND u.disabled_at IS NULL
                  AND s.device_group_id=d.group_id
                  AND r.code IN (:health_roles)
            )
            """;

    private static final String SCOPED_HEALTH_QUERY = HEALTH_COLUMNS + SCOPED_FROM;

    // One MVCC statement: current revision, children and live grants cannot
    // straddle a replacement or scope revocation. Bound result cardinality;
    // a corrupt excess row is rejected by the typed operational constructor.
    private static final String ASSET_COLUMNS = """
            , CASE WHEN i.device_id IS NULL THEN NULL ELSE CAST(jsonb_build_object(
                'source', 'agent_reported',
                'revision', CAST(i.inventory_revision AS text),
                'observed_at', to_char(i.observed_at AT TIME ZONE 'UTC',
                    'YYYY-MM-DD"T"HH24:MI:SS.US"Z"'),
                'received_at', to_char(i.received_at AT TIME ZONE 'UTC',
                    'YYYY-MM-DD"T"HH24:MI:SS.US"Z"'),
                'manufacturer', i.manufacturer, 'model', i.model,
                'cpu_arch', i.cpu_arch, 'physical_cores', i.cpu_physical_cores,
                'logical_cores', i.cpu_logical_cores,
                'os_family', i.os_family, 'os_build', i.os_build,
                'kernel_release', i.os_kernel_release, 'os_arch', i.os_arch,
                'hardware_state', i.capabilities_json ->> 'hardware_inventory',
                'manufacturer_state', i.capabilities_json ->> 'manufacturer_model',
                'desktop_state', i.capabilities_json ->> 'desktop_session',
                'operational', CASE WHEN EXISTS (
                    SELECT 1 FROM users AS au
                    JOIN user_role_scopes AS ars ON ars.user_id=au.id
                    JOIN roles AS ar ON ar.id=ars.role_id
                    JOIN user_data_grants AS ag ON ag.user_id=au.id
                      AND ag.device_group_id=d.group_id
                    WHERE au.id=:admin_id AND au.disabled_at IS NULL
                      AND ars.device_group_id=d.group_id
                      AND ar.code IN (:network_roles)
                      AND ag.classification='internal_operational' AND ag.revoked_at IS NULL
                ) THEN jsonb_build_object(
                    'volume_state', i.capabilities_json ->> 'mounted_volumes',
                    'network_state', i.capabilities_json ->> 'network_interfaces',
                    'volumes', COALESCE((
                        SELECT jsonb_agg(jsonb_build_object(
                            'key', v.volume_key, 'mount_point', v.mount_point,
                            'filesystem', v.filesystem, 'total_bytes', CAST(v.total_bytes AS text),
                            'free_bytes', CAST(v.free_bytes AS text), 'is_system', v.is_system
                        ) ORDER BY v.volume_key)
                        FROM (SELECT volume_key,mount_point,filesystem,total_bytes,free_bytes,is_system
                            FROM device_inventory_volumes WHERE device_id=d.id
                            ORDER BY volume_key LIMIT 65) AS v
                    ), CAST('[]' AS jsonb)),
                    'interfaces', COALESCE((
                        SELECT jsonb_agg(jsonb_build_object(
                            'key', n.interface_key, 'name', n.interface_name, 'kind', n.kind,
                            'link_state', n.link_state, 'is_virtual', n.is_virtual,
                            'address_count', (SELECT count(*) FROM device_inventory_addresses AS a
                                WHERE a.device_id=d.id AND a.interface_key=n.interface_key)
                        ) ORDER BY n.interface_key)
                        FROM (SELECT interface_key,interface_name,kind,link_state,is_virtual
                            FROM device_inventory_interfaces WHERE device_id=d.id
                            ORDER BY interface_key LIMIT 33) AS n
                    ), CAST('[]' AS jsonb))
                ) ELSE NULL END
            ) AS text) END
            """;

    private final EntityManager manager;

    JpaDeviceDirectoryRepository(EntityManager manager) {
        this.manager = Objects.requireNonNull(manager);
    }

    @Override
    public List<DeviceDirectoryEntry> list(UUID authenticatedAdminId,
                                           UUID afterDeviceId, int maxRows,
                                           DeviceDirectoryListQuery filters) {
        Objects.requireNonNull(authenticatedAdminId);
        Objects.requireNonNull(filters, "Validated directory filters required");
        if (maxRows < 1 || maxRows > DeviceDirectoryService.MAX_PAGE_SIZE + 1) {
            throw new IllegalArgumentException("Invalid bounded page");
        }
        // Filter predicates are always ANDed after DB scope checks. Never
        // replace EXISTS or apply user-controlled sorting in raw SQL.
        String sql = SCOPED_HEALTH_QUERY
                + (filters.groupId() == null ? "" : " AND d.group_id=:filter_group_id\n")
                + (filters.labelPrefix() == null ? "" :
                    " AND LOWER(COALESCE(NULLIF(d.device_label,''), 'Unlabeled device'))"
                    + " LIKE LOWER(:label_pattern) ESCAPE '!'\n")
                + (afterDeviceId == null ? "" : " AND d.id>:cursor\n")
                + "ORDER BY d.id ASC";
        Query query = manager.createNativeQuery(sql);
        scope(query, authenticatedAdminId);
        if (filters.groupId() != null) {
            query.setParameter("filter_group_id", filters.groupId());
        }
        if (filters.labelPrefix() != null) {
            query.setParameter("label_pattern", filters.labelPattern());
        }
        if (afterDeviceId != null) {
            query.setParameter("cursor", afterDeviceId);
        }
        query.setMaxResults(maxRows);
        var result = new ArrayList<DeviceDirectoryEntry>();
        for (Object row : query.getResultList()) {
            result.add(map((Object[]) row));
        }
        return List.copyOf(result);
    }

    @Override
    public Optional<DeviceDirectoryEntry> find(UUID authenticatedAdminId,
                                               UUID deviceId) {
        Objects.requireNonNull(authenticatedAdminId);
        Objects.requireNonNull(deviceId);
        Query query = manager.createNativeQuery(HEALTH_COLUMNS + ASSET_COLUMNS
                + SCOPED_FROM + " AND d.id=:device_id");
        scope(query, authenticatedAdminId);
        query.setParameter("network_roles", AdminAction.VIEW_NETWORK.allowedRoleCodes());
        query.setParameter("device_id", deviceId);
        var rows = query.getResultList();
        if (rows.isEmpty()) {
            // Wrong-group and unknown device are intentionally indistinguishable.
            return Optional.empty();
        }
        if (rows.size() != 1) {
            throw new IllegalStateException("Non-unique canonical device");
        }
        return Optional.of(mapDetail((Object[]) rows.getFirst()));
    }

    private static void scope(Query query, UUID actor) {
        query.setParameter("admin_id", actor);
        query.setParameter("health_roles", AdminAction.VIEW_HEALTH.allowedRoleCodes());
    }

    private static Instant asInstant(Object value) {
        return value == null ? null : Instant.ofEpochSecond(((Number) value).longValue());
    }

    private static Long asLong(Object value) {
        return value == null ? null : ((Number) value).longValue();
    }

    private static DeviceDirectoryEntry mapDetail(Object[] row) {
        if (row.length != 18) {
            throw new IllegalStateException("Unexpected asset projection shape");
        }
        var asset = row[17] == null ? null
                : ASSET_JSON.readValue((String) row[17], DeviceDirectoryEntry.AssetDetail.class);
        return map(row, asset);
    }

    private static DeviceDirectoryEntry map(Object[] row) {
        if (row.length != 17) {
            throw new IllegalStateException("Unexpected device projection shape");
        }
        return map(row, null);
    }

    private static DeviceDirectoryEntry map(Object[] row, DeviceDirectoryEntry.AssetDetail asset) {
        return new DeviceDirectoryEntry(
                (UUID) row[0], (UUID) row[1], (String) row[2], (String) row[3],
                (String) row[4], asInstant(row[5]), asInstant(row[6]),
                (String) row[7], asLong(row[8]), asLong(row[9]),
                (String) row[10], (String) row[11], (String) row[12], (String) row[13],
                asLong(row[14]), asInstant(row[15]), (String) row[16], asset);
    }
}
