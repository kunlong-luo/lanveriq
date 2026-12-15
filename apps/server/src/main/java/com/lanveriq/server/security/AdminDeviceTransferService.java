package com.lanveriq.server.security;

import com.lanveriq.server.events.DeviceRevocationService;
import jakarta.persistence.EntityManager;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/**
 * A3 source-retirement candidate only, no HTTP or enrollment entry.
 * No device group_id change, new identity or credentials. The existing
 * revocation transaction owns device/credential changes and after-commit hints.
 */
@Service
@ConditionalOnProperty(name={"lanveriq.admin-management.device-transfer-enabled",
        "lanveriq.device-revocation.enabled"}, havingValue="true")
public class AdminDeviceTransferService {
    private final EntityManager manager;
    private final AdminManagementService management;
    private final AdminScopeService scope;
    private final DeviceRevocationService revocation;

    AdminDeviceTransferService(EntityManager manager, AdminManagementService management,
                               AdminScopeService scope, DeviceRevocationService revocation) {
        this.manager=manager;
        this.management=management;
        this.scope=scope;
        this.revocation=revocation;
    }

    public record Binding(UUID id, UUID sourceGroup, UUID targetGroup, UUID sourceDevice,
                          UUID credentialEpoch, UUID requester) {
        public Binding {
            for (UUID value : new UUID[]{id,sourceGroup,targetGroup,sourceDevice,credentialEpoch,requester})
                AdminManagementService.validId(value);
            if (sourceGroup.equals(targetGroup)) throw AdminManagementService.denied();
        }
    }

    private record Receipt(long requesterEpoch, UUID approver, Long approverEpoch, String state) {}

    /** Target-side minimal handoff. This receipt is NOT enrollment authority.
     * No source group/device/credential/requester fields leave this method.
     * No account/group discovery, issuance, pairing or activation is performed.
     */
    public record TargetHandoff(UUID id, UUID targetGroup, String state) {}

    @Transactional(propagation=org.springframework.transaction.annotation.Propagation.REQUIRES_NEW, timeout=5)
    public TargetHandoff inspectTarget(UUID id, UUID targetGroup) {
        var actor=AdminManagementService.principal();
        AdminManagementService.validId(id);
        AdminManagementService.validId(targetGroup);
        scope.require(actor.userId(),targetGroup,AdminAction.MANAGE_GROUP);
        var rows=manager.createNativeQuery("""
                SELECT state,approved_by,approver_epoch,expires_at>clock_timestamp()
                FROM admin_device_transfer WHERE id=:id AND target_group_id=:group
                  AND requested_by<>:actor
                  AND (state='pending' OR approved_by=:actor)
                FOR UPDATE
                """).setParameter("id",id).setParameter("group",targetGroup)
                .setParameter("actor",actor.userId()).getResultList();
        if (rows.size()!=1) throw AdminManagementService.denied();
        Object[] row=(Object[])rows.getFirst();
        management.lockUsers(Map.of(actor.userId(),actor.sessionVersion()));
        management.lockOrdinaryGroups(List.of(targetGroup));
        management.requireLockedOwner(actor.userId(),actor.sessionVersion(),targetGroup);
        String state=(String)row[0];
        if (("pending".equals(state)||"approved".equals(state))&&!Boolean.TRUE.equals(row[3]))
            state="expired";
        if (!"pending".equals(row[0]) && (row[2]==null ||
                ((Number)row[2]).longValue()!=actor.sessionVersion()))
            throw AdminManagementService.denied();
        // Terminal retirement conveys only state, never a registration grant.
        management.appendAudit(actor,targetGroup,id,"admin.device.transfer.target.inspect");
        return new TargetHandoff(id,targetGroup,state);
    }

    /** Approve the exact stored receipt using only its opaque ID and the
     * target's own group. The full source binding remains inside Server.
     * The existing approval transaction still rechecks both Owners/epoch.
     */
    @Transactional(timeout=5)
    public void approveTarget(UUID id, UUID targetGroup) {
        var actor=AdminManagementService.principal();
        AdminManagementService.validId(id);
        AdminManagementService.validId(targetGroup);
        scope.require(actor.userId(),targetGroup,AdminAction.MANAGE_GROUP);
        var rows=manager.createNativeQuery("""
                SELECT source_group_id,source_device_id,source_credential_epoch,requested_by
                FROM admin_device_transfer WHERE id=:id AND target_group_id=:group
                    AND state='pending' AND requested_by<>:actor
                FOR UPDATE
                """).setParameter("id",id).setParameter("group",targetGroup)
                .setParameter("actor",actor.userId()).getResultList();
        if (rows.size()!=1) throw AdminManagementService.denied();
        Object[] row=(Object[])rows.getFirst();
        approve(new Binding(id,(UUID)row[0],targetGroup,(UUID)row[1],(UUID)row[2],(UUID)row[3]));
    }

