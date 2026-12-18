package com.lanveriq.server.enrollment;

import static org.junit.jupiter.api.Assertions.assertArrayEquals;
import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.lanveriq.server.security.AdminPrincipal;
import com.lanveriq.server.security.AdminAuthenticationAudit;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.attribute.PosixFilePermissions;
import org.junit.jupiter.api.io.TempDir;
import org.springframework.security.authentication.AuthenticationProvider;
import org.springframework.security.authentication.BadCredentialsException;
import org.springframework.security.crypto.password.PasswordEncoder;
import jakarta.persistence.EntityManager;
import java.math.BigInteger;
import java.security.KeyPair;
import java.security.cert.X509Certificate;
import java.time.Clock;
import java.util.Date;
import java.util.List;
import java.io.StringWriter;
import java.security.KeyPairGenerator;
import java.security.spec.ECGenParameterSpec;
import java.time.Duration;
import java.time.Instant;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;
import java.util.UUID;
import org.bouncycastle.asn1.x500.X500Name;
import org.bouncycastle.asn1.x509.BasicConstraints;
import org.bouncycastle.asn1.x509.ExtendedKeyUsage;
import org.bouncycastle.asn1.x509.Extension;
import org.bouncycastle.asn1.x509.GeneralName;
import org.bouncycastle.asn1.x509.GeneralNames;
import org.bouncycastle.asn1.x509.KeyPurposeId;
import org.bouncycastle.asn1.x509.KeyUsage;
import org.bouncycastle.cert.jcajce.JcaX509CertificateConverter;
import org.bouncycastle.cert.jcajce.JcaX509v3CertificateBuilder;
import org.bouncycastle.openssl.jcajce.JcaPEMWriter;
import org.bouncycastle.operator.jcajce.JcaContentSignerBuilder;
import org.bouncycastle.pkcs.jcajce.JcaPKCS10CertificationRequestBuilder;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.testcontainers.service.connection.ServiceConnection;
import org.mockito.Mockito;
import org.springframework.security.access.AccessDeniedException;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.transaction.IllegalTransactionStateException;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.TransactionDefinition;
import org.springframework.transaction.support.TransactionTemplate;
import org.testcontainers.junit.jupiter.Container;
import org.testcontainers.junit.jupiter.Testcontainers;
import org.testcontainers.postgresql.PostgreSQLContainer;

/**
 * Opt-in synthetic PostgreSQL-only registration transaction tests. The scoped
 * token/CSR lifecycle test uses real ephemeral PKIX leaf validation; other
 * transaction fault tests use fixture metadata. No deployed CA, real admin
 * login or Agent ingress is created.
 */
@Testcontainers
@SpringBootTest(webEnvironment = SpringBootTest.WebEnvironment.NONE, properties = {
        "lanveriq.bootstrap.enabled=false",
        "lanveriq.console.auth.enabled=false",
        "lanveriq.client-cert-registration.enabled=false",
        "spring.flyway.target=35"
})
class PostgreSqlCertificateRegistrationIT {

    @Container
    @ServiceConnection
    static PostgreSQLContainer postgres = new PostgreSQLContainer("postgres:18.7")
            .withDatabaseName("lanveriq_certificate_synthetic")
            .withUsername("lanveriq_test")
            .withPassword("synthetic-test-only");

    @Autowired
    private JpaDeviceCertificateRegistrationRepository registration;

    @Autowired
    private EnrollmentTokenIssuer tokenIssuer;

    @Autowired
    private JpaEnrollmentTokenRepository developmentTokens;

    @Autowired
    private JpaPendingEnrollmentRepository developmentPairs;

    @Autowired
    private AuthenticatedEnrollmentTokenIssuer scopedTokens;

    @Autowired
    private EnrollmentSelectionService selection;

    @Autowired
    private PendingEnrollmentService pendingEnrollment;

    @Autowired
    private EntityManager manager;

    @Autowired
    private PlatformTransactionManager txManager;

    @Autowired private AuthenticationProvider realAuthenticationProvider;
    @Autowired private PasswordEncoder passwordEncoder;
    @Autowired private AdminAuthenticationAudit authenticationAudit;

    private UUID deviceId;
    private UUID adminId;
    private UUID groupId;
    private String csrSpkiSha256;

    private TransactionTemplate transaction() {
        return new TransactionTemplate(txManager);
    }

    @BeforeEach
    void createIsolatedSyntheticPendingEnrollmentAndOwner() {
        // Flyway V3 forbids reusing a CSR public key between test devices.
        csrSpkiSha256 = UUID.randomUUID().toString().replace("-", "")
                + UUID.randomUUID().toString().replace("-", "");
        transaction().executeWithoutResult(ignored -> {
            groupId = (UUID) manager.createNativeQuery("""
                    INSERT INTO device_groups (name) VALUES(:name) RETURNING id
                    """).setParameter("name", "registration-" + UUID.randomUUID())
                    .getSingleResult();
            adminId = (UUID) manager.createNativeQuery("""
                    INSERT INTO users(normalized_login,password_hash)
                    VALUES(:login,'synthetic-not-an-authentication-secret') RETURNING id
                    """).setParameter("login", "registration." + UUID.randomUUID())
                    .getSingleResult();
            manager.createNativeQuery("""
                    INSERT INTO user_role_scopes(user_id,role_id,device_group_id)
                    SELECT :admin, id, :group FROM roles
                    WHERE code='owner_security_admin'
                    """).setParameter("admin", adminId).setParameter("group", groupId)
                    .executeUpdate();
            deviceId = (UUID) manager.createNativeQuery("""
                    INSERT INTO devices(group_id,enrollment_state)
                    VALUES(:group,'pending_certificate') RETURNING id
                    """).setParameter("group", groupId).getSingleResult();
            manager.createNativeQuery("""
                    INSERT INTO device_enrollment_csrs
                        (device_id,csr_pem_public,csr_sha256_digest,
                         csr_spki_digest,pending_expires_at)
                    VALUES (:device,'synthetic-csr-public-only',:sha,:spki,
                            clock_timestamp()+INTERVAL '1 hour')
                    """).setParameter("device", deviceId)
                    .setParameter("sha", "a".repeat(64))
                    .setParameter("spki", csrSpkiSha256).executeUpdate();
        });
    }

    private UUID[] createEmptyDevelopmentScope() {
        return transaction().execute(ignored -> {
            UUID group = (UUID) manager.createNativeQuery("""
                    INSERT INTO device_groups(name) VALUES(:name) RETURNING id
                    """).setParameter("name", "dev-scope-" + UUID.randomUUID()).getSingleResult();
            UUID actor = (UUID) manager.createNativeQuery("""
                    INSERT INTO users(normalized_login,password_hash)
                    VALUES(:login,'synthetic-not-an-authentication-secret') RETURNING id
                    """).setParameter("login", "dev-scope." + UUID.randomUUID()).getSingleResult();
            manager.createNativeQuery("""
                    INSERT INTO user_role_scopes(user_id,role_id,device_group_id)
                    SELECT :actor,id,:group FROM roles WHERE code='owner_security_admin'
                    """).setParameter("actor", actor).setParameter("group", group).executeUpdate();
            return new UUID[]{actor, group};
        });
    }

    @Test
    void emptyDevelopmentScopeRequiresExactExclusiveLiveActorAndEmptyGroup() {
        // Keep existing populated group/device intact, use separate synthetic rows.
        UUID[] candidate = createEmptyDevelopmentScope();
        UUID actor = candidate[0], group = candidate[1];
        assertThrows(AccessDeniedException.class,
                () -> selection.requireEmptyDevelopmentScope(actor, group));
        AdminPrincipal principal = Mockito.mock(AdminPrincipal.class);
        Mockito.when(principal.isEnabled()).thenReturn(true);
        Mockito.when(principal.userId()).thenReturn(actor);
        SecurityContextHolder.getContext().setAuthentication(
                UsernamePasswordAuthenticationToken.authenticated(principal, null, List.of()));
        try {
            selection.requireEmptyDevelopmentScope(actor, group);
            assertThrows(AccessDeniedException.class,
                    () -> selection.requireEmptyDevelopmentScope(adminId, group));
            assertThrows(AccessDeniedException.class,
                    () -> selection.requireEmptyDevelopmentScope(actor, groupId));
            assertThrows(AccessDeniedException.class,
                    () -> selection.requireEmptyDevelopmentScope(actor, UUID.randomUUID()));
            rejectDevelopmentScopeMutation(actor, group, () -> manager.createNativeQuery("""
                    INSERT INTO user_role_scopes(user_id,role_id,device_group_id)
                    SELECT :actor,id,:group FROM roles WHERE code='security_auditor'
                    """).setParameter("actor", actor).setParameter("group", group).executeUpdate());
            rejectDevelopmentScopeMutation(actor, group, () -> manager.createNativeQuery("""
                    INSERT INTO user_role_scopes(user_id,role_id,device_group_id)
                    SELECT :actor,id,:group FROM roles WHERE code='owner_security_admin'
                    """).setParameter("actor", actor).setParameter("group", groupId).executeUpdate());
            rejectDevelopmentScopeMutation(actor, group, () -> manager.createNativeQuery("""
                    INSERT INTO user_role_scopes(user_id,role_id,device_group_id)
                    SELECT :actor,id,:group FROM roles WHERE code='it_operator'
                    """).setParameter("actor", adminId).setParameter("group", group).executeUpdate());
            rejectDevelopmentScopeMutation(actor, group, () -> manager.createNativeQuery("""
                    INSERT INTO user_data_grants(user_id,device_group_id,classification,granted_by)
                    VALUES(:actor,:group,'internal_operational',:actor)
                    """).setParameter("actor", actor).setParameter("group", group).executeUpdate());
            rejectDevelopmentScopeMutation(actor, group, () -> manager.createNativeQuery("""
                    UPDATE users SET session_version=session_version+1 WHERE id=:actor
                    """).setParameter("actor", actor).executeUpdate());
            rejectDevelopmentScopeMutation(actor, group, () -> manager.createNativeQuery("""
                    UPDATE users SET disabled_at=clock_timestamp() WHERE id=:actor
                    """).setParameter("actor", actor).executeUpdate());
            rejectDevelopmentScopeMutation(actor, group, () -> manager.createNativeQuery("""
                    INSERT INTO devices(group_id,enrollment_state) VALUES(:group,'retired')
                    """).setParameter("group", group).executeUpdate());
            rejectDevelopmentScopeMutation(actor, group, () -> manager.createNativeQuery("""
                    INSERT INTO enrollment_tokens(token_sha256,group_id,policy_notice_version,
                        expires_at,consumed_at,created_by)
                    VALUES(decode(:digest,'hex'),:group,1,
                        clock_timestamp()-INTERVAL '1 minute',clock_timestamp()-INTERVAL '2 minutes',:actor)
                    """).setParameter("digest", UUID.randomUUID().toString().replace("-", "")
                            + UUID.randomUUID().toString().replace("-", ""))
                    .setParameter("group", group).setParameter("actor", actor).executeUpdate());
            selection.requireEmptyDevelopmentScope(actor, group);
            assertEquals("pending_certificate", manager.createNativeQuery("""
                    SELECT enrollment_state FROM devices WHERE id=:device
                    """).setParameter("device", deviceId).getSingleResult());
            assertEquals(0L, count("credentials"));
            assertEquals(0L, count("audit"));
        } finally {
            SecurityContextHolder.clearContext();
        }
    }

    @Test
    void lockedDevelopmentScopeRequiresWritableReadCommittedOuterTransaction() {
        UUID[] candidate = createEmptyDevelopmentScope();
        UUID actor = candidate[0], group = candidate[1];
        AdminPrincipal principal = Mockito.mock(AdminPrincipal.class);
        Mockito.when(principal.isEnabled()).thenReturn(true);
        Mockito.when(principal.userId()).thenReturn(actor);
        SecurityContextHolder.getContext().setAuthentication(
                UsernamePasswordAuthenticationToken.authenticated(principal, null, List.of()));
        try {
            assertThrows(IllegalTransactionStateException.class,
                    () -> selection.requireLockedEmptyDevelopmentScope(actor, group));
            var readOnly = transaction();
            readOnly.setReadOnly(true);
            assertThrows(AccessDeniedException.class, () -> readOnly.executeWithoutResult(
                    ignored -> selection.requireLockedEmptyDevelopmentScope(actor, group)));
            var repeatable = transaction();
            repeatable.setIsolationLevel(TransactionDefinition.ISOLATION_REPEATABLE_READ);
            assertThrows(AccessDeniedException.class, () -> repeatable.executeWithoutResult(
                    ignored -> selection.requireLockedEmptyDevelopmentScope(actor, group)));
            transaction().executeWithoutResult(
                    ignored -> selection.requireLockedEmptyDevelopmentScope(actor, group));
            // The lock-only precondition is not an approval or token grant.
            selection.requireEmptyDevelopmentScope(actor, group);
            assertEquals(0L, count("credentials"));
            assertEquals(0L, count("audit"));
        } finally {
            SecurityContextHolder.clearContext();
        }
    }

    @Test
    void lockedDevelopmentScopeRechecksAfterRealConcurrentGroupLockWait() throws Exception {
        UUID[] candidate = createEmptyDevelopmentScope();
        UUID actor = candidate[0], group = candidate[1];
        AdminPrincipal principal = Mockito.mock(AdminPrincipal.class);
        Mockito.when(principal.isEnabled()).thenReturn(true);
        Mockito.when(principal.userId()).thenReturn(actor);
        var holderHasLock = new CountDownLatch(1);
        var releaseHolder = new CountDownLatch(1);
        try (var pool = Executors.newFixedThreadPool(2)) {
            var holder = pool.submit(() -> transaction().executeWithoutResult(ignored -> {
                manager.createNativeQuery("""
                        SELECT id FROM device_groups WHERE id=:group FOR UPDATE
                        """).setParameter("group", group).getSingleResult();
                holderHasLock.countDown();
                try {
                    if (!releaseHolder.await(25, TimeUnit.SECONDS)) {
                        throw new IllegalStateException("Synthetic group lock timed out");
                    }
                } catch (InterruptedException error) {
                    Thread.currentThread().interrupt();
                    throw new IllegalStateException(error);
                }
                // Change only this disposable group's state before the waiter
                // can acquire its lock. The first read saw an empty group.
                manager.createNativeQuery("""
                        INSERT INTO devices(group_id,enrollment_state) VALUES(:group,'retired')
                        """).setParameter("group", group).executeUpdate();
            }));
            try {
                assertTrue(holderHasLock.await(15, TimeUnit.SECONDS));
                var attempt = pool.submit(() -> {
                    SecurityContextHolder.getContext().setAuthentication(
                            UsernamePasswordAuthenticationToken.authenticated(principal, null, List.of()));
                    try {
                        return assertThrows(AccessDeniedException.class, () ->
                                transaction().executeWithoutResult(ignored ->
                                        selection.requireLockedEmptyDevelopmentScope(actor, group)));
                    } finally {
                        SecurityContextHolder.clearContext();
                    }
                });
                boolean blocked = false;
                long deadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(15);
                while (System.nanoTime() < deadline) {
                    long waits = ((Number) manager.createNativeQuery("""
                            SELECT COUNT(*) FROM pg_stat_activity
                            WHERE datname=current_database() AND wait_event_type='Lock'
                              AND query LIKE '%PF01 locked development group%'
                            """).getSingleResult()).longValue();
                    if (waits > 0) {
                        blocked = true;
                        break;
                    }
                    Thread.sleep(50);
                }
                assertTrue(blocked, "Must observe actual development group lock wait");
                releaseHolder.countDown();
                holder.get(25, TimeUnit.SECONDS);
                attempt.get(25, TimeUnit.SECONDS);
            } finally {
                releaseHolder.countDown();
            }
        }
        assertEquals(1L, ((Number) manager.createNativeQuery("""
                SELECT COUNT(*) FROM devices WHERE group_id=:group AND enrollment_state='retired'
                """).setParameter("group", group).getSingleResult()).longValue());
        assertEquals(0L, ((Number) manager.createNativeQuery("""
                SELECT COUNT(*) FROM enrollment_tokens WHERE group_id=:group OR created_by=:actor
                """).setParameter("group", group).setParameter("actor", actor).getSingleResult()).longValue());
        assertEquals("pending_certificate", manager.createNativeQuery("""
                SELECT enrollment_state FROM devices WHERE id=:device
                """).setParameter("device", deviceId).getSingleResult());
        assertEquals(0L, count("credentials"));
        assertEquals(0L, count("audit"));
    }

    private DevelopmentEnrollmentApproval.IssueTokenApproval syntheticIssueWindow(
            UUID actor, UUID group, long actionExpires, long baselineExpires) {
        long now = Instant.now().getEpochSecond();
        return new DevelopmentEnrollmentApproval.IssueTokenApproval(
                new DevelopmentEnrollmentApproval.Baseline(1000, actor, group, 0,
                        now - 60, baselineExpires),
                UUID.randomUUID(), 1, 300, now - 30, actionExpires);
    }

    private long timeoutMillis(String name) {
        return ((Number) manager.createNativeQuery("""
                SELECT CAST(setting AS bigint) FROM pg_settings WHERE name=:name
                """).setParameter("name", name).getSingleResult()).longValue();
    }

    @Test
    void developmentIssueBudgetPreservesStricterLimitsAndRejectsExpiredWindow() {
        UUID[] candidate = createEmptyDevelopmentScope();
        long now = Instant.now().getEpochSecond();
        var approval = syntheticIssueWindow(candidate[0], candidate[1], now + 60, now + 600);
        long[] initial = transaction().execute(ignored -> new long[]{
                timeoutMillis("lock_timeout"), timeoutMillis("statement_timeout"),
                timeoutMillis("transaction_timeout")});
        transaction().executeWithoutResult(ignored -> {
            manager.createNativeQuery("SET LOCAL lock_timeout='250ms'").executeUpdate();
            manager.createNativeQuery("SET LOCAL statement_timeout='1500ms'").executeUpdate();
            manager.createNativeQuery("SET LOCAL transaction_timeout='5s'").executeUpdate();
            selection.applyDevelopmentIssueBudget(approval);
            assertEquals(250L, timeoutMillis("lock_timeout"));
            assertEquals(1500L, timeoutMillis("statement_timeout"));
            assertTrue(timeoutMillis("transaction_timeout") > 0
                    && timeoutMillis("transaction_timeout") <= 5000);
            assertTrue(selection.requireDevelopmentIssueWindow(approval) > 0);
        });
        transaction().executeWithoutResult(ignored -> {
            assertEquals(initial[0], timeoutMillis("lock_timeout"));
            assertEquals(initial[1], timeoutMillis("statement_timeout"));
            assertEquals(initial[2], timeoutMillis("transaction_timeout"));
        });
        assertThrows(AccessDeniedException.class, () -> transaction().executeWithoutResult(
                ignored -> selection.applyDevelopmentIssueBudget(
                        syntheticIssueWindow(candidate[0], candidate[1], now - 1, now + 600))));
        assertThrows(AccessDeniedException.class, () -> transaction().executeWithoutResult(
                ignored -> selection.applyDevelopmentIssueBudget(
                        syntheticIssueWindow(candidate[0], candidate[1], now + 60, now + 299))));
    }

    @Test
    @org.junit.jupiter.api.Timeout(35)
    void developmentIssueBudgetCancelsRealLockWaitAndRollsBack() throws Exception {
        UUID[] candidate = createEmptyDevelopmentScope();
        UUID actor = candidate[0], group = candidate[1];
        AdminPrincipal principal = Mockito.mock(AdminPrincipal.class);
        Mockito.when(principal.isEnabled()).thenReturn(true);
        Mockito.when(principal.userId()).thenReturn(actor);
        long now = Instant.now().getEpochSecond();
        var approval = syntheticIssueWindow(actor, group, now + 60, now + 600);
        long[] initial = transaction().execute(ignored -> new long[]{
                timeoutMillis("lock_timeout"), timeoutMillis("statement_timeout"),
                timeoutMillis("transaction_timeout")});
        UUID transientGroup = UUID.randomUUID();
        var holderHasLock = new CountDownLatch(1);
        var releaseHolder = new CountDownLatch(1);
        try (var pool = Executors.newSingleThreadExecutor()) {
            var holder = pool.submit(() -> transaction().executeWithoutResult(ignored -> {
                manager.createNativeQuery("SELECT id FROM device_groups WHERE id=:group FOR UPDATE")
                        .setParameter("group", group).getSingleResult();
                holderHasLock.countDown();
                try {
                    if (!releaseHolder.await(20, TimeUnit.SECONDS)) {
                        throw new IllegalStateException("Synthetic group lock timed out");
                    }
                } catch (InterruptedException error) {
                    Thread.currentThread().interrupt();
                    throw new IllegalStateException(error);
                }
            }));
            try {
                assertTrue(holderHasLock.await(10, TimeUnit.SECONDS));
                SecurityContextHolder.getContext().setAuthentication(
                        UsernamePasswordAuthenticationToken.authenticated(principal, null, List.of()));
                var failure = assertThrows(RuntimeException.class,
                        () -> transaction().executeWithoutResult(ignored -> {
                            manager.createNativeQuery("""
                                    INSERT INTO device_groups(id,name) VALUES(:id,:name)
                                    """).setParameter("id", transientGroup)
                                    .setParameter("name", "budget-rollback-" + transientGroup).executeUpdate();
                            manager.createNativeQuery("SET LOCAL lock_timeout='250ms'").executeUpdate();
                            selection.applyDevelopmentIssueBudget(approval);
                            selection.requireLockedEmptyDevelopmentScope(actor, group);
                        }));
                boolean timedOut = false;
                for (Throwable cause = failure; cause != null; cause = cause.getCause()) {
                    if (cause instanceof java.sql.SQLException sql && "55P03".equals(sql.getSQLState())) {
                        timedOut = true;
                        break;
                    }
                }
                assertTrue(timedOut, "Expected actual PostgreSQL lock timeout SQLSTATE 55P03");
            } finally {
                SecurityContextHolder.clearContext();
                releaseHolder.countDown();
            }
            holder.get(10, TimeUnit.SECONDS);
        }
        transaction().executeWithoutResult(ignored -> {
            assertEquals(initial[0], timeoutMillis("lock_timeout"));
            assertEquals(initial[1], timeoutMillis("statement_timeout"));
            assertEquals(initial[2], timeoutMillis("transaction_timeout"));
            assertEquals(0L, ((Number) manager.createNativeQuery(
                    "SELECT count(*) FROM device_groups WHERE id=:id")
                    .setParameter("id", transientGroup).getSingleResult()).longValue());
            assertEquals("pending_certificate", manager.createNativeQuery(
                    "SELECT enrollment_state FROM devices WHERE id=:device")
                    .setParameter("device", deviceId).getSingleResult());
        });
        assertEquals(0L, count("credentials"));
        assertEquals(0L, count("audit"));
    }

    @Test
    @org.junit.jupiter.api.Timeout(20)
    void developmentIssueBudgetRejectsAlreadyArmedLongerTimer() {
        UUID[] candidate = createEmptyDevelopmentScope();
        long now = Instant.now().getEpochSecond();
        var approval = syntheticIssueWindow(candidate[0], candidate[1], now + 60, now + 600);
        // PostgreSQL does not rearm an active timer when changing from one
        // positive value to another. The precondition must not report a
        // narrower effective deadline based only on SHOW.
        assertThrows(AccessDeniedException.class, () -> transaction().executeWithoutResult(ignored -> {
            manager.createNativeQuery("SET LOCAL transaction_timeout='30s'").executeUpdate();
            selection.applyDevelopmentIssueBudget(approval);
        }));
        transaction().executeWithoutResult(ignored -> {
            assertEquals(0L, timeoutMillis("transaction_timeout"));
            assertEquals(1, ((Number) manager.createNativeQuery("SELECT 1").getSingleResult()).intValue());
        });
    }

    @Test
    @org.junit.jupiter.api.Timeout(25)
    void developmentIssueBudgetTerminatesWholeTransactionAndRecoversPool() {
        UUID[] candidate = createEmptyDevelopmentScope();
        long now = Instant.now().getEpochSecond();
        var approval = syntheticIssueWindow(candidate[0], candidate[1], now + 60, now + 600);
        UUID transientGroup = UUID.randomUUID();
        var failedPid = new java.util.concurrent.atomic.AtomicInteger();
        var sqlFailure = new java.util.concurrent.atomic.AtomicReference<Throwable>();
        assertThrows(RuntimeException.class, () -> transaction().executeWithoutResult(ignored -> {
            failedPid.set(((Number) manager.createNativeQuery("SELECT pg_backend_pid()")
                    .getSingleResult()).intValue());
            manager.createNativeQuery("""
                    INSERT INTO device_groups(id,name) VALUES(:id,:name)
                    """).setParameter("id", transientGroup)
                    .setParameter("name", "whole-timeout-" + transientGroup).executeUpdate();
            manager.createNativeQuery("SET LOCAL transaction_timeout='1500ms'").executeUpdate();
            selection.applyDevelopmentIssueBudget(approval);
            assertEquals(1500L, timeoutMillis("transaction_timeout"));
            // Each statement fits the per-statement budget but the sum does
            // not fit the already armed whole-transaction timer.
            try {
                for (int i = 0; i < 6; i++) {
                    manager.createNativeQuery("SELECT 1 FROM pg_sleep(0.4)").getSingleResult();
                }
            } catch (RuntimeException failure) {
                sqlFailure.set(failure);
                throw failure;
            }
        }));
        boolean timedOut = false;
        for (Throwable cause = sqlFailure.get(); cause != null; cause = cause.getCause()) {
            if (cause instanceof java.sql.SQLException sql && "25P04".equals(sql.getSQLState())) {
                timedOut = true;
                break;
            }
        }
        assertTrue(timedOut, "Expected real PostgreSQL transaction timeout SQLSTATE 25P04");
        transaction().executeWithoutResult(ignored -> {
            assertTrue(failedPid.get() != ((Number) manager.createNativeQuery("SELECT pg_backend_pid()")
                    .getSingleResult()).intValue(), "Terminated backend must not be reused");
            assertEquals(0L, timeoutMillis("transaction_timeout"));
            assertEquals(0L, ((Number) manager.createNativeQuery(
                    "SELECT count(*) FROM device_groups WHERE id=:id")
                    .setParameter("id", transientGroup).getSingleResult()).longValue());
            assertEquals("pending_certificate", manager.createNativeQuery(
                    "SELECT enrollment_state FROM devices WHERE id=:device")
                    .setParameter("device", deviceId).getSingleResult());
        });
        assertEquals(0L, count("credentials"));
        assertEquals(0L, count("audit"));
    }

    @Test
    @org.junit.jupiter.api.Timeout(20)
    void developmentIssueWindowUsesFreshDatabaseClockAfterLock() {
        UUID[] candidate = createEmptyDevelopmentScope();
        UUID actor = candidate[0], group = candidate[1];
        AdminPrincipal principal = Mockito.mock(AdminPrincipal.class);
        Mockito.when(principal.isEnabled()).thenReturn(true);
        Mockito.when(principal.userId()).thenReturn(actor);
        SecurityContextHolder.getContext().setAuthentication(
                UsernamePasswordAuthenticationToken.authenticated(principal, null, List.of()));
        UUID transientGroup = UUID.randomUUID();
        try {
            assertThrows(AccessDeniedException.class, () -> transaction().executeWithoutResult(ignored -> {
                long now = ((Number) manager.createNativeQuery("""
                        SELECT CAST(floor(extract(epoch FROM clock_timestamp())) AS bigint)
                        """).getSingleResult()).longValue();
                var approval = syntheticIssueWindow(actor, group, now + 2, now + 600);
                assertTrue(selection.requireDevelopmentIssueWindow(approval) > 0);
                selection.requireLockedEmptyDevelopmentScope(actor, group);
                manager.createNativeQuery("""
                        INSERT INTO device_groups(id,name) VALUES(:id,:name)
                        """).setParameter("id", transientGroup)
                        .setParameter("name", "expiry-rollback-" + transientGroup).executeUpdate();
                // Isolate the fresh-clock predicate from the timeout timer:
                // after the synthetic pause, transaction_timestamp is still
                // before expiry but clock_timestamp is no longer valid.
                manager.createNativeQuery("SELECT 1 FROM pg_sleep(2.1)").getSingleResult();
                assertEquals(Boolean.TRUE, manager.createNativeQuery("""
                        SELECT transaction_timestamp() < to_timestamp(:deadline)
                        """).setParameter("deadline", approval.expires()).getSingleResult());
                selection.requireDevelopmentIssueWindow(approval);
            }));
        } finally {
            SecurityContextHolder.clearContext();
        }
        transaction().executeWithoutResult(ignored -> assertEquals(0L,
                ((Number) manager.createNativeQuery("SELECT count(*) FROM device_groups WHERE id=:id")
                        .setParameter("id", transientGroup).getSingleResult()).longValue()));
        assertEquals(0L, count("credentials"));
        assertEquals(0L, count("audit"));
    }


    private DevelopmentEnrollmentApproval.IssueTokenApproval persistableIssue(UUID[] scope, UUID id) {
        long now = Instant.now().getEpochSecond();
        var synthetic = syntheticIssueWindow(scope[0], scope[1], now + 60, now + 600);
        return new DevelopmentEnrollmentApproval.IssueTokenApproval(synthetic.baseline(), id,
                synthetic.noticeVersion(), synthetic.lifetimeSeconds(), synthetic.notBefore(), synthetic.expires());
    }

    private UUID developmentApprovalId() {
        return (UUID) manager.createNativeQuery("SELECT uuidv7()").getSingleResult();
    }

    // A deliberately synthetic record exercises the real locked DB write;
    // it is not a root-file or production authorization fixture.
    private UUID persistDevelopmentIssue(DevelopmentEnrollmentApproval.IssueTokenApproval approval,
                                         byte[] verifier) {
        AdminPrincipal principal = Mockito.mock(AdminPrincipal.class);
        Mockito.when(principal.isEnabled()).thenReturn(true);
        Mockito.when(principal.userId()).thenReturn(approval.baseline().admin());
        SecurityContextHolder.getContext().setAuthentication(
                UsernamePasswordAuthenticationToken.authenticated(principal, null, List.of()));
        try {
            return transaction().execute(ignored -> {
                selection.requireFreshDevelopmentIssueTimer();
                selection.applyDevelopmentIssueBudget(approval);
                selection.requireLockedEmptyDevelopmentScope(
                        approval.baseline().admin(), approval.baseline().group());
                selection.requireDevelopmentIssueWindow(approval);
                return developmentTokens.insertApprovedDevelopment(approval, verifier);
            });
        } finally {
            SecurityContextHolder.clearContext();
        }
    }

    private long developmentIssueCount(UUID approval) {
        return ((Number) manager.createNativeQuery("""
                SELECT count(*) FROM development_enrollment_issue_receipts WHERE approval_id=:approval
                """).setParameter("approval", approval).getSingleResult()).longValue();
    }

    private long developmentGroupTokenCount(UUID group) {
        return ((Number) manager.createNativeQuery("""
                SELECT count(*) FROM enrollment_tokens WHERE group_id=:group
                """).setParameter("group", group).getSingleResult()).longValue();
    }

