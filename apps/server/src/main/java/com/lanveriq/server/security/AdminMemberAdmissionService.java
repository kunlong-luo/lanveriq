package com.lanveriq.server.security;

import jakarta.persistence.EntityManager;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/**
 * EQ-04 A2: exact, one-use ordinary-group admission. Default OFF, no HTTP entry.
 * Requests never look up arbitrary accounts; only the subject can accept.
 * Existing AdminManagementService remains the authority for Owner scope/audit.
 */
@Service
@ConditionalOnProperty(prefix="lanveriq.admin-management",
        name="member-admission-enabled", havingValue="true")
public class AdminMemberAdmissionService {
    private static final Set<String> ROLES = Set.of("it_operator", "security_auditor");
    private final EntityManager manager;
    private final AdminManagementService management;
    private final AdminScopeService scope;

    AdminMemberAdmissionService(EntityManager manager, AdminManagementService management,
                                AdminScopeService scope) {
        this.manager = manager;
        this.management = management;
        this.scope = scope;
    }

    public record Binding(UUID id, UUID group, UUID requester, UUID target, String role) {
        public Binding {
            for (UUID value : new UUID[]{id, group, requester, target}) {
                AdminManagementService.validId(value);
            }
            if (requester.equals(target) || role == null || !ROLES.contains(role)) {
                throw AdminManagementService.denied();
            }
        }
    }
    private record Invitation(Binding binding, long requesterEpoch, UUID approver,
                              Long approverEpoch, String state) {}

    @Transactional(timeout=5)
    public Binding request(UUID group, UUID target, String role) {
        var actor = AdminManagementService.principal();
        var binding = new Binding(UUID.randomUUID(), group, actor.userId(), target, role);
        scope.require(actor.userId(), group, AdminAction.MANAGE_GROUP);
        lockUsers(Map.of(actor.userId(), actor.sessionVersion()));
        ordinaryGroup(group);
        management.requireLockedOwner(actor.userId(), actor.sessionVersion(), group);
        requireNotMember(binding);
        // No query against the target account. The exact target UUID is opaque.
        int inserted = manager.createNativeQuery("""
                INSERT INTO admin_member_admission(id,device_group_id,requested_by,requester_epoch,target_id,role_code)
                VALUES (:id,:group,:actor,:epoch,:target,:role)
                ON CONFLICT (device_group_id,target_id) WHERE state IN ('pending','approved') DO NOTHING
                """).setParameter("id", binding.id()).setParameter("group", group)
                .setParameter("actor", actor.userId()).setParameter("epoch", actor.sessionVersion())
                .setParameter("target", target).setParameter("role", role).executeUpdate();
        requireOne(inserted);
        management.appendAudit(actor, group, binding.id(), "admin.member.admission.request");
        return binding;
    }

    @Transactional(timeout=5)
    public void approve(Binding expected) {
        var actor = AdminManagementService.principal();
        if (expected == null || actor.userId().equals(expected.requester())
                || actor.userId().equals(expected.target())) throw AdminManagementService.denied();
        scope.require(actor.userId(), expected.group(), AdminAction.MANAGE_GROUP);
        var invitation = lockInvitation(expected);
        if (!"pending".equals(invitation.state())) throw AdminManagementService.denied();
        lockUsers(Map.of(actor.userId(), actor.sessionVersion(), expected.requester(), invitation.requesterEpoch()));
        ordinaryGroup(expected.group());
        management.requireLockedOwner(expected.requester(), invitation.requesterEpoch(), expected.group());
        management.requireLockedOwner(actor.userId(), actor.sessionVersion(), expected.group());
        requireNotMember(expected);
        requireOne(manager.createNativeQuery("""
                UPDATE admin_member_admission SET state='approved',approved_by=:actor,approver_epoch=:epoch
                WHERE id=:id AND state='pending' AND expires_at>clock_timestamp()
                """).setParameter("id", expected.id()).setParameter("actor", actor.userId())
                .setParameter("epoch", actor.sessionVersion()).executeUpdate());
        management.appendAudit(actor, expected.group(), expected.id(), "admin.member.admission.approve");
    }

