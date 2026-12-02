package com.lanveriq.server.enrollment;

import com.lanveriq.server.security.AdminPrincipal;
import io.swagger.v3.oas.annotations.media.Schema;
import jakarta.persistence.EntityManager;
import java.util.List;
import java.util.UUID;
import org.springframework.security.access.AccessDeniedException;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/** Bounded, live owner-group projection for enrollment selection, including empty groups.
 * No bearer tokens, CSR bodies, credentials or device inventory are returned.
 */
@Service
public class EnrollmentSelectionService {
    private static final int LIMIT = 100;
    private final EntityManager manager;

    EnrollmentSelectionService(EntityManager manager) {
        this.manager = manager;
    }

    @Schema(name = "EnrollmentGroup")
    public record Group(
            @Schema(requiredMode = Schema.RequiredMode.REQUIRED) UUID id,
            @Schema(requiredMode = Schema.RequiredMode.REQUIRED) String name) {}
    @Schema(name = "EnrollmentPending")
    public record Pending(
            @Schema(requiredMode = Schema.RequiredMode.REQUIRED) UUID deviceId,
            @Schema(requiredMode = Schema.RequiredMode.REQUIRED) UUID groupId,
            @Schema(requiredMode = Schema.RequiredMode.REQUIRED) String groupName) {}
    @Schema(name = "EnrollmentSelection")
    public record Selection(
            @Schema(requiredMode = Schema.RequiredMode.REQUIRED) List<Group> groups,
            @Schema(requiredMode = Schema.RequiredMode.REQUIRED) List<Pending> pending,
            @Schema(requiredMode = Schema.RequiredMode.REQUIRED) boolean groupsTruncated,
            @Schema(requiredMode = Schema.RequiredMode.REQUIRED) boolean pendingTruncated) {}

    @Transactional(readOnly = true)
    public Selection current() {
        return page(null, null);
    }

    /** Live keyset pagination; cursors are positions, never authorization.
     * Pending rows belong to the current bounded group page. No snapshot
     * across requests: every query rechecks scope and pending expiry.
     */
    @Transactional(readOnly = true)
    public Selection page(UUID groupsAfter, UUID pendingAfter) {
        var auth = SecurityContextHolder.getContext().getAuthentication();
        if (auth == null || !auth.isAuthenticated()
                || !(auth.getPrincipal() instanceof AdminPrincipal admin) || !admin.isEnabled()) {
            throw new AccessDeniedException("Authenticated administrator required");
        }
        // The same role predicate as token issuance and certificate review.
        // Each SELECT independently checks the current database authorization.
        var groups = manager.createNativeQuery("""
                SELECT g.id, g.name FROM device_groups g
                WHERE (CAST(:after AS uuid) IS NULL OR g.id > CAST(:after AS uuid))
                  AND EXISTS (
                    SELECT 1 FROM user_role_scopes s JOIN roles r ON r.id=s.role_id
                    JOIN users u ON u.id=s.user_id
                    WHERE s.device_group_id=g.id AND u.id=:actor
                      AND u.disabled_at IS NULL AND r.code='owner_security_admin'
                )
                ORDER BY g.id
                """).setParameter("actor", admin.userId())
                .setParameter("after", groupsAfter).setMaxResults(LIMIT + 1).getResultList();
        List<Group> groupItems = ((List<?>) groups).stream().limit(LIMIT).map(value -> {
            Object[] row = (Object[]) value;
            return new Group((UUID) row[0], (String) row[1]);
        }).toList();
        if (groupItems.isEmpty()) return new Selection(List.of(), List.of(), false, false);
        var allowed = groupItems.stream().map(Group::id).toList();
        var pending = manager.createNativeQuery("""
                SELECT d.id, g.id, g.name FROM devices d
                JOIN device_groups g ON g.id=d.group_id
                JOIN device_enrollment_csrs csr ON csr.device_id=d.id
                WHERE d.enrollment_state='pending_certificate'
                  AND d.group_id IN (:pageGroups)
                  AND (CAST(:after AS uuid) IS NULL OR d.id > CAST(:after AS uuid))
                  AND d.revoked_at IS NULL
                  AND csr.pending_expires_at > clock_timestamp()
                  AND NOT EXISTS (SELECT 1 FROM device_credentials c WHERE c.device_id=d.id)
                  AND EXISTS (
                    SELECT 1 FROM user_role_scopes s JOIN roles r ON r.id=s.role_id
                    JOIN users u ON u.id=s.user_id
                    WHERE s.device_group_id=g.id AND u.id=:actor
                      AND u.disabled_at IS NULL AND r.code='owner_security_admin'
                  )
                ORDER BY d.id
                """).setParameter("actor", admin.userId()).setParameter("pageGroups", allowed)
                .setParameter("after", pendingAfter).setMaxResults(LIMIT + 1).getResultList();
        // Restrict before LIMIT, not after. Use group names from the same
        // group projection so a concurrent rename cannot create invalid wire data.
        var groupNames = groupItems.stream().collect(java.util.stream.Collectors.toMap(Group::id, Group::name));
        List<Pending> pendingItems = ((List<?>) pending).stream().limit(LIMIT).map(value -> {
            Object[] row = (Object[]) value;
            UUID group = (UUID) row[1];
            return new Pending((UUID) row[0], group, groupNames.get(group));
        }).toList();
        return new Selection(groupItems, pendingItems, groups.size() > LIMIT, pending.size() > LIMIT);
    }
}
