package com.lanveriq.server.events;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.zaxxer.hikari.HikariDataSource;
import com.zaxxer.hikari.metrics.IMetricsTracker;
import jakarta.persistence.EntityManager;
import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.List;
import java.util.UUID;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;
import java.util.function.Supplier;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.config.BeanPostProcessor;
import org.springframework.boot.test.context.TestConfiguration;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Import;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.testcontainers.service.connection.ServiceConnection;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.support.TransactionTemplate;
import org.testcontainers.junit.jupiter.Container;
import org.testcontainers.junit.jupiter.Testcontainers;
import org.testcontainers.postgresql.PostgreSQLContainer;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

/**
 * Opt-in ONLY: executes Flyway through V36 and the real JPA/Hibernate PostgreSQL
 * statements against an isolated synthetic Testcontainers PostgreSQL 18.7.
 * Not included in ./gradlew test or automatic CI integration execution.
 */
@Testcontainers
@Import(PostgreSqlEventIngestionIT.PoolTimingConfiguration.class)
@SpringBootTest(webEnvironment = SpringBootTest.WebEnvironment.NONE, properties = {
        "lanveriq.bootstrap.enabled=false",
        "lanveriq.console.auth.enabled=false",
        "lanveriq.agent.host-metrics.enabled=true",
        // Explicit disposable public-schema migration only; never raise the
        // application's default Flyway target or the owner's database.
        "spring.flyway.target=36"
})
class PostgreSqlEventIngestionIT {

    @Container
    @ServiceConnection
    static PostgreSQLContainer postgres = new PostgreSQLContainer("postgres:18.7")
            .withDatabaseName("lanveriq_synthetic")
            .withUsername("lanveriq_test")
            .withPassword("synthetic-test-only");

    @Autowired
    private DeviceEventIngestionService ingestion;

    @Autowired
    private DeviceHeartbeatService heartbeats;

    @Autowired
    private EntityManager entityManager;

    @Autowired
    private PlatformTransactionManager transactionManager;

    @Autowired
    private JsonMapper mapper;

    @Autowired
    private javax.sql.DataSource dataSource;

    // A transaction is synchronous on its burst worker. Capture only the
    // Hikari callbacks during that one service call, never setup/teardown,
    // other threads, or connection IDs. No production metrics configuration.
    private static final ThreadLocal<PoolTiming> POOL_TIMING = new ThreadLocal<>();

    @TestConfiguration(proxyBeanMethods = false)
    static class PoolTimingConfiguration {
        @Bean
        static BeanPostProcessor isolatedPoolTracker() {
            return new BeanPostProcessor() {
                @Override
                public Object postProcessBeforeInitialization(Object bean, String beanName) {
                    if (bean instanceof HikariDataSource hikari) {
                        // Never replace an existing tracker or a running pool.
                        if (hikari.getHikariPoolMXBean() != null
                                || hikari.getMetricRegistry() != null
                                || hikari.getMetricsTrackerFactory() != null) {
                            throw new IllegalStateException("EQ02 isolated pool tracker requires an unstarted, uninstrumented pool");
                        }
                        hikari.setMetricsTrackerFactory((poolName, poolStats) -> new IMetricsTracker() {
                            @Override
                            public void recordConnectionAcquiredNanos(long elapsedAcquiredNanos) {
                                var timing = POOL_TIMING.get();
                                if (timing != null) {
                                    timing.acquired++;
                                    timing.acquireNanos += elapsedAcquiredNanos;
                                }
                            }

                            @Override
                            public void recordConnectionUsageMillis(long elapsedBorrowedMillis) {
                                var timing = POOL_TIMING.get();
                                if (timing != null) {
                                    timing.returned++;
                                    timing.usageMillis += elapsedBorrowedMillis;
                                }
                            }

                            @Override
                            public void recordConnectionTimeout() {
                                var timing = POOL_TIMING.get();
                                if (timing != null) timing.timeouts++;
                            }
                        });
                    }
                    return bean;
                }
            };
        }
    }

    private static final class PoolTiming {
        private long acquired;
        private long returned;
        private long acquireNanos;
        private long usageMillis;
        private long timeouts;
    }

    private record MeasuredOperation<T>(T result, long wallNanos, PoolTiming pool) {}

    private static <T> MeasuredOperation<T> measurePoolOperation(Supplier<T> operation) {
        assertTrue(POOL_TIMING.get() == null, "nested pool measurement");
        var timing = new PoolTiming();
        POOL_TIMING.set(timing);
        long begin = System.nanoTime();
        try {
            T result = operation.get();
            long elapsed = System.nanoTime() - begin;
            assertTrue(timing.acquired > 0, "missing Hikari acquisition callback");
            assertEquals(timing.acquired, timing.returned, "unpaired checkout/return");
            assertEquals(0L, timing.timeouts, "Hikari timeout");
            assertTrue(timing.acquireNanos >= 0 && timing.usageMillis >= 0);
            return new MeasuredOperation<>(result, elapsed, timing);
        } finally {
            POOL_TIMING.remove();
        }
    }

    private UUID deviceId;
    private VerifiedDeviceCertificate credential;

    @BeforeEach
    void provisionIsolatedSyntheticActiveDevice() {
        credential = provisionSyntheticCredential();
        deviceId = credential.deviceId();
    }

    private VerifiedDeviceCertificate provisionSyntheticCredential() {
        var tx = new TransactionTemplate(transactionManager);
        return tx.execute(ignored -> {
            var groupId = (UUID) entityManager.createNativeQuery("""
                    INSERT INTO device_groups(name) VALUES(:name) RETURNING id
                    """)
                    .setParameter("name", "synthetic-" + UUID.randomUUID())
                    .getSingleResult();
            UUID id = (UUID) entityManager.createNativeQuery("""
                    INSERT INTO devices(group_id,enrollment_state)
                    VALUES(:group_id,'active') RETURNING id
                    """)
                    .setParameter("group_id", groupId)
                    .getSingleResult();
            String fingerprint = UUID.randomUUID().toString().replace("-", "").repeat(2);
            entityManager.createNativeQuery("""
                    INSERT INTO device_credentials(
                        device_id,client_cert_sha256_fingerprint,issuer_id,
                        serial_number,csr_spki_digest,status,issued_at,expires_at)
                    VALUES (:device_id,:fingerprint,'synthetic-offline-ca',
                        :serial,:spki,'active',
                        CURRENT_TIMESTAMP - INTERVAL '2 hours',
                        CURRENT_TIMESTAMP + INTERVAL '2 hours')
                    """)
                    .setParameter("device_id", id)
                    .setParameter("fingerprint", fingerprint)
                    .setParameter("serial", UUID.randomUUID().toString())
                    .setParameter("spki", "b".repeat(64))
                    .executeUpdate();
            return new VerifiedDeviceCertificate(id, fingerprint);
        });
    }

    private DeviceEventBatch.Event event(UUID id, long sequence, String start) {
        JsonNode payload = mapper.readTree("""
                {"affected_source":"agent_transport",
                 "reason":"quota_exceeded",
                 "range_start":"%s",
                 "range_end":"2026-10-30T09:00:00Z"}
                """.formatted(start));
        return new DeviceEventBatch.Event(id, sequence, 1, "agent_transport",
                "collection_gap", 1, "2026-10-30T09:00:00Z", payload);
    }

    private DeviceEventBatch request(DeviceEventBatch.Event... events) {
        return new DeviceEventBatch(1, UUID.randomUUID(), deviceId, List.of(events));
    }

    private long deviceEventCount() {
        return ((Number) entityManager.createNativeQuery("""
                SELECT COUNT(*) FROM endpoint_events WHERE device_id=:device_id
                """)
                .setParameter("device_id", deviceId)
                .getSingleResult()).longValue();
    }

