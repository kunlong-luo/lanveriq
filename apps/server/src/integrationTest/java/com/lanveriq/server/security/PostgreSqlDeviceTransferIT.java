package com.lanveriq.server.security;

import static org.junit.jupiter.api.Assertions.*;
import java.util.List;
import java.util.Set;
import java.util.UUID;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;
import com.lanveriq.server.devices.DeviceDirectoryService;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.support.TransactionTemplate;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.testcontainers.service.connection.ServiceConnection;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.security.access.AccessDeniedException;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.security.core.context.SecurityContextHolder;
import org.testcontainers.junit.jupiter.Container;
import org.testcontainers.junit.jupiter.Testcontainers;
import org.testcontainers.postgresql.PostgreSQLContainer;

@Testcontainers
@SpringBootTest(webEnvironment=SpringBootTest.WebEnvironment.NONE,properties={
        "lanveriq.bootstrap.enabled=false","lanveriq.console.auth.enabled=false",
        "lanveriq.device-revocation.enabled=true","lanveriq.admin-management.device-transfer-enabled=true",
        "lanveriq.device-directory.enabled=true","spring.flyway.target=38"
})
class PostgreSqlDeviceTransferIT {
    @Container @ServiceConnection
    static PostgreSQLContainer postgres=new PostgreSQLContainer("postgres:18.7")
            .withDatabaseName("lanveriq_device_transfer_synthetic")
            .withUsername("lanveriq_test").withPassword("synthetic-test-only");
    @Autowired JdbcTemplate db;
    @Autowired PlatformTransactionManager transactions;
    @Autowired AdminDeviceTransferService transfer;
    @Autowired MonitoringSocketAuthorization sockets;
    @Autowired AdminScopeService scope;
    @Autowired DeviceDirectoryService directory;

    record Fixture(UUID source,UUID target,UUID device,UUID sourceOwner,UUID targetOwner,UUID epoch) {}
    @AfterEach void clear() { SecurityContextHolder.clearContext(); }

