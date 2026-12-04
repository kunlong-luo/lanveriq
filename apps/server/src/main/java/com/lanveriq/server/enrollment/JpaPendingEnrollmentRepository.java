package com.lanveriq.server.enrollment;

import jakarta.persistence.EntityManager;
import java.util.UUID;
import org.springframework.security.access.AccessDeniedException;
import org.springframework.stereotype.Repository;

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
}