    /**
     * EQ-02 comparable diagnostic: actual service transactions on disposable PG18,
     * one caller, fixed batch sizes, no HTTP/TLS or capacity claim.
     * Three rounds of ten measured append/replay pairs per size; p95/p99 at
     * n=10 are the observed maximum. Correctness and SQL counts are hard gates,
     * timings are observations only. Do not enable statistics in product config.
     */
    @Test
    @org.junit.jupiter.api.Timeout(120)
    void eventBatchStatementBaselineKeepsExactAckAndReplay() {
        var statistics = entityManager.getEntityManagerFactory()
                .unwrap(org.hibernate.SessionFactory.class).getStatistics();
        boolean previous = statistics.isStatisticsEnabled();
        long nextSequence = 1;
        try {
            statistics.setStatisticsEnabled(true);
            for (int size : new int[]{1, 10, 100}) {
                for (int round = 0; round <= 3; round++) {
                    int samples = round == 0 ? 1 : 10;
                    long[] append = new long[samples];
                    long[] replay = new long[samples];
                    for (int sample = 0; sample < samples; sample++) {
                        var events = new DeviceEventBatch.Event[size];
                        var expected = new java.util.ArrayList<Long>(size);
                        for (int index = 0; index < size; index++) {
                            long sequence = nextSequence++;
                            expected.add(sequence);
                            events[index] = event(UUID.randomUUID(), sequence,
                                    "2026-10-30T08:00:00Z");
                        }
                        var batch = request(events);
                        for (int attempt = 0; attempt < 2; attempt++) {
                            long before = statistics.getPrepareStatementCount();
                            long start = System.nanoTime();
                            var ack = ingestion.ingest(credential, deviceId, batch);
                            long elapsed = System.nanoTime() - start;
                            assertEquals(expected, ack.acceptedSequences());
                            // Two authorization locks, one batch INSERT and
                            // one set-based verification SELECT at every size.
                            assertEquals(4L,
                                    statistics.getPrepareStatementCount() - before);
                            (attempt == 0 ? append : replay)[sample] = elapsed;
                        }
                        assertEquals(nextSequence - 1, deviceEventCount(),
                                "replay must not add rows or omit accepted sequences");
                    }
                    if (round != 0) {
                        reportEventBatchBaseline(size, round, "append", append);
                        reportEventBatchBaseline(size, round, "replay", replay);
                    }
                }
            }
        } finally {
            statistics.setStatisticsEnabled(previous);
        }
    }

    private static void reportEventBatchBaseline(int size, int round, String operation,
                                                 long[] samples) {
        java.util.Arrays.sort(samples);
        int last = samples.length - 1;
        System.out.printf(java.util.Locale.ROOT,
                "EQ02_EVENT_SET_VERIFY batch=%d round=%d operation=%s samples=%d statementsPerBatch=%d p50Us=%d p95Us=%d p99Us=%d minUs=%d maxUs=%d errors=0%n",
                size, round, operation, samples.length, 4,
                samples[(samples.length - 1) / 2] / 1000,
                samples[(int) Math.ceil(samples.length * 0.95) - 1] / 1000,
                samples[(int) Math.ceil(samples.length * 0.99) - 1] / 1000,
                samples[0] / 1000, samples[last] / 1000);
    }

    @Test
    void mixedFullBatchReplayAndAppendRejectsLateConflictAndRecovers() {
        var full = new DeviceEventBatch.Event[100];
        var replay = new DeviceEventBatch.Event[50];
        for (int i = 0; i < full.length; i++) {
            full[i] = event(UUID.randomUUID(), i + 1L, "2026-10-30T08:00:00Z");
            if (i % 2 == 1) {
                replay[i / 2] = full[i];
            }
        }
        ingestion.ingest(credential, deviceId, request(replay));
        var expected = java.util.stream.LongStream.rangeClosed(1, 100).boxed().toList();
        assertEquals(expected, ingestion.ingest(credential, deviceId, request(full))
                .acceptedSequences());
        assertEquals(100L, deviceEventCount());

        var tail = new DeviceEventBatch.Event[100];
        for (int i = 0; i < tail.length; i++) {
            tail[i] = event(UUID.randomUUID(), i + 101L, "2026-10-30T08:00:00Z");
        }
        var committed = tail[99];
        ingestion.ingest(credential, deviceId, request(committed));
        tail[99] = event(committed.eventId(), committed.deviceSequence(),
                "2026-10-30T08:01:00Z");
        var rejection = assertThrows(DeviceBatchRejection.class,
                () -> ingestion.ingest(credential, deviceId, request(tail)));
        assertEquals(DeviceBatchRejection.Reason.SEQUENCE_CONFLICT, rejection.reason());
        assertEquals(101L, deviceEventCount());

        tail[99] = committed;
        var expectedTail = java.util.stream.LongStream.rangeClosed(101, 200).boxed().toList();
        assertEquals(expectedTail, ingestion.ingest(credential, deviceId, request(tail))
                .acceptedSequences());
        assertEquals(expectedTail, ingestion.ingest(credential, deviceId, request(tail))
                .acceptedSequences());
        assertEquals(200L, deviceEventCount());
    }

    /**
     * EQ-02 B admission calibration: one bounded concurrent burst per size.
     * Distinct disposable DB identities, not actual registration or mTLS.
     * One heartbeat, append and identical replay per device; no load loop.
     * Measure service/transaction time (including any pool wait), not HTTP.
     */
    @Test
    @org.junit.jupiter.api.Timeout(120)
    void independentDeviceBurstsKeepExactAckAndExposePoolAndPlan() throws Exception {
        UUID planDevice = null;
        for (int devices : new int[]{4, 16, 32}) {
            planDevice = runDeviceBurst(devices, 0);
        }
        // Explain the actual product statement with real committed rows and
        // current disposable table statistics. Never force a planner choice.
        new TransactionTemplate(transactionManager).executeWithoutResult(ignored ->
                entityManager.createNativeQuery("ANALYZE endpoint_events").executeUpdate());
        for (int size : new int[]{1, 10, 100}) {
            String json = (String) entityManager.createNativeQuery("""
                    SELECT CAST(jsonb_agg(to_jsonb(e) ORDER BY e.device_sequence) AS text)
                    FROM (SELECT device_sequence,event_id,schema_version,source,event_type,
                                 occurred_at,policy_version,payload_json,TRIM(content_digest) AS content_digest
                          FROM endpoint_events WHERE device_id=:device
                          ORDER BY device_sequence LIMIT :size) AS e
                    """).setParameter("device", planDevice).setParameter("size", size).getSingleResult();
            List<?> plan = entityManager.createNativeQuery(
                            "EXPLAIN (ANALYZE, BUFFERS, TIMING OFF, SUMMARY ON) "
                                    + JpaEventIngestionRepository.VERIFY_BATCH_SQL)
                    .setParameter("device_id", planDevice)
                    .setParameter("events_json", json).getResultList();
            assertTrue(plan.stream().anyMatch(line -> line.toString().contains("Execution Time:")));
            // Retain numeric plan evidence/index names, not synthetic identifiers.
            for (Object row : plan) {
                String line = row.toString().replaceAll(
                        "(?i)[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", "<uuid>")
                        .replaceAll("(?i)[0-9a-f]{64}", "<digest>");
                System.out.printf(java.util.Locale.ROOT,
                        "EQ02_PG_VERIFY_PLAN batch=%d %s%n", size, line);
            }
        }
    }

