package com.lanveriq.server.devices;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.mockito.Mockito.when;

import com.lanveriq.server.security.AdminPrincipal;
import jakarta.persistence.EntityManager;
import java.util.ArrayList;
import java.util.List;
import java.util.Set;
import java.util.UUID;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.mockito.Mockito;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.testcontainers.service.connection.ServiceConnection;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.support.TransactionTemplate;
import org.testcontainers.junit.jupiter.Container;
import org.testcontainers.junit.jupiter.Testcontainers;
import org.testcontainers.postgresql.PostgreSQLContainer;

/** Synthetic-only, manually dispatched database scope/projection tests. */
@Testcontainers
@SpringBootTest(webEnvironment = SpringBootTest.WebEnvironment.NONE, properties = {
        "lanveriq.bootstrap.enabled=false",
        "lanveriq.console.auth.enabled=false",
        "lanveriq.device-directory.enabled=true",
        "lanveriq.agent.host-metrics.enabled=true",
        "spring.flyway.target=36"
})
class PostgreSqlDeviceDirectoryIT {
    @Container
    @ServiceConnection
    static PostgreSQLContainer postgres = new PostgreSQLContainer("postgres:18.7")
            .withDatabaseName("lanveriq_directory_synthetic")
            .withUsername("lanveriq_test")
            .withPassword("synthetic-test-only");

    @Autowired private DeviceDirectoryService directory;
    @Autowired private MonitoringOverviewService monitoring;
    @Autowired private EntityManager manager;
    @Autowired private PlatformTransactionManager managerTx;
    @Autowired private org.springframework.core.env.Environment environment;

    private UUID first;
    private UUID second;
    private UUID outsider;
    private UUID scopedAdmin;
    private UUID otherAdmin;

    @BeforeEach
    void setup() {
        new TransactionTemplate(managerTx).executeWithoutResult(ignored -> {
            UUID group = insertGroup();
            UUID otherGroup = insertGroup();
            scopedAdmin = insertAdmin(group, true);
            otherAdmin = insertAdmin(otherGroup, false);
            first = insertDevice(group, "Synthetic A", "active");
            second = insertDevice(group, "Synthetic B", "pending_certificate");
            outsider = insertDevice(otherGroup, "Confidential other group", "active");
            manager.createNativeQuery("""
                    INSERT INTO device_heartbeat_latest(
                      device_id,agent_sent_at,agent_version,agent_status,
                      policy_version,capabilities_json,queue_count,queue_bytes,
                      dropped_count,integrity_degraded,collection_errors_json)
                    VALUES(:device,clock_timestamp(),'0.1.0','running',1,
                      CAST('{}' AS jsonb),3,100,0,false,CAST('[]' AS jsonb))
                    """).setParameter("device", first).executeUpdate();
            manager.createNativeQuery("""
                    INSERT INTO device_inventory_current(
                      device_id,schema_version,snapshot_id,inventory_revision,
                      content_digest,observed_at,os_family,os_name,os_version,cpu_model,
                      memory_total_bytes,capabilities_json)
                    VALUES (:device,1,uuidv7(),1,:digest,clock_timestamp(),
                      'linux','Synthetic Linux','24.04','Synthetic CPU',16000000000,
                      CAST('{}' AS jsonb))
                    """).setParameter("device", first)
                    .setParameter("digest", "a".repeat(64)).executeUpdate();
            manager.createNativeQuery("""
                    INSERT INTO device_inventory_interfaces(
                      device_id,interface_key,interface_name,mac_address)
                    VALUES (:device,'eth0','private-network','02:00:00:00:00:01')
                    """).setParameter("device", first).executeUpdate();
            manager.createNativeQuery("""
                    INSERT INTO device_inventory_addresses(
                      device_id,interface_key,ip,prefix_length,family)
                    VALUES (:device,'eth0',CAST('192.0.2.41' AS inet),24,'ipv4')
                    """).setParameter("device", first).executeUpdate();
        });
        login(scopedAdmin);
    }

    private UUID insertGroup() {
        return (UUID) manager.createNativeQuery("""
                INSERT INTO device_groups(name) VALUES(:name) RETURNING id
                """).setParameter("name", "directory-synthetic-" + UUID.randomUUID())
                .getSingleResult();
    }

    private UUID insertAdmin(UUID group, boolean multipleRoles) {
        UUID id = (UUID) manager.createNativeQuery("""
                INSERT INTO users(normalized_login,password_hash)
                VALUES (:login,'synthetic-DO-NOT-LOGIN') RETURNING id
                """).setParameter("login", "directory-" + UUID.randomUUID())
                .getSingleResult();
        manager.createNativeQuery("""
                INSERT INTO user_role_scopes(user_id,role_id,device_group_id)
                SELECT :actor,r.id,:group FROM roles AS r
                WHERE r.code IN (:roles)
                """)
                .setParameter("actor", id)
                .setParameter("group", group)
                .setParameter("roles", multipleRoles
                        ? List.of("it_operator", "security_auditor")
                        : List.of("it_operator"))
                .executeUpdate();
        return id;
    }

