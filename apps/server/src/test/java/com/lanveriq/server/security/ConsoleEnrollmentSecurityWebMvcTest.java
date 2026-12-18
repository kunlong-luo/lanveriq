package com.lanveriq.server.security;

import static org.mockito.Mockito.*;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.authentication;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.csrf;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.*;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;

import com.lanveriq.server.enrollment.AuthenticatedEnrollmentTokenIssuer;
import com.lanveriq.server.enrollment.ConsoleEnrollmentRestController;
import com.lanveriq.server.enrollment.EnrollmentTokenIssuer;
import com.lanveriq.server.enrollment.EnrollmentSelectionService;
import com.lanveriq.server.enrollment.ReviewedDeviceCertificateRegistrationService;
import java.time.Duration;
import java.util.List;
import java.util.Optional;
import java.util.UUID;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.webmvc.test.autoconfigure.WebMvcTest;
import org.springframework.context.annotation.Import;
import org.springframework.boot.test.context.TestConfiguration;
import org.springframework.security.access.AccessDeniedException;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.security.config.annotation.web.configuration.EnableWebSecurity;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.context.ActiveProfiles;
import org.springframework.test.context.TestPropertySource;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.request.MockHttpServletRequestBuilder;

@WebMvcTest(controllers = ConsoleEnrollmentRestController.class)
@Import({ConsoleEnrollmentRestController.class, ConsoleEnrollmentHttpSecurityConfiguration.class,
        ConsoleEnrollmentSecurityWebMvcTest.Security.class})
@ActiveProfiles({"singleowner", "mtls"})
@TestPropertySource(properties = {"lanveriq.console.auth.enabled=true",
        "lanveriq.console.auth.origin=https://console.lanveriq.internal",
        "lanveriq.enrollment.console-http-enabled=true",
        "lanveriq.enrollment.notice-version=9",
        "lanveriq.client-cert-registration.enabled=true",
        "lanveriq.enrollment.registration-http-enabled=true",
        "lanveriq.enrollment.single-owner-id=00000000-0000-7000-8000-000000000001",
        "lanveriq.enrollment.single-owner-console-peer-sha256=4bf5122f344554c53bde2ebb8cd2b7e3d1600ad631c385a5d7cce23c7785459a",
        "lanveriq.device-directory.enabled=false", "lanveriq.device-directory.http-enabled=false",
        "lanveriq.agent.ingress.assertions-enabled=false",
        "server.ssl.enabled=true", "server.ssl.client-auth=need", "server.ssl.enabled-protocols=TLSv1.3"})
class ConsoleEnrollmentSecurityWebMvcTest {
    @TestConfiguration(proxyBeanMethods = false)
    @EnableWebSecurity
    static class Security {}

    @Autowired MockMvc mvc;
    @Autowired ConsoleEnrollmentRestController controller;
    @MockitoBean AdminAccountRepository accounts;
    @MockitoBean AuthenticatedEnrollmentTokenIssuer tokens;
    @MockitoBean EnrollmentSelectionService selection;
    @MockitoBean ReviewedDeviceCertificateRegistrationService registration;

    private static final UUID OWNER_ID = UUID.fromString("00000000-0000-7000-8000-000000000001");

    private UsernamePasswordAuthenticationToken admin() {
        return admin(UUID.randomUUID());
    }

    private UsernamePasswordAuthenticationToken admin(UUID id) {
        AdminPrincipal principal = mock(AdminPrincipal.class);
        when(principal.isEnabled()).thenReturn(true);
        when(principal.userId()).thenReturn(id);
        when(principal.sessionVersion()).thenReturn(3L);
        when(accounts.findById(id)).thenReturn(Optional.of(
                new AdminAccount(id, "synthetic-admin", "mock-hash", null, 3L)));
        return UsernamePasswordAuthenticationToken.authenticated(principal, null, List.of());
    }

    private MockHttpServletRequestBuilder issue(UUID group) {
        return post("/api/v1/enrollments").secure(true)
                .header("Host", "console.lanveriq.internal")
                .header("Origin", "https://console.lanveriq.internal")
                .contentType("application/json").content("{\"group_id\":\"" + group + "\"}");
    }