    @Transactional(timeout=5)
    public Binding request(UUID source, UUID target, UUID device) {
        var actor=AdminManagementService.principal();
        for (UUID id : new UUID[]{source,target,device}) AdminManagementService.validId(id);
        if (source.equals(target)) throw AdminManagementService.denied();
        scope.require(actor.userId(),source,AdminAction.MANAGE_GROUP);
        lockDevice(source,device);
        management.lockUsers(Map.of(actor.userId(),actor.sessionVersion()));
        management.lockOrdinaryGroups(List.of(source));
        management.requireLockedOwner(actor.userId(),actor.sessionVersion(),source);
        // The device lock serializes requests. Do not wait on a competing
        // receipt update while holding it; approval/consumption lock receipt
        // before device. A visible live receipt fails closed even if it is
        // about to be revoked. No uncertain-write retry.
        if (Boolean.TRUE.equals(manager.createNativeQuery("""
                SELECT EXISTS (SELECT 1 FROM admin_device_transfer
                    WHERE source_device_id=:device AND state IN ('pending','approved','source_revoked'))
                """).setParameter("device",device).getSingleResult()))
            throw AdminManagementService.denied();
        UUID epoch=currentCredential(device);
        var binding=new Binding(UUID.randomUUID(),source,target,device,epoch,actor.userId());
        // No target group query or target membership disclosure at this stage.
        one(manager.createNativeQuery("""
                INSERT INTO admin_device_transfer(id,source_group_id,target_group_id,source_device_id,
                    source_credential_epoch,requested_by,requester_epoch)
                VALUES (:id,:source,:target,:device,:credential,:actor,:epoch)
                ON CONFLICT (source_device_id) WHERE state IN ('pending','approved','source_revoked') DO NOTHING
                """).setParameter("id",binding.id()).setParameter("source",source).setParameter("target",target)
                .setParameter("device",device).setParameter("credential",epoch)
                .setParameter("actor",actor.userId()).setParameter("epoch",actor.sessionVersion()).executeUpdate());
        management.appendAudit(actor,source,binding.id(),"admin.device.transfer.request");
        return binding;
    }

    @Transactional(timeout=5)
    public void approve(Binding expected) {
        var actor=AdminManagementService.principal();
        if (expected==null || actor.userId().equals(expected.requester())) throw AdminManagementService.denied();
        scope.require(actor.userId(),expected.targetGroup(),AdminAction.MANAGE_GROUP);
        var receipt=lockReceipt(expected);
        if (!"pending".equals(receipt.state())) throw AdminManagementService.denied();
        lockDevice(expected.sourceGroup(),expected.sourceDevice());
        management.lockUsers(Map.of(expected.requester(),receipt.requesterEpoch(),actor.userId(),actor.sessionVersion()));
        management.lockOrdinaryGroups(List.of(expected.sourceGroup(),expected.targetGroup()));
        management.requireLockedOwner(expected.requester(),receipt.requesterEpoch(),expected.sourceGroup());
        management.requireLockedOwner(actor.userId(),actor.sessionVersion(),expected.targetGroup());
        requireEpoch(expected);
        one(manager.createNativeQuery("""
                UPDATE admin_device_transfer SET state='approved',approved_by=:actor,approver_epoch=:epoch
                WHERE id=:id AND state='pending' AND expires_at>clock_timestamp()
                """).setParameter("actor",actor.userId()).setParameter("epoch",actor.sessionVersion())
                .setParameter("id",expected.id()).executeUpdate());
        management.appendAudit(actor,expected.targetGroup(),expected.id(),"admin.device.transfer.approve");
    }

