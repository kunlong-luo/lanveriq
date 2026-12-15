package com.lanveriq.server.security;

import jakarta.persistence.EntityManager;
import io.swagger.v3.oas.annotations.media.Schema;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/**
 * EQ-04 A2: exact, one-use ordinary-group admission. Default OFF, independently gated HTTP entry.
 * Requests never look up arbitrary accounts; only the subject can accept.
 * Existing AdminManagementService remains the authority for Owner scope/audit.
 */
@Service
@ConditionalOnProperty(prefix="lanveriq.admin-management",
        name="member-admission-enabled", havingValue="true")
public class AdminMemberAdmissionService {
    private static final Set<String> ROLES = Set.of("it_operator", "security_auditor");
    private static final Set<String> AUDITED_COMMANDS =
            Set.of("self","request","inspect","approve","accept","revoke");
    private final EntityManager manager;
    private final AdminManagementService management;
    private final AdminScopeService scope;

    AdminMemberAdmissionService(EntityManager manager, AdminManagementService management,
                                AdminScopeService scope) {
        this.manager = manager;
        this.management = management;
        this.scope = scope;
    }

    @Schema(name="AdminMemberAdmissionBinding")
    public record Binding(@Schema(requiredMode=Schema.RequiredMode.REQUIRED) UUID id, @Schema(requiredMode=Schema.RequiredMode.REQUIRED) UUID group,
                          @Schema(requiredMode=Schema.RequiredMode.REQUIRED) UUID requester, @Schema(requiredMode=Schema.RequiredMode.REQUIRED) UUID target,
                          @Schema(requiredMode=Schema.RequiredMode.REQUIRED,allowableValues={"it_operator","security_auditor"}) String role) {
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

    /** Exact receipt handoff, no account or invitation enumeration. Only the
     * subject or a current Owner with the appropriate invitation relationship
     * may see it. A read audit commits before the projection leaves the proxy.
     */
    @Schema(name="AdminMemberAdmissionReceipt")
    public record ReceiptView(@Schema(requiredMode=Schema.RequiredMode.REQUIRED) Binding binding,
                              @Schema(nullable=true,requiredMode=Schema.RequiredMode.NOT_REQUIRED) UUID approver,
                              @Schema(requiredMode=Schema.RequiredMode.REQUIRED,allowableValues={"pending","approved","consumed","revoked","expired"}) String state) {}

    /**
     * Record an authenticated HTTP business denial after the command has
     * unwound its transaction. Never persist caller-supplied invitation,
     * group, target, body, headers, or reason. No group projection can
     * expose the record. A failed audit never converts a denial to success.
     */
    @Transactional(propagation=org.springframework.transaction.annotation.Propagation.REQUIRES_NEW, timeout=3)
    public void recordHttpDenial(String command) {
        if (!AUDITED_COMMANDS.contains(command)) throw AdminManagementService.denied();
        var actor=AdminManagementService.principal();
        management.lockUsers(Map.of(actor.userId(),actor.sessionVersion()));
        requireOne(manager.createNativeQuery("""
                INSERT INTO admin_access_log(principal_id,action,outcome)
                VALUES (:actor,:action,'denied')
                """).setParameter("actor",actor.userId())
                .setParameter("action","admin.member.admission.denied."+command).executeUpdate());
    }

    @Transactional(propagation=org.springframework.transaction.annotation.Propagation.REQUIRES_NEW, timeout=5)
    public ReceiptView inspect(UUID id) {
        AdminManagementService.validId(id);
        var actor=AdminManagementService.principal();
        var rows=manager.createNativeQuery("""
                SELECT a.device_group_id,a.requested_by,a.target_id,a.role_code,
                       a.approved_by,a.state,a.expires_at<=clock_timestamp()
                FROM admin_member_admission a
                WHERE a.id=:id AND ((a.target_id=:actor AND EXISTS (
                    SELECT 1 FROM users target WHERE target.id=:actor
                        AND target.created_at<=a.requested_at)) OR (
                    (a.requested_by=:actor OR a.approved_by=:actor OR a.state='pending')
                    AND EXISTS (SELECT 1 FROM user_role_scopes s JOIN roles r ON r.id=s.role_id
                        WHERE s.user_id=:actor AND s.device_group_id=a.device_group_id
                          AND r.code='owner_security_admin')))
                FOR UPDATE OF a
                """).setParameter("id",id).setParameter("actor",actor.userId()).getResultList();
        if (rows.size()!=1) throw AdminManagementService.denied();
        Object[] row=(Object[])rows.getFirst();
        var binding=new Binding(id,(UUID)row[0],(UUID)row[1],(UUID)row[2],(String)row[3]);
        management.lockUsers(Map.of(actor.userId(),actor.sessionVersion()));
        ordinaryGroup(binding.group());
        if (actor.userId().equals(binding.target()))
            requireExistingTarget(binding);
        else
            management.requireLockedOwner(actor.userId(),actor.sessionVersion(),binding.group());
        String state=(String)row[5];
        if (("pending".equals(state)||"approved".equals(state)) && Boolean.TRUE.equals(row[6]))
            state="expired";
        management.appendAudit(actor,binding.group(),id,"admin.member.admission.inspect");
        return new ReceiptView(binding,(UUID)row[4],state);
    }

    @Transactional(timeout=5)
    public Binding request(UUID group, UUID target, String role) {
        var actor = AdminManagementService.principal();
        var binding = new Binding(UUID.randomUUID(), group, actor.userId(), target, role);
        scope.require(actor.userId(), group, AdminAction.MANAGE_GROUP);
        management.lockUsers(Map.of(actor.userId(), actor.sessionVersion()));
        ordinaryGroup(group);
        management.requireLockedOwner(actor.userId(), actor.sessionVersion(), group);
        requireNotMember(binding);
        // The group lock serializes new requests. Reject an existing open
        // invite without waiting for its row/unique-index lock: consumers
        // lock invitation first and then users/group. Keep the constraint
        // as a final invariant, not as the normal duplicate-request path.
        if (Boolean.TRUE.equals(manager.createNativeQuery("""
                SELECT EXISTS (SELECT 1 FROM admin_member_admission
                    WHERE device_group_id=:group AND target_id=:target
                      AND state IN ('pending','approved'))
                """).setParameter("group", group).setParameter("target", target)
                .getSingleResult())) throw AdminManagementService.denied();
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
        var invitation = lockInvitation(expected, actor.userId());
        if (!"pending".equals(invitation.state())) throw AdminManagementService.denied();
        management.lockUsers(Map.of(actor.userId(), actor.sessionVersion(), expected.requester(), invitation.requesterEpoch()));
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
        var invitation = lockInvitation(expected, actor.userId());
        if (!"approved".equals(invitation.state()) || !expectedApprover.equals(invitation.approver())
                || invitation.approverEpoch() == null) throw AdminManagementService.denied();
        management.lockUsers(Map.of(actor.userId(), actor.sessionVersion(), expected.requester(), invitation.requesterEpoch(),
                expectedApprover, invitation.approverEpoch()));
        ordinaryGroup(expected.group());
        management.requireLockedOwner(expected.requester(), invitation.requesterEpoch(), expected.group());
        management.requireLockedOwner(expectedApprover, invitation.approverEpoch(), expected.group());
        // Preserve the no-account-lookup request/approval contract while
        // refusing a subject created after the immutable request timestamp.
        // Caller is now the target and its current account row is locked.
        requireExistingTarget(expected);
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
        var invitation = lockInvitation(expected, actor.userId());
        if (!actor.userId().equals(expected.requester()) && !actor.userId().equals(expected.target())
                && !actor.userId().equals(invitation.approver())) throw AdminManagementService.denied();
        management.lockUsers(Map.of(actor.userId(), actor.sessionVersion()));
        ordinaryGroup(expected.group());
        if (actor.userId().equals(expected.target())) requireExistingTarget(expected);
        requireOne(manager.createNativeQuery("""
                UPDATE admin_member_admission SET state='revoked'
                WHERE id=:id AND state IN ('pending','approved')
                """).setParameter("id", expected.id()).executeUpdate());
        management.appendAudit(actor, expected.group(), expected.id(), "admin.member.admission.revoke");
    }

    // Existing operations never lock this ledger. Its one row serializes
    // approval/accept/revoke; then acquire users in stable order, then group.
    private Invitation lockInvitation(Binding expected, UUID actor) {
        List<?> rows = manager.createNativeQuery("""
                SELECT device_group_id,requested_by,target_id,role_code,requester_epoch,
                       approved_by,approver_epoch,state
                FROM admin_member_admission WHERE id=:id AND device_group_id=:group
                    AND requested_by=:requester AND target_id=:target AND role_code=:role
                    AND (target_id<>:actor OR EXISTS (
                        SELECT 1 FROM users subject WHERE subject.id=:actor
                          AND subject.created_at<=admin_member_admission.requested_at))
                    AND (:actor IN (requested_by,target_id,approved_by) OR
                         (state='pending' AND EXISTS (
                             SELECT 1 FROM user_role_scopes s JOIN roles r ON r.id=s.role_id
                             WHERE s.user_id=:actor AND s.device_group_id=:group AND r.code='owner_security_admin')))
                FOR UPDATE
                """).setParameter("id", expected.id()).setParameter("group", expected.group())
                .setParameter("requester", expected.requester()).setParameter("target", expected.target())
                .setParameter("role", expected.role()).setParameter("actor", actor).getResultList();
        if (rows.size() != 1) throw AdminManagementService.denied();
        Object[] row = (Object[]) rows.getFirst();
        var actual = new Binding(expected.id(), (UUID) row[0], (UUID) row[1], (UUID) row[2], (String) row[3]);
        if (!expected.equals(actual)) throw AdminManagementService.denied();
        return new Invitation(actual, ((Number) row[4]).longValue(), (UUID) row[5],
                row[6] == null ? null : ((Number) row[6]).longValue(), (String) row[7]);
    }

    private void ordinaryGroup(UUID group) {
        management.lockOrdinaryGroups(List.of(group));
    }

    private void requireExistingTarget(Binding expected) {
        if (!Boolean.TRUE.equals(manager.createNativeQuery("""
                SELECT EXISTS (SELECT 1 FROM admin_member_admission a
                    JOIN users u ON u.id=a.target_id
                    WHERE a.id=:id AND u.id=:target AND u.created_at<=a.requested_at)
                """).setParameter("id",expected.id()).setParameter("target",expected.target())
                .getSingleResult())) throw AdminManagementService.denied();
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