    @Test
    void approvedDevelopmentIssueCommitsExactReceiptAuditAndRejectsCrossScopeReplay() throws Exception {
        UUID[] first = createEmptyDevelopmentScope();
        UUID[] other = createEmptyDevelopmentScope();
        UUID approvalId = developmentApprovalId();
        var approval = persistableIssue(first, approvalId);
        var secret = new EnrollmentTokenCodec().generate();
        UUID token = persistDevelopmentIssue(approval, secret.verifier());
        assertEquals(1L, developmentIssueCount(approvalId));
        assertEquals(Boolean.TRUE, manager.createNativeQuery("""
                SELECT EXISTS (
                    SELECT 1 FROM enrollment_tokens t
                    JOIN development_enrollment_issue_receipts r
                      ON r.token_id=t.id AND r.approval_id=t.development_approval_id
                    JOIN admin_access_log a ON a.resource_id=t.id
                    WHERE t.id=:token AND r.approval_id=:approval
                      AND t.created_by=:actor AND t.group_id=:group
                      AND r.admin_id=t.created_by AND r.group_id=t.group_id
                      AND r.session_version=0 AND r.notice_version=t.policy_notice_version
                      AND r.consumed_at>=t.created_at AND r.consumed_at<r.action_expires
                      AND t.expires_at=t.created_at+INTERVAL '300 seconds'
                      AND t.expires_at<=r.baseline_expires AND t.consumed_at IS NULL
                      AND a.principal_id=r.admin_id AND a.device_group_id=r.group_id
                      AND a.action='development_enrollment_token.issue' AND a.outcome='allowed'
                )
                """).setParameter("token", token).setParameter("approval", approvalId)
                .setParameter("actor", first[0]).setParameter("group", first[1]).getSingleResult());
        assertThrows(AccessDeniedException.class, () -> persistDevelopmentIssue(approval,
                new EnrollmentTokenCodec().generate().verifier()));
        // Same independently assigned ID, even with a different empty scope,
        // is globally one-use after commit, not a per-group replay cache.
        assertThrows(AccessDeniedException.class, () -> persistDevelopmentIssue(
                persistableIssue(other, approvalId), new EnrollmentTokenCodec().generate().verifier()));
        assertEquals(0L, developmentGroupTokenCount(other[1]));
        assertThrows(AccessDeniedException.class, () ->
                pendingEnrollment.register(secret.plaintext(), 1, syntheticP256Csr()));
        assertEquals(1L, developmentGroupTokenCount(first[1]));
        assertEquals(Boolean.TRUE, manager.createNativeQuery("""
                SELECT consumed_at IS NULL FROM enrollment_tokens WHERE id=:id
                """).setParameter("id", token).getSingleResult());
        assertEquals(1L, developmentIssueCount(approvalId));
        assertEquals(0L, count("credentials"));
        assertEquals(0L, count("audit"));
    }

    @Test
    void approvedDevelopmentIssueAuditSuppressionRollsBackAndAllowsSameApprovalRetry() {
        UUID[] scope = createEmptyDevelopmentScope();
        UUID approvalId = developmentApprovalId();
        var approval = persistableIssue(scope, approvalId);
        transaction().executeWithoutResult(ignored -> {
            manager.createNativeQuery("""
                    CREATE FUNCTION synthetic_development_issue_audit_suppress()
                    RETURNS trigger LANGUAGE plpgsql AS $$
                    BEGIN
                      IF NEW.action='development_enrollment_token.issue' THEN RETURN NULL; END IF;
                      RETURN NEW;
                    END
                    $$
                    """).executeUpdate();
            manager.createNativeQuery("""
                    CREATE TRIGGER synthetic_development_issue_audit_suppress
                    BEFORE INSERT ON admin_access_log FOR EACH ROW
                    EXECUTE FUNCTION synthetic_development_issue_audit_suppress()
                    """).executeUpdate();
        });
        try {
            var failure = assertThrows(RuntimeException.class, () -> persistDevelopmentIssue(approval,
                    new EnrollmentTokenCodec().generate().verifier()));
            boolean suppressedAudit = false;
            for (Throwable cause = failure; cause != null; cause = cause.getCause()) {
                if (cause instanceof java.sql.SQLException sql
                        && "23514".equals(sql.getSQLState())
                        && sql.getMessage().contains("development issuance audit cannot be suppressed")) {
                    suppressedAudit = true;
                    break;
                }
            }
            assertTrue(suppressedAudit, "Must observe the exact database audit suppression rejection");
            assertEquals(0L, developmentIssueCount(approvalId));
            assertEquals(0L, developmentGroupTokenCount(scope[1]));
            assertEquals(0L, ((Number) manager.createNativeQuery("""
                    SELECT count(*) FROM admin_access_log
                    WHERE principal_id=:actor AND action='development_enrollment_token.issue'
                    """).setParameter("actor", scope[0]).getSingleResult()).longValue());
        } finally {
            transaction().executeWithoutResult(ignored -> {
                manager.createNativeQuery("""
                        DROP TRIGGER synthetic_development_issue_audit_suppress ON admin_access_log
                        """).executeUpdate();
                manager.createNativeQuery("""
                        DROP FUNCTION synthetic_development_issue_audit_suppress()
                        """).executeUpdate();
            });
        }
        persistDevelopmentIssue(approval, new EnrollmentTokenCodec().generate().verifier());
        assertEquals(1L, developmentIssueCount(approvalId));
        assertEquals(1L, developmentGroupTokenCount(scope[1]));
    }

    @Test
    void approvedDevelopmentIssueCannotEraseRebindOrCommitWithoutReceipt() {
        UUID[] scope = createEmptyDevelopmentScope();
        UUID approvalId = developmentApprovalId();
        UUID token = persistDevelopmentIssue(persistableIssue(scope, approvalId),
                new EnrollmentTokenCodec().generate().verifier());
        for (String sql : List.of(
                "DELETE FROM development_enrollment_issue_receipts WHERE approval_id=:id",
                "UPDATE development_enrollment_issue_receipts SET notice_version=2 WHERE approval_id=:id")) {
            assertThrows(RuntimeException.class, () -> transaction().executeWithoutResult(ignored ->
                    manager.createNativeQuery(sql).setParameter("id", approvalId).executeUpdate()));
        }
        for (String sql : List.of(
                "DELETE FROM enrollment_tokens WHERE id=:id",
                "UPDATE enrollment_tokens SET consumed_at=clock_timestamp() WHERE id=:id",
                "UPDATE enrollment_tokens SET development_approval_id=NULL WHERE id=:id",
                "DELETE FROM admin_access_log WHERE resource_id=:id")) {
            assertThrows(RuntimeException.class, () -> transaction().executeWithoutResult(ignored ->
                    manager.createNativeQuery(sql).setParameter("id", token).executeUpdate()));
        }
        assertThrows(RuntimeException.class, () -> transaction().executeWithoutResult(ignored ->
                manager.createNativeQuery("TRUNCATE development_enrollment_issue_receipts CASCADE").executeUpdate()));
        UUID[] other = createEmptyDevelopmentScope();
        UUID unbound = developmentApprovalId();
        // Direct SQL can insert the token row tentatively, but cannot commit
        // without its exact receipt. The deferred FK must abort the commit.
        assertThrows(RuntimeException.class, () -> transaction().executeWithoutResult(ignored -> {
            assertEquals(1, manager.createNativeQuery("""
                    INSERT INTO enrollment_tokens(token_sha256,group_id,policy_notice_version,
                        expires_at,created_by,development_approval_id)
                    VALUES(:digest,:group,1,clock_timestamp()+INTERVAL '5 minutes',:actor,:approval)
                    """).setParameter("digest", new EnrollmentTokenCodec().generate().verifier())
                    .setParameter("group", other[1]).setParameter("actor", other[0])
                    .setParameter("approval", unbound).executeUpdate());
        }));
        assertEquals(0L, developmentGroupTokenCount(other[1]));
        assertEquals(0L, developmentIssueCount(unbound));
        assertEquals(1L, developmentIssueCount(approvalId));
        assertEquals(1L, developmentGroupTokenCount(scope[1]));
    }

    @Test
    void approvedDevelopmentIssueRejectsUnknownTimerAndMissingIndependentRecord() {
        UUID[] scope = createEmptyDevelopmentScope();
        assertThrows(AccessDeniedException.class, () -> transaction().executeWithoutResult(ignored -> {
            manager.createNativeQuery("SET LOCAL transaction_timeout='1500ms'").executeUpdate();
            selection.requireFreshDevelopmentIssueTimer();
        }));
        var auth = Mockito.mock(AdminPrincipal.class);
        Mockito.when(auth.isEnabled()).thenReturn(true);
        Mockito.when(auth.userId()).thenReturn(scope[0]);
        SecurityContextHolder.getContext().setAuthentication(
                UsernamePasswordAuthenticationToken.authenticated(auth, null, List.of()));
        try {
            // The actual runtime entrypoint rejects CI and missing independent
            // root records; no injected root file or synthetic bypass.
            assertThrows(AccessDeniedException.class, () ->
                    tokenIssuer.issueApprovedDevelopment(scope[1], 1, Duration.ofMinutes(5)));
        } finally {
            SecurityContextHolder.clearContext();
        }
        assertEquals(0L, developmentGroupTokenCount(scope[1]));
    }


    private DevelopmentEnrollmentApproval.PairApproval pairApproval(
            DevelopmentEnrollmentApproval.IssueTokenApproval issue, UUID token,
            CertificateSigningRequestValidator.ValidatedCsr csr, UUID id) {
        long now=Instant.now().getEpochSecond();
        return new DevelopmentEnrollmentApproval.PairApproval(issue.baseline(),id,issue.approvalId(),
                token,issue.noticeVersion(),csr.csrSha256Digest(),csr.spkiSha256Digest(),now-1,now+60);
    }

    private PendingEnrollmentRepository.PendingDevice persistPair(
            DevelopmentEnrollmentApproval.PairApproval a, byte[] verifier,
            CertificateSigningRequestValidator.ValidatedCsr csr) {
        // Only disposable synthetic DB evidence. No runtime approval file bypass.
        return transaction().execute(ignored -> {
            selection.requireFreshDevelopmentIssueTimer();
            selection.applyDevelopmentPairBudget(a);
            return developmentPairs.registerApprovedPair(a,verifier,csr);
        });
    }

    private long pairDeviceCount(UUID group) {
        return ((Number)manager.createNativeQuery("SELECT count(*) FROM devices WHERE group_id=:group")
                .setParameter("group",group).getSingleResult()).longValue();
    }

    @Test
    void approvedDevelopmentPairBindsTokenCsrDeviceAuditAndDeniesLegacyReview() throws Exception {
        var scope=createEmptyDevelopmentScope();
        var issue=persistableIssue(scope,developmentApprovalId());
        var secret=new EnrollmentTokenCodec().generate();
        UUID token=persistDevelopmentIssue(issue,secret.verifier());
        var csr=new CertificateSigningRequestValidator().validate(syntheticP256Csr());
        var pair=pairApproval(issue,token,csr,developmentApprovalId());
        assertThrows(AccessDeniedException.class,() -> persistPair(pair,
                new EnrollmentTokenCodec().generate().verifier(),csr));
        var otherCsr=new CertificateSigningRequestValidator().validate(syntheticP256Csr());
        assertThrows(AccessDeniedException.class,() -> persistPair(pair,secret.verifier(),otherCsr));
        assertThrows(AccessDeniedException.class,() -> persistPair(
                pairApproval(issue,token,csr,issue.approvalId()),secret.verifier(),csr));
        assertThrows(AccessDeniedException.class,() -> pendingEnrollment.registerApprovedDevelopment(
                secret.plaintext(),issue.noticeVersion(),csr.publicPem()));
        assertEquals(0L,pairDeviceCount(scope[1]));
        var result=persistPair(pair,secret.verifier(),csr);
        assertEquals(scope[1],result.deviceGroupId());
        assertEquals(Boolean.TRUE,manager.createNativeQuery("""
                SELECT EXISTS (
                  SELECT 1 FROM development_enrollment_pair_receipts p
                  JOIN development_enrollment_issue_receipts i ON i.approval_id=p.issue_approval_id
                  JOIN enrollment_tokens t ON t.id=p.token_id AND t.id=i.token_id
                  JOIN devices d ON d.id=p.device_id AND d.development_pair_approval_id=p.approval_id
                  JOIN device_enrollment_csrs c ON c.device_id=d.id
                  JOIN development_enrollment_approval_claims cl ON cl.approval_id=p.approval_id
                  JOIN admin_access_log a ON a.resource_id=d.id
                  WHERE p.approval_id=:approval AND d.id=:device
                    AND t.consumed_at=p.consumed_at AND d.group_id=i.group_id
                    AND c.csr_sha256_digest=p.csr_sha256 AND c.csr_spki_digest=p.spki_sha256
                    AND c.reviewed_by IS NULL AND d.enrollment_state='pending_certificate'
                    AND cl.action='pair' AND a.principal_id=i.admin_id AND a.device_group_id=i.group_id
                    AND a.action='development_enrollment_token.pair' AND a.outcome='allowed')
                """).setParameter("approval",pair.approvalId()).setParameter("device",result.deviceId())
                .getSingleResult());
        assertThrows(AccessDeniedException.class,() -> persistPair(pair,secret.verifier(),csr));
        assertThrows(AccessDeniedException.class,() -> persistPair(
                pairApproval(issue,token,csr,developmentApprovalId()),secret.verifier(),csr));
        assertThrows(AccessDeniedException.class,() -> transaction().execute(ignored ->
                registration.lockPendingForScopedAdmin(scope[0],result.deviceId())));
        for (String sql:List.of(
                "UPDATE devices SET enrollment_state='active' WHERE id=:id",
                "UPDATE device_enrollment_csrs SET reviewed_at=clock_timestamp() WHERE device_id=:id",
                "DELETE FROM development_enrollment_pair_receipts WHERE device_id=:id",
                "DELETE FROM admin_access_log WHERE resource_id=:id")) {
            assertThrows(RuntimeException.class,() -> transaction().executeWithoutResult(ignored ->
                    manager.createNativeQuery(sql).setParameter("id",result.deviceId()).executeUpdate()));
        }
        assertEquals(1L,pairDeviceCount(scope[1]));
        assertEquals(0L,count("credentials"));
        assertEquals(0L,count("audit"));
    }

    @Test
    void approvedDevelopmentPairAuditFailureRollsBackAllRowsAndRetainsToken() throws Exception {
        var scope=createEmptyDevelopmentScope();
        var issue=persistableIssue(scope,developmentApprovalId());
        var secret=new EnrollmentTokenCodec().generate();
        UUID token=persistDevelopmentIssue(issue,secret.verifier());
        var csr=new CertificateSigningRequestValidator().validate(syntheticP256Csr());
        var pair=pairApproval(issue,token,csr,developmentApprovalId());
        transaction().executeWithoutResult(ignored -> {
            manager.createNativeQuery("""
                    CREATE FUNCTION synthetic_pair_audit_suppress() RETURNS trigger LANGUAGE plpgsql AS $$
                    BEGIN
                      IF NEW.action='development_enrollment_token.pair' THEN RETURN NULL; END IF;
                      RETURN NEW;
                    END
                    $$
                    """).executeUpdate();
            manager.createNativeQuery("""
                    CREATE TRIGGER synthetic_pair_audit_suppress BEFORE INSERT ON admin_access_log
                    FOR EACH ROW EXECUTE FUNCTION synthetic_pair_audit_suppress()
                    """).executeUpdate();
        });
        try {
            var failure=assertThrows(RuntimeException.class,() -> persistPair(pair,secret.verifier(),csr));
            boolean exact=false;
            for(Throwable cause=failure;cause!=null;cause=cause.getCause()) {
                if(cause instanceof java.sql.SQLException sql && "23514".equals(sql.getSQLState())
                        && sql.getMessage().contains("development pairing audit cannot be suppressed")) {
                    exact=true;
                    break;
                }
            }
            assertTrue(exact,"Must reach the database audit suppression fault");
            assertEquals(0L,pairDeviceCount(scope[1]));
            assertEquals(Boolean.TRUE,manager.createNativeQuery("""
                    SELECT consumed_at IS NULL FROM enrollment_tokens WHERE id=:id
                    """).setParameter("id",token).getSingleResult());
            assertEquals(0L,((Number)manager.createNativeQuery("""
                    SELECT count(*) FROM development_enrollment_approval_claims WHERE approval_id=:id
                    """).setParameter("id",pair.approvalId()).getSingleResult()).longValue());
            assertEquals(0L,((Number)manager.createNativeQuery("""
                    SELECT count(*) FROM development_enrollment_pair_receipts WHERE approval_id=:id
                    """).setParameter("id",pair.approvalId()).getSingleResult()).longValue());
        } finally {
            transaction().executeWithoutResult(ignored -> {
                manager.createNativeQuery("DROP TRIGGER synthetic_pair_audit_suppress ON admin_access_log").executeUpdate();
                manager.createNativeQuery("DROP FUNCTION synthetic_pair_audit_suppress()").executeUpdate();
            });
        }
        persistPair(pair,secret.verifier(),csr);
        assertEquals(1L,pairDeviceCount(scope[1]));
    }

    @Test
    void approvedDevelopmentPairRejectsRotatedSessionAndCrossScopeToken() throws Exception {
        var scope=createEmptyDevelopmentScope();
        var other=createEmptyDevelopmentScope();
        var issue=persistableIssue(scope,developmentApprovalId());
        var otherIssue=persistableIssue(other,developmentApprovalId());
        var secret=new EnrollmentTokenCodec().generate();
        var otherSecret=new EnrollmentTokenCodec().generate();
        UUID token=persistDevelopmentIssue(issue,secret.verifier());
        UUID otherToken=persistDevelopmentIssue(otherIssue,otherSecret.verifier());
        var csr=new CertificateSigningRequestValidator().validate(syntheticP256Csr());
        var pair=pairApproval(issue,token,csr,developmentApprovalId());
        assertThrows(AccessDeniedException.class,() -> persistPair(
                pairApproval(issue,otherToken,csr,developmentApprovalId()),otherSecret.verifier(),csr));
        transaction().executeWithoutResult(ignored -> manager.createNativeQuery("""
                UPDATE users SET session_version=session_version+1 WHERE id=:id
                """).setParameter("id",scope[0]).executeUpdate());
        assertThrows(AccessDeniedException.class,() -> persistPair(pair,secret.verifier(),csr));
        assertEquals(0L,pairDeviceCount(scope[1]));
        assertEquals(0L,pairDeviceCount(other[1]));
        assertEquals(Boolean.TRUE,manager.createNativeQuery("""
                SELECT consumed_at IS NULL FROM enrollment_tokens WHERE id=:id
                """).setParameter("id",token).getSingleResult());
    }


    private record LifecycleFixture(UUID[] scope, DevelopmentEnrollmentApproval.PairApproval pair,
            UUID device, KeyPair keys, CertificateSigningRequestValidator.ValidatedCsr csr) {}

    private LifecycleFixture lifecycleFixture() throws Exception {
        UUID[] scope=createEmptyDevelopmentScope();
        var issue=persistableIssue(scope,developmentApprovalId());
        var secret=new EnrollmentTokenCodec().generate();
        UUID token=persistDevelopmentIssue(issue,secret.verifier());
        var keys=syntheticP256Keys();
        var csr=new CertificateSigningRequestValidator().validate(syntheticP256Csr(keys));
        var pair=pairApproval(issue,token,csr,developmentApprovalId());
        var device=persistPair(pair,secret.verifier(),csr);
        return new LifecycleFixture(scope,pair,device.deviceId(),keys,csr);
    }

    private DevelopmentEnrollmentApproval.LifecycleApproval lifecycleApproval(
            LifecycleFixture f,DevelopmentEnrollmentApproval.Action action,UUID parent,
            ClientCertificateProfileValidator.VerifiedLeaf leaf,UUID id) {
        long now=Instant.now().getEpochSecond();
        return new DevelopmentEnrollmentApproval.LifecycleApproval(f.pair().baseline(),action,id,parent,
                f.pair().approvalId(),f.device(),f.csr().csrSha256Digest(),f.csr().spkiSha256Digest(),
                leaf==null?"-":leaf.fingerprint(),leaf==null?"-":leaf.issuerId(),now-1,now+60);
    }

    private void persistLifecycle(DevelopmentEnrollmentApproval.LifecycleApproval a,
            ClientCertificateProfileValidator.VerifiedLeaf leaf) {
        // Synthetic root-record tuple only; runtime path cannot accept this object.
        transaction().executeWithoutResult(ignored -> {
            selection.requireFreshDevelopmentIssueTimer();
            selection.applyDevelopmentLifecycleBudget(a);
            var stored=registration.lockDevelopmentLifecycle(a);
            var checked=new CertificateSigningRequestValidator().validate(stored.publicPem());
            assertEquals(a.csrSha256(),checked.csrSha256Digest());
            assertEquals(a.spkiSha256(),checked.spkiSha256Digest());
            registration.commitDevelopmentLifecycle(a,leaf);
        });
    }

    private long lifecycleCount(UUID device) {
        return ((Number)manager.createNativeQuery("""
                SELECT count(*) FROM development_enrollment_lifecycle_receipts WHERE device_id=:device
                """).setParameter("device",device).getSingleResult()).longValue();
    }

    @Test
    void approvedDevelopmentLifecycleCommitsReviewPkixRegistrationAndActivationInOrder() throws Exception {
        var f=lifecycleFixture();
        var review=lifecycleApproval(f,DevelopmentEnrollmentApproval.Action.REVIEW,
                f.pair().approvalId(),null,developmentApprovalId());
        var issuer=syntheticIssuer();
        var validator=new ClientCertificateProfileValidator(issuer.root(),Clock.systemUTC());
        var leaf=validator.validate(syntheticSignedLeaf(issuer,f.device(),f.keys()),f.device(),f.csr().spkiSha256Digest());
        var register=lifecycleApproval(f,DevelopmentEnrollmentApproval.Action.REGISTER,
                review.approvalId(),leaf,developmentApprovalId());
        var activate=lifecycleApproval(f,DevelopmentEnrollmentApproval.Action.ACTIVATE,
                register.approvalId(),leaf,developmentApprovalId());
        assertThrows(AccessDeniedException.class,()->persistLifecycle(register,leaf));
        assertThrows(AccessDeniedException.class,()->persistLifecycle(activate,null));
        persistLifecycle(review,null);
        assertThrows(AccessDeniedException.class,()->persistLifecycle(review,null));
        assertThrows(AccessDeniedException.class,()->persistLifecycle(
                lifecycleApproval(f,DevelopmentEnrollmentApproval.Action.REGISTER,
                        review.approvalId(),leaf,review.approvalId()),leaf));
        var wrongLeaf=validator.validate(syntheticSignedLeaf(issuer,f.device(),f.keys()),
                f.device(),f.csr().spkiSha256Digest());
        assertThrows(AccessDeniedException.class,()->persistLifecycle(register,wrongLeaf));
        assertThrows(IllegalArgumentException.class,()->validator.validate(
                syntheticSignedLeaf(syntheticIssuer(),f.device(),f.keys()),f.device(),f.csr().spkiSha256Digest()));
        persistLifecycle(register,leaf);
        assertEquals(Boolean.TRUE,manager.createNativeQuery("""
                SELECT EXISTS(SELECT 1 FROM device_credentials c JOIN devices d ON d.id=c.device_id
                  WHERE d.id=:device AND d.enrollment_state='pending_certificate' AND c.status='pending')
                """).setParameter("device",f.device()).getSingleResult());
        assertThrows(RuntimeException.class,()->transaction().executeWithoutResult(ignored ->
                manager.createNativeQuery("UPDATE device_credentials SET status='active' WHERE device_id=:device")
                        .setParameter("device",f.device()).executeUpdate()));
        assertThrows(AccessDeniedException.class,()->persistLifecycle(
                lifecycleApproval(f,DevelopmentEnrollmentApproval.Action.ACTIVATE,
                        register.approvalId(),wrongLeaf,developmentApprovalId()),null));
        persistLifecycle(activate,null);
        assertEquals(3L,lifecycleCount(f.device()));
        assertEquals(Boolean.TRUE,manager.createNativeQuery("""
                SELECT EXISTS(SELECT 1 FROM development_enrollment_lifecycle_receipts r
                JOIN development_enrollment_lifecycle_receipts c ON c.parent_approval_id=r.approval_id
                JOIN development_enrollment_lifecycle_receipts a ON a.parent_approval_id=c.approval_id
                JOIN devices d ON d.id=a.device_id
                JOIN device_credentials cert ON cert.id=c.credential_id AND cert.id=a.credential_id
                JOIN device_enrollment_csrs csr ON csr.device_id=d.id
                WHERE d.id=:device AND r.action='review' AND c.action='register' AND a.action='activate'
                  AND csr.reviewed_at=r.consumed_at AND d.enrolled_at=a.consumed_at
                  AND d.enrollment_state='active' AND cert.status='active'
                  AND cert.client_cert_sha256_fingerprint=c.fingerprint AND a.fingerprint=c.fingerprint
                  AND cert.credential_epoch_id IS NOT NULL AND r.csr_sha256=csr.csr_sha256_digest
                  AND (SELECT count(*) FROM admin_access_log log WHERE log.resource_id=d.id
                    AND log.action IN ('development_enrollment_device.review','development_enrollment_device.register',
                        'development_enrollment_device.activate'))=3)
                """).setParameter("device",f.device()).getSingleResult());
        assertEquals(Boolean.TRUE,transaction().execute(ignored ->
                registration.alreadyActivatedDevelopment(f.device(),leaf.fingerprint())));
        assertEquals(Boolean.FALSE,transaction().execute(ignored ->
                registration.alreadyActivatedDevelopment(f.device(),wrongLeaf.fingerprint())));
        assertThrows(AccessDeniedException.class,()->persistLifecycle(activate,null));
        assertEquals(3L,lifecycleCount(f.device()));
        assertEquals(0L,count("credentials"));
        assertEquals(0L,count("audit"));
    }

    @Test
    void approvedDevelopmentLifecycleAuditFailureRollsBackEveryStage() throws Exception {
        var f=lifecycleFixture();
        var issuer=syntheticIssuer();
        var leaf=new ClientCertificateProfileValidator(issuer.root(),Clock.systemUTC()).validate(
                syntheticSignedLeaf(issuer,f.device(),f.keys()),f.device(),f.csr().spkiSha256Digest());
        UUID parent=f.pair().approvalId();
        int committed=0;
        for(var action:DevelopmentEnrollmentApproval.Action.values()) {
            var a=lifecycleApproval(f,action,parent,action==DevelopmentEnrollmentApproval.Action.REVIEW?null:leaf,
                    developmentApprovalId());
            var input=action==DevelopmentEnrollmentApproval.Action.REGISTER?leaf:null;
            transaction().executeWithoutResult(ignored -> {
                manager.createNativeQuery("""
                        CREATE FUNCTION synthetic_lifecycle_audit_suppress() RETURNS trigger LANGUAGE plpgsql AS $$
                        BEGIN
                          IF NEW.action LIKE 'development_enrollment_device.%' THEN RETURN NULL; END IF;
                          RETURN NEW;
                        END
                        $$
                        """).executeUpdate();
                manager.createNativeQuery("""
                        CREATE TRIGGER synthetic_lifecycle_audit_suppress BEFORE INSERT ON admin_access_log
                        FOR EACH ROW EXECUTE FUNCTION synthetic_lifecycle_audit_suppress()
                        """).executeUpdate();
            });
            try {
                var failure=assertThrows(RuntimeException.class,()->persistLifecycle(a,input));
                boolean exact=false;
                for(Throwable cause=failure;cause!=null;cause=cause.getCause()) {
                    if(cause instanceof java.sql.SQLException sql && "23514".equals(sql.getSQLState())
                            && sql.getMessage().contains("development lifecycle audit failed")) {
                        exact=true; break;
                    }
                }
                assertTrue(exact,"Must reach the exact audit suppression fault");
                assertEquals((long)committed,lifecycleCount(f.device()));
                assertEquals(0L,((Number)manager.createNativeQuery("""
                        SELECT count(*) FROM development_enrollment_approval_claims WHERE approval_id=:id
                        """).setParameter("id",a.approvalId()).getSingleResult()).longValue());
                assertEquals("pending_certificate",manager.createNativeQuery("""
                        SELECT enrollment_state FROM devices WHERE id=:id
                        """).setParameter("id",f.device()).getSingleResult());
                assertEquals(committed==0,manager.createNativeQuery("""
                        SELECT reviewed_at IS NULL FROM device_enrollment_csrs WHERE device_id=:id
                        """).setParameter("id",f.device()).getSingleResult());
                assertEquals(committed<2?0L:1L,((Number)manager.createNativeQuery("""
                        SELECT count(*) FROM device_credentials WHERE device_id=:id AND status='pending'
                        """).setParameter("id",f.device()).getSingleResult()).longValue());
            } finally {
                transaction().executeWithoutResult(ignored -> {
                    manager.createNativeQuery("DROP TRIGGER synthetic_lifecycle_audit_suppress ON admin_access_log").executeUpdate();
                    manager.createNativeQuery("DROP FUNCTION synthetic_lifecycle_audit_suppress()").executeUpdate();
                });
            }
            persistLifecycle(a,input);
            parent=a.approvalId();
            committed++;
        }
        assertEquals(3L,lifecycleCount(f.device()));
    }

    @Test
    void approvedDevelopmentLifecycleRejectsExpiredRotatedAndCrossDeviceScope() throws Exception {
        var f=lifecycleFixture();
        var other=lifecycleFixture();
        var a=lifecycleApproval(f,DevelopmentEnrollmentApproval.Action.REVIEW,
                f.pair().approvalId(),null,developmentApprovalId());
        long now=Instant.now().getEpochSecond();
        var expired=new DevelopmentEnrollmentApproval.LifecycleApproval(a.baseline(),a.action(),a.approvalId(),
                a.parentApprovalId(),a.pairApprovalId(),a.deviceId(),a.csrSha256(),a.spkiSha256(),
                a.fingerprint(),a.issuer(),now-30,now-1);
        assertThrows(AccessDeniedException.class,()->persistLifecycle(expired,null));
        var foreign=new DevelopmentEnrollmentApproval.LifecycleApproval(a.baseline(),a.action(),a.approvalId(),
                a.parentApprovalId(),a.pairApprovalId(),other.device(),a.csrSha256(),a.spkiSha256(),
                a.fingerprint(),a.issuer(),a.notBefore(),a.expires());
        assertThrows(AccessDeniedException.class,()->persistLifecycle(foreign,null));
        var runtime=new ReviewedDeviceCertificateRegistrationService(registration,
                new ClientCertificateProfileValidator(syntheticIssuer().root(),Clock.systemUTC()),selection);
        assertThrows(AccessDeniedException.class,()->runtime.prepareApprovedDevelopmentReview(f.device()));
        transaction().executeWithoutResult(ignored -> manager.createNativeQuery("""
                UPDATE users SET session_version=session_version+1 WHERE id=:id
                """).setParameter("id",f.scope()[0]).executeUpdate());
        assertThrows(AccessDeniedException.class,()->persistLifecycle(a,null));
        assertEquals(0L,lifecycleCount(f.device()));
        assertEquals(0L,lifecycleCount(other.device()));
    }


    private DevelopmentEnrollmentApproval.CloseApproval closeApproval(
            DevelopmentEnrollmentApproval.IssueTokenApproval issue, UUID token,
            LifecycleFixture f, UUID credential, String fingerprint) {
        long now=Instant.now().getEpochSecond();
        return new DevelopmentEnrollmentApproval.CloseApproval(issue.baseline(),developmentApprovalId(),
                issue.approvalId(),token,f==null?null:f.pair().approvalId(),f==null?null:f.device(),
                credential,fingerprint,now-1,now+60);
    }

    private DevelopmentEnrollmentApproval.CloseApproval closeApproval(LifecycleFixture f,UUID credential,String fingerprint) {
        long now=Instant.now().getEpochSecond();
        return new DevelopmentEnrollmentApproval.CloseApproval(f.pair().baseline(),developmentApprovalId(),
                f.pair().issueApprovalId(),f.pair().tokenId(),f.pair().approvalId(),f.device(),
                credential,fingerprint,now-1,now+60);
    }

    private void persistClose(DevelopmentEnrollmentApproval.CloseApproval a) {
        transaction().executeWithoutResult(ignored -> {
            selection.requireFreshDevelopmentIssueTimer();
            selection.applyDevelopmentCloseBudget(a);
            selection.commitDevelopmentClose(a);
        });
    }

