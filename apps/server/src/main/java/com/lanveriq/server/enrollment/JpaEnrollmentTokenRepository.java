package com.lanveriq.server.enrollment;

import jakarta.persistence.EntityManager;
import java.util.Objects;
import java.util.UUID;
import org.springframework.security.access.AccessDeniedException;
import org.springframework.stereotype.Repository;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;

/**
 * Narrow PostgreSQL-native JPA operation. DB performs the group/role check and
 * expiry clock calculation; app never uses JdbcTemplate or raw JDBC.
 *
 * All writes (including the access audit) join the calling Spring transaction.
 */
@Repository
class JpaEnrollmentTokenRepository implements EnrollmentTokenRepository {

    private final EntityManager entityManager;

    JpaEnrollmentTokenRepository(EntityManager entityManager) {
        this.entityManager = entityManager;
    }

    @Override
    public UUID insertForScopedAdmin(
            UUID authenticatedAdminId,
            UUID deviceGroupId,
            long policyNoticeVersion,
            int lifetimeSeconds,
            byte[] tokenVerifier) {
        Objects.requireNonNull(authenticatedAdminId, "authenticatedAdminId");
        Objects.requireNonNull(deviceGroupId, "deviceGroupId");

        // Owner/security-admin is the only initially permitted issuer. Delegated
        // IT issuance requires a later explicitly approved permission grant.
        String sql = """
                INSERT INTO enrollment_tokens
                    (token_sha256, group_id, policy_notice_version, expires_at, created_by)
                SELECT :digest, :group_id, :policy_version,
                       CURRENT_TIMESTAMP + (:lifetime * INTERVAL '1 second'), :admin_id
                WHERE EXISTS (
                    SELECT 1 FROM users AS u
                    JOIN user_role_scopes AS s ON s.user_id = u.id
                    JOIN roles AS r ON r.id = s.role_id
                    WHERE u.id = :admin_id
                      AND u.disabled_at IS NULL
                      AND s.device_group_id = :group_id
                      AND r.code = 'owner_security_admin'
                )
                RETURNING id
                """;

        var query = entityManager.createNativeQuery(sql)
                .setParameter("digest", tokenVerifier)
                .setParameter("group_id", deviceGroupId)
                .setParameter("policy_version", policyNoticeVersion)
                .setParameter("lifetime", lifetimeSeconds)
                .setParameter("admin_id", authenticatedAdminId);
        java.util.List<?> issuedRows = query.getResultList();
        if (issuedRows.size() != 1) {
            throw new AccessDeniedException("Enrollment token creation not authorized");
        }

        UUID tokenId = (UUID) issuedRows.getFirst();
        int audited = entityManager.createNativeQuery("""
                INSERT INTO admin_access_log
                    (principal_id, resource_id, device_group_id, action, outcome)
                VALUES (:admin_id, :token_id, :group_id, 'enrollment_token.issue', 'allowed')
                """)
                .setParameter("admin_id", authenticatedAdminId)
                .setParameter("token_id", tokenId)
                .setParameter("group_id", deviceGroupId)
                .executeUpdate();
        if (audited != 1) {
            throw new AccessDeniedException("Enrollment token audit was not committed");
        }
        return tokenId;
    }

