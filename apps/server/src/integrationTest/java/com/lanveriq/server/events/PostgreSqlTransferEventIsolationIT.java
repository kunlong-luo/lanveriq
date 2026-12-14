package com.lanveriq.server.events;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;

import com.lanveriq.server.security.AdminDeviceTransferService;
import com.lanveriq.server.security.AdminPrincipal;
import java.util.List;
import java.util.UUID;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.testcontainers.service.connection.ServiceConnection;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.support.TransactionTemplate;
import org.testcontainers.junit.jupiter.Container;
import org.testcontainers.junit.jupiter.Testcontainers;
import org.testcontainers.postgresql.PostgreSQLContainer;
import tools.jackson.databind.json.JsonMapper;

/** A3 transaction/ACK integration on disposable PG18 only, no TLS or Agent runtime. */
@Testcontainers
@SpringBootTest(webEnvironment=SpringBootTest.WebEnvironment.NONE,properties={
        "lanveriq.bootstrap.enabled=false","lanveriq.console.auth.enabled=false",
        "lanveriq.device-revocation.enabled=true","lanveriq.admin-management.device-transfer-enabled=true",
        "spring.flyway.target=38"
})
class PostgreSqlTransferEventIsolationIT {
    @Container @ServiceConnection
    static PostgreSQLContainer postgres=new PostgreSQLContainer("postgres:18.7")
            .withDatabaseName("lanveriq_transfer_event_synthetic")
            .withUsername("lanveriq_test").withPassword("synthetic-test-only");

    @Autowired JdbcTemplate db;
    @Autowired JsonMapper mapper;
    @Autowired AdminDeviceTransferService transfer;
    @Autowired DeviceEventIngestionService ingestion;
    @Autowired PlatformTransactionManager transactions;

    record Fixture(UUID source,UUID target,UUID oldDevice,UUID newDevice,
                   UUID sourceOwner,UUID targetOwner,VerifiedDeviceCertificate oldCert,
                   VerifiedDeviceCertificate newCert) {}

    @AfterEach void clear() { SecurityContextHolder.clearContext(); }

    private UUID group() {
        return db.queryForObject("INSERT INTO device_groups(name) VALUES (?) RETURNING id",
                UUID.class,"Synthetic-"+UUID.randomUUID());
    }
    private UUID owner(UUID group) {
        UUID user=db.queryForObject("INSERT INTO users(normalized_login,password_hash) VALUES (?,'synthetic-only') RETURNING id",
                UUID.class,"synthetic."+UUID.randomUUID());
        assertEquals(1,db.update("""
                INSERT INTO user_role_scopes(user_id,role_id,device_group_id)
                SELECT ?,id,? FROM roles WHERE code='owner_security_admin'
                """,user,group));
        return user;
    }
    private VerifiedDeviceCertificate device(UUID group) {
        UUID id=db.queryForObject("INSERT INTO devices(group_id,enrollment_state) VALUES (?,'active') RETURNING id",
                UUID.class,group);
        String fingerprint=UUID.randomUUID().toString().replace("-","").repeat(2);
        assertEquals(1,db.update("""
                INSERT INTO device_credentials(device_id,client_cert_sha256_fingerprint,issuer_id,
                    serial_number,csr_spki_digest,status,issued_at,expires_at)
                VALUES (?,?,'synthetic-ca',?,?,'active',clock_timestamp()-interval '1 hour',
                    clock_timestamp()+interval '1 hour')
                """,id,fingerprint,UUID.randomUUID().toString(),"a".repeat(64)));
        return new VerifiedDeviceCertificate(id,fingerprint);
    }
    private Fixture fixture() {
        UUID source=group(),target=group();
        var oldCert=device(source);
        // Independently seeded comparison identity, NOT a migrated enrollment.
        var newCert=device(target);
        return new Fixture(source,target,oldCert.deviceId(),newCert.deviceId(),
                owner(source),owner(target),oldCert,newCert);
    }
    private void as(UUID actor) {
        AdminPrincipal principal=mock(AdminPrincipal.class);
        when(principal.isEnabled()).thenReturn(true);
        when(principal.userId()).thenReturn(actor);
        SecurityContextHolder.getContext().setAuthentication(
                UsernamePasswordAuthenticationToken.authenticated(principal,null,List.of()));
    }
    private AdminDeviceTransferService.Binding approved(Fixture f) {
        as(f.sourceOwner());
        var b=transfer.request(f.source(),f.target(),f.oldDevice());
        as(f.targetOwner());
        transfer.approve(b);
        return b;
    }
    private DeviceEventBatch batch(UUID device,long sequence) {
        var payload=mapper.readTree("""
                {"affected_source":"agent_transport","reason":"quota_exceeded",
                 "range_start":"2026-10-30T08:57:00Z","range_end":"2026-10-30T09:00:00Z"}
                """);
        var e=new DeviceEventBatch.Event(UUID.randomUUID(),sequence,1,"agent_transport",
                "collection_gap",1,"2026-10-30T09:00:00Z",payload);
        return new DeviceEventBatch(1,UUID.randomUUID(),device,List.of(e));
    }
    private long count(UUID device) {
        return db.queryForObject("SELECT count(*) FROM endpoint_events WHERE device_id=?",Long.class,device);
    }
    @Test void retirementPreservesCommittedSourceHistoryAndRejectsReplayOrRetag() {
        var f=fixture();
        var original=batch(f.oldDevice(),1);
        assertEquals(List.of(1L),ingestion.ingest(f.oldCert(),f.oldDevice(),original).acceptedSequences());
        var b=approved(f);
        as(f.sourceOwner());
        transfer.retireSource(b,f.targetOwner());
        assertEquals(DeviceBatchRejection.Reason.REVOKED_DEVICE,
                assertThrows(DeviceBatchRejection.class,()->ingestion.ingest(f.oldCert(),f.oldDevice(),original)).reason());
        assertEquals(DeviceBatchRejection.Reason.REVOKED_DEVICE,
                assertThrows(DeviceBatchRejection.class,()->ingestion.ingest(f.oldCert(),f.oldDevice(),batch(f.oldDevice(),2))).reason());
        var forged=new VerifiedDeviceCertificate(f.newDevice(),f.oldCert().sha256Fingerprint());
        assertEquals(DeviceBatchRejection.Reason.REVOKED_DEVICE,
                assertThrows(DeviceBatchRejection.class,()->ingestion.ingest(forged,f.newDevice(),batch(f.newDevice(),1))).reason());
        assertEquals(1L,count(f.oldDevice()));
        assertEquals(0L,count(f.newDevice()));
        assertEquals(f.source(),db.queryForObject("SELECT group_id FROM devices WHERE id=?",UUID.class,f.oldDevice()));
        assertEquals(List.of(1L),ingestion.ingest(f.newCert(),f.newDevice(),batch(f.newDevice(),1)).acceptedSequences());
        assertEquals(1L,count(f.newDevice()));
        assertEquals(1L,count(f.oldDevice()));
    }

