package com.lanveriq.server.security;

import jakarta.persistence.EntityManager;
import jakarta.persistence.Query;
import io.swagger.v3.oas.annotations.media.Schema;
import jakarta.persistence.PersistenceException;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.sql.SQLException;
import java.util.HexFormat;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import org.springframework.security.access.AccessDeniedException;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/** Ordinary group-owner management. Never grants ownership, data-category access or a new group. */
@Service
public class AdminManagementService {
    private static final UUID NIL = new UUID(0, 0);
    private static final Set<String> MANAGED_ROLES = Set.of("it_operator", "security_auditor");
    private static final String OWNER_SCOPE = """
            SELECT s.device_group_id
            FROM users u JOIN user_role_scopes s ON s.user_id=u.id
            JOIN roles r ON r.id=s.role_id
            WHERE u.id=:actor AND u.disabled_at IS NULL AND u.session_version=:epoch
              AND r.code IN (:owner_roles)
            """;
    private final EntityManager manager;
    private final AdminScopeService scope;

    AdminManagementService(EntityManager manager, AdminScopeService scope) {
        this.manager = manager;
        this.scope = scope;
    }

    @Schema(name = "AdminManagedGroup")
    public record Group(@Schema(requiredMode = Schema.RequiredMode.REQUIRED) UUID id, @Schema(requiredMode = Schema.RequiredMode.REQUIRED) String name) {}
    @Schema(name = "AdminManagedMember")
    public record Member(@Schema(requiredMode = Schema.RequiredMode.REQUIRED) UUID id, @Schema(requiredMode = Schema.RequiredMode.REQUIRED) String login,
                         @Schema(requiredMode = Schema.RequiredMode.REQUIRED) boolean enabled, @Schema(requiredMode = Schema.RequiredMode.REQUIRED) List<String> roles) {}
    @Schema(name = "AdminManagementAudit")
    public record Audit(@Schema(requiredMode = Schema.RequiredMode.REQUIRED) UUID id, @Schema(requiredMode = Schema.RequiredMode.REQUIRED) UUID actorId,
                        @Schema(nullable = true, requiredMode = Schema.RequiredMode.NOT_REQUIRED) UUID resourceId,
                        @Schema(requiredMode = Schema.RequiredMode.REQUIRED) String action, @Schema(requiredMode = Schema.RequiredMode.REQUIRED) String outcome,
                        @Schema(requiredMode = Schema.RequiredMode.REQUIRED) String recordedAt) {}
    public record Page<T>(List<T> items, UUID nextCursor) {}

    @Transactional(readOnly = true)
    public Page<Group> groups(UUID after, int limit) {
        bounds(after, limit);
        var actor = principal();
        var q = bind(manager.createNativeQuery("""
                SELECT g.id,g.name FROM device_groups g
                WHERE g.id IN (
                """ + OWNER_SCOPE + """
                ) AND (CAST(:after AS uuid) IS NULL OR g.id>:after)
                ORDER BY g.id LIMIT :fetch
                """), actor);
        var rows = q.setParameter("after", after).setParameter("fetch", limit + 1).getResultList();
        List<Group> result = new ArrayList<>();
        for (Object row : rows) {
            Object[] v = (Object[]) row;
            result.add(new Group((UUID) v[0], (String) v[1]));
        }
        UUID next = result.size() > limit ? result.get(limit - 1).id() : null;
        return new Page<>(List.copyOf(result.subList(0, Math.min(result.size(), limit))), next);
    }