    private UUID insertDevice(UUID group, String label, String state) {
        return (UUID) manager.createNativeQuery("""
                INSERT INTO devices(group_id,device_label,enrollment_state)
                VALUES(:group,:label,:state) RETURNING id
                """).setParameter("group", group)
                .setParameter("label", label)
                .setParameter("state", state).getSingleResult();
    }

    private void login(UUID id) {
        AdminPrincipal principal = Mockito.mock(AdminPrincipal.class);
        when(principal.isEnabled()).thenReturn(true);
        when(principal.userId()).thenReturn(id);
        SecurityContextHolder.getContext().setAuthentication(
                UsernamePasswordAuthenticationToken.authenticated(principal, null, List.of()));
    }

    @AfterEach
    void clear() {
        SecurityContextHolder.clearContext();
    }

    @Test
    void groupScopedKeysetAndDetailDoNotLeakOtherGroupOrPrivateNetwork() {
        var received = new ArrayList<DeviceDirectoryEntry>();
        UUID cursor = null;
        do {
            var page = directory.list(cursor, 1);
            assertTrue(page.items().size() <= 1);
            received.addAll(page.items());
            cursor = page.nextCursor();
        } while (cursor != null);
        assertEquals(2, received.size()); // Two roles must not duplicate rows.
        assertEquals(Set.of(first, second),
                Set.of(received.get(0).deviceId(), received.get(1).deviceId()));
        assertTrue(directory.find(outsider).isEmpty()); // 404-like no enumeration.
        assertEquals(1, directory.list(null, 100).items().stream()
                .filter(e -> e.deviceId().equals(first)).count());

        var full = directory.find(first).orElseThrow();
        assertEquals("Synthetic A", full.label());
        assertEquals("0.1.0", full.agentVersion());
        assertEquals(3L, full.queueCount());
        assertEquals("none_reported", full.dataGapStatus());
        assertEquals("24.04", full.osVersion());
        assertEquals("24.04", received.stream().filter(e -> e.deviceId().equals(first)).findFirst().orElseThrow().osVersion());
        assertEquals(16_000_000_000L, full.memoryTotalBytes());
        assertTrue(full.heartbeatReceivedAt() != null);
        assertTrue(full.inventoryReceivedAt() != null);
        var pending = directory.find(second).orElseThrow();
        assertEquals("pending_certificate", pending.enrollmentState());
        assertNull(pending.heartbeatReceivedAt());
        assertEquals("unknown", pending.dataGapStatus());
        assertNull(pending.osVersion());
        assertNull(pending.memoryTotalBytes());

        // Neither IP/MAC nor raw credentials exist in the projection type.
        for (var component : DeviceDirectoryEntry.class.getRecordComponents()) {
            String name = component.getName().toLowerCase(java.util.Locale.ROOT);
            assertFalse(name.contains("ipaddress") || name.contains("macaddress")
                    || name.contains("credential") || name.contains("event"));
        }

        login(otherAdmin);
        var otherRows = directory.list(null, 100).items();
        assertEquals(1, otherRows.size());
        assertEquals(outsider, otherRows.getFirst().deviceId());
        assertTrue(directory.find(first).isEmpty());
    }

    @Test
    void gapRiskRemainsScopedAndDistinctFromQueueAndConnectivity() {
        new TransactionTemplate(managerTx).executeWithoutResult(ignored -> {
            manager.createNativeQuery("""
                    UPDATE device_heartbeat_latest SET queue_count=0, queue_bytes=0,
                        integrity_degraded=true, collection_errors_json=CAST('["queue_full"]' AS jsonb)
                    WHERE device_id=:device
                    """).setParameter("device", first).executeUpdate();
        });
        var detail = directory.find(first).orElseThrow();
        assertEquals(0L, detail.queueCount());
        assertEquals("reported_risk", detail.dataGapStatus());
        assertEquals("reported_risk", directory.list(null, 100).items().stream()
                .filter(row -> row.deviceId().equals(first)).findFirst().orElseThrow().dataGapStatus());
        assertEquals("unknown", directory.find(second).orElseThrow().dataGapStatus());
        assertTrue(directory.find(outsider).isEmpty());
        login(otherAdmin);
        assertTrue(directory.find(first).isEmpty());
    }

