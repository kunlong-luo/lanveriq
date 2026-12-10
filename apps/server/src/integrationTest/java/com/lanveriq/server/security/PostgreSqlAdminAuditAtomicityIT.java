package com.lanveriq.server.security;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import jakarta.persistence.EntityManager;
import java.util.UUID;
import java.util.List;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.security.core.context.SecurityContextHolder;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.testcontainers.service.connection.ServiceConnection;
import org.springframework.dao.InvalidDataAccessApiUsageException;
import org.junit.jupiter.api.function.Executable;
import org.springframework.security.access.AccessDeniedException;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.support.TransactionTemplate;
import org.testcontainers.junit.jupiter.Container;
import org.testcontainers.junit.jupiter.Testcontainers;
import org.testcontainers.postgresql.PostgreSQLContainer;

/**
 * Manual-only PostgreSQL 18.7 acceptance for default-OFF administrator
 * mutations. No real administrator password, CLI, browser session, LAN
 * endpoint or production database is used. Explicit Spring transactions
 * must roll back *all* writes when a PostgreSQL trigger suppresses an insert.
 */
@Testcontainers
@SpringBootTest(webEnvironment = SpringBootTest.WebEnvironment.NONE, properties = {
        "lanveriq.bootstrap.enabled=false",
        "lanveriq.console.auth.enabled=false"
})
class PostgreSqlAdminAuditAtomicityIT {

    @Container
    @ServiceConnection
    static PostgreSQLContainer postgres = new PostgreSQLContainer("postgres:18.7")
            .withDatabaseName("lanveriq_admin_atomicity_synthetic")
            .withUsername("lanveriq_test")
            .withPassword("synthetic-test-only");

    @Autowired
    private JpaFirstAdminBootstrapRepository bootstrap;

    @Autowired
    private JpaAdminSessionRevocationRepository sessions;

    @Autowired
    private AdminManagementService management;

    @Autowired
    private EntityManager manager;

    @Autowired
    private PlatformTransactionManager transactionManager;

    private TransactionTemplate transaction() {
        return new TransactionTemplate(transactionManager);
    }

    private void inTransaction(Runnable operation) {
        transaction().executeWithoutResult(ignored -> operation.run());
    }

    @BeforeEach
    void resetDisposableSyntheticDatabase() {
        removeSuppression();
        inTransaction(() -> {
            manager.createNativeQuery("DELETE FROM admin_access_log").executeUpdate();
            manager.createNativeQuery("DELETE FROM user_data_grants").executeUpdate();
            manager.createNativeQuery("DELETE FROM user_role_scopes").executeUpdate();
            manager.createNativeQuery("DELETE FROM users").executeUpdate();
            manager.createNativeQuery("DELETE FROM device_groups").executeUpdate();
        });
        assertEquals(0L, count("users"));
        assertEquals(0L, count("device_groups"));
    }

    @AfterEach
    void removeOnlySyntheticTriggers() {
        SecurityContextHolder.clearContext();
        removeSuppression();
    }

    private void removeSuppression() {
        inTransaction(() -> {
            manager.createNativeQuery("""
                    DROP TRIGGER IF EXISTS synthetic_admin_scope_suppress
                    ON user_role_scopes
                    """).executeUpdate();
            manager.createNativeQuery("""
                    DROP TRIGGER IF EXISTS synthetic_admin_audit_suppress
                    ON admin_access_log
                    """).executeUpdate();
            manager.createNativeQuery("""
                    DROP FUNCTION IF EXISTS synthetic_admin_scope_suppress()
                    """).executeUpdate();
            manager.createNativeQuery("""
                    DROP FUNCTION IF EXISTS synthetic_admin_audit_suppress()
                    """).executeUpdate();
        });
    }

    private void suppressScopeInsert() {
        inTransaction(() -> {
            manager.createNativeQuery("""
                    CREATE FUNCTION synthetic_admin_scope_suppress()
                    RETURNS trigger LANGUAGE plpgsql AS $$
                    BEGIN
                      RETURN NULL;
                    END
                    $$
                    """).executeUpdate();
            manager.createNativeQuery("""
                    CREATE TRIGGER synthetic_admin_scope_suppress
                    BEFORE INSERT ON user_role_scopes
                    FOR EACH ROW EXECUTE FUNCTION synthetic_admin_scope_suppress()
                    """).executeUpdate();
        });
    }

    private void suppressAdminAudit(String action) {
        if (!"administrator.bootstrap".equals(action)
                && !"admin.sessions.revoke".equals(action)
                && !"admin.role.it_operator.grant".equals(action)
                && !"admin.audit.read".equals(action)
                && !"admin.group.rename".equals(action)
                && !"admin.member.remove".equals(action)) {
            throw new IllegalArgumentException("Unexpected synthetic audit action");
        }
        // Constant test-only actions; no production SQL identifier/input interpolation.
        inTransaction(() -> {
            manager.createNativeQuery("""
                    CREATE FUNCTION synthetic_admin_audit_suppress()
                    RETURNS trigger LANGUAGE plpgsql AS $$
                    BEGIN
                      IF NEW.action = 'administrator.bootstrap'
                        OR NEW.action = 'admin.sessions.revoke'
                        OR NEW.action = 'admin.role.it_operator.grant'
                        OR NEW.action = 'admin.audit.read'
                        OR NEW.action = 'admin.group.rename'
                        OR NEW.action = 'admin.member.remove' THEN
                        RETURN NULL;
                      END IF;
                      RETURN NEW;
                    END
                    $$
                    """).executeUpdate();
            manager.createNativeQuery("""
                    CREATE TRIGGER synthetic_admin_audit_suppress
                    BEFORE INSERT ON admin_access_log
                    FOR EACH ROW EXECUTE FUNCTION synthetic_admin_audit_suppress()
                    """).executeUpdate();
        });
    }