    // Reuse the verified burst and exact correctness assertions for both the
    // original baseline and bounded same-run pool comparison. No product path.
    private UUID runDeviceBurst(int devices, int comparisonRound) throws Exception {
        var hikari = dataSource.unwrap(HikariDataSource.class);
        var pool = hikari.getHikariPoolMXBean();
        assertTrue(pool != null);
        var inputs = new java.util.ArrayList<CalibrationInput>(devices);
        for (int d = 0; d < devices; d++) {
            var identity = provisionSyntheticCredential();
            var events = new java.util.ArrayList<DeviceEventBatch.Event>(100);
            for (int seq = 1; seq <= 100; seq++) {
                events.add(event(UUID.randomUUID(), seq, "2026-10-30T08:00:00Z"));
            }
            inputs.add(new CalibrationInput(identity,
                    new DeviceEventBatch(1, UUID.randomUUID(), identity.deviceId(),
                            List.copyOf(events)), UUID.randomUUID()));
        }
        var expected = java.util.stream.LongStream.rangeClosed(1, 100).boxed().toList();
        String lsn = (String) entityManager.createNativeQuery(
                "SELECT CAST(pg_current_wal_lsn() AS text)").getSingleResult();
        long bytesBefore = eventRelationBytes();
        var ready = new CountDownLatch(devices);
        var start = new CountDownLatch(1);
        var activePeak = new java.util.concurrent.atomic.AtomicInteger();
        var pendingPeak = new java.util.concurrent.atomic.AtomicInteger();
        var observations = new java.util.concurrent.atomic.AtomicInteger();
        var workers = Executors.newFixedThreadPool(devices);
        var observer = Executors.newSingleThreadScheduledExecutor();
        var samples = new java.util.ArrayList<List<MeasuredOperation<?>>>(devices);
        long elapsed;
        assertEquals(0, pool.getActiveConnections(), "isolated pool must be idle before burst");
        assertEquals(0, pool.getThreadsAwaitingConnection());
        try {
            var futures = new java.util.ArrayList<java.util.concurrent.Future<List<MeasuredOperation<?>>>>(devices);
            for (var input : inputs) {
                futures.add(workers.submit(() -> {
                    ready.countDown();
                    assertTrue(start.await(15, TimeUnit.SECONDS));
                    var identity = input.identity();
                    UUID id = identity.deviceId();
                    var heartbeat = new DeviceHeartbeat(1, id, Instant.now().toString(),
                            "0.1.0", 1, "running", java.util.Map.of(), 0, 0,
                            null, null, 0, false, List.of(), input.requestId());
                    var heartbeatResult = measurePoolOperation(
                            () -> heartbeats.ingest(identity, id, heartbeat));
                    assertEquals(input.requestId(), heartbeatResult.result().requestId());
                    assertTrue(heartbeatResult.result().serverTime() != null);
                    var appendResult = measurePoolOperation(
                            () -> ingestion.ingest(identity, id, input.batch()));
                    assertEquals(expected, appendResult.result().acceptedSequences());
                    var replayResult = measurePoolOperation(
                            () -> ingestion.ingest(identity, id, input.batch()));
                    assertEquals(expected, replayResult.result().acceptedSequences());
                    return List.<MeasuredOperation<?>>of(heartbeatResult, appendResult, replayResult);
                }));
            }
            assertTrue(ready.await(10, TimeUnit.SECONDS));
            observer.scheduleAtFixedRate(() -> {
                activePeak.accumulateAndGet(pool.getActiveConnections(), Math::max);
                pendingPeak.accumulateAndGet(pool.getThreadsAwaitingConnection(), Math::max);
                observations.incrementAndGet();
            }, 0, 10, TimeUnit.MILLISECONDS);
            long begin = System.nanoTime();
            long deadline = begin + TimeUnit.SECONDS.toNanos(30);
            start.countDown();
            for (var future : futures) {
                samples.add(future.get(Math.max(1L, deadline - System.nanoTime()),
                        TimeUnit.NANOSECONDS));
            }
            elapsed = System.nanoTime() - begin;
        } finally {
            start.countDown();
            observer.shutdownNow();
            workers.shutdownNow();
            assertTrue(observer.awaitTermination(5, TimeUnit.SECONDS));
            assertTrue(workers.awaitTermination(5, TimeUnit.SECONDS));
        }
        assertTrue(observations.get() > 0);
        assertEquals(0, pool.getActiveConnections(), "connections must return after burst");
        assertEquals(0, pool.getThreadsAwaitingConnection());
        long walBytes = ((Number) entityManager.createNativeQuery("""
                SELECT pg_wal_lsn_diff(pg_current_wal_lsn(), CAST(:before AS pg_lsn))
                """).setParameter("before", lsn).getSingleResult()).longValue();
        long relationDelta = eventRelationBytes() - bytesBefore;
        for (var input : inputs) {
            UUID id = input.identity().deviceId();
            List<?> stored = entityManager.createNativeQuery("""
                    SELECT device_sequence,event_id FROM endpoint_events
                    WHERE device_id=:device ORDER BY device_sequence
                    """).setParameter("device", id).getResultList();
            assertEquals(100, stored.size());
            for (int i = 0; i < stored.size(); i++) {
                Object[] row = (Object[]) stored.get(i);
                assertEquals(i + 1L, ((Number) row[0]).longValue());
                assertEquals(input.batch().events().get(i).eventId(), row[1]);
            }
            assertEquals(List.of(input.requestId()), entityManager.createNativeQuery("""
                    SELECT request_id FROM device_heartbeat_request_ids
                    WHERE device_id=:device
                    """).setParameter("device", id).getResultList());
            assertEquals(1L, ((Number) entityManager.createNativeQuery("""
                    SELECT COUNT(*) FROM device_heartbeat_latest WHERE device_id=:device
                    """).setParameter("device", id).getSingleResult()).longValue());
        }
        String[] operations = {"heartbeat", "append100", "replay100"};
        for (int op = 0; op < operations.length; op++) {
            final int column = op;
            long[] times = samples.stream().mapToLong(v -> v.get(column).wallNanos()).sorted().toArray();
            long[] acquire = samples.stream().mapToLong(v -> v.get(column).pool().acquireNanos).sorted().toArray();
            long[] usage = samples.stream().mapToLong(v -> v.get(column).pool().usageMillis).sorted().toArray();
            long acquired = samples.stream().mapToLong(v -> v.get(column).pool().acquired).sum();
            long returned = samples.stream().mapToLong(v -> v.get(column).pool().returned).sum();
            assertEquals(devices, times.length);
            assertEquals(acquired, returned);
            assertTrue(acquired >= devices);
            System.out.printf(java.util.Locale.ROOT,
                    "%s devices=%d operation=%s samples=%d checkouts=%d returns=%d acquireP50Us=%d acquireP95Us=%d acquireP99Us=%d usageP50Ms=%d usageP95Ms=%d usageP99Ms=%d timeouts=0%n",
                    burstMarker("POOL_TIMING", comparisonRound, hikari.getMaximumPoolSize()),
                    devices, operations[op], times.length, acquired, returned,
                    acquire[(int) Math.ceil(acquire.length * .50) - 1] / 1000,
                    acquire[(int) Math.ceil(acquire.length * .95) - 1] / 1000,
                    acquire[(int) Math.ceil(acquire.length * .99) - 1] / 1000,
                    usage[(int) Math.ceil(usage.length * .50) - 1],
                    usage[(int) Math.ceil(usage.length * .95) - 1],
                    usage[(int) Math.ceil(usage.length * .99) - 1]);
            System.out.printf(java.util.Locale.ROOT,
                    "%s devices=%d operation=%s samples=%d p50Us=%d p95Us=%d p99Us=%d errors=0%n",
                    burstMarker("BURST", comparisonRound, hikari.getMaximumPoolSize()),
                    devices, operations[op], times.length,
                    times[(int) Math.ceil(times.length * .50) - 1] / 1000,
                    times[(int) Math.ceil(times.length * .95) - 1] / 1000,
                    times[(int) Math.ceil(times.length * .99) - 1] / 1000);
        }
        System.out.printf(java.util.Locale.ROOT,
                "%s devices=%d elapsedUs=%d poolMax=%d sampledActivePeak=%d sampledPendingPeak=%d poolSamples=%d eventRelationDeltaBytes=%d databaseWalDeltaBytes=%d exactEventRows=%d exactHeartbeatReceipts=%d%n",
                burstMarker("BURST_RESOURCES", comparisonRound, hikari.getMaximumPoolSize()),
                devices, elapsed / 1000, hikari.getMaximumPoolSize(), activePeak.get(),
                pendingPeak.get(), observations.get(), relationDelta, walBytes,
                devices * 100, devices);
        return inputs.getLast().identity().deviceId();
    }

    private static String burstMarker(String metric, int round, int poolSize) {
        if (round == 0) return "EQ02_PG_" + metric;
        return "EQ02_PG_AB_" + metric + " round=" + round + " comparisonPool=" + poolSize;
    }

