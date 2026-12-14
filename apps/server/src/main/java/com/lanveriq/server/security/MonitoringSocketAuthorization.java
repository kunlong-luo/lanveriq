package com.lanveriq.server.security;

import jakarta.persistence.EntityManager;
import java.util.Objects;
import java.util.Set;
import java.util.UUID;
import org.springframework.stereotype.Repository;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.transaction.annotation.Transactional;

/** Reuses VIEW_HEALTH roles and current DB scope; never caches a grant.
 * One bounded SQL statement verifies identity version and the whole requested
 * device set. No inventory, credential or employee content is projected.
 */
@Repository
class MonitoringSocketAuthorization {
    private static final String ACTIVE_SCOPE = """
            SELECT EXISTS (
                SELECT 1 FROM users u
                JOIN user_role_scopes s ON s.user_id=u.id
                JOIN roles r ON r.id=s.role_id
                WHERE u.id=:actor AND u.disabled_at IS NULL
                  AND u.session_version=:version
                  AND s.device_group_id IS NOT NULL
                  AND r.code IN (:roles)
            )
            """;
    private static final String ALL_DEVICES = """
             AND (SELECT count(*) FROM devices d
                  WHERE d.id IN (:ids) %s AND EXISTS (
                      SELECT 1 FROM users u
                      JOIN user_role_scopes s ON s.user_id=u.id
                      JOIN roles r ON r.id=s.role_id
                      WHERE u.id=:actor AND u.disabled_at IS NULL
                        AND u.session_version=:version
                        AND s.device_group_id=d.group_id
                        AND r.code IN (:roles)
                  )) = :requested
            """;
    private final EntityManager manager;
    // V38 is opt-in only. Legacy schemas and ordinary device-revoke hints
    // keep their existing semantics while the transfer capability is OFF.
    @Value("${lanveriq.admin-management.device-transfer-enabled:false}")
    private boolean transferEnabled;

    MonitoringSocketAuthorization(EntityManager manager) {
        this.manager = Objects.requireNonNull(manager);
    }

    @Transactional(readOnly = true, timeout = 3)
    public boolean allowed(AdminPrincipal admin, Set<UUID> ids) {
        if (admin == null || !admin.isEnabled() || ids == null
                || ids.size() > MonitoringSocketProtocol.MAX_DEVICES
                || ids.stream().anyMatch(id -> id == null || id.equals(new UUID(0, 0)))) {
            return false;
        }
        String transferFence = transferEnabled ? """
                AND NOT EXISTS (SELECT 1 FROM admin_device_transfer t
                    WHERE t.source_device_id=d.id AND t.state='source_revoked')
                """ : "";
        var query = manager.createNativeQuery(ACTIVE_SCOPE + (ids.isEmpty() ? "" : ALL_DEVICES.formatted(transferFence)))
                .setParameter("actor", admin.userId())
                .setParameter("version", admin.sessionVersion())
                .setParameter("roles", AdminAction.VIEW_HEALTH.allowedRoleCodes())
                .setHint("jakarta.persistence.query.timeout", 2000);
        if (!ids.isEmpty()) {
            query.setParameter("ids", ids).setParameter("requested", (long) ids.size());
        }
        return Boolean.TRUE.equals(query.getSingleResult());
    }
}
