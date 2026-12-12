package com.lanveriq.server.devices;

import com.lanveriq.server.security.AdminAction;
import com.lanveriq.server.events.DeviceHeartbeatService;
import jakarta.persistence.EntityManager;
import jakarta.persistence.Query;
import java.time.Instant;
import java.util.ArrayList;
import java.util.List;
import java.util.Objects;
import java.util.Optional;
import java.util.UUID;
import org.springframework.stereotype.Repository;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.core.env.Environment;
import tools.jackson.databind.json.JsonMapper;

/**
 * Single-statement scope-filtered projections. EXISTS avoids duplicates for
 * administrators with multiple roles in the same device group. List queries
 * never read network or volume tables. Detail uses a separate category check;
 * ordinary list/detail never select raw IP/MAC, credentials or source events.
 * The separate explicit network read requires its own audit before returning.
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
                   END,
                   CASE
                       WHEN h.device_id IS NULL THEN 'unknown'
                       WHEN h.integrity_degraded OR h.dropped_count>0
                           OR h.collection_errors_json<>CAST('[]' AS jsonb) THEN 'reported_risk'
                       ELSE 'none_reported'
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

    // Materialize the exact visible revision and current authorization once.
    // The data-modifying CTE and final SELECT share one PostgreSQL snapshot.
    // No grant => no audit row and no restricted result. If a trigger
    // suppresses the audit insert, the RETURNING join also returns no data.
    // Failed JSON mapping/transaction commits must not release a response.
    private static final String AUDITED_NETWORK_QUERY = """
            WITH allowed AS MATERIALIZED (
                SELECT d.id, d.group_id, i.inventory_revision, i.observed_at,
                       i.received_at, i.capabilities_json
                FROM devices d
                JOIN device_inventory_current i ON i.device_id=d.id
                WHERE d.id=:device_id AND EXISTS (
                    SELECT 1 FROM users u
                    JOIN user_role_scopes s ON s.user_id=u.id
                    JOIN roles r ON r.id=s.role_id
                    JOIN user_data_grants g ON g.user_id=u.id AND g.device_group_id=d.group_id
                    WHERE u.id=:admin_id AND u.disabled_at IS NULL
                      AND s.device_group_id=d.group_id AND r.code IN (:network_roles)
                      AND g.classification='internal_operational' AND g.revoked_at IS NULL
                )
            ), audited AS (
                INSERT INTO admin_access_log(principal_id,resource_id,device_group_id,action,outcome)
                SELECT :admin_id,id,group_id,'device.inventory.network.read','allowed'
                FROM allowed
                RETURNING principal_id,resource_id,device_group_id,action,outcome
            )
            SELECT CAST(jsonb_build_object(
                'device_id', a.id,
                'revision', CAST(a.inventory_revision AS text),
                'source', 'agent_reported',
                'observed_at', to_char(a.observed_at AT TIME ZONE 'UTC',
                    'YYYY-MM-DD"T"HH24:MI:SS.US"Z"'),
                'received_at', to_char(a.received_at AT TIME ZONE 'UTC',
                    'YYYY-MM-DD"T"HH24:MI:SS.US"Z"'),
                'network_state', a.capabilities_json ->> 'network_interfaces',
                'interfaces', COALESCE((
                    SELECT jsonb_agg(jsonb_build_object(
                        'key', n.interface_key, 'name', n.interface_name,
                        'mac_address', n.mac_address,
                        'addresses', COALESCE((
                            SELECT jsonb_agg(jsonb_build_object(
                                'ip', host(ip), 'prefix_length', prefix_length,
                                'family', family, 'scope', scope
                            ) ORDER BY ip,prefix_length)
                            FROM (SELECT ip,prefix_length,family,scope
                                FROM device_inventory_addresses
                                WHERE device_id=a.id AND interface_key=n.interface_key
                                ORDER BY ip,prefix_length LIMIT 17) AS addresses
                        ), CAST('[]' AS jsonb))
                    ) ORDER BY n.interface_key)
                    FROM (SELECT interface_key,interface_name,mac_address
                        FROM device_inventory_interfaces WHERE device_id=a.id
                        ORDER BY interface_key LIMIT 33) AS n
                ), CAST('[]' AS jsonb))
            ) AS text)
            FROM allowed a JOIN audited r
              ON r.resource_id=a.id AND r.device_group_id=a.group_id
            WHERE r.principal_id=:admin_id AND r.action='device.inventory.network.read'
              AND r.outcome='allowed'
            """;

    // Only appended to detail SQL when the shared V36 opt-in is active.
    // Reuse the existing operational category/role gate; never read metrics
    // for a revoked/pending device, a list row, or an unauthorized category.
    private static final String METRIC_COLUMNS = """
            , CASE WHEN d.enrollment_state='active' AND d.revoked_at IS NULL
                AND EXISTS (
                    SELECT 1 FROM users AS au
                    JOIN user_role_scopes AS ars ON ars.user_id=au.id
                    JOIN roles AS ar ON ar.id=ars.role_id
                    JOIN user_data_grants AS ag ON ag.user_id=au.id
                      AND ag.device_group_id=d.group_id
                    WHERE au.id=:admin_id AND au.disabled_at IS NULL
                      AND ars.device_group_id=d.group_id
                      AND ar.code IN (:network_roles)
                      AND ag.classification='internal_operational' AND ag.revoked_at IS NULL
                )
              THEN (SELECT CAST(jsonb_build_object(
                'source','agent_reported',
                'sampled_at', to_char(m.sampled_at AT TIME ZONE 'UTC',
                    'YYYY-MM-DD"T"HH24:MI:SS.US"Z"'),
                'received_at', to_char(m.received_at AT TIME ZONE 'UTC',
                    'YYYY-MM-DD"T"HH24:MI:SS.US"Z"'),
                'freshness', CASE WHEN m.sampled_at BETWEEN
                    statement_timestamp()-INTERVAL '120 seconds' AND statement_timestamp()+INTERVAL '5 seconds'
                    AND m.received_at BETWEEN statement_timestamp()-INTERVAL '120 seconds'
                    AND statement_timestamp() THEN 'fresh' ELSE 'stale' END,
                'cpu_usage_percent', m.cpu_usage_percent,
                'memory_used_bytes', CAST(m.memory_used_bytes AS text),
                'uptime_seconds', CAST(m.uptime_seconds AS text),
                'system_volume_free_bytes', CAST(m.system_volume_free_bytes AS text)
              ) AS text) FROM device_host_metrics_latest m WHERE m.device_id=d.id)
              ELSE NULL END
            """;

    private final EntityManager manager;
    private final boolean metricsEnabled;

    JpaDeviceDirectoryRepository(EntityManager manager) {
        this(manager, false);
    }

    @Autowired
    JpaDeviceDirectoryRepository(EntityManager manager, Environment environment) {
        this(manager, DeviceHeartbeatService.hostMetricsEnabled(environment));
    }

    private JpaDeviceDirectoryRepository(EntityManager manager, boolean metricsEnabled) {
        this.manager = Objects.requireNonNull(manager);
        this.metricsEnabled = metricsEnabled;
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
                + (metricsEnabled ? METRIC_COLUMNS : "")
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

    @Override
    public Optional<DeviceDirectoryEntry.NetworkDetail> findNetwork(
            UUID authenticatedAdminId, UUID deviceId) {
        Objects.requireNonNull(authenticatedAdminId);
        Objects.requireNonNull(deviceId);
        var rows = manager.createNativeQuery(AUDITED_NETWORK_QUERY)
                .setParameter("admin_id", authenticatedAdminId)
                .setParameter("device_id", deviceId)
                .setParameter("network_roles", AdminAction.VIEW_NETWORK.allowedRoleCodes())
                .getResultList();
        if (rows.isEmpty()) {
            return Optional.empty();
        }
        if (rows.size() != 1) {
            throw new IllegalStateException("Non-unique audited network projection");
        }
        return Optional.of(ASSET_JSON.readValue((String) rows.getFirst(),
                DeviceDirectoryEntry.NetworkDetail.class));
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

    private DeviceDirectoryEntry mapDetail(Object[] row) {
        if (row.length != (metricsEnabled ? 20 : 19)) {
            throw new IllegalStateException("Unexpected asset projection shape");
        }
        var asset = row[18] == null ? null
                : ASSET_JSON.readValue((String) row[18], DeviceDirectoryEntry.AssetDetail.class);
        var metrics = !metricsEnabled || row[19] == null ? null
                : ASSET_JSON.readValue((String) row[19], DeviceDirectoryEntry.HostMetricDetail.class);
        return map(row, asset, metrics);
    }

    private static DeviceDirectoryEntry map(Object[] row) {
        if (row.length != 18) {
            throw new IllegalStateException("Unexpected device projection shape");
        }
        return map(row, null, null);
    }

    private static DeviceDirectoryEntry map(Object[] row, DeviceDirectoryEntry.AssetDetail asset,
                                            DeviceDirectoryEntry.HostMetricDetail metrics) {
        return new DeviceDirectoryEntry(
                (UUID) row[0], (UUID) row[1], (String) row[2], (String) row[3],
                (String) row[4], asInstant(row[5]), asInstant(row[6]),
                (String) row[7], asLong(row[8]), asLong(row[9]),
                (String) row[10], (String) row[11], (String) row[12], (String) row[13],
                asLong(row[14]), asInstant(row[15]), (String) row[16], asset, (String) row[17], metrics);
    }
}