    private long count(String table) {
        String sql = switch (table) {
            case "users" -> "SELECT COUNT(*) FROM users";
            case "device_groups" -> "SELECT COUNT(*) FROM device_groups";
            case "user_role_scopes" -> "SELECT COUNT(*) FROM user_role_scopes";
            case "admin_access_log" -> "SELECT COUNT(*) FROM admin_access_log";
            case "user_data_grants" -> "SELECT COUNT(*) FROM user_data_grants";
            default -> throw new IllegalArgumentException("Unsupported synthetic table");
        };
        return ((Number) manager.createNativeQuery(sql).getSingleResult()).longValue();
    }

    /**
     * Repository beans are advised with Spring persistence exception translation.
     * IllegalStateException from the repository is wrapped before it crosses
     * the Spring proxy. Verify the precise original invariant failure as well
     * as the rollback, never accept an unrelated SQL or authentication error.
     */
    private void assertRepositoryInvariantRejected(String reason, Executable attempted) {
        var failure = assertThrows(InvalidDataAccessApiUsageException.class, attempted);
        assertTrue(failure.getCause() instanceof IllegalStateException,
                "The translated repository failure must preserve its original cause");
        assertEquals(reason, failure.getCause().getMessage());
    }

    private FirstAdminBootstrapRepository.BootstrappedAdmin firstOwner() {
        return transaction().execute(ignored -> bootstrap.createFirstOwner(
                "synthetic.owner", "synthetic-not-a-login-hash", "Synthetic Engineering"));
    }

    private UUID insertSyntheticUser() {
        return transaction().execute(ignored -> (UUID) manager.createNativeQuery("""
                INSERT INTO users (normalized_login,password_hash)
                VALUES (:login,'synthetic-not-a-login-hash') RETURNING id
                """).setParameter("login", "synthetic." + UUID.randomUUID())
                .getSingleResult());
    }

    private UUID insertGroup() {
        return transaction().execute(ignored -> (UUID) manager.createNativeQuery("""
                INSERT INTO device_groups(name) VALUES (:name) RETURNING id
                """).setParameter("name", "Synthetic-" + UUID.randomUUID())
                .getSingleResult());
    }

    private void assign(UUID user, UUID group, String role) {
        inTransaction(() -> assertEquals(1, manager.createNativeQuery("""
                INSERT INTO user_role_scopes(user_id,role_id,device_group_id)
                SELECT :user,r.id,:group FROM roles AS r WHERE r.code=:role
                """).setParameter("user", user).setParameter("group", group)
                .setParameter("role", role).executeUpdate()));
    }

    private long sessionVersion(UUID user) {
        return ((Number) manager.createNativeQuery("""
                SELECT session_version FROM users WHERE id=:id
                """).setParameter("id", user).getSingleResult()).longValue();
    }

    private long auditCount(String action) {
        return ((Number) manager.createNativeQuery("""
                SELECT COUNT(*) FROM admin_access_log WHERE action=:action
                """).setParameter("action", action).getSingleResult()).longValue();
    }

    private void authenticate(UUID id, long version) {
        var principal = new AdminPrincipal(id, "synthetic-admin", "synthetic-test-only", true, version);
        SecurityContextHolder.getContext().setAuthentication(
                UsernamePasswordAuthenticationToken.authenticated(principal, null, List.of()));
    }

    @Test
    void ordinaryGroupRenameRequiresCurrentNameScopeAndCommittedAudit() {
        var owner = firstOwner();
        UUID other = insertGroup();
        UUID group = owner.groupId();
        String original = "Synthetic Engineering";
        String renamed = "Synthetic 设备组";
        String revision = AdminManagementService.nameDigest(original);
        authenticate(owner.userId(), 0);
        assertThrows(AccessDeniedException.class, () -> management.renameGroup(other, revision, renamed));
        assertThrows(IllegalArgumentException.class, () -> management.renameGroup(group, revision, "invalid\nname"));
        assertThrows(IllegalArgumentException.class, () -> management.renameGroup(group, revision, "local-test-devices"));
        assertThrows(AccessDeniedException.class, () -> management.renameGroup(group,
                AdminManagementService.nameDigest("outdated"), renamed));
        suppressAdminAudit("admin.group.rename");
        assertThrows(AccessDeniedException.class, () -> management.renameGroup(group, revision, renamed));
        assertEquals(original, management.groups(null, 50).items().getFirst().name());
        assertEquals(0L, auditCount("admin.group.rename"));
        removeSuppression();
        String occupied = (String) manager.createNativeQuery("SELECT name FROM device_groups WHERE id=:group")
                .setParameter("group", other).getSingleResult();
        assertThrows(AccessDeniedException.class, () -> management.renameGroup(group, revision, occupied));
        management.renameGroup(group, revision, renamed);
        assertEquals(renamed, management.groups(null, 50).items().getFirst().name());
        assertEquals(1L, auditCount("admin.group.rename"));
        assertThrows(AccessDeniedException.class, () -> management.renameGroup(group, revision, "stale edit"));
        management.renameGroup(group, AdminManagementService.nameDigest(renamed), renamed);
        assertEquals(1L, auditCount("admin.group.rename"));
        assertEquals(1L, count("user_role_scopes"));
        assertEquals(2L, count("device_groups"));
    }