    @Test
    void detailKeepsAssetRevisionAndOperationalFieldsInsideLiveCategoryScope() {
        assertEquals("agent_reported", directory.find(first).orElseThrow().inventory().source());
        assertEquals("1", directory.find(first).orElseThrow().inventory().revision());
        assertNull(directory.find(first).orElseThrow().inventory().operational());
        assertNull(directory.find(second).orElseThrow().inventory());
        assertTrue(directory.find(outsider).isEmpty());
        assertTrue(directory.list(null, 100).items().stream().allMatch(row -> row.inventory() == null));

        new TransactionTemplate(managerTx).executeWithoutResult(ignored -> {
            manager.createNativeQuery("""
                    UPDATE device_inventory_current SET capabilities_json=CAST(
                      '{"mounted_volumes":"available","network_interfaces":"available"}' AS jsonb)
                    WHERE device_id=:device
                    """).setParameter("device", first).executeUpdate();
            manager.createNativeQuery("""
                    INSERT INTO device_inventory_volumes(
                      device_id,volume_key,mount_point,filesystem,total_bytes,free_bytes,is_system)
                    VALUES(:device,'root','/','ext4',500000000000,250000000000,true)
                    """).setParameter("device", first).executeUpdate();
            manager.createNativeQuery("""
                    INSERT INTO user_data_grants(user_id,device_group_id,classification,granted_by)
                    SELECT :actor,group_id,'internal_operational',:actor FROM devices WHERE id=:device
                    """).setParameter("actor", scopedAdmin).setParameter("device", first)
                    .executeUpdate();
        });
        var asset = directory.find(first).orElseThrow().inventory();
        assertNotNull(asset.observedAt());
        assertNotNull(asset.receivedAt());
        assertEquals("available", asset.operational().volumeState());
        assertEquals("500000000000", asset.operational().volumes().getFirst().totalBytes());
        assertEquals("private-network", asset.operational().interfaces().getFirst().name());
        assertEquals(1, asset.operational().interfaces().getFirst().addressCount());
        assertFalse(asset.toString().contains("192.0.2.41"));
        assertFalse(asset.toString().contains("02:00:00:00:00:01"));
        assertTrue(directory.find(outsider).isEmpty());

        new TransactionTemplate(managerTx).executeWithoutResult(ignored ->
                manager.createNativeQuery("""
                        UPDATE user_data_grants SET revoked_at=clock_timestamp()
                        WHERE user_id=:actor
                        """).setParameter("actor", scopedAdmin).executeUpdate());
        assertNull(directory.find(first).orElseThrow().inventory().operational());
    }

    @Test
    void hostMetricDetailRequiresLiveOperationalGrantAndNeverEntersList() {
        var tx = new TransactionTemplate(managerTx);
        tx.executeWithoutResult(ignored -> manager.createNativeQuery("""
                INSERT INTO device_host_metrics_latest(device_id,sampled_at,cpu_usage_percent,memory_used_bytes)
                VALUES (:device,clock_timestamp(),0,9223372036854775807)
                """).setParameter("device", first).executeUpdate());
        assertNull(directory.find(first).orElseThrow().hostMetrics());
        assertTrue(directory.find(outsider).isEmpty());

        tx.executeWithoutResult(ignored -> manager.createNativeQuery("""
                INSERT INTO user_data_grants(user_id,device_group_id,classification,granted_by)
                SELECT :actor,group_id,'internal_operational',:actor FROM devices WHERE id=:device
                """).setParameter("actor", scopedAdmin).setParameter("device", first).executeUpdate());
        var statistics = manager.getEntityManagerFactory()
                .unwrap(org.hibernate.SessionFactory.class).getStatistics();
        boolean wasEnabled = statistics.isStatisticsEnabled();
        DeviceDirectoryEntry.HostMetricDetail detail;
        try {
            statistics.setStatisticsEnabled(true);
            long before = statistics.getPrepareStatementCount();
            detail = directory.find(first).orElseThrow().hostMetrics();
            assertEquals(1L, statistics.getPrepareStatementCount() - before);
        } finally {
            statistics.setStatisticsEnabled(wasEnabled);
        }
        assertNotNull(detail);
        assertEquals("agent_reported", detail.source());
        assertEquals("fresh", detail.freshness());
        assertEquals(0, detail.cpuUsagePercent().intValue());
        assertEquals("9223372036854775807", detail.memoryUsedBytes());
        assertNull(detail.uptimeSeconds());
        assertTrue(directory.list(null, 100).items().stream().allMatch(row -> row.hostMetrics() == null));
        assertNull(directory.find(second).orElseThrow().hostMetrics());
        login(otherAdmin);
        assertTrue(directory.find(first).isEmpty());
        login(scopedAdmin);
        tx.executeWithoutResult(ignored -> manager.createNativeQuery("""
                UPDATE device_host_metrics_latest SET sampled_at=sampled_at-INTERVAL '121 seconds'
                WHERE device_id=:device
                """).setParameter("device", first).executeUpdate());
        assertEquals("stale", directory.find(first).orElseThrow().hostMetrics().freshness());
        tx.executeWithoutResult(ignored -> manager.createNativeQuery("""
                UPDATE user_data_grants SET revoked_at=clock_timestamp()
                WHERE user_id=:actor
                """).setParameter("actor", scopedAdmin).executeUpdate());
        assertNull(directory.find(first).orElseThrow().hostMetrics());
    }