    /**
     * EQ02-C: compare one bounded alternative, 10 vs 16 connections, only in
     * this disposable PG18 context. Same 32 callers and exact operations.
     * Alternate order and prewarm each arm; no production pool-size decision.
     */
    @Test
    @org.junit.jupiter.api.Timeout(120)
    void compareBoundedPoolSizesWithSameDeviceBurst() throws Exception {
        var hikari = dataSource.unwrap(HikariDataSource.class);
        var pool = hikari.getHikariPoolMXBean();
        assertTrue(pool != null);
        int originalMaximum = hikari.getMaximumPoolSize();
        int originalMinimum = hikari.getMinimumIdle();
        assertEquals(10, originalMaximum, "comparison requires frozen ten-connection baseline");
        try {
            for (int round = 1; round <= 3; round++) {
                int[] order = round % 2 == 1 ? new int[]{10, 16} : new int[]{16, 10};
                for (int size : order) {
                    prepareComparisonPool(hikari, size);
                    System.out.printf(java.util.Locale.ROOT,
                            "EQ02_PG_AB_PREWARM round=%d comparisonPool=%d idle=%d total=%d%n",
                            round, size, pool.getIdleConnections(), pool.getTotalConnections());
                    runDeviceBurst(32, round);
                }
            }
        } finally {
            // Restore both original limits even if the measured arm fails.
            // All connections and fixtures belong to disposable Testcontainers.
            try {
                prepareComparisonPool(hikari, originalMaximum);
            } finally {
                hikari.setMaximumPoolSize(originalMaximum);
                hikari.setMinimumIdle(originalMinimum);
            }
        }
        assertEquals(originalMaximum, hikari.getMaximumPoolSize());
        assertEquals(originalMinimum, hikari.getMinimumIdle());
        assertEquals(0, pool.getActiveConnections());
        assertEquals(0, pool.getThreadsAwaitingConnection());
        System.out.printf(java.util.Locale.ROOT,
                "EQ02_PG_AB_RESTORED max=%d min=%d active=%d pending=%d%n",
                originalMaximum, originalMinimum, pool.getActiveConnections(),
                pool.getThreadsAwaitingConnection());
    }

    private static void prepareComparisonPool(HikariDataSource hikari, int size) throws Exception {
        var pool = hikari.getHikariPoolMXBean();
        assertTrue(pool != null);
        assertEquals(0, pool.getActiveConnections());
        assertEquals(0, pool.getThreadsAwaitingConnection());
        // Retire only idle connections, avoid carrying warm sessions between
        // arms, then borrow every connection before any timed device operation.
        hikari.setMinimumIdle(0);
        pool.softEvictConnections();
        long deadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(5);
        while (pool.getTotalConnections() != 0 && System.nanoTime() < deadline) {
            TimeUnit.MILLISECONDS.sleep(20);
        }
        assertEquals(0, pool.getTotalConnections(), "comparison pool did not retire idle sessions");
        hikari.setMaximumPoolSize(size);
        var held = new java.util.ArrayList<java.sql.Connection>(size);
        try {
            for (int i = 0; i < size; i++) {
                var connection = hikari.getConnection();
                held.add(connection);
                assertTrue(connection.isValid(2), "comparison connection validation failed");
            }
            assertEquals(size, pool.getActiveConnections());
            assertEquals(size, pool.getTotalConnections());
        } finally {
            java.sql.SQLException closeFailure = null;
            for (var connection : held) {
                try {
                    connection.close();
                } catch (java.sql.SQLException failure) {
                    if (closeFailure == null) closeFailure = failure;
                    else closeFailure.addSuppressed(failure);
                }
            }
            if (closeFailure != null) throw closeFailure;
        }
        assertEquals(size, pool.getIdleConnections());
        assertEquals(size, pool.getTotalConnections());
        assertEquals(0, pool.getActiveConnections());
        assertEquals(0, pool.getThreadsAwaitingConnection());
    }

    private record CalibrationInput(VerifiedDeviceCertificate identity, DeviceEventBatch batch,
                                    UUID requestId) {}

    private long eventRelationBytes() {
        return ((Number) entityManager.createNativeQuery(
                "SELECT pg_total_relation_size('endpoint_events')").getSingleResult()).longValue();
    }

    /**
     * EQ-02 history-growth comparison. The previous production query
     * (591d3749) is an immutable comparison fixture, never a runtime path.
     * Both variants use the same connection pool, rows and JSON parameter.
     * Three alternating rounds of 10 samples per variant and batch size.
     */
    @Test
    @org.junit.jupiter.api.Timeout(120)
    void verificationWorkIsComparedAtSparseAndLongDeviceHistory() {
        String previousJoin = """
                SELECT COUNT(*)
                FROM jsonb_to_recordset(CAST(:events_json AS jsonb)) AS e (
                    device_sequence bigint, event_id uuid, content_digest text
                )
                JOIN endpoint_events AS stored
                  ON stored.device_id = :device_id
                 AND stored.device_sequence = e.device_sequence
                 AND stored.event_id = e.event_id
                 AND TRIM(stored.content_digest) = e.content_digest
                """;
        long next = 1;
        var expected = new java.util.ArrayList<Long>(100);
        for (int history : new int[]{100, 10_000}) {
            while (next <= history) {
                var batch = new DeviceEventBatch.Event[100];
                expected.clear();
                for (int i = 0; i < batch.length; i++) {
                    long seq = next++;
                    batch[i] = event(UUID.randomUUID(), seq, "2026-10-30T08:00:00Z");
                    expected.add(seq);
                }
                assertEquals(expected, ingestion.ingest(credential, deviceId, request(batch))
                        .acceptedSequences());
            }
            assertEquals((long) history, deviceEventCount());
            new TransactionTemplate(transactionManager).executeWithoutResult(ignored ->
                    entityManager.createNativeQuery("ANALYZE endpoint_events").executeUpdate());
            for (int size : new int[]{1, 10, 100}) {
                // Sparse keys span the device's history; do not assume contiguous
                // sequence numbers or accidentally benchmark only the newest rows.
                String json = (String) entityManager.createNativeQuery("""
                        SELECT CAST(jsonb_agg(to_jsonb(e) ORDER BY e.device_sequence) AS text)
                        FROM (SELECT device_sequence,event_id,schema_version,source,event_type,
                                     occurred_at,policy_version,payload_json,TRIM(content_digest) AS content_digest
                              FROM endpoint_events WHERE device_id=:device
                                AND MOD(device_sequence - 1, :stride) = 0
                              ORDER BY device_sequence LIMIT :size) AS e
                        """).setParameter("device", deviceId)
                        .setParameter("stride", (long) history / size)
                        .setParameter("size", size).getSingleResult();
                String[] queries = {previousJoin, JpaEventIngestionRepository.VERIFY_BATCH_SQL};
                String[] labels = {"previous_join", "candidate_scalar"};
                for (int variant = 0; variant < 2; variant++) {
                    assertEquals((long) size, verificationCount(queries[variant], json));
                    List<?> plan = entityManager.createNativeQuery(
                                    "EXPLAIN (ANALYZE, BUFFERS, TIMING OFF, SUMMARY ON) "
                                            + queries[variant])
                            .setParameter("device_id", deviceId)
                            .setParameter("events_json", json).getResultList();
                    assertTrue(plan.stream().anyMatch(line -> line.toString().contains("Execution Time:")));
                    for (Object row : plan) {
                        String line = row.toString().replaceAll(
                                "(?i)[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", "<uuid>")
                                .replaceAll("(?i)[0-9a-f]{64}", "<digest>");
                        System.out.printf(java.util.Locale.ROOT,
                                "EQ02_HISTORY_PLAN history=%d batch=%d variant=%s %s%n",
                                history, size, labels[variant], line);
                    }
                }
                for (int round = 1; round <= 3; round++) {
                    long[][] times = new long[2][10];
                    for (int sample = 0; sample < 10; sample++) {
                        // Interleave variants and reverse order to reduce warm-cache bias.
                        int first = (round + sample) % 2;
                        for (int turn = 0; turn < 2; turn++) {
                            int variant = (first + turn) % 2;
                            long begin = System.nanoTime();
                            long matched = verificationCount(queries[variant], json);
                            times[variant][sample] = System.nanoTime() - begin;
                            assertEquals((long) size, matched);
                        }
                    }
                    for (int variant = 0; variant < 2; variant++) {
                        java.util.Arrays.sort(times[variant]);
                        System.out.printf(java.util.Locale.ROOT,
                                "EQ02_HISTORY_RESULT history=%d batch=%d variant=%s round=%d samples=10 p50Us=%d p95Us=%d p99Us=%d errors=0%n",
                                history, size, labels[variant], round, times[variant][4] / 1000,
                                times[variant][9] / 1000, times[variant][9] / 1000);
                    }
                }
            }
        }
        // An old sparse replay is still acknowledged by the actual service.
        // Reconstruct the unchanged public event fields from committed rows,
        // then test a late mismatch in a batch that also has a new insert.
        List<?> stored = entityManager.createNativeQuery("""
                SELECT device_sequence,event_id FROM endpoint_events
                WHERE device_id=:device AND device_sequence IN (1,5001,10000)
                ORDER BY device_sequence
                """).setParameter("device", deviceId).getResultList();
        assertEquals(3, stored.size());
        var replay = new DeviceEventBatch.Event[3];
        for (int i = 0; i < stored.size(); i++) {
            Object[] row = (Object[]) stored.get(i);
            replay[i] = event((UUID) row[1], ((Number) row[0]).longValue(),
                    "2026-10-30T08:00:00Z");
        }
        assertEquals(List.of(1L, 5001L, 10000L),
                ingestion.ingest(credential, deviceId, request(replay)).acceptedSequences());
        var newEvent = event(UUID.randomUUID(), 10001, "2026-10-30T08:00:00Z");
        var wrong = event(replay[2].eventId(), 10002, "2026-10-30T08:00:00Z");
        var rejected = assertThrows(DeviceBatchRejection.class, () ->
                ingestion.ingest(credential, deviceId, request(newEvent, wrong)));
        assertEquals(DeviceBatchRejection.Reason.SEQUENCE_CONFLICT, rejected.reason());
        assertEquals(10_000L, deviceEventCount());
        assertEquals(List.of(10001L), ingestion.ingest(credential, deviceId, request(newEvent))
                .acceptedSequences());
        assertEquals(10_001L, deviceEventCount());
    }