    @Test
    void approvedDevelopmentClosureBlocksUnpairedTokenWithoutErasingHistory() throws Exception {
        var scope=createEmptyDevelopmentScope();
        var issue=persistableIssue(scope,developmentApprovalId());
        var secret=new EnrollmentTokenCodec().generate();
        UUID token=persistDevelopmentIssue(issue,secret.verifier());
        var a=closeApproval(issue,token,null,null,"-");
        var csr=new CertificateSigningRequestValidator().validate(syntheticP256Csr());
        var pair=pairApproval(issue,token,csr,developmentApprovalId());
        assertThrows(AccessDeniedException.class,()->selection.closeApprovedDevelopment(a,"pf01_runtime_synthetic"));
        transaction().executeWithoutResult(ignored -> manager.createNativeQuery("""
                UPDATE users SET session_version=session_version+1,disabled_at=clock_timestamp() WHERE id=:id
                """).setParameter("id",scope[0]).executeUpdate());
        persistClose(a);
        assertThrows(AccessDeniedException.class,()->persistClose(a));
        // Restore only the disposable fixture's old live tuple to prove the
        // closure itself, not the revoked administrator, rejects pairing.
        transaction().executeWithoutResult(ignored -> manager.createNativeQuery("""
                UPDATE users SET session_version=:session,disabled_at=NULL WHERE id=:id
                """).setParameter("id",scope[0]).setParameter("session",issue.baseline().sessionVersion()).executeUpdate());
        assertThrows(AccessDeniedException.class,()->persistPair(pair,secret.verifier(),csr));
        assertEquals(Boolean.TRUE,manager.createNativeQuery("""
                SELECT EXISTS(SELECT 1 FROM development_enrollment_close_receipts c
                JOIN enrollment_tokens t ON t.id=c.token_id
                JOIN development_enrollment_issue_receipts i ON i.approval_id=c.issue_approval_id
                JOIN admin_access_log l ON l.resource_id=t.id
                WHERE c.approval_id=:approval AND t.consumed_at IS NULL
                  AND c.device_id IS NULL AND i.token_id=t.id
                  AND l.action='development_enrollment_scope.close' AND l.principal_id=i.admin_id)
                """).setParameter("approval",a.approvalId()).getSingleResult());
        assertEquals(0L,pairDeviceCount(scope[1]));
    }

    @Test
    void approvedDevelopmentClosureRevokesExactActiveCredentialAndRollsBackAuditFailure() throws Exception {
        var f=lifecycleFixture();
        var review=lifecycleApproval(f,DevelopmentEnrollmentApproval.Action.REVIEW,
                f.pair().approvalId(),null,developmentApprovalId());
        var issuer=syntheticIssuer();
        var leaf=new ClientCertificateProfileValidator(issuer.root(),Clock.systemUTC()).validate(
                syntheticSignedLeaf(issuer,f.device(),f.keys()),f.device(),f.csr().spkiSha256Digest());
        var register=lifecycleApproval(f,DevelopmentEnrollmentApproval.Action.REGISTER,review.approvalId(),leaf,developmentApprovalId());
        var activate=lifecycleApproval(f,DevelopmentEnrollmentApproval.Action.ACTIVATE,register.approvalId(),leaf,developmentApprovalId());
        persistLifecycle(review,null); persistLifecycle(register,leaf); persistLifecycle(activate,null);
        UUID credential=(UUID)manager.createNativeQuery("SELECT id FROM device_credentials WHERE device_id=:id")
                .setParameter("id",f.device()).getSingleResult();
        var a=closeApproval(f,credential,leaf.fingerprint());
        var wrong=closeApproval(f,credential,"0".repeat(64));
        assertThrows(RuntimeException.class,()->persistClose(wrong));
        transaction().executeWithoutResult(ignored -> {
            manager.createNativeQuery("""
                    CREATE FUNCTION synthetic_close_audit_suppress() RETURNS trigger LANGUAGE plpgsql AS $$
                    BEGIN
                      IF NEW.action='development_enrollment_scope.close' THEN RETURN NULL; END IF;
                      RETURN NEW;
                    END
                    $$
                    """).executeUpdate();
            manager.createNativeQuery("""
                    CREATE TRIGGER synthetic_close_audit_suppress BEFORE INSERT ON admin_access_log
                    FOR EACH ROW EXECUTE FUNCTION synthetic_close_audit_suppress()
                    """).executeUpdate();
        });
        try {
            var fail=assertThrows(RuntimeException.class,()->persistClose(a));
            boolean exact=false;
            for(Throwable cause=fail;cause!=null;cause=cause.getCause()) {
                if(cause instanceof java.sql.SQLException sql && "23514".equals(sql.getSQLState())
                        && sql.getMessage().contains("development closure audit failed")) { exact=true; break; }
            }
            assertTrue(exact,"Must reach the exact closure audit suppression fault");
            assertEquals(Boolean.TRUE,transaction().execute(ignored ->
                    registration.alreadyActivatedDevelopment(f.device(),leaf.fingerprint())));
            assertEquals(0L,((Number)manager.createNativeQuery("""
                    SELECT count(*) FROM development_enrollment_approval_claims WHERE approval_id=:id
                    """).setParameter("id",a.approvalId()).getSingleResult()).longValue());
        } finally {
            transaction().executeWithoutResult(ignored -> {
                manager.createNativeQuery("DROP TRIGGER synthetic_close_audit_suppress ON admin_access_log").executeUpdate();
                manager.createNativeQuery("DROP FUNCTION synthetic_close_audit_suppress()").executeUpdate();
            });
        }
        persistClose(a);
        assertEquals(Boolean.FALSE,transaction().execute(ignored ->
                registration.alreadyActivatedDevelopment(f.device(),leaf.fingerprint())));
        assertEquals(Boolean.TRUE,manager.createNativeQuery("""
                SELECT EXISTS(SELECT 1 FROM development_enrollment_close_receipts l
                JOIN devices d ON d.id=l.device_id JOIN device_credentials c ON c.id=l.credential_id
                WHERE l.approval_id=:approval AND d.enrollment_state='revoked' AND c.status='revoked'
                    AND d.revoked_at=l.consumed_at AND c.revoked_at=l.consumed_at)
                """).setParameter("approval",a.approvalId()).getSingleResult());
        assertEquals(3L,lifecycleCount(f.device()));
        assertEquals(0L,count("credentials"));
        assertEquals(0L,count("audit"));
    }

    // EQ02: independent synthetic scopes, real six-action database transactions
    // and ephemeral PKIX. This deliberately measures the existing DB fixture
    // boundary, not runtime approval custody, HTTP/GPUI or deployed CA capacity.
    private record RegistrationBurstResult(UUID actor, UUID group, UUID token, UUID device,
            UUID credential, String fingerprint, UUID issue, UUID pair, UUID review,
            UUID register, UUID activate, UUID close, long[] nanos) {}

    @Test
    void independentDevelopmentRegistrationBurstsKeepExactLifecycleAndAudit() throws Exception {
        for (int devices : new int[]{4, 16, 32}) {
            var scopes = new java.util.ArrayList<UUID[]>(devices);
            for (int i = 0; i < devices; i++) {
                scopes.add(createEmptyDevelopmentScope());
            }
            // Same disposable issuer within a tier; scope and root setup are
            // outside the measurement. No host files or issuer activation.
            var issuer = syntheticIssuer();
            var ready = new CountDownLatch(devices);
            var start = new CountDownLatch(1);
            var workers = Executors.newFixedThreadPool(devices);
            var results = new java.util.ArrayList<RegistrationBurstResult>(devices);
            long elapsed;
            try {
                var futures = new java.util.ArrayList<java.util.concurrent.Future<RegistrationBurstResult>>(devices);
                for (var scope : scopes) {
                    futures.add(workers.submit(() -> {
                        ready.countDown();
                        assertTrue(start.await(15, TimeUnit.SECONDS));
                        return registerAndCloseMeasured(scope, issuer);
                    }));
                }
                assertTrue(ready.await(10, TimeUnit.SECONDS));
                long begin = System.nanoTime();
                long deadline = begin + TimeUnit.SECONDS.toNanos(45);
                start.countDown();
                for (var future : futures) {
                    results.add(future.get(Math.max(1L, deadline - System.nanoTime()),
                            TimeUnit.NANOSECONDS));
                }
                elapsed = System.nanoTime() - begin;
            } finally {
                start.countDown();
                workers.shutdownNow();
                assertTrue(workers.awaitTermination(15, TimeUnit.SECONDS));
            }
            assertEquals(devices, results.size());
            assertEquals(devices, results.stream().map(RegistrationBurstResult::device).distinct().count());
            assertEquals(devices, results.stream().map(RegistrationBurstResult::credential).distinct().count());
            assertEquals(devices, results.stream().map(RegistrationBurstResult::fingerprint).distinct().count());
            assertEquals(devices, results.stream().map(RegistrationBurstResult::token).distinct().count());
            for (var result : results) {
                assertRegistrationBurstMember(result);
            }
            // Nearest rank, independently sorted stages, no percentile subtraction.
            String[] names = {"issue", "csr_pair", "review", "sign_pkix", "register",
                    "activate", "close", "worker_total"};
            for (int stage = 0; stage < names.length; stage++) {
                final int index = stage;
                long[] sorted = results.stream().mapToLong(r -> r.nanos()[index]).sorted().toArray();
                System.out.printf(java.util.Locale.ROOT,
                        "EQ02_REGISTRATION_STAGE devices=%d stage=%s samples=%d p50_us=%d p95_us=%d p99_us=%d%n",
                        devices, names[stage], sorted.length,
                        sorted[(int)Math.ceil(sorted.length * 0.50) - 1] / 1000,
                        sorted[(int)Math.ceil(sorted.length * 0.95) - 1] / 1000,
                        sorted[(int)Math.ceil(sorted.length * 0.99) - 1] / 1000);
            }
            System.out.printf(java.util.Locale.ROOT,
                    "EQ02_REGISTRATION_BURST devices=%d elapsed_us=%d lifecycles_per_second=%.3f "
                            + "exact_receipts=%d exact_audits=%d errors=0 closed=%d boundary=synthetic_db%n",
                    devices, elapsed / 1000, devices * 1_000_000_000.0 / elapsed,
                    devices * 6, devices * 6, devices);
        }
    }

    private RegistrationBurstResult registerAndCloseMeasured(UUID[] scope, SyntheticIssuer issuer)
            throws Exception {
        long[] nanos = new long[8];
        long begin = System.nanoTime();
        long stage = begin;
        var issue = persistableIssue(scope, developmentApprovalId());
        var secret = new EnrollmentTokenCodec().generate();
        UUID token = persistDevelopmentIssue(issue, secret.verifier());
        nanos[0] = System.nanoTime() - stage;
        stage = System.nanoTime();
        var keys = syntheticP256Keys();
        var csr = new CertificateSigningRequestValidator().validate(syntheticP256Csr(keys));
        var pair = pairApproval(issue, token, csr, developmentApprovalId());
        var pending = persistPair(pair, secret.verifier(), csr);
        nanos[1] = System.nanoTime() - stage;
        assertEquals(scope[1], pending.deviceGroupId());
        var f = new LifecycleFixture(scope, pair, pending.deviceId(), keys, csr);
        stage = System.nanoTime();
        var review = lifecycleApproval(f, DevelopmentEnrollmentApproval.Action.REVIEW,
                pair.approvalId(), null, developmentApprovalId());
        persistLifecycle(review, null);
        nanos[2] = System.nanoTime() - stage;
        stage = System.nanoTime();
        var leaf = new ClientCertificateProfileValidator(issuer.root(), Clock.systemUTC()).validate(
                syntheticSignedLeaf(issuer, f.device(), keys), f.device(), csr.spkiSha256Digest());
        nanos[3] = System.nanoTime() - stage;
        stage = System.nanoTime();
        var register = lifecycleApproval(f, DevelopmentEnrollmentApproval.Action.REGISTER,
                review.approvalId(), leaf, developmentApprovalId());
        persistLifecycle(register, leaf);
        nanos[4] = System.nanoTime() - stage;
        stage = System.nanoTime();
        var activate = lifecycleApproval(f, DevelopmentEnrollmentApproval.Action.ACTIVATE,
                register.approvalId(), leaf, developmentApprovalId());
        persistLifecycle(activate, null);
        nanos[5] = System.nanoTime() - stage;
        assertEquals(Boolean.TRUE, transaction().execute(ignored ->
                registration.alreadyActivatedDevelopment(f.device(), leaf.fingerprint())));
        UUID credential = (UUID) manager.createNativeQuery(
                "SELECT id FROM device_credentials WHERE device_id=:id")
                .setParameter("id", f.device()).getSingleResult();
        stage = System.nanoTime();
        var close = closeApproval(f, credential, leaf.fingerprint());
        persistClose(close);
        nanos[6] = System.nanoTime() - stage;
        nanos[7] = System.nanoTime() - begin;
        return new RegistrationBurstResult(scope[0], scope[1], token, f.device(), credential,
                leaf.fingerprint(), issue.approvalId(), pair.approvalId(), review.approvalId(),
                register.approvalId(), activate.approvalId(), close.approvalId(), nanos);
    }

    private void assertRegistrationBurstMember(RegistrationBurstResult r) {
        assertEquals(1L, developmentGroupTokenCount(r.group()));
        assertEquals(1L, pairDeviceCount(r.group()));
        assertEquals(3L, lifecycleCount(r.device()));
        assertEquals(1L, ((Number) manager.createNativeQuery(
                "SELECT count(*) FROM device_credentials WHERE device_id=:id")
                .setParameter("id", r.device()).getSingleResult()).longValue());
        assertEquals(Boolean.TRUE, manager.createNativeQuery("""
                SELECT EXISTS (
                  SELECT 1 FROM development_enrollment_issue_receipts i
                  JOIN enrollment_tokens t ON t.id=i.token_id
                  JOIN development_enrollment_pair_receipts p ON p.issue_approval_id=i.approval_id
                    AND p.token_id=t.id
                  JOIN devices d ON d.id=p.device_id AND d.group_id=i.group_id
                  JOIN device_enrollment_csrs s ON s.device_id=d.id
                  JOIN development_enrollment_lifecycle_receipts v ON v.parent_approval_id=p.approval_id
                    AND v.device_id=d.id
                  JOIN development_enrollment_lifecycle_receipts g ON g.parent_approval_id=v.approval_id
                    AND g.device_id=d.id
                  JOIN development_enrollment_lifecycle_receipts a ON a.parent_approval_id=g.approval_id
                    AND a.device_id=d.id
                  JOIN device_credentials c ON c.id=g.credential_id AND c.id=a.credential_id
                    AND c.device_id=d.id
                  JOIN development_enrollment_close_receipts l ON l.issue_approval_id=i.approval_id
                    AND l.token_id=t.id AND l.pair_approval_id=p.approval_id
                    AND l.device_id=d.id AND l.credential_id=c.id
                  WHERE i.approval_id=:issue AND p.approval_id=:pair AND v.approval_id=:review
                    AND g.approval_id=:register AND a.approval_id=:activate AND l.approval_id=:close
                    AND i.admin_id=:actor AND i.group_id=:group AND t.id=:token
                    AND t.created_by=i.admin_id AND t.group_id=i.group_id AND t.consumed_at=p.consumed_at
                    AND d.id=:device AND c.id=:credential AND c.client_cert_sha256_fingerprint=:fingerprint
                    AND p.csr_sha256=s.csr_sha256_digest AND p.spki_sha256=s.csr_spki_digest
                    AND s.reviewed_by=i.admin_id AND s.reviewed_at=v.consumed_at
                    AND v.action='review' AND g.action='register' AND a.action='activate'
                    AND d.enrolled_at=a.consumed_at AND c.credential_epoch_id IS NOT NULL
                    AND g.fingerprint=c.client_cert_sha256_fingerprint AND a.fingerprint=g.fingerprint
                    AND l.fingerprint=g.fingerprint AND d.enrollment_state='revoked' AND c.status='revoked'
                    AND d.revoked_at=l.consumed_at AND c.revoked_at=l.consumed_at
                )
                """).setParameter("issue", r.issue()).setParameter("pair", r.pair())
                .setParameter("review", r.review()).setParameter("register", r.register())
                .setParameter("activate", r.activate()).setParameter("close", r.close())
                .setParameter("actor", r.actor()).setParameter("group", r.group())
                .setParameter("token", r.token()).setParameter("device", r.device())
                .setParameter("credential", r.credential()).setParameter("fingerprint", r.fingerprint())
                .getSingleResult());
        assertEquals(6L, ((Number) manager.createNativeQuery("""
                SELECT count(*) FROM development_enrollment_approval_claims
                WHERE (approval_id=:issue AND action='issue') OR (approval_id=:pair AND action='pair')
                   OR (approval_id=:review AND action='review') OR (approval_id=:register AND action='register')
                   OR (approval_id=:activate AND action='activate') OR (approval_id=:close AND action='close')
                """).setParameter("issue", r.issue()).setParameter("pair", r.pair())
                .setParameter("review", r.review()).setParameter("register", r.register())
                .setParameter("activate", r.activate()).setParameter("close", r.close())
                .getSingleResult()).longValue());
        assertEquals(6L, ((Number) manager.createNativeQuery("""
                SELECT count(*) FROM admin_access_log WHERE device_group_id=:group
                """).setParameter("group", r.group()).getSingleResult()).longValue());
        assertEquals(6L, ((Number) manager.createNativeQuery("""
                SELECT count(DISTINCT action) FROM admin_access_log
                WHERE device_group_id=:group AND principal_id=:actor AND outcome='allowed'
                  AND ((resource_id=:token AND action='development_enrollment_token.issue')
                    OR (resource_id=:device AND action IN ('development_enrollment_token.pair',
                       'development_enrollment_device.review','development_enrollment_device.register',
                       'development_enrollment_device.activate'))
                    OR (resource_id=:token AND action='development_enrollment_scope.close'))
                """).setParameter("group", r.group()).setParameter("actor", r.actor())
                .setParameter("token", r.token()).setParameter("device", r.device())
                .getSingleResult()).longValue());
    }

    @Test
    void approvedDevelopmentConcurrentReviewOnlyOneCommitsAndCloseIsTerminal() throws Exception {
        var f=lifecycleFixture();
        var a=lifecycleApproval(f,DevelopmentEnrollmentApproval.Action.REVIEW,
                f.pair().approvalId(),null,developmentApprovalId());
        var b=lifecycleApproval(f,DevelopmentEnrollmentApproval.Action.REVIEW,
                f.pair().approvalId(),null,developmentApprovalId());
        var start=new CountDownLatch(1);
        try(var pool=Executors.newFixedThreadPool(2)) {
            var one=pool.submit(()->{start.await();try {persistLifecycle(a,null);return true;}
                catch(AccessDeniedException denied){return false;}});
            var two=pool.submit(()->{start.await();try {persistLifecycle(b,null);return true;}
                catch(AccessDeniedException denied){return false;}});
            start.countDown();
            assertTrue(one.get(15,TimeUnit.SECONDS)!=two.get(15,TimeUnit.SECONDS));
        }
        assertEquals(1L,lifecycleCount(f.device()));
        persistClose(closeApproval(f,null,"-"));
        assertEquals("revoked",manager.createNativeQuery("SELECT enrollment_state FROM devices WHERE id=:id")
                .setParameter("id",f.device()).getSingleResult());
        assertThrows(AccessDeniedException.class,()->persistLifecycle(a,null));
        assertEquals(1L,lifecycleCount(f.device()));
    }


    @Test
    void approvedDevelopmentLifecycleUsesIndependentRestrictedJpaLogin() throws Exception {
        exerciseIndependentRuntime(null);
    }

    @Test
    void approvedDevelopmentProductServiceEntrypointsUseIndependentRestrictedJpaLogin(@TempDir Path temporary) throws Exception {
        exerciseIndependentRuntime(temporary);
    }