    private long networkReadAuditCount() {
        return ((Number) manager.createNativeQuery("""
                SELECT count(*) FROM admin_access_log
                WHERE principal_id=:actor AND resource_id=:device
                  AND action='device.inventory.network.read' AND outcome='allowed'
                """).setParameter("actor", scopedAdmin).setParameter("device", first)
                .getSingleResult()).longValue();
    }

    @Test
    void restrictedNetworkReadRequiresLiveGrantAndCommittedMetadataAudit() {
        assertTrue(directory.findNetwork(first).isEmpty());
        assertTrue(directory.findNetwork(outsider).isEmpty());
        assertTrue(directory.findNetwork(second).isEmpty());
        assertEquals(0L, networkReadAuditCount());

        var tx = new TransactionTemplate(managerTx);
        tx.executeWithoutResult(ignored -> {
            manager.createNativeQuery("""
                    INSERT INTO user_data_grants(user_id,device_group_id,classification,granted_by)
                    SELECT :actor,group_id,'internal_operational',:actor FROM devices WHERE id=:device
                    """).setParameter("actor", scopedAdmin).setParameter("device", first)
                    .executeUpdate();
            manager.createNativeQuery("""
                    INSERT INTO device_inventory_addresses(device_id,interface_key,ip,prefix_length,family,scope)
                    VALUES(:device,'eth0',CAST('2001:db8::41' AS inet),64,'ipv6','global')
                    """).setParameter("device", first).executeUpdate();
        });
        // Measure the actual JDBC statement budget for the audited read.
        // Enable Hibernate counters only for this disposable integration call.
        var statistics = manager.getEntityManagerFactory()
                .unwrap(org.hibernate.SessionFactory.class).getStatistics();
        boolean wasEnabled = statistics.isStatisticsEnabled();
        DeviceDirectoryEntry.NetworkDetail detail;
        try {
            statistics.setStatisticsEnabled(true);
            long before = statistics.getPrepareStatementCount();
            detail = directory.findNetwork(first).orElseThrow();
            assertEquals(1L, statistics.getPrepareStatementCount() - before,
                    "scope, metadata audit and restricted projection must use one statement");
        } finally {
            statistics.setStatisticsEnabled(wasEnabled);
        }
        assertEquals(first, detail.deviceId());
        assertEquals("1", detail.revision());
        assertEquals("agent_reported", detail.source());
        assertNotNull(detail.observedAt());
        assertNotNull(detail.receivedAt());
        var nic = detail.interfaces().getFirst();
        assertEquals("eth0", nic.key());
        assertEquals("02:00:00:00:00:01", nic.macAddress());
        assertEquals(Set.of("192.0.2.41", "2001:db8::41"),
                nic.addresses().stream().map(DeviceDirectoryEntry.NetworkAddressDetail::ip)
                        .collect(java.util.stream.Collectors.toSet()));
        assertFalse(detail.toString().contains("192.0.2.41"));
        assertFalse(nic.toString().contains("02:00:00:00:00:01"));
        assertEquals(1L, networkReadAuditCount());
        assertTrue(directory.findNetwork(outsider).isEmpty());
        assertTrue(directory.findNetwork(second).isEmpty());

        // A BEFORE INSERT trigger that suppresses the audit must never yield
        // raw data, even though the role and category grant are both valid.
        tx.executeWithoutResult(ignored -> {
            manager.createNativeQuery("""
                    CREATE FUNCTION synthetic_network_audit_suppress()
                    RETURNS trigger LANGUAGE plpgsql AS $network_audit$
                    BEGIN
                      IF NEW.action='device.inventory.network.read' THEN RETURN NULL; END IF;
                      RETURN NEW;
                    END
                    $network_audit$
                    """).executeUpdate();
            manager.createNativeQuery("""
                    CREATE TRIGGER synthetic_network_audit_suppress
                    BEFORE INSERT ON admin_access_log FOR EACH ROW
                    EXECUTE FUNCTION synthetic_network_audit_suppress()
                    """).executeUpdate();
        });
        try {
            assertTrue(directory.findNetwork(first).isEmpty());
            assertEquals(1L, networkReadAuditCount());
        } finally {
            tx.executeWithoutResult(ignored -> {
                manager.createNativeQuery("""
                        DROP TRIGGER synthetic_network_audit_suppress ON admin_access_log
                        """).executeUpdate();
                manager.createNativeQuery("DROP FUNCTION synthetic_network_audit_suppress()")
                        .executeUpdate();
            });
        }

        tx.executeWithoutResult(ignored -> manager.createNativeQuery("""
                DELETE FROM user_role_scopes
                WHERE user_id=:actor AND role_id=(SELECT id FROM roles WHERE code='it_operator')
                """).setParameter("actor", scopedAdmin).executeUpdate());
        // The remaining health role plus category grant is insufficient.
        assertTrue(directory.find(first).isPresent());
        assertTrue(directory.findNetwork(first).isEmpty());
        tx.executeWithoutResult(ignored -> {
            manager.createNativeQuery("""
                    INSERT INTO user_role_scopes(user_id,role_id,device_group_id)
                    SELECT :actor,r.id,d.group_id FROM roles r CROSS JOIN devices d
                    WHERE r.code='it_operator' AND d.id=:device
                    """).setParameter("actor", scopedAdmin).setParameter("device", first)
                    .executeUpdate();
            manager.createNativeQuery("""
                    UPDATE user_data_grants SET revoked_at=clock_timestamp() WHERE user_id=:actor
                    """).setParameter("actor", scopedAdmin).executeUpdate();
        });
        assertTrue(directory.findNetwork(first).isEmpty());
        assertEquals(1L, networkReadAuditCount());
    }

