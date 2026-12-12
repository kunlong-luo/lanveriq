package com.lanveriq.server.events;

import static org.junit.jupiter.api.Assertions.assertArrayEquals;
import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.mockito.Mockito.when;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.header;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import jakarta.servlet.http.HttpServletRequest;
import java.nio.charset.StandardCharsets;
import java.util.Arrays;
import java.util.Set;
import java.util.UUID;
import org.junit.jupiter.api.Test;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.context.annotation.Profile;
import org.springframework.http.MediaType;
import org.springframework.test.web.servlet.setup.MockMvcBuilders;
import tools.jackson.databind.json.JsonMapper;

/** L1 only. Mock ingress/repository do not establish real TLS or PG18 acceptance. */
class AgentEventBatchRestControllerTest {
    private final UUID device = UUID.randomUUID();
    private final UUID eventId = UUID.randomUUID();
    private final UUID batchId = UUID.randomUUID();
    private final VerifiedDeviceCertificate identity =
            new VerifiedDeviceCertificate(device, "a".repeat(64));
    private final AgentIngressAssertionPolicy ingress =
            mock(AgentIngressAssertionPolicy.class);
    private final EventIngestionRepository repository = mock(EventIngestionRepository.class);
    private final DeviceEventIngestionService service =
            new DeviceEventIngestionService(repository, JsonMapper.builder().build());
    private final AgentEventBatchRestController controller =
            new AgentEventBatchRestController(ingress, service);

    private String path() {
        return "/api/v1/devices/" + device + "/event-batches";
    }

    private String json() {
        return """
                {"schema_version":1,"batch_id":"%s","device_id":"%s","events":[
                  {"event_id":"%s","device_sequence":1,"schema_version":1,
                   "source":"agent_transport","event_type":"collection_gap","policy_version":1,
                   "occurred_at":"2026-10-30T09:00:00Z",
                   "payload":{"affected_source":"agent_transport","reason":"quota_exceeded",
                    "range_start":"2026-10-30T08:57:00Z","range_end":"2026-10-30T09:00:00Z"}}]}
                """.formatted(batchId, device, eventId);
    }

    private void trustIngress() {
        when(ingress.resolve(any(HttpServletRequest.class), eq(device), eq("event-batches")))
                .thenReturn(identity);
    }

    @Test
    void bothRouteAndChainRequireMtlSNonProdAndExplicitOptIn() {
        for (Class<?> component : new Class<?>[]{
                AgentEventBatchRestController.class,
                AgentEventBatchHttpSecurityConfiguration.class}) {
            var condition = component.getAnnotation(ConditionalOnProperty.class);
            assertEquals(Set.of("lanveriq.agent.ingress.assertions-enabled",
                    "lanveriq.agent.event-batches.http-enabled"), Set.of(condition.name()));
            assertEquals("true", condition.havingValue());
            assertFalse(condition.matchIfMissing());
            assertArrayEquals(new String[]{"mtls & !prod"},
                    component.getAnnotation(Profile.class).value());
        }
    }

    @Test
    void operationalGapUsesExistingServiceAndReturnsExactNoStoreAck() throws Exception {
        trustIngress();
        MockMvcBuilders.standaloneSetup(controller).build()
                .perform(post(path()).contentType(MediaType.APPLICATION_JSON).content(json()))
                .andExpect(status().isOk())
                .andExpect(header().string("Cache-Control", "no-store"))
                .andExpect(jsonPath("$.schema_version").value(1))
                .andExpect(jsonPath("$.accepted_sequences.length()").value(1))
                .andExpect(jsonPath("$.accepted_sequences[0]").value(1));
        verify(repository).appendOrVerify(eq(identity), any());
    }

    @Test
    void untrustedPeerIsRejectedEvenWhenBodyIsMalformed() throws Exception {
        when(ingress.resolve(any(HttpServletRequest.class), eq(device), eq("event-batches")))
                .thenThrow(new SecurityException("untrusted"));
        MockMvcBuilders.standaloneSetup(controller).build()
                .perform(post(path()).contentType(MediaType.APPLICATION_JSON).content("{"))
                .andExpect(status().isForbidden())
                .andExpect(header().string("Cache-Control", "no-store"));
        verifyNoInteractions(repository);
    }

