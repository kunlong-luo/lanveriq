package com.lanveriq.server.security;

import java.util.Objects;
import java.util.UUID;
import org.springframework.security.access.AccessDeniedException;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/**
 * The gated console handler obtains the authenticated owner and epoch from
 * the server SecurityContext; the repository rechecks both under lock.
 */
@Service
public class AdminSessionRevocationService {

    private final AdminSessionRevocationRepository repository;

    AdminSessionRevocationService(AdminSessionRevocationRepository repository) {
        this.repository = Objects.requireNonNull(repository);
    }

    @Transactional
    public long revokeAll(UUID targetUserId, UUID deviceGroupId) {
        Objects.requireNonNull(targetUserId);
        Objects.requireNonNull(deviceGroupId);
        if (new UUID(0, 0).equals(targetUserId) || new UUID(0, 0).equals(deviceGroupId))
            throw new IllegalArgumentException("Invalid session revocation scope");
        var auth = SecurityContextHolder.getContext().getAuthentication();
        if (auth == null || !auth.isAuthenticated()
                || !(auth.getPrincipal() instanceof AdminPrincipal principal)
                || !principal.isEnabled()) {
            throw new AccessDeniedException("Authenticated security administrator required");
        }
        return repository.rotateAllSessions(principal.userId(), targetUserId, deviceGroupId, principal.sessionVersion());
    }
}