    @Test
    @org.junit.jupiter.api.Timeout(20)
    void transactionLocalStatementTimeoutRollsBackAndDoesNotLeak() {
        var template = new TransactionTemplate(managerTx);
        String initialTimeout = template.execute(ignored -> (String) manager
                .createNativeQuery("SHOW statement_timeout").getSingleResult());
        UUID id = UUID.randomUUID();
        var failure = org.junit.jupiter.api.Assertions.assertThrows(RuntimeException.class,
                () -> template.executeWithoutResult(ignored -> {
                    manager.createNativeQuery("""
                            INSERT INTO device_groups(id,name) VALUES(:id,:name)
                            """).setParameter("id", id)
                            .setParameter("name", "timeout-synthetic-" + id).executeUpdate();
                    // Local to this isolated transaction, not the pool or global DB.
                    manager.createNativeQuery("SET LOCAL statement_timeout = '500ms'").executeUpdate();
                    assertEquals("500ms", manager.createNativeQuery("SHOW statement_timeout").getSingleResult());
                    manager.createNativeQuery("SELECT 1 FROM pg_sleep(3)").getSingleResult();
                }));
        boolean cancelled = false;
        for (Throwable cause = failure; cause != null; cause = cause.getCause()) {
            if (cause instanceof java.sql.SQLException sql && "57014".equals(sql.getSQLState())) {
                cancelled = true;
                break;
            }
        }
        assertTrue(cancelled, "expected actual PostgreSQL query cancellation SQLSTATE 57014");
        template.executeWithoutResult(ignored -> {
            assertEquals(initialTimeout, manager.createNativeQuery("SHOW statement_timeout").getSingleResult());
            Number count = (Number) manager.createNativeQuery(
                    "SELECT count(*) FROM device_groups WHERE id=:id")
                    .setParameter("id", id).getSingleResult();
            assertEquals(0L, count.longValue(), "timed-out transaction must roll back preceding write");
            assertEquals(1, ((Number) manager.createNativeQuery("SELECT 1").getSingleResult()).intValue());
        });
    }

    @Test
    void persistenceSafetyConfigurationIsEffective() {
        var factory = manager.getEntityManagerFactory().unwrap(org.hibernate.SessionFactory.class);
        assertTrue(factory.getSessionFactoryOptions().isFailOnPaginationOverCollectionFetchEnabled());
        assertFalse(factory.getStatistics().isStatisticsEnabled());
        assertEquals("never", environment.getProperty("spring.sql.init.mode"));
    }

    @Test
    void scopedDirectoryReadUsesOneSqlStatementAcrossPageSizes() {
        var group = (UUID) manager.createNativeQuery(
                "SELECT group_id FROM devices WHERE id=:id")
                .setParameter("id", first).getSingleResult();
        new TransactionTemplate(managerTx).executeWithoutResult(ignored -> {
            for (int i = 0; i < 30; i++) {
                insertDevice(group, "Synthetic query budget " + i, "active");
            }
        });

        // Statistics are enabled only in this isolated test, after fixture
        // writes. Never change the ordinary application configuration.
        var factory = manager.getEntityManagerFactory().unwrap(org.hibernate.SessionFactory.class);
        var stats = factory.getStatistics();
        boolean wasEnabled = stats.isStatisticsEnabled();
        try {
            stats.setStatisticsEnabled(true);
            for (int limit : new int[]{1, 10, 100}) {
                long before = stats.getPrepareStatementCount();
                var page = directory.list(null, limit);
                long statements = stats.getPrepareStatementCount() - before;
                assertEquals(Math.min(limit, 32), page.items().size());
                assertEquals(1L, statements, "scoped page must not perform per-row queries");
                assertFalse(page.items().stream().anyMatch(row -> outsider.equals(row.deviceId())));
            }
            long before = stats.getPrepareStatementCount();
            assertTrue(directory.find(first).isPresent());
            assertEquals(1L, stats.getPrepareStatementCount() - before);
            before = stats.getPrepareStatementCount();
            assertTrue(directory.find(outsider).isEmpty());
            assertEquals(1L, stats.getPrepareStatementCount() - before);
        } finally {
            stats.setStatisticsEnabled(wasEnabled);
        }
    }

