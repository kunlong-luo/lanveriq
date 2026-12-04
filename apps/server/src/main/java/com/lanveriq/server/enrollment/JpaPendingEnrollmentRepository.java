package com.lanveriq.server.enrollment;

import jakarta.persistence.EntityManager;
import java.util.UUID;
import org.springframework.security.access.AccessDeniedException;
import org.springframework.stereotype.Repository;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;

/**
 * All statements run in one Spring-managed transaction from PendingEnrollmentService.
 * The conditional UPDATE takes a PostgreSQL row lock and is the sole consumption CAS.
 * Any later failed device/CSR INSERT must roll back the token UPDATE.
 */
@Repository
class JpaPendingEnrollmentRepository implements PendingEnrollmentRepository {

    private final EntityManager entityManager;

    JpaPendingEnrollmentRepository(EntityManager entityManager) {
        this.entityManager = entityManager;
    }

    @Override
    public PendingDevice consumeAndRegister(
            byte[] verifier, long policyNoticeVersion,
            CertificateSigningRequestValidator.ValidatedCsr csr) {

        int consumed = entityManager.createNativeQuery("""
                UPDATE enrollment_tokens
                   SET consumed_at = clock_timestamp()
                 WHERE token_sha256 = :digest
                   AND consumed_at IS NULL
                   AND development_approval_id IS NULL
                   AND expires_at > clock_timestamp()
                   AND policy_notice_version = :notice
                """)
                .setParameter("digest", verifier)
                .setParameter("notice", policyNoticeVersion)
                .executeUpdate();

        if (consumed != 1) {
            // Same external failure for unknown, expired, used or wrong-notice tokens.
            throw new AccessDeniedException("Enrollment authorization is invalid or expired");
        }

        // The token CAS owns the exact token row. Use a fresh statement
        // after acquiring that lock to check the original issuer's current
        // grant, and serialize with disable/revocation until commit. Denial
        // rolls back the tentative consumption in the same transaction.
        var grants = entityManager.createNativeQuery("""
                SELECT t.group_id FROM enrollment_tokens t
                JOIN users u ON u.id=t.created_by
                JOIN user_role_scopes s ON s.user_id=u.id AND s.device_group_id=t.group_id
                JOIN roles r ON r.id=s.role_id
                WHERE t.token_sha256=:digest
                  AND u.disabled_at IS NULL
                  AND r.code='owner_security_admin'
                FOR SHARE OF u, s
                """)
                .setParameter("digest", verifier)
                .getResultList();
        if (grants.size() != 1) {
            throw new AccessDeniedException("Enrollment authorization is invalid or expired");
        }
        UUID groupId = (UUID) grants.getFirst();

        // The grant lock may have waited; use the database wall clock again
        // before creating a new device. Never update a pre-existing device.
        var devices = entityManager.createNativeQuery("""
                INSERT INTO devices (group_id, enrollment_state)
                SELECT t.group_id, 'pending_certificate'
                FROM enrollment_tokens t
                WHERE t.token_sha256=:digest
                  AND t.group_id=:group_id
                  AND t.expires_at>clock_timestamp()
                RETURNING id
                """)
                .setParameter("digest", verifier)
                .setParameter("group_id", groupId)
                .getResultList();
        if (devices.size() != 1) {
            throw new AccessDeniedException("Enrollment authorization is invalid or expired");
        }
        UUID deviceId = (UUID) devices.getFirst();

        int inserted = entityManager.createNativeQuery("""
                INSERT INTO device_enrollment_csrs
                    (device_id, csr_pem_public, csr_sha256_digest,
                     csr_spki_digest, pending_expires_at)
                VALUES
                    (:device_id, :csr_pem, :csr_sha, :spki_sha,
                     CURRENT_TIMESTAMP + INTERVAL '24 hours')
                """)
                .setParameter("device_id", deviceId)
                .setParameter("csr_pem", csr.publicPem())
                .setParameter("csr_sha", csr.csrSha256Digest())
                .setParameter("spki_sha", csr.spkiSha256Digest())
                .executeUpdate();

        if (inserted != 1) {
            throw new AccessDeniedException("Pending enrollment CSR was not recorded");
        }
        return new PendingDevice(deviceId, groupId);
    }

    @Override
    @Transactional(propagation = Propagation.MANDATORY)
    public void lockApprovedPair(DevelopmentEnrollmentApproval.PairApproval a, byte[] verifier) {
        var b=a.baseline();
        if (!eligible(a,verifier)) throw denied();
        if (entityManager.createNativeQuery("SELECT id FROM users WHERE id=:id FOR UPDATE")
                .setParameter("id",b.admin()).getResultList().size()!=1
                || entityManager.createNativeQuery("SELECT id FROM device_groups WHERE id=:id FOR UPDATE")
                .setParameter("id",b.group()).getResultList().size()!=1) throw denied();
        if (entityManager.createNativeQuery("""
                SELECT s.user_id FROM user_role_scopes s JOIN roles r ON r.id=s.role_id
                WHERE s.user_id=:actor AND s.device_group_id=:group AND r.code='owner_security_admin'
                FOR SHARE OF s,r
                """).setParameter("actor",b.admin()).setParameter("group",b.group()).getResultList().size()!=1)
            throw denied();
        entityManager.createNativeQuery("""
                SELECT user_id FROM user_data_grants WHERE user_id=:actor OR device_group_id=:group
                ORDER BY user_id,device_group_id,classification FOR UPDATE
                """).setParameter("actor",b.admin()).setParameter("group",b.group()).getResultList();
        if (entityManager.createNativeQuery("""
                SELECT id FROM enrollment_tokens WHERE id=:token AND token_sha256=:digest FOR UPDATE
                """).setParameter("token",a.tokenId()).setParameter("digest",verifier).getResultList().size()!=1
                || !eligible(a,verifier)) throw denied();
    }