    private void exerciseIndependentRuntime(Path temporary) throws Exception {
        // Disposable PG18 only. No grants or login provisioning in product code.
        // Use the actual product RLS installer and exact application column
        // ACLs on one role; grants and role provisioning are disposable only.
        boolean services=temporary!=null;
        String suffix=services?"_services":"";
        String role="pf01_runtime_synthetic"+suffix;
        String password="disposable-pf01-runtime-only";
        String approver="pf01_product_approver"+suffix, arbiter="pf01_product_arbiter"+suffix;
        String approverPassword="synthetic-approver-"+UUID.randomUUID();
        String legacy="pf01_product_legacy"+suffix, legacyPassword="synthetic-legacy-"+UUID.randomUUID();
        SyntheticIssuer serviceIssuer=services?syntheticIssuer():null;
        Path ca=services?temporary.resolve("public-test-ca.pem"):null;
        if (services) {
            try(var writer=new JcaPEMWriter(Files.newBufferedWriter(ca))) {
                writer.writeObject(serviceIssuer.root());
            }
        }
        UUID[] scope=createEmptyDevelopmentScope();
        String consoleLogin="pf01-runtime."+UUID.randomUUID();
        String foreignLogin="pf01-foreign."+UUID.randomUUID();
        String consolePassword="synthetic-console-"+UUID.randomUUID();
        if (services) {
            String hash=passwordEncoder.encode(consolePassword);
            transaction().executeWithoutResult(ignored->{
                for(UUID id:List.of(scope[0],adminId)) {
                    manager.createNativeQuery("UPDATE users SET normalized_login=:login,password_hash=:hash WHERE id=:id")
                            .setParameter("login",id.equals(scope[0])?consoleLogin:foreignLogin)
                            .setParameter("hash",hash).setParameter("id",id).executeUpdate();
                }
            });
        }
        List<String> authorityFunctions=List.of("ready()","safe_role(oid,boolean)","publish()","revoke()",
                "consume()","check_claim()","check_audit()","check_new_business()","claim_admitted(uuid,text)",
                "publish_approval(uuid,text,jsonb,timestamptz,timestamptz)","revoke_approval(uuid)");
        List<String> policyTables=List.of("users","roles","device_groups","user_role_scopes","user_data_grants",
                "enrollment_tokens","devices","device_enrollment_csrs","device_credentials","admin_auth_log",
                "development_enrollment_approval_claims","development_enrollment_issue_receipts",
                "development_enrollment_pair_receipts","development_enrollment_lifecycle_receipts",
                "development_enrollment_close_receipts","admin_access_log");
        transaction().executeWithoutResult(ignored -> {
            for(String sql:List.of(
                    "CREATE ROLE "+role+" LOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS PASSWORD 'disposable-pf01-runtime-only'",
                    "CREATE ROLE "+approver+" LOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS PASSWORD '"+approverPassword+"'",
                    "CREATE ROLE "+arbiter+" NOLOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS",
                    "CREATE ROLE "+legacy+" LOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS PASSWORD '"+legacyPassword+"'",
                    "GRANT USAGE ON SCHEMA public TO "+legacy,
                    "GRANT SELECT(id,group_id,created_by),INSERT(token_sha256,group_id,policy_notice_version,expires_at,created_by) ON enrollment_tokens TO "+legacy,
                    "GRANT SELECT(id) ON users,device_groups TO "+legacy,
                    "GRANT USAGE,CREATE ON SCHEMA pf01_authority TO "+arbiter,
                    "GRANT SELECT ON ALL TABLES IN SCHEMA pf01_authority TO "+arbiter,
                    "GRANT INSERT ON pf01_authority.approval,pf01_authority.revocation,pf01_authority.terminal TO "+arbiter,
                    "GRANT USAGE ON SCHEMA public TO "+arbiter,
                    "GRANT SELECT ON public.enrollment_tokens,public.development_enrollment_issue_receipts,public.development_enrollment_pair_receipts TO "+arbiter,
                    "GRANT USAGE ON SCHEMA pf01_authority TO "+approver+","+role,
                    "GRANT EXECUTE ON FUNCTION pf01_authority.publish_approval(uuid,text,jsonb,timestamptz,timestamptz),pf01_authority.revoke_approval(uuid) TO "+approver,
                    "GRANT EXECUTE ON FUNCTION pf01_authority.ready(),pf01_authority.claim_admitted(uuid,text) TO "+role,
                    "GRANT CONNECT ON DATABASE lanveriq_certificate_synthetic TO "+role,
                    "GRANT USAGE ON SCHEMA public TO "+role,
                    "GRANT SELECT(id,normalized_login,disabled_at,session_version) ON users TO "+role,
                    "GRANT UPDATE(created_at) ON users TO "+role,
                    "GRANT SELECT ON device_groups,roles,user_role_scopes,user_data_grants,enrollment_tokens,devices,device_enrollment_csrs,device_credentials,development_enrollment_approval_claims,development_enrollment_issue_receipts,development_enrollment_pair_receipts,development_enrollment_lifecycle_receipts,development_enrollment_close_receipts TO "+role,
                    "GRANT UPDATE(created_at) ON device_groups TO "+role,
                    "GRANT UPDATE(code) ON roles TO "+role,
                    "GRANT UPDATE(granted_at) ON user_role_scopes,user_data_grants TO "+role,
                    "GRANT INSERT(token_sha256,group_id,policy_notice_version,expires_at,created_by,created_at,development_approval_id) ON enrollment_tokens TO "+role,
                    "GRANT INSERT(group_id,enrollment_state,created_at,development_pair_approval_id) ON devices TO "+role,
                    "GRANT INSERT(device_id,csr_pem_public,csr_sha256_digest,csr_spki_digest,requested_at,pending_expires_at) ON device_enrollment_csrs TO "+role,
                    "GRANT INSERT(id,device_id,client_cert_sha256_fingerprint,issuer_id,serial_number,csr_spki_digest,status,issued_at,expires_at) ON device_credentials TO "+role,
                    "GRANT INSERT(approval_id,action) ON development_enrollment_approval_claims TO "+role,
                    "GRANT INSERT(approval_id,token_id,server_uid,admin_id,group_id,session_version,notice_version,lifetime_seconds,baseline_not_before,baseline_expires,action_not_before,action_expires) ON development_enrollment_issue_receipts TO "+role,
                    "GRANT INSERT(approval_id,issue_approval_id,token_id,device_id,csr_sha256,spki_sha256,action_not_before,action_expires) ON development_enrollment_pair_receipts TO "+role,
                    "GRANT INSERT(approval_id,action,parent_approval_id,pair_approval_id,device_id,csr_sha256,spki_sha256,credential_id,fingerprint,issuer_id,serial_number,issued_at,expires_at,action_not_before,action_expires) ON development_enrollment_lifecycle_receipts TO "+role,
                    "GRANT INSERT(approval_id,issue_approval_id,token_id,pair_approval_id,device_id,credential_id,fingerprint,action_not_before,action_expires) ON development_enrollment_close_receipts TO "+role,
                    "GRANT INSERT(principal_id,action,outcome) ON admin_auth_log TO "+role,
                    "GRANT UPDATE(consumed_at) ON enrollment_tokens TO "+role,
                    "GRANT UPDATE(enrollment_state,enrolled_at,revoked_at) ON devices TO "+role,
                    "GRANT UPDATE(reviewed_by,reviewed_at) ON device_enrollment_csrs TO "+role,
                    "GRANT UPDATE(status,revoked_at) ON device_credentials TO "+role,
                    "GRANT SELECT(id) ON admin_access_log TO "+role)) {
                manager.createNativeQuery(sql).executeUpdate();
            }
            for(String f:authorityFunctions) manager.createNativeQuery(
                    "ALTER FUNCTION pf01_authority."+f+" OWNER TO "+arbiter).executeUpdate();
            manager.createNativeQuery("REVOKE CREATE ON SCHEMA pf01_authority FROM "+arbiter).executeUpdate();
            manager.createNativeQuery("""
                    INSERT INTO pf01_authority.scope(runtime_role,approver_role,admin_id,group_id)
                    VALUES(to_regrole(:runtime),to_regrole(:approver),:actor,:group)
                    """).setParameter("runtime",role).setParameter("approver",approver)
                    .setParameter("actor",scope[0]).setParameter("group",scope[1]).executeUpdate();
        });
        try(var authority=java.sql.DriverManager.getConnection(postgres.getJdbcUrl(),approver,approverPassword);
            var ctx=new org.springframework.boot.builder.SpringApplicationBuilder(
                com.lanveriq.server.LanveriqServerApplication.class)
                .web(org.springframework.boot.WebApplicationType.NONE).run(
                    "--spring.main.web-application-type=none","--spring.flyway.enabled=false",
                    "--spring.sql.init.mode=never","--spring.jpa.hibernate.ddl-auto=validate",
                    "--spring.datasource.url="+postgres.getJdbcUrl(),"--spring.datasource.username="+role,
                    "--spring.datasource.password="+password,"--lanveriq.bootstrap.enabled=false",
                     "--lanveriq.console.auth.enabled=false","--lanveriq.client-cert-registration.enabled="+services,
                    "--lanveriq.client-cert-registration.trusted-ca-file="+(services?ca.toAbsolutePath():""),
                    "--spring.main.banner-mode=off")) {
            assertTrue(ctx.getBeansOfType(org.flywaydb.core.Flyway.class).isEmpty());
            var rt=new TransactionTemplate(ctx.getBean(PlatformTransactionManager.class));
            var em=ctx.getBean(EntityManager.class);
            var sel=ctx.getBean(EnrollmentSelectionService.class);
            var tokens=ctx.getBean(JpaEnrollmentTokenRepository.class);
            var pairs=ctx.getBean(JpaPendingEnrollmentRepository.class);
            var reg=ctx.getBean(JpaDeviceCertificateRegistrationRepository.class);
            assertEquals(role,rt.execute(ignored->em.createNativeQuery("SELECT current_user").getSingleResult()));
            rt.executeWithoutResult(ignored->sel.requireRestrictedDevelopmentRuntime(role));
            assertThrows(AccessDeniedException.class,()->rt.executeWithoutResult(ignored->
                    sel.requireTrustedDevelopmentAuthority()));
            try(var st=authority.createStatement()) {
                for(String denied:List.of(
                        "INSERT INTO pf01_authority.approval(approval_id) VALUES(uuidv7())",
                        "INSERT INTO pf01_authority.revocation(approval_id) VALUES(uuidv7())",
                        "SELECT * FROM pf01_authority.scope",
                        "SELECT * FROM pf01_authority.terminal",
                        "SELECT pf01_authority.publish_approval(uuidv7(),'issue','{}'::jsonb,clock_timestamp()-interval '1 second',clock_timestamp()+interval '30 seconds')",
                        "SELECT pf01_authority.revoke_approval(uuidv7())")) {
                    assertEquals("42501",assertThrows(java.sql.SQLException.class,()->st.execute(denied)).getSQLState(),denied);
                }
            }
            assertThrows(AccessDeniedException.class,()->transaction().executeWithoutResult(ignored->
                    selection.requireTrustedDevelopmentAuthority()));
            assertThrows(AccessDeniedException.class,()->rt.executeWithoutResult(ignored->
                    sel.requireActiveDevelopmentRowSecurity()));
            transaction().executeWithoutResult(ignored->manager.createNativeQuery("""
                    SELECT pf01_authority.install_scope_policies(CAST(:runtime AS name),CAST(:arbiter AS name),ARRAY[CAST(:legacy AS name)])
                    """).setParameter("runtime",role).setParameter("arbiter",arbiter).setParameter("legacy",legacy).getSingleResult());
            rt.executeWithoutResult(ignored->sel.requireActiveDevelopmentRowSecurity());
            rt.executeWithoutResult(ignored->sel.requireTrustedDevelopmentAuthority());
            if (services) {
                // Real JPA authentication needs just the scoped account hash.
                // Grant this column only after the product RLS policies exist;
                // retain the no-password-read repository-only test below.
                transaction().executeWithoutResult(ignored->{
                    manager.createNativeQuery("GRANT SELECT(password_hash) ON users TO "+role).executeUpdate();
                    manager.createNativeQuery(
                            "GRANT INSERT(principal_id,resource_id,device_group_id,action,outcome,recorded_at) ON admin_access_log TO "+role).executeUpdate();
                });
                rt.executeWithoutResult(ignored->sel.requireTrustedDevelopmentAuthority());
                long scopedAccountCount=rt.execute(ignored->((Number)em.createNativeQuery(
                        "SELECT count(*) FROM users WHERE id=:id AND password_hash IS NOT NULL")
                        .setParameter("id",scope[0]).getSingleResult()).longValue());
                long foreignAccountCount=rt.execute(ignored->((Number)em.createNativeQuery(
                        "SELECT count(*) FROM users WHERE id=:id AND password_hash IS NOT NULL")
                        .setParameter("id",adminId).getSingleResult()).longValue());
                assertEquals(1L,scopedAccountCount);
                assertEquals(0L,foreignAccountCount);
                var provider=ctx.getBean(AuthenticationProvider.class);
                var auth=provider.authenticate(UsernamePasswordAuthenticationToken.unauthenticated(consoleLogin,consolePassword));
                assertTrue(auth.isAuthenticated());
                assertEquals(scope[0],((AdminPrincipal)auth.getPrincipal()).userId());
                assertThrows(BadCredentialsException.class,()->provider.authenticate(
                        UsernamePasswordAuthenticationToken.unauthenticated(consoleLogin,consolePassword+"-wrong")));
                // The foreign account has the same valid hash but is invisible.
                assertThrows(BadCredentialsException.class,()->provider.authenticate(
                        UsernamePasswordAuthenticationToken.unauthenticated(foreignLogin,consolePassword)));
                var audit=ctx.getBean(AdminAuthenticationAudit.class);
                audit.loginAllowed(scope[0]);audit.loginDenied();
                exerciseProductServices(ctx,authority,role,scope,serviceIssuer,auth);
                audit.logoutAllowed(scope[0]);
                assertEquals(2L,((Number)manager.createNativeQuery(
                        "SELECT count(*) FROM admin_auth_log WHERE principal_id=:id AND outcome='allowed' AND action IN ('login','logout')")
                        .setParameter("id",scope[0]).getSingleResult()).longValue());
                return;
            }
            // An accidental direct grant must invalidate the trust gate.
            transaction().executeWithoutResult(ignored->manager.createNativeQuery(
                    "GRANT INSERT ON pf01_authority.approval TO "+approver).executeUpdate());
            try {
                assertThrows(AccessDeniedException.class,()->rt.executeWithoutResult(ignored->
                        sel.requireTrustedDevelopmentAuthority()));
            } finally {
                transaction().executeWithoutResult(ignored->manager.createNativeQuery(
                        "REVOKE INSERT ON pf01_authority.approval FROM "+approver).executeUpdate());
            }
            transaction().executeWithoutResult(ignored->manager.createNativeQuery(
                    "ALTER TABLE public.device_credentials DISABLE ROW LEVEL SECURITY").executeUpdate());
            try {
                assertThrows(AccessDeniedException.class,()->rt.executeWithoutResult(ignored->
                        sel.requireTrustedDevelopmentAuthority()));
                // The direct database gate, not only the Java row-security check, fails closed.
                assertEquals(Boolean.FALSE,rt.execute(ignored->em.createNativeQuery(
                        "SELECT pf01_authority.ready()").getSingleResult()));
            } finally {
                transaction().executeWithoutResult(ignored->manager.createNativeQuery(
                        "ALTER TABLE public.device_credentials ENABLE ROW LEVEL SECURITY").executeUpdate());
            }
            rt.executeWithoutResult(ignored->sel.requireTrustedDevelopmentAuthority());
            // A named legacy principal keeps its original ACL and can write
            // its ordinary scope, never the independently reserved group.
            try(var old=java.sql.DriverManager.getConnection(postgres.getJdbcUrl(),legacy,legacyPassword);
                var st=old.createStatement()) {
                try(var rows=st.executeQuery("SELECT id FROM users WHERE id='"+adminId+"'")) {
                    assertTrue(rows.next());
                }
                old.setAutoCommit(false);
                String oldInsert="INSERT INTO enrollment_tokens(token_sha256,group_id,policy_notice_version,expires_at,created_by) VALUES(decode(repeat('d7',32),'hex'),";
                assertEquals(1,st.executeUpdate(oldInsert+"'"+groupId+"',1,clock_timestamp()+interval '5 minutes','"+adminId+"')"));
                old.rollback();
                assertEquals("42501",assertThrows(java.sql.SQLException.class,()->st.executeUpdate(
                        oldInsert+"'"+scope[1]+"',1,clock_timestamp()+interval '5 minutes','"+adminId+"')")).getSQLState());
                old.rollback();
                assertEquals("42501",assertThrows(java.sql.SQLException.class,()->st.executeUpdate(
                        oldInsert+"'"+groupId+"',1,clock_timestamp()+interval '5 minutes','"+scope[0]+"')")).getSQLState());
                old.rollback();
                assertEquals("42501",assertThrows(java.sql.SQLException.class,()->st.executeQuery("SELECT password_hash FROM users")).getSQLState());
                old.rollback();
            }
            assertThrows(AccessDeniedException.class,()->rt.executeWithoutResult(ignored->
                    sel.requireRestrictedDevelopmentRuntime("other_runtime")));
            assertThrows(AccessDeniedException.class,()->transaction().executeWithoutResult(ignored->
                    selection.requireRestrictedDevelopmentRuntime(null)));
            transaction().executeWithoutResult(ignored->manager.createNativeQuery(
                    "GRANT UPDATE(approval_id) ON development_enrollment_close_receipts TO "+role).executeUpdate());
            try {
                assertThrows(AccessDeniedException.class,()->rt.executeWithoutResult(ignored->
                        sel.requireRestrictedDevelopmentRuntime(role)));
            } finally {
                transaction().executeWithoutResult(ignored->manager.createNativeQuery(
                        "REVOKE UPDATE(approval_id) ON development_enrollment_close_receipts FROM "+role).executeUpdate());
            }
            transaction().executeWithoutResult(ignored->manager.createNativeQuery(
                    "GRANT UPDATE(outcome) ON admin_auth_log TO "+role).executeUpdate());
            try {
                assertThrows(AccessDeniedException.class,()->rt.executeWithoutResult(ignored->
                        sel.requireRestrictedDevelopmentRuntime(role)));
            } finally {
                transaction().executeWithoutResult(ignored->manager.createNativeQuery(
                        "REVOKE UPDATE(outcome) ON admin_auth_log FROM "+role).executeUpdate());
            }
            transaction().executeWithoutResult(ignored->manager.createNativeQuery(
                    "GRANT pg_read_all_data TO "+role).executeUpdate());
            try {
                assertThrows(AccessDeniedException.class,()->rt.executeWithoutResult(ignored->
                        sel.requireRestrictedDevelopmentRuntime(role)));
            } finally {
                transaction().executeWithoutResult(ignored->manager.createNativeQuery(
                        "REVOKE pg_read_all_data FROM "+role).executeUpdate());
            }
            rt.executeWithoutResult(ignored->sel.requireRestrictedDevelopmentRuntime(role));
            var issue=persistableIssue(scope,developmentApprovalId());
            var secret=new EnrollmentTokenCodec().generate();
            AdminPrincipal principal=Mockito.mock(AdminPrincipal.class);
            Mockito.when(principal.isEnabled()).thenReturn(true);
            Mockito.when(principal.userId()).thenReturn(scope[0]);
            SecurityContextHolder.getContext().setAuthentication(
                    UsernamePasswordAuthenticationToken.authenticated(principal,null,List.of()));
            UUID token;
            try {
                java.util.function.Supplier<UUID> issueTx=()->rt.execute(ignored->{
                    sel.requireFreshDevelopmentIssueTimer();
                    sel.applyDevelopmentIssueBudget(issue);
                    sel.requireRestrictedDevelopmentRuntime(role);
                    sel.requireActiveDevelopmentRowSecurity();
                    sel.requireTrustedDevelopmentAuthority();
                    sel.requireLockedEmptyDevelopmentScope(scope[0],scope[1]);
                    return tokens.insertApprovedDevelopment(issue,secret.verifier());
                });
                assertThrows(RuntimeException.class,issueTx::get);
                assertEquals(0L,developmentGroupTokenCount(scope[1]));
                assertEquals("42501",assertThrows(java.sql.SQLException.class,()->
                        publishTrustedApproval(authority,issue,developmentApprovalId(),"issue",
                                issue.notBefore(),issue.expires(),
                                "jsonb_build_object('token_verifier',CAST(? AS text),'extra','not-allowed')",
                                java.util.HexFormat.of().formatHex(secret.verifier()))).getSQLState());
                publishTrustedApproval(authority,issue,issue.approvalId(),"issue",issue.notBefore(),issue.expires(),
                        "jsonb_build_object('token_verifier',CAST(? AS text))",
                        java.util.HexFormat.of().formatHex(secret.verifier()));
                var failed=assertThrows(RuntimeException.class,issueTx::get);
                boolean privilege=false;
                for(Throwable cause=failed;cause!=null;cause=cause.getCause()) {
                    if(cause instanceof java.sql.SQLException sql && "42501".equals(sql.getSQLState())
                        && sql.getMessage().contains("admin_access_log")) {privilege=true;break;}
                }
                assertTrue(privilege,"must reach real audit privilege failure");
                assertEquals(0L,developmentGroupTokenCount(scope[1]));
                assertEquals(0L,trustedTerminalCount(issue.approvalId()));
                transaction().executeWithoutResult(ignored->manager.createNativeQuery(
                        "GRANT INSERT(principal_id,resource_id,device_group_id,action,outcome,recorded_at) ON admin_access_log TO "+role).executeUpdate());
                long expiredEnd=Instant.now().getEpochSecond()-1;
                assertEquals("42501",assertThrows(java.sql.SQLException.class,()->
                        publishTrustedApproval(authority,issue,developmentApprovalId(),"issue",
                                expiredEnd-30,expiredEnd,"jsonb_build_object('token_verifier',CAST(? AS text))",
                                java.util.HexFormat.of().formatHex(secret.verifier()))).getSQLState());
                // Test the migrated product arbitration itself using the
                // existing real JDBC issue staging helper, not prototype DDL.
                try(var db=java.sql.DriverManager.getConnection(postgres.getJdbcUrl(),role,password)) {
                    String verifier=java.util.HexFormat.of().formatHex(secret.verifier());
                    db.setAutoCommit(false);
                    authority.setAutoCommit(false);
                    try(var st=db.createStatement()){st.execute("SET lock_timeout='500ms'");}
                    db.commit();
                    try(var st=authority.createStatement()){st.execute("SET lock_timeout='500ms'");}
                    authority.commit();
                    try {
                        var revokeFirst=persistableIssue(scope,developmentApprovalId());
                        String v1="e1".repeat(32);
                        publishTrustedApproval(authority,revokeFirst,revokeFirst.approvalId(),"issue",
                                revokeFirst.notBefore(),revokeFirst.expires(),"jsonb_build_object('token_verifier',CAST(? AS text))",v1);
                        authority.commit();
                        stageTrustedRevocation(authority,revokeFirst.approvalId());
                        assertEquals("55P03",assertThrows(java.sql.SQLException.class,()->
                                submitAuthorityIssue(db,revokeFirst,revokeFirst.baseline().uid(),v1)).getSQLState());
                        authority.commit();
                        assertEquals("42501",assertThrows(java.sql.SQLException.class,()->
                                submitAuthorityIssue(db,revokeFirst,revokeFirst.baseline().uid(),v1)).getSQLState());
                        assertEquals(0L,developmentIssueCount(revokeFirst.approvalId()));
                        assertEquals(1L,trustedTerminalCount(revokeFirst.approvalId(),"revoke"));

                        var rollbackFirst=persistableIssue(scope,developmentApprovalId());
                        String v2="e2".repeat(32);
                        publishTrustedApproval(authority,rollbackFirst,rollbackFirst.approvalId(),"issue",
                                rollbackFirst.notBefore(),rollbackFirst.expires(),"jsonb_build_object('token_verifier',CAST(? AS text))",v2);
                        authority.commit();
                        stageAuthorityIssue(db,rollbackFirst,rollbackFirst.baseline().uid(),v2);
                        try {
                            assertEquals("55P03",assertThrows(java.sql.SQLException.class,()->
                                    stageTrustedRevocation(authority,rollbackFirst.approvalId())).getSQLState());
                        } finally {authority.rollback();db.rollback();}
                        assertEquals(0L,trustedTerminalCount(rollbackFirst.approvalId()));
                        assertEquals(0L,developmentIssueCount(rollbackFirst.approvalId()));
                        stageTrustedRevocation(authority,rollbackFirst.approvalId());
                        authority.commit();
                        assertEquals("42501",assertThrows(java.sql.SQLException.class,()->
                                submitAuthorityIssue(db,rollbackFirst,rollbackFirst.baseline().uid(),v2)).getSQLState());

                        // A committed independent tuple is necessary, even
                        // with the exact scope and otherwise valid receipt.
                        assertEquals("42501",assertThrows(java.sql.SQLException.class,()->
                                submitAuthorityIssue(db,issue,issue.baseline().uid(),"e3".repeat(32))).getSQLState());
                        assertEquals(0L,developmentGroupTokenCount(scope[1]));
                        stageAuthorityIssue(db,issue,issue.baseline().uid(),verifier);
                        try {
                            assertEquals("55P03",assertThrows(java.sql.SQLException.class,()->
                                    stageTrustedRevocation(authority,issue.approvalId())).getSQLState());
                        } finally {authority.rollback();db.rollback();}
                        assertEquals(0L,trustedTerminalCount(issue.approvalId()));
                        assertEquals(0L,developmentGroupTokenCount(scope[1]));
                    } finally {
                        authority.rollback();db.rollback();
                        authority.setAutoCommit(true);
                    }
                }
                // The positive commit remains on the actual JPA path.
                // Keep its terminal row uncommitted while the independent
                // approver attempts revocation, then commit that exact issue.
                authority.setAutoCommit(false);
                try {
                    token=rt.execute(ignored->{
                        UUID issued=issueTx.get();
                        try {
                            assertEquals("55P03",assertThrows(java.sql.SQLException.class,()->
                                    stageTrustedRevocation(authority,issue.approvalId())).getSQLState());
                        } finally {
                            try {authority.rollback();}
                            catch(java.sql.SQLException failure) {throw new IllegalStateException(failure);}
                        }
                        return issued;
                    });
                } finally {authority.rollback();authority.setAutoCommit(true);}
                assertEquals(1L,trustedTerminalCount(issue.approvalId(),"consume"));
                assertEquals(0L,trustedTerminalCount(issue.approvalId(),"revoke"));
            } finally { SecurityContextHolder.clearContext(); }
            var keys=syntheticP256Keys();
            var csr=new CertificateSigningRequestValidator().validate(syntheticP256Csr(keys));
            var pair=pairApproval(issue,token,csr,developmentApprovalId());
            java.util.function.Function<DevelopmentEnrollmentApproval.PairApproval,PendingEnrollmentRepository.PendingDevice> runPair=p->rt.execute(ignored->{
                sel.requireFreshDevelopmentIssueTimer();sel.applyDevelopmentPairBudget(p);
                sel.requireRestrictedDevelopmentRuntime(role);
                sel.requireActiveDevelopmentRowSecurity();
                sel.requireTrustedDevelopmentAuthority();
                return pairs.registerApprovedPair(p,secret.verifier(),csr);
            });
            java.util.function.Supplier<PendingEnrollmentRepository.PendingDevice> pairTx=()->runPair.apply(pair);
            assertThrows(RuntimeException.class,pairTx::get);
            assertEquals(0L,trustedTerminalCount(pair.approvalId()));
            String pairBinding="jsonb_build_object('issue_approval_id',CAST(? AS uuid),'token_id',CAST(? AS uuid),"
                            +"'csr_sha256',CAST(? AS text),'spki_sha256',CAST(? AS text))";
            var wrongPair=pairApproval(issue,token,csr,developmentApprovalId());
            publishTrustedApproval(authority,issue,wrongPair.approvalId(),"pair",wrongPair.notBefore(),wrongPair.expires(),
                    pairBinding,issue.approvalId(),token,wrongPair.csrSha256(),"f1".repeat(32));
            assertTrustedBindingDenied(()->runPair.apply(wrongPair));
            assertEquals(0L,trustedTerminalCount(wrongPair.approvalId()));
            var revokedPair=pairApproval(issue,token,csr,developmentApprovalId());
            publishTrustedApproval(authority,issue,revokedPair.approvalId(),"pair",revokedPair.notBefore(),revokedPair.expires(),
                    pairBinding,issue.approvalId(),token,revokedPair.csrSha256(),revokedPair.spkiSha256());
            assertTrustedRevocationWins(authority,revokedPair.approvalId(),()->runPair.apply(revokedPair));
            assertEquals(0L,pairDeviceCount(scope[1]));
            publishTrustedApproval(authority,issue,pair.approvalId(),"pair",pair.notBefore(),pair.expires(),
                    pairBinding,issue.approvalId(),token,pair.csrSha256(),pair.spkiSha256());
            rt.executeWithoutResult(status->{pairTx.get();status.setRollbackOnly();});
            assertEquals(0L,pairDeviceCount(scope[1]));
            assertEquals(0L,trustedTerminalCount(pair.approvalId()));
            var pending=pairTx.get();
            var f=new LifecycleFixture(scope,pair,pending.deviceId(),keys,csr);
            var issuer=syntheticIssuer();
            var leaf=new ClientCertificateProfileValidator(issuer.root(),Clock.systemUTC()).validate(
                    syntheticSignedLeaf(issuer,f.device(),keys),f.device(),csr.spkiSha256Digest());
            UUID prior=pair.approvalId();
            for(var action:DevelopmentEnrollmentApproval.Action.values()) {
                var a=lifecycleApproval(f,action,prior,action==DevelopmentEnrollmentApproval.Action.REVIEW?null:leaf,
                        developmentApprovalId());
                java.util.function.Consumer<DevelopmentEnrollmentApproval.LifecycleApproval> runLifecycle=candidate->rt.executeWithoutResult(ignored->{
                    sel.requireFreshDevelopmentIssueTimer();sel.applyDevelopmentLifecycleBudget(candidate);
                    sel.requireRestrictedDevelopmentRuntime(role);
                    sel.requireActiveDevelopmentRowSecurity();
                    sel.requireTrustedDevelopmentAuthority();
                    reg.commitDevelopmentLifecycle(candidate,action==DevelopmentEnrollmentApproval.Action.REGISTER?leaf:null);
                });
                Runnable lifecycleTx=()->runLifecycle.accept(a);
                assertThrows(RuntimeException.class,lifecycleTx::run);
                assertEquals(0L,trustedTerminalCount(a.approvalId()));
                boolean review=action==DevelopmentEnrollmentApproval.Action.REVIEW;
                UUID activateCredential=action==DevelopmentEnrollmentApproval.Action.ACTIVATE
                        ?(UUID)manager.createNativeQuery("SELECT id FROM device_credentials WHERE device_id=:id")
                        .setParameter("id",f.device()).getSingleResult():null;
                String lifecycleBinding="jsonb_build_object('issue_approval_id',CAST(? AS uuid),'parent_approval_id',CAST(? AS uuid),"
                        +"'pair_approval_id',CAST(? AS uuid),'device_id',CAST(? AS uuid),'csr_sha256',CAST(? AS text),"
                        +"'spki_sha256',CAST(? AS text),'fingerprint',CAST(? AS text),'issuer_id',CAST(? AS text),"
                        +"'serial_number',CAST(? AS text),'issued_at',extract(epoch FROM CAST(? AS timestamptz)),"
                        +"'expires_at',extract(epoch FROM CAST(? AS timestamptz)),'credential_id',CAST(? AS uuid))";
                var wrong=lifecycleApproval(f,action,prior,review?null:leaf,developmentApprovalId());
                publishTrustedApproval(authority,issue,wrong.approvalId(),action.code(),wrong.notBefore(),wrong.expires(),
                        lifecycleBinding,issue.approvalId(),wrong.parentApprovalId(),wrong.pairApprovalId(),wrong.deviceId(),wrong.csrSha256(),
                        "f2".repeat(32),review?null:leaf.fingerprint(),review?null:leaf.issuerId(),
                        review?null:leaf.serial(),review?null:leaf.issuedAt().toString(),
                        review?null:leaf.expiresAt().toString(),activateCredential);
                assertTrustedBindingDenied(()->runLifecycle.accept(wrong));
                assertEquals(0L,trustedTerminalCount(wrong.approvalId()));
                var revoked=lifecycleApproval(f,action,prior,review?null:leaf,developmentApprovalId());
                publishTrustedApproval(authority,issue,revoked.approvalId(),action.code(),revoked.notBefore(),revoked.expires(),
                        lifecycleBinding,issue.approvalId(),revoked.parentApprovalId(),revoked.pairApprovalId(),revoked.deviceId(),revoked.csrSha256(),
                        revoked.spkiSha256(),review?null:leaf.fingerprint(),review?null:leaf.issuerId(),
                        review?null:leaf.serial(),review?null:leaf.issuedAt().toString(),
                        review?null:leaf.expiresAt().toString(),activateCredential);
                assertTrustedRevocationWins(authority,revoked.approvalId(),()->runLifecycle.accept(revoked));
                long before=lifecycleCount(f.device());
                publishTrustedApproval(authority,issue,a.approvalId(),action.code(),a.notBefore(),a.expires(),
                        lifecycleBinding,issue.approvalId(),a.parentApprovalId(),a.pairApprovalId(),a.deviceId(),a.csrSha256(),
                        a.spkiSha256(),review?null:leaf.fingerprint(),review?null:leaf.issuerId(),
                        review?null:leaf.serial(),review?null:leaf.issuedAt().toString(),
                        review?null:leaf.expiresAt().toString(),activateCredential);
                rt.executeWithoutResult(status->{lifecycleTx.run();status.setRollbackOnly();});
                assertEquals(before,lifecycleCount(f.device()));
                assertEquals(0L,trustedTerminalCount(a.approvalId()));
                lifecycleTx.run();
                assertEquals(1L,trustedTerminalCount(a.approvalId()));
                prior=a.approvalId();
            }
            assertEquals(Boolean.TRUE,rt.execute(ignored->reg.alreadyActivatedDevelopment(f.device(),leaf.fingerprint())));
            UUID credential=(UUID)manager.createNativeQuery("SELECT id FROM device_credentials WHERE device_id=:id")
                    .setParameter("id",f.device()).getSingleResult();
            var close=closeApproval(f,credential,leaf.fingerprint());
            java.util.function.Consumer<DevelopmentEnrollmentApproval.CloseApproval> runClose=candidate->rt.executeWithoutResult(ignored->{
                sel.requireFreshDevelopmentIssueTimer();sel.applyDevelopmentCloseBudget(candidate);
                sel.requireRestrictedDevelopmentRuntime(null);
                sel.requireActiveDevelopmentRowSecurity();
                sel.requireTrustedDevelopmentAuthority();
                sel.commitDevelopmentClose(candidate);
            });
            Runnable closeTx=()->runClose.accept(close);
            assertThrows(RuntimeException.class,closeTx::run);
            assertEquals(0L,trustedTerminalCount(close.approvalId()));
            String closeBinding="jsonb_build_object('issue_approval_id',CAST(? AS uuid),'token_id',CAST(? AS uuid),"
                    +"'pair_approval_id',CAST(? AS uuid),'device_id',CAST(? AS uuid),'credential_id',CAST(? AS uuid),"
                    +"'fingerprint',CAST(? AS text))";
            var wrongClose=closeApproval(f,credential,leaf.fingerprint());
            publishTrustedApproval(authority,issue,wrongClose.approvalId(),"close",wrongClose.notBefore(),wrongClose.expires(),
                    closeBinding,issue.approvalId(),token,wrongClose.pairApprovalId(),wrongClose.deviceId(),
                    wrongClose.credentialId(),"f3".repeat(32));
            assertTrustedBindingDenied(()->runClose.accept(wrongClose));
            assertEquals(0L,trustedTerminalCount(wrongClose.approvalId()));
            var revokedClose=closeApproval(f,credential,leaf.fingerprint());
            publishTrustedApproval(authority,issue,revokedClose.approvalId(),"close",revokedClose.notBefore(),revokedClose.expires(),
                    closeBinding,issue.approvalId(),token,revokedClose.pairApprovalId(),revokedClose.deviceId(),
                    revokedClose.credentialId(),revokedClose.fingerprint());
            assertTrustedRevocationWins(authority,revokedClose.approvalId(),()->runClose.accept(revokedClose));
            publishTrustedApproval(authority,issue,close.approvalId(),"close",close.notBefore(),close.expires(),
                    closeBinding,issue.approvalId(),token,close.pairApprovalId(),close.deviceId(),
                    close.credentialId(),close.fingerprint());
            rt.executeWithoutResult(status->{closeTx.run();status.setRollbackOnly();});
            assertEquals(0L,trustedTerminalCount(close.approvalId()));
            assertEquals(Boolean.TRUE,rt.execute(ignored->reg.alreadyActivatedDevelopment(f.device(),leaf.fingerprint())));
            closeTx.run();
            assertEquals(1L,trustedTerminalCount(close.approvalId()));
            assertEquals(Boolean.FALSE,rt.execute(ignored->reg.alreadyActivatedDevelopment(f.device(),leaf.fingerprint())));
            assertEquals(3L,lifecycleCount(f.device()));
            try(var conn=java.sql.DriverManager.getConnection(postgres.getJdbcUrl(),role,password);
                var st=conn.createStatement()) {
                for(String query:List.of(
                        "SELECT id FROM users WHERE id='"+adminId+"'",
                        "SELECT id FROM device_groups WHERE id='"+groupId+"'",
                        "SELECT id FROM devices WHERE id='"+deviceId+"'",
                        "SELECT id FROM enrollment_tokens WHERE group_id='"+groupId+"'",
                        "SELECT id FROM admin_access_log")) {
                    try(var rows=st.executeQuery(query)) {
                        if(query.equals("SELECT id FROM admin_access_log")) {
                            int n=0;while(rows.next())n++;assertEquals(6,n);
                        } else assertTrue(!rows.next(),query);
                    }
                }
                for(String denied:List.of(
                        "SELECT password_hash FROM users","SELECT * FROM admin_access_log",
                        "SELECT pf01_authority.install_scope_policies('"+role+"','"+arbiter+"',ARRAY[]::name[])",
                        "UPDATE users SET created_at=clock_timestamp()",
                        "UPDATE roles SET code=code",
                        "UPDATE device_groups SET created_at=clock_timestamp()",
                        "UPDATE devices SET hostname='not-allowed'",
                        "INSERT INTO development_enrollment_issue_receipts(consumed_at) VALUES(clock_timestamp())",
                        "INSERT INTO pf01_authority.terminal(approval_id,decision) VALUES ('"+issue.approvalId()+"','revoke')",
                        "DELETE FROM pf01_authority.approval WHERE false",
                        "SELECT pf01_authority.publish_approval(uuidv7(),'issue','{}'::jsonb,clock_timestamp()-interval '1 second',clock_timestamp()+interval '30 seconds')",
                        "SELECT pf01_authority.revoke_approval('"+issue.approvalId()+"')",
                        "SET ROLE "+approver,"SET ROLE "+arbiter,
                        "INSERT INTO development_enrollment_approval_claims VALUES (uuidv7(),'issue')",
                        "INSERT INTO admin_access_log(principal_id,resource_id,device_group_id,action,outcome) VALUES ('"
                            +scope[0]+"',uuidv7(),'"+scope[1]+"','development_enrollment_token.issue','allowed')",
                        "DELETE FROM development_enrollment_close_receipts WHERE false",
                        "UPDATE development_enrollment_lifecycle_receipts SET action='review' WHERE false",
                        "DELETE FROM admin_access_log WHERE false",
                        "TRUNCATE development_enrollment_approval_claims CASCADE",
                        "ALTER TABLE devices DISABLE TRIGGER ALL",
                        "CREATE TABLE pf01_illegal_runtime_table(id int)")) {
                    var failure=assertThrows(java.sql.SQLException.class,()->st.execute(denied));
                    assertEquals("42501",failure.getSQLState(),denied);
                }
            }
            assertEquals(0L,count("credentials"));assertEquals(0L,count("audit"));
            assertEquals(1L,trustedTerminalCount(issue.approvalId()));
            assertEquals(1L,trustedTerminalCount(pair.approvalId()));
            try(var st=authority.createStatement()) {
                assertEquals("23505",assertThrows(java.sql.SQLException.class,()->
                        stageTrustedRevocation(authority,issue.approvalId())).getSQLState());
                assertEquals("42501",assertThrows(java.sql.SQLException.class,()->st.executeUpdate(
                        "INSERT INTO pf01_authority.revocation VALUES ('"+issue.approvalId()+"')")).getSQLState());
                assertEquals("42501",assertThrows(java.sql.SQLException.class,()->st.executeUpdate(
                        "INSERT INTO pf01_authority.terminal(approval_id,decision) VALUES ('"+issue.approvalId()+"','revoke')")).getSQLState());
            }
        } finally {
            transaction().executeWithoutResult(ignored->{
                for(String table:policyTables) {
                    var policies=manager.createNativeQuery("""
                            SELECT policyname FROM pg_policies WHERE schemaname='public' AND tablename=:table
                              AND (policyname LIKE 'pf01_runtime_%' OR policyname LIKE 'pf01_legacy_%' OR policyname='pf01_arbiter_read')
                            """).setParameter("table",table).getResultList();
                    for(Object policy:policies) manager.createNativeQuery("DROP POLICY "+policy+" ON public."+table).executeUpdate();
                    manager.createNativeQuery("ALTER TABLE public."+table+" DISABLE ROW LEVEL SECURITY").executeUpdate();
                }
                for(String f:authorityFunctions) manager.createNativeQuery(
                        "ALTER FUNCTION pf01_authority."+f+" OWNER TO "+postgres.getUsername()).executeUpdate();
            });
        }
    }