    /** Only the original current source Owner can consume the exact target approval. */
    @Transactional(timeout=5)
    public void retireSource(Binding expected, UUID expectedApprover) {
        var actor=AdminManagementService.principal();
        if (expected==null || !actor.userId().equals(expected.requester()) || expectedApprover==null
                || expectedApprover.equals(actor.userId())) throw AdminManagementService.denied();
        scope.require(actor.userId(),expected.sourceGroup(),AdminAction.MANAGE_GROUP);
        var receipt=lockReceipt(expected);
        if (!"approved".equals(receipt.state()) || !expectedApprover.equals(receipt.approver())
                || receipt.approverEpoch()==null || actor.sessionVersion()!=receipt.requesterEpoch())
            throw AdminManagementService.denied();
        lockDevice(expected.sourceGroup(),expected.sourceDevice());
        management.lockUsers(Map.of(actor.userId(),receipt.requesterEpoch(),expectedApprover,receipt.approverEpoch()));
        management.lockOrdinaryGroups(List.of(expected.sourceGroup(),expected.targetGroup()));
        management.requireLockedOwner(actor.userId(),receipt.requesterEpoch(),expected.sourceGroup());
        management.requireLockedOwner(expectedApprover,receipt.approverEpoch(),expected.targetGroup());
        requireEpoch(expected);
        one(manager.createNativeQuery("""
                UPDATE admin_device_transfer SET state='source_revoked'
                WHERE id=:id AND state='approved' AND expires_at>clock_timestamp()
                """).setParameter("id",expected.id()).executeUpdate());
        if (!revocation.revoke(expected.sourceDevice())) throw AdminManagementService.denied();
        management.appendAudit(actor,expected.sourceGroup(),expected.id(),"admin.device.transfer.source.retired");
        // The target's own approval is consumed; do not project the source
        // actor or old device identifier in the target group's audit.
        management.appendAudit(expectedApprover,expected.targetGroup(),expected.id(),
                "admin.device.transfer.target.approval.consumed");
    }

    @Transactional(timeout=5)
    public void revoke(Binding expected) {
        var actor=AdminManagementService.principal();
        if (expected==null) throw AdminManagementService.denied();
        boolean source=actor.userId().equals(expected.requester());
        scope.require(actor.userId(),source?expected.sourceGroup():expected.targetGroup(),AdminAction.MANAGE_GROUP);
        var receipt=lockReceipt(expected);
        if (!source && !actor.userId().equals(receipt.approver())) throw AdminManagementService.denied();
        UUID group=source?expected.sourceGroup():expected.targetGroup();
        management.lockUsers(Map.of(actor.userId(),actor.sessionVersion()));
        management.lockOrdinaryGroups(List.of(group));
        management.requireLockedOwner(actor.userId(),actor.sessionVersion(),group);
        one(manager.createNativeQuery("""
                UPDATE admin_device_transfer SET state='revoked'
                WHERE id=:id AND state IN ('pending','approved')
                """).setParameter("id",expected.id()).executeUpdate());
        management.appendAudit(actor,group,expected.id(),"admin.device.transfer.revoke");
    }

    // Receipt -> device -> ordered users -> ordered groups -> credential.
    // No existing revocation/ingest path uses the new receipt. Device-first
    // ordering is shared with the existing credential/ingestion guard.
    private Receipt lockReceipt(Binding expected) {
        var rows=manager.createNativeQuery("""
                SELECT requester_epoch,approved_by,approver_epoch,state
                FROM admin_device_transfer
                WHERE id=:id AND source_group_id=:source AND target_group_id=:target
                    AND source_device_id=:device AND source_credential_epoch=:credential AND requested_by=:requester
                FOR UPDATE
                """).setParameter("id",expected.id()).setParameter("source",expected.sourceGroup())
                .setParameter("target",expected.targetGroup()).setParameter("device",expected.sourceDevice())
                .setParameter("credential",expected.credentialEpoch()).setParameter("requester",expected.requester()).getResultList();
        if (rows.size()!=1) throw AdminManagementService.denied();
        Object[] row=(Object[])rows.getFirst();
        return new Receipt(((Number)row[0]).longValue(),(UUID)row[1],
                row[2]==null?null:((Number)row[2]).longValue(),(String)row[3]);
    }

    private void lockDevice(UUID source, UUID device) {
        if (manager.createNativeQuery("""
                SELECT id FROM devices WHERE id=:device AND group_id=:source
                    AND enrollment_state='active' AND revoked_at IS NULL AND development_pair_approval_id IS NULL
                FOR UPDATE
                """).setParameter("device",device).setParameter("source",source).getResultList().size()!=1)
            throw AdminManagementService.denied();
    }

    private UUID currentCredential(UUID device) {
        var rows=manager.createNativeQuery("""
                SELECT credential_epoch_id FROM device_credentials
                WHERE device_id=:device AND status='active' AND revoked_at IS NULL
                    AND issued_at<=clock_timestamp() AND expires_at>clock_timestamp()
                FOR UPDATE
                """).setParameter("device",device).getResultList();
        if (rows.size()!=1) throw AdminManagementService.denied();
        return (UUID)rows.getFirst();
    }

    private void requireEpoch(Binding expected) {
        if (!expected.credentialEpoch().equals(currentCredential(expected.sourceDevice())))
            throw AdminManagementService.denied();
    }

    private static void one(int count) {
        if (count!=1) throw AdminManagementService.denied();
    }
}