    private boolean eligible(DevelopmentEnrollmentApproval.PairApproval a, byte[] verifier) {
        var b=a.baseline();
        return Boolean.TRUE.equals(entityManager.createNativeQuery("""
                SELECT EXISTS (
                  SELECT 1 FROM development_enrollment_issue_receipts i
                  JOIN enrollment_tokens t ON t.id=i.token_id AND t.development_approval_id=i.approval_id
                  JOIN users u ON u.id=i.admin_id JOIN device_groups g ON g.id=i.group_id
                  JOIN user_role_scopes s ON s.user_id=u.id AND s.device_group_id=g.id
                  JOIN roles r ON r.id=s.role_id
                  WHERE i.approval_id=:issue AND t.id=:token AND t.token_sha256=:digest
                    AND i.server_uid=:uid AND i.admin_id=:actor AND i.group_id=:group
                    AND i.session_version=:session AND i.notice_version=:notice
                    AND i.baseline_not_before=to_timestamp(:baselineStart)
                    AND i.baseline_expires=to_timestamp(:baselineEnd)
                    AND u.disabled_at IS NULL AND u.session_version=i.session_version
                    AND u.normalized_login<>'local-test-admin' AND g.name<>'local-test-devices'
                    AND r.code='owner_security_admin'
                    AND t.consumed_at IS NULL AND t.expires_at>clock_timestamp()
                    AND clock_timestamp()>=to_timestamp(:start) AND clock_timestamp()<to_timestamp(:end)
                    AND NOT EXISTS (SELECT 1 FROM development_enrollment_close_receipts c WHERE c.issue_approval_id=i.approval_id)
                    AND NOT EXISTS (SELECT 1 FROM development_enrollment_approval_claims c WHERE c.approval_id=:approval)
                    AND NOT EXISTS (SELECT 1 FROM devices d WHERE d.group_id=g.id)
                    AND NOT EXISTS (SELECT 1 FROM enrollment_tokens x
                        WHERE (x.group_id=g.id OR x.created_by=u.id) AND x.id<>t.id)
                    AND NOT EXISTS (SELECT 1 FROM user_role_scopes x
                        WHERE (x.user_id=u.id OR x.device_group_id=g.id)
                          AND (x.user_id<>u.id OR x.device_group_id<>g.id OR x.role_id<>s.role_id))
                    AND NOT EXISTS (SELECT 1 FROM user_data_grants x
                        WHERE (x.user_id=u.id OR x.device_group_id=g.id) AND x.revoked_at IS NULL)
                )
                """).setParameter("issue",a.issueApprovalId()).setParameter("token",a.tokenId())
                .setParameter("digest",verifier).setParameter("uid",b.uid())
                .setParameter("actor",b.admin()).setParameter("group",b.group())
                .setParameter("session",b.sessionVersion()).setParameter("notice",a.noticeVersion())
                .setParameter("baselineStart",b.notBefore()).setParameter("baselineEnd",b.expires())
                .setParameter("start",a.notBefore()).setParameter("end",a.expires())
                .setParameter("approval",a.approvalId()).getSingleResult());
    }

    @Override
    @Transactional(propagation = Propagation.MANDATORY)
    public PendingDevice registerApprovedPair(DevelopmentEnrollmentApproval.PairApproval a,
            byte[] verifier, CertificateSigningRequestValidator.ValidatedCsr csr) {
        if (!a.csrSha256().equals(csr.csrSha256Digest()) || !a.spkiSha256().equals(csr.spkiSha256Digest()))
            throw denied();
        lockApprovedPair(a,verifier);
        UUID group=a.baseline().group();
        var devices=entityManager.createNativeQuery("""
                INSERT INTO devices(group_id,enrollment_state,created_at,development_pair_approval_id)
                VALUES(:group,'pending_certificate',clock_timestamp(),:approval) RETURNING id
                """).setParameter("group",group).setParameter("approval",a.approvalId()).getResultList();
        if (devices.size()!=1) throw denied();
        UUID device=(UUID)devices.getFirst();
        if (entityManager.createNativeQuery("""
                WITH observed AS MATERIALIZED (SELECT clock_timestamp() AS at)
                INSERT INTO device_enrollment_csrs(device_id,csr_pem_public,csr_sha256_digest,
                  csr_spki_digest,requested_at,pending_expires_at)
                SELECT :device,:pem,:csr,:spki,at,at+INTERVAL '24 hours' FROM observed
                WHERE at>=to_timestamp(:start) AND at<to_timestamp(:end)
                """).setParameter("device",device).setParameter("pem",csr.publicPem())
                .setParameter("csr",csr.csrSha256Digest()).setParameter("spki",csr.spkiSha256Digest())
                .setParameter("start",a.notBefore()).setParameter("end",a.expires()).executeUpdate()!=1)
            throw denied();
        if (entityManager.createNativeQuery("""
                INSERT INTO development_enrollment_pair_receipts(approval_id,issue_approval_id,
                  token_id,device_id,csr_sha256,spki_sha256,action_not_before,action_expires)
                VALUES(:approval,:issue,:token,:device,:csr,:spki,to_timestamp(:start),to_timestamp(:end))
                """).setParameter("approval",a.approvalId()).setParameter("issue",a.issueApprovalId())
                .setParameter("token",a.tokenId()).setParameter("device",device)
                .setParameter("csr",a.csrSha256()).setParameter("spki",a.spkiSha256())
                .setParameter("start",a.notBefore()).setParameter("end",a.expires()).executeUpdate()!=1)
            throw denied();
        return new PendingDevice(device,group);
    }

    private static AccessDeniedException denied() {
        return new AccessDeniedException("Development pairing not authorized");
    }
}
