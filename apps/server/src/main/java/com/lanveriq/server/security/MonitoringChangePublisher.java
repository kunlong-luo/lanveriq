package com.lanveriq.server.security;

import java.util.UUID;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.boot.autoconfigure.condition.ConditionalOnWebApplication;
import org.springframework.context.ApplicationEventPublisher;
import org.springframework.stereotype.Component;
import org.springframework.transaction.support.TransactionSynchronization;
import org.springframework.transaction.support.TransactionSynchronizationManager;

/** Optional best-effort in-process notification, never a durable ACK or a
 * second business write. Only successful transaction completion can emit. */
@Component
@ConditionalOnWebApplication(type = ConditionalOnWebApplication.Type.SERVLET)
@ConditionalOnProperty(name = {"lanveriq.console.auth.enabled",
        "lanveriq.device-directory.enabled", "lanveriq.device-directory.http-enabled",
        "lanveriq.monitoring.overview-http-enabled", "lanveriq.monitoring.websocket-enabled"},
        havingValue = "true")
public final class MonitoringChangePublisher {
    public record Change(UUID deviceId) {}
    private final ApplicationEventPublisher events;

    MonitoringChangePublisher(ApplicationEventPublisher events) {
        this.events = events;
    }

    public void afterCommit(UUID deviceId) {
        if (deviceId == null || !TransactionSynchronizationManager.isActualTransactionActive()
                || !TransactionSynchronizationManager.isSynchronizationActive()) return;
        try {
            TransactionSynchronizationManager.registerSynchronization(new TransactionSynchronization() {
                @Override
                public void afterCommit() {
                    try {
                        events.publishEvent(new Change(deviceId));
                    } catch (RuntimeException unavailable) {
                        // A lost ephemeral hint must never turn a durable
                        // committed Agent write into an ambiguous failed ACK.
                    }
                }
            });
        } catch (RuntimeException unavailable) {
            // Reconciliation covers unavailable hints; business writes retain
            // their existing transaction and acknowledgement semantics.
        }
    }
}
