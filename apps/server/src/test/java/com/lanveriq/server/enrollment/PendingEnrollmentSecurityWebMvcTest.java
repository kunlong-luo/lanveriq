package com.lanveriq.server.enrollment;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;
import java.security.MessageDigest;
import java.security.cert.X509Certificate;
import java.util.HexFormat;
import java.util.UUID;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.webmvc.test.autoconfigure.WebMvcTest;
import org.springframework.boot.test.context.TestConfiguration;
import org.springframework.context.annotation.Import;
import org.springframework.security.config.annotation.web.configuration.EnableWebSecurity;
import org.springframework.test.context.TestPropertySource;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.request.MockHttpServletRequestBuilder;

@WebMvcTest(controllers = PendingEnrollmentRestController.class)
@Import({PendingEnrollmentRestController.class, EnrollmentIngressSecurityConfiguration.class,
        PendingEnrollmentSecurityWebMvcTest.Security.class})
@TestPropertySource(properties = {"lanveriq.enrollment.pairing-http-enabled=true",
        "lanveriq.enrollment.notice-version=9",
        "lanveriq.enrollment.expected-host=enroll.lanveriq.internal",
        "lanveriq.enrollment.trusted-proxy-cert-sha256=2cf24dba5fb0a30e26e83b2ac5b9e29e1b161e5c1fa7425e73043362938b9824",
        "server.ssl.enabled=true", "server.ssl.client-auth=need", "server.ssl.trust-store=synthetic",
        "server.ssl.key-store=synthetic", "server.address=127.0.0.1", "server.port=8443",
        "server.ssl.enabled-protocols=TLSv1.3", "server.request.header.forwarded.strategy=none"})
class PendingEnrollmentSecurityWebMvcTest {
    @TestConfiguration(proxyBeanMethods = false)
    @EnableWebSecurity
    static class Security {}
    @Autowired MockMvc mvc;
    @MockitoBean PendingEnrollmentService service;
    static final String TOKEN = "A".repeat(43);

    private X509Certificate[] peer(String text) throws Exception {
        X509Certificate cert = mock(X509Certificate.class);
        when(cert.getEncoded()).thenReturn(text.getBytes(java.nio.charset.StandardCharsets.US_ASCII));
        return new X509Certificate[]{cert};
    }

    private MockHttpServletRequestBuilder request() throws Exception {
        return post(EnrollmentIngressGuard.PATH).secure(true)
                .with(req -> {req.setScheme("https");req.setRemoteAddr("127.0.0.1");return req;})
                .header("Host", "enroll.lanveriq.internal")
                .requestAttr("jakarta.servlet.request.X509Certificate", peer("hello"))
                .contentType("application/json").content(body(9));
    }

    private String body(long notice) {
        return "{\"schema_version\":1,\"token\":\""+TOKEN+"\",\"agent_version\":\"0.1.0\","
                +"\"os\":{\"family\":\"linux\",\"arch\":\"x86_64\"},\"capabilities\":{},"
                +"\"csr_pem\":\"synthetic-public-csr\",\"policy_notice_version\":"+notice+"}";
    }

    @Test void forwardedHeadersRemainExplicitlyDisabledForEnrollment() {
        var env = new org.springframework.mock.env.MockEnvironment()
                .withProperty("server.ssl.enabled", "true")
                .withProperty("server.ssl.client-auth", "need")
                .withProperty("server.ssl.trust-store", "synthetic")
                .withProperty("server.ssl.key-store", "synthetic")
                .withProperty("server.address", "127.0.0.1")
                .withProperty("server.port", "8443")
                .withProperty("server.ssl.enabled-protocols", "TLSv1.3")
                .withProperty("server.request.header.forwarded.strategy", "none")
                .withProperty("lanveriq.enrollment.expected-host", "enroll.lanveriq.internal")
                .withProperty("lanveriq.enrollment.trusted-proxy-cert-sha256", "a".repeat(64));
        assertNotNull(EnrollmentIngressSecurityConfiguration.guard(env));
        for (String strategy : new String[]{"web-server", "native", "framework", ""}) {
            env.withProperty("server.request.header.forwarded.strategy", strategy);
            assertThrows(IllegalStateException.class,
                    () -> EnrollmentIngressSecurityConfiguration.guard(env));
        }
        env.withProperty("server.request.header.forwarded.strategy", "none")
                .withProperty("server.forward-headers-strategy", "none");
        assertThrows(IllegalStateException.class,
                () -> EnrollmentIngressSecurityConfiguration.guard(env));
    }

    @Test void validPinnedIngressReturnsPendingOnlyWithoutSession() throws Exception {
        UUID id = UUID.randomUUID();
        when(service.register(TOKEN,9,"synthetic-public-csr"))
                .thenReturn(new PendingEnrollmentRepository.PendingDevice(id,UUID.randomUUID()));
        var response = mvc.perform(request()).andExpect(status().isAccepted())
                .andExpect(header().string("Cache-Control","no-store"))
                .andExpect(jsonPath("$.device_id").value(id.toString()))
                .andExpect(jsonPath("$.enrollment_state").value("pending_certificate"))
                .andReturn();
        assertNull(response.getRequest().getSession(false));
        assertFalse(response.getResponse().getContentAsString().contains(TOKEN));
    }

    @Test void wrongPeerHostBrowserOrAssertionCannotReachService() throws Exception {
        mvc.perform(request().requestAttr("jakarta.servlet.request.X509Certificate",peer("wrong")))
                .andExpect(status().isForbidden());
        mvc.perform(request().header("Host","console.lanveriq.internal")).andExpect(status().isForbidden());
        mvc.perform(request().header("Origin","https://enroll.lanveriq.internal")).andExpect(status().isForbidden());
        mvc.perform(request().header("X_Lanveriq_Verified_Client_Fingerprint","a".repeat(64)))
                .andExpect(status().isForbidden());
        verifyNoInteractions(service);
    }

    @Test void staleNoticeAndOversizeNeverConsumeToken() throws Exception {
        mvc.perform(request().content(body(8))).andExpect(status().isBadRequest());
        mvc.perform(request().content("x".repeat(32769))).andExpect(status().isPayloadTooLarge());
        verifyNoInteractions(service);
    }

    @Test void usedOrUnknownTokenDoesNotRevealIdentity() throws Exception {
        when(service.register(TOKEN,9,"synthetic-public-csr"))
                .thenThrow(new org.springframework.security.access.AccessDeniedException("synthetic"));
        mvc.perform(request()).andExpect(status().isForbidden()).andExpect(content().string(""));
    }
}