    /**
     * The caller must own the exact locked development scope. Recheck its
     * live tuple and DB-clock window at INSERT; V31 requires the receipt at
     * commit and produces the audit in the same transaction. Never retry
     * automatically or fall back to the legacy issuer on denial.
     */
    @Override
    @Transactional(propagation = Propagation.MANDATORY)
    public UUID insertApprovedDevelopment(
            DevelopmentEnrollmentApproval.IssueTokenApproval approval, byte[] verifier) {
        Objects.requireNonNull(approval);
        if (verifier == null || verifier.length != 32 || approval.lifetimeSeconds() != 300
                || approval.noticeVersion() < 1) {
            throw developmentDenied();
        }
        var baseline = approval.baseline();
        var rows = entityManager.createNativeQuery("""
                WITH observed AS MATERIALIZED (SELECT clock_timestamp() AS at)
                INSERT INTO enrollment_tokens
                    (token_sha256, group_id, policy_notice_version, expires_at,
                     created_by, created_at, development_approval_id)
                SELECT :digest, :group, :notice, observed.at + INTERVAL '300 seconds',
                       :actor, observed.at, :approval
                FROM observed
                WHERE observed.at >= to_timestamp(:start)
                  AND observed.at < to_timestamp(:end)
                  AND observed.at >= to_timestamp(:baselineStart)
                  AND observed.at + INTERVAL '300 seconds' <= to_timestamp(:baselineEnd)
                  AND EXISTS (
                    SELECT 1 FROM users u
                    JOIN user_role_scopes s ON s.user_id=u.id
                    JOIN roles r ON r.id=s.role_id
                    JOIN device_groups g ON g.id=s.device_group_id
                    WHERE u.id=:actor AND g.id=:group
                      AND u.disabled_at IS NULL AND u.session_version=:session
                      AND u.normalized_login<>'local-test-admin'
                      AND g.name<>'local-test-devices'
                      AND r.code='owner_security_admin'
                      AND NOT EXISTS (
                        SELECT 1 FROM user_role_scopes other
                        WHERE (other.user_id=u.id OR other.device_group_id=g.id)
                          AND (other.user_id<>u.id OR other.device_group_id<>g.id
                               OR other.role_id<>s.role_id)
                      )
                      AND NOT EXISTS (
                        SELECT 1 FROM user_data_grants dg
                        WHERE (dg.user_id=u.id OR dg.device_group_id=g.id)
                          AND dg.revoked_at IS NULL
                      )
                      AND NOT EXISTS (SELECT 1 FROM devices d WHERE d.group_id=g.id)
                      AND NOT EXISTS (
                        SELECT 1 FROM enrollment_tokens t
                        WHERE t.group_id=g.id OR t.created_by=u.id
                      )
                  )
                ON CONFLICT (development_approval_id) DO NOTHING
                RETURNING id
                """).setParameter("digest", verifier)
                .setParameter("group", baseline.group()).setParameter("actor", baseline.admin())
                .setParameter("notice", approval.noticeVersion()).setParameter("approval", approval.approvalId())
                .setParameter("session", baseline.sessionVersion())
                .setParameter("start", approval.notBefore()).setParameter("end", approval.expires())
                .setParameter("baselineStart", baseline.notBefore()).setParameter("baselineEnd", baseline.expires())
                .getResultList();
        if (rows.size() != 1) throw developmentDenied();
        UUID tokenId = (UUID) rows.getFirst();
        int consumed = entityManager.createNativeQuery("""
                INSERT INTO development_enrollment_issue_receipts
                    (approval_id,token_id,server_uid,admin_id,group_id,session_version,
                     notice_version,lifetime_seconds,baseline_not_before,baseline_expires,
                     action_not_before,action_expires)
                VALUES (:approval,:token,:uid,:actor,:group,:session,:notice,300,
                        to_timestamp(:baselineStart),to_timestamp(:baselineEnd),
                        to_timestamp(:start),to_timestamp(:end))
                """).setParameter("approval", approval.approvalId()).setParameter("token", tokenId)
                .setParameter("uid", baseline.uid()).setParameter("actor", baseline.admin())
                .setParameter("group", baseline.group()).setParameter("session", baseline.sessionVersion())
                .setParameter("notice", approval.noticeVersion())
                .setParameter("baselineStart", baseline.notBefore()).setParameter("baselineEnd", baseline.expires())
                .setParameter("start", approval.notBefore()).setParameter("end", approval.expires())
                .executeUpdate();
        if (consumed != 1) throw developmentDenied();
        return tokenId;
    }

    private static AccessDeniedException developmentDenied() {
        return new AccessDeniedException("Development enrollment scope not ready");
    }
}