    private long verificationCount(String query, String json) {
        return ((Number) entityManager.createNativeQuery(query)
                .setParameter("device_id", deviceId)
                .setParameter("events_json", json).getSingleResult()).longValue();
    }

    @Test
    void postgres18ExecutesAllEightFlywayMigrationsAndNativeUuidv7() {
        int serverVersion = Integer.parseInt((String) entityManager
                .createNativeQuery("SHOW server_version_num").getSingleResult());
        assertEquals(180007, serverVersion, "The tested server must be PostgreSQL 18.7");
        long count = ((Number) entityManager.createNativeQuery("""
                SELECT COUNT(*) FROM flyway_schema_history
                WHERE success AND version IN ('1','2','3','4','5','6','7','8')
                """).getSingleResult()).longValue();
        assertEquals(8, count);
        long uniqueConstraints = ((Number) entityManager.createNativeQuery("""
                SELECT COUNT(*) FROM pg_constraint
                WHERE conrelid = 'endpoint_events'::regclass
                  AND contype = 'u'
                  AND conname IN ('endpoint_events_device_sequence_unique',
                                  'endpoint_events_device_event_id_unique')
                """).getSingleResult()).longValue();
        assertEquals(2L, uniqueConstraints, "Both device-scoped identities must be unique");
        long immutableTriggers = ((Number) entityManager.createNativeQuery("""
                SELECT COUNT(*) FROM pg_trigger
                WHERE tgrelid = 'endpoint_events'::regclass
                  AND tgname = 'endpoint_events_immutable'
                  AND NOT tgisinternal
                """).getSingleResult()).longValue();
        assertEquals(1L, immutableTriggers, "Canonical event mutation must be blocked");
        assertEquals(7, ((Number) entityManager.createNativeQuery("""
                SELECT uuid_extract_version(id) FROM devices WHERE id=:id
                """).setParameter("id", deviceId).getSingleResult()).intValue());
        assertEquals(0, deviceEventCount());
    }

    @Test
    void authenticatedHeartbeatStoresLatestServerReceivedStatusWithoutInventingCoverage() {
        var request = new DeviceHeartbeat(1, deviceId, "2026-10-30T09:00:00Z",
                "0.1.0", 1, "running",
                java.util.Map.of("hardware_inventory", "not_collected"),
                2, 512, "2026-10-30T08:58:00Z", null, 0, false,
                java.util.List.of("transport_backoff"), UUID.randomUUID());
        var receipt = heartbeats.ingest(credential, deviceId, request);
        assertTrue(receipt.serverTime() != null);
        Object[] saved = (Object[]) entityManager.createNativeQuery("""
                SELECT h.agent_status, h.queue_count,
                       h.capabilities_json ->> 'hardware_inventory',
                       h.received_at > h.agent_sent_at,
                       d.last_seen_at IS NOT NULL,
                       pg_typeof(h.capabilities_json)::text,
                       h.collection_errors_json ->> 0
                FROM device_heartbeat_latest h
                JOIN devices d ON d.id=h.device_id
                WHERE h.device_id=:device
                """).setParameter("device", deviceId).getSingleResult();
        assertEquals("running", saved[0]);
        assertEquals(2L, ((Number) saved[1]).longValue());
        assertEquals("not_collected", saved[2]);
        assertTrue((Boolean) saved[3]);
        assertTrue((Boolean) saved[4]);
        assertEquals("jsonb", saved[5]);
        assertEquals("transport_backoff", saved[6]);

        var updated = new DeviceHeartbeat(1, deviceId, "2026-10-30T09:01:00Z",
                "0.1.0", 1, "degraded", java.util.Map.of("hardware_inventory", "unsupported"),
                0, 0, null, null, 1, true, java.util.List.of("database_corrupt"), UUID.randomUUID());
        heartbeats.ingest(credential, deviceId, updated);
        Object[] latest = (Object[]) entityManager.createNativeQuery("""
                SELECT agent_status, dropped_count,
                       capabilities_json ->> 'hardware_inventory'
                FROM device_heartbeat_latest WHERE device_id=:device
                """).setParameter("device", deviceId).getSingleResult();
        assertEquals("degraded", latest[0]);
        assertEquals(1L, ((Number) latest[1]).longValue());
        assertEquals("unsupported", latest[2]);
        assertEquals(1L, ((Number) entityManager.createNativeQuery("""
                SELECT COUNT(*) FROM device_heartbeat_latest WHERE device_id=:device
                """).setParameter("device", deviceId).getSingleResult()).longValue());
    }

    private DeviceHeartbeat metricHeartbeat(Instant sent, Instant sampled, int cpu) {
        return new DeviceHeartbeat(1, deviceId, sent.toString(), "0.1.0", 1,
                "running", java.util.Map.of(), 0, 0, null, null, 0, false,
                List.of(), UUID.randomUUID(), mapper.readTree("""
                        {"sampled_at":"%s","cpu_usage_percent":%d,"memory_used_bytes":4096}
                        """.formatted(sampled, cpu)));
    }

    private Object[] metricRow() {
        return (Object[]) entityManager.createNativeQuery("""
                SELECT sampled_at::text, received_at::text, cpu_usage_percent,
                       memory_used_bytes, uptime_seconds
                FROM device_host_metrics_latest WHERE device_id=:device
                """).setParameter("device", deviceId).getSingleResult();
    }

    @Test
    void hostMetricsAreLatestOnlyRateLimitedAndIndependentOfHeartbeatAndInventory() {
        Instant now = Instant.now().truncatedTo(ChronoUnit.SECONDS);
        Instant firstTime = now.minusSeconds(90);
        var first = metricHeartbeat(now, firstTime, 17);
        heartbeats.ingest(credential, deviceId, first);
        Object[] original = metricRow();
        assertEquals(17, ((Number) original[2]).intValue());
        assertEquals(4096L, ((Number) original[3]).longValue());
        assertEquals(null, original[4]);

        // Duplicate sample with a different request and a newer sample
        // arriving too soon both leave the metric receive time untouched.
        heartbeats.ingest(credential, deviceId, metricHeartbeat(now, firstTime, 18));
        var newer = metricHeartbeat(now, firstTime.plusSeconds(60), 32);
        heartbeats.ingest(credential, deviceId, newer);
        org.junit.jupiter.api.Assertions.assertArrayEquals(original, metricRow());
        var plain = new DeviceHeartbeat(1, deviceId, now.toString(), "0.1.0", 1,
                "running", java.util.Map.of(), 0, 0, null, null, 0, false,
                List.of(), UUID.randomUUID());
        heartbeats.ingest(credential, deviceId, plain);
        org.junit.jupiter.api.Assertions.assertArrayEquals(original, metricRow());

        // Advance only this disposable fixture's previous receive timestamp;
        // avoid a minute of wall-clock sleeping while exercising real SQL.
        new TransactionTemplate(transactionManager).executeWithoutResult(ignored ->
                entityManager.createNativeQuery("""
                        UPDATE device_host_metrics_latest
                        SET received_at=received_at-INTERVAL '61 seconds'
                        WHERE device_id=:device
                        """).setParameter("device", deviceId).executeUpdate());
        var accepted = metricHeartbeat(now, firstTime.plusSeconds(60), 32);
        heartbeats.ingest(credential, deviceId, accepted);
        Object[] updated = metricRow();
        assertEquals(32, ((Number) updated[2]).intValue());
        assertEquals(DeviceHeartbeatRejection.Reason.REPLAYED_REQUEST,
                assertThrows(DeviceHeartbeatRejection.class, () ->
                        heartbeats.ingest(credential, deviceId, accepted)).reason());
        var denied = new VerifiedDeviceCertificate(deviceId, "f".repeat(64));
        assertEquals(DeviceHeartbeatRejection.Reason.REVOKED_DEVICE,
                assertThrows(DeviceHeartbeatRejection.class, () ->
                        heartbeats.ingest(denied, deviceId, metricHeartbeat(now, now, 99))).reason());
        org.junit.jupiter.api.Assertions.assertArrayEquals(updated, metricRow());
        assertEquals(0L, deviceEventCount());
        assertEquals(0L, ((Number) entityManager.createNativeQuery("""
                SELECT COUNT(*) FROM device_inventory_current WHERE device_id=:device
                """).setParameter("device", deviceId).getSingleResult()).longValue());
        assertEquals(1L, ((Number) entityManager.createNativeQuery("""
                SELECT COUNT(*) FROM device_host_metrics_latest WHERE device_id=:device
                """).setParameter("device", deviceId).getSingleResult()).longValue());
    }

