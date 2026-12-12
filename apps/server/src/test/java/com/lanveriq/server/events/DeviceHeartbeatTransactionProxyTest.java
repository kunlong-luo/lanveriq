package com.lanveriq.server.events;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

import java.util.List;
import java.util.Map;
import java.util.UUID;
import org.junit.jupiter.api.Test;
import org.mockito.Mockito;
import org.springframework.aop.framework.ProxyFactory;
import org.springframework.mock.env.MockEnvironment;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.TransactionDefinition;
import org.springframework.transaction.TransactionStatus;
import org.springframework.transaction.annotation.AnnotationTransactionAttributeSource;
import org.springframework.transaction.interceptor.TransactionInterceptor;
import tools.jackson.databind.json.JsonMapper;

class DeviceHeartbeatTransactionProxyTest {

    private final UUID id = UUID.randomUUID();
    private final VerifiedDeviceCertificate identity =
            new VerifiedDeviceCertificate(id, "c".repeat(64));

    private DeviceHeartbeat heartbeat() {
        return new DeviceHeartbeat(1, id, "2026-10-30T09:00:00Z", "0.1.0", 1,
                "running", Map.of("hardware_inventory", "not_collected"),
                0, 0, null, null, 0, false, List.of(), UUID.randomUUID());
    }

    @Test
    void hostMetricsNeverRaiseDefaultSchemaTargetOrEnableProduction() {
        var environment = new MockEnvironment()
                .withProperty("spring.flyway.target", "34");
        assertFalse(DeviceHeartbeatService.hostMetricsEnabled(environment));
        environment.setProperty("lanveriq.agent.host-metrics.enabled", "true");
        assertThrows(IllegalStateException.class,
                () -> DeviceHeartbeatService.hostMetricsEnabled(environment));
        environment.setProperty("spring.flyway.target", "35");
        assertThrows(IllegalStateException.class,
                () -> DeviceHeartbeatService.hostMetricsEnabled(environment));
        environment.setProperty("spring.flyway.target", "36");
        assertTrue(DeviceHeartbeatService.hostMetricsEnabled(environment));
        environment.setProperty("spring.flyway.enabled", "false");
        assertThrows(IllegalStateException.class,
                () -> DeviceHeartbeatService.hostMetricsEnabled(environment));
        environment.setActiveProfiles("prod");
        assertFalse(DeviceHeartbeatService.hostMetricsEnabled(environment));
    }

    @Test
    void completeHeartbeatReceiptIsReturnedAfterCommit() {
        var repository = Mockito.mock(DeviceHeartbeatRepository.class);
        var manager = Mockito.mock(PlatformTransactionManager.class);
        var status = Mockito.mock(TransactionStatus.class);
        when(manager.getTransaction(any(TransactionDefinition.class))).thenReturn(status);
        var proxy = proxy(repository, manager);
        var sent = heartbeat();
        var receipt = proxy.ingest(identity, id, sent);
        assertEquals(sent.requestId(), receipt.requestId());
        assertNotNull(receipt.serverTime());
        assertNotNull(receipt.requestId());
        verify(repository).record(Mockito.eq(identity), Mockito.eq(id), Mockito.any());
        verify(manager).commit(status);
    }

    @Test
    void databaseCredentialFailureRollsBackWithoutHeartbeatReceipt() {
        var repository = Mockito.mock(DeviceHeartbeatRepository.class);
        Mockito.doThrow(new DeviceHeartbeatRejection(DeviceHeartbeatRejection.Reason.REVOKED_DEVICE))
                .when(repository).record(Mockito.any(), Mockito.any(), Mockito.any());
        var manager = Mockito.mock(PlatformTransactionManager.class);
        var status = Mockito.mock(TransactionStatus.class);
        when(manager.getTransaction(any(TransactionDefinition.class))).thenReturn(status);
        var proxy = proxy(repository, manager);
        assertThrows(DeviceHeartbeatRejection.class, () ->
                proxy.ingest(identity, id, heartbeat()));
        verify(manager).rollback(status);
    }