    @Test void selectionRequiresSessionAndReturnsOnlyServerProjection() throws Exception {
        UUID group = UUID.randomUUID();
        var request = get("/api/v1/enrollments/selection").secure(true)
                .header("Host", "console.lanveriq.internal");
        mvc.perform(request).andExpect(status().isUnauthorized());
        verifyNoInteractions(selection);
        when(selection.page(null, null)).thenReturn(new EnrollmentSelectionService.Selection(
                List.of(new EnrollmentSelectionService.Group(group, "synthetic-empty")),
                List.of(), false, false));
        mvc.perform(get("/api/v1/enrollments/selection").secure(true)
                .header("Host", "console.lanveriq.internal").with(authentication(admin())))
                .andExpect(status().isOk()).andExpect(header().string("Cache-Control", "no-store"))
                .andExpect(jsonPath("$.groups[0].id").value(group.toString()))
                .andExpect(jsonPath("$.pending").isEmpty());
        verify(selection).page(null, null);
    }

    @Test void cursorHeadersAreExactScopedAndNeverAcceptedOnMutations() throws Exception {
        UUID group = UUID.randomUUID();
        UUID device = UUID.randomUUID();
        var auth = admin();
        when(selection.page(group, device)).thenReturn(new EnrollmentSelectionService.Selection(
                List.of(), List.of(), false, false));
        mvc.perform(get("/api/v1/enrollments/selection").secure(true)
                .header("Host", "console.lanveriq.internal").with(authentication(auth))
                .header("X-Enrollment-Groups-After", group.toString())
                .header("X-Enrollment-Pending-After", device.toString()))
                .andExpect(status().isOk()).andExpect(header().string("Cache-Control", "no-store"));
        verify(selection).page(group, device);
        for (String malformed : List.of("", "1-1-1-1-1", "00000000-0000-0000-0000-000000000000",
                "AAAAAAAA-AAAA-AAAA-AAAA-AAAAAAAAAAAA", group + "," + device)) {
            mvc.perform(get("/api/v1/enrollments/selection").secure(true)
                    .header("Host", "console.lanveriq.internal").with(authentication(auth))
                    .header("X-Enrollment-Groups-After", malformed))
                    .andExpect(status().isBadRequest()).andExpect(content().string(""));
        }
        mvc.perform(get("/api/v1/enrollments/selection").secure(true)
                .header("Host", "console.lanveriq.internal").with(authentication(auth))
                .header("X-Enrollment-Pending-After", group.toString(), device.toString()))
                .andExpect(status().isBadRequest());
        mvc.perform(get("/api/v1/enrollments/selection?cursor=" + group).secure(true)
                .header("Host", "console.lanveriq.internal").with(authentication(auth)))
                .andExpect(status().isForbidden());
        mvc.perform(issue(group).with(authentication(auth)).with(csrf())
                .header("X-Enrollment-Groups-After", group.toString()))
                .andExpect(status().isForbidden());
        verifyNoMoreInteractions(selection);
        verifyNoInteractions(tokens, registration);
    }

    @Test void noSessionOrMissingCsrfCannotIssue() throws Exception {
        UUID group = UUID.randomUUID();
        mvc.perform(issue(group).with(csrf())).andExpect(status().isUnauthorized());
        mvc.perform(issue(group).with(authentication(admin()))).andExpect(status().isForbidden());
        verifyNoInteractions(tokens, registration);
    }

    @Test void preparationCannotEnableDevelopmentOrFallThroughToOrdinaryIssue() throws Exception {
        UUID group=UUID.randomUUID();
        var auth=admin();
        String prepare=ConsoleEnrollmentRestController.PREPARE_HEADER;
        mvc.perform(issue(group).header(prepare,"1").with(csrf()))
                .andExpect(status().isUnauthorized());
        mvc.perform(issue(group).header(prepare,"1").with(authentication(auth)))
                .andExpect(status().isForbidden());
        for(String value:List.of("1","0","true","")) {
            mvc.perform(issue(group).header(prepare,value).with(authentication(auth)).with(csrf()))
                    .andExpect(status().isNotFound()).andExpect(content().string(""));
        }
        mvc.perform(issue(group).header(prepare,"1","1").with(authentication(auth)).with(csrf()))
                .andExpect(status().isNotFound());
        mvc.perform(get("/api/v1/enrollments/selection").secure(true)
                .header("Host","console.lanveriq.internal").header(prepare,"1").with(authentication(auth)))
                .andExpect(status().isForbidden());
        verifyNoInteractions(tokens,registration,selection);
    }