    // Actual Spring authentication, service proxies, JDBC runtime/approver
    // identities, RLS and PKIX; only protected OS observations are replaced.
    // No production switch, parser bypass or live credential is added.
    private void exerciseProductServices(org.springframework.context.ConfigurableApplicationContext ctx,
            java.sql.Connection authority,String role,UUID[] scope,SyntheticIssuer issuer,
            org.springframework.security.core.Authentication authentication) throws Exception {
        var tokens=ctx.getBean(EnrollmentTokenIssuer.class);
        var facade=ctx.getBean(AuthenticatedEnrollmentTokenIssuer.class);
        var pairs=ctx.getBean(PendingEnrollmentService.class);
        var registrar=ctx.getBean(ReviewedDeviceCertificateRegistrationService.class);
        var sel=ctx.getBean(EnrollmentSelectionService.class);
        var base=persistableIssue(scope,developmentApprovalId()).baseline();
        var ttl=Duration.ofMinutes(5);
        var principal=(AdminPrincipal)authentication.getPrincipal();
        assertTrue(principal.isEnabled());
        assertEquals(scope[0],principal.userId());
        assertEquals(base.sessionVersion(),principal.sessionVersion());
        SecurityContextHolder.getContext().setAuthentication(authentication);
        try(var root=Mockito.mockStatic(DevelopmentEnrollmentApproval.class);
            var transport=Mockito.mockStatic(DevelopmentEnrollmentHttpMode.class)) {
            transport.when(DevelopmentEnrollmentHttpMode::approvedRuntimeRole).thenReturn(role);
            root.when(DevelopmentEnrollmentApproval::current).thenReturn(java.util.Optional.of(base));
            var prepared=facade.prepareApprovedDevelopment(scope[1],1,ttl);
            assertEquals(base.admin(),prepared.adminId());
            assertEquals(base.group(),prepared.groupId());
            assertEquals(base.sessionVersion(),prepared.sessionVersion());
            assertEquals(0L,developmentGroupTokenCount(scope[1]));
            var expiredIssue=new DevelopmentEnrollmentApproval.IssueTokenApproval(base,developmentApprovalId(),1,300,
                    prepared.preparedAt(),Instant.now().getEpochSecond()+3);
            publishTrustedApproval(authority,expiredIssue,expiredIssue.approvalId(),"issue",
                    expiredIssue.notBefore(),expiredIssue.expires(),
                    "jsonb_build_object('token_verifier',CAST(? AS text))",prepared.verifierSha256());
            awaitApprovalExpiry(expiredIssue.expires());
            root.when(()->DevelopmentEnrollmentApproval.currentIssueToken(scope[0],scope[1],base.sessionVersion(),1,ttl))
                    .thenReturn(java.util.Optional.of(expiredIssue));
            assertThrows(AccessDeniedException.class,()->facade.issueApprovedDevelopment(scope[1],1,ttl));
            assertEquals(0L,trustedTerminalCount(expiredIssue.approvalId()));
            assertEquals(0L,developmentGroupTokenCount(scope[1]));
            var issue=new DevelopmentEnrollmentApproval.IssueTokenApproval(base,developmentApprovalId(),1,300,
                    prepared.preparedAt(),Math.min(prepared.expiresAt(),Instant.now().getEpochSecond()+60));
            publishTrustedApproval(authority,issue,issue.approvalId(),"issue",issue.notBefore(),issue.expires(),
                    "jsonb_build_object('token_verifier',CAST(? AS text))",prepared.verifierSha256());
            root.when(()->DevelopmentEnrollmentApproval.currentIssueToken(scope[0],scope[1],base.sessionVersion(),1,ttl))
                    .thenReturn(java.util.Optional.of(issue));
            var issued=facade.issueApprovedDevelopment(scope[1],1,ttl);
            assertEquals(prepared.verifierSha256(),java.util.HexFormat.of().formatHex(
                    new EnrollmentTokenCodec().verifierFor(issued.plaintext())));
            assertEquals(1L,trustedTerminalCount(issue.approvalId(),"consume"));
            assertThrows(AccessDeniedException.class,()->tokens.issueApprovedDevelopment(scope[1],1,ttl));
            var keys=syntheticP256Keys();
            String csrPem=syntheticP256Csr(keys);
            var csr=new CertificateSigningRequestValidator().validate(csrPem);
            String pairBinding="jsonb_build_object('issue_approval_id',CAST(? AS uuid),'token_id',CAST(? AS uuid),"
                    +"'csr_sha256',CAST(? AS text),'spki_sha256',CAST(? AS text))";
            // A published, once-valid approval becomes unusable on DB wall time.
            long now=Instant.now().getEpochSecond();
            var expired=new DevelopmentEnrollmentApproval.PairApproval(base,developmentApprovalId(),issue.approvalId(),
                    issued.id(),1,csr.csrSha256Digest(),csr.spkiSha256Digest(),now-1,now+3);
            publishTrustedApproval(authority,issue,expired.approvalId(),"pair",expired.notBefore(),expired.expires(),
                    pairBinding,issue.approvalId(),issued.id(),expired.csrSha256(),expired.spkiSha256());
            awaitApprovalExpiry(expired.expires());
            root.when(()->DevelopmentEnrollmentApproval.currentPair(Mockito.eq(1L),
                    Mockito.any(CertificateSigningRequestValidator.ValidatedCsr.class)))
                    .thenReturn(java.util.Optional.of(expired));
            assertThrows(AccessDeniedException.class,()->pairs.registerApprovedDevelopment(issued.plaintext(),1,csrPem));
            assertEquals(0L,trustedTerminalCount(expired.approvalId()));
            assertEquals(0L,pairDeviceCount(scope[1]));
            var pair=pairApproval(issue,issued.id(),csr,developmentApprovalId());
            publishTrustedApproval(authority,issue,pair.approvalId(),"pair",pair.notBefore(),pair.expires(),
                    pairBinding,issue.approvalId(),issued.id(),pair.csrSha256(),pair.spkiSha256());
            root.when(()->DevelopmentEnrollmentApproval.currentPair(Mockito.eq(1L),
                    Mockito.any(CertificateSigningRequestValidator.ValidatedCsr.class)))
                    .thenReturn(java.util.Optional.of(pair));
            var pending=pairs.registerApprovedDevelopment(issued.plaintext(),1,csrPem);
            assertEquals(1L,trustedTerminalCount(pair.approvalId(),"consume"));
            var f=new LifecycleFixture(scope,pair,pending.deviceId(),keys,csr);
            String leafPem=syntheticSignedLeaf(issuer,f.device(),keys);
            var leaf=new ClientCertificateProfileValidator(issuer.root(),Clock.systemUTC()).validate(
                    leafPem,f.device(),csr.spkiSha256Digest());
            UUID prior=pair.approvalId();
            for(var action:DevelopmentEnrollmentApproval.Action.values()) {
                boolean review=action==DevelopmentEnrollmentApproval.Action.REVIEW;
                var a=lifecycleApproval(f,action,prior,review?null:leaf,developmentApprovalId());
                UUID credential=action==DevelopmentEnrollmentApproval.Action.ACTIVATE
                        ?(UUID)manager.createNativeQuery("SELECT id FROM device_credentials WHERE device_id=:id")
                            .setParameter("id",f.device()).getSingleResult():null;
                String binding="jsonb_build_object('issue_approval_id',CAST(? AS uuid),'parent_approval_id',CAST(? AS uuid),"
                        +"'pair_approval_id',CAST(? AS uuid),'device_id',CAST(? AS uuid),'csr_sha256',CAST(? AS text),"
                        +"'spki_sha256',CAST(? AS text),'fingerprint',CAST(? AS text),'issuer_id',CAST(? AS text),"
                        +"'serial_number',CAST(? AS text),'issued_at',extract(epoch FROM CAST(? AS timestamptz)),"
                        +"'expires_at',extract(epoch FROM CAST(? AS timestamptz)),'credential_id',CAST(? AS uuid))";
                long deadline=Instant.now().getEpochSecond()+3;
                var expiredAction=new DevelopmentEnrollmentApproval.LifecycleApproval(a.baseline(),action,
                        developmentApprovalId(),a.parentApprovalId(),a.pairApprovalId(),a.deviceId(),a.csrSha256(),
                        a.spkiSha256(),a.fingerprint(),a.issuer(),deadline-4,deadline);
                publishTrustedApproval(authority,issue,expiredAction.approvalId(),action.code(),
                        expiredAction.notBefore(),expiredAction.expires(),binding,issue.approvalId(),a.parentApprovalId(),a.pairApprovalId(),a.deviceId(),a.csrSha256(),a.spkiSha256(),
                        review?null:leaf.fingerprint(),review?null:leaf.issuerId(),review?null:leaf.serial(),
                        review?null:leaf.issuedAt().toString(),review?null:leaf.expiresAt().toString(),credential);
                awaitApprovalExpiry(deadline);
                root.when(()->DevelopmentEnrollmentApproval.currentLifecycle(action,f.device()))
                        .thenReturn(java.util.Optional.of(expiredAction));
                long before=lifecycleCount(f.device());
                assertThrows(AccessDeniedException.class,()->{
                    switch(action) {
                        case REVIEW -> registrar.prepareApprovedDevelopmentReview(f.device());
                        case REGISTER -> registrar.registerApprovedDevelopment(f.device(),csr.csrSha256Digest(),leafPem,leaf.issuerId());
                        case ACTIVATE -> registrar.activateApprovedDevelopment(f.device(),leaf.fingerprint(),leaf.issuerId());
                    }
                });
                assertEquals(0L,trustedTerminalCount(expiredAction.approvalId()));
                assertEquals(before,lifecycleCount(f.device()));
                publishTrustedApproval(authority,issue,a.approvalId(),action.code(),a.notBefore(),a.expires(),
                        binding,issue.approvalId(),a.parentApprovalId(),a.pairApprovalId(),a.deviceId(),a.csrSha256(),a.spkiSha256(),
                        review?null:leaf.fingerprint(),review?null:leaf.issuerId(),review?null:leaf.serial(),
                        review?null:leaf.issuedAt().toString(),review?null:leaf.expiresAt().toString(),credential);
                root.when(()->DevelopmentEnrollmentApproval.currentLifecycle(action,f.device())).thenReturn(java.util.Optional.of(a));
                switch(action) {
                    case REVIEW -> assertEquals(csr.csrSha256Digest(),registrar.prepareApprovedDevelopmentReview(f.device()).csrSha256());
                    case REGISTER -> assertEquals(leaf.fingerprint(),registrar.registerApprovedDevelopment(
                            f.device(),csr.csrSha256Digest(),leafPem,leaf.issuerId()).fingerprint());
                    case ACTIVATE -> {
                        registrar.activateApprovedDevelopment(f.device(),leaf.fingerprint(),leaf.issuerId());
                        registrar.activateApprovedDevelopment(f.device(),leaf.fingerprint(),leaf.issuerId());
                    }
                }
                assertEquals(1L,trustedTerminalCount(a.approvalId(),"consume"));
                prior=a.approvalId();
            }
            UUID credential=(UUID)manager.createNativeQuery("SELECT id FROM device_credentials WHERE device_id=:id")
                    .setParameter("id",f.device()).getSingleResult();
            var close=closeApproval(f,credential,leaf.fingerprint());
            String closeBinding="jsonb_build_object('issue_approval_id',CAST(? AS uuid),'token_id',CAST(? AS uuid),"
                    +"'pair_approval_id',CAST(? AS uuid),'device_id',CAST(? AS uuid),'credential_id',CAST(? AS uuid),"
                    +"'fingerprint',CAST(? AS text))";
            long deadline=Instant.now().getEpochSecond()+3;
            var expiredClose=new DevelopmentEnrollmentApproval.CloseApproval(close.baseline(),developmentApprovalId(),
                    close.issueApprovalId(),close.tokenId(),close.pairApprovalId(),close.deviceId(),
                    close.credentialId(),close.fingerprint(),deadline-4,deadline);
            publishTrustedApproval(authority,issue,expiredClose.approvalId(),"close",
                    expiredClose.notBefore(),expiredClose.expires(),closeBinding,issue.approvalId(),issued.id(),close.pairApprovalId(),close.deviceId(),
                    close.credentialId(),close.fingerprint());
            awaitApprovalExpiry(deadline);
            root.when(()->DevelopmentEnrollmentApproval.currentClose(issue.approvalId()))
                    .thenReturn(java.util.Optional.of(expiredClose));
            assertThrows(AccessDeniedException.class,()->sel.closeApprovedDevelopment(expiredClose,role));
            assertEquals(0L,trustedTerminalCount(expiredClose.approvalId()));
            assertEquals("active",manager.createNativeQuery("SELECT enrollment_state FROM devices WHERE id=:id")
                    .setParameter("id",f.device()).getSingleResult());
            publishTrustedApproval(authority,issue,close.approvalId(),"close",close.notBefore(),close.expires(),
                    closeBinding,issue.approvalId(),issued.id(),close.pairApprovalId(),close.deviceId(),
                    close.credentialId(),close.fingerprint());
            root.when(()->DevelopmentEnrollmentApproval.currentClose(issue.approvalId())).thenReturn(java.util.Optional.of(close));
            SecurityContextHolder.clearContext();
            sel.closeApprovedDevelopment(close,role);
            assertEquals(1L,trustedTerminalCount(close.approvalId(),"consume"));
            assertEquals(3L,lifecycleCount(f.device()));
            assertEquals("revoked",manager.createNativeQuery("SELECT enrollment_state FROM devices WHERE id=:id")
                    .setParameter("id",f.device()).getSingleResult());
            assertEquals("revoked",manager.createNativeQuery("SELECT status FROM device_credentials WHERE id=:id")
                    .setParameter("id",credential).getSingleResult());
            assertEquals(6L,((Number)manager.createNativeQuery("SELECT count(*) FROM admin_access_log WHERE device_group_id=:g")
                    .setParameter("g",scope[1]).getSingleResult()).longValue());
        } finally {SecurityContextHolder.clearContext();}
    }

    // Wait on the actual database clock, with a bounded duration. No clock
    // override, expired-at-publication fixture, or mutable approval history.
    private void awaitApprovalExpiry(long deadline) {
        assertEquals(Boolean.TRUE,manager.createNativeQuery("""
                SELECT clock_timestamp()>=to_timestamp(:deadline)
                FROM pg_sleep(GREATEST(0,LEAST(5,extract(epoch FROM
                    to_timestamp(:deadline)-clock_timestamp())+0.1))::double precision)
                """).setParameter("deadline",deadline).getSingleResult());
    }

    private void assertTrustedBindingDenied(Runnable write) {
        var denied=assertThrows(RuntimeException.class,write::run);
        boolean exact=false;
        for(Throwable cause=denied;cause!=null;cause=cause.getCause()) {
            if(cause instanceof java.sql.SQLException sql && "42501".equals(sql.getSQLState())
                    && sql.getMessage().contains("independent approval absent or mismatched")) {
                exact=true;break;
            }
        }
        assertTrue(exact,"must reach V35 exact binding guard: "+denied.getClass().getSimpleName());
    }

    private void assertTrustedRevocationWins(java.sql.Connection authority,UUID approval,Runnable write)
            throws java.sql.SQLException {
        stageTrustedRevocation(authority,approval);
        assertThrows(RuntimeException.class,write::run);
        assertEquals(1L,trustedTerminalCount(approval,"revoke"));
        assertEquals(0L,trustedTerminalCount(approval,"consume"));
    }

    private void stageTrustedRevocation(java.sql.Connection issuer,UUID approval) throws java.sql.SQLException {
        try(var st=issuer.prepareStatement("SELECT pf01_authority.revoke_approval(?)")) {
            st.setObject(1,approval);
            try(var rows=st.executeQuery()) {
                assertTrue(rows.next());assertEquals(approval,rows.getObject(1,UUID.class));assertFalse(rows.next());
            }
        }
    }

    private long trustedTerminalCount(UUID approval,String decision) {
        return ((Number)manager.createNativeQuery("""
                SELECT count(*) FROM pf01_authority.terminal WHERE approval_id=:id AND decision=:decision
                """).setParameter("id",approval).setParameter("decision",decision).getSingleResult()).longValue();
    }

    private long trustedTerminalCount(UUID approval) {
        return ((Number)manager.createNativeQuery("SELECT count(*) FROM pf01_authority.terminal WHERE approval_id=:id")
                .setParameter("id",approval).getSingleResult()).longValue();
    }

    private void publishTrustedApproval(java.sql.Connection approver,
            DevelopmentEnrollmentApproval.IssueTokenApproval issue,UUID id,String action,long start,long end,
            String detail,Object... args) throws java.sql.SQLException {
        var b=issue.baseline();
        try(var st=approver.prepareStatement("""
                SELECT pf01_authority.publish_approval(?,?,jsonb_build_object(
                    'admin_id',CAST(? AS uuid),'group_id',CAST(? AS uuid),
                    'server_uid',CAST(? AS bigint),'session_version',CAST(? AS bigint),
                    'notice_version',CAST(? AS bigint),'lifetime_seconds',CAST(? AS bigint),
                    'baseline_not_before',CAST(? AS bigint),'baseline_expires',CAST(? AS bigint)) ||
                """+detail+",to_timestamp(?),to_timestamp(?))")) {
            int p=1;
            st.setObject(p++,id);st.setString(p++,action);
            st.setObject(p++,b.admin());st.setObject(p++,b.group());st.setLong(p++,b.uid());
            st.setLong(p++,b.sessionVersion());st.setLong(p++,issue.noticeVersion());
            st.setLong(p++,issue.lifetimeSeconds());st.setLong(p++,b.notBefore());st.setLong(p++,b.expires());
            for(Object arg:args) st.setObject(p++,arg);
            st.setLong(p++,start);st.setLong(p,end);
            try(var rows=st.executeQuery()) {
                assertTrue(rows.next());assertEquals(id,rows.getObject(1,UUID.class));assertFalse(rows.next());
            }
        }
    }

    @Test
    void independentRolePoliciesIsolateAccountDeviceCredentialAndAuthAudit() throws Exception {
        // Role-bound candidate in the existing disposable PG18 fixture only.
        // Lock-only metadata permissions must not permit actual writes.
        // Not a migration, complete policy set or deployment SQL.
        String role="pf01_scope_synthetic", dbPassword="disposable-pf01-scope-only";
        String login="pf01-scope."+UUID.randomUUID(), oldLogin="pf01-old."+UUID.randomUUID();
        String password="synthetic-"+UUID.randomUUID();
        UUID[] scope=createEmptyDevelopmentScope();
        UUID actor=scope[0], group=scope[1];
        String hash=passwordEncoder.encode(password);
        UUID newDevice=transaction().execute(ignored->{
            for(UUID id:List.of(actor,adminId)) {
                manager.createNativeQuery("UPDATE users SET normalized_login=:login,password_hash=:hash WHERE id=:id")
                        .setParameter("login",id.equals(actor)?login:oldLogin)
                        .setParameter("hash",hash).setParameter("id",id).executeUpdate();
            }
            return (UUID)manager.createNativeQuery("INSERT INTO devices(group_id,enrollment_state) VALUES(:g,'pending_certificate') RETURNING id")
                    .setParameter("g",group).getSingleResult();
        });
        List<String> lockTables=List.of("users","roles","device_groups","user_role_scopes","user_data_grants");
        List<String> policyTables=List.of("users","device_groups","devices","device_credentials",
                "admin_auth_log","roles","user_role_scopes","user_data_grants",
                "enrollment_tokens","device_enrollment_csrs");
        // For reads, conflict visibility and writable lineage are distinct.
        // In particular old rows in the independent group must not disappear
        // from emptiness checks simply because they lack a development marker.
        String tokenScope="(created_by='"+actor+"'::uuid OR group_id='"+group+"'::uuid)";
        String writableToken="(created_by='"+actor+"'::uuid AND group_id='"+group+
                "'::uuid AND development_approval_id IS NOT NULL)";
        String deviceScope="(group_id='"+group+"'::uuid)";
        String writableDevice="("+deviceScope+" AND development_pair_approval_id IS NOT NULL AND replaces_device_id IS NULL)";
        String childScope="(EXISTS (SELECT 1 FROM public.devices d WHERE d.id=device_id AND d.group_id='"+group+"'::uuid))";
        String writableChild="(EXISTS (SELECT 1 FROM public.devices d WHERE d.id=device_id AND d.group_id='"+group+
                "'::uuid AND d.development_pair_approval_id IS NOT NULL AND d.replaces_device_id IS NULL))";
        transaction().executeWithoutResult(ignored->{
            // Cross-scope contamination must be observable by the guard;
            // an AND-only visibility policy would hide these conflicting rows.
            for(boolean foreignActor:List.of(true,false)) {
                UUID u=foreignActor?adminId:actor, g=foreignActor?group:groupId;
                manager.createNativeQuery("""
                        INSERT INTO user_role_scopes(user_id,role_id,device_group_id)
                        SELECT :u,id,:g FROM roles WHERE code='owner_security_admin'
                        """).setParameter("u",u).setParameter("g",g).executeUpdate();
                manager.createNativeQuery("""
                        INSERT INTO user_data_grants(user_id,device_group_id,classification,granted_by,revoked_at)
                        VALUES(:u,:g,'internal_operational',:u,
                               CASE WHEN :revoked THEN clock_timestamp() ELSE NULL END)
                        """).setParameter("u",u).setParameter("g",g).setParameter("revoked",foreignActor).executeUpdate();
            }
            // Four legacy tokens: unrelated, same actor, same group, and both.
            // All are synthetic owner fixtures; none has a development receipt.
            for(UUID u:List.of(adminId,actor)) {
                for(UUID g:List.of(groupId,group)) {
                    String digest=UUID.randomUUID().toString().replace("-","")+
                            UUID.randomUUID().toString().replace("-","");
                    manager.createNativeQuery("""
                            INSERT INTO enrollment_tokens(token_sha256,group_id,policy_notice_version,expires_at,created_by)
                            VALUES(decode(:digest,'hex'),:g,1,clock_timestamp()+interval '1 hour',:u)
                            """).setParameter("digest",digest).setParameter("g",g).setParameter("u",u).executeUpdate();
                }
            }
            manager.createNativeQuery("""
                    INSERT INTO device_enrollment_csrs(device_id,csr_pem_public,csr_sha256_digest,csr_spki_digest,pending_expires_at)
                    VALUES(:id,'synthetic-scoped-csr',:sha,:spki,clock_timestamp()+interval '1 hour')
                    """).setParameter("id",newDevice).setParameter("sha","b".repeat(64))
                    .setParameter("spki",UUID.randomUUID().toString().replace("-","")+
                            UUID.randomUUID().toString().replace("-","")).executeUpdate();
            for(UUID d:List.of(deviceId,newDevice)) {
                String fp=UUID.randomUUID().toString().replace("-","")+UUID.randomUUID().toString().replace("-","");
                manager.createNativeQuery("""
                        INSERT INTO device_credentials(device_id,client_cert_sha256_fingerprint,
                            issuer_id,serial_number,csr_spki_digest,status,issued_at,expires_at)
                        VALUES(:d,:fp,'pf01-scope-synthetic',:serial,:spki,'pending',
                            clock_timestamp(),clock_timestamp()+interval '1 hour')
                        """).setParameter("d",d).setParameter("fp",fp)
                        .setParameter("serial",UUID.randomUUID().toString()).setParameter("spki",csrSpkiSha256).executeUpdate();
            }
        });
        // Commit fixture DML and let the deferred V31/V32 constraint
        // triggers finish before acquiring ALTER TABLE locks for RLS DDL.
        // Do not disable triggers or make the production constraints immediate.
        transaction().executeWithoutResult(ignored->{
            for(String sql:List.of(
                    "CREATE ROLE "+role+" LOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS PASSWORD '"+dbPassword+"'",
                    "GRANT CONNECT ON DATABASE lanveriq_certificate_synthetic TO "+role,
                    "GRANT USAGE ON SCHEMA public TO "+role,
                    "GRANT SELECT(id,normalized_login,password_hash,disabled_at,session_version) ON users TO "+role,
                    "GRANT SELECT ON device_groups,devices,device_credentials,roles,user_role_scopes,user_data_grants,enrollment_tokens,device_enrollment_csrs TO "+role,
                    "GRANT UPDATE(created_at) ON users,device_groups TO "+role,
                    "GRANT UPDATE(code) ON roles TO "+role,
                    "GRANT UPDATE(granted_at) ON user_role_scopes,user_data_grants TO "+role,
                    "GRANT INSERT(group_id,enrollment_state,created_at,development_pair_approval_id),UPDATE(enrollment_state,enrolled_at,revoked_at) ON devices TO "+role,
                    "GRANT INSERT(token_sha256,group_id,policy_notice_version,expires_at,created_by,created_at,development_approval_id),UPDATE(consumed_at) ON enrollment_tokens TO "+role,
                    "GRANT INSERT(device_id,csr_pem_public,csr_sha256_digest,csr_spki_digest,requested_at,pending_expires_at),UPDATE(reviewed_by,reviewed_at) ON device_enrollment_csrs TO "+role,
                    "GRANT INSERT(id,device_id,client_cert_sha256_fingerprint,issuer_id,serial_number,csr_spki_digest,status,issued_at,expires_at),UPDATE(status,revoked_at) ON device_credentials TO "+role,
                    "GRANT INSERT(principal_id,action,outcome) ON admin_auth_log TO "+role,
                    "ALTER TABLE users ENABLE ROW LEVEL SECURITY",
                    "ALTER TABLE device_groups ENABLE ROW LEVEL SECURITY",
                    "ALTER TABLE devices ENABLE ROW LEVEL SECURITY",
                    "ALTER TABLE device_credentials ENABLE ROW LEVEL SECURITY",
                    "ALTER TABLE admin_auth_log ENABLE ROW LEVEL SECURITY",
                    "ALTER TABLE roles ENABLE ROW LEVEL SECURITY",
                    "ALTER TABLE user_role_scopes ENABLE ROW LEVEL SECURITY",
                    "ALTER TABLE user_data_grants ENABLE ROW LEVEL SECURITY",
                    "ALTER TABLE enrollment_tokens ENABLE ROW LEVEL SECURITY",
                    "ALTER TABLE device_enrollment_csrs ENABLE ROW LEVEL SECURITY",
                    "CREATE POLICY pf01_scope_candidate ON users FOR ALL TO "+role+" USING (id='"+actor+"'::uuid)",
                    "CREATE POLICY pf01_scope_candidate ON device_groups FOR ALL TO "+role+" USING (id='"+group+"'::uuid)",
                    "CREATE POLICY pf01_scope_candidate ON roles FOR ALL TO "+role+" USING (code='owner_security_admin')",
                    "CREATE POLICY pf01_scope_candidate ON user_role_scopes FOR ALL TO "+role+" USING (user_id='"+actor+"'::uuid OR device_group_id='"+group+"'::uuid)",
                    "CREATE POLICY pf01_scope_candidate ON user_data_grants FOR ALL TO "+role+" USING (user_id='"+actor+"'::uuid OR device_group_id='"+group+"'::uuid)",
                    "CREATE POLICY pf01_scope_candidate ON devices FOR SELECT TO "+role+" USING "+deviceScope,
                    "CREATE POLICY pf01_insert_candidate ON devices FOR INSERT TO "+role+" WITH CHECK "+writableDevice,
                    "CREATE POLICY pf01_update_candidate ON devices FOR UPDATE TO "+role+" USING "+writableDevice+" WITH CHECK "+writableDevice,
                    "CREATE POLICY pf01_scope_candidate ON enrollment_tokens FOR SELECT TO "+role+" USING "+tokenScope,
                    "CREATE POLICY pf01_insert_candidate ON enrollment_tokens FOR INSERT TO "+role+" WITH CHECK "+writableToken,
                    "CREATE POLICY pf01_update_candidate ON enrollment_tokens FOR UPDATE TO "+role+" USING "+writableToken+" WITH CHECK "+writableToken,
                    "CREATE POLICY pf01_scope_candidate ON device_enrollment_csrs FOR SELECT TO "+role+" USING "+childScope,
                    "CREATE POLICY pf01_insert_candidate ON device_enrollment_csrs FOR INSERT TO "+role+" WITH CHECK "+writableChild,
                    "CREATE POLICY pf01_update_candidate ON device_enrollment_csrs FOR UPDATE TO "+role+" USING "+writableChild+" WITH CHECK ("+writableChild+" AND reviewed_by='"+actor+"'::uuid AND reviewed_at IS NOT NULL)",
                    "CREATE POLICY pf01_scope_candidate ON device_credentials FOR SELECT TO "+role+" USING "+childScope,
                    "CREATE POLICY pf01_insert_candidate ON device_credentials FOR INSERT TO "+role+" WITH CHECK "+writableChild,
                    "CREATE POLICY pf01_update_candidate ON device_credentials FOR UPDATE TO "+role+" USING "+writableChild+" WITH CHECK "+writableChild,
                    "CREATE POLICY pf01_scope_candidate ON admin_auth_log FOR INSERT TO "+role+" WITH CHECK ((principal_id='"+actor+"'::uuid AND outcome='allowed') OR (principal_id IS NULL AND outcome IN ('denied','rate_limited')))")) {
                manager.createNativeQuery(sql).executeUpdate();
            }
            for(String table:lockTables) {
                manager.createNativeQuery("CREATE POLICY pf01_lock_only ON "+table+
                        " AS RESTRICTIVE FOR UPDATE TO "+role+" USING (true) WITH CHECK (false)").executeUpdate();
            }
        });
        try {
            try(var conn=java.sql.DriverManager.getConnection(postgres.getJdbcUrl(),role,dbPassword);
                var st=conn.createStatement()) {
                try(var rows=st.executeQuery("SELECT current_user=session_user AND current_user='"+role+"'")) {
                    assertTrue(rows.next());assertTrue(rows.getBoolean(1));
                }
                for(String query:List.of("SELECT id FROM users WHERE id='"+actor+"'",
                        "SELECT id FROM device_groups WHERE id='"+group+"'",
                        "SELECT id FROM devices WHERE id='"+newDevice+"'",
                        "SELECT id FROM device_credentials WHERE device_id='"+newDevice+"'",
                        "SELECT device_id FROM device_enrollment_csrs WHERE device_id='"+newDevice+"'",
                        "SELECT id FROM enrollment_tokens WHERE created_by='"+actor+"' AND group_id='"+group+"'")) {
                    try(var rows=st.executeQuery(query)) {assertTrue(rows.next(),query);}
                }
                for(String query:List.of("SELECT password_hash FROM users WHERE id='"+adminId+"'",
                        "SELECT id FROM device_groups WHERE id='"+groupId+"'",
                        "SELECT id FROM devices WHERE id='"+deviceId+"'",
                        "SELECT id FROM device_credentials WHERE device_id='"+deviceId+"'",
                        "SELECT device_id FROM device_enrollment_csrs WHERE device_id='"+deviceId+"'",
                        "SELECT id FROM enrollment_tokens WHERE created_by='"+adminId+"' AND group_id='"+groupId+"'")) {
                    try(var rows=st.executeQuery(query)) {assertTrue(!rows.next(),query);}
                }
                // Exact row-lock forms used by the real transaction. The
                // restrictive policy denies storing rows, not acquiring locks.
                for(String query:List.of(
                        "SELECT id FROM users WHERE id='"+actor+"' FOR UPDATE",
                        "SELECT id FROM device_groups WHERE id='"+group+"' FOR UPDATE",
                        "SELECT s.user_id FROM user_role_scopes s JOIN roles r ON r.id=s.role_id WHERE s.user_id='"+actor+"' AND s.device_group_id='"+group+"' AND r.code='owner_security_admin' FOR SHARE OF s,r",
                        "SELECT user_id FROM user_data_grants ORDER BY user_id,device_group_id,classification FOR UPDATE")) {
                    try(var rows=st.executeQuery(query)) {assertTrue(rows.next(),query);}
                }
                for(String table:List.of("user_role_scopes","user_data_grants")) {
                    // Both directions of contamination visible, unrelated
                    // original scope invisible, including revoked data grants.
                    try(var rows=st.executeQuery("SELECT count(*) FROM "+table+
                            " WHERE (user_id='"+adminId+"' AND device_group_id='"+group+
                            "') OR (user_id='"+actor+"' AND device_group_id='"+groupId+"')")) {
                        assertTrue(rows.next());assertEquals(2,rows.getInt(1),table);
                    }
                    try(var rows=st.executeQuery("SELECT user_id FROM "+table+
                            " WHERE user_id='"+adminId+"' AND device_group_id='"+groupId+"'")) {
                        assertTrue(!rows.next(),table);
                    }
                }
                try(var rows=st.executeQuery("SELECT code FROM roles WHERE code<>'owner_security_admin'")) {
                    assertTrue(!rows.next());
                }
                try(var rows=st.executeQuery("SELECT count(*) FROM enrollment_tokens")) {
                    assertTrue(rows.next());assertEquals(3,rows.getInt(1),"both contamination directions and same-scope legacy token visible");
                }
                assertEquals(0,st.executeUpdate("UPDATE enrollment_tokens SET consumed_at=clock_timestamp()"));
                assertEquals(0,st.executeUpdate("UPDATE device_enrollment_csrs SET reviewed_by='"+actor+"',reviewed_at=clock_timestamp()"));
                assertEquals(0,st.executeUpdate("UPDATE devices SET enrollment_state='revoked' WHERE id='"+newDevice+"'"));
                assertEquals(0,st.executeUpdate("UPDATE device_credentials SET status='revoked',revoked_at=clock_timestamp() WHERE device_id='"+newDevice+"'"));
                assertEquals(0,st.executeUpdate("UPDATE devices SET enrollment_state='revoked' WHERE id='"+deviceId+"'"));
                assertEquals(0,st.executeUpdate("UPDATE device_credentials SET status='revoked',revoked_at=clock_timestamp() WHERE device_id='"+deviceId+"'"));
                for(String denied:List.of(
                        "INSERT INTO devices(group_id,enrollment_state) VALUES('"+groupId+"','pending_certificate')",
                        "INSERT INTO devices(group_id,enrollment_state) VALUES('"+group+"','pending_certificate')",
                        "INSERT INTO enrollment_tokens(token_sha256,group_id,policy_notice_version,expires_at,created_by) VALUES(decode(repeat('a1',32),'hex'),'"+group+"',1,clock_timestamp()+interval '1 hour','"+actor+"')",
                        "INSERT INTO enrollment_tokens(token_sha256,group_id,policy_notice_version,expires_at,created_by,development_approval_id) VALUES(decode(repeat('a2',32),'hex'),'"+groupId+"',1,clock_timestamp()+interval '1 hour','"+actor+"',uuidv7())",
                        "INSERT INTO enrollment_tokens(token_sha256,group_id,policy_notice_version,expires_at,created_by,development_approval_id) VALUES(decode(repeat('a3',32),'hex'),'"+group+"',1,clock_timestamp()+interval '1 hour','"+adminId+"',uuidv7())",
                        "INSERT INTO device_enrollment_csrs(device_id,csr_pem_public,csr_sha256_digest,csr_spki_digest,pending_expires_at) VALUES('"+newDevice+"','synthetic-csr',repeat('a',64),repeat('b',64),clock_timestamp()+interval '1 hour')",
                        "UPDATE devices SET hostname='not-allowed'",
                        "UPDATE enrollment_tokens SET token_sha256=decode(repeat('a4',32),'hex')",
                        "UPDATE device_enrollment_csrs SET csr_pem_public='not-allowed'",
                        "UPDATE device_credentials SET expires_at=clock_timestamp()+interval '2 hours'",
                        "UPDATE users SET password_hash='not-allowed' WHERE id='"+actor+"'",
                        "UPDATE roles SET code=code WHERE code='owner_security_admin'",
                        "UPDATE users SET created_at=clock_timestamp() WHERE id='"+actor+"'",
                        "UPDATE device_groups SET created_at=clock_timestamp() WHERE id='"+group+"'",
                        "UPDATE user_role_scopes SET granted_at=clock_timestamp() WHERE user_id='"+actor+"'",
                        "UPDATE user_data_grants SET granted_at=clock_timestamp() WHERE device_group_id='"+group+"'",
                        "INSERT INTO admin_auth_log(principal_id,action,outcome) VALUES('"+adminId+"','login','allowed')",
                        "UPDATE admin_auth_log SET outcome='denied'")) {
                    var failure=assertThrows(java.sql.SQLException.class,()->st.execute(denied));
                    assertEquals("42501",failure.getSQLState(),denied);
                }
                // Verify permitted column/row INSERT forms without committing
                // any receipt-less identity. Deferred V31/V32 FKs must still
                // reject commit if the corresponding receipt is absent.
                conn.setAutoCommit(false);
                try {
                    st.executeUpdate("INSERT INTO enrollment_tokens(token_sha256,group_id,policy_notice_version,expires_at,created_by,development_approval_id) VALUES(decode(repeat('a5',32),'hex'),'"+group+"',1,clock_timestamp()+interval '5 minutes','"+actor+"',uuidv7())");
                    UUID pending;
                    try(var rows=st.executeQuery("INSERT INTO devices(group_id,enrollment_state,development_pair_approval_id) VALUES('"+group+"','pending_certificate',uuidv7()) RETURNING id")) {
                        assertTrue(rows.next());pending=rows.getObject(1,UUID.class);
                    }
                    st.executeUpdate("INSERT INTO device_enrollment_csrs(device_id,csr_pem_public,csr_sha256_digest,csr_spki_digest,pending_expires_at) VALUES('"+pending+"','synthetic-csr',repeat('c',64),repeat('d',64),clock_timestamp()+interval '1 hour')");
                    for(String query:List.of("SELECT id FROM enrollment_tokens WHERE development_approval_id IS NOT NULL FOR UPDATE",
                            "SELECT id FROM devices WHERE id='"+pending+"' FOR UPDATE",
                            "SELECT device_id FROM device_enrollment_csrs WHERE device_id='"+pending+"' FOR UPDATE")) {
                        try(var rows=st.executeQuery(query)) {assertTrue(rows.next(),query);}
                    }
                    assertEquals("23503",assertThrows(java.sql.SQLException.class,conn::commit).getSQLState());
                } finally {
                    conn.rollback();conn.setAutoCommit(true);
                }
                st.execute("SET row_security=off");
                assertEquals("42501",assertThrows(java.sql.SQLException.class,
                        ()->st.executeQuery("SELECT password_hash FROM users")).getSQLState());
            }
            // Actual provider on the restricted login; not HTTP/CSRF evidence.
            try(var ctx=new org.springframework.boot.builder.SpringApplicationBuilder(
                    com.lanveriq.server.LanveriqServerApplication.class)
                    .web(org.springframework.boot.WebApplicationType.NONE).run(
                        "--spring.main.web-application-type=none","--spring.flyway.enabled=false",
                        "--spring.sql.init.mode=never","--spring.jpa.hibernate.ddl-auto=validate",
                        "--spring.datasource.url="+postgres.getJdbcUrl(),"--spring.datasource.username="+role,
                        "--spring.datasource.password="+dbPassword,"--lanveriq.bootstrap.enabled=false",
                        "--lanveriq.console.auth.enabled=false","--lanveriq.client-cert-registration.enabled=false",
                        "--spring.main.banner-mode=off")) {
                var provider=ctx.getBean(AuthenticationProvider.class);
                var auth=provider.authenticate(UsernamePasswordAuthenticationToken.unauthenticated(login,password));
                assertEquals(actor,((AdminPrincipal)auth.getPrincipal()).userId());
                assertThrows(BadCredentialsException.class,()->provider.authenticate(
                        UsernamePasswordAuthenticationToken.unauthenticated(oldLogin,password)));
                var audit=ctx.getBean(AdminAuthenticationAudit.class);
                audit.loginAllowed(actor);audit.logoutAllowed(actor);audit.loginDenied();
                var rt=new TransactionTemplate(ctx.getBean(PlatformTransactionManager.class));
                var sel=ctx.getBean(EnrollmentSelectionService.class);
                rt.executeWithoutResult(ignored->sel.requireRestrictedDevelopmentRuntime(role));
                rt.executeWithoutResult(ignored->sel.requireDevelopmentLockOnlyScope());
                // Even with the permissive candidate still installed, losing
                // one restrictive lock-only policy is not an acceptable role.
                transaction().executeWithoutResult(ignored->manager.createNativeQuery(
                        "DROP POLICY pf01_lock_only ON roles").executeUpdate());
                try {
                    assertThrows(AccessDeniedException.class,()->rt.executeWithoutResult(
                            ignored->sel.requireDevelopmentLockOnlyScope()));
                } finally {
                    transaction().executeWithoutResult(ignored->manager.createNativeQuery(
                            "CREATE POLICY pf01_lock_only ON roles AS RESTRICTIVE FOR UPDATE TO "+role+
                                    " USING (true) WITH CHECK (false)").executeUpdate());
                }
                rt.executeWithoutResult(ignored->sel.requireDevelopmentLockOnlyScope());
                rt.executeWithoutResult(ignored->sel.requireDevelopmentBusinessMutationPrivileges());
                // Catalog gate rejects a new effective privilege even when a
                // row policy or a trigger would otherwise stop a mutation.
                for(String[] grant:new String[][]{
                        {"UPDATE(hostname)","devices"},{"INSERT(reviewed_by)","device_enrollment_csrs"},
                        {"UPDATE(expires_at)","device_credentials"},{"DELETE","enrollment_tokens"},
                        {"TRUNCATE","devices"},{"INSERT","enrollment_tokens"}}) {
                    transaction().executeWithoutResult(ignored->manager.createNativeQuery(
                            "GRANT "+grant[0]+" ON "+grant[1]+" TO "+role).executeUpdate());
                    try {
                        assertThrows(AccessDeniedException.class,()->rt.executeWithoutResult(
                                ignored->sel.requireDevelopmentBusinessMutationPrivileges()));
                    } finally {
                        transaction().executeWithoutResult(ignored->manager.createNativeQuery(
                                "REVOKE "+grant[0]+" ON "+grant[1]+" FROM "+role).executeUpdate());
                    }
                }
                rt.executeWithoutResult(ignored->sel.requireDevelopmentBusinessMutationPrivileges());
                // Ten policies are deliberately insufficient for PF-01.
                assertThrows(AccessDeniedException.class,()->rt.executeWithoutResult(
                        ignored->sel.requireActiveDevelopmentRowSecurity()));
            }
            transaction().executeWithoutResult(ignored->{
                assertEquals("pending_certificate",manager.createNativeQuery("SELECT enrollment_state FROM devices WHERE id=:id")
                        .setParameter("id",deviceId).getSingleResult());
                assertEquals("pending",manager.createNativeQuery("SELECT status FROM device_credentials WHERE device_id=:id")
                        .setParameter("id",deviceId).getSingleResult());
                assertEquals(4L,((Number)manager.createNativeQuery(
                        "SELECT count(*) FROM enrollment_tokens WHERE (created_by=:actor OR created_by=:oldActor) AND (group_id=:group OR group_id=:oldGroup) AND development_approval_id IS NULL AND consumed_at IS NULL")
                        .setParameter("actor",actor).setParameter("oldActor",adminId)
                        .setParameter("group",group).setParameter("oldGroup",groupId).getSingleResult()).longValue());
                assertEquals(0L,((Number)manager.createNativeQuery(
                        "SELECT count(*) FROM enrollment_tokens WHERE created_by=:actor AND development_approval_id IS NOT NULL")
                        .setParameter("actor",actor).getSingleResult()).longValue());
                assertEquals(0L,((Number)manager.createNativeQuery(
                        "SELECT count(*) FROM devices WHERE group_id=:group AND development_pair_approval_id IS NOT NULL")
                        .setParameter("group",group).getSingleResult()).longValue());
                assertEquals(2L,((Number)manager.createNativeQuery(
                        "SELECT count(*) FROM device_enrollment_csrs WHERE device_id IN (:oldDevice,:newDevice) AND reviewed_at IS NULL AND reviewed_by IS NULL")
                        .setParameter("oldDevice",deviceId).setParameter("newDevice",newDevice).getSingleResult()).longValue());
                assertEquals(hash,manager.createNativeQuery("SELECT password_hash FROM users WHERE id=:id")
                        .setParameter("id",adminId).getSingleResult());
                assertEquals(2L,((Number)manager.createNativeQuery("SELECT count(*) FROM admin_auth_log WHERE principal_id=:id AND outcome='allowed'")
                        .setParameter("id",actor).getSingleResult()).longValue());
                assertEquals(0L,((Number)manager.createNativeQuery("SELECT count(*) FROM admin_auth_log WHERE principal_id=:id")
                        .setParameter("id",adminId).getSingleResult()).longValue());
            });
        } finally {
            transaction().executeWithoutResult(ignored->{
                for(String table:lockTables) {
                    manager.createNativeQuery("DROP POLICY IF EXISTS pf01_lock_only ON "+table).executeUpdate();
                }
                for(String table:List.of("enrollment_tokens","devices","device_enrollment_csrs","device_credentials")) {
                    manager.createNativeQuery("DROP POLICY pf01_insert_candidate ON "+table).executeUpdate();
                    manager.createNativeQuery("DROP POLICY pf01_update_candidate ON "+table).executeUpdate();
                }
                for(String table:policyTables) {
                    manager.createNativeQuery("DROP POLICY pf01_scope_candidate ON "+table).executeUpdate();
                    manager.createNativeQuery("ALTER TABLE "+table+" DISABLE ROW LEVEL SECURITY").executeUpdate();
                }
                for(String table:List.of("user_role_scopes","user_data_grants")) {
                    manager.createNativeQuery("DELETE FROM "+table+
                            " WHERE (user_id=:oldActor AND device_group_id=:newGroup) OR (user_id=:newActor AND device_group_id=:oldGroup)")
                            .setParameter("oldActor",adminId).setParameter("newGroup",group)
                            .setParameter("newActor",actor).setParameter("oldGroup",groupId).executeUpdate();
                }
                manager.createNativeQuery("DELETE FROM enrollment_tokens WHERE development_approval_id IS NULL AND (created_by=:oldActor OR created_by=:newActor) AND (group_id=:oldGroup OR group_id=:newGroup)")
                        .setParameter("oldActor",adminId).setParameter("newActor",actor)
                        .setParameter("oldGroup",groupId).setParameter("newGroup",group).executeUpdate();
                manager.createNativeQuery("DROP OWNED BY "+role).executeUpdate();
                manager.createNativeQuery("DROP ROLE "+role).executeUpdate();
            });
        }
    }