    @Transactional(readOnly = true)
    public Page<Member> members(UUID group, UUID after, int limit) {
        validId(group);
        bounds(after, limit);
        // Scope and data use the same statement snapshot. The lateral sentinel
        // distinguishes an authorized empty page from unknown/out-of-scope.
        var q = bind(manager.createNativeQuery("""
                WITH allowed AS (
                """ + OWNER_SCOPE + """
                    AND s.device_group_id=:group
                )
                SELECT m.id,m.login,m.enabled,m.role_codes
                FROM allowed a LEFT JOIN LATERAL (
                    SELECT u.id,u.normalized_login AS login,u.disabled_at IS NULL AS enabled,
                           string_agg(r.code,',' ORDER BY r.code) AS role_codes
                    FROM user_role_scopes s JOIN users u ON u.id=s.user_id
                    JOIN roles r ON r.id=s.role_id
                    WHERE s.device_group_id=a.device_group_id
                      AND (CAST(:after AS uuid) IS NULL OR u.id>:after)
                    GROUP BY u.id,u.normalized_login,u.disabled_at
                    ORDER BY u.id LIMIT :fetch
                ) m ON true ORDER BY m.id
                """), principal());
        var rows = q.setParameter("group", group).setParameter("after", after)
                .setParameter("fetch", limit + 1).getResultList();
        if (rows.isEmpty()) throw denied();
        List<Member> result = new ArrayList<>();
        for (Object row : rows) {
            Object[] v = (Object[]) row;
            if (v[0] != null) result.add(new Member((UUID) v[0], (String) v[1],
                    Boolean.TRUE.equals(v[2]), List.of(((String) v[3]).split(","))));
        }
        UUID next = result.size() > limit ? result.get(limit - 1).id() : null;
        return new Page<>(List.copyOf(result.subList(0, Math.min(result.size(), limit))), next);
    }

    @Transactional
    public void changeRole(UUID group, UUID target, String role, boolean grant) {
        validId(group);
        validId(target);
        if (role == null || !MANAGED_ROLES.contains(role)) throw denied();
        var actor = principal();
        if (actor.userId().equals(target)) throw denied();
        // A cheap preliminary scope check does not authorize the mutation.
        scope.require(actor.userId(), group, AdminAction.MANAGE_GROUP);
        // Do not take user locks on arbitrary external UUIDs. This precheck
        // is not authority: exact target membership is rechecked below.
        if (!Boolean.TRUE.equals(manager.createNativeQuery("""
                SELECT EXISTS (SELECT 1 FROM user_role_scopes
                    WHERE user_id=:target AND device_group_id=:group)
                """).setParameter("target", target).setParameter("group", group)
                .getSingleResult())) throw denied();
        // Same stable user ordering as session rotation; group follows users
        // as in PF-01. FK key-share conflicts with these parent locks.
        List<?> locked = manager.createNativeQuery("""
                SELECT id,disabled_at IS NULL FROM users WHERE id IN (:actor,:target)
                ORDER BY id FOR UPDATE
                """).setParameter("actor", actor.userId()).setParameter("target", target)
                .getResultList();
        if (locked.size() != 2) throw denied();
        // The target row remains write-locked until transaction end. Its
        // enabled state comes from the same lock-acquiring statement, including
        // any committed disabling update that completed while we waited.
        boolean targetEnabled = locked.stream().map(row -> (Object[]) row)
                .anyMatch(row -> target.equals(row[0]) && Boolean.TRUE.equals(row[1]));
        lockGroup(group, true);
        requireLockedOwner(actor, group);
        requireOrdinaryGroup(group);
        var roles = manager.createNativeQuery("""
                SELECT r.code FROM user_role_scopes s JOIN roles r ON r.id=s.role_id
                WHERE s.user_id=:target AND s.device_group_id=:group
                ORDER BY r.code FOR UPDATE OF s
                """).setParameter("target", target).setParameter("group", group).getResultList();
        // No onboarding, ownership modification or cross-group user discovery.
        if (roles.isEmpty() || roles.contains("owner_security_admin")) throw denied();
        if (grant && !targetEnabled) throw denied();
        if (roles.contains(role) == grant) return;
        // Last membership removal is a distinct provisioning operation; do
        // not strand a user or silently authorize a later cross-group add.
        if (!grant && roles.size() == 1) throw denied();
        String sql = grant ? """
                INSERT INTO user_role_scopes(user_id,role_id,device_group_id)
                SELECT :target,r.id,:group FROM roles r WHERE r.code=:role
                """ : """
                DELETE FROM user_role_scopes s USING roles r
                WHERE s.user_id=:target AND s.device_group_id=:group
                  AND s.role_id=r.id AND r.code=:role
                """;
        int changed = manager.createNativeQuery(sql).setParameter("target", target)
                .setParameter("group", group).setParameter("role", role).executeUpdate();
        if (changed != 1) throw denied();
        appendAudit(actor, group, target, "admin.role." + role + (grant ? ".grant" : ".revoke"));
    }

