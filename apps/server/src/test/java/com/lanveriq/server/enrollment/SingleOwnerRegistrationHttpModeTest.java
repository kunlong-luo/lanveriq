package com.lanveriq.server.enrollment;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

import java.security.cert.X509Certificate;
import java.util.UUID;
import org.junit.jupiter.api.Test;
import org.springframework.mock.env.MockEnvironment;
import org.springframework.mock.web.MockHttpServletRequest;
import org.springframework.security.access.AccessDeniedException;

class SingleOwnerRegistrationHttpModeTest {
    @Test
    void requiresExplicitFlagExactProfileCombinationAndPinnedMutualTls() throws Exception {
        var environment = new MockEnvironment()
                .withProperty("server.ssl.enabled", "true")
                .withProperty("server.ssl.client-auth", "need")
                .withProperty("server.ssl.enabled-protocols", "TLSv1.3")
                .withProperty("lanveriq.enrollment.single-owner-id", "00000000-0000-7000-8000-000000000001")
                .withProperty("lanveriq.enrollment.single-owner-console-peer-sha256",
                        "4bf5122f344554c53bde2ebb8cd2b7e3d1600ad631c385a5d7cce23c7785459a");
        var request = new MockHttpServletRequest();
        request.setSecure(true);
        request.setScheme("https");
        request.setRemoteAddr("127.0.0.1");
        var peer = mock(X509Certificate.class);
        when(peer.getEncoded()).thenReturn(new byte[]{1});
        request.setAttribute("jakarta.servlet.request.X509Certificate", new X509Certificate[]{peer});
        environment.setActiveProfiles("singleowner", "mtls");

        assertThrows(AccessDeniedException.class, () -> SingleOwnerRegistrationHttpMode.requireOwner(environment, request));
        environment.setProperty("lanveriq.enrollment.registration-http-enabled", "true");
        environment.setActiveProfiles("mtls");
        assertThrows(AccessDeniedException.class, () -> SingleOwnerRegistrationHttpMode.requireOwner(environment, request));
        environment.setActiveProfiles("mtls", "singleowner", "dev");
        assertThrows(AccessDeniedException.class, () -> SingleOwnerRegistrationHttpMode.requireOwner(environment, request));
        environment.setActiveProfiles("singleowner", "mtls");
        assertEquals(UUID.fromString("00000000-0000-7000-8000-000000000001"),
                SingleOwnerRegistrationHttpMode.requireOwner(environment, request));
        when(peer.getEncoded()).thenReturn(new byte[]{2});
        assertThrows(AccessDeniedException.class, () -> SingleOwnerRegistrationHttpMode.requireOwner(environment, request));
    }
}