    /**
     * Hosted, isolated PG18 baseline, not HTTP latency or a production load
     * test. One active caller, fixed warmed reads, exact 100/1000/10000
     * visible devices and one maximum-size inventory. No latency assertions
     * on shared runners; correctness and audit/statement budgets remain hard.
     */
    @Test
    @org.junit.jupiter.api.Timeout(120)
    void scopedInventoryReadBaselineAtRepresentativeCardinalities() {
        var group = (UUID) manager.createNativeQuery(
                "SELECT group_id FROM devices WHERE id=:id")
                .setParameter("id", first).getSingleResult();
        var tx = new TransactionTemplate(managerTx);
        tx.executeWithoutResult(ignored -> {
            assertEquals(1, manager.createNativeQuery("""
                    INSERT INTO user_data_grants(user_id,device_group_id,classification,granted_by)
                    VALUES(:actor,:group,'internal_operational',:actor)
                    """).setParameter("actor", scopedAdmin).setParameter("group", group).executeUpdate());
            assertEquals(31, manager.createNativeQuery("""
                    INSERT INTO device_inventory_interfaces(device_id,interface_key,interface_name,kind,link_state)
                    SELECT :device,'pf03-nic-' || n,'Synthetic NIC ' || n,'ethernet','up'
                    FROM generate_series(1,31) n
                    """).setParameter("device", first).executeUpdate());
            assertEquals(511, manager.createNativeQuery("""
                    INSERT INTO device_inventory_addresses(device_id,interface_key,ip,prefix_length,family)
                    SELECT i.device_id,i.interface_key,CAST('192.0.2.0' AS inet)+CAST(n AS bigint),24,'ipv4'
                    FROM device_inventory_interfaces i CROSS JOIN generate_series(1,16) n
                    WHERE i.device_id=:device AND (i.interface_key<>'eth0' OR n<16)
                    """).setParameter("device", first).executeUpdate());
            assertEquals(64, manager.createNativeQuery("""
                    INSERT INTO device_inventory_volumes(device_id,volume_key,mount_point,filesystem,total_bytes,free_bytes)
                    SELECT :device,'pf03-vol-' || n,'/synthetic/' || n,'ext4',500000000000,0
                    FROM generate_series(1,64) n
                    """).setParameter("device", first).executeUpdate());
        });
        var statistics = manager.getEntityManagerFactory()
                .unwrap(org.hibernate.SessionFactory.class).getStatistics();
        boolean previousStatistics = statistics.isStatisticsEnabled();
        int visible = 2;
        long audited = 0;
        try {
            for (int cardinality : new int[]{100, 1000, 10000}) {
                int additional = cardinality-visible;
                tx.executeWithoutResult(ignored -> {
                    assertEquals(additional, manager.createNativeQuery("""
                            WITH added AS (
                                INSERT INTO devices(group_id,device_label,enrollment_state)
                                SELECT :group,'PF03 scale ' || n,'active'
                                FROM generate_series(1,:additional) n RETURNING id
                            )
                            INSERT INTO device_inventory_current(device_id,schema_version,snapshot_id,
                                inventory_revision,content_digest,observed_at,os_family,capabilities_json)
                            SELECT id,1,uuidv7(),1,repeat('a',64),clock_timestamp(),'linux',CAST('{}' AS jsonb)
                            FROM added
                            """).setParameter("group", group).setParameter("additional", additional).executeUpdate());
                });
                visible=cardinality;
                assertEquals((long) cardinality, ((Number) manager.createNativeQuery("""
                        SELECT count(*) FROM devices WHERE group_id=:group
                        """).setParameter("group", group).getSingleResult()).longValue());
                // Explicit warm-up at every size. Counts are measured on the
                // actual service methods (JPA + transaction + mapping).
                statistics.setStatisticsEnabled(true);
                for (int warmup=0;warmup<5;warmup++) {
                    assertEquals(100,directory.list(null,100).items().size());
                    assertEquals(64,directory.find(first).orElseThrow().inventory().operational().volumes().size());
                    assertEquals(32,directory.findNetwork(first).orElseThrow().interfaces().size());
                    audited++;
                }
                for (int repeat=1;repeat<=3;repeat++) {
                    long[] listNanos = new long[30];
                    long[] detailNanos = new long[30];
                    long[] networkNanos = new long[30];
                    long before = statistics.getPrepareStatementCount();
                    for (int sample=0;sample<30;sample++) {
                        long start = System.nanoTime();
                        var page = directory.list(null,100);
                        listNanos[sample] = System.nanoTime()-start;
                        assertEquals(100,page.items().size());
                        assertTrue(page.items().stream().noneMatch(row -> row.deviceId().equals(outsider)));
                        start = System.nanoTime();
                        var asset = directory.find(first).orElseThrow().inventory();
                        detailNanos[sample] = System.nanoTime()-start;
                        assertEquals("1",asset.revision());
                        assertEquals(64,asset.operational().volumes().size());
                        assertEquals(32,asset.operational().interfaces().size());
                        start = System.nanoTime();
                        var network = directory.findNetwork(first).orElseThrow();
                        networkNanos[sample] = System.nanoTime()-start;
                        assertEquals("1",network.revision());
                        assertEquals(32,network.interfaces().size());
                        assertEquals(512,network.interfaces().stream().mapToInt(nic -> nic.addresses().size()).sum());
                        audited++;
                    }
                    assertEquals(90L, statistics.getPrepareStatementCount()-before);
                    assertEquals(audited,networkReadAuditCount());
                    reportInventoryBaseline(cardinality,repeat,"list100",listNanos);
                    reportInventoryBaseline(cardinality,repeat,"detail_max",detailNanos);
                    reportInventoryBaseline(cardinality,repeat,"network_max_audited",networkNanos);
                }
                long storageBytes = ((Number) manager.createNativeQuery("""
                        SELECT pg_total_relation_size('device_inventory_current')
                             + pg_total_relation_size('device_inventory_interfaces')
                             + pg_total_relation_size('device_inventory_addresses')
                             + pg_total_relation_size('device_inventory_volumes')
                        """).getSingleResult()).longValue();
                // Whole disposable database tables, not per-device bytes.
                System.out.printf(java.util.Locale.ROOT,
                        "PF03_STORAGE visible=%d wholeInventoryTablesBytes=%d%n",cardinality,storageBytes);
            }
        } finally {
            statistics.setStatisticsEnabled(previousStatistics);
        }
    }