    @Test void inFlightEventWaitsForRetirementCommitAndCannotObtainAck() throws Exception {
        var f=fixture();
        var b=approved(f);
        var changed=new CountDownLatch(1);
        var release=new CountDownLatch(1);
        var entering=new CountDownLatch(1);
        var backend=new java.util.concurrent.atomic.AtomicInteger();
        try (var pool=Executors.newFixedThreadPool(2)) {
            var retire=pool.submit(()->{
                as(f.sourceOwner());
                try {
                    new TransactionTemplate(transactions).executeWithoutResult(tx->{
                        transfer.retireSource(b,f.targetOwner());
                        changed.countDown();
                        try { assertTrue(release.await(10,TimeUnit.SECONDS)); }
                        catch (InterruptedException error) { Thread.currentThread().interrupt(); throw new AssertionError(error); }
                    });
                } finally { SecurityContextHolder.clearContext(); }
            });
            try {
                assertTrue(changed.await(5,TimeUnit.SECONDS));
                var attempt=pool.submit(()->assertThrows(DeviceBatchRejection.class,()->
                        new TransactionTemplate(transactions).executeWithoutResult(tx->{
                            backend.set(db.queryForObject("SELECT pg_backend_pid()",Integer.class));
                            entering.countDown();
                            ingestion.ingest(f.oldCert(),f.oldDevice(),batch(f.oldDevice(),1));
                        })).reason());
                assertTrue(entering.await(5,TimeUnit.SECONDS));
                boolean waiting=false;
                long until=System.nanoTime()+TimeUnit.SECONDS.toNanos(3);
                while (System.nanoTime()<until) {
                    if (Boolean.TRUE.equals(db.queryForObject(
                            "SELECT cardinality(pg_blocking_pids(?))>0",Boolean.class,backend.get()))) {
                        waiting=true;
                        break;
                    }
                    Thread.sleep(20);
                }
                assertTrue(waiting,"must observe actual PostgreSQL lock wait");
                release.countDown();
                retire.get(5,TimeUnit.SECONDS);
                assertEquals(DeviceBatchRejection.Reason.REVOKED_DEVICE,attempt.get(5,TimeUnit.SECONDS));
            } finally { release.countDown(); }
        }
        assertEquals(0L,count(f.oldDevice()));
        assertEquals(0L,count(f.newDevice()));
    }
}
