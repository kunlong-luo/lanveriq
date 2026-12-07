package com.lanveriq.server.security;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;

import java.util.List;
import java.util.UUID;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;
import org.springframework.context.ApplicationEventPublisher;
import org.springframework.transaction.support.TransactionSynchronization;
import org.springframework.transaction.support.TransactionSynchronizationManager;

class MonitoringChangePublisherTest {
    private final ApplicationEventPublisher events = mock(ApplicationEventPublisher.class);
    private final MonitoringChangePublisher publisher = new MonitoringChangePublisher(events);
    private final UUID device = UUID.randomUUID();

    private void begin() {
        TransactionSynchronizationManager.setActualTransactionActive(true);
        TransactionSynchronizationManager.initSynchronization();
    }

    @AfterEach
    void cleanup() {
        if (TransactionSynchronizationManager.isSynchronizationActive())
            TransactionSynchronizationManager.clearSynchronization();
        TransactionSynchronizationManager.setActualTransactionActive(false);
    }

    @Test
    void onlyAfterCommitPublishes() {
        begin();
        publisher.afterCommit(device);
        verifyNoInteractions(events);
        List<TransactionSynchronization> callbacks = TransactionSynchronizationManager.getSynchronizations();
        assertEquals(1, callbacks.size());
        callbacks.forEach(TransactionSynchronization::afterCommit);
        verify(events).publishEvent(new MonitoringChangePublisher.Change(device));
    }

    @Test
    void rollbackAndMissingTransactionPublishNothing() {
        publisher.afterCommit(device);
        begin();
        publisher.afterCommit(device);
        TransactionSynchronizationManager.getSynchronizations().forEach(
                callback -> callback.afterCompletion(TransactionSynchronization.STATUS_ROLLED_BACK));
        verifyNoInteractions(events);
    }

    @Test
    void notificationFailureDoesNotEscapeCommittedBusinessWrite() {
        begin();
        publisher.afterCommit(device);
        doThrow(new IllegalStateException("synthetic unavailable listener"))
                .when(events).publishEvent(new MonitoringChangePublisher.Change(device));
        assertDoesNotThrow(() -> TransactionSynchronizationManager.getSynchronizations()
                .forEach(TransactionSynchronization::afterCommit));
    }
}