    @Test
    void revokedCredentialCannotUpdateHeartbeatOrLastSeen() {
        var denied = new VerifiedDeviceCertificate(deviceId, "f".repeat(64));
        var request = new DeviceHeartbeat(1, deviceId, "2026-10-30T09:00:00Z",
                "0.1.0", 1, "running", java.util.Map.of(), 0, 0,
                null, null, 0, false, java.util.List.of(), UUID.randomUUID());
        assertEquals(DeviceHeartbeatRejection.Reason.REVOKED_DEVICE,
                assertThrows(DeviceHeartbeatRejection.class, () ->
                        heartbeats.ingest(denied, deviceId, request)).reason());
        assertEquals(0L, ((Number) entityManager.createNativeQuery("""
                SELECT COUNT(*) FROM device_heartbeat_latest WHERE device_id=:device
                """).setParameter("device", deviceId).getSingleResult()).longValue());
        assertEquals(0L, ((Number) entityManager.createNativeQuery("""
                SELECT COUNT(*) FROM devices WHERE id=:device AND last_seen_at IS NOT NULL
                """).setParameter("device", deviceId).getSingleResult()).longValue());
    }

    @Test
    void acceptedEvidenceHasDatabaseGeneratedUuidv7AndNativeJsonb() {
        var accepted = event(UUID.randomUUID(), 1, "2026-10-30T08:57:00Z");
        ingestion.ingest(credential, deviceId, request(accepted));

        Object[] stored = (Object[]) entityManager.createNativeQuery("""
                SELECT uuid_extract_version(id), pg_typeof(payload_json)::text,
                       payload_json ->> 'reason', received_at IS NOT NULL
                FROM endpoint_events
                WHERE device_id=:device AND event_id=:event_id
                """)
                .setParameter("device", deviceId)
                .setParameter("event_id", accepted.eventId())
                .getSingleResult();
        assertEquals(7, ((Number) stored[0]).intValue(), "Evidence ID must be PostgreSQL UUIDv7");
        assertEquals("jsonb", stored[1], "Evidence payload must be native PostgreSQL JSONB");
        assertEquals("quota_exceeded", stored[2]);
        assertTrue((Boolean) stored[3], "PostgreSQL must set received_at");
        assertEquals(1L, deviceEventCount());
    }

    @Test
    void identicalReplayAcknowledgesAllSequencesWithoutCreatingNewRows() {
        var a = event(UUID.randomUUID(), 1, "2026-10-30T08:57:00Z");
        var b = event(UUID.randomUUID(), 3, "2026-10-30T08:58:00Z");
        assertEquals(List.of(1L, 3L),
                ingestion.ingest(credential, deviceId, request(a, b)).acceptedSequences());
        assertEquals(List.of(1L, 3L),
                ingestion.ingest(credential, deviceId, request(a, b)).acceptedSequences());
        assertEquals(2L, deviceEventCount());
    }

    @Test
    void reusedSequenceWithChangedContentRollsBackEarlierNewEventInSameBatch() {
        var stored = event(UUID.randomUUID(), 3, "2026-10-30T08:57:00Z");
        ingestion.ingest(credential, deviceId, request(stored));
        var newEarlier = event(UUID.randomUUID(), 2, "2026-10-30T08:58:00Z");
        var mutated = event(stored.eventId(), 3, "2026-10-30T08:59:00Z");
        var rejected = assertThrows(DeviceBatchRejection.class, () ->
                ingestion.ingest(credential, deviceId, request(newEarlier, mutated)));
        assertEquals(DeviceBatchRejection.Reason.SEQUENCE_CONFLICT, rejected.reason());
        assertEquals(1L, deviceEventCount());
        assertEquals(0L, ((Number) entityManager.createNativeQuery("""
                SELECT COUNT(*) FROM endpoint_events
                WHERE device_id=:device AND device_sequence=2
                """).setParameter("device", deviceId).getSingleResult()).longValue());
    }

    @Test
    void reusedEventIdWithDifferentSequenceIsEntirelyRejected() {
        var id = UUID.randomUUID();
        ingestion.ingest(credential, deviceId,
                request(event(id, 1, "2026-10-30T08:57:00Z")));
        var rejected = assertThrows(DeviceBatchRejection.class, () ->
                ingestion.ingest(credential, deviceId,
                        request(event(id, 2, "2026-10-30T08:57:00Z"))));
        assertEquals(DeviceBatchRejection.Reason.SEQUENCE_CONFLICT, rejected.reason());
        assertEquals(1L, deviceEventCount());
    }

    @Test
    void splitIdentityCollisionAcrossTwoRowsIsRejectedWithoutMutation() {
        var first = event(UUID.randomUUID(), 1, "2026-10-30T08:57:00Z");
        var second = event(UUID.randomUUID(), 2, "2026-10-30T08:58:00Z");
        ingestion.ingest(credential, deviceId, request(first, second));
        // Sequence points to the first stored row, but event ID to the second.
        var split = event(second.eventId(), 1, "2026-10-30T08:59:00Z");
        var rejected = assertThrows(DeviceBatchRejection.class, () ->
                ingestion.ingest(credential, deviceId, request(split)));
        assertEquals(DeviceBatchRejection.Reason.SEQUENCE_CONFLICT, rejected.reason());
        assertEquals(2L, deviceEventCount());
    }

    @Test
    void reusedEventIdLateInBatchRollsBackEarlierNewRow() {
        var stored = event(UUID.randomUUID(), 4, "2026-10-30T08:57:00Z");
        ingestion.ingest(credential, deviceId, request(stored));
        var newEarlier = event(UUID.randomUUID(), 2, "2026-10-30T08:58:00Z");
        var reusedId = event(stored.eventId(), 5, "2026-10-30T08:59:00Z");
        var rejected = assertThrows(DeviceBatchRejection.class, () ->
                ingestion.ingest(credential, deviceId, request(newEarlier, reusedId)));
        assertEquals(DeviceBatchRejection.Reason.SEQUENCE_CONFLICT, rejected.reason());
        assertEquals(1L, deviceEventCount());
    }

    @Test
    void revokedCertificateAndRevokedDeviceBothDenyAnyInsert() {
        var tx = new TransactionTemplate(transactionManager);
        tx.executeWithoutResult(ignored -> entityManager.createNativeQuery("""
                UPDATE device_credentials SET status='revoked', revoked_at=CURRENT_TIMESTAMP
                WHERE device_id=:device
                """).setParameter("device", deviceId).executeUpdate());
        var event = event(UUID.randomUUID(), 1, "2026-10-30T08:57:00Z");
        assertEquals(DeviceBatchRejection.Reason.REVOKED_DEVICE,
                assertThrows(DeviceBatchRejection.class, () ->
                        ingestion.ingest(credential, deviceId, request(event))).reason());
        assertEquals(0, deviceEventCount());

        tx.executeWithoutResult(ignored -> {
            entityManager.createNativeQuery("""
                    UPDATE device_credentials SET status='active', revoked_at=NULL
                    WHERE device_id=:device
                    """).setParameter("device", deviceId).executeUpdate();
            entityManager.createNativeQuery("""
                    UPDATE devices SET enrollment_state='revoked',revoked_at=CURRENT_TIMESTAMP
                    WHERE id=:device
                    """).setParameter("device", deviceId).executeUpdate();
        });
        assertEquals(DeviceBatchRejection.Reason.REVOKED_DEVICE,
                assertThrows(DeviceBatchRejection.class, () ->
                        ingestion.ingest(credential, deviceId, request(event))).reason());
        assertEquals(0, deviceEventCount());
    }

