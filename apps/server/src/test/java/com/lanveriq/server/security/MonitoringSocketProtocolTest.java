package com.lanveriq.server.security;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;

import java.util.List;
import java.util.Set;
import java.util.UUID;
import jakarta.persistence.EntityManager;
import jakarta.persistence.Query;
import org.junit.jupiter.api.Test;
import org.springframework.mock.web.MockHttpSession;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.security.core.context.SecurityContextImpl;
import org.springframework.security.web.context.HttpSessionSecurityContextRepository;

class MonitoringSocketProtocolTest {
    private static final UUID DEVICE = UUID.fromString("00000000-0000-7000-8000-000000000001");

    private static String frame(String ids) {
        return "{\"protocol_version\":1,\"type\":\"subscribe\",\"request_id\":\"r1\",\"device_ids\":" + ids + "}";
    }

    @Test
    void onlyCanonicalBoundedReadOnlySubscriptionFrames() {
        String id = "\"" + DEVICE + "\"";
        var request = MonitoringSocketProtocol.parse(frame("[" + id + "]"));
        assertEquals(Set.of(DEVICE), request.deviceIds());
        assertEquals("r1", request.requestId());
        assertTrue(MonitoringSocketProtocol.parse(frame("[]")).deviceIds().isEmpty());
        for (String invalid : List.of(
                frame("[" + id + "," + id + "]"),
                frame("[\"00000000-0000-0000-0000-000000000000\"]"),
                frame("[\"1-1-1-1-1\"]"), frame("[1]"),
                frame("[]").replace("subscribe", "remote.command"),
                frame("[]").replace("\"protocol_version\":1", "\"protocol_version\":1.0"),
                frame("[]").replace("\"protocol_version\":1", "\"protocol_version\":1,\"protocol_version\":1"),
                frame("[]") + "{}", frame("[]").replace("\"r1\"", "\"r1\",\"token\":\"secret\""),
                " ".repeat(4097) + frame("[]"))) {
            assertThrows(IllegalArgumentException.class, () -> MonitoringSocketProtocol.parse(invalid));
        }
        String eleven = java.util.stream.IntStream.range(1, 12)
                .mapToObj(i -> "\"" + new UUID(1, i) + "\"").collect(java.util.stream.Collectors.joining(","));
        assertThrows(IllegalArgumentException.class, () -> MonitoringSocketProtocol.parse(frame("[" + eleven + "]")));
    }

    @Test
    void actualHttpSessionCannotSurviveLogoutIdentityOrVersionChange() {
        UUID actor = UUID.randomUUID();
        var admin = new AdminPrincipal(actor, "synthetic", "hash", true, 3);
        var session = new MockHttpSession();
        session.setMaxInactiveInterval(900);
        String key = HttpSessionSecurityContextRepository.SPRING_SECURITY_CONTEXT_KEY;
        session.setAttribute(key, new SecurityContextImpl(
                UsernamePasswordAuthenticationToken.authenticated(admin, null, List.of())));
        var bound = new MonitoringSocketSession(session, session.getId(), admin);
        assertTrue(bound.current());
        var changed = new AdminPrincipal(actor, "synthetic", "hash", true, 4);
        session.setAttribute(key, new SecurityContextImpl(
                UsernamePasswordAuthenticationToken.authenticated(changed, null, List.of())));
        assertFalse(bound.current());
        session.setAttribute(key, new SecurityContextImpl(
                UsernamePasswordAuthenticationToken.authenticated(admin, null, List.of())));
        assertTrue(bound.current());
        session.invalidate();
        assertFalse(bound.current());
    }

    @Test
    void wholeSetRequiresOneFreshScopedQueryAndNoPartialGrant() {
        var manager = mock(EntityManager.class);
        var schema = mock(Query.class, RETURNS_SELF);
        var query = mock(Query.class, RETURNS_SELF);
        when(manager.createNativeQuery(startsWith("SELECT pg_catalog.to_regclass"))).thenReturn(schema);
        when(manager.createNativeQuery(argThat(sql -> sql.contains("u.session_version=:version")))).thenReturn(query);
        when(schema.getSingleResult()).thenReturn(false);
        when(query.getSingleResult()).thenReturn(true, false);
        var authorization = new MonitoringSocketAuthorization(manager);
        var admin = new AdminPrincipal(UUID.randomUUID(), "synthetic", "hash", true, 7);
        assertTrue(authorization.allowed(admin, Set.of(DEVICE)));
        assertFalse(authorization.allowed(admin, Set.of(DEVICE)));
        verify(manager, times(2)).createNativeQuery(startsWith("SELECT pg_catalog.to_regclass"));
        verify(manager, times(2)).createNativeQuery(argThat(sql ->
                sql.contains("u.session_version=:version") && sql.contains("s.device_group_id=d.group_id")
                        && sql.contains("= :requested")));
        verify(query, times(2)).setParameter("version", 7L);
        verify(query, times(2)).setParameter("roles", AdminAction.VIEW_HEALTH.allowedRoleCodes());
        verify(query, times(2)).setParameter("requested", 1L);
        verify(query, times(2)).getSingleResult();
        verify(schema, times(2)).getSingleResult();
    }

    @Test
    void durableFenceDoesNotDependOnWriteFlagAndMissingSchemaFailsClosed() {
        var manager = mock(EntityManager.class);
        var schema = mock(Query.class, RETURNS_SELF);
        var query = mock(Query.class, RETURNS_SELF);
        when(manager.createNativeQuery(startsWith("SELECT pg_catalog.to_regclass"))).thenReturn(schema);
        when(manager.createNativeQuery(argThat(sql -> sql.contains("u.session_version=:version")))).thenReturn(query);
        when(schema.getSingleResult()).thenReturn(true, false);
        when(query.getSingleResult()).thenReturn(false);
        var authorization = new MonitoringSocketAuthorization(manager);
        var admin = new AdminPrincipal(UUID.randomUUID(), "synthetic", "hash", true, 7);
        assertFalse(authorization.allowed(admin, Set.of(DEVICE)));
        verify(manager).createNativeQuery(argThat(sql -> sql.contains("public.admin_device_transfer")
                && sql.contains("t.state='source_revoked'") && sql.contains("s.device_group_id=d.group_id")));
        org.springframework.test.util.ReflectionTestUtils.setField(authorization,"transferEnabled",true);
        assertFalse(authorization.allowed(admin, Set.of(DEVICE)));
        verify(query, times(1)).getSingleResult();
    }
}