    @Test
    @org.junit.jupiter.api.Timeout(90)
    void managementStatementBudgetAndScopedAuditIndexExperiment() {
        var owner = firstOwner();
        UUID other = insertGroup();
        UUID target = insertSyntheticUser();
        assign(target, owner.groupId(), "it_operator");
        authenticate(owner.userId(), 0);
        inTransaction(() -> {
            assertEquals(100, manager.createNativeQuery("""
                    INSERT INTO admin_access_log(principal_id,resource_id,device_group_id,action,outcome)
                    SELECT :actor,:group,:group,'synthetic.performance','allowed'
                    FROM generate_series(1,100)
                    """).setParameter("actor", owner.userId()).setParameter("group", owner.groupId()).executeUpdate());
            assertEquals(10000, manager.createNativeQuery("""
                    INSERT INTO admin_access_log(principal_id,resource_id,device_group_id,action,outcome)
                    SELECT :actor,:group,:group,'synthetic.performance','allowed'
                    FROM generate_series(1,10000)
                    """).setParameter("actor", owner.userId()).setParameter("group", other).executeUpdate());
            manager.createNativeQuery("ANALYZE admin_access_log").executeUpdate();
        });

        // Counts are service-level only, not the HTTP/session filter chain.
        var statistics = manager.getEntityManagerFactory()
                .unwrap(org.hibernate.SessionFactory.class).getStatistics();
        boolean wasEnabled = statistics.isStatisticsEnabled();
        try {
            statistics.setStatisticsEnabled(true);
            for (int limit : new int[]{1, 10, 50}) {
                long before = statistics.getPrepareStatementCount();
                assertEquals(List.of(owner.groupId()), management.groups(null, limit).items()
                        .stream().map(AdminManagementService.Group::id).toList());
                long groupStatements = statistics.getPrepareStatementCount() - before;
                assertEquals(1L, groupStatements);

                before = statistics.getPrepareStatementCount();
                var members = management.members(owner.groupId(), null, limit);
                long memberStatements = statistics.getPrepareStatementCount() - before;
                assertEquals(Math.min(2, limit), members.items().size());
                assertEquals(1L, memberStatements);

                before = statistics.getPrepareStatementCount();
                var audit = management.audit(owner.groupId(), null, limit);
                long auditStatements = statistics.getPrepareStatementCount() - before;
                assertEquals(limit, audit.items().size());
                assertTrue(audit.items().stream().allMatch(row -> owner.groupId().equals(row.resourceId())));
                assertEquals(6L, auditStatements, "scope, user/group locks, recheck, read, audit insert");
                System.out.printf(java.util.Locale.ROOT,
                        "PF06_QUERY_BUDGET limit=%d groups=%d members=%d audited_read=%d%n",
                        limit, groupStatements, memberStatements, auditStatements);
            }
        } finally {
            statistics.setStatisticsEnabled(wasEnabled);
        }
        assertEquals(3L, auditCount("admin.audit.read"));

        // Compare the exact projection/filter/order of the read substatement,
        // NOT a faster unaudited alternative service. Same rows, same transaction,
        // no concurrent writes and no durable index or application migration.
        transaction().executeWithoutResult(status -> {
            var first = auditProjection(owner.groupId(), null);
            assertEquals(50, first.size());
            UUID cursor = (UUID) ((Object[]) first.getLast())[0];
            var next = auditProjection(owner.groupId(), cursor);
            assertEquals(50, next.size());
            runAuditIndexSample("existing", owner.groupId(), null, first);
            runAuditIndexSample("existing", owner.groupId(), cursor, next);
            manager.createNativeQuery("""
                    CREATE INDEX synthetic_pf06_audit_group_id_idx
                    ON admin_access_log(device_group_id, id DESC)
                    """).executeUpdate();
            runAuditIndexSample("candidate", owner.groupId(), null, first);
            runAuditIndexSample("candidate", owner.groupId(), cursor, next);
            status.setRollbackOnly();
        });
        assertEquals(null, manager.createNativeQuery("""
                SELECT CAST(to_regclass('synthetic_pf06_audit_group_id_idx') AS text)
                """).getSingleResult());
        assertEquals(3L, auditCount("admin.audit.read"));
    }

    private static final String AUDIT_PROJECTION = """
            SELECT id,principal_id,resource_id,action,outcome,
                to_char(recorded_at AT TIME ZONE 'UTC','YYYY-MM-DD"T"HH24:MI:SS.US"Z"')
            FROM admin_access_log WHERE device_group_id=:group
                AND (CAST(:before AS uuid) IS NULL OR id<:before)
            ORDER BY id DESC LIMIT :fetch
            """;

    private List<?> auditProjection(UUID group, UUID before) {
        return manager.createNativeQuery(AUDIT_PROJECTION).setParameter("group", group)
                .setParameter("before", before).setParameter("fetch", 50).getResultList();
    }