    @Test
    void forgedFingerprintAndExpiredCertificateAreDeniedByTheDatabase() {
        var e = event(UUID.randomUUID(), 1, "2026-10-30T08:57:00Z");
        var forged = new VerifiedDeviceCertificate(deviceId, "f".repeat(64));
        assertEquals(DeviceBatchRejection.Reason.REVOKED_DEVICE,
                assertThrows(DeviceBatchRejection.class, () ->
                        ingestion.ingest(forged, deviceId, request(e))).reason());

        var tx = new TransactionTemplate(transactionManager);
        tx.executeWithoutResult(ignored -> entityManager.createNativeQuery("""
                UPDATE device_credentials
                SET expires_at=CURRENT_TIMESTAMP - INTERVAL '10 minutes'
                WHERE device_id=:device
                """).setParameter("device", deviceId).executeUpdate());
        assertEquals(DeviceBatchRejection.Reason.REVOKED_DEVICE,
                assertThrows(DeviceBatchRejection.class, () ->
                        ingestion.ingest(credential, deviceId, request(e))).reason());
        assertEquals(0, deviceEventCount());
    }

    @Test
    void competingConcurrentPayloadsHaveOneWinnerAndOneConflict() throws Exception {
        var one = request(event(UUID.randomUUID(), 1, "2026-10-30T08:57:00Z"));
        var other = request(event(UUID.randomUUID(), 1, "2026-10-30T08:58:00Z"));
        var start = new CountDownLatch(1);
        try (var workers = Executors.newFixedThreadPool(2)) {
            var first = workers.submit(() -> {
                start.await();
                try {
                    ingestion.ingest(credential, deviceId, one);
                    return "committed";
                } catch (DeviceBatchRejection rejected) {
                    return rejected.reason().name();
                }
            });
            var second = workers.submit(() -> {
                start.await();
                try {
                    ingestion.ingest(credential, deviceId, other);
                    return "committed";
                } catch (DeviceBatchRejection rejected) {
                    return rejected.reason().name();
                }
            });
            start.countDown();
            assertEquals(java.util.Set.of("committed", "SEQUENCE_CONFLICT"),
                    java.util.Set.of(first.get(30, TimeUnit.SECONDS),
                            second.get(30, TimeUnit.SECONDS)));
        }
        assertEquals(1L, deviceEventCount());
    }

    @Test
    void forbiddenMutationFailsAgainstRealPostgresqlTrigger() {
        var e = event(UUID.randomUUID(), 1, "2026-10-30T08:57:00Z");
        ingestion.ingest(credential, deviceId, request(e));
        var tx = new TransactionTemplate(transactionManager);
        assertThrows(RuntimeException.class, () ->
                tx.executeWithoutResult(ignored -> entityManager.createNativeQuery("""
                        UPDATE endpoint_events SET policy_version=2
                        WHERE device_id=:device
                        """).setParameter("device", deviceId).executeUpdate()));
        assertThrows(RuntimeException.class, () ->
                tx.executeWithoutResult(ignored -> entityManager.createNativeQuery("""
                        DELETE FROM endpoint_events WHERE device_id=:device
                        """).setParameter("device", deviceId).executeUpdate()));
        assertEquals(1L, deviceEventCount());
    }

    @Test
    void concurrentIdenticalBatchesSerializeAndDoNotDuplicateEvidence() throws Exception {
        var e = event(UUID.randomUUID(), 1, "2026-10-30T08:57:00Z");
        var batch = request(e);
        var start = new CountDownLatch(1);
        try (var workers = Executors.newFixedThreadPool(2)) {
            var first = workers.submit(() -> {
                start.await();
                return ingestion.ingest(credential, deviceId, batch).acceptedSequences();
            });
            var second = workers.submit(() -> {
                start.await();
                return ingestion.ingest(credential, deviceId, batch).acceptedSequences();
            });
            start.countDown();
            assertEquals(List.of(1L), first.get(30, TimeUnit.SECONDS));
            assertEquals(List.of(1L), second.get(30, TimeUnit.SECONDS));
        }
        assertEquals(1L, deviceEventCount());
    }

    @Test
    void revokedCredentialDeniesBothEventAndHeartbeatWithoutAnySideEffects() {
        new TransactionTemplate(transactionManager).executeWithoutResult(ignored ->
                entityManager.createNativeQuery("""
                        UPDATE device_credentials
                        SET status='revoked', revoked_at=clock_timestamp()
                        WHERE device_id=:device
                        """).setParameter("device", deviceId).executeUpdate());
        var sample = event(UUID.randomUUID(), 1, "2026-10-30T08:57:00Z");
        var heartbeat = new DeviceHeartbeat(1, deviceId, "2026-10-30T09:00:00Z",
                "0.1.0", 1, "running", java.util.Map.of(), 0, 0,
                null, null, 0, false, List.of(), UUID.randomUUID());

        assertEquals(DeviceBatchRejection.Reason.REVOKED_DEVICE,
                assertThrows(DeviceBatchRejection.class, () ->
                        ingestion.ingest(credential, deviceId, request(sample))).reason());
        assertEquals(DeviceHeartbeatRejection.Reason.REVOKED_DEVICE,
                assertThrows(DeviceHeartbeatRejection.class, () ->
                        heartbeats.ingest(credential, deviceId, heartbeat)).reason());
        assertEquals(0L, deviceEventCount());
        assertEquals(0L, ((Number) entityManager.createNativeQuery("""
                SELECT COUNT(*) FROM device_heartbeat_latest WHERE device_id=:device
                """).setParameter("device", deviceId).getSingleResult()).longValue());
        assertEquals(0L, ((Number) entityManager.createNativeQuery("""
                SELECT COUNT(*) FROM devices
                WHERE id=:device AND last_seen_at IS NOT NULL
                """).setParameter("device", deviceId).getSingleResult()).longValue());
    }

    @Test
    void expiredAndNotYetValidCredentialDoNotMutateEventsOrHeartbeats() {
        var sample = event(UUID.randomUUID(), 1, "2026-10-30T08:57:00Z");
        var heartbeat = new DeviceHeartbeat(1, deviceId, "2026-10-30T09:00:00Z",
                "0.1.0", 1, "running", java.util.Map.of(), 0, 0,
                null, null, 0, false, List.of(), UUID.randomUUID());
        for (String window : List.of("expired", "future")) {
            new TransactionTemplate(transactionManager).executeWithoutResult(ignored ->
                    entityManager.createNativeQuery(window.equals("expired") ? """
                            UPDATE device_credentials
                            SET issued_at=clock_timestamp()-INTERVAL '3 hours',
                                expires_at=clock_timestamp()-INTERVAL '1 hour'
                            WHERE device_id=:device
                            """ : """
                            UPDATE device_credentials
                            SET issued_at=clock_timestamp()+INTERVAL '1 hour',
                                expires_at=clock_timestamp()+INTERVAL '3 hours'
                            WHERE device_id=:device
                            """).setParameter("device", deviceId).executeUpdate());
            assertEquals(DeviceBatchRejection.Reason.REVOKED_DEVICE,
                    assertThrows(DeviceBatchRejection.class, () ->
                            ingestion.ingest(credential, deviceId, request(sample))).reason());
            assertEquals(DeviceHeartbeatRejection.Reason.REVOKED_DEVICE,
                    assertThrows(DeviceHeartbeatRejection.class, () ->
                            heartbeats.ingest(credential, deviceId, heartbeat)).reason());
        }
        assertEquals(0L, deviceEventCount());
        assertEquals(0L, ((Number) entityManager.createNativeQuery("""
                SELECT COUNT(*) FROM device_heartbeat_latest WHERE device_id=:device
                """).setParameter("device", deviceId).getSingleResult()).longValue());
    }

