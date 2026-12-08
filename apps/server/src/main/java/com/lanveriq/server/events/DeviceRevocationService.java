package com.lanveriq.server.events;

import com.lanveriq.server.security.AdminPrincipal;
import java.util.Objects;
import java.util.UUID;
import com.lanveriq.server.security.MonitoringChangePublisher;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.security.access.AccessDeniedException;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/**
 * Default OFF, console-admin-only revocation; HTTP has a separate opt-in.
 * Must be enabled only after the organizational and Caddy/DB acceptance gates.
 * Never accepts a client-supplied admin UUID or raw bearer credential.
 */
@Service
@ConditionalOnProperty(prefix = "lanveriq.device-revocation",
        name = "enabled", havingValue = "true")
public class DeviceRevocationService {
    private final DeviceRevocationRepository repository;

    // Optional, only present when the independent monitoring gate is enabled.
    private MonitoringChangePublisher monitoring;

    @Autowired(required = false)
    void monitoringChanges(MonitoringChangePublisher publisher) {
        this.monitoring = publisher;
    }

    DeviceRevocationService(DeviceRevocationRepository repository) {
        this.repository = Objects.requireNonNull(repository);
    }

    @Transactional
    public boolean revoke(UUID deviceId) {
        if (deviceId == null || deviceId.equals(new UUID(0, 0))) {
            throw new IllegalArgumentException("Canonical device ID required");
        }
        var auth = SecurityContextHolder.getContext().getAuthentication();
        if (auth == null || !auth.isAuthenticated()
                || !(auth.getPrincipal() instanceof AdminPrincipal admin)
                || !admin.isEnabled()) {
            throw denied();
        }
        boolean changed = repository.revoke(admin.userId(), deviceId, admin.sessionVersion());
        if (changed && monitoring != null) monitoring.afterCommit(deviceId);
        return changed;
    }

    private static AccessDeniedException denied() {
        return new AccessDeniedException("Device revocation is not authorized");
    }
}
