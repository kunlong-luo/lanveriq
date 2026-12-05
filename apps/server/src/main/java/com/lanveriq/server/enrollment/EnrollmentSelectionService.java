package com.lanveriq.server.enrollment;

import com.lanveriq.server.security.AdminPrincipal;
import io.swagger.v3.oas.annotations.media.Schema;
import jakarta.persistence.EntityManager;
import java.time.Duration;
import java.util.List;
import java.util.UUID;
import org.springframework.security.access.AccessDeniedException;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Isolation;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.transaction.support.TransactionSynchronizationManager;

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

    /**
     * Read-only baseline for a future independently approved development
     * enrollment session. The expected IDs must come from that approval,
     * not an arbitrary browser selection. This is an observation at one
     * SQL snapshot, NOT a grant, reservation, or write authorization.
     * No HTTP adapter currently calls it. All later actions must independently
     * validate the approved scope, session expiry and resource custody.
     */
    @Transactional(readOnly = true)
    public void requireEmptyDevelopmentScope(UUID expectedAdmin, UUID expectedGroup) {
        var auth = SecurityContextHolder.getContext().getAuthentication();
        if (expectedAdmin == null || expectedGroup == null || auth == null
                || !auth.isAuthenticated()
                || !(auth.getPrincipal() instanceof AdminPrincipal admin)
                || !admin.isEnabled() || !expectedAdmin.equals(admin.userId())) {
            throw new AccessDeniedException("Development enrollment scope not ready");
        }
        // One statement, no writes, no returned identifiers or credential data.
        // Empty means no device of ANY state and no token, even expired/used.
        // Reject other actors or roles on the group and other grants of this
        // actor. Never treat the old owner-test group as a fresh session.
        Object ready = manager.createNativeQuery("""
                SELECT EXISTS (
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
                """).setParameter("actor", expectedAdmin)
                .setParameter("group", expectedGroup)
                .setParameter("session", admin.sessionVersion())
                .getSingleResult();
        if (!Boolean.TRUE.equals(ready)) {
            throw new AccessDeniedException("Development enrollment scope not ready");
        }
    }

    /**
     * Connect independent, bounded root approval to the existing empty-scope
     * database observation. The file is reread after the SQL query, so a
     * removed, replaced or expired approval denies the baseline. Still no
     * write authorization, reservation or HTTP endpoint.
     */
    @Transactional(readOnly = true)
    public void requireApprovedDevelopmentBaseline() {
        var approval = DevelopmentEnrollmentApproval.current().orElseThrow(() ->
                new AccessDeniedException("Development enrollment scope not ready"));
        var auth = SecurityContextHolder.getContext().getAuthentication();
        if (auth == null || !(auth.getPrincipal() instanceof AdminPrincipal admin)
                || admin.sessionVersion() != approval.sessionVersion()) {
            throw new AccessDeniedException("Development enrollment scope not ready");
        }
        requireEmptyDevelopmentScope(approval.admin(), approval.group());
        if (DevelopmentEnrollmentApproval.current().filter(approval::equals).isEmpty()) {
            throw new AccessDeniedException("Development enrollment scope not ready");
        }
    }

    /**
     * Read-only preparation, not issuance or approval publication. The same
     * independently pinned DB runtime, baseline, authenticated actor and empty
     * group must be observed again before consuming the prepared verifier.
     */
    DevelopmentEnrollmentApproval.Baseline requireDevelopmentIssuePreparation(UUID group) {
        if (!TransactionSynchronizationManager.isActualTransactionActive()
                || !TransactionSynchronizationManager.isCurrentTransactionReadOnly()) {
            throw closeDenied();
        }
        var baseline=DevelopmentEnrollmentApproval.current().orElseThrow(EnrollmentSelectionService::closeDenied);
        if (!baseline.group().equals(group)) throw closeDenied();
        requireApprovedDevelopmentRuntime();
        requireApprovedDevelopmentBaseline();
        if (DevelopmentEnrollmentApproval.current().filter(baseline::equals).isEmpty()
                || !Boolean.TRUE.equals(manager.createNativeQuery("""
                    SELECT clock_timestamp()>=to_timestamp(:start)
                       AND clock_timestamp()+interval '300 seconds'<to_timestamp(:end)
                    """).setParameter("start",baseline.notBefore())
                    .setParameter("end",baseline.expires()).getSingleResult())) throw closeDenied();
        requireApprovedDevelopmentRuntime();
        return baseline;
    }

    /**
     * Internal first-issue precondition. Join the caller's existing writable
     * READ COMMITTED transaction; never create a short-lived reservation.
     * Parent row locks conflict with foreign-key key-share locks for new
     * dependent rows. Lock existing grants too (including revoked data grants,
     * which might otherwise be reactivated without changing their FK).
     * Reuse the original exact empty-scope predicate AFTER acquiring the locks,
     * in a fresh statement snapshot. Locks survive until the outer transaction
     * completes. This is not durable action consumption or host isolation.
     */
    @Transactional(propagation = Propagation.MANDATORY)
    public void requireLockedEmptyDevelopmentScope(UUID expectedAdmin, UUID expectedGroup) {
        if (!TransactionSynchronizationManager.isActualTransactionActive()
                || TransactionSynchronizationManager.isCurrentTransactionReadOnly()) {
            throw new AccessDeniedException("Development enrollment scope not ready");
        }
        Object transactionReady = manager.createNativeQuery("""
                SELECT current_setting('transaction_isolation')='read committed'
                   AND current_setting('transaction_read_only')='off'
                """).getSingleResult();
        if (!Boolean.TRUE.equals(transactionReady)) {
            throw new AccessDeniedException("Development enrollment scope not ready");
        }
        // Reject arbitrary or already-invalid scopes before acquiring locks.
        requireEmptyDevelopmentScope(expectedAdmin, expectedGroup);
        // A fixed parent-lock order, then the existing owner grant and data
        // grants. The final query must be a separate statement after any wait.
        var actors = manager.createNativeQuery("""
                SELECT id FROM users WHERE id=:actor FOR UPDATE
                """).setParameter("actor", expectedAdmin).getResultList();
        var groups = manager.createNativeQuery("""
                SELECT id FROM device_groups WHERE id=:group
                FOR UPDATE /* PF01 locked development group */
                """).setParameter("group", expectedGroup).getResultList();
        if (actors.size() != 1 || groups.size() != 1) {
            throw new AccessDeniedException("Development enrollment scope not ready");
        }
        var grants = manager.createNativeQuery("""
                SELECT s.user_id FROM user_role_scopes s JOIN roles r ON r.id=s.role_id
                WHERE s.user_id=:actor AND s.device_group_id=:group
                  AND r.code='owner_security_admin'
                FOR SHARE OF s,r
                """).setParameter("actor", expectedAdmin).setParameter("group", expectedGroup)
                .getResultList();
        if (grants.size() != 1) {
            throw new AccessDeniedException("Development enrollment scope not ready");
        }
        manager.createNativeQuery("""
                SELECT user_id FROM user_data_grants
                WHERE user_id=:actor OR device_group_id=:group
                ORDER BY user_id,device_group_id,classification
                FOR UPDATE
                """).setParameter("actor", expectedAdmin).setParameter("group", expectedGroup)
                .getResultList();
        requireEmptyDevelopmentScope(expectedAdmin, expectedGroup);
    }

    /**
     * Connect the independently managed issue record to the locked first-issue
     * precondition. Derive the actor and session from authentication, and
     * reobserve the exact action after any lock wait. The dedicated internal
     * issue transaction spends it through V31; no HTTP adapter is mounted.
     */
    @Transactional(propagation = Propagation.MANDATORY)
    DevelopmentEnrollmentApproval.IssueTokenApproval requireLockedIssueTokenScope(
            UUID group, long notice, Duration lifetime) {
        var auth = SecurityContextHolder.getContext().getAuthentication();
        if (auth == null || !auth.isAuthenticated()
                || !(auth.getPrincipal() instanceof AdminPrincipal admin) || !admin.isEnabled()) {
            throw new AccessDeniedException("Development enrollment scope not ready");
        }
        var approval = DevelopmentEnrollmentApproval.currentIssueToken(
                admin.userId(), group, admin.sessionVersion(), notice, lifetime).orElseThrow(() ->
                new AccessDeniedException("Development enrollment scope not ready"));
        applyDevelopmentIssueBudget(approval);
        requireApprovedDevelopmentRuntime();
        requireLockedEmptyDevelopmentScope(approval.baseline().admin(), approval.baseline().group());
        requireDevelopmentIssueWindow(approval);
        var reobserved = DevelopmentEnrollmentApproval.currentIssueToken(
                admin.userId(), group, admin.sessionVersion(), notice, lifetime)
                .filter(approval::equals).orElseThrow(() ->
                        new AccessDeniedException("Development enrollment scope not ready"));
        requireApprovedDevelopmentRuntime();
        requireDevelopmentIssueWindow(reobserved);
        return reobserved;
    }

    /**
     * Limit only the approved development issue transaction. The fixed caps are
     * conservative development ceilings, not a global database tuning policy.
     * The database clock includes the time already spent in the outer
     * transaction. Existing stricter nonzero settings are never widened.
     * This helper establishes no approval or business write permission.
     */
    @Transactional(propagation = Propagation.MANDATORY)
    void applyDevelopmentIssueBudget(DevelopmentEnrollmentApproval.IssueTokenApproval approval) {
        if (!TransactionSynchronizationManager.isActualTransactionActive()
                || TransactionSynchronizationManager.isCurrentTransactionReadOnly()) {
            throw new AccessDeniedException("Development enrollment scope not ready");
        }
        applyDevelopmentWriteBudget(Math.max(approval.notBefore(), approval.baseline().notBefore()),
                Math.min(approval.expires(), approval.baseline().expires()-approval.lifetimeSeconds()));
    }

    @Transactional(propagation = Propagation.MANDATORY)
    void applyDevelopmentPairBudget(DevelopmentEnrollmentApproval.PairApproval approval) {
        applyDevelopmentWriteBudget(approval.notBefore(), Math.min(approval.expires(), approval.baseline().expires()));
    }

    @Transactional(propagation = Propagation.MANDATORY)
    void applyDevelopmentLifecycleBudget(DevelopmentEnrollmentApproval.LifecycleApproval approval) {
        applyDevelopmentWriteBudget(approval.notBefore(),Math.min(approval.expires(),approval.baseline().expires()));
    }

    /**
     * Root-authorized terminal closure, not an ordinary admin revocation.
     * No HTTP mapping. Never requires renewing an expired baseline.
     */
    @Transactional(propagation=Propagation.REQUIRES_NEW,isolation=Isolation.READ_COMMITTED)
    public void closeApprovedDevelopment(DevelopmentEnrollmentApproval.CloseApproval expected,String expectedRuntimeRole) {
        if (expected==null) throw closeDenied();
        UUID issue=expected.issueApprovalId();
        var a=DevelopmentEnrollmentApproval.currentClose(issue).filter(expected::equals)
                .orElseThrow(EnrollmentSelectionService::closeDenied);
        requireFreshDevelopmentIssueTimer();
        applyDevelopmentWriteBudget(a.notBefore(),a.expires());
        if (expectedRuntimeRole==null || expectedRuntimeRole.isBlank()) throw closeDenied();
        requireRestrictedDevelopmentRuntime(expectedRuntimeRole);
        requireActiveDevelopmentRowSecurity();
        requireTrustedDevelopmentAuthority();
        lockDevelopmentClose(a);
        if (DevelopmentEnrollmentApproval.currentClose(issue).filter(a::equals).isEmpty()) throw closeDenied();
        requireRestrictedDevelopmentRuntime(expectedRuntimeRole);
        requireActiveDevelopmentRowSecurity();
        requireTrustedDevelopmentAuthority();
        requireDevelopmentWindow(a.notBefore(),a.expires());
        commitDevelopmentClose(a);
    }

    @Transactional(propagation=Propagation.MANDATORY)
    void applyDevelopmentCloseBudget(DevelopmentEnrollmentApproval.CloseApproval a) {
        applyDevelopmentWriteBudget(a.notBefore(),a.expires());
    }

    @Transactional(propagation=Propagation.MANDATORY)
    void lockDevelopmentClose(DevelopmentEnrollmentApproval.CloseApproval a) {
        var b=a.baseline();
        if (!Boolean.TRUE.equals(manager.createNativeQuery("""
                SELECT EXISTS (SELECT 1 FROM development_enrollment_issue_receipts i
                 WHERE i.approval_id=:issue AND i.token_id=:token AND i.server_uid=:uid
                   AND i.admin_id=:actor AND i.group_id=:group AND i.session_version=:session
                   AND i.baseline_not_before=to_timestamp(:baseStart) AND i.baseline_expires=to_timestamp(:baseEnd))
                """).setParameter("issue",a.issueApprovalId()).setParameter("token",a.tokenId())
                .setParameter("uid",b.uid()).setParameter("actor",b.admin()).setParameter("group",b.group())
                .setParameter("session",b.sessionVersion()).setParameter("baseStart",b.notBefore())
                .setParameter("baseEnd",b.expires()).getSingleResult())
                || !Boolean.TRUE.equals(manager.createNativeQuery("""
                    SELECT pf01_lock_close_scope(:issue,:token)
                    """).setParameter("issue",a.issueApprovalId()).setParameter("token",a.tokenId()).getSingleResult()))
            throw closeDenied();
    }

    @Transactional(propagation=Propagation.MANDATORY)
    void commitDevelopmentClose(DevelopmentEnrollmentApproval.CloseApproval a) {
        lockDevelopmentClose(a);
        requireDevelopmentWindow(a.notBefore(),a.expires());
        if (manager.createNativeQuery("""
                INSERT INTO development_enrollment_close_receipts(approval_id,issue_approval_id,token_id,
                  pair_approval_id,device_id,credential_id,fingerprint,action_not_before,action_expires)
                VALUES(:approval,:issue,:token,CAST(NULLIF(:pair,'-') AS uuid),CAST(NULLIF(:device,'-') AS uuid),
                  CAST(NULLIF(:credential,'-') AS uuid),NULLIF(:fingerprint,'-'),to_timestamp(:start),to_timestamp(:end))
                """).setParameter("approval",a.approvalId()).setParameter("issue",a.issueApprovalId())
                .setParameter("token",a.tokenId()).setParameter("pair",a.pairApprovalId()==null?"-":a.pairApprovalId().toString())
                .setParameter("device",a.deviceId()==null?"-":a.deviceId().toString())
                .setParameter("credential",a.credentialId()==null?"-":a.credentialId().toString())
                .setParameter("fingerprint",a.fingerprint()).setParameter("start",a.notBefore())
                .setParameter("end",a.expires()).executeUpdate()!=1) throw closeDenied();
    }

    private static AccessDeniedException closeDenied() {
        return new AccessDeniedException("Development enrollment closure not authorized");
    }

    private void applyDevelopmentWriteBudget(long notBefore, long deadline) {
        long remaining = requireDevelopmentWindow(notBefore, deadline);
        Object[] settings = (Object[]) manager.createNativeQuery("""
                SELECT CAST(ceil(extract(epoch FROM
                           (clock_timestamp()-transaction_timestamp()))*1000) AS bigint),
                       (SELECT CAST(setting AS bigint) FROM pg_settings WHERE name='lock_timeout'),
                       (SELECT CAST(setting AS bigint) FROM pg_settings WHERE name='statement_timeout'),
                       (SELECT CAST(setting AS bigint) FROM pg_settings WHERE name='transaction_timeout')
                """).getSingleResult();
        long elapsed = Math.max(0, ((Number) settings[0]).longValue());
        long previousTransaction = ((Number) settings[3]).longValue();
        long transaction = Math.min(remaining, 10_000L - elapsed);
        if (transaction <= 0) {
            throw new AccessDeniedException("Development enrollment scope not ready");
        }
        // PostgreSQL 18.7's assign_transaction_timeout only starts an
        // inactive timer. Changing an already positive setting to a smaller
        // positive value does NOT rearm the existing timer. Never disable
        // that timer to reset it: its actual start is not observable here.
        // Keep an already bounded timer or refuse a longer/unknown deadline.
        if (previousTransaction > 0) {
            if (previousTransaction > transaction) {
                throw new AccessDeniedException("Development enrollment scope not ready");
            }
            transaction = previousTransaction;
        }
        long statement = capTimeout(Math.min(5_000L, transaction), ((Number) settings[2]).longValue());
        long lock = capTimeout(Math.min(2_000L, statement), ((Number) settings[1]).longValue());
        manager.createNativeQuery("""
                SELECT set_config('lock_timeout',:lock,true),
                       set_config('statement_timeout',:statement,true),
                       set_config('transaction_timeout',:transaction,true)
                """).setParameter("lock", lock + "ms")
                .setParameter("statement", statement + "ms")
                .setParameter("transaction", transaction + "ms").getSingleResult();
        requireDevelopmentWindow(notBefore, deadline);
    }

    /**
     * The dedicated write transaction must start from an unarmed timer.
     * A positive GUC alone cannot establish an earlier timer's provenance;
     * refuse it rather than reset it. The existing budget helper then arms
     * the timer from zero and preserves the other stricter limits.
     */
    @Transactional(propagation = Propagation.MANDATORY)
    void requireFreshDevelopmentIssueTimer() {
        if (!TransactionSynchronizationManager.isActualTransactionActive()
                || TransactionSynchronizationManager.isCurrentTransactionReadOnly()
                || !Boolean.TRUE.equals(manager.createNativeQuery("""
                    SELECT current_setting('transaction_isolation')='read committed'
                       AND current_setting('transaction_read_only')='off'
                       AND (SELECT CAST(setting AS bigint) FROM pg_settings
                            WHERE name='transaction_timeout')=0
                    """).getSingleResult())) {
            throw new AccessDeniedException("Development enrollment scope not ready");
        }
    }

    /**
     * Observe the actual login and effective privileges on the same
     * transaction connection, not just the configured datasource username.
     * This is a denial guard, not a grant or a complete production ACL audit.
     * Closure may outlive the independent transport record; it still requires
     * an unprivileged direct login and the separate closure approval.
     */
    @Transactional(propagation = Propagation.MANDATORY)
    void requireRestrictedDevelopmentRuntime(String expectedRole) {
        if (!TransactionSynchronizationManager.isActualTransactionActive()
                || !Boolean.TRUE.equals(manager.createNativeQuery("""
                    SELECT current_user=session_user
                       AND (CAST(:role AS text) IS NULL OR current_user=CAST(:role AS text))
                       AND current_user NOT IN ('lanveriq','postgres')
                       AND EXISTS (
                           SELECT 1 FROM pg_roles r WHERE r.rolname=current_user
                             AND r.rolcanlogin AND NOT r.rolsuper AND NOT r.rolcreaterole
                             AND NOT r.rolcreatedb AND NOT r.rolreplication AND NOT r.rolbypassrls
                             AND NOT EXISTS (SELECT 1 FROM pg_auth_members m WHERE m.member=r.oid)
                             AND NOT EXISTS (SELECT 1 FROM pg_database d
                                  WHERE d.datname=current_database() AND d.datdba=r.oid)
                             AND NOT EXISTS (SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
                                  WHERE n.nspname='public' AND c.relowner=r.oid)
                             AND NOT EXISTS (SELECT 1 FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
                                  WHERE n.nspname='public' AND p.proowner=r.oid)
                       )
                       AND NOT has_database_privilege(current_database(),'CREATE')
                       AND NOT has_schema_privilege('public','CREATE')
                       AND NOT EXISTS (
                           SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
                           WHERE n.nspname='public' AND c.relname IN (
                               'development_enrollment_approval_claims','development_enrollment_issue_receipts',
                               'development_enrollment_pair_receipts','development_enrollment_lifecycle_receipts',
                               'development_enrollment_close_receipts','admin_access_log','admin_auth_log')
                             AND (has_table_privilege(c.oid,'UPDATE,DELETE,TRUNCATE,TRIGGER')
                                  OR has_any_column_privilege(c.oid,'UPDATE'))
                       )
                    """).setParameter("role",expectedRole).getSingleResult())) {
            throw new AccessDeniedException("Development enrollment runtime not authorized");
        }
    }

    /**
     * Necessary catalog gate only: active RLS does not prove that its policies
     * are correct. Do not deploy independent mode until exact policy predicates,
     * direct SQL denials and ordinary-role compatibility have been verified.
     */
    void requireActiveDevelopmentRowSecurity() {
        if (!TransactionSynchronizationManager.isActualTransactionActive()
                || !Boolean.TRUE.equals(manager.createNativeQuery("""
                    SELECT count(*)=16
                       AND bool_and(pg_catalog.row_security_active(c.oid::regclass))
                       AND current_setting('row_security')='on'
                    FROM pg_catalog.pg_class c
                    JOIN pg_catalog.pg_namespace n ON n.oid=c.relnamespace
                    WHERE n.nspname='public' AND c.relkind IN ('r','p')
                      AND c.relname IN ('users','roles','device_groups','user_role_scopes','user_data_grants',
                        'enrollment_tokens','devices','device_enrollment_csrs','device_credentials',
                        'development_enrollment_approval_claims','development_enrollment_issue_receipts',
                        'development_enrollment_pair_receipts','development_enrollment_lifecycle_receipts',
                        'development_enrollment_close_receipts','admin_access_log','admin_auth_log')
                    """).getSingleResult())) {
            throw new AccessDeniedException("Development enrollment row security not ready");
        }
        requireDevelopmentLockOnlyScope();
        requireDevelopmentBusinessMutationPrivileges();
        requireDevelopmentHistoryMutationPrivileges();
    }

    /**
     * History is append-only even when a caller can execute SQL directly.
     * Limit INSERT to the exact V31-V34 repository/trigger columns; clocks
     * assigned inside receipt triggers and audit identity defaults must not
     * be independently writable. This is an ACL ceiling, NOT authorization
     * to fabricate an otherwise well-shaped claim, receipt or audit event.
     */
    void requireDevelopmentHistoryMutationPrivileges() {
        if (!TransactionSynchronizationManager.isActualTransactionActive()
                || !Boolean.TRUE.equals(manager.createNativeQuery("""
                    SELECT count(*)=7 AND bool_and(
                        NOT pg_catalog.has_table_privilege(c.oid,'UPDATE,DELETE,TRUNCATE,TRIGGER')
                        AND NOT pg_catalog.has_any_column_privilege(c.oid,'UPDATE')
                        AND NOT EXISTS (
                            SELECT 1 FROM pg_catalog.pg_attribute a
                            WHERE a.attrelid=c.oid AND a.attnum>0 AND NOT a.attisdropped
                              AND pg_catalog.has_column_privilege(c.oid,a.attnum,'INSERT')
                              AND NOT (a.attname=ANY(allowed.insert_columns))
                        ))
                    FROM (VALUES
                        ('development_enrollment_approval_claims',ARRAY['approval_id','action']),
                        ('development_enrollment_issue_receipts',
                         ARRAY['approval_id','token_id','server_uid','admin_id','group_id','session_version',
                               'notice_version','lifetime_seconds','baseline_not_before','baseline_expires',
                               'action_not_before','action_expires']),
                        ('development_enrollment_pair_receipts',
                         ARRAY['approval_id','issue_approval_id','token_id','device_id','csr_sha256','spki_sha256',
                               'action_not_before','action_expires']),
                        ('development_enrollment_lifecycle_receipts',
                         ARRAY['approval_id','action','parent_approval_id','pair_approval_id','device_id',
                               'csr_sha256','spki_sha256','credential_id','fingerprint','issuer_id',
                               'serial_number','issued_at','expires_at','action_not_before','action_expires']),
                        ('development_enrollment_close_receipts',
                         ARRAY['approval_id','issue_approval_id','token_id','pair_approval_id','device_id',
                               'credential_id','fingerprint','action_not_before','action_expires']),
                        ('admin_access_log',
                         ARRAY['principal_id','resource_id','device_group_id','action','outcome','recorded_at']),
                        ('admin_auth_log',ARRAY['principal_id','action','outcome'])
                    ) AS allowed(table_name,insert_columns)
                    JOIN pg_catalog.pg_namespace n ON n.nspname='public'
                    JOIN pg_catalog.pg_class c ON c.relnamespace=n.oid
                      AND c.relname=allowed.table_name AND c.relkind IN ('r','p')
                    """).getSingleResult())) {
            throw new AccessDeniedException("Development enrollment history mutation privileges not ready");
        }
    }

    /**
     * Bound the effective INSERT/UPDATE column surface of the four mutable
     * enrollment business relations. This is independent of the row policies:
     * even a correct row predicate must not allow unrelated metadata writes.
     * The allowlist covers the V31-V34 repository/trigger write columns only.
     * It is a ceiling, not a grant or proof that required permissions exist.
     */
    void requireDevelopmentBusinessMutationPrivileges() {
        if (!TransactionSynchronizationManager.isActualTransactionActive()
                || !Boolean.TRUE.equals(manager.createNativeQuery("""
                    SELECT count(*)=4 AND bool_and(
                        NOT pg_catalog.has_table_privilege(c.oid,'DELETE,TRUNCATE,TRIGGER')
                        AND NOT EXISTS (
                            SELECT 1 FROM pg_catalog.pg_attribute a
                            WHERE a.attrelid=c.oid AND a.attnum>0 AND NOT a.attisdropped
                              AND (
                                  (pg_catalog.has_column_privilege(c.oid,a.attnum,'INSERT')
                                    AND NOT (a.attname=ANY(allowed.insert_columns)))
                                  OR
                                  (pg_catalog.has_column_privilege(c.oid,a.attnum,'UPDATE')
                                    AND NOT (a.attname=ANY(allowed.update_columns)))
                              )
                        ))
                    FROM (VALUES
                        ('enrollment_tokens',
                         ARRAY['token_sha256','group_id','policy_notice_version','expires_at','created_by','created_at','development_approval_id'],
                         ARRAY['consumed_at']),
                        ('devices',
                         ARRAY['group_id','enrollment_state','created_at','development_pair_approval_id'],
                         ARRAY['enrollment_state','enrolled_at','revoked_at']),
                        ('device_enrollment_csrs',
                         ARRAY['device_id','csr_pem_public','csr_sha256_digest','csr_spki_digest','requested_at','pending_expires_at'],
                         ARRAY['reviewed_by','reviewed_at']),
                        ('device_credentials',
                         ARRAY['id','device_id','client_cert_sha256_fingerprint','issuer_id','serial_number','csr_spki_digest','status','issued_at','expires_at'],
                         ARRAY['status','revoked_at'])
                    ) AS allowed(table_name,insert_columns,update_columns)
                    JOIN pg_catalog.pg_namespace n ON n.nspname='public'
                    JOIN pg_catalog.pg_class c ON c.relnamespace=n.oid
                      AND c.relname=allowed.table_name AND c.relkind IN ('r','p')
                    """).getSingleResult())) {
            throw new AccessDeniedException("Development enrollment business mutation privileges not ready");
        }
    }

    /**
     * PostgreSQL row locks require UPDATE privilege, but that must not permit
     * an actual mutation of shared roles or the approved parent/grant rows.
     * Require a directly role-bound restrictive UPDATE policy with a constant
     * false WITH CHECK on each lock-only table, in addition to active RLS.
     * This is a necessary catalog condition, not a complete policy audit:
     * it does not establish the correctness of the readable/lockable scope.
     */
    void requireDevelopmentLockOnlyScope() {
        if (!TransactionSynchronizationManager.isActualTransactionActive()
                || !Boolean.TRUE.equals(manager.createNativeQuery("""
                    SELECT count(*)=5 AND bool_and(
                        pg_catalog.row_security_active(c.oid::regclass)
                        AND NOT pg_catalog.has_table_privilege(c.oid,'INSERT,DELETE,TRUNCATE,TRIGGER')
                        AND NOT pg_catalog.has_any_column_privilege(c.oid,'INSERT')
                        AND EXISTS (
                            SELECT 1 FROM pg_catalog.pg_policy p
                            WHERE p.polrelid=c.oid AND p.polcmd='w' AND NOT p.polpermissive
                              AND p.polroles=ARRAY[(SELECT oid FROM pg_catalog.pg_roles WHERE rolname=current_user)]
                              AND pg_catalog.pg_get_expr(p.polwithcheck,p.polrelid)='false'
                        ))
                       AND current_setting('row_security')='on'
                    FROM pg_catalog.pg_class c
                    JOIN pg_catalog.pg_namespace n ON n.oid=c.relnamespace
                    WHERE n.nspname='public' AND c.relkind IN ('r','p')
                      AND c.relname IN ('users','roles','device_groups','user_role_scopes','user_data_grants')
                    """).getSingleResult())) {
            throw new AccessDeniedException("Development enrollment lock-only scope not ready");
        }
    }

    /** V34-only or unprovisioned authority must never mount a trusted write. */
    void requireTrustedDevelopmentAuthority() {
        if (!TransactionSynchronizationManager.isActualTransactionActive()
                || !Boolean.TRUE.equals(manager.createNativeQuery("""
                    SELECT EXISTS (
                        SELECT 1 FROM pg_catalog.pg_proc p
                        JOIN pg_catalog.pg_namespace n ON n.oid=p.pronamespace
                        WHERE n.nspname='pf01_authority' AND p.proname='ready'
                          AND p.pronargs=0
                          AND pg_catalog.has_schema_privilege(n.oid,'USAGE')
                          AND pg_catalog.has_function_privilege(p.oid,'EXECUTE')
                    )
                    """).getSingleResult())
                || !Boolean.TRUE.equals(manager.createNativeQuery(
                    "SELECT pf01_authority.ready()").getSingleResult())) {
            throw new AccessDeniedException("Independent development approval authority not ready");
        }
    }

    void requireApprovedDevelopmentRuntime() {
        requireRestrictedDevelopmentRuntime(DevelopmentEnrollmentHttpMode.approvedRuntimeRole());
        requireActiveDevelopmentRowSecurity();
        requireTrustedDevelopmentAuthority();
    }

    /** Independent console precondition, before authentication or session lookup. */
    @Transactional(readOnly = true)
    public void requireApprovedDevelopmentConsoleRuntime() {
        requireApprovedDevelopmentRuntime();
    }

    private static long capTimeout(long cap, long existing) {
        return existing > 0 ? Math.min(cap, existing) : cap;
    }

    /**
     * Check both action expiry and the latest possible issuance time (so a
     * full token lifetime still fits the baseline), using PostgreSQL wall
     * time rather than the transaction-start clock or truncated Java seconds.
     * The eventual token INSERT must independently enforce actual expiry.
     */
    long requireDevelopmentIssueWindow(DevelopmentEnrollmentApproval.IssueTokenApproval approval) {
        if (!TransactionSynchronizationManager.isActualTransactionActive()) {
            throw new AccessDeniedException("Development enrollment scope not ready");
        }
        return requireDevelopmentWindow(Math.max(approval.notBefore(), approval.baseline().notBefore()),
                Math.min(approval.expires(), approval.baseline().expires()-approval.lifetimeSeconds()));
    }

    long requireDevelopmentWindow(long notBefore, long deadline) {
        if (!TransactionSynchronizationManager.isActualTransactionActive()
                || TransactionSynchronizationManager.isCurrentTransactionReadOnly()) {
            throw new AccessDeniedException("Development enrollment scope not ready");
        }
        Number remaining = (Number) manager.createNativeQuery("""
                WITH observed AS MATERIALIZED (SELECT clock_timestamp() AS now)
                SELECT CASE WHEN now >= to_timestamp(:notBefore)
                    THEN CAST(floor(extract(epoch FROM (to_timestamp(:deadline)-now))*1000) AS bigint)
                    ELSE 0 END FROM observed
                """).setParameter("notBefore", notBefore)
                .setParameter("deadline", deadline).getSingleResult();
        if (remaining.longValue() <= 0) {
            throw new AccessDeniedException("Development enrollment scope not ready");
        }
        return remaining.longValue();
    }

    @Transactional(readOnly=true)
    public Selection developmentPage(UUID groupsAfter,UUID pendingAfter) {
        if (groupsAfter!=null || pendingAfter!=null) throw new IllegalArgumentException("Development selection has one scope");
        var a=DevelopmentEnrollmentApproval.current().orElseThrow(EnrollmentSelectionService::closeDenied);
        requireApprovedDevelopmentRuntime();
        var auth=SecurityContextHolder.getContext().getAuthentication();
        if (auth==null || !auth.isAuthenticated() || !(auth.getPrincipal() instanceof AdminPrincipal admin)
                || !admin.isEnabled() || !a.admin().equals(admin.userId()) || a.sessionVersion()!=admin.sessionVersion())
            throw closeDenied();
        var rows=manager.createNativeQuery("""
                SELECT g.id,g.name,d.id
                FROM device_groups g JOIN users u ON u.id=:actor
                JOIN user_role_scopes s ON s.user_id=u.id AND s.device_group_id=g.id
                JOIN roles r ON r.id=s.role_id
                LEFT JOIN development_enrollment_issue_receipts i ON i.admin_id=u.id AND i.group_id=g.id
                LEFT JOIN development_enrollment_pair_receipts p ON p.issue_approval_id=i.approval_id
                LEFT JOIN devices d ON d.id=p.device_id AND d.group_id=g.id AND d.development_pair_approval_id=p.approval_id
                  AND d.enrollment_state='pending_certificate' AND d.revoked_at IS NULL
                  AND EXISTS (SELECT 1 FROM device_enrollment_csrs c WHERE c.device_id=d.id AND c.pending_expires_at>clock_timestamp())
                  AND NOT EXISTS (SELECT 1 FROM device_credentials c WHERE c.device_id=d.id)
                WHERE g.id=:group AND u.disabled_at IS NULL AND u.session_version=:session
                  AND u.normalized_login<>'local-test-admin' AND g.name<>'local-test-devices'
                  AND r.code='owner_security_admin'
                  AND NOT EXISTS (SELECT 1 FROM user_role_scopes x WHERE (x.user_id=u.id OR x.device_group_id=g.id)
                      AND (x.user_id<>u.id OR x.device_group_id<>g.id OR x.role_id<>s.role_id))
                  AND NOT EXISTS (SELECT 1 FROM user_data_grants x WHERE (x.user_id=u.id OR x.device_group_id=g.id) AND x.revoked_at IS NULL)
                  AND NOT EXISTS (SELECT 1 FROM enrollment_tokens t WHERE (t.group_id=g.id OR t.created_by=u.id)
                        AND t.id IS DISTINCT FROM i.token_id)
                  AND NOT EXISTS (SELECT 1 FROM devices x WHERE x.group_id=g.id AND x.id IS DISTINCT FROM p.device_id)
                  AND (i.approval_id IS NULL OR (i.server_uid=:uid AND i.session_version=:session
                        AND i.baseline_not_before=to_timestamp(:start) AND i.baseline_expires=to_timestamp(:end)
                        AND NOT EXISTS (SELECT 1 FROM development_enrollment_close_receipts c WHERE c.issue_approval_id=i.approval_id)))
                """).setParameter("actor",a.admin()).setParameter("group",a.group()).setParameter("session",a.sessionVersion())
                .setParameter("uid",a.uid()).setParameter("start",a.notBefore()).setParameter("end",a.expires()).setMaxResults(2).getResultList();
        if (rows.size()!=1 || DevelopmentEnrollmentApproval.current().filter(a::equals).isEmpty()) throw closeDenied();
        requireApprovedDevelopmentRuntime();
        Object[] row=(Object[])rows.getFirst();
        var group=new Group((UUID)row[0],(String)row[1]);
        List<Pending> pending=row[2]==null?List.of():List.of(new Pending((UUID)row[2],group.id(),group.name()));
        return new Selection(List.of(group),pending,false,false);
    }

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
                  AND d.development_pair_approval_id IS NULL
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