    /** Explicit group-local offboarding, separate from adjusting one role.
     * Does not delete accounts, rotate global sessions or change other groups.
     * Independently granted data access must first be revoked by its own authority.
     */
    @Transactional
    public void removeMember(UUID group, UUID target) {
        validId(group);
        validId(target);
        var actor = principal();
        if (actor.userId().equals(target)) throw denied();
        scope.require(actor.userId(), group, AdminAction.MANAGE_GROUP);
        if (!Boolean.TRUE.equals(manager.createNativeQuery("""
                SELECT EXISTS (SELECT 1 FROM user_role_scopes
                    WHERE user_id=:target AND device_group_id=:group)
                """).setParameter("target", target).setParameter("group", group)
                .getSingleResult())) throw denied();
        var locked = manager.createNativeQuery("""
                SELECT id FROM users WHERE id IN (:actor,:target)
                ORDER BY id FOR UPDATE
                """).setParameter("actor", actor.userId()).setParameter("target", target)
                .getResultList();
        if (locked.size() != 2) throw denied();
        lockGroup(group, true);
        requireLockedOwner(actor, group);
        requireOrdinaryGroup(group);
        var roles = manager.createNativeQuery("""
                SELECT r.code FROM user_role_scopes s JOIN roles r ON r.id=s.role_id
                WHERE s.user_id=:target AND s.device_group_id=:group
                ORDER BY r.code FOR UPDATE OF s
                """).setParameter("target", target).setParameter("group", group).getResultList();
        if (roles.isEmpty() || roles.stream().anyMatch(role -> !MANAGED_ROLES.contains(role)))
            throw denied();
        // Lock existing category grants; parent user/group locks fence new FK
        // references. Never silently revoke or revive independent data access.
        var grants = manager.createNativeQuery("""
                SELECT revoked_at IS NULL FROM user_data_grants
                WHERE user_id=:target AND device_group_id=:group FOR UPDATE
                """).setParameter("target", target).setParameter("group", group).getResultList();
        if (grants.contains(Boolean.TRUE)) throw denied();
        int removed = manager.createNativeQuery("""
                DELETE FROM user_role_scopes WHERE user_id=:target AND device_group_id=:group
                """).setParameter("target", target).setParameter("group", group).executeUpdate();
        if (removed != roles.size()) throw denied();
        appendAudit(actor, group, target, "admin.member.remove");
    }

    /** Rename existing ordinary group; its UUID, membership and devices never change. */
    @Transactional
    public void renameGroup(UUID group, String expectedNameDigest, String name) {
        validId(group);
        if (expectedNameDigest == null || !expectedNameDigest.matches("[0-9a-f]{64}"))
            throw new IllegalArgumentException("Invalid group revision");
        validateGroupName(name);
        var actor = principal();
        scope.require(actor.userId(), group, AdminAction.MANAGE_GROUP);
        if (manager.createNativeQuery("SELECT id FROM users WHERE id=:actor FOR UPDATE")
                .setParameter("actor", actor.userId()).getResultList().size() != 1) throw denied();
        var names = manager.createNativeQuery("SELECT name FROM device_groups WHERE id=:group FOR UPDATE")
                .setParameter("group", group).getResultList();
        if (names.size() != 1) throw denied();
        requireLockedOwner(actor, group);
        requireOrdinaryGroup(group);
        String current = (String) names.getFirst();
        // Preserve the reserved local acceptance group; it is not an ordinary
        // editable product asset. V35 audit guard also fences reserved scopes
        // with no tokens or devices yet.
        if ("local-test-devices".equals(current)) throw denied();
        if (!nameDigest(current).equals(expectedNameDigest)) throw denied();
        if (current.equals(name)) return;
        try {
            int changed = manager.createNativeQuery("""
                    UPDATE device_groups SET name=:name WHERE id=:group AND name=:current
                    """).setParameter("name", name).setParameter("group", group)
                    .setParameter("current", current).executeUpdate();
            if (changed != 1) throw denied();
            appendAudit(actor, group, group, "admin.group.rename");
        } catch (PersistenceException error) {
            // Global uniqueness is a schema invariant, not permission to
            // enumerate other groups. Do not surface SQL or conflicting name.
            if (sqlState(error, "23505") || sqlState(error, "42501")) throw denied();
            throw error;
        }
    }