    @Test
    void malformedUnknownDuplicateTrailingAndSyntheticInputsNeverReachRepository()
            throws Exception {
        trustIngress();
        var mvc = MockMvcBuilders.standaloneSetup(controller).build();
        for (String invalid : new String[]{
                "{", "null", json() + "{}", json().replaceFirst(
                        "\"schema_version\":1", "\"schema_version\":1,\"schema_version\":1"),
                json().replaceFirst("\"schema_version\":1", "\"schema_version\":1,\"extra\":1"),
                json().replace("\"source\":\"agent_transport\"", "\"source\":\"synthetic_test\"")
                        .replace("\"event_type\":\"collection_gap\"", "\"event_type\":\"protocol_fixture\""),
                json().replace(device.toString(), UUID.randomUUID().toString())}) {
            mvc.perform(post(path()).contentType(MediaType.APPLICATION_JSON).content(invalid))
                    .andExpect(status().isBadRequest())
                    .andExpect(header().string("Cache-Control", "no-store"));
        }
        verifyNoInteractions(repository);
    }

    @Test
    void rawLimitAlsoAppliesToUnknownLengthAndNonCanonicalEncoding() throws Exception {
        trustIngress();
        var mvc = MockMvcBuilders.standaloneSetup(controller).build();
        byte[] valid = json().getBytes(StandardCharsets.UTF_8);
        byte[] atLimit = Arrays.copyOf(valid, DeviceEventBatchPolicy.MAX_BYTES);
        Arrays.fill(atLimit, valid.length, atLimit.length, (byte) ' ');
        mvc.perform(post(path()).contentType(MediaType.APPLICATION_JSON).content(atLimit))
                .andExpect(status().isOk());
        byte[] overLimit = Arrays.copyOf(atLimit, atLimit.length + 1);
        overLimit[overLimit.length - 1] = ' ';
        // MockMvc's ordinary length is known. Invoke the same request path
        // with an unknown length to exercise the actual bounded read.
        var request = new org.springframework.mock.web.MockHttpServletRequest() {
            @Override public long getContentLengthLong() { return -1; }
        };
        request.setContent(overLimit);
        when(ingress.resolve(eq(request), eq(device), eq("event-batches"))).thenReturn(identity);
        var rejected = org.junit.jupiter.api.Assertions.assertThrows(DeviceBatchRejection.class,
                () -> controller.accept(request, device));
        assertEquals(DeviceBatchRejection.Reason.REQUEST_TOO_LARGE, rejected.reason());
        mvc.perform(post(path()).contentType(MediaType.APPLICATION_JSON).content(overLimit))
                .andExpect(status().isPayloadTooLarge());
        mvc.perform(post(path()).contentType(MediaType.APPLICATION_JSON)
                        .header("Content-Encoding", "gzip").content(valid))
                .andExpect(status().isBadRequest());
        mvc.perform(post(path()).contentType(MediaType.APPLICATION_JSON)
                        .content(new byte[]{(byte) 0xc3, (byte) 0x28}))
                .andExpect(status().isBadRequest());
        verify(repository).appendOrVerify(eq(identity), any());
    }

    @Test
    void revokedCredentialAndSequenceConflictReturnNoAckOrSensitiveDetails() throws Exception {
        trustIngress();
        var mvc = MockMvcBuilders.standaloneSetup(controller).build();
        for (var reason : new DeviceBatchRejection.Reason[]{
                DeviceBatchRejection.Reason.REVOKED_DEVICE,
                DeviceBatchRejection.Reason.SEQUENCE_CONFLICT}) {
            org.mockito.Mockito.doThrow(new DeviceBatchRejection(reason))
                    .when(repository).appendOrVerify(eq(identity), any());
            mvc.perform(post(path()).contentType(MediaType.APPLICATION_JSON).content(json()))
                    .andExpect(status().is(reason == DeviceBatchRejection.Reason.REVOKED_DEVICE
                            ? 403 : 409))
                    .andExpect(header().string("Cache-Control", "no-store"))
                    .andExpect(result -> assertEquals("", result.getResponse().getContentAsString()));
        }
    }
}