    private UUID group() {
        return db.queryForObject("INSERT INTO device_groups(name) VALUES (?) RETURNING id",
                UUID.class,"Synthetic-"+UUID.randomUUID());
    }
    private UUID owner(UUID group) {
        UUID user=db.queryForObject("INSERT INTO users(normalized_login,password_hash) VALUES (?,'synthetic-only') RETURNING id",
                UUID.class,"synthetic."+UUID.randomUUID());
        assign(user,group);
        return user;
    }
    private void assign(UUID user,UUID group) {
        assertEquals(1,db.update("""
                INSERT INTO user_role_scopes(user_id,role_id,device_group_id)
                SELECT ?,id,? FROM roles WHERE code='owner_security_admin'
                """,user,group));
    }
    private Fixture fixture() {
        UUID source=group(),target=group(),sourceOwner=owner(source),targetOwner=owner(target);
        UUID device=db.queryForObject("INSERT INTO devices(group_id,enrollment_state) VALUES (?,'active') RETURNING id",
                UUID.class,source);
        UUID epoch=db.queryForObject("""
                INSERT INTO device_credentials(device_id,client_cert_sha256_fingerprint,issuer_id,serial_number,
                   csr_spki_digest,status,issued_at,expires_at)
                VALUES (?,?,'synthetic-ca',?,?,'active',clock_timestamp()-interval '1 hour',clock_timestamp()+interval '1 hour')
                RETURNING credential_epoch_id
                """,UUID.class,device,UUID.randomUUID().toString().replace("-","").repeat(2),UUID.randomUUID().toString(),"a".repeat(64));
        return new Fixture(source,target,device,sourceOwner,targetOwner,epoch);
    }
    private AdminPrincipal principal(UUID actor) {
        return new AdminPrincipal(actor,"synthetic","synthetic-only",true,0);
    }
    private void as(UUID actor) {
        SecurityContextHolder.getContext().setAuthentication(
                UsernamePasswordAuthenticationToken.authenticated(principal(actor),null,List.of()));
    }
    private AdminDeviceTransferService.Binding request(Fixture f) {
        as(f.sourceOwner());
        var b=transfer.request(f.source(),f.target(),f.device());
        assertEquals(f.epoch(),b.credentialEpoch());
        return b;
    }
    private AdminDeviceTransferService.Binding approved(Fixture f) {
        var b=request(f);
        as(f.targetOwner());
        transfer.approve(b);
        return b;
    }
    private String state(AdminDeviceTransferService.Binding b) {
        return db.queryForObject("SELECT state FROM admin_device_transfer WHERE id=?",String.class,b.id());
    }
    private String deviceState(Fixture f) {
        return db.queryForObject("SELECT enrollment_state FROM devices WHERE id=?",String.class,f.device());
    }
    private String credentialState(Fixture f) {
        return db.queryForObject("SELECT status FROM device_credentials WHERE credential_epoch_id=?",String.class,f.epoch());
    }
    private long audits(AdminDeviceTransferService.Binding b) {
        return db.queryForObject("SELECT count(*) FROM admin_access_log WHERE resource_id=? AND action LIKE 'admin.device.transfer.%'",
                Long.class,b.id());
    }
    @Test void dualOwnersRetireOnlySourceIdentityAndFenceRealtimeScope() {
        var f=fixture();
        assertTrue(sockets.allowed(principal(f.sourceOwner()),Set.of(f.device())));
        assertFalse(sockets.allowed(principal(f.targetOwner()),Set.of(f.device())));
        var b=approved(f);
        as(f.sourceOwner());
        transfer.retireSource(b,f.targetOwner());
        assertEquals("source_revoked",state(b));
        assertEquals("revoked",deviceState(f));
        assertEquals("revoked",credentialState(f));
        assertEquals(f.source(),db.queryForObject("SELECT group_id FROM devices WHERE id=?",UUID.class,f.device()));
        assertEquals(0L,db.queryForObject("SELECT count(*) FROM devices WHERE group_id=?",Long.class,f.target()));
        assertEquals(4L,audits(b));
        assertEquals(1L,db.queryForObject("""
                SELECT count(*) FROM admin_access_log WHERE resource_id=? AND action='device.revoke'
                """,Long.class,f.device()));
        assertTrue(scope.allowed(f.sourceOwner(),f.source(),AdminAction.VIEW_HEALTH));
        assertFalse(scope.allowed(f.targetOwner(),f.source(),AdminAction.VIEW_HEALTH));
        assertFalse(sockets.allowed(principal(f.sourceOwner()),Set.of(f.device())));
        assertFalse(sockets.allowed(principal(f.targetOwner()),Set.of(f.device())));
        var historical=directory.find(f.device()).orElseThrow();
        assertEquals(f.source(),historical.groupId());
        assertEquals("revoked",historical.enrollmentState());
        as(f.targetOwner());
        assertTrue(directory.find(f.device()).isEmpty());
        as(f.sourceOwner());
        assertThrows(AccessDeniedException.class,()->transfer.retireSource(b,f.targetOwner()));
        assertEquals(4L,audits(b));
    }
    @Test void wrongOwnerExactBindingEpochAndWithdrawalReject() {
        var f=fixture();
        var b=request(f);
        assign(f.sourceOwner(),f.target());
        assertThrows(AccessDeniedException.class,()->transfer.approve(b));
        assertThrows(AccessDeniedException.class,()->transfer.retireSource(b,f.targetOwner()));
        as(f.targetOwner());
        var wrong=new AdminDeviceTransferService.Binding(b.id(),b.sourceGroup(),b.targetGroup(),
                b.sourceDevice(),UUID.randomUUID(),b.requester());
        assertThrows(AccessDeniedException.class,()->transfer.approve(wrong));
        transfer.approve(b);
        db.update("UPDATE users SET session_version=1 WHERE id=?",f.targetOwner());
        as(f.sourceOwner());
        assertThrows(AccessDeniedException.class,()->transfer.retireSource(b,f.targetOwner()));
        transfer.revoke(b);
        assertEquals("revoked",state(b));
        assertEquals("active",deviceState(f));
        assertEquals("active",credentialState(f));
        assertEquals(3L,audits(b));
    }
    @Test void targetAuditFailureRollsBackSourceCredentialsAndConsumption() {
        var f=fixture();
        var b=approved(f);
        db.execute("""
                CREATE FUNCTION synthetic_transfer_audit_suppress() RETURNS trigger LANGUAGE plpgsql AS $$
                BEGIN
                    IF NEW.action='admin.device.transfer.target.approval.consumed' THEN RETURN NULL; END IF;
                    RETURN NEW;
                END; $$
                """);
        try {
            db.execute("""
                    CREATE TRIGGER synthetic_transfer_audit_suppress BEFORE INSERT ON admin_access_log
                    FOR EACH ROW EXECUTE FUNCTION synthetic_transfer_audit_suppress()
                    """);
            as(f.sourceOwner());
            assertThrows(AccessDeniedException.class,()->transfer.retireSource(b,f.targetOwner()));
            assertEquals("approved",state(b));
            assertEquals("active",deviceState(f));
            assertEquals("active",credentialState(f));
            assertEquals(2L,audits(b));
            assertEquals(0L,db.queryForObject("SELECT count(*) FROM admin_access_log WHERE resource_id=? AND action='device.revoke'",
                    Long.class,f.device()));
        } finally {
            db.execute("DROP TRIGGER IF EXISTS synthetic_transfer_audit_suppress ON admin_access_log");
            db.execute("DROP FUNCTION IF EXISTS synthetic_transfer_audit_suppress()");
        }
        transfer.retireSource(b,f.targetOwner());
        assertEquals("source_revoked",state(b));
    }