    @Test
    void independentHistoryReadPoliciesHideForeignLineageAndDenyDirectAppend() throws Exception {
        // Both scopes have genuine synthetic issue/pair/review/close receipts
        // generated through the existing repositories, not fabricated rows.
        // This is the observation-only candidate: it deliberately does NOT
        // permit receipt creation by the runtime or prove a trusted writer.
        var own=lifecycleFixture();
        var foreign=lifecycleFixture();
        for(var f:List.of(own,foreign)) {
            persistLifecycle(lifecycleApproval(f,DevelopmentEnrollmentApproval.Action.REVIEW,
                    f.pair().approvalId(),null,developmentApprovalId()),null);
            persistClose(closeApproval(f,null,"-"));
        }
        String role="pf01_history_synthetic", password="disposable-pf01-history-only";
        UUID actor=own.scope()[0], group=own.scope()[1];
        List<String> tables=List.of("development_enrollment_approval_claims",
                "development_enrollment_issue_receipts","development_enrollment_pair_receipts",
                "development_enrollment_lifecycle_receipts","development_enrollment_close_receipts","admin_access_log");
        String issue="public.development_enrollment_issue_receipts";
        String pair="public.development_enrollment_pair_receipts";
        String lifecycle="public.development_enrollment_lifecycle_receipts";
        String close="public.development_enrollment_close_receipts";
        String claims="development_enrollment_approval_claims";
        transaction().executeWithoutResult(ignored->{
            for(String sql:List.of(
                    "CREATE ROLE "+role+" LOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS PASSWORD '"+password+"'",
                    "GRANT CONNECT ON DATABASE lanveriq_certificate_synthetic TO "+role,
                    "GRANT USAGE ON SCHEMA public TO "+role,
                    "GRANT SELECT ON "+String.join(",",tables)+" TO "+role)) {
                manager.createNativeQuery(sql).executeUpdate();
            }
            for(String table:tables) {
                manager.createNativeQuery("ALTER TABLE "+table+" ENABLE ROW LEVEL SECURITY").executeUpdate();
            }
            for(String sql:List.of(
                    "CREATE POLICY pf01_history_read ON "+issue+" FOR SELECT TO "+role+
                        " USING (admin_id='"+actor+"'::uuid AND group_id='"+group+"'::uuid)",
                    "CREATE POLICY pf01_history_read ON "+pair+" FOR SELECT TO "+role+
                        " USING (EXISTS (SELECT 1 FROM "+issue+" i WHERE i.approval_id=issue_approval_id))",
                    "CREATE POLICY pf01_history_read ON "+lifecycle+" FOR SELECT TO "+role+
                        " USING (EXISTS (SELECT 1 FROM "+pair+" p WHERE p.approval_id=pair_approval_id AND p.device_id=development_enrollment_lifecycle_receipts.device_id))",
                    "CREATE POLICY pf01_history_read ON "+close+" FOR SELECT TO "+role+
                        " USING (EXISTS (SELECT 1 FROM "+issue+" i WHERE i.approval_id=issue_approval_id AND i.token_id=development_enrollment_close_receipts.token_id))",
                    "CREATE POLICY pf01_history_read ON "+claims+" FOR SELECT TO "+role+
                        " USING (EXISTS (SELECT 1 FROM "+issue+" i WHERE i.approval_id="+claims+".approval_id AND "+claims+".action='issue')"+
                        " OR EXISTS (SELECT 1 FROM "+pair+" p WHERE p.approval_id="+claims+".approval_id AND "+claims+".action='pair')"+
                        " OR EXISTS (SELECT 1 FROM "+lifecycle+" l WHERE l.approval_id="+claims+".approval_id AND l.action="+claims+".action)"+
                        " OR EXISTS (SELECT 1 FROM "+close+" c WHERE c.approval_id="+claims+".approval_id AND "+claims+".action='close'))",
                    "CREATE POLICY pf01_history_read ON admin_access_log FOR SELECT TO "+role+
                        " USING (principal_id='"+actor+"'::uuid AND device_group_id='"+group+"'::uuid AND outcome='allowed' AND ("+
                        " (action='development_enrollment_token.issue' AND EXISTS (SELECT 1 FROM "+issue+" i WHERE i.token_id=resource_id))"+
                        " OR (action='development_enrollment_token.pair' AND EXISTS (SELECT 1 FROM "+pair+" p WHERE p.device_id=resource_id))"+
                        " OR (EXISTS (SELECT 1 FROM "+lifecycle+" l WHERE l.device_id=resource_id AND admin_access_log.action='development_enrollment_device.'||l.action))"+
                        " OR (action='development_enrollment_scope.close' AND EXISTS (SELECT 1 FROM "+close+" c WHERE c.token_id=resource_id))))")) {
                manager.createNativeQuery(sql).executeUpdate();
            }
            // Even if shape-only INSERT ACLs are granted, no write policy
            // exists in this candidate. This does not authorize live writes.
            manager.createNativeQuery("GRANT INSERT(approval_id,action) ON "+claims+" TO "+role).executeUpdate();
            manager.createNativeQuery("GRANT INSERT(principal_id,resource_id,device_group_id,action,outcome,recorded_at) ON admin_access_log TO "+role).executeUpdate();
        });
        try {
            try(var conn=java.sql.DriverManager.getConnection(postgres.getJdbcUrl(),role,password);
                var st=conn.createStatement()) {
                try(var rows=st.executeQuery("SELECT current_user=session_user AND current_user='"+role+"'")) {
                    assertTrue(rows.next());assertTrue(rows.getBoolean(1));
                }
                for(String table:tables) {
                    int expected=table.equals(claims)||table.equals("admin_access_log")?4:1;
                    try(var rows=st.executeQuery("SELECT count(*) FROM "+table)) {
                        assertTrue(rows.next());assertEquals(expected,rows.getInt(1),table);
                    }
                }
                for(String query:List.of(
                        "SELECT approval_id FROM "+issue+" WHERE approval_id='"+foreign.pair().issueApprovalId()+"'",
                        "SELECT approval_id FROM "+pair+" WHERE approval_id='"+foreign.pair().approvalId()+"'",
                        "SELECT approval_id FROM "+lifecycle+" WHERE device_id='"+foreign.device()+"'",
                        "SELECT approval_id FROM "+close+" WHERE issue_approval_id='"+foreign.pair().issueApprovalId()+"'",
                        "SELECT approval_id FROM "+claims+" WHERE approval_id='"+foreign.pair().approvalId()+"'",
                        "SELECT id FROM admin_access_log WHERE principal_id='"+foreign.scope()[0]+"'")) {
                    try(var rows=st.executeQuery(query)){assertTrue(!rows.next(),query);}
                }
                for(String sql:List.of(
                        "INSERT INTO "+claims+"(approval_id,action) VALUES(uuidv7(),'issue')",
                        "INSERT INTO admin_access_log(principal_id,resource_id,device_group_id,action,outcome) VALUES('"+actor+"',uuidv7(),'"+group+"','development_enrollment_token.issue','allowed')",
                        "UPDATE "+claims+" SET action='close'",
                        "DELETE FROM "+pair,
                        "TRUNCATE "+close)) {
                    assertEquals("42501",assertThrows(java.sql.SQLException.class,()->st.execute(sql)).getSQLState(),sql);
                }
                st.execute("SET row_security=off");
                assertEquals("42501",assertThrows(java.sql.SQLException.class,()->st.executeQuery("SELECT * FROM "+claims)).getSQLState());
            }
            try(var ctx=new org.springframework.boot.builder.SpringApplicationBuilder(
                    com.lanveriq.server.LanveriqServerApplication.class)
                    .web(org.springframework.boot.WebApplicationType.NONE).run(
                        "--spring.main.web-application-type=none","--spring.flyway.enabled=false",
                        "--spring.sql.init.mode=never","--spring.jpa.hibernate.ddl-auto=validate",
                        "--spring.datasource.url="+postgres.getJdbcUrl(),"--spring.datasource.username="+role,
                        "--spring.datasource.password="+password,"--lanveriq.bootstrap.enabled=false",
                        "--lanveriq.console.auth.enabled=false","--lanveriq.client-cert-registration.enabled=false",
                        "--spring.main.banner-mode=off")) {
                var rt=new TransactionTemplate(ctx.getBean(PlatformTransactionManager.class));
                var sel=ctx.getBean(EnrollmentSelectionService.class);
                rt.executeWithoutResult(ignored->sel.requireDevelopmentHistoryMutationPrivileges());
                for(String[] grant:new String[][]{
                        {"INSERT(consumed_at)","development_enrollment_issue_receipts"},
                        {"INSERT","development_enrollment_pair_receipts"},
                        {"INSERT(consumed_at)","development_enrollment_lifecycle_receipts"},
                        {"INSERT(consumed_at)","development_enrollment_close_receipts"},
                        {"INSERT(id)","admin_access_log"},{"INSERT(recorded_at)","admin_auth_log"},
                        {"UPDATE(action)",claims},{"DELETE",claims},{"TRUNCATE","admin_access_log"}}) {
                    transaction().executeWithoutResult(ignored->manager.createNativeQuery(
                            "GRANT "+grant[0]+" ON "+grant[1]+" TO "+role).executeUpdate());
                    try {
                        assertThrows(AccessDeniedException.class,()->rt.executeWithoutResult(
                                ignored->sel.requireDevelopmentHistoryMutationPrivileges()));
                    } finally {
                        transaction().executeWithoutResult(ignored->manager.createNativeQuery(
                                "REVOKE "+grant[0]+" ON "+grant[1]+" FROM "+role).executeUpdate());
                    }
                }
                rt.executeWithoutResult(ignored->sel.requireDevelopmentHistoryMutationPrivileges());
                // Observation policy is not permission to run a registration.
                assertThrows(AccessDeniedException.class,()->rt.executeWithoutResult(
                        ignored->sel.requireActiveDevelopmentRowSecurity()));
            }
            for(var f:List.of(own,foreign)) {
                assertEquals(4L,((Number)manager.createNativeQuery(
                        "SELECT count(*) FROM admin_access_log WHERE principal_id=:actor AND device_group_id=:group")
                        .setParameter("actor",f.scope()[0]).setParameter("group",f.scope()[1]).getSingleResult()).longValue());
                assertEquals(1L,lifecycleCount(f.device()));
                assertEquals(1L,((Number)manager.createNativeQuery(
                        "SELECT count(*) FROM development_enrollment_close_receipts WHERE issue_approval_id=:issue")
                        .setParameter("issue",f.pair().issueApprovalId()).getSingleResult()).longValue());
            }
        } finally {
            transaction().executeWithoutResult(ignored->{
                for(String table:tables) {
                    manager.createNativeQuery("DROP POLICY pf01_history_read ON "+table).executeUpdate();
                    manager.createNativeQuery("ALTER TABLE "+table+" DISABLE ROW LEVEL SECURITY").executeUpdate();
                }
                manager.createNativeQuery("DROP OWNED BY "+role).executeUpdate();
                manager.createNativeQuery("DROP ROLE "+role).executeUpdate();
            });
        }
    }

    @Test
    void independentIssuerAuthorizationMustComeFromSeparateDatabasePrincipal() throws Exception {
        // Disposable PG18 prototype, not deployment DDL or a complete RLS role.
        String runtime="pf01_authority_runtime", approver="pf01_authority_approver",
                arbiter="pf01_authority_arbiter";
        String runtimePassword="synthetic-runtime-"+UUID.randomUUID();
        String approverPassword="synthetic-approver-"+UUID.randomUUID();
        String schema="pf01_authority_test";
        UUID[] scope=createEmptyDevelopmentScope();
        UUID actor=scope[0], group=scope[1], approval=developmentApprovalId();
        var a=persistableIssue(scope,approval);
        var revoked=persistableIssue(scope,developmentApprovalId());
        var expired=new DevelopmentEnrollmentApproval.IssueTokenApproval(a.baseline(),developmentApprovalId(),
                a.noticeVersion(),a.lifetimeSeconds(),a.baseline().notBefore(),Instant.now().getEpochSecond()-1);
        String verifier="f1".repeat(32);
        // Use an escaped SQL string literal rather than dollar delimiters.
        String body="""
                BEGIN
                    IF NOT EXISTS (
                        SELECT 1 FROM pf01_authority_test.approved_issue a
                        JOIN public.enrollment_tokens t ON t.id=NEW.token_id
                        WHERE a.approval_id=NEW.approval_id
                          AND a.actor=NEW.admin_id AND a.device_group=NEW.group_id
                          AND a.notice=NEW.notice_version AND a.server_uid=NEW.server_uid
                          AND a.session_version=NEW.session_version AND a.lifetime_seconds=NEW.lifetime_seconds
                          AND a.baseline_not_before=NEW.baseline_not_before AND a.baseline_expires=NEW.baseline_expires
                          AND a.action_not_before=NEW.action_not_before AND a.action_expires=NEW.action_expires
                          AND a.verifier=t.token_sha256
                          AND a.action_not_before<=clock_timestamp() AND a.action_expires>clock_timestamp()
                          AND a.baseline_expires>clock_timestamp()
                          AND NOT EXISTS (SELECT 1 FROM pf01_authority_test.revoked_issue v
                                          WHERE v.approval_id=a.approval_id)
                    ) THEN
                        RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='independent approval absent or mismatched';
                    END IF;
                    RETURN NEW;
                END;
                """;
        // The first committed terminal decision wins. The unique index
        // arbitrates across snapshots, not a caller-controlled session flag.
        // The definer has only INSERT on the terminal table, never business DML.
        String terminalBody="""
                BEGIN
                    IF TG_TABLE_SCHEMA='public' AND TG_TABLE_NAME='development_enrollment_issue_receipts' THEN
                        INSERT INTO pf01_authority_test.terminal_issue(approval_id,decision)
                            VALUES(NEW.approval_id,'consume');
                        IF NEW.action_expires<=clock_timestamp() OR NEW.baseline_expires<=clock_timestamp() THEN
                            RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='approval expired during arbitration';
                        END IF;
                    ELSIF TG_TABLE_SCHEMA='pf01_authority_test' AND TG_TABLE_NAME='revoked_issue' THEN
                        INSERT INTO pf01_authority_test.terminal_issue(approval_id,decision)
                            VALUES(NEW.approval_id,'revoke');
                    ELSE
                        RAISE EXCEPTION USING ERRCODE='42501',MESSAGE='unexpected approval decision source';
                    END IF;
                    RETURN NEW;
                END;
                """;
        transaction().executeWithoutResult(ignored->{
            for(String sql:List.of(
                    "CREATE ROLE "+runtime+" LOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS PASSWORD '"+runtimePassword+"'",
                    "CREATE ROLE "+approver+" LOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS PASSWORD '"+approverPassword+"'",
                    "CREATE ROLE "+arbiter+" NOLOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS",
                    "CREATE SCHEMA "+schema,
                    "REVOKE ALL ON SCHEMA "+schema+" FROM PUBLIC",
                    "CREATE TABLE "+schema+".approved_issue (approval_id uuid PRIMARY KEY, actor uuid NOT NULL, device_group uuid NOT NULL, notice bigint NOT NULL, server_uid bigint NOT NULL, session_version bigint NOT NULL, lifetime_seconds bigint NOT NULL, baseline_not_before timestamptz NOT NULL, baseline_expires timestamptz NOT NULL, action_not_before timestamptz NOT NULL, action_expires timestamptz NOT NULL, verifier bytea NOT NULL)",
                    "CREATE TABLE "+schema+".revoked_issue (approval_id uuid PRIMARY KEY REFERENCES "+schema+".approved_issue(approval_id))",
                    "CREATE TABLE "+schema+".terminal_issue (approval_id uuid PRIMARY KEY REFERENCES "+schema+".approved_issue(approval_id), decision text NOT NULL CHECK (decision IN ('consume','revoke')))",
                    "REVOKE ALL ON "+schema+".approved_issue,"+schema+".revoked_issue,"+schema+".terminal_issue FROM PUBLIC",
                    "GRANT USAGE,CREATE ON SCHEMA "+schema+" TO "+arbiter,
                    "GRANT INSERT ON "+schema+".terminal_issue TO "+arbiter,
                    "CREATE FUNCTION "+schema+".decide_issue() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS '"+terminalBody.replace("'","''")+"'",
                    "REVOKE ALL ON FUNCTION "+schema+".decide_issue() FROM PUBLIC",
                    "ALTER FUNCTION "+schema+".decide_issue() OWNER TO "+arbiter,
                    "REVOKE CREATE ON SCHEMA "+schema+" FROM "+arbiter,
                    "CREATE TRIGGER pf01_authority_test_terminal BEFORE INSERT ON public.development_enrollment_issue_receipts FOR EACH ROW EXECUTE FUNCTION "+schema+".decide_issue()",
                    "CREATE TRIGGER pf01_authority_test_revoke BEFORE INSERT ON "+schema+".revoked_issue FOR EACH ROW EXECUTE FUNCTION "+schema+".decide_issue()",
                    "GRANT USAGE ON SCHEMA "+schema+" TO "+runtime+","+approver,
                    "GRANT INSERT ON "+schema+".approved_issue,"+schema+".revoked_issue TO "+approver,
                    "GRANT SELECT ON "+schema+".approved_issue,"+schema+".revoked_issue TO "+runtime,
                    "CREATE FUNCTION "+schema+".check_issue() RETURNS trigger LANGUAGE plpgsql SET search_path=pg_catalog AS '"+body.replace("'","''")+"'",
                    "REVOKE ALL ON FUNCTION "+schema+".check_issue() FROM PUBLIC",
                    "CREATE TRIGGER pf01_authority_test_guard BEFORE INSERT ON public.development_enrollment_issue_receipts FOR EACH ROW EXECUTE FUNCTION "+schema+".check_issue()",
                    "GRANT USAGE ON SCHEMA public TO "+runtime,
                    "GRANT SELECT ON public.users,public.roles,public.device_groups,public.user_role_scopes,public.enrollment_tokens TO "+runtime,
                    "GRANT UPDATE(created_at) ON public.users,public.device_groups TO "+runtime,
                    "GRANT UPDATE(code) ON public.roles TO "+runtime,
                    "GRANT UPDATE(granted_at) ON public.user_role_scopes TO "+runtime,
                    "GRANT INSERT(token_sha256,group_id,policy_notice_version,expires_at,created_by,created_at,development_approval_id) ON public.enrollment_tokens TO "+runtime,
                    "GRANT INSERT ON public.development_enrollment_issue_receipts,public.development_enrollment_approval_claims,public.admin_access_log TO "+runtime,
                    "GRANT SELECT(id) ON public.admin_access_log TO "+runtime)) {
                manager.createNativeQuery(sql).executeUpdate();
            }
        });
        try(var db=java.sql.DriverManager.getConnection(postgres.getJdbcUrl(),runtime,runtimePassword);
            var issuer=java.sql.DriverManager.getConnection(postgres.getJdbcUrl(),approver,approverPassword)) {
            assertEquals("28P01",assertThrows(java.sql.SQLException.class,()->{
                try(var unexpected=java.sql.DriverManager.getConnection(postgres.getJdbcUrl(),approver,runtimePassword)) {}
            }).getSQLState());
            assertEquals("28P01",assertThrows(java.sql.SQLException.class,()->{
                try(var unexpected=java.sql.DriverManager.getConnection(postgres.getJdbcUrl(),runtime,approverPassword)) {}
            }).getSQLState());
            try(var st=db.createStatement()) {
                for(String denied:List.of(
                        "INSERT INTO "+schema+".approved_issue(approval_id) VALUES ('"+approval+"')",
                        "UPDATE "+schema+".approved_issue SET notice=2",
                        "DELETE FROM "+schema+".approved_issue",
                        "INSERT INTO "+schema+".revoked_issue VALUES ('"+approval+"')",
                        "DELETE FROM "+schema+".revoked_issue",
                        "INSERT INTO "+schema+".terminal_issue VALUES ('"+approval+"','consume')",
                        "UPDATE "+schema+".terminal_issue SET decision='revoke'",
                        "SET ROLE "+arbiter,
                        "SET ROLE "+approver,
                        "ALTER TABLE public.development_enrollment_issue_receipts DISABLE TRIGGER pf01_authority_test_guard")) {
                    assertEquals("42501",assertThrows(java.sql.SQLException.class,()->st.execute(denied)).getSQLState(),denied);
                }
            }
            db.setAutoCommit(false);
            assertEquals("42501",assertThrows(java.sql.SQLException.class,
                    ()->submitAuthorityIssue(db,a,a.baseline().uid(),verifier)).getSQLState());
            assertEquals(0L,developmentIssueCount(approval));
            assertEquals(0L,developmentGroupTokenCount(group));

            for(var candidate:List.of(a,revoked,expired)) publishAuthorityIssue(issuer,candidate,verifier);
            try(var st=issuer.createStatement()){
                st.executeUpdate("INSERT INTO "+schema+".revoked_issue VALUES ('"+revoked.approvalId()+"')");
                assertEquals("42501",assertThrows(java.sql.SQLException.class,
                        ()->st.executeUpdate("DELETE FROM "+schema+".revoked_issue")).getSQLState());
                assertEquals("42501",assertThrows(java.sql.SQLException.class,
                        ()->st.executeUpdate("INSERT INTO "+schema+".terminal_issue VALUES ('"+approval+"','consume')")).getSQLState());
                assertEquals("42501",assertThrows(java.sql.SQLException.class,
                        ()->st.execute("SET ROLE "+arbiter)).getSQLState());
            }
            // Committed revocation, tuple mismatch and expiry remain denied.
            assertEquals("42501",assertThrows(java.sql.SQLException.class,
                    ()->submitAuthorityIssue(db,a,a.baseline().uid()+1,verifier)).getSQLState());
            assertEquals("42501",assertThrows(java.sql.SQLException.class,
                    ()->submitAuthorityIssue(db,a,a.baseline().uid(),"f2".repeat(32))).getSQLState());
            for(var candidate:List.of(revoked,expired)) {
                assertEquals("42501",assertThrows(java.sql.SQLException.class,
                        ()->submitAuthorityIssue(db,candidate,candidate.baseline().uid(),verifier)).getSQLState());
                assertEquals(0L,developmentIssueCount(candidate.approvalId()));
            }
            assertEquals(0L,developmentIssueCount(approval));
            assertEquals(0L,developmentGroupTokenCount(group));

            // Reuse the existing real JDBC connections. Two overlapping
            // transactions with a bounded lock timeout demonstrate actual
            // unique-index contention in both directions, without sleeps or
            // a thread scheduling assumption. Retry is test-only.
            db.setTransactionIsolation(java.sql.Connection.TRANSACTION_READ_COMMITTED);
            issuer.setAutoCommit(false);
            try(var s=db.createStatement()){s.execute("SET lock_timeout='500ms'");}
            db.commit();
            try(var s=issuer.createStatement()){s.execute("SET lock_timeout='500ms'");}
            issuer.commit();

            var revokeFirst=persistableIssue(createEmptyDevelopmentScope(),developmentApprovalId());
            String revokeVerifier="f3".repeat(32);
            publishAuthorityIssue(issuer,revokeFirst,revokeVerifier);
            issuer.commit();
            stageAuthorityRevocation(issuer,revokeFirst.approvalId());
            assertEquals("55P03",assertThrows(java.sql.SQLException.class,
                    ()->submitAuthorityIssue(db,revokeFirst,revokeFirst.baseline().uid(),revokeVerifier)).getSQLState());
            issuer.commit();
            assertEquals("42501",assertThrows(java.sql.SQLException.class,
                    ()->submitAuthorityIssue(db,revokeFirst,revokeFirst.baseline().uid(),revokeVerifier)).getSQLState());
            assertEquals(0L,developmentGroupTokenCount(revokeFirst.baseline().group()));
            assertEquals(0L,developmentIssueCount(revokeFirst.approvalId()));

            var rollbackFirst=persistableIssue(createEmptyDevelopmentScope(),developmentApprovalId());
            String rollbackVerifier="f4".repeat(32);
            publishAuthorityIssue(issuer,rollbackFirst,rollbackVerifier);
            issuer.commit();
            stageAuthorityIssue(db,rollbackFirst,rollbackFirst.baseline().uid(),rollbackVerifier);
            try {
                assertEquals("55P03",assertThrows(java.sql.SQLException.class,
                        ()->stageAuthorityRevocation(issuer,rollbackFirst.approvalId())).getSQLState());
            } finally {issuer.rollback();db.rollback();}
            assertEquals(0L,developmentIssueCount(rollbackFirst.approvalId()));
            assertEquals(0L,authorityTerminalCount(rollbackFirst.approvalId(),"consume"));
            stageAuthorityRevocation(issuer,rollbackFirst.approvalId());
            issuer.commit();
            assertEquals("42501",assertThrows(java.sql.SQLException.class,
                    ()->submitAuthorityIssue(db,rollbackFirst,rollbackFirst.baseline().uid(),rollbackVerifier)).getSQLState());

            // Consume first: a racing revoke cannot win the same decision.
            // Once committed, reduction of authority must use a separate
            // close action rather than rewriting the issuance outcome.
            UUID token=stageAuthorityIssue(db,a,a.baseline().uid(),verifier);
            try {
                assertEquals("55P03",assertThrows(java.sql.SQLException.class,
                        ()->stageAuthorityRevocation(issuer,approval)).getSQLState());
            } finally {issuer.rollback();}
            db.commit();
            try {
                assertEquals("23505",assertThrows(java.sql.SQLException.class,
                        ()->stageAuthorityRevocation(issuer,approval)).getSQLState());
            } finally {issuer.rollback();}
            assertEquals(1L,authorityTerminalCount(approval,"consume"));
            assertEquals(0L,authorityTerminalCount(approval,"revoke"));
            assertEquals(1L,authorityTerminalCount(revokeFirst.approvalId(),"revoke"));
            assertEquals(1L,authorityTerminalCount(rollbackFirst.approvalId(),"revoke"));
            assertEquals(1L,authorityTerminalCount(revoked.approvalId(),"revoke"));
            assertEquals(0L,authorityTerminalCount(expired.approvalId(),"consume"));
            assertEquals(1L,developmentIssueCount(approval));
            assertEquals(1L,developmentGroupTokenCount(group));
            assertEquals(1L,((Number)manager.createNativeQuery("""
                    SELECT count(*) FROM admin_access_log WHERE resource_id=:id
                      AND action='development_enrollment_token.issue' AND principal_id=:actor
                    """).setParameter("id",token).setParameter("actor",actor).getSingleResult()).longValue());
            assertEquals("23505",assertThrows(java.sql.SQLException.class,
                    ()->submitAuthorityIssue(db,a,a.baseline().uid(),verifier)).getSQLState());
            assertEquals(1L,developmentIssueCount(approval));
        } finally {
            transaction().executeWithoutResult(ignored->{
                manager.createNativeQuery("DROP TRIGGER pf01_authority_test_guard ON public.development_enrollment_issue_receipts").executeUpdate();
                manager.createNativeQuery("DROP TRIGGER pf01_authority_test_terminal ON public.development_enrollment_issue_receipts").executeUpdate();
                manager.createNativeQuery("DROP SCHEMA "+schema+" CASCADE").executeUpdate();
                for(String role:List.of(runtime,approver,arbiter)){
                    manager.createNativeQuery("DROP OWNED BY "+role).executeUpdate();
                    manager.createNativeQuery("DROP ROLE "+role).executeUpdate();
                }
            });
        }
    }