    private void runAuditIndexSample(String variant, UUID group, UUID cursor, List<?> expected) {
        var expectedRows = expected.stream().map(row -> java.util.Arrays.asList((Object[]) row)).toList();
        var plan = manager.createNativeQuery("EXPLAIN (ANALYZE, BUFFERS, FORMAT TEXT) " + AUDIT_PROJECTION)
                .setParameter("group", group).setParameter("before", cursor)
                .setParameter("fetch", 50).getResultList();
        boolean indexUsed = plan.stream().anyMatch(line -> String.valueOf(line)
                .contains("synthetic_pf06_audit_group_id_idx"));
        // Output only bounded numeric/boolean summary, not raw SQL, IDs or plan text.
        long removed = 0;
        for (Object line : plan) {
            var match = java.util.regex.Pattern.compile("Rows Removed by Filter: ([0-9]+)")
                    .matcher(String.valueOf(line));
            if (match.find()) removed += Long.parseLong(match.group(1));
        }
        System.out.printf(java.util.Locale.ROOT,
                "PF06_AUDIT_PLAN variant=%s page=%s candidate_index=%s rows_removed=%d%n",
                variant, cursor == null ? "first" : "next", indexUsed, removed);
        for (int round = 1; round <= 3; round++) {
            for (int i = 0; i < 5; i++) auditProjection(group, cursor);
            long[] elapsed = new long[30];
            for (int i = 0; i < elapsed.length; i++) {
                long start = System.nanoTime();
                var actual = auditProjection(group, cursor);
                elapsed[i] = System.nanoTime() - start;
                assertEquals(expectedRows, actual.stream().map(row -> java.util.Arrays.asList((Object[]) row)).toList());
            }
            java.util.Arrays.sort(elapsed);
            System.out.printf(java.util.Locale.ROOT,
                    "PF06_AUDIT_SQL variant=%s page=%s round=%d n=30 p50_us=%.3f p95_us=%.3f p99_us=%.3f%n",
                    variant, cursor == null ? "first" : "next", round,
                    elapsed[14] / 1000.0, elapsed[28] / 1000.0, elapsed[29] / 1000.0);
        }
    }

    @Test
    void memberOffboardingIsScopedAndAtomicWithoutGlobalAccountMutation() {
        var owner = firstOwner();
        UUID target = insertSyntheticUser();
        UUID other = insertGroup();
        UUID hidden = insertSyntheticUser();
        assign(target, owner.groupId(), "it_operator");
        assign(target, owner.groupId(), "security_auditor");
        assign(target, other, "it_operator");
        assign(hidden, other, "owner_security_admin");
        authenticate(owner.userId(), 0);
        assertThrows(AccessDeniedException.class, () -> management.removeMember(owner.groupId(), owner.userId()));
        assertThrows(AccessDeniedException.class, () -> management.removeMember(other, target));
        assertThrows(AccessDeniedException.class, () -> management.removeMember(owner.groupId(), hidden));
        inTransaction(() -> manager.createNativeQuery("""
                INSERT INTO user_data_grants(user_id,device_group_id,classification,granted_by)
                VALUES (:target,:group,'internal_operational',:actor)
                """).setParameter("target", target).setParameter("group", owner.groupId())
                .setParameter("actor", owner.userId()).executeUpdate());
        assertThrows(AccessDeniedException.class, () -> management.removeMember(owner.groupId(), target));
        inTransaction(() -> manager.createNativeQuery("""
                UPDATE user_data_grants SET revoked_at=clock_timestamp()
                WHERE user_id=:target AND device_group_id=:group
                """).setParameter("target", target).setParameter("group", owner.groupId()).executeUpdate());
        suppressAdminAudit("admin.member.remove");
        assertThrows(AccessDeniedException.class, () -> management.removeMember(owner.groupId(), target));
        assertEquals(5L, count("user_role_scopes"));
        assertEquals(0L, auditCount("admin.member.remove"));
        removeSuppression();
        management.removeMember(owner.groupId(), target);
        assertEquals(3L, count("user_role_scopes"));
        assertEquals(3L, count("users"));
        assertEquals(1L, count("user_data_grants"));
        assertEquals(0L, sessionVersion(target));
        assertEquals(1L, auditCount("admin.member.remove"));
        assertEquals(List.of(owner.userId()), management.members(owner.groupId(), null, 50)
                .items().stream().map(AdminManagementService.Member::id).toList());
        assertThrows(AccessDeniedException.class, () -> management.removeMember(owner.groupId(), target));
        authenticate(hidden, 0);
        assertTrue(management.members(other, null, 50).items().stream().anyMatch(member -> member.id().equals(target)));
    }