    private static void reportInventoryBaseline(int cardinality,int repeat,String operation,long[] samples) {
        java.util.Arrays.sort(samples);
        // Nearest-rank quantiles; p99 at n=30 is the observed maximum.
        System.out.printf(java.util.Locale.ROOT,
                "PF03_BASELINE visible=%d repeat=%d operation=%s samples=%d p50Us=%d p95Us=%d p99Us=%d minUs=%d maxUs=%d%n",
                cardinality,repeat,operation,samples.length,
                samples[14]/1000,samples[28]/1000,samples[29]/1000,samples[0]/1000,samples[29]/1000);
    }

    @Test
    void filteredUuidPagesIntersectLiveScopesAndEscapeLiteralWildcardPrefixes() {
        UUID ownGroup = (UUID) manager.createNativeQuery(
                "SELECT group_id FROM devices WHERE id=:id")
                .setParameter("id", first).getSingleResult();
        UUID otherGroup = (UUID) manager.createNativeQuery(
                "SELECT group_id FROM devices WHERE id=:id")
                .setParameter("id", outsider).getSingleResult();

        var own = new DeviceDirectoryListQuery(
                ownGroup, "Synthetic", "device_id_asc");
        var firstPage = directory.list(null, 1, own);
        assertEquals(1, firstPage.items().size());
        assertTrue(firstPage.nextCursor() != null);
        var secondPage = directory.list(firstPage.nextCursor(), 1, own);
        assertEquals(1, secondPage.items().size());
        assertNull(secondPage.nextCursor());
        assertEquals(Set.of(first, second), Set.of(
                firstPage.items().getFirst().deviceId(),
                secondPage.items().getFirst().deviceId()));

        assertTrue(directory.list(null, 100,
                new DeviceDirectoryListQuery(otherGroup, null, "device_id_asc"))
                .items().isEmpty());
        assertTrue(directory.list(null, 100,
                new DeviceDirectoryListQuery(null, "Confidential", "device_id_asc"))
                .items().isEmpty());

        new TransactionTemplate(managerTx).executeWithoutResult(ignored ->
                insertDevice(ownGroup, "%Synthetic test", "active"));
        var literalWildcard = directory.list(null, 100,
                new DeviceDirectoryListQuery(ownGroup, "%S", "device_id_asc"));
        assertEquals(1, literalWildcard.items().size());
        assertEquals("%Synthetic test", literalWildcard.items().getFirst().label());

        login(otherAdmin);
        assertTrue(directory.list(null, 100, own).items().isEmpty());
    }