    private void publishAuthorityIssue(java.sql.Connection issuer,
            DevelopmentEnrollmentApproval.IssueTokenApproval a,String verifier) throws java.sql.SQLException {
        try(var st=issuer.prepareStatement("""
                INSERT INTO pf01_authority_test.approved_issue
                    (approval_id,actor,device_group,notice,server_uid,session_version,lifetime_seconds,
                     baseline_not_before,baseline_expires,action_not_before,action_expires,verifier)
                VALUES(?,?,?,?,?,?,?,to_timestamp(?),to_timestamp(?),to_timestamp(?),to_timestamp(?),decode(?,'hex'))
                """)) {
            st.setObject(1,a.approvalId());st.setObject(2,a.baseline().admin());st.setObject(3,a.baseline().group());
            st.setLong(4,a.noticeVersion());st.setLong(5,a.baseline().uid());st.setLong(6,a.baseline().sessionVersion());
            st.setLong(7,a.lifetimeSeconds());st.setLong(8,a.baseline().notBefore());st.setLong(9,a.baseline().expires());
            st.setLong(10,a.notBefore());st.setLong(11,a.expires());st.setString(12,verifier);
            assertEquals(1,st.executeUpdate());
        }
    }

    private UUID submitAuthorityIssue(java.sql.Connection db,DevelopmentEnrollmentApproval.IssueTokenApproval a,
            long uid,String verifier) throws java.sql.SQLException {
        try {
            UUID token=stageAuthorityIssue(db,a,uid,verifier);
            db.commit();
            return token;
        } finally {db.rollback();}
    }

    private void stageAuthorityRevocation(java.sql.Connection issuer,UUID approval) throws java.sql.SQLException {
        try(var st=issuer.prepareStatement("INSERT INTO pf01_authority_test.revoked_issue(approval_id) VALUES(?)")){
            st.setObject(1,approval);
            assertEquals(1,st.executeUpdate());
        }
    }

    private long authorityTerminalCount(UUID approval,String decision) {
        return ((Number)manager.createNativeQuery("""
                SELECT count(*) FROM pf01_authority_test.terminal_issue
                WHERE approval_id=:approval AND decision=:decision
                """).setParameter("approval",approval).setParameter("decision",decision).getSingleResult()).longValue();
    }

    private UUID stageAuthorityIssue(java.sql.Connection db,DevelopmentEnrollmentApproval.IssueTokenApproval a,
            long uid,String verifier) throws java.sql.SQLException {
            UUID token;
            try(var st=db.prepareStatement("""
                    INSERT INTO public.enrollment_tokens
                        (token_sha256,group_id,policy_notice_version,expires_at,created_by,created_at,development_approval_id)
                    SELECT decode(?,'hex'),?,?,t+interval '300 seconds',?,t,?
                    FROM (SELECT clock_timestamp() t) x RETURNING id
                    """)) {
                st.setString(1,verifier);st.setObject(2,a.baseline().group());st.setLong(3,a.noticeVersion());
                st.setObject(4,a.baseline().admin());st.setObject(5,a.approvalId());
                try(var rows=st.executeQuery()){assertTrue(rows.next());token=rows.getObject(1,UUID.class);}
            }
            try(var st=db.prepareStatement("""
                    INSERT INTO public.development_enrollment_issue_receipts
                        (approval_id,token_id,server_uid,admin_id,group_id,session_version,notice_version,lifetime_seconds,
                         baseline_not_before,baseline_expires,action_not_before,action_expires)
                    VALUES(?,?,?,?,?,?,?,?,to_timestamp(?),to_timestamp(?),to_timestamp(?),to_timestamp(?))
                    """)) {
                st.setObject(1,a.approvalId());st.setObject(2,token);st.setLong(3,uid);
                st.setObject(4,a.baseline().admin());st.setObject(5,a.baseline().group());st.setLong(6,a.baseline().sessionVersion());
                st.setLong(7,a.noticeVersion());st.setLong(8,a.lifetimeSeconds());st.setLong(9,a.baseline().notBefore());
                st.setLong(10,a.baseline().expires());st.setLong(11,a.notBefore());st.setLong(12,a.expires());
                assertEquals(1,st.executeUpdate());
            }
            return token;
    }

    private void rejectDevelopmentScopeMutation(UUID actor, UUID group, Runnable mutation) {
        // Each synthetic negative is rolled back. The check observes the same
        // transaction snapshot and must not leave any fixture mutation behind.
        transaction().executeWithoutResult(status -> {
            status.setRollbackOnly();
            mutation.run();
            assertThrows(AccessDeniedException.class,
                    () -> selection.requireEmptyDevelopmentScope(actor, group));
        });
        selection.requireEmptyDevelopmentScope(actor, group);
    }

    @Test
    void enrollmentSelectionIncludesEmptyOwnedGroupAndExcludesOtherGroupsAndExpiredRequests() {
        UUID empty = transaction().execute(ignored -> {
            UUID id = (UUID) manager.createNativeQuery("""
                    INSERT INTO device_groups(name) VALUES(:name) RETURNING id
                    """).setParameter("name", "empty-" + UUID.randomUUID()).getSingleResult();
            manager.createNativeQuery("""
                    INSERT INTO user_role_scopes(user_id,role_id,device_group_id)
                    SELECT :actor,id,:group FROM roles WHERE code='owner_security_admin'
                    """).setParameter("actor", adminId).setParameter("group", id).executeUpdate();
            manager.createNativeQuery("INSERT INTO device_groups(name) VALUES(:name)")
                    .setParameter("name", "outside-" + UUID.randomUUID()).executeUpdate();
            return id;
        });
        AdminPrincipal principal = Mockito.mock(AdminPrincipal.class);
        Mockito.when(principal.isEnabled()).thenReturn(true);
        Mockito.when(principal.userId()).thenReturn(adminId);
        SecurityContextHolder.getContext().setAuthentication(
                UsernamePasswordAuthenticationToken.authenticated(principal, null, List.of()));
        try {
            var result = selection.current();
            assertEquals(java.util.Set.of(groupId, empty),
                    result.groups().stream().map(EnrollmentSelectionService.Group::id)
                            .collect(java.util.stream.Collectors.toSet()));
            assertEquals(List.of(deviceId), result.pending().stream()
                    .map(EnrollmentSelectionService.Pending::deviceId).toList());
            transaction().executeWithoutResult(ignored -> manager.createNativeQuery("""
                    UPDATE device_enrollment_csrs
                    SET requested_at=clock_timestamp()-interval '2 hours',
                        pending_expires_at=clock_timestamp()-interval '1 second'
                    WHERE device_id=:device
                    """).setParameter("device", deviceId).executeUpdate());
            assertTrue(selection.current().pending().isEmpty());
            transaction().executeWithoutResult(ignored -> manager.createNativeQuery("""
                    DELETE FROM user_role_scopes WHERE user_id=:actor
                    """).setParameter("actor", adminId).executeUpdate());
            assertTrue(selection.current().groups().isEmpty());
        } finally {
            SecurityContextHolder.clearContext();
        }
    }

    @Test
    void selectionPagesBeforeLimitingPendingAndRechecksLiveScope() {
        // Synthetic DB metadata only; no CSR signature, network or actual identity.
        var owned = transaction().execute(ignored -> {
            manager.createNativeQuery("""
                    WITH added AS (
                        INSERT INTO device_groups(name)
                        SELECT :prefix || i FROM generate_series(1,101) i RETURNING id
                    )
                    INSERT INTO user_role_scopes(user_id,role_id,device_group_id)
                    SELECT :actor,r.id,added.id FROM added CROSS JOIN roles r
                    WHERE r.code='owner_security_admin'
                    """).setParameter("prefix", "page-" + UUID.randomUUID() + "-")
                    .setParameter("actor", adminId).executeUpdate();
            @SuppressWarnings("unchecked")
            List<UUID> ids = manager.createNativeQuery("""
                    SELECT device_group_id FROM user_role_scopes
                    WHERE user_id=:actor ORDER BY device_group_id
                    """).setParameter("actor", adminId).getResultList();
            for (UUID group : List.of(ids.getFirst(), ids.getLast())) {
                manager.createNativeQuery("""
                        WITH added AS (
                            INSERT INTO devices(group_id,enrollment_state)
                            SELECT :group,'pending_certificate' FROM generate_series(1,101)
                            RETURNING id
                        )
                        INSERT INTO device_enrollment_csrs(device_id,csr_pem_public,
                            csr_sha256_digest,csr_spki_digest,pending_expires_at)
                        SELECT id,'synthetic-csr-public-only',repeat(md5(id::text),2),
                            repeat(md5('spki-' || id::text),2),clock_timestamp()+INTERVAL '1 hour'
                        FROM added
                        """).setParameter("group", group).executeUpdate();
            }
            return ids;
        });
        AdminPrincipal principal = Mockito.mock(AdminPrincipal.class);
        Mockito.when(principal.isEnabled()).thenReturn(true);
        Mockito.when(principal.userId()).thenReturn(adminId);
        SecurityContextHolder.getContext().setAuthentication(
                UsernamePasswordAuthenticationToken.authenticated(principal, null, List.of()));
        try {
            assertEquals(102, owned.size());
            var first = selection.current();
            assertEquals(owned.subList(0, 100), first.groups().stream()
                    .map(EnrollmentSelectionService.Group::id).toList());
            assertEquals(100, first.pending().size());
            assertTrue(first.groupsTruncated() && first.pendingTruncated());
            assertTrue(first.pending().stream().allMatch(p -> owned.subList(0,100).contains(p.groupId())));
            var nextPending = selection.page(null, first.pending().getLast().deviceId());
            assertEquals(first.groups(), nextPending.groups());
            assertTrue(!nextPending.pendingTruncated() && !nextPending.pending().isEmpty());
            var seen = new java.util.HashSet<>(first.pending().stream()
                    .map(EnrollmentSelectionService.Pending::deviceId).toList());
            assertTrue(nextPending.pending().stream().allMatch(p -> seen.add(p.deviceId())));
            var nextGroups = selection.page(first.groups().getLast().id(), null);
            assertEquals(owned.subList(100,102), nextGroups.groups().stream()
                    .map(EnrollmentSelectionService.Group::id).toList());
            assertTrue(!nextGroups.groupsTruncated() && nextGroups.pendingTruncated());
            assertEquals(100, nextGroups.pending().size());
            assertTrue(nextGroups.pending().stream().allMatch(p -> owned.subList(100,102).contains(p.groupId())));
            transaction().executeWithoutResult(ignored -> manager.createNativeQuery("""
                    DELETE FROM user_role_scopes WHERE user_id=:actor AND device_group_id=:group
                    """).setParameter("actor", adminId).setParameter("group", owned.getLast()).executeUpdate());
            var revoked = selection.page(first.groups().getLast().id(), null);
            assertTrue(revoked.groups().stream().noneMatch(g -> g.id().equals(owned.getLast())));
            assertTrue(revoked.pending().stream().noneMatch(p -> p.groupId().equals(owned.getLast())));
        } finally {
            SecurityContextHolder.clearContext();
        }
    }

    private ClientCertificateProfileValidator.VerifiedLeaf fakeValidatedLeaf() {
        return new ClientCertificateProfileValidator.VerifiedLeaf(
                UUID.randomUUID().toString().replace("-", "").repeat(2),
                "a".repeat(64), UUID.randomUUID().toString(), csrSpkiSha256,
                Instant.now().minusSeconds(3600),
                Instant.now().plusSeconds(48 * 3600));
    }

    private long count(String table) {
        String sql = switch (table) {
            case "credentials" -> "SELECT COUNT(*) FROM device_credentials WHERE device_id=:id";
            case "audit" -> "SELECT COUNT(*) FROM admin_access_log WHERE resource_id=:id";
            default -> throw new IllegalArgumentException("Unknown synthetic count");
        };
        return ((Number) manager.createNativeQuery(sql)
                .setParameter("id", deviceId).getSingleResult()).longValue();
    }

    private static KeyPair syntheticP256Keys() throws Exception {
        var generator = KeyPairGenerator.getInstance("EC");
        generator.initialize(new ECGenParameterSpec("secp256r1"));
        return generator.generateKeyPair();
    }

    private static String syntheticP256Csr() throws Exception {
        return syntheticP256Csr(syntheticP256Keys());
    }

    private static String syntheticP256Csr(KeyPair keys) throws Exception {
        var request = new JcaPKCS10CertificationRequestBuilder(
                new X500Name("CN=untrusted-synthetic-subject"), keys.getPublic())
                .build(new JcaContentSignerBuilder("SHA256withECDSA").build(keys.getPrivate()));
        var output = new StringWriter();
        try (var writer = new JcaPEMWriter(output)) {
            writer.writeObject(request);
        }
        return output.toString();
    }

    // Ephemeral certificates are generated only inside this Testcontainers
    // integration test. No host PKI, external database, or deployed issuer.
    private record SyntheticIssuer(X500Name name, KeyPair keys, X509Certificate root) {}

    private static X509Certificate signSynthetic(JcaX509v3CertificateBuilder builder,
                                                 KeyPair keys) throws Exception {
        return new JcaX509CertificateConverter().getCertificate(builder.build(
                new JcaContentSignerBuilder("SHA256withECDSA").build(keys.getPrivate())));
    }

    private static SyntheticIssuer syntheticIssuer() throws Exception {
        var keys = syntheticP256Keys();
        var name = new X500Name("CN=Disposable registration test CA");
        var now = Instant.now();
        var root = new JcaX509v3CertificateBuilder(name, BigInteger.ONE,
                Date.from(now.minusSeconds(3600)), Date.from(now.plusSeconds(7 * 86400)),
                name, keys.getPublic());
        root.addExtension(Extension.basicConstraints, true, new BasicConstraints(true));
        root.addExtension(Extension.keyUsage, true,
                new KeyUsage(KeyUsage.keyCertSign | KeyUsage.cRLSign));
        return new SyntheticIssuer(name, keys, signSynthetic(root, keys));
    }

    private static String syntheticSignedLeaf(SyntheticIssuer issuer, UUID device,
                                              KeyPair keys) throws Exception {
        var now = Instant.now();
        return syntheticSignedLeaf(issuer, device, keys, now.minusSeconds(60), now.plusSeconds(3600));
    }

    private static String syntheticSignedLeaf(SyntheticIssuer issuer, UUID device, KeyPair keys,
                                              Instant notBefore, Instant notAfter) throws Exception {
        var leaf = new JcaX509v3CertificateBuilder(issuer.name(),
                new BigInteger(UUID.randomUUID().toString().replace("-", ""), 16)
                        .add(BigInteger.ONE),
                Date.from(notBefore), Date.from(notAfter),
                new X500Name("CN=Disposable registration test leaf"), keys.getPublic());
        leaf.addExtension(Extension.basicConstraints, true, new BasicConstraints(false));
        leaf.addExtension(Extension.keyUsage, true, new KeyUsage(KeyUsage.digitalSignature));
        leaf.addExtension(Extension.extendedKeyUsage, false,
                new ExtendedKeyUsage(KeyPurposeId.id_kp_clientAuth));
        leaf.addExtension(Extension.subjectAlternativeName, false,
                new GeneralNames(new GeneralName(GeneralName.uniformResourceIdentifier,
                        "urn:uuid:" + device)));
        var output = new StringWriter();
        try (var writer = new JcaPEMWriter(output)) {
            writer.writeObject(signSynthetic(leaf, issuer.keys()));
        }
        return output.toString();
    }

    // Only the test principal is simulated; registration's database scope,
    // persisted CSR, PKIX checks, review write and audit are all real.
    private void authenticateSyntheticAdmin(UUID actor) {
        AdminPrincipal principal = Mockito.mock(AdminPrincipal.class);
        Mockito.when(principal.isEnabled()).thenReturn(true);
        Mockito.when(principal.userId()).thenReturn(actor);
        SecurityContextHolder.getContext().setAuthentication(
                UsernamePasswordAuthenticationToken.authenticated(principal, null, List.of()));
    }

    private static void privatePem(Path path, Object... objects) throws Exception {
        Files.createFile(path, PosixFilePermissions.asFileAttribute(PosixFilePermissions.fromString("rw-------")));
        try (var writer = new JcaPEMWriter(Files.newBufferedWriter(path))) {
            for (Object object : objects) {
                writer.writeObject(object);
            }
        }
    }

    private void runRenewalBridge(String action, Path root, UUID epoch,
            ClientCertificateProfileValidator.VerifiedLeaf old) throws Exception {
        var process = new ProcessBuilder("python3", "tools/test-local-renewal-chain.py",
                action, root.toString(), postgres.getContainerId(), deviceId.toString(), epoch.toString(),
                old.fingerprint(), old.issuerId(), old.csrSpkiSha256())
                .redirectErrorStream(true).start();
        if (!process.waitFor(45, TimeUnit.SECONDS)) {
            process.destroyForcibly();
            throw new AssertionError("Synthetic renewal bridge timed out");
        }
        String output = new String(process.getInputStream().readAllBytes(), java.nio.charset.StandardCharsets.UTF_8);
        assertEquals(0, process.exitValue(), output);
        assertTrue(output.contains("stage".equals(action) ? "SYNTHETIC_STAGE_AND_PRECOMMIT_DENIAL=PASS"
                : "SYNTHETIC_EXACT_COMMIT_AND_INSTALL=PASS"), output);
    }

    @Test
    void realPasswordManifestOpenSslAndPostgresCommitInstallSameIdentity(@TempDir Path root) throws Exception {
        var issuer = syntheticIssuer();
        var keys = syntheticP256Keys();
        String spki = new CertificateSigningRequestValidator()
                .validate(syntheticP256Csr(keys)).spkiSha256Digest();
        Instant now = Instant.now();
        String expired = syntheticSignedLeaf(issuer, deviceId, keys, now.minusSeconds(600), now.minusSeconds(120));
        var old = new ClientCertificateProfileValidator(issuer.root(),
                Clock.fixed(now.minusSeconds(300), java.time.ZoneOffset.UTC)).validate(expired, deviceId, spki);
        var validator = new ClientCertificateProfileValidator(issuer.root(), Clock.systemUTC());
        Path agent = root.resolve("config/agent");
        Files.createDirectories(agent, PosixFilePermissions.asFileAttribute(PosixFilePermissions.fromString("rwx------")));
        Path identity = agent.resolve("device-identity.pem");
        privatePem(root.resolve("ca.crt"), issuer.root());
        // Export standard PKCS#8, not the provider-specific SEC1 conversion
        // performed by JcaPEMWriter for a bare JDK EC private key.
        privatePem(root.resolve("ca.key"), new org.bouncycastle.util.io.pem.PemObject(
                "PRIVATE KEY", issuer.keys().getPrivate().getEncoded()));
        privatePem(identity, new org.bouncycastle.util.io.pem.PemObject(
                "PRIVATE KEY", keys.getPrivate().getEncoded()));
        // OpenSSL accepts cert followed by the original private key.
        Files.writeString(identity, expired + Files.readString(identity));
        byte[] original = Files.readAllBytes(identity);
        String login = "renewal." + UUID.randomUUID();
        String password = "synthetic-only-" + UUID.randomUUID();
        String passwordHash = passwordEncoder.encode(password);
        UUID epoch = transaction().execute(ignored -> {
            manager.createNativeQuery("UPDATE device_groups SET name='local-test-devices' WHERE id=:id")
                    .setParameter("id", groupId).executeUpdate();
            manager.createNativeQuery("UPDATE users SET normalized_login=:login,password_hash=:hash WHERE id=:id")
                    .setParameter("login", login).setParameter("hash", passwordHash)
                    .setParameter("id", adminId).executeUpdate();
            manager.createNativeQuery("UPDATE devices SET enrollment_state='active' WHERE id=:id")
                    .setParameter("id", deviceId).executeUpdate();
            return (UUID) manager.createNativeQuery("""
                    INSERT INTO device_credentials(device_id,client_cert_sha256_fingerprint,
                        issuer_id,serial_number,csr_spki_digest,status,issued_at,expires_at)
                    VALUES(:device,:fp,:issuer,:serial,:spki,'active',
                        CAST(:issued AS timestamptz),CAST(:expires AS timestamptz))
                    RETURNING credential_epoch_id
                    """).setParameter("device", deviceId).setParameter("fp", old.fingerprint())
                    .setParameter("issuer", old.issuerId()).setParameter("serial", old.serial())
                    .setParameter("spki", spki).setParameter("issued", old.issuedAt().toString())
                    .setParameter("expires", old.expiresAt().toString()).getSingleResult();
        });
        assertNotNull(epoch);
        try {
            runRenewalBridge("stage", root, epoch, old);
            assertArrayEquals(original, Files.readAllBytes(identity));
            Path manifest = agent.resolve("renewal-pending/renewal.properties");
            var staged = LocalDeviceEnrollmentConfiguration.readRenewalManifest(manifest);
            assertEquals(deviceId, staged.device());
            assertEquals(epoch, staged.oldEpoch());
            assertEquals(old.fingerprint(), staged.oldFingerprint());
            assertThrows(BadCredentialsException.class, () ->
                    LocalDeviceEnrollmentConfiguration.authenticate(
                            "synthetic-wrong-password".toCharArray(), login, realAuthenticationProvider, authenticationAudit));
            assertEquals(1L, count("credentials"));
            assertEquals(0L, count("audit"));
            char[] supplied = password.toCharArray();
            var auth = LocalDeviceEnrollmentConfiguration.authenticate(
                    supplied, login, realAuthenticationProvider, authenticationAudit);
            assertEquals(adminId, ((AdminPrincipal) auth.getPrincipal()).userId());
            assertArrayEquals(new char[supplied.length], supplied);
            SecurityContextHolder.getContext().setAuthentication(auth);
            // A different valid same-key leaf is still not the approved staged leaf.
            var swapped = new LocalDeviceEnrollmentConfiguration.RenewalManifest(
                    deviceId, epoch, old.fingerprint(), "e".repeat(64), staged.publicLeaf());
            assertThrows(AccessDeniedException.class, () ->
                    LocalDeviceEnrollmentConfiguration.renewStaged(manager, txManager, validator, swapped));
            assertEquals(1L, count("credentials"));
            var receipt = LocalDeviceEnrollmentConfiguration.renewStaged(manager, txManager, validator, staged);
            assertEquals(epoch, receipt.oldEpoch());
            assertTrue(!epoch.equals(receipt.newEpoch()));
            assertArrayEquals(original, Files.readAllBytes(identity));
            assertEquals(2L, count("credentials"));
            assertEquals(1L, count("audit"));
            runRenewalBridge("install", root, epoch, old);
            assertEquals(staged.newFingerprint(), manager.createNativeQuery("""
                    SELECT trim(client_cert_sha256_fingerprint) FROM device_credentials
                    WHERE credential_epoch_id=:epoch AND status='active' AND revoked_at IS NULL
                    """).setParameter("epoch", receipt.newEpoch()).getSingleResult());
        } finally {
            SecurityContextHolder.clearContext();
            authenticationAudit.logoutAllowed(adminId);
            transaction().executeWithoutResult(ignored -> manager.createNativeQuery(
                    "UPDATE device_groups SET name=:name WHERE id=:id")
                    .setParameter("name", "registration-" + UUID.randomUUID())
                    .setParameter("id", groupId).executeUpdate());
        }
    }