    @Test void authorizedIssueUsesServerNoticeAndFixedTtlAndNoStore() throws Exception {
        UUID group = UUID.randomUUID();
        var issued = mock(EnrollmentTokenIssuer.IssuedToken.class);
        when(issued.id()).thenReturn(UUID.randomUUID());
        when(issued.plaintext()).thenReturn("synthetic-token");
        when(issued.lifetime()).thenReturn(Duration.ofMinutes(5));
        when(tokens.issue(group, 9L, Duration.ofMinutes(5))).thenReturn(issued);
        mvc.perform(issue(group).with(authentication(admin())).with(csrf()))
                .andExpect(status().isCreated()).andExpect(header().string("Cache-Control", "no-store"))
                .andExpect(jsonPath("$.token").value("synthetic-token"))
                .andExpect(jsonPath("$.policy_notice_version").value(9))
                .andExpect(jsonPath("$.expires_in_seconds").value(300));
        verify(tokens).issue(group, 9L, Duration.ofMinutes(5));
    }

    @Test void scopeDenialAndWrongHostDoNotDiscloseGroup() throws Exception {
        UUID group = UUID.randomUUID();
        when(tokens.issue(group, 9L, Duration.ofMinutes(5))).thenThrow(new AccessDeniedException("synthetic"));
        mvc.perform(issue(group).with(authentication(admin())).with(csrf()))
                .andExpect(status().isNotFound()).andExpect(content().string(""));
        mvc.perform(issue(group).header("Host", "agent.lanveriq.internal")
                .with(authentication(admin())).with(csrf())).andExpect(status().isForbidden());
        verify(tokens, times(1)).issue(group, 9L, Duration.ofMinutes(5));
    }

    @Test void reviewAndRegistrationUseExactDeviceAndDigest() throws Exception {
        UUID device = UUID.randomUUID();
        var auth = admin(OWNER_ID);
        String digest = "a".repeat(64);
        when(registration.prepareReview(device)).thenReturn(new ReviewedDeviceCertificateRegistrationService.ReviewRequest(
                device, UUID.randomUUID(), "public-csr", digest, "b".repeat(64)));
        mvc.perform(get("/api/v1/devices/{id}/enrollment-csr", device).secure(true)
                .header("Host", "console.lanveriq.internal").with(authentication(auth)))
                .andExpect(status().isOk()).andExpect(jsonPath("$.csrSha256").value(digest));
        when(registration.registerForSingleOwnerCsr(OWNER_ID, device, digest, "public-leaf"))
                .thenReturn(new ReviewedDeviceCertificateRegistrationService.RegisteredCertificate(
                        device, "c".repeat(64), java.time.Instant.parse("2027-01-01T00:00:00Z")));
        var registrationRequest = post("/api/v1/devices/{id}/client-certificates", device).secure(true)
                .with(request -> {
                    request.setScheme("https");
                    return request;
                })
                .header("Host", "console.lanveriq.internal")
                .header("Origin", "https://console.lanveriq.internal").with(authentication(auth)).with(csrf())
                .contentType("application/json").content("{\"csr_sha256\":\"" + digest
                        + "\",\"certificate_chain_pem\":\"public-leaf\"}");
        mvc.perform(registrationRequest).andExpect(status().isNotFound());
        verify(registration, never()).registerForSingleOwnerCsr(any(), any(), any(), any());

        var peer = mock(java.security.cert.X509Certificate.class);
        when(peer.getEncoded()).thenReturn(new byte[]{1});
        mvc.perform(registrationRequest.requestAttr("jakarta.servlet.request.X509Certificate",
                        new java.security.cert.X509Certificate[]{peer}))
                .andExpect(status().isCreated());
        verify(registration).registerForSingleOwnerCsr(OWNER_ID, device, digest, "public-leaf");
    }

    @Test void insecureTransportAndOversizeBodyAreRejected() throws Exception {
        UUID group = UUID.randomUUID();
        var auth = admin();
        mvc.perform(issue(group).secure(false).with(authentication(auth)).with(csrf()))
                .andExpect(status().isForbidden());
        mvc.perform(issue(group).content("x".repeat(65537)).with(authentication(auth)).with(csrf()))
                .andExpect(status().isPayloadTooLarge());
        verifyNoInteractions(tokens, registration);
    }
}