    @Transactional(timeout=5)
    public void accept(Binding expected, UUID expectedApprover) {
        var actor = AdminManagementService.principal();
        if (expected == null || !actor.userId().equals(expected.target())
                || expectedApprover == null || expectedApprover.equals(expected.requester())
                || expectedApprover.equals(expected.target())) throw AdminManagementService.denied();
        var invitation = lockInvitation(expected);
        if (!"approved".equals(invitation.state()) || !expectedApprover.equals(invitation.approver())
                || invitation.approverEpoch() == null) throw AdminManagementService.denied();
        lockUsers(Map.of(actor.userId(), actor.sessionVersion(), expected.requester(), invitation.requesterEpoch(),
                expectedApprover, invitation.approverEpoch()));
        ordinaryGroup(expected.group());
        management.requireLockedOwner(expected.requester(), invitation.requesterEpoch(), expected.group());
        management.requireLockedOwner(expectedApprover, invitation.approverEpoch(), expected.group());
        requireNotMember(expected);
        var grants = manager.createNativeQuery("""
                SELECT revoked_at IS NULL FROM user_data_grants
                WHERE user_id=:target AND device_group_id=:group FOR UPDATE
                """).setParameter("target", expected.target()).setParameter("group", expected.group()).getResultList();
        if (grants.contains(Boolean.TRUE)) throw AdminManagementService.denied();
        requireOne(manager.createNativeQuery("""
                UPDATE admin_member_admission SET state='consumed'
                WHERE id=:id AND state='approved' AND expires_at>clock_timestamp()
                """).setParameter("id", expected.id()).executeUpdate());
        requireOne(manager.createNativeQuery("""
                INSERT INTO user_role_scopes(user_id,role_id,device_group_id)
                SELECT :target,id,:group FROM roles WHERE code=:role
                """).setParameter("target", actor.userId()).setParameter("group", expected.group())
                .setParameter("role", expected.role()).executeUpdate());
        management.appendAudit(actor, expected.group(), expected.id(), "admin.member.admission.accept");
    }

    @Transactional(timeout=5)
    public void revoke(Binding expected) {
        var actor = AdminManagementService.principal();
        if (expected == null) throw AdminManagementService.denied();
        var invitation = lockInvitation(expected);
        if (!actor.userId().equals(expected.requester()) && !actor.userId().equals(expected.target())
                && !actor.userId().equals(invitation.approver())) throw AdminManagementService.denied();
        lockUsers(Map.of(actor.userId(), actor.sessionVersion()));
        ordinaryGroup(expected.group());
        requireOne(manager.createNativeQuery("""
                UPDATE admin_member_admission SET state='revoked'
                WHERE id=:id AND state IN ('pending','approved')
                """).setParameter("id", expected.id()).executeUpdate());
        management.appendAudit(actor, expected.group(), expected.id(), "admin.member.admission.revoke");
    }

    // Existing operations never lock this ledger. Its one row serializes
    // approval/accept/revoke; then acquire users in stable order, then group.
    private Invitation lockInvitation(Binding expected) {
        List<?> rows = manager.createNativeQuery("""
                SELECT device_group_id,requested_by,target_id,role_code,requester_epoch,
                       approved_by,approver_epoch,state
                FROM admin_member_admission WHERE id=:id FOR UPDATE
                """).setParameter("id", expected.id()).getResultList();
        if (rows.size() != 1) throw AdminManagementService.denied();
        Object[] row = (Object[]) rows.getFirst();
        var actual = new Binding(expected.id(), (UUID) row[0], (UUID) row[1], (UUID) row[2], (String) row[3]);
        if (!expected.equals(actual)) throw AdminManagementService.denied();
        return new Invitation(actual, ((Number) row[4]).longValue(), (UUID) row[5],
                row[6] == null ? null : ((Number) row[6]).longValue(), (String) row[7]);
    }

    private void lockUsers(Map<UUID,Long> expected) {
        List<?> rows = manager.createNativeQuery("""
                SELECT id,session_version,disabled_at IS NULL FROM users
                WHERE id IN (:ids) ORDER BY id FOR UPDATE
                """).setParameter("ids", List.copyOf(expected.keySet())).getResultList();
        if (rows.size() != expected.size()) throw AdminManagementService.denied();
        for (Object row : rows) {
            Object[] values = (Object[]) row;
            if (!Boolean.TRUE.equals(values[2])
                    || !Long.valueOf(((Number) values[1]).longValue()).equals(expected.get(values[0]))) {
                throw AdminManagementService.denied();
            }
        }
    }

    private void ordinaryGroup(UUID group) {
        management.lockGroup(group, true);
        management.requireOrdinaryGroup(group);
        if (!Boolean.TRUE.equals(manager.createNativeQuery("""
                SELECT EXISTS (SELECT 1 FROM device_groups WHERE id=:group AND name<>'local-test-devices')
                """).setParameter("group", group).getSingleResult())) throw AdminManagementService.denied();
    }

    private void requireNotMember(Binding expected) {
        if (!Boolean.TRUE.equals(manager.createNativeQuery("""
                SELECT NOT EXISTS (SELECT 1 FROM user_role_scopes
                    WHERE user_id=:target AND device_group_id=:group)
                """).setParameter("target", expected.target()).setParameter("group", expected.group())
                .getSingleResult())) throw AdminManagementService.denied();
    }

    private static void requireOne(int count) {
        if (count != 1) throw AdminManagementService.denied();
    }
}