    @Test
    void disabledAdministratorLosesAllHealthScopeDespiteStalePrincipal() {
        assertEquals(2, directory.list(null, 100).items().size());
        new TransactionTemplate(managerTx).executeWithoutResult(ignored ->
                manager.createNativeQuery("""
                        UPDATE users SET disabled_at=clock_timestamp() WHERE id=:actor
                        """).setParameter("actor", scopedAdmin).executeUpdate());
        assertTrue(directory.list(null, 100).items().isEmpty());
        assertTrue(directory.find(first).isEmpty());
        assertTrue(directory.find(outsider).isEmpty());
    }
    /** Synthetic receipt-age fixtures only; never backdate a real owner heartbeat. */
    @Test
    void scopedHeartbeatReadTransitionsAndRecoveryAreServerTimed() {
        assertEquals("online", directory.find(first).orElseThrow().connectivityStatus());
        for (int age : new int[]{120, 400, 0, -60}) {
            new TransactionTemplate(managerTx).executeWithoutResult(ignored ->
                manager.createNativeQuery("""
                        UPDATE device_heartbeat_latest
                        SET received_at=clock_timestamp()-(:age * INTERVAL '1 second')
                        WHERE device_id=:device
                        """).setParameter("age", age).setParameter("device", first).executeUpdate());
            String expected = switch (age) {
                case 120 -> "stale";
                case 400 -> "offline";
                case 0 -> "online";
                default -> "unknown";
            };
            assertEquals(expected, directory.find(first).orElseThrow().connectivityStatus());
            assertEquals(expected, directory.list(null, 100).items().stream()
                    .filter(e -> e.deviceId().equals(first)).findFirst().orElseThrow().connectivityStatus());
            assertTrue(directory.find(outsider).isEmpty());
        }
    }

    @Test
    void monitoringOverviewCountsOnlyCurrentGroupsAndExcludesPendingFromOffline() {
        new TransactionTemplate(managerTx).executeWithoutResult(ignored -> {
            UUID group = (UUID) manager.createNativeQuery(
                    "SELECT group_id FROM devices WHERE id=:device")
                    .setParameter("device", first).getSingleResult();
            UUID stale = insertDevice(group, "Synthetic stale", "active");
            UUID old = insertDevice(group, "Synthetic offline", "active");
            insertDevice(group, "Synthetic never-seen", "active");
            UUID revoked = insertDevice(group, "Synthetic revoked", "revoked");
            insertDevice(group, "Synthetic retired", "retired");
            manager.createNativeQuery("""
                    UPDATE devices SET revoked_at=clock_timestamp() WHERE id=:device
                    """).setParameter("device", revoked).executeUpdate();
            for (UUID device : List.of(stale, old)) {
                manager.createNativeQuery("""
                        INSERT INTO device_heartbeat_latest(
                            device_id,received_at,agent_sent_at,agent_version,
                            agent_status,policy_version,capabilities_json,
                            queue_count,queue_bytes,dropped_count,integrity_degraded,
                            collection_errors_json)
                        VALUES(:device,
                            clock_timestamp() - CASE WHEN :is_stale
                                THEN INTERVAL '120 seconds'
                                ELSE INTERVAL '400 seconds' END,
                            clock_timestamp(),'0.1.0','running',1,
                            CAST('{}' AS jsonb),0,0,0,false,CAST('[]' AS jsonb))
                        """).setParameter("device", device)
                        .setParameter("is_stale", device.equals(stale)).executeUpdate();
            }
        });
        var rows = directory.list(null, 100).items();
        for (var row : rows) {
            String expected = switch (row.label()) {
                case "Synthetic stale" -> "stale";
                case "Synthetic offline", "Synthetic never-seen" -> "offline";
                case "Synthetic revoked" -> "revoked";
                case "Synthetic retired" -> "unknown";
                default -> row.deviceId().equals(first) ? "online" : "unknown";
            };
            assertEquals(expected, row.connectivityStatus());
            assertEquals(expected, directory.find(row.deviceId()).orElseThrow().connectivityStatus());
        }
        assertTrue(directory.find(outsider).isEmpty());
        var result = monitoring.overview();
        assertEquals(7L, result.total());
        assertEquals(1L, result.online());
        assertEquals(1L, result.stale());
        assertEquals(2L, result.offline());
        assertEquals(1L, result.pending());
        assertEquals(1L, result.revoked());
        assertEquals(1L, result.retired());
        assertTrue(result.asOf().isBefore(java.time.Instant.now().plusSeconds(10)));

        login(otherAdmin);
        var other = monitoring.overview();
        assertEquals(1L, other.total());
        assertEquals(0L, other.online());
        assertEquals(1L, other.offline());
    }

    @Test
    void monitoringOverviewDisablesAllCountsAfterCurrentGrantIsRemoved() {
        var initially = monitoring.overview();
        assertEquals(2L, initially.total());
        assertEquals(1L, initially.online());
        assertEquals(1L, initially.pending());
        new TransactionTemplate(managerTx).executeWithoutResult(ignored ->
                manager.createNativeQuery("""
                        DELETE FROM user_role_scopes WHERE user_id=:actor
                        """).setParameter("actor", scopedAdmin).executeUpdate());
        var removed = monitoring.overview();
        assertEquals(0L, removed.total());
        assertEquals(0L, removed.online());
        assertEquals(0L, removed.offline());
    }

}