    @Test
    void ordinaryManagementScopesPagesAndAuditAndRejectsCrossGroup() {
        var owner = firstOwner();
        UUID target = insertSyntheticUser();
        UUID hidden = insertSyntheticUser();
        UUID other = insertGroup();
        assign(target, owner.groupId(), "security_auditor");
        assign(hidden, other, "it_operator");
        authenticate(owner.userId(), 0);
        assertEquals(List.of(owner.groupId()), management.groups(null, 1).items().stream()
                .map(AdminManagementService.Group::id).toList());
        var first = management.members(owner.groupId(), null, 1);
        assertEquals(1, first.items().size());
        assertTrue(first.nextCursor() != null);
        var second = management.members(owner.groupId(), first.nextCursor(), 1);
        assertEquals(1, second.items().size());
        assertEquals(null, second.nextCursor());
        assertEquals(2, management.members(owner.groupId(), null, 100).items().size());
        assertThrows(AccessDeniedException.class, () -> management.members(other, null, 50));
        assertThrows(AccessDeniedException.class, () -> management.audit(other, null, 50));
        assertThrows(AccessDeniedException.class, () -> management.changeRole(owner.groupId(), hidden, "it_operator", true));
        assertThrows(AccessDeniedException.class, () -> management.changeRole(owner.groupId(), target, "owner_security_admin", true));
        management.changeRole(owner.groupId(), target, "it_operator", true);
        management.changeRole(owner.groupId(), target, "it_operator", true);
        assertEquals(1L, auditCount("admin.role.it_operator.grant"));
        management.changeRole(owner.groupId(), target, "it_operator", false);
        assertEquals(1L, auditCount("admin.role.it_operator.revoke"));
        assertThrows(AccessDeniedException.class, () -> management.changeRole(owner.groupId(), target, "security_auditor", false));
        var audit = management.audit(owner.groupId(), null, 100);
        assertTrue(audit.items().stream().anyMatch(row -> row.action().equals("admin.role.it_operator.revoke")));
        assertEquals(1L, auditCount("admin.audit.read"));
        authenticate(target, 0);
        assertTrue(management.groups(null, 10).items().isEmpty());
        assertThrows(AccessDeniedException.class, () -> management.members(owner.groupId(), null, 50));
        authenticate(owner.userId(), 9);
        assertTrue(management.groups(null, 10).items().isEmpty());
        assertThrows(AccessDeniedException.class, () -> management.changeRole(owner.groupId(), target, "it_operator", true));
        assertEquals(1L, auditCount("admin.role.it_operator.grant"));
    }

    @Test
    void managementRoleChangeDeniesRotatedOwnerAfterActualUserLockWait() throws Exception {
        var owner = firstOwner();
        UUID target = insertSyntheticUser();
        assign(target, owner.groupId(), "security_auditor");
        denyRoleGrantAfterUserLockWait(owner.userId(), owner.groupId(), target,
                owner.userId(), () -> assertEquals(1, manager.createNativeQuery("""
                        UPDATE users SET session_version=session_version+1 WHERE id=:actor
                        """).setParameter("actor", owner.userId()).executeUpdate()));
        assertEquals(1L, sessionVersion(owner.userId()));
        assertEquals(0L, auditCount("admin.role.it_operator.grant"));
        authenticate(owner.userId(), 1);
        assertEquals(List.of("security_auditor"), management.members(owner.groupId(), null, 50)
                .items().stream().filter(member -> member.id().equals(target))
                .findFirst().orElseThrow().roles());
    }

    @Test
    void managementRoleGrantDeniesTargetDisabledDuringActualUserLockWait() throws Exception {
        var owner = firstOwner();
        UUID target = insertSyntheticUser();
        assign(target, owner.groupId(), "security_auditor");
        denyRoleGrantAfterUserLockWait(owner.userId(), owner.groupId(), target,
                target, () -> assertEquals(1, manager.createNativeQuery("""
                        UPDATE users SET disabled_at=clock_timestamp() WHERE id=:target
                        """).setParameter("target", target).executeUpdate()));
        assertEquals(0L, auditCount("admin.role.it_operator.grant"));
        authenticate(owner.userId(), 0);
        var member = management.members(owner.groupId(), null, 50).items().stream()
                .filter(row -> row.id().equals(target)).findFirst().orElseThrow();
        assertTrue(!member.enabled());
        assertEquals(List.of("security_auditor"), member.roles());
    }

    private void denyRoleGrantAfterUserLockWait(UUID actor, UUID group, UUID target,
            UUID lockedUser, Runnable changeUnderLock) throws Exception {
        var locked = new CountDownLatch(1);
        var release = new CountDownLatch(1);
        var workerStarted = new CountDownLatch(1);
        try (var pool = Executors.newFixedThreadPool(2)) {
            var holder = pool.submit(() -> inTransaction(() -> {
                manager.createNativeQuery("""
                        SELECT id FROM users WHERE id=:lockedUser FOR UPDATE
                        """).setParameter("lockedUser", lockedUser).getSingleResult();
                locked.countDown();
                try {
                    if (!release.await(25, TimeUnit.SECONDS))
                        throw new IllegalStateException("Synthetic user lock timed out");
                } catch (InterruptedException error) {
                    Thread.currentThread().interrupt();
                    throw new IllegalStateException(error);
                }
                changeUnderLock.run();
            }));
            try {
                assertTrue(locked.await(15, TimeUnit.SECONDS));
                var worker = pool.submit(() -> {
                    authenticate(actor, 0);
                    try {
                        workerStarted.countDown();
                        return assertThrows(AccessDeniedException.class, () ->
                                management.changeRole(group, target, "it_operator", true));
                    } finally {
                        SecurityContextHolder.clearContext();
                    }
                });
                assertTrue(workerStarted.await(15, TimeUnit.SECONDS));
                boolean waiting = false;
                long deadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(15);
                while (System.nanoTime() < deadline) {
                    long waits = ((Number) manager.createNativeQuery("""
                            SELECT COUNT(*) FROM pg_stat_activity
                            WHERE datname=current_database()
                              AND wait_event_type='Lock'
                              AND query LIKE '%ORDER BY id FOR UPDATE%'
                            """).getSingleResult()).longValue();
                    if (waits > 0) {
                        waiting = true;
                        break;
                    }
                    Thread.sleep(50);
                }
                assertTrue(waiting, "Must observe actual PostgreSQL user-row lock wait");
                release.countDown();
                holder.get(25, TimeUnit.SECONDS);
                worker.get(25, TimeUnit.SECONDS);
            } finally {
                release.countDown();
            }
        }
    }

