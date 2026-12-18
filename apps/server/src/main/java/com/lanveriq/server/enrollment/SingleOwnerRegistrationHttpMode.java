package com.lanveriq.server.enrollment;

import jakarta.servlet.http.HttpServletRequest;
import java.util.Arrays;
import java.util.UUID;
import org.springframework.core.env.Environment;
import org.springframework.security.access.AccessDeniedException;

/** The ordinary console can register a public leaf only under an explicit, pinned Owner deployment. */
final class SingleOwnerRegistrationHttpMode {
    private static final String FLAG = "lanveriq.enrollment.registration-http-enabled";

    private SingleOwnerRegistrationHttpMode() {}

    static UUID requireOwner(Environment environment, HttpServletRequest request) {
        String pin = environment.getProperty("lanveriq.enrollment.single-owner-console-peer-sha256", "");
        String ownerId = environment.getProperty("lanveriq.enrollment.single-owner-id", "");
        if (!Arrays.equals(environment.getActiveProfiles(), new String[]{"singleowner", "mtls"})
                || !"true".equalsIgnoreCase(environment.getProperty(FLAG, "false"))
                || !environment.getProperty("server.ssl.enabled", Boolean.class, false)
                || !"need".equalsIgnoreCase(environment.getProperty("server.ssl.client-auth"))
                || !"TLSv1.3".equals(environment.getProperty("server.ssl.enabled-protocols"))
                || !pin.matches("[0-9a-f]{64}")
                || !DevelopmentEnrollmentHttpMode.trustedPeer(request, pin)) {
            throw denied();
        }
        try {
            UUID owner = UUID.fromString(ownerId);
            if (!owner.toString().equals(ownerId) || owner.equals(new UUID(0, 0))) {
                throw denied();
            }
            return owner;
        } catch (IllegalArgumentException malformed) {
            throw denied();
        }
    }

    private static AccessDeniedException denied() {
        return new AccessDeniedException("Single Owner registration not authorized");
    }
}