    @Test
    void concurrentCredentialRevocationWinsBeforeEventWriteWithoutAnAck() throws Exception {
        var changed = new CountDownLatch(1);
        var release = new CountDownLatch(1);
        var e = event(UUID.randomUUID(), 1, "2026-10-30T08:57:00Z");
        try (var workers = Executors.newFixedThreadPool(2)) {
            var revoke = workers.submit(() ->
                    new TransactionTemplate(transactionManager).executeWithoutResult(ignored -> {
                        entityManager.createNativeQuery("""
                                UPDATE device_credentials
                                SET status='revoked', revoked_at=clock_timestamp()
                                WHERE device_id=:device
                                """).setParameter("device", deviceId).executeUpdate();
                        changed.countDown();
                        try {
                            if (!release.await(20, TimeUnit.SECONDS)) {
                                throw new IllegalStateException("Synthetic revocation gate timed out");
                            }
                        } catch (InterruptedException ex) {
                            Thread.currentThread().interrupt();
                            throw new IllegalStateException(ex);
                        }
                    }));
            try {
                assertTrue(changed.await(20, TimeUnit.SECONDS));
                var result = workers.submit(() ->
                        assertThrows(DeviceBatchRejection.class, () ->
                                ingestion.ingest(credential, deviceId, request(e))).reason());
                // The revocation transaction commits before the competing
                // ingestion can obtain its matching credential row lock.
                release.countDown();
                revoke.get(30, TimeUnit.SECONDS);
                assertEquals(DeviceBatchRejection.Reason.REVOKED_DEVICE,
                        result.get(30, TimeUnit.SECONDS));
            } finally {
                release.countDown();
            }
        }
        assertEquals(0L, deviceEventCount());
    }

    @Test
    void anotherActiveDeviceCannotUseTheFirstDevicesCertificateForEventsOrHeartbeat() {
        // Same group, different canonical device and registered leaf. Group
        // membership by itself cannot transfer an Agent mTLS identity.
        UUID other = new TransactionTemplate(transactionManager).execute(ignored -> {
            UUID id = (UUID) entityManager.createNativeQuery("""
                    INSERT INTO devices(group_id,enrollment_state)
                    SELECT group_id,'active' FROM devices WHERE id=:original
                    RETURNING id
                    """).setParameter("original", deviceId).getSingleResult();
            entityManager.createNativeQuery("""
                    INSERT INTO device_credentials(
                        device_id,client_cert_sha256_fingerprint,issuer_id,
                        serial_number,csr_spki_digest,status,issued_at,expires_at)
                    VALUES (:device,:fingerprint,'synthetic-other-device-ca',
                        :serial,:spki,'active',
                        clock_timestamp()-INTERVAL '1 hour',
                        clock_timestamp()+INTERVAL '1 hour')
                    """)
                    .setParameter("device", id)
                    .setParameter("fingerprint",
                            UUID.randomUUID().toString().replace("-", "").repeat(2))
                    .setParameter("serial", UUID.randomUUID().toString())
                    .setParameter("spki", "c".repeat(64))
                    .executeUpdate();
            return id;
        });
        var forged = new VerifiedDeviceCertificate(other, credential.sha256Fingerprint());
        var stolenBatch = new DeviceEventBatch(1, UUID.randomUUID(), other,
                List.of(event(UUID.randomUUID(), 1, "2026-10-30T08:57:00Z")));
        var stolenHeartbeat = new DeviceHeartbeat(1, other, "2026-10-30T09:00:00Z",
                "0.1.0", 1, "running", java.util.Map.of(), 0, 0,
                null, null, 0, false, List.of(), UUID.randomUUID());
        assertEquals(DeviceBatchRejection.Reason.REVOKED_DEVICE,
                assertThrows(DeviceBatchRejection.class, () ->
                        ingestion.ingest(forged, other, stolenBatch)).reason());
        assertEquals(DeviceHeartbeatRejection.Reason.REVOKED_DEVICE,
                assertThrows(DeviceHeartbeatRejection.class, () ->
                        heartbeats.ingest(forged, other, stolenHeartbeat)).reason());
        assertEquals(0L, ((Number) entityManager.createNativeQuery("""
                SELECT COUNT(*) FROM endpoint_events
                WHERE device_id IN (:first,:second)
                """).setParameter("first", deviceId).setParameter("second", other)
                .getSingleResult()).longValue());
        assertEquals(0L, ((Number) entityManager.createNativeQuery("""
                SELECT COUNT(*) FROM device_heartbeat_latest
                WHERE device_id IN (:first,:second)
                """).setParameter("first", deviceId).setParameter("second", other)
                .getSingleResult()).longValue());
        assertEquals(0L, ((Number) entityManager.createNativeQuery("""
                SELECT COUNT(*) FROM devices
                WHERE id IN (:first,:second) AND last_seen_at IS NOT NULL
                """).setParameter("first", deviceId).setParameter("second", other)
                .getSingleResult()).longValue());
    }

    @Test
    void revokedCertificateCannotAcknowledgeCommittedEventReplayOrRefreshHeartbeat() {
        var original = request(event(UUID.randomUUID(), 1, "2026-10-30T08:57:00Z"));
        ingestion.ingest(credential, deviceId, original);
        var firstHeartbeat = new DeviceHeartbeat(1, deviceId, "2026-10-30T09:00:00Z",
                "0.1.0", 1, "running", java.util.Map.of(), 2, 100,
                null, null, 0, false, List.of(), UUID.randomUUID());
        heartbeats.ingest(credential, deviceId, firstHeartbeat);
        String previousSeen = (String) entityManager.createNativeQuery("""
                SELECT last_seen_at::text FROM devices WHERE id=:device
                """).setParameter("device", deviceId).getSingleResult();
        new TransactionTemplate(transactionManager).executeWithoutResult(ignored ->
                entityManager.createNativeQuery("""
                        UPDATE device_credentials
                        SET status='revoked',revoked_at=clock_timestamp()
                        WHERE device_id=:device
                        """).setParameter("device", deviceId).executeUpdate());

        assertEquals(DeviceBatchRejection.Reason.REVOKED_DEVICE,
                assertThrows(DeviceBatchRejection.class, () ->
                        ingestion.ingest(credential, deviceId, original)).reason());
        var laterHeartbeat = new DeviceHeartbeat(1, deviceId, "2026-10-30T09:01:00Z",
                "0.1.0", 1, "degraded", java.util.Map.of(), 0, 0,
                null, null, 1, true, List.of(), UUID.randomUUID());
        assertEquals(DeviceHeartbeatRejection.Reason.REVOKED_DEVICE,
                assertThrows(DeviceHeartbeatRejection.class, () ->
                        heartbeats.ingest(credential, deviceId, laterHeartbeat)).reason());
        assertEquals(1L, deviceEventCount());
        assertEquals(previousSeen, entityManager.createNativeQuery("""
                SELECT last_seen_at::text FROM devices WHERE id=:device
                """).setParameter("device", deviceId).getSingleResult());
        Object[] savedHeartbeat = (Object[]) entityManager.createNativeQuery("""
                SELECT agent_status,queue_count FROM device_heartbeat_latest WHERE device_id=:device
                """).setParameter("device", deviceId).getSingleResult();
        assertEquals("running", savedHeartbeat[0]);
        assertEquals(2L, ((Number) savedHeartbeat[1]).longValue());
    }

    @Test
    void pendingCredentialCannotWriteEventsOrHeartbeatDespiteActiveDevice() {
        new TransactionTemplate(transactionManager).executeWithoutResult(ignored ->
                entityManager.createNativeQuery("""
                        UPDATE device_credentials SET status='pending'
                        WHERE device_id=:device
                        """).setParameter("device", deviceId).executeUpdate());
        var eventBatch = request(event(UUID.randomUUID(), 1, "2026-10-30T08:57:00Z"));
        var heartbeat = new DeviceHeartbeat(1, deviceId, "2026-10-30T09:00:00Z",
                "0.1.0", 1, "running", java.util.Map.of(), 0, 0,
                null, null, 0, false, List.of(), UUID.randomUUID());
        assertEquals(DeviceBatchRejection.Reason.REVOKED_DEVICE,
                assertThrows(DeviceBatchRejection.class, () ->
                        ingestion.ingest(credential, deviceId, eventBatch)).reason());
        assertEquals(DeviceHeartbeatRejection.Reason.REVOKED_DEVICE,
                assertThrows(DeviceHeartbeatRejection.class, () ->
                        heartbeats.ingest(credential, deviceId, heartbeat)).reason());
        assertEquals(0L, deviceEventCount());
        assertEquals(0L, ((Number) entityManager.createNativeQuery("""
                SELECT COUNT(*) FROM device_heartbeat_latest WHERE device_id=:device
                """).setParameter("device", deviceId).getSingleResult()).longValue());
    }
}
