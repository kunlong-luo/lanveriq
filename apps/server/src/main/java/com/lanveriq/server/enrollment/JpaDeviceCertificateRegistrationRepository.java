package com.lanveriq.server.enrollment;

import jakarta.persistence.EntityManager;
import java.util.Objects;
import java.util.UUID;
import org.springframework.security.access.AccessDeniedException;
import org.springframework.stereotype.Repository;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;

/**
 * No SQL operation trusts a claimed group or principal from request JSON.
 * The device row lock serializes concurrent registration/activation attempts.
 * All statements join the calling service's Spring JPA transaction.
 */
@Repository
class JpaDeviceCertificateRegistrationRepository
        implements DeviceCertificateRegistrationRepository {
    private final EntityManager manager;

    JpaDeviceCertificateRegistrationRepository(EntityManager manager) {
        this.manager = Objects.requireNonNull(manager);
    }

    @Override
    public PendingReview lockPendingForScopedAdmin(UUID adminId, UUID deviceId) {
        var rows = manager.createNativeQuery("""
                SELECT d.group_id, r.csr_spki_digest
                FROM devices AS d
                JOIN device_enrollment_csrs AS r ON r.device_id=d.id
                WHERE d.id=:device_id
                  AND d.development_pair_approval_id IS NULL
                  AND d.enrollment_state='pending_certificate'
                  AND d.revoked_at IS NULL
                  AND r.pending_expires_at>clock_timestamp()
                  AND NOT EXISTS (
                      SELECT 1 FROM device_credentials AS c
                      WHERE c.device_id=d.id
                  )
                FOR UPDATE OF d
                """)
                .setParameter("device_id", deviceId)
                .getResultList();
        if (rows.size() != 1) {
            throw denied();
        }
        // READ COMMITTED may reuse a pre-wait snapshot for the original
        // SELECT ... FOR UPDATE. Take a FRESH statement AFTER the device
        // lock and lock both the current user and exact group-role grant.
        // Disabling this user or deleting the grant cannot race a committed
        // certificate review once this transaction holds these SHARE locks.
        var grants = manager.createNativeQuery("""
                SELECT s.user_id
                FROM users AS u
                JOIN user_role_scopes AS s ON s.user_id=u.id
                JOIN roles AS role ON role.id=s.role_id
                JOIN devices AS d ON d.group_id=s.device_group_id
                WHERE d.id=:device_id AND u.id=:admin_id
                  AND u.disabled_at IS NULL
                  AND role.code='owner_security_admin'
                FOR SHARE OF u, s
                """)
                .setParameter("device_id", deviceId)
                .setParameter("admin_id", adminId)
                .getResultList();
        if (grants.size() != 1) {
            throw denied();
        }
        Object[] row = (Object[]) rows.getFirst();
        return new PendingReview(deviceId, (UUID) row[0], (String) row[1]);
    }

    @Override
    public PendingCsr readPendingCsrForScopedAdmin(UUID adminId, UUID deviceId) {
        var pending = lockPendingForScopedAdmin(adminId, deviceId);
        // Recheck expiry after the device and live administrator grant locks.
        var rows = manager.createNativeQuery("""
                SELECT r.csr_pem_public, trim(r.csr_sha256_digest)
                FROM device_enrollment_csrs AS r
                WHERE r.device_id=:device_id
                  AND r.pending_expires_at>clock_timestamp()
                  AND r.csr_spki_digest=:spki
                  AND NOT EXISTS (
                      SELECT 1 FROM device_credentials AS c WHERE c.device_id=r.device_id
                  )
                FOR SHARE OF r
                """)
                .setParameter("device_id", deviceId)
                .setParameter("spki", pending.csrSpkiSha256())
                .getResultList();
        if (rows.size() != 1) {
            throw denied();
        }
        Object[] row = (Object[]) rows.getFirst();
        int audited = manager.createNativeQuery("""
                INSERT INTO admin_access_log
                    (principal_id,resource_id,device_group_id,action,outcome)
                VALUES (:admin_id,:device_id,:group_id,'device_enrollment_csr.read','allowed')
                """)
                .setParameter("admin_id", adminId)
                .setParameter("device_id", deviceId)
                .setParameter("group_id", pending.groupId())
                .executeUpdate();
        if (audited != 1) {
            throw denied();
        }
        return new PendingCsr(deviceId, pending.groupId(), (String) row[0],
                (String) row[1], pending.csrSpkiSha256());
    }

    @Override
    public void requireSessionVersion(UUID adminId, long sessionVersion) {
        var rows = manager.createNativeQuery("""
                SELECT id FROM users
                WHERE id=:admin_id AND disabled_at IS NULL AND session_version=:session_version
                FOR SHARE
                """)
                .setParameter("admin_id", adminId)
                .setParameter("session_version", sessionVersion)
                .getResultList();
        if (rows.size() != 1) {
            throw denied();
        }
    }

    @Override
    public void registerReviewed(UUID adminId, UUID deviceId,
                                 ClientCertificateProfileValidator.VerifiedLeaf leaf) {
        Objects.requireNonNull(leaf);
        int reviewed = manager.createNativeQuery("""
                UPDATE device_enrollment_csrs AS r
                   SET reviewed_by=:admin_id, reviewed_at=clock_timestamp()
                FROM devices AS d
                WHERE r.device_id=:device_id AND d.id=r.device_id
                  AND d.development_pair_approval_id IS NULL
                  AND d.enrollment_state='pending_certificate'
                  AND d.revoked_at IS NULL
                  AND r.pending_expires_at>clock_timestamp()
                  AND r.csr_spki_digest=:spki
                  AND EXISTS (
                      SELECT 1 FROM users AS u
                      JOIN user_role_scopes AS s ON s.user_id=u.id
                      JOIN roles AS role ON role.id=s.role_id
                      WHERE u.id=:admin_id AND u.disabled_at IS NULL
                        AND s.device_group_id=d.group_id
                        AND role.code='owner_security_admin'
                  )
                """)
                .setParameter("device_id", deviceId)
                .setParameter("admin_id", adminId)
                .setParameter("spki", leaf.csrSpkiSha256())
                .executeUpdate();
        if (reviewed != 1) {
            throw denied();
        }

        var inserted = manager.createNativeQuery("""
                INSERT INTO device_credentials(
                    device_id,client_cert_sha256_fingerprint,issuer_id,
                    serial_number,csr_spki_digest,status,issued_at,expires_at)
                SELECT d.id,:fingerprint,:issuer,:serial,:spki,'pending',
                       CAST(:issued AS timestamptz),CAST(:expires AS timestamptz)
                FROM devices AS d
                JOIN device_enrollment_csrs AS r ON r.device_id=d.id
                WHERE d.id=:device_id
                  AND d.development_pair_approval_id IS NULL
                  AND d.enrollment_state='pending_certificate'
                  AND d.revoked_at IS NULL
                  AND r.reviewed_by=:admin_id AND r.reviewed_at IS NOT NULL
                  AND r.pending_expires_at>clock_timestamp()
                  AND r.csr_spki_digest=:spki
                  AND CAST(:issued AS timestamptz)<=clock_timestamp()
                  AND CAST(:expires AS timestamptz)>clock_timestamp()
                  AND NOT EXISTS (
                      SELECT 1 FROM device_credentials AS c WHERE c.device_id=d.id
                  )
                RETURNING id
                """)
                .setParameter("device_id", deviceId)
                .setParameter("admin_id", adminId)
                .setParameter("fingerprint", leaf.fingerprint())
                .setParameter("issuer", leaf.issuerId())
                .setParameter("serial", leaf.serial())
                .setParameter("spki", leaf.csrSpkiSha256())
                .setParameter("issued", leaf.issuedAt().toString())
                .setParameter("expires", leaf.expiresAt().toString())
                .getResultList();
        if (inserted.size() != 1) {
            throw denied();
        }

        int audited = manager.createNativeQuery("""
                INSERT INTO admin_access_log
                    (principal_id,resource_id,device_group_id,action,outcome)
                SELECT :admin_id,d.id,d.group_id,'device_certificate.register','allowed'
                FROM devices AS d WHERE d.id=:device_id
                """)
                .setParameter("admin_id", adminId)
                .setParameter("device_id", deviceId)
                .executeUpdate();
        if (audited != 1) {
            // A BEFORE INSERT trigger can RETURN NULL without SQL error.
            // Refuse to commit review and credential without one audit row.
            throw denied();
        }
    }

    /**
     * Validate the exact persisted tuple before locking, then repeat the
     * database predicate after all parent/device/credential locks. V33
     * rechecks the scope and legal transition in the actual receipt INSERT.
     */
    @Override
    @Transactional(propagation = Propagation.MANDATORY)
    public PendingCsr lockDevelopmentLifecycle(DevelopmentEnrollmentApproval.LifecycleApproval a) {
        if (developmentCsr(a)==null || !Boolean.TRUE.equals(manager.createNativeQuery("""
                SELECT pf01_lock_lifecycle_scope(:pair,:device)
                """).setParameter("pair",a.pairApprovalId()).setParameter("device",a.deviceId())
                .getSingleResult())) throw denied();
        var csr=developmentCsr(a);
        if (csr==null) throw denied();
        return csr;
    }

    private PendingCsr developmentCsr(DevelopmentEnrollmentApproval.LifecycleApproval a) {
        var b=a.baseline();
        var rows=manager.createNativeQuery("""
                SELECT c.csr_pem_public,trim(c.csr_sha256_digest),trim(c.csr_spki_digest)
                FROM development_enrollment_pair_receipts p
                JOIN development_enrollment_issue_receipts i ON i.approval_id=p.issue_approval_id
                JOIN devices d ON d.id=p.device_id
                JOIN device_enrollment_csrs c ON c.device_id=d.id
                JOIN users u ON u.id=i.admin_id
                WHERE p.approval_id=:pair AND d.id=:device AND d.group_id=:group
                  AND d.development_pair_approval_id=p.approval_id AND d.enrollment_state='pending_certificate'
                  AND d.revoked_at IS NULL AND c.pending_expires_at>clock_timestamp()
                  AND i.admin_id=:actor AND i.group_id=:group AND i.server_uid=:uid
                  AND i.session_version=:session AND u.session_version=i.session_version AND u.disabled_at IS NULL
                  AND i.baseline_not_before=to_timestamp(:baseStart) AND i.baseline_expires=to_timestamp(:baseEnd)
                  AND clock_timestamp()>=to_timestamp(:start) AND clock_timestamp()<to_timestamp(:end)
                  AND to_timestamp(:start)>=i.baseline_not_before AND to_timestamp(:end)<=i.baseline_expires
                  AND c.csr_sha256_digest=p.csr_sha256 AND c.csr_spki_digest=p.spki_sha256
                  AND p.csr_sha256=:csr AND p.spki_sha256=:spki
                  AND NOT EXISTS (SELECT 1 FROM development_enrollment_close_receipts cl WHERE cl.issue_approval_id=i.approval_id)
                  AND NOT EXISTS (SELECT 1 FROM development_enrollment_approval_claims cl WHERE cl.approval_id=:approval)
                  AND NOT EXISTS (SELECT 1 FROM development_enrollment_lifecycle_receipts l
                     WHERE l.device_id=d.id AND l.action=:action)
                  AND ((:action='review' AND p.approval_id=:parent)
                    OR EXISTS (SELECT 1 FROM development_enrollment_lifecycle_receipts l
                      WHERE l.approval_id=:parent AND l.device_id=d.id AND l.pair_approval_id=p.approval_id
                        AND ((:action='register' AND l.action='review')
                          OR (:action='activate' AND l.action='register'
                              AND l.fingerprint=:fingerprint AND l.issuer_id=:issuer))))
                """).setParameter("pair",a.pairApprovalId()).setParameter("device",a.deviceId())
                .setParameter("group",b.group()).setParameter("actor",b.admin()).setParameter("uid",b.uid())
                .setParameter("session",b.sessionVersion()).setParameter("baseStart",b.notBefore())
                .setParameter("baseEnd",b.expires()).setParameter("start",a.notBefore()).setParameter("end",a.expires())
                .setParameter("csr",a.csrSha256()).setParameter("spki",a.spkiSha256())
                .setParameter("approval",a.approvalId()).setParameter("action",a.action().code())
                .setParameter("parent",a.parentApprovalId()).setParameter("fingerprint",a.fingerprint())
                .setParameter("issuer",a.issuer()).getResultList();
        if (rows.size()!=1) return null;
        Object[] row=(Object[])rows.getFirst();
        return new PendingCsr(a.deviceId(),b.group(),(String)row[0],(String)row[1],(String)row[2]);
    }

    @Override
    @Transactional(propagation = Propagation.MANDATORY)
    public void commitDevelopmentLifecycle(DevelopmentEnrollmentApproval.LifecycleApproval a,
            ClientCertificateProfileValidator.VerifiedLeaf leaf) {
        if (a.action()==DevelopmentEnrollmentApproval.Action.REGISTER) {
            if (leaf==null || !a.fingerprint().equals(leaf.fingerprint()) || !a.issuer().equals(leaf.issuerId())
                    || !a.spkiSha256().equals(leaf.csrSpkiSha256())) throw denied();
        } else if (leaf!=null) throw denied();
        lockDevelopmentLifecycle(a);
        var query=manager.createNativeQuery("""
                INSERT INTO development_enrollment_lifecycle_receipts
                    (approval_id,action,parent_approval_id,pair_approval_id,device_id,csr_sha256,spki_sha256,
                     fingerprint,issuer_id,serial_number,issued_at,expires_at,action_not_before,action_expires)
                VALUES (:approval,:action,:parent,:pair,:device,:csr,:spki,
                    NULLIF(:fingerprint,'-'),NULLIF(:issuer,'-'),NULLIF(:serial,'-'),
                    CAST(NULLIF(:issued,'-') AS timestamptz),CAST(NULLIF(:expires,'-') AS timestamptz),
                    to_timestamp(:start),to_timestamp(:end))
                """).setParameter("approval",a.approvalId()).setParameter("action",a.action().code())
                .setParameter("parent",a.parentApprovalId()).setParameter("pair",a.pairApprovalId())
                .setParameter("device",a.deviceId()).setParameter("csr",a.csrSha256()).setParameter("spki",a.spkiSha256())
                .setParameter("fingerprint",a.fingerprint()).setParameter("issuer",a.issuer())
                .setParameter("serial",leaf==null?"-":leaf.serial())
                .setParameter("issued",leaf==null?"-":leaf.issuedAt().toString())
                .setParameter("expires",leaf==null?"-":leaf.expiresAt().toString())
                .setParameter("start",a.notBefore()).setParameter("end",a.expires());
        if (query.executeUpdate()!=1) throw denied();
    }

    @Override
    @Transactional(propagation = Propagation.MANDATORY)
    public boolean alreadyActivatedDevelopment(UUID device,String fingerprint) {
        return alreadyActivatedDevelopment(device,fingerprint,null);
    }

    @Override
    @Transactional(propagation = Propagation.MANDATORY)
    public boolean alreadyActivatedDevelopment(UUID device,String fingerprint,String issuer) {
        return Boolean.TRUE.equals(manager.createNativeQuery("""
                SELECT EXISTS (SELECT 1 FROM devices d
                  JOIN development_enrollment_lifecycle_receipts l ON l.device_id=d.id
                  JOIN device_credentials c ON c.id=l.credential_id AND c.device_id=d.id
                  WHERE d.id=:device AND d.development_pair_approval_id=l.pair_approval_id
                    AND l.action='activate' AND l.fingerprint=:fingerprint
                    AND (CAST(:issuer AS text) IS NULL OR l.issuer_id=:issuer)
                    AND c.client_cert_sha256_fingerprint=l.fingerprint AND c.issuer_id=l.issuer_id
                    AND d.enrollment_state='active' AND d.revoked_at IS NULL
                    AND c.status='active' AND c.revoked_at IS NULL
                    AND c.issued_at<=clock_timestamp() AND c.expires_at>clock_timestamp())
                """).setParameter("device",device).setParameter("fingerprint",fingerprint).setParameter("issuer",issuer).getSingleResult());
    }

    private static AccessDeniedException denied() {
        return new AccessDeniedException("Certificate registration is not authorized or expired");
    }
}