    @Test void duplicateTransferDoesNotWaitForLockedReceipt() throws Exception {
        var f=fixture();
        var b=approved(f);
        var locked=new CountDownLatch(1);
        var release=new CountDownLatch(1);
        try (var pool=Executors.newFixedThreadPool(2)) {
            var holder=pool.submit(()->new TransactionTemplate(transactions).executeWithoutResult(tx->{
                db.queryForObject("SELECT id FROM admin_device_transfer WHERE id=? FOR UPDATE",UUID.class,b.id());
                locked.countDown();
                try { assertTrue(release.await(15,TimeUnit.SECONDS)); }
                catch (InterruptedException error) { Thread.currentThread().interrupt(); throw new AssertionError(error); }
            }));
            try {
                assertTrue(locked.await(5,TimeUnit.SECONDS));
                var attempt=pool.submit(()->{
                    as(f.sourceOwner());
                    try { assertThrows(AccessDeniedException.class,()->transfer.request(f.source(),f.target(),f.device())); }
                    finally { SecurityContextHolder.clearContext(); }
                });
                attempt.get(3,TimeUnit.SECONDS);
            } finally { release.countDown(); }
            holder.get(10,TimeUnit.SECONDS);
        }
        assertEquals("approved",state(b));
        assertEquals("active",deviceState(f));
        assertEquals(2L,audits(b));
    }

    @Test void disablingTransferWriteFlagCannotRestoreRetiredRealtimeScope() {
        var f=fixture();
        var b=approved(f);
        as(f.sourceOwner());
        transfer.retireSource(b,f.targetOwner());
        // Exercise the same deployed V38 schema with the write flag OFF.
        // No real restart, deployment or configuration write is performed.
        org.springframework.test.util.ReflectionTestUtils.setField(sockets,"transferEnabled",false);
        try {
            assertFalse(sockets.allowed(principal(f.sourceOwner()),Set.of(f.device())));
            assertFalse(sockets.allowed(principal(f.targetOwner()),Set.of(f.device())));
            assertEquals("revoked",directory.find(f.device()).orElseThrow().enrollmentState());
        } finally {
            org.springframework.test.util.ReflectionTestUtils.setField(sockets,"transferEnabled",true);
        }
    }

    @Test void targetOpaqueHandoffCannotExposeSourceOrAuthorizeEnrollment() {
        var f=fixture();
        var b=request(f);
        assertThrows(AccessDeniedException.class,()->transfer.inspectTarget(b.id(),f.target()));
        assertThrows(AccessDeniedException.class,()->transfer.approveTarget(b.id(),f.target()));
        as(owner(f.target()));
        // A different current target Owner may inspect a pending invitation,
        // but is no longer a participant after another Owner approves.
        UUID other=AdminManagementService.principal().userId();
        assertEquals("pending",transfer.inspectTarget(b.id(),f.target()).state());
        as(f.targetOwner());
        assertThrows(AccessDeniedException.class,()->transfer.inspectTarget(b.id(),f.source()));
        assertThrows(AccessDeniedException.class,()->transfer.approveTarget(UUID.randomUUID(),f.target()));
        var pending=transfer.inspectTarget(b.id(),f.target());
        assertEquals(new AdminDeviceTransferService.TargetHandoff(b.id(),f.target(),"pending"),pending);
        assertEquals(List.of("id","targetGroup","state"),java.util.Arrays.stream(
                AdminDeviceTransferService.TargetHandoff.class.getRecordComponents())
                .map(java.lang.reflect.RecordComponent::getName).toList());
        transfer.approveTarget(b.id(),f.target());
        as(other);
        assertThrows(AccessDeniedException.class,()->transfer.inspectTarget(b.id(),f.target()));
        as(f.sourceOwner());
        transfer.retireSource(b,f.targetOwner());
        as(f.targetOwner());
        assertEquals("source_revoked",transfer.inspectTarget(b.id(),f.target()).state());
        assertThrows(AccessDeniedException.class,()->transfer.approveTarget(b.id(),f.target()));
        assertEquals(0L,db.queryForObject("SELECT count(*) FROM devices WHERE group_id=?",Long.class,f.target()));
        assertEquals(0L,db.queryForObject("SELECT count(*) FROM enrollment_tokens WHERE group_id=?",Long.class,f.target()));
        assertTrue(directory.find(f.device()).isEmpty());
        db.update("UPDATE users SET session_version=1 WHERE id=?",f.targetOwner());
        assertThrows(AccessDeniedException.class,()->transfer.inspectTarget(b.id(),f.target()));
        assertEquals(7L,audits(b));
    }
}