    @Test
    void duplicateHeartbeatRequestRollsBackWithoutAcknowledgement() {
        var repository = Mockito.mock(DeviceHeartbeatRepository.class);
        Mockito.doThrow(new DeviceHeartbeatRejection(
                DeviceHeartbeatRejection.Reason.REPLAYED_REQUEST))
                .when(repository).record(Mockito.any(), Mockito.any(), Mockito.any());
        var manager = Mockito.mock(PlatformTransactionManager.class);
        var status = Mockito.mock(TransactionStatus.class);
        when(manager.getTransaction(any(TransactionDefinition.class))).thenReturn(status);

        var failure = assertThrows(DeviceHeartbeatRejection.class, () ->
                proxy(repository, manager).ingest(identity, id, heartbeat()));
        assertEquals(DeviceHeartbeatRejection.Reason.REPLAYED_REQUEST, failure.reason());
        verify(manager).rollback(status);
    }

    @Test
    void committedRequestLedgerLookupReturnsEvidenceOnlyAfterTransactionCommit() {
        var repository = Mockito.mock(DeviceHeartbeatRepository.class);
        var manager = Mockito.mock(PlatformTransactionManager.class);
        var status = Mockito.mock(TransactionStatus.class);
        when(manager.getTransaction(any(TransactionDefinition.class))).thenReturn(status);
        var requestId = UUID.randomUUID();
        when(repository.wasAccepted(identity, id, requestId)).thenReturn(true);
        var receipt = proxy(repository, manager)
                .lookupAccepted(identity, id, requestId).orElseThrow();
        assertEquals(id, receipt.deviceId());
        assertEquals(requestId, receipt.requestId());
        assertEquals(true, receipt.committed());
        verify(repository).wasAccepted(identity, id, requestId);
        verify(manager).commit(status);
    }

    @Test
    void rejectedCredentialLedgerLookupRollsBackWithoutAnyReceipt() {
        var repository = Mockito.mock(DeviceHeartbeatRepository.class);
        Mockito.doThrow(new DeviceHeartbeatRejection(
                DeviceHeartbeatRejection.Reason.REVOKED_DEVICE))
                .when(repository).wasAccepted(Mockito.any(), Mockito.any(), Mockito.any());
        var manager = Mockito.mock(PlatformTransactionManager.class);
        var status = Mockito.mock(TransactionStatus.class);
        when(manager.getTransaction(any(TransactionDefinition.class))).thenReturn(status);
        assertThrows(DeviceHeartbeatRejection.class, () ->
                proxy(repository, manager).lookupAccepted(identity, id, UUID.randomUUID()));
        verify(manager).rollback(status);
    }

    @Test
    void currentEpochInspectionReturnsOnlyCommittedReadOnlyTransactionAndDoesNotAcknowledge() {
        var repository = Mockito.mock(DeviceHeartbeatRepository.class);
        var manager = Mockito.mock(PlatformTransactionManager.class);
        var status = Mockito.mock(TransactionStatus.class);
        when(manager.getTransaction(any(TransactionDefinition.class))).thenReturn(status);
        UUID serverEpoch = UUID.randomUUID();
        when(repository.currentCredentialEpoch(identity, id)).thenReturn(serverEpoch);
        var reply = proxy(repository, manager).inspectCurrentCredentialEpoch(identity, id);
        assertEquals(1, reply.schemaVersion());
        assertEquals(id, reply.deviceId());
        assertEquals(serverEpoch, reply.credentialEpochId());
        assertEquals(identity.sha256Fingerprint(), reply.clientCertSha256Fingerprint());
        verify(repository).currentCredentialEpoch(identity, id);
        verify(manager).commit(status);
    }

    private static DeviceHeartbeatService proxy(DeviceHeartbeatRepository repository,
                                                PlatformTransactionManager manager) {
        var target = new DeviceHeartbeatService(repository, JsonMapper.builder().build());
        var factory = new ProxyFactory(target);
        factory.setProxyTargetClass(true);
        factory.addAdvice(new TransactionInterceptor(manager,
                new AnnotationTransactionAttributeSource()));
        return (DeviceHeartbeatService) factory.getProxy();
    }
}