    @Test
    void managementRoleGrantUsesLockedTargetStateAndBoundedStatements() {
        var owner = firstOwner();
        UUID target = insertSyntheticUser();
        assign(target, owner.groupId(), "security_auditor");
        authenticate(owner.userId(), 0);
        var statistics = manager.getEntityManagerFactory()
                .unwrap(org.hibernate.SessionFactory.class).getStatistics();
        boolean wasEnabled = statistics.isStatisticsEnabled();
        try {
            statistics.setStatisticsEnabled(true);
            long before = statistics.getPrepareStatementCount();
            management.changeRole(owner.groupId(), target, "it_operator", true);
            long grantStatements = statistics.getPrepareStatementCount() - before;
            assertEquals(9L, grantStatements, "scope, membership, user/group locks, recheck, lineage, roles, write, audit");
            before = statistics.getPrepareStatementCount();
            management.changeRole(owner.groupId(), target, "it_operator", true);
            long idempotentStatements = statistics.getPrepareStatementCount() - before;
            assertEquals(7L, idempotentStatements);
            System.out.printf(java.util.Locale.ROOT,
                    "PF07_ROLE_GRANT_QUERY_BUDGET grant=%d idempotent=%d%n",
                    grantStatements, idempotentStatements);
        } finally {
            statistics.setStatisticsEnabled(wasEnabled);
        }
        assertEquals(1L, auditCount("admin.role.it_operator.grant"));
        inTransaction(() -> assertEquals(1, manager.createNativeQuery("""
                UPDATE users SET disabled_at=clock_timestamp() WHERE id=:target
                """).setParameter("target", target).executeUpdate()));
        // A disabled target cannot acquire a role, even if it already has it.
        assertThrows(AccessDeniedException.class,
                () -> management.changeRole(owner.groupId(), target, "it_operator", true));
        assertEquals(1L, auditCount("admin.role.it_operator.grant"));
        // Existing restricted revocation is still allowed for a disabled user.
        management.changeRole(owner.groupId(), target, "it_operator", false);
        assertEquals(1L, auditCount("admin.role.it_operator.revoke"));
        assertEquals(List.of("security_auditor"), management.members(owner.groupId(), null, 50)
                .items().stream().filter(member -> member.id().equals(target))
                .findFirst().orElseThrow().roles());
    }

    @Test
    void managementAuditSuppressionRollsBackRoleAndRefusesAuditRead() {
        var owner = firstOwner();
        UUID target = insertSyntheticUser();
        assign(target, owner.groupId(), "security_auditor");
        authenticate(owner.userId(), 0);
        suppressAdminAudit("admin.role.it_operator.grant");
        assertThrows(AccessDeniedException.class, () -> management.changeRole(owner.groupId(), target, "it_operator", true));
        assertEquals(0L, auditCount("admin.role.it_operator.grant"));
        assertEquals(List.of("security_auditor"), management.members(owner.groupId(), null, 50).items().stream()
                .filter(member -> member.id().equals(target)).findFirst().orElseThrow().roles());
        assertThrows(AccessDeniedException.class, () -> management.audit(owner.groupId(), null, 50));
        assertEquals(0L, auditCount("admin.audit.read"));
        removeSuppression();
        management.changeRole(owner.groupId(), target, "it_operator", true);
        assertEquals(1L, auditCount("admin.role.it_operator.grant"));
    }

    @Test
    void suppressedBootstrapGrantRollsBackUserAndGroupWithoutAudit() {
        suppressScopeInsert();
        assertRepositoryInvariantRejected("Initial administrator grant was not persisted", this::firstOwner);
        assertEquals(0L, count("users"));
        assertEquals(0L, count("device_groups"));
        assertEquals(0L, count("user_role_scopes"));
        assertEquals(0L, count("admin_access_log"));
        removeSuppression();
        firstOwner();
        assertEquals(1L, count("users"));
        assertEquals(1L, count("device_groups"));
        assertEquals(1L, count("user_role_scopes"));
        assertEquals(1L, auditCount("administrator.bootstrap"));
    }

    @Test
    void suppressedBootstrapAuditRollsBackUserGroupAndGrant() {
        suppressAdminAudit("administrator.bootstrap");
        assertRepositoryInvariantRejected("Initial administrator audit was not persisted", this::firstOwner);
        assertEquals(0L, count("users"));
        assertEquals(0L, count("device_groups"));
        assertEquals(0L, count("user_role_scopes"));
        assertEquals(0L, count("admin_access_log"));
        removeSuppression();
        firstOwner();
        assertEquals(1L, count("users"));
        assertEquals(1L, count("user_role_scopes"));
        assertEquals(1L, auditCount("administrator.bootstrap"));
    }

    @Test
    void successfulBootstrapHasOneScopedOwnerAndNoImplicitDataGrant() {
        var created = firstOwner();
        assertEquals(1L, count("users"));
        assertEquals(1L, count("device_groups"));
        assertEquals(1L, count("user_role_scopes"));
        assertEquals(1L, auditCount("administrator.bootstrap"));
        assertEquals(0L, count("user_data_grants"));
        assertEquals(1L, ((Number) manager.createNativeQuery("""
                SELECT COUNT(*) FROM user_role_scopes s
                JOIN roles r ON r.id=s.role_id
                WHERE s.user_id=:user AND s.device_group_id=:group
                  AND r.code='owner_security_admin'
                """).setParameter("user", created.userId())
                .setParameter("group", created.groupId()).getSingleResult()).longValue());
        assertRepositoryInvariantRejected("Initial administrator already exists", this::firstOwner);
        assertEquals(1L, count("users"));
        assertEquals(1L, auditCount("administrator.bootstrap"));
    }

