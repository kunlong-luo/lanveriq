package com.lanveriq.server.security;

import jakarta.persistence.EntityManager;
import java.util.List;
import java.util.Objects;
import java.util.UUID;
import org.springframework.security.access.AccessDeniedException;
import org.springframework.stereotype.Repository;

/**
 * PostgreSQL atomically requires an active owner assigned to the SAME group
 * as the target user, increments the target session_version and writes an
 * accountable audit entry inside the caller's Spring transaction. Because
 * session_version is account-wide, this group-scoped operation refuses
 * targets assigned to any other group; it grants no global authority.
 */
@Repository
class JpaAdminSessionRevocationRepository implements AdminSessionRevocationRepository {

    private final EntityManager entityManager;

    JpaAdminSessionRevocationRepository(EntityManager entityManager) {
        this.entityManager = Objects.requireNonNull(entityManager);
    }

    @Override
    public long rotateAllSessions(UUID authenticatedOwnerId, UUID targetUserId, UUID deviceGroupId, long issuerEpoch) {
        Objects.requireNonNull(authenticatedOwnerId);
        Objects.requireNonNull(targetUserId);
        Objects.requireNonNull(deviceGroupId);

        // Acquire user locks in stable UUID order to prevent cross-target
        // deadlocks. Recheck grants in a fresh READ COMMITTED statement
        // *after* any lock wait, retaining their row locks through commit.
        List<?> lockedUsers = entityManager.createNativeQuery("""
                SELECT u.id FROM users AS u
                WHERE u.id IN (:issuer_id,:target_id)
                  AND EXISTS (
                    SELECT 1 FROM users i JOIN user_role_scopes s ON s.user_id=i.id
                    JOIN roles r ON r.id=s.role_id
                    WHERE i.id=:issuer_id AND i.disabled_at IS NULL
                      AND i.session_version=:issuer_epoch AND s.device_group_id=:group_id
                      AND r.code='owner_security_admin')
                  AND EXISTS (SELECT 1 FROM user_role_scopes s
                    WHERE s.user_id=:target_id AND s.device_group_id=:group_id)
                ORDER BY u.id FOR UPDATE OF u
                """)
                .setParameter("issuer_id", authenticatedOwnerId)
                .setParameter("target_id", targetUserId)
                .setParameter("group_id", deviceGroupId)
                .setParameter("issuer_epoch", issuerEpoch)
                .getResultList();
        if (lockedUsers.size() != (authenticatedOwnerId.equals(targetUserId) ? 1 : 2)) {
            throw denied();
        }

        List<?> grants = entityManager.createNativeQuery("""
                SELECT issuer_scope.user_id
                FROM users AS issuer
                JOIN user_role_scopes AS issuer_scope ON issuer_scope.user_id=issuer.id
                JOIN roles AS r ON r.id=issuer_scope.role_id
                JOIN user_role_scopes AS target_scope ON target_scope.user_id=:target_id
                WHERE issuer.id=:issuer_id AND issuer.disabled_at IS NULL
                  AND issuer.session_version=:issuer_epoch
                  AND issuer_scope.device_group_id=:group_id
                  AND target_scope.device_group_id=:group_id
                  AND r.code='owner_security_admin'
                FOR SHARE OF issuer_scope, target_scope
                """)
                .setParameter("issuer_id", authenticatedOwnerId)
                .setParameter("target_id", targetUserId)
                .setParameter("group_id", deviceGroupId)
                .setParameter("issuer_epoch", issuerEpoch)
                .getResultList();
        if (grants.isEmpty()) {
            throw denied();
        }

        // A group-local grant must not invalidate sessions for another group.
        // The target user FOR UPDATE lock fences new FK-backed assignments;
        // the selected-group grants are held FOR SHARE until commit.
        // Check other memberships in the fresh mutation statement, not a
        // stale principal or a pre-lock count. Multiple roles in this group
        // remain valid. Multi-group targets require a separately authorized path.
        List<?> updated = entityManager.createNativeQuery("""
                UPDATE users AS target
                   SET session_version = target.session_version + 1
                 WHERE target.id = :target_id
                   AND target.session_version < 9223372036854775807
                   AND NOT EXISTS (SELECT 1 FROM enrollment_tokens
                       WHERE group_id=:group_id AND development_approval_id IS NOT NULL)
                   AND NOT EXISTS (SELECT 1 FROM devices
                       WHERE group_id=:group_id AND development_pair_approval_id IS NOT NULL)
                   AND EXISTS (
                       SELECT 1 FROM user_role_scopes AS assigned
                        WHERE assigned.user_id = target.id
                          AND assigned.device_group_id = :group_id
                   )
                   AND NOT EXISTS (
                       SELECT 1 FROM user_role_scopes AS other_scope
                        WHERE other_scope.user_id = target.id
                          AND other_scope.device_group_id <> :group_id
                   )
                   AND EXISTS (
                       SELECT 1 FROM users AS issuer
                       JOIN user_role_scopes AS s ON s.user_id = issuer.id
                       JOIN roles AS r ON r.id = s.role_id
                       WHERE issuer.id = :issuer_id
                         AND issuer.disabled_at IS NULL
                         AND issuer.session_version=:issuer_epoch
                         AND s.device_group_id = :group_id
                         AND r.code = 'owner_security_admin'
                   )
                RETURNING target.session_version
                """)
                .setParameter("target_id", targetUserId)
                .setParameter("issuer_id", authenticatedOwnerId)
                .setParameter("group_id", deviceGroupId)
                .setParameter("issuer_epoch", issuerEpoch)
                .getResultList();

        if (updated.size() != 1) {
            // Do not reveal if the target UUID or group membership exists.
            throw denied();
        }
        int audited = entityManager.createNativeQuery("""
                INSERT INTO admin_access_log
                    (principal_id, resource_id, device_group_id, action, outcome)
                VALUES (:issuer_id, :target_id, :group_id, 'admin.sessions.revoke', 'allowed')
                """)
                .setParameter("issuer_id", authenticatedOwnerId)
                .setParameter("target_id", targetUserId)
                .setParameter("group_id", deviceGroupId)
                .executeUpdate();
        if (audited != 1) {
            // A BEFORE INSERT trigger can silently suppress an audit row.
            // The service transaction must roll back session_version as well.
            throw new IllegalStateException("Session revocation audit was not persisted");
        }

        return ((Number) updated.getFirst()).longValue();
    }

    private static AccessDeniedException denied() {
        return new AccessDeniedException("Session revocation not authorized");
    }
}