    @Test
    void localExpiredRenewalIsScopedAtomicAndIssuesNewEpochWithoutRebindingHistory() throws Exception {
        var issuer = syntheticIssuer();
        var keys = syntheticP256Keys();
        String spki = new CertificateSigningRequestValidator()
                .validate(syntheticP256Csr(keys)).spkiSha256Digest();
        var validator = new ClientCertificateProfileValidator(issuer.root(), Clock.systemUTC());
        var renewal = new LocalExpiredCredentialRenewal(manager, txManager, validator);
        String next = syntheticSignedLeaf(issuer, deviceId, keys);
        var newLeaf = validator.validate(next, deviceId, spki);
        String oldFingerprint = "d".repeat(64);
        UUID oldEpoch = transaction().execute(ignored -> {
            manager.createNativeQuery("UPDATE device_groups SET name='local-test-devices' WHERE id=:id")
                    .setParameter("id", groupId).executeUpdate();
            manager.createNativeQuery("UPDATE devices SET enrollment_state='active' WHERE id=:id")
                    .setParameter("id", deviceId).executeUpdate();
            return (UUID) manager.createNativeQuery("""
                    INSERT INTO device_credentials(device_id,client_cert_sha256_fingerprint,
                        issuer_id,serial_number,csr_spki_digest,status,issued_at,expires_at)
                    VALUES(:device,:fp,:issuer,'111',:spki,'active',
                        clock_timestamp()-interval '2 days',clock_timestamp()-interval '1 day')
                    RETURNING credential_epoch_id
                    """).setParameter("device", deviceId).setParameter("fp", oldFingerprint)
                    .setParameter("issuer", newLeaf.issuerId()).setParameter("spki", spki).getSingleResult();
        });
        assertNotNull(oldEpoch);
        try {
            SecurityContextHolder.clearContext();
            assertThrows(AccessDeniedException.class, () ->
                    renewal.renew(true, deviceId, oldEpoch, oldFingerprint, newLeaf.fingerprint(), next));
            authenticateSyntheticAdmin(UUID.randomUUID());
            assertThrows(AccessDeniedException.class, () ->
                    renewal.renew(true, deviceId, oldEpoch, oldFingerprint, newLeaf.fingerprint(), next));
            authenticateSyntheticAdmin(adminId);
            assertThrows(AccessDeniedException.class, () ->
                    renewal.renew(false, deviceId, oldEpoch, oldFingerprint, newLeaf.fingerprint(), next));
            assertThrows(AccessDeniedException.class, () ->
                    renewal.renew(true, deviceId, UUID.randomUUID(), oldFingerprint, newLeaf.fingerprint(), next));
            String wrongKey = syntheticSignedLeaf(issuer, deviceId, syntheticP256Keys());
            assertThrows(IllegalArgumentException.class, () ->
                    renewal.renew(true, deviceId, oldEpoch, oldFingerprint, newLeaf.fingerprint(), wrongKey));
            String wrongDevice = syntheticSignedLeaf(issuer, UUID.randomUUID(), keys);
            assertThrows(IllegalArgumentException.class, () ->
                    renewal.renew(true, deviceId, oldEpoch, oldFingerprint, newLeaf.fingerprint(), wrongDevice));
            String wrongCa = syntheticSignedLeaf(syntheticIssuer(), deviceId, keys);
            assertThrows(IllegalArgumentException.class, () ->
                    renewal.renew(true, deviceId, oldEpoch, oldFingerprint, newLeaf.fingerprint(), wrongCa));
            assertEquals(1L, count("credentials"));
            assertEquals(0L, count("audit"));

            // A database audit rejection must roll back both credential changes.
            transaction().executeWithoutResult(ignored -> manager.createNativeQuery("""
                    CREATE FUNCTION reject_local_renewal_test_audit() RETURNS trigger
                    LANGUAGE plpgsql AS $$
                    BEGIN
                        IF NEW.action LIKE 'local_certificate.renew:%' THEN RETURN NULL; END IF;
                        RETURN NEW;
                    END; $$
                    """).executeUpdate());
            transaction().executeWithoutResult(ignored -> manager.createNativeQuery("""
                    CREATE TRIGGER reject_local_renewal_test_audit BEFORE INSERT ON admin_access_log
                    FOR EACH ROW EXECUTE FUNCTION reject_local_renewal_test_audit()
                    """).executeUpdate());
            try {
                assertThrows(AccessDeniedException.class, () ->
                        renewal.renew(true, deviceId, oldEpoch, oldFingerprint, newLeaf.fingerprint(), next));
                assertEquals(1L, count("credentials"));
                assertEquals(0L, count("audit"));
                assertEquals("active", manager.createNativeQuery("""
                        SELECT status FROM device_credentials WHERE credential_epoch_id=:epoch
                        """).setParameter("epoch", oldEpoch).getSingleResult());
            } finally {
                transaction().executeWithoutResult(ignored -> {
                    manager.createNativeQuery("DROP TRIGGER reject_local_renewal_test_audit ON admin_access_log")
                            .executeUpdate();
                    manager.createNativeQuery("DROP FUNCTION reject_local_renewal_test_audit()").executeUpdate();
                });
            }

            var receipt = renewal.renew(true, deviceId, oldEpoch, oldFingerprint, newLeaf.fingerprint(), next);
            assertEquals(oldEpoch, receipt.oldEpoch());
            assertTrue(!oldEpoch.equals(receipt.newEpoch()));
            assertEquals(2L, count("credentials"));
            assertEquals(1L, count("audit"));
            assertEquals("revoked", manager.createNativeQuery("""
                    SELECT status FROM device_credentials WHERE credential_epoch_id=:epoch
                    """).setParameter("epoch", oldEpoch).getSingleResult());
            assertEquals(newLeaf.fingerprint(), manager.createNativeQuery("""
                    SELECT trim(client_cert_sha256_fingerprint) FROM device_credentials
                    WHERE credential_epoch_id=:epoch AND status='active' AND revoked_at IS NULL
                    """).setParameter("epoch", receipt.newEpoch()).getSingleResult());
            assertEquals("active", manager.createNativeQuery("""
                    SELECT enrollment_state FROM devices WHERE id=:id
                    """).setParameter("id", deviceId).getSingleResult());
            assertThrows(AccessDeniedException.class, () ->
                    renewal.renew(true, deviceId, oldEpoch, oldFingerprint, newLeaf.fingerprint(), next));
            assertEquals(2L, count("credentials"));
            assertEquals(1L, count("audit"));
        } finally {
            SecurityContextHolder.clearContext();
            transaction().executeWithoutResult(ignored -> manager.createNativeQuery(
                    "UPDATE device_groups SET name=:name WHERE id=:id")
                    .setParameter("name", "registration-" + UUID.randomUUID())
                    .setParameter("id", groupId).executeUpdate());
        }
    }

    @Test
    void scopedTokenCsrAndReviewFormOnePostgresPendingIdentityLifecycle() throws Exception {
        assertThrows(AccessDeniedException.class, () ->
                tokenIssuer.issue(UUID.randomUUID(), groupId, 9, Duration.ofMinutes(5)));
        var token = tokenIssuer.issue(adminId, groupId, 9, Duration.ofMinutes(5));
        assertTrue(token.toString().contains("plaintext=REDACTED"));
        byte[] storedVerifier = (byte[]) manager.createNativeQuery("""
                SELECT token_sha256 FROM enrollment_tokens WHERE id=:id
                """).setParameter("id", token.id()).getSingleResult();
        assertArrayEquals(new EnrollmentTokenCodec().verifierFor(token.plaintext()), storedVerifier);
        KeyPair agentKeys = syntheticP256Keys();
        String csr = syntheticP256Csr(agentKeys);
        String spki = new CertificateSigningRequestValidator()
                .validate(csr).spkiSha256Digest();

        assertThrows(AccessDeniedException.class, () ->
                pendingEnrollment.register(token.plaintext(), 10, csr));
        assertThrows(IllegalArgumentException.class, () ->
                pendingEnrollment.register(token.plaintext(), 9, "invalid-csr"));
        assertNull(manager.createNativeQuery("""
                SELECT consumed_at FROM enrollment_tokens WHERE id=:id
                """).setParameter("id", token.id()).getSingleResult());

        var pending = pendingEnrollment.register(token.plaintext(), 9, csr);
        assertEquals(groupId, pending.deviceGroupId());
        assertEquals("pending_certificate", manager.createNativeQuery("""
                SELECT enrollment_state FROM devices WHERE id=:id
                """).setParameter("id", pending.deviceId()).getSingleResult());
        assertEquals(spki, manager.createNativeQuery("""
                SELECT csr_spki_digest FROM device_enrollment_csrs WHERE device_id=:id
                """).setParameter("id", pending.deviceId()).getSingleResult());
        assertNotNull(manager.createNativeQuery("""
                SELECT consumed_at FROM enrollment_tokens WHERE id=:id
                """).setParameter("id", token.id()).getSingleResult());
        assertThrows(AccessDeniedException.class, () ->
                pendingEnrollment.register(token.plaintext(), 9, csr));
        assertThrows(AccessDeniedException.class, () ->
                transaction().executeWithoutResult(ignored ->
                        registration.lockPendingForScopedAdmin(UUID.randomUUID(), pending.deviceId())));

        var issuer = syntheticIssuer();
        var validator = new ClientCertificateProfileValidator(issuer.root(), Clock.systemUTC());
        var registrar = new ReviewedDeviceCertificateRegistrationService(registration, validator);
        String validLeaf = syntheticSignedLeaf(issuer, pending.deviceId(), agentKeys);
        String wrongDevice = syntheticSignedLeaf(issuer, UUID.randomUUID(), agentKeys);
        String wrongKey = syntheticSignedLeaf(issuer, pending.deviceId(), syntheticP256Keys());
        String wrongCa = syntheticSignedLeaf(syntheticIssuer(), pending.deviceId(), agentKeys);
        Instant now = Instant.now();
        String expiredLeaf = syntheticSignedLeaf(issuer, pending.deviceId(), agentKeys,
                now.minusSeconds(1200), now.minusSeconds(600));
        String futureLeaf = syntheticSignedLeaf(issuer, pending.deviceId(), agentKeys,
                now.plusSeconds(1800), now.plusSeconds(3600));
        try {
            SecurityContextHolder.clearContext();
            assertThrows(AccessDeniedException.class, () ->
                    transaction().executeWithoutResult(ignored ->
                            registrar.register(pending.deviceId(), validLeaf)));
            authenticateSyntheticAdmin(UUID.randomUUID());
            assertThrows(AccessDeniedException.class, () ->
                    transaction().executeWithoutResult(ignored ->
                            registrar.register(pending.deviceId(), validLeaf)));
            assertThrows(AccessDeniedException.class, () ->
                    transaction().execute(ignored -> registrar.prepareReview(pending.deviceId())));
            authenticateSyntheticAdmin(adminId);
            var review = transaction().execute(ignored -> registrar.prepareReview(pending.deviceId()));
            assertNotNull(review);
            assertEquals(pending.deviceId(), review.deviceId());
            assertEquals(groupId, review.groupId());
            assertEquals(csr, review.publicPem());
            assertEquals(spki, review.spkiSha256());
            assertEquals(new CertificateSigningRequestValidator().validate(csr).csrSha256Digest(),
                    review.csrSha256());
            assertEquals("ReviewRequest[REDACTED]", review.toString());
            assertEquals(1L, ((Number) manager.createNativeQuery("""
                    SELECT COUNT(*) FROM admin_access_log WHERE resource_id=:id
                      AND action='device_enrollment_csr.read' AND outcome='allowed'
                    """).setParameter("id", pending.deviceId()).getSingleResult()).longValue());
            for (String invalid : List.of(wrongDevice, wrongKey, wrongCa, expiredLeaf, futureLeaf)) {
                assertThrows(IllegalArgumentException.class, () ->
                        transaction().executeWithoutResult(ignored ->
                                registrar.register(pending.deviceId(), invalid)));
                assertEquals(0L, ((Number) manager.createNativeQuery("""
                        SELECT COUNT(*) FROM device_credentials WHERE device_id=:id
                        """).setParameter("id", pending.deviceId()).getSingleResult()).longValue());
                assertNull(manager.createNativeQuery("""
                        SELECT reviewed_by FROM device_enrollment_csrs WHERE device_id=:id
                        """).setParameter("id", pending.deviceId()).getSingleResult());
                assertEquals(0L, ((Number) manager.createNativeQuery("""
                        SELECT COUNT(*) FROM admin_access_log WHERE resource_id=:id
                          AND action='device_certificate.register'
                        """).setParameter("id", pending.deviceId()).getSingleResult()).longValue());
            }
            String wrongDigest = review.csrSha256().equals("0".repeat(64))
                    ? "1".repeat(64) : "0".repeat(64);
            assertThrows(AccessDeniedException.class, () ->
                    transaction().execute(ignored ->
                            registrar.registerForReviewedCsr(pending.deviceId(), wrongDigest, validLeaf)));
            assertEquals(0L, ((Number) manager.createNativeQuery("""
                    SELECT COUNT(*) FROM device_credentials WHERE device_id=:id
                    """).setParameter("id", pending.deviceId()).getSingleResult()).longValue());
            assertEquals(1L, ((Number) manager.createNativeQuery("""
                    SELECT COUNT(*) FROM admin_access_log WHERE resource_id=:id
                      AND action='device_enrollment_csr.read' AND outcome='allowed'
                    """).setParameter("id", pending.deviceId()).getSingleResult()).longValue());
            assertThrows(AccessDeniedException.class, () ->
                    transaction().execute(ignored -> registrar.registerForSingleOwnerCsr(
                            UUID.randomUUID(), pending.deviceId(), review.csrSha256(), validLeaf)));
            var current = (AdminPrincipal) SecurityContextHolder.getContext().getAuthentication().getPrincipal();
            Mockito.when(current.sessionVersion()).thenReturn(1L);
            assertThrows(AccessDeniedException.class, () ->
                    transaction().execute(ignored -> registrar.registerForSingleOwnerCsr(
                            adminId, pending.deviceId(), review.csrSha256(), validLeaf)));
            Mockito.when(current.sessionVersion()).thenReturn(0L);
            assertEquals(0L, ((Number) manager.createNativeQuery("""
                    SELECT COUNT(*) FROM device_credentials WHERE device_id=:id
                    """).setParameter("id", pending.deviceId()).getSingleResult()).longValue());
            assertEquals(1L, ((Number) manager.createNativeQuery("""
                    SELECT COUNT(*) FROM admin_access_log WHERE resource_id=:id
                      AND action='device_enrollment_csr.read' AND outcome='allowed'
                    """).setParameter("id", pending.deviceId()).getSingleResult()).longValue());
            var registered = transaction().execute(ignored ->
                    registrar.registerForSingleOwnerCsr(adminId, pending.deviceId(), review.csrSha256(), validLeaf));
            assertThrows(AccessDeniedException.class, () ->
                    transaction().execute(ignored -> registrar.prepareReview(pending.deviceId())));
            assertNotNull(registered);
            assertEquals(pending.deviceId(), registered.deviceId());
            assertEquals(validator.validate(validLeaf, pending.deviceId(), spki).fingerprint(),
                    registered.fingerprint());
            assertEquals(registered.fingerprint(), manager.createNativeQuery("""
                    SELECT trim(client_cert_sha256_fingerprint) FROM device_credentials
                    WHERE device_id=:id
                    """).setParameter("id", pending.deviceId()).getSingleResult());
            assertThrows(AccessDeniedException.class, () ->
                    transaction().executeWithoutResult(ignored ->
                            registrar.register(pending.deviceId(), validLeaf)));
        } finally {
            SecurityContextHolder.clearContext();
        }
        assertEquals("pending_certificate", manager.createNativeQuery("""
                SELECT enrollment_state FROM devices WHERE id=:id
                """).setParameter("id", pending.deviceId()).getSingleResult());
        assertEquals(adminId, manager.createNativeQuery("""
                SELECT reviewed_by FROM device_enrollment_csrs WHERE device_id=:id
                """).setParameter("id", pending.deviceId()).getSingleResult());
        assertEquals("pending", manager.createNativeQuery("""
                SELECT status FROM device_credentials WHERE device_id=:id
                """).setParameter("id", pending.deviceId()).getSingleResult());
        long tokenAudit = ((Number) manager.createNativeQuery("""
                SELECT COUNT(*) FROM admin_access_log
                WHERE resource_id=:id AND action='enrollment_token.issue'
                """).setParameter("id", token.id()).getSingleResult()).longValue();
        long reviewAudit = ((Number) manager.createNativeQuery("""
                SELECT COUNT(*) FROM admin_access_log
                WHERE resource_id=:id AND action='device_certificate.register'
                """).setParameter("id", pending.deviceId()).getSingleResult()).longValue();
        assertEquals(1L, tokenAudit);
        assertEquals(1L, reviewAudit);
    }

    @Test
    void distinctScopedOwnersCannotCrossEnrollOrUseExpiredOrRevokedReview() throws Exception {
        // A second enabled security administrator with a genuine, different
        // device-group grant is more representative than an unknown actor UUID.
        var outside = transaction().execute(ignored -> {
            UUID group = (UUID) manager.createNativeQuery("""
                    INSERT INTO device_groups(name) VALUES(:name) RETURNING id
                    """).setParameter("name", "other-registration-" + UUID.randomUUID()).getSingleResult();
            UUID actor = (UUID) manager.createNativeQuery("""
                    INSERT INTO users(normalized_login,password_hash)
                    VALUES(:login,'synthetic-not-an-authentication-secret') RETURNING id
                    """).setParameter("login", "other.registration." + UUID.randomUUID()).getSingleResult();
            assertEquals(1, manager.createNativeQuery("""
                    INSERT INTO user_role_scopes(user_id,role_id,device_group_id)
                    SELECT :actor,id,:group FROM roles WHERE code='owner_security_admin'
                    """).setParameter("actor", actor).setParameter("group", group).executeUpdate());
            return List.of(group, actor);
        });
        assertNotNull(outside);
        UUID otherGroup = outside.get(0);
        UUID otherAdmin = outside.get(1);
        var issuer = syntheticIssuer();
        var validator = new ClientCertificateProfileValidator(issuer.root(), Clock.systemUTC());
        var registrar = new ReviewedDeviceCertificateRegistrationService(registration, validator);
        Duration ttl = Duration.ofMinutes(5);
        try {
            authenticateSyntheticAdmin(adminId);
            assertThrows(AccessDeniedException.class, () -> scopedTokens.issue(otherGroup, 9, ttl));
            var first = scopedTokens.issue(groupId, 9, ttl);
            KeyPair firstKeys = syntheticP256Keys();
            var pending = pendingEnrollment.register(first.plaintext(), 9, syntheticP256Csr(firstKeys));
            assertEquals(groupId, pending.deviceGroupId());

            authenticateSyntheticAdmin(otherAdmin);
            assertThrows(AccessDeniedException.class, () -> scopedTokens.issue(groupId, 9, ttl));
            var second = scopedTokens.issue(otherGroup, 9, ttl);
            KeyPair secondKeys = syntheticP256Keys();
            var otherPending = pendingEnrollment.register(second.plaintext(), 9, syntheticP256Csr(secondKeys));
            assertEquals(otherGroup, otherPending.deviceGroupId());
            var outsideSelection = selection.current();
            assertEquals(List.of(otherGroup), outsideSelection.groups().stream()
                    .map(EnrollmentSelectionService.Group::id).toList());
            assertEquals(List.of(otherPending.deviceId()), outsideSelection.pending().stream()
                    .map(EnrollmentSelectionService.Pending::deviceId).toList());

            String firstLeaf = syntheticSignedLeaf(issuer, pending.deviceId(), firstKeys);
            String secondLeaf = syntheticSignedLeaf(issuer, otherPending.deviceId(), secondKeys);
            assertThrows(AccessDeniedException.class, () ->
                    transaction().execute(ignored -> registrar.prepareReview(pending.deviceId())));
            authenticateSyntheticAdmin(adminId);
            var ownerSelection = selection.current();
            assertEquals(List.of(groupId), ownerSelection.groups().stream()
                    .map(EnrollmentSelectionService.Group::id).toList());
            assertTrue(ownerSelection.pending().stream().anyMatch(p -> p.deviceId().equals(pending.deviceId())));
            assertTrue(ownerSelection.pending().stream().noneMatch(p -> p.deviceId().equals(otherPending.deviceId())));
            assertThrows(AccessDeniedException.class, () ->
                    transaction().execute(ignored -> registrar.prepareReview(otherPending.deviceId())));
            var firstReview = transaction().execute(ignored -> registrar.prepareReview(pending.deviceId()));
            assertNotNull(firstReview);

            authenticateSyntheticAdmin(otherAdmin);
            // Even possession of the exact CSR digest and a correctly signed
            // leaf must not allow an owner of a different group to register.
            assertThrows(AccessDeniedException.class, () ->
                    transaction().execute(ignored -> registrar.registerForReviewedCsr(
                            pending.deviceId(), firstReview.csrSha256(), firstLeaf)));
            var secondReview = transaction().execute(ignored -> registrar.prepareReview(otherPending.deviceId()));
            assertNotNull(secondReview);
            authenticateSyntheticAdmin(adminId);
            assertThrows(AccessDeniedException.class, () ->
                    transaction().execute(ignored -> registrar.registerForReviewedCsr(
                            otherPending.deviceId(), secondReview.csrSha256(), secondLeaf)));

            // Expire the first pending CSR after a legitimate read; its
            // previously reviewed digest may not serve as a lasting grant.
            transaction().executeWithoutResult(ignored -> manager.createNativeQuery("""
                    UPDATE device_enrollment_csrs
                    SET requested_at=clock_timestamp()-interval '2 hours',
                        pending_expires_at=clock_timestamp()-interval '1 second'
                    WHERE device_id=:id
                    """).setParameter("id", pending.deviceId()).executeUpdate());
            assertThrows(AccessDeniedException.class, () ->
                    transaction().execute(ignored -> registrar.registerForReviewedCsr(
                            pending.deviceId(), firstReview.csrSha256(), firstLeaf)));
            assertTrue(selection.current().pending().stream().noneMatch(p -> p.deviceId().equals(pending.deviceId())));

            // Revoke the second owner's real group grant after CSR review.
            authenticateSyntheticAdmin(otherAdmin);
            transaction().executeWithoutResult(ignored -> manager.createNativeQuery("""
                    DELETE FROM user_role_scopes WHERE user_id=:actor AND device_group_id=:group
                    """).setParameter("actor", otherAdmin).setParameter("group", otherGroup).executeUpdate());
            assertTrue(selection.current().groups().isEmpty());
            assertThrows(AccessDeniedException.class, () ->
                    scopedTokens.issue(otherGroup, 9, ttl));
            assertThrows(AccessDeniedException.class, () ->
                    transaction().execute(ignored -> registrar.registerForReviewedCsr(
                            otherPending.deviceId(), secondReview.csrSha256(), secondLeaf)));

            // Neither denied path may mutate the pending identity, credential
            // epoch or successful registration audit. Legitimate reads remain.
            for (UUID id : List.of(pending.deviceId(), otherPending.deviceId())) {
                assertEquals("pending_certificate", manager.createNativeQuery("""
                        SELECT enrollment_state FROM devices WHERE id=:id
                        """).setParameter("id", id).getSingleResult());
                assertNull(manager.createNativeQuery("""
                        SELECT reviewed_by FROM device_enrollment_csrs WHERE device_id=:id
                        """).setParameter("id", id).getSingleResult());
                assertEquals(0L, ((Number) manager.createNativeQuery("""
                        SELECT COUNT(*) FROM device_credentials WHERE device_id=:id
                        """).setParameter("id", id).getSingleResult()).longValue());
                assertEquals(0L, ((Number) manager.createNativeQuery("""
                        SELECT COUNT(*) FROM admin_access_log
                        WHERE resource_id=:id AND action='device_certificate.register'
                        """).setParameter("id", id).getSingleResult()).longValue());
                assertEquals(1L, ((Number) manager.createNativeQuery("""
                        SELECT COUNT(*) FROM admin_access_log
                        WHERE resource_id=:id AND action='device_enrollment_csr.read' AND outcome='allowed'
                        """).setParameter("id", id).getSingleResult()).longValue());
            }
        } finally {
            SecurityContextHolder.clearContext();
        }
    }

    @Test
    void concurrentSingleUseTokenCreatesOnlyOnePendingCsr() throws Exception {
        var token = tokenIssuer.issue(adminId, groupId, 9, Duration.ofMinutes(5));
        String firstCsr = syntheticP256Csr();
        String secondCsr = syntheticP256Csr();
        long before = ((Number) manager.createNativeQuery("""
                SELECT COUNT(*) FROM devices WHERE group_id=:group_id
                """).setParameter("group_id", groupId).getSingleResult()).longValue();
        var start = new CountDownLatch(1);
        try (var pool = Executors.newFixedThreadPool(2)) {
            var first = pool.submit(() -> {
                start.await();
                try {
                    pendingEnrollment.register(token.plaintext(), 9, firstCsr);
                    return true;
                } catch (AccessDeniedException denied) {
                    return false;
                }
            });
            var second = pool.submit(() -> {
                start.await();
                try {
                    pendingEnrollment.register(token.plaintext(), 9, secondCsr);
                    return true;
                } catch (AccessDeniedException denied) {
                    return false;
                }
            });
            start.countDown();
            assertEquals(1, (first.get(20, TimeUnit.SECONDS) ? 1 : 0)
                    + (second.get(20, TimeUnit.SECONDS) ? 1 : 0));
        }
        long after = ((Number) manager.createNativeQuery("""
                SELECT COUNT(*) FROM devices WHERE group_id=:group_id
                """).setParameter("group_id", groupId).getSingleResult()).longValue();
        assertEquals(before + 1, after);
        assertNotNull(manager.createNativeQuery("""
                SELECT consumed_at FROM enrollment_tokens WHERE id=:id
                """).setParameter("id", token.id()).getSingleResult());
    }

    @Test
    void expiredTokenCannotCreateOrConsumePendingDevice() throws Exception {
        var token = tokenIssuer.issue(adminId, groupId, 9, Duration.ofMinutes(5));
        transaction().executeWithoutResult(ignored ->
                manager.createNativeQuery("""
                        UPDATE enrollment_tokens
                        SET expires_at=clock_timestamp()-INTERVAL '1 second'
                        WHERE id=:id
                        """).setParameter("id", token.id()).executeUpdate());
        long before = ((Number) manager.createNativeQuery("""
                SELECT COUNT(*) FROM devices WHERE group_id=:group_id
                """).setParameter("group_id", groupId).getSingleResult()).longValue();
        assertThrows(AccessDeniedException.class, () ->
                pendingEnrollment.register(token.plaintext(), 9, syntheticP256Csr()));
        long after = ((Number) manager.createNativeQuery("""
                SELECT COUNT(*) FROM devices WHERE group_id=:group_id
                """).setParameter("group_id", groupId).getSingleResult()).longValue();
        assertEquals(before, after);
        assertNull(manager.createNativeQuery("""
                SELECT consumed_at FROM enrollment_tokens WHERE id=:id
                """).setParameter("id", token.id()).getSingleResult());
    }

    @Test
    void scopedOwnerReviewsAndRegistersOnlyPendingCredentialWithAudit() {
        var signed = fakeValidatedLeaf();
        transaction().executeWithoutResult(ignored -> {
            var pending = registration.lockPendingForScopedAdmin(adminId, deviceId);
            assertEquals(groupId, pending.groupId());
            assertEquals(csrSpkiSha256, pending.csrSpkiSha256());
            registration.registerReviewed(adminId, deviceId, signed);
        });
        assertEquals(1L, count("credentials"));
        assertEquals(1L, count("audit"));
        String state = (String) manager.createNativeQuery("""
                SELECT enrollment_state FROM devices WHERE id=:id
                """).setParameter("id", deviceId).getSingleResult();
        assertEquals("pending_certificate", state);
        String credentialState = (String) manager.createNativeQuery("""
                SELECT status FROM device_credentials WHERE device_id=:id
                """).setParameter("id", deviceId).getSingleResult();
        assertEquals("pending", credentialState);
        UUID reviewer = (UUID) manager.createNativeQuery("""
                SELECT reviewed_by FROM device_enrollment_csrs WHERE device_id=:id
                """).setParameter("id", deviceId).getSingleResult();
        assertEquals(adminId, reviewer);
    }

    @Test
    void unscopedAdminCannotReviewOrCreateCertificate() {
        assertThrows(AccessDeniedException.class, () ->
                transaction().executeWithoutResult(ignored ->
                        registration.lockPendingForScopedAdmin(UUID.randomUUID(), deviceId)));
        assertEquals(0L, count("credentials"));
        assertEquals(0L, count("audit"));
    }

    @Test
    void failedTransactionRevertsReviewCertificateAndAuditTogether() {
        assertThrows(IllegalStateException.class, () ->
                transaction().executeWithoutResult(ignored -> {
                    registration.lockPendingForScopedAdmin(adminId, deviceId);
                    registration.registerReviewed(adminId, deviceId, fakeValidatedLeaf());
                    throw new IllegalStateException("synthetic failure after all inserts");
                }));
        assertEquals(0L, count("credentials"));
        assertEquals(0L, count("audit"));
        Object reviewer = manager.createNativeQuery("""
                SELECT reviewed_by FROM device_enrollment_csrs WHERE device_id=:id
                """).setParameter("id", deviceId).getSingleResult();
        assertNull(reviewer);
    }

    @Test
    void silentlyDroppedAuditInsertRollsBackCertificateAndReview() {
        transaction().executeWithoutResult(ignored -> {
            manager.createNativeQuery("""
                    CREATE FUNCTION synthetic_registration_audit_suppress()
                    RETURNS trigger LANGUAGE plpgsql AS $$
                    BEGIN
                      IF NEW.action = 'device_certificate.register' THEN
                        RETURN NULL;
                      END IF;
                      RETURN NEW;
                    END
                    $$
                    """).executeUpdate();
            manager.createNativeQuery("""
                    CREATE TRIGGER synthetic_registration_audit_suppress
                    BEFORE INSERT ON admin_access_log
                    FOR EACH ROW EXECUTE FUNCTION synthetic_registration_audit_suppress()
                    """).executeUpdate();
        });
        try {
            assertThrows(AccessDeniedException.class, () ->
                    transaction().executeWithoutResult(ignored -> {
                        registration.lockPendingForScopedAdmin(adminId, deviceId);
                        registration.registerReviewed(adminId, deviceId, fakeValidatedLeaf());
                    }));
            assertEquals(0L, count("credentials"));
            assertEquals(0L, count("audit"));
            assertNull(manager.createNativeQuery("""
                    SELECT reviewed_by FROM device_enrollment_csrs WHERE device_id=:id
                    """).setParameter("id", deviceId).getSingleResult());
        } finally {
            transaction().executeWithoutResult(ignored -> {
                manager.createNativeQuery("""
                        DROP TRIGGER IF EXISTS synthetic_registration_audit_suppress
                        ON admin_access_log
                        """).executeUpdate();
                manager.createNativeQuery("""
                        DROP FUNCTION IF EXISTS synthetic_registration_audit_suppress()
                        """).executeUpdate();
            });
        }
        transaction().executeWithoutResult(ignored -> {
            registration.lockPendingForScopedAdmin(adminId, deviceId);
            registration.registerReviewed(adminId, deviceId, fakeValidatedLeaf());
        });
        assertEquals(1L, count("credentials"));
        assertEquals(1L, count("audit"));
    }

    @Test
    void disablingAdminDuringDeviceLockWaitRejectsStaleReviewAndAudit() throws Exception {
        var holderHasLock = new CountDownLatch(1);
        var releaseHolder = new CountDownLatch(1);
        var workerStarted = new CountDownLatch(1);
        try (var pool = Executors.newFixedThreadPool(2)) {
            var holder = pool.submit(() ->
                    transaction().executeWithoutResult(ignored -> {
                        manager.createNativeQuery("""
                                SELECT id FROM devices WHERE id=:device
                                FOR UPDATE
                                """).setParameter("device", deviceId).getSingleResult();
                        holderHasLock.countDown();
                        try {
                            if (!releaseHolder.await(25, TimeUnit.SECONDS)) {
                                throw new IllegalStateException("Synthetic device lock timed out");
                            }
                        } catch (InterruptedException error) {
                            Thread.currentThread().interrupt();
                            throw new IllegalStateException(error);
                        }
                    }));
            try {
                assertTrue(holderHasLock.await(15, TimeUnit.SECONDS));
                var attempt = pool.submit(() -> {
                    workerStarted.countDown();
                    return assertThrows(AccessDeniedException.class, () ->
                            transaction().executeWithoutResult(ignored -> {
                                registration.lockPendingForScopedAdmin(adminId, deviceId);
                                registration.registerReviewed(
                                        adminId, deviceId, fakeValidatedLeaf());
                            }));
                });
                assertTrue(workerStarted.await(15, TimeUnit.SECONDS));

                // Require proof the worker is truly waiting inside PostgreSQL
                // before disabling its administrator (not sequential testing).
                boolean blocked = false;
                long deadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(15);
                while (System.nanoTime() < deadline) {
                    long waits = ((Number) manager.createNativeQuery("""
                            SELECT COUNT(*) FROM pg_stat_activity
                            WHERE datname=current_database()
                              AND wait_event_type='Lock'
                              AND query LIKE '%SELECT d.group_id, r.csr_spki_digest%'
                            """).getSingleResult()).longValue();
                    if (waits > 0) {
                        blocked = true;
                        break;
                    }
                    Thread.sleep(50);
                }
                assertTrue(blocked, "Must observe real PostgreSQL registration lock wait");
                transaction().executeWithoutResult(ignored ->
                        manager.createNativeQuery("""
                                UPDATE users SET disabled_at=clock_timestamp()
                                WHERE id=:admin
                                """).setParameter("admin", adminId).executeUpdate());
                releaseHolder.countDown();
                holder.get(25, TimeUnit.SECONDS);
                attempt.get(25, TimeUnit.SECONDS);
            } finally {
                releaseHolder.countDown();
            }
        }
        assertEquals(0L, count("credentials"));
        assertEquals(0L, count("audit"));
        assertNull(manager.createNativeQuery("""
                SELECT reviewed_by FROM device_enrollment_csrs WHERE device_id=:id
                """).setParameter("id", deviceId).getSingleResult());
    }
}