    @Test
    void suppressedSessionAuditRollsBackVersionAndAllowsRetry() {
        var owner = firstOwner();
        UUID target = insertSyntheticUser();
        assign(target, owner.groupId(), "it_operator");
        suppressAdminAudit("admin.sessions.revoke");
        assertRepositoryInvariantRejected("Session revocation audit was not persisted",
                () -> transaction().executeWithoutResult(
                ignored -> sessions.rotateAllSessions(
                        owner.userId(), target, owner.groupId(), 0L)));
        assertEquals(0L, sessionVersion(target));
        assertEquals(0L, auditCount("admin.sessions.revoke"));
        removeSuppression();
        long next = transaction().execute(ignored -> sessions.rotateAllSessions(
                owner.userId(), target, owner.groupId(), 0L));
        assertEquals(1L, next);
        assertEquals(1L, sessionVersion(target));
        assertEquals(1L, auditCount("admin.sessions.revoke"));
    }

    @Test
    void wrongGroupAndDisabledIssuerCannotChangeSessionVersionOrAudit() {
        var owner = firstOwner();
        UUID target = insertSyntheticUser();
        UUID unrelated = insertGroup();
        assign(target, unrelated, "it_operator");
        assertThrows(AccessDeniedException.class, () -> transaction().executeWithoutResult(
                ignored -> sessions.rotateAllSessions(
                        owner.userId(), target, owner.groupId(), 0L)));
        assertEquals(0L, sessionVersion(target));
        // Isolate the disabled-issuer check from the multi-group denial.
        inTransaction(() -> assertEquals(1, manager.createNativeQuery("""
                DELETE FROM user_role_scopes WHERE user_id=:target AND device_group_id=:group
                """).setParameter("target", target).setParameter("group", unrelated)
                .executeUpdate()));
        assign(target, owner.groupId(), "it_operator");
        inTransaction(() -> manager.createNativeQuery("""
                UPDATE users SET disabled_at=clock_timestamp() WHERE id=:owner
                """).setParameter("owner", owner.userId()).executeUpdate());
        assertThrows(AccessDeniedException.class, () -> transaction().executeWithoutResult(
                ignored -> sessions.rotateAllSessions(
                        owner.userId(), target, owner.groupId(), 0L)));
        assertEquals(0L, sessionVersion(target));
        assertEquals(0L, auditCount("admin.sessions.revoke"));
    }

    @Test
    void groupScopedRevocationRejectsMultiGroupTargetWithoutMutationOrAudit() {
        var owner = firstOwner();
        UUID target = insertSyntheticUser();
        UUID otherGroup = insertGroup();
        assign(target, owner.groupId(), "it_operator");
        assign(target, owner.groupId(), "security_auditor");
        assign(target, otherGroup, "it_operator");

        assertThrows(AccessDeniedException.class, () -> transaction().executeWithoutResult(
                ignored -> sessions.rotateAllSessions(
                        owner.userId(), target, owner.groupId(), 0L)));
        assertEquals(0L, sessionVersion(target));
        assertEquals(0L, auditCount("admin.sessions.revoke"));

        // Even ownership of both groups does not convert this group-scoped
        // operation into a global administrator action.
        assign(owner.userId(), otherGroup, "owner_security_admin");
        assertThrows(AccessDeniedException.class, () -> transaction().executeWithoutResult(
                ignored -> sessions.rotateAllSessions(
                        owner.userId(), target, owner.groupId(), 0L)));
        assertEquals(0L, sessionVersion(target));
        assertEquals(0L, auditCount("admin.sessions.revoke"));

        inTransaction(() -> assertEquals(1, manager.createNativeQuery("""
                DELETE FROM user_role_scopes WHERE user_id=:target AND device_group_id=:group
                """).setParameter("target", target).setParameter("group", otherGroup)
                .executeUpdate()));
        long next = transaction().execute(ignored ->
                sessions.rotateAllSessions(owner.userId(), target, owner.groupId(), 0L));
        assertEquals(1L, next);
        assertEquals(1L, sessionVersion(target));
        assertEquals(1L, auditCount("admin.sessions.revoke"));
    }