    static String nameDigest(String name) {
        try {
            return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256")
                    .digest(name.getBytes(StandardCharsets.UTF_8)));
        } catch (NoSuchAlgorithmException error) {
            throw new IllegalStateException("Required digest unavailable", error);
        }
    }

    private static void validateGroupName(String name) {
        if (name == null || name.isBlank() || !name.equals(name.strip())
                || name.codePointCount(0, name.length()) > 120
                || "local-test-devices".equals(name)
                || name.codePoints().anyMatch(cp -> Character.isISOControl(cp)
                        || Character.getType(cp) == Character.FORMAT
                        || Character.getType(cp) == Character.SURROGATE))
            throw new IllegalArgumentException("Invalid group name");
    }

    private static boolean sqlState(Throwable error, String state) {
        for (Throwable cause = error; cause != null; cause = cause.getCause()) {
            if (cause instanceof SQLException sql && state.equals(sql.getSQLState())) return true;
        }
        return false;
    }

    void requireOrdinaryGroup(UUID group) {
        // Never mutate a group with independent development lineage. The
        // mandatory V35 audit trigger additionally protects reserved scopes
        // before the first token/device exists, without a new ACL grant.
        if (!Boolean.TRUE.equals(manager.createNativeQuery("""
                SELECT NOT EXISTS (SELECT 1 FROM enrollment_tokens
                  WHERE group_id=:group AND development_approval_id IS NOT NULL)
                AND NOT EXISTS (SELECT 1 FROM devices
                  WHERE group_id=:group AND development_pair_approval_id IS NOT NULL)
                """).setParameter("group", group).getSingleResult())) throw denied();
    }

    /** Explicit metadata-only audit read; no authentication secrets or event payload.
     * The audit commits before the page can escape even an enclosing caller transaction.
     */
    @Transactional(propagation = org.springframework.transaction.annotation.Propagation.REQUIRES_NEW)
    public Page<Audit> audit(UUID group, UUID before, int limit) {
        validId(group);
        bounds(before, limit);
        var actor = principal();
        scope.require(actor.userId(), group, AdminAction.MANAGE_GROUP);
        if (manager.createNativeQuery("SELECT id FROM users WHERE id=:actor FOR SHARE")
                .setParameter("actor", actor.userId()).getResultList().size() != 1) throw denied();
        lockGroup(group, false);
        requireLockedOwner(actor, group);
        var rows = manager.createNativeQuery("""
                SELECT id,principal_id,resource_id,action,outcome,
                    to_char(recorded_at AT TIME ZONE 'UTC','YYYY-MM-DD"T"HH24:MI:SS.US"Z"')
                FROM admin_access_log WHERE device_group_id=:group
                    AND (CAST(:before AS uuid) IS NULL OR id<:before)
                ORDER BY id DESC LIMIT :fetch
                """).setParameter("group", group).setParameter("before", before)
                .setParameter("fetch", limit + 1).getResultList();
        List<Audit> result = new ArrayList<>();
        for (Object row : rows) {
            Object[] v = (Object[]) row;
            result.add(new Audit((UUID) v[0], (UUID) v[1], (UUID) v[2], (String) v[3],
                    (String) v[4], (String) v[5]));
        }
        UUID next = result.size() > limit ? result.get(limit - 1).id() : null;
        // Descending cursor means newly recorded reads do not extend later pages.
        appendAudit(actor, group, group, "admin.audit.read");
        return new Page<>(List.copyOf(result.subList(0, Math.min(result.size(), limit))), next);
    }

    void lockUsers(Map<UUID,Long> expected) {
        List<?> rows = manager.createNativeQuery("""
                SELECT id,session_version,disabled_at IS NULL FROM users
                WHERE id IN (:ids) ORDER BY id FOR UPDATE
                """).setParameter("ids", List.copyOf(expected.keySet())).getResultList();
        if (rows.size() != expected.size()) throw denied();
        for (Object row : rows) {
            Object[] values = (Object[]) row;
            if (!Boolean.TRUE.equals(values[2])
                    || !Long.valueOf(((Number) values[1]).longValue()).equals(expected.get(values[0]))) {
                throw denied();
            }
        }
    }

    void lockOrdinaryGroups(List<UUID> groups) {
        var rows = manager.createNativeQuery("""
                SELECT id,name FROM device_groups WHERE id IN (:ids) ORDER BY id FOR UPDATE
                """).setParameter("ids", groups).getResultList();
        if (rows.size() != groups.size()) throw denied();
        for (Object row : rows) {
            Object[] values = (Object[]) row;
            if ("local-test-devices".equals(values[1])) throw denied();
            requireOrdinaryGroup((UUID) values[0]);
        }
    }

    void lockGroup(UUID group, boolean write) {
        String sql = write ? "SELECT id FROM device_groups WHERE id=:group FOR UPDATE"
                : "SELECT id FROM device_groups WHERE id=:group FOR KEY SHARE";
        if (manager.createNativeQuery(sql).setParameter("group", group).getResultList().size() != 1)
            throw denied();
    }

    private void requireLockedOwner(AdminPrincipal actor, UUID group) {
        requireLockedOwner(actor.userId(), actor.sessionVersion(), group);
    }

    void requireLockedOwner(UUID actor, long epoch, UUID group) {
        var rows = manager.createNativeQuery(OWNER_SCOPE + """
                AND s.device_group_id=:group FOR SHARE OF u,s
                """).setParameter("actor", actor).setParameter("epoch", epoch)
                .setParameter("owner_roles", AdminAction.MANAGE_GROUP.allowedRoleCodes())
                .setParameter("group", group).getResultList();
        if (rows.size() != 1) throw denied();
    }

    void appendAudit(AdminPrincipal actor, UUID group, UUID resource, String action) {
        appendAudit(actor.userId(), group, resource, action);
    }

    void appendAudit(UUID actor, UUID group, UUID resource, String action) {
        int count = manager.createNativeQuery("""
                INSERT INTO admin_access_log(principal_id,resource_id,device_group_id,action,outcome)
                VALUES (:actor,:resource,:group,:action,'allowed')
                """).setParameter("actor", actor).setParameter("resource", resource)
                .setParameter("group", group).setParameter("action", action).executeUpdate();
        if (count != 1) throw denied();
    }

    private static Query bind(Query q, AdminPrincipal actor) {
        return q.setParameter("actor", actor.userId()).setParameter("epoch", actor.sessionVersion())
                .setParameter("owner_roles", AdminAction.MANAGE_GROUP.allowedRoleCodes());
    }

    static AdminPrincipal principal() {
        var auth = SecurityContextHolder.getContext().getAuthentication();
        if (auth == null || !auth.isAuthenticated()
                || !(auth.getPrincipal() instanceof AdminPrincipal actor) || !actor.isEnabled())
            throw denied();
        return actor;
    }

    private static void bounds(UUID cursor, int limit) {
        if (NIL.equals(cursor) || limit < 1 || limit > 100)
            throw new IllegalArgumentException("Invalid management page");
    }

    static void validId(UUID id) {
        if (id == null || NIL.equals(id)) throw new IllegalArgumentException("Invalid identifier");
    }

    static AccessDeniedException denied() {
        return new AccessDeniedException("Management operation not authorized");
    }
}