    @Test
    void sessionRevocationRejectsRotatedIssuerAfterActualIssuerLockWait() throws Exception {
        var owner = firstOwner();
        UUID target = insertSyntheticUser();
        assign(target, owner.groupId(), "it_operator");
        var locked = new CountDownLatch(1);
        var release = new CountDownLatch(1);
        try (var pool = Executors.newFixedThreadPool(2)) {
            var holder = pool.submit(() -> inTransaction(() -> {
                manager.createNativeQuery("SELECT id FROM users WHERE id=:actor FOR UPDATE")
                        .setParameter("actor", owner.userId()).getSingleResult();
                locked.countDown();
                try {
                    if (!release.await(25, TimeUnit.SECONDS))
                        throw new IllegalStateException("Synthetic owner lock expired");
                } catch (InterruptedException error) {
                    Thread.currentThread().interrupt();
                    throw new IllegalStateException(error);
                }
                assertEquals(1, manager.createNativeQuery("""
                        UPDATE users SET session_version=session_version+1 WHERE id=:actor
                        """).setParameter("actor", owner.userId()).executeUpdate());
            }));
            try {
                assertTrue(locked.await(15, TimeUnit.SECONDS));
                var worker = pool.submit(() -> assertThrows(AccessDeniedException.class, () ->
                        inTransaction(() -> sessions.rotateAllSessions(owner.userId(), target, owner.groupId(), 0L))));
                boolean waiting = false;
                long deadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(15);
                while (System.nanoTime() < deadline) {
                    long waits = ((Number) manager.createNativeQuery("""
                            SELECT COUNT(*) FROM pg_stat_activity WHERE datname=current_database()
                              AND wait_event_type='Lock' AND query LIKE '%ORDER BY u.id FOR UPDATE OF u%'
                            """).getSingleResult()).longValue();
                    if (waits > 0) { waiting = true; break; }
                    Thread.sleep(50);
                }
                assertTrue(waiting, "Must observe actual PostgreSQL issuer lock wait");
                release.countDown();
                holder.get(25, TimeUnit.SECONDS);
                worker.get(25, TimeUnit.SECONDS);
            } finally {
                release.countDown();
            }
        }
        assertEquals(1L, sessionVersion(owner.userId()));
        assertEquals(0L, sessionVersion(target));
        assertEquals(0L, auditCount("admin.sessions.revoke"));
        long next = transaction().execute(ignored ->
                sessions.rotateAllSessions(owner.userId(), target, owner.groupId(), 1L));
        assertEquals(1L, next);
        assertEquals(1L, auditCount("admin.sessions.revoke"));
    }

    @Test
    void successfulSessionRevocationCommitsExactlyOneAuditPerIncrement() {
        var owner = firstOwner();
        UUID target = insertSyntheticUser();
        assign(target, owner.groupId(), "it_operator");
        long first = transaction().execute(ignored ->
                sessions.rotateAllSessions(owner.userId(), target, owner.groupId(), 0L));
        long second = transaction().execute(ignored ->
                sessions.rotateAllSessions(owner.userId(), target, owner.groupId(), 0L));
        assertEquals(1L, first);
        assertEquals(2L, second);
        assertEquals(2L, sessionVersion(target));
        assertEquals(2L, auditCount("admin.sessions.revoke"));
        assertEquals(1L, auditCount("administrator.bootstrap"));
    }
    @Test
    void revokedOwnerGrantDuringTargetLockWaitDeniesWithoutSessionMutation() throws Exception {
        var owner = firstOwner();
        UUID target = insertSyntheticUser();
        assign(target, owner.groupId(), "it_operator");

        var holderReady = new CountDownLatch(1);
        var releaseHolder = new CountDownLatch(1);
        var workerStarted = new CountDownLatch(1);
        try (var pool = Executors.newFixedThreadPool(2)) {
            var holder = pool.submit(() ->
                    inTransaction(() -> {
                        manager.createNativeQuery("""
                                SELECT id FROM users WHERE id=:target FOR UPDATE
                                """).setParameter("target", target).getSingleResult();
                        holderReady.countDown();
                        try {
                            if (!releaseHolder.await(25, TimeUnit.SECONDS)) {
                                throw new IllegalStateException("Synthetic user row lock expired");
                            }
                        } catch (InterruptedException error) {
                            Thread.currentThread().interrupt();
                            throw new IllegalStateException(error);
                        }
                    }));
            try {
                assertTrue(holderReady.await(15, TimeUnit.SECONDS));
                var attempt = pool.submit(() -> {
                    workerStarted.countDown();
                    return assertThrows(AccessDeniedException.class, () ->
                            inTransaction(() -> sessions.rotateAllSessions(
                                    owner.userId(), target, owner.groupId(), 0L)));
                });
                assertTrue(workerStarted.await(15, TimeUnit.SECONDS));

                // Observe a genuine PostgreSQL lock wait, not sequential
                // grant removal before the revocation attempt even begins.
                boolean blocked = false;
                long deadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(15);
                while (System.nanoTime() < deadline) {
                    long waits = ((Number) manager.createNativeQuery("""
                            SELECT COUNT(*) FROM pg_stat_activity
                            WHERE datname=current_database()
                              AND wait_event_type='Lock'
                              AND query LIKE '%ORDER BY u.id FOR UPDATE OF u%'
                            """).getSingleResult()).longValue();
                    if (waits > 0) {
                        blocked = true;
                        break;
                    }
                    Thread.sleep(50);
                }
                assertTrue(blocked, "Must observe actual PostgreSQL user-row lock wait");
                inTransaction(() -> assertEquals(1, manager.createNativeQuery("""
                        DELETE FROM user_role_scopes
                        WHERE user_id=:owner AND device_group_id=:group
                          AND role_id=(SELECT id FROM roles
                                       WHERE code='owner_security_admin')
                        """).setParameter("owner", owner.userId())
                        .setParameter("group", owner.groupId()).executeUpdate()));
                releaseHolder.countDown();
                holder.get(25, TimeUnit.SECONDS);
                attempt.get(25, TimeUnit.SECONDS);
            } finally {
                releaseHolder.countDown();
            }
        }
        assertEquals(0L, sessionVersion(target));
        assertEquals(0L, auditCount("admin.sessions.revoke"));
    }

}
