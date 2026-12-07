package com.lanveriq.server.security;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;

import java.nio.ByteBuffer;
import java.util.List;
import java.util.concurrent.atomic.AtomicLong;
import java.util.concurrent.TimeUnit;
import org.springframework.web.socket.PingMessage;
import org.springframework.web.socket.PongMessage;
import org.springframework.web.socket.CloseStatus;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import java.util.concurrent.CopyOnWriteArrayList;
import org.junit.jupiter.api.Test;
import org.springframework.mock.web.MockHttpSession;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.security.core.context.SecurityContextImpl;
import org.springframework.security.web.context.HttpSessionSecurityContextRepository;
import org.springframework.web.socket.TextMessage;
import org.springframework.web.socket.WebSocketSession;

class MonitoringSocketDispatchTest {
    @Test
    void onlySubscribedAuthorizedCommitTriggersValueFreeRefreshAndRevocationCloses() throws Exception {
        var authorization = mock(MonitoringSocketAuthorization.class);
        var admin = new AdminPrincipal(UUID.randomUUID(), "synthetic", "hash", true, 1);
        UUID device = UUID.randomUUID();
        var session = new MockHttpSession();
        session.setMaxInactiveInterval(900);
        session.setAttribute(HttpSessionSecurityContextRepository.SPRING_SECURITY_CONTEXT_KEY,
                new SecurityContextImpl(UsernamePasswordAuthenticationToken.authenticated(admin, null, List.of())));
        var identity = new MonitoringSocketSession(session, session.getId(), admin);
        var socket = mock(WebSocketSession.class);
        when(socket.getId()).thenReturn("synthetic-socket");
        when(socket.isOpen()).thenReturn(true);
        when(socket.getAttributes()).thenReturn(Map.of(MonitoringSocketSession.ATTRIBUTE, identity));
        when(authorization.allowed(admin, Set.of())).thenReturn(true);
        when(authorization.allowed(admin, Set.of(device))).thenReturn(true);
        var messages = new CopyOnWriteArrayList<String>();
        doAnswer(invocation -> {
            messages.add(((TextMessage) invocation.getArgument(0)).getPayload());
            return null;
        }).when(socket).sendMessage(any());
        try (var handler = new MonitoringSocketHandler(authorization)) {
            handler.afterConnectionEstablished(socket);
            handler.handleTextMessage(socket, new TextMessage(
                    "{\"protocol_version\":1,\"type\":\"subscribe\",\"request_id\":\"r1\",\"device_ids\":[\""
                    + device + "\"]}"));
            assertEquals(2, messages.size());
            handler.committed(UUID.randomUUID());
            Thread.sleep(350);
            assertEquals(2, messages.size());
            for (int i = 0; i < 100; i++) handler.committed(device);
            await(() -> messages.stream().anyMatch(s -> s.contains("committed_health_change")));
            assertTrue(messages.stream().filter(s -> s.contains("committed_health_change"))
                    .noneMatch(s -> s.contains(device.toString())));
            when(authorization.allowed(admin, Set.of(device))).thenReturn(false);
            handler.committed(device);
            await(() -> mockingDetails(socket).getInvocations().stream()
                    .anyMatch(call -> call.getMethod().getName().equals("close")));
            verify(socket, atLeastOnce()).close(org.springframework.web.socket.CloseStatus.POLICY_VIOLATION);
        }
    }

    @Test
    void matchingPongRenewsLivenessAndMissingPongClosesWithoutFabricatingDeviceStatus() throws Exception {
        var authorization = mock(MonitoringSocketAuthorization.class);
        var admin = new AdminPrincipal(UUID.randomUUID(), "synthetic", "hash", true, 1);
        var session = new MockHttpSession();
        session.setMaxInactiveInterval(900);
        session.setAttribute(HttpSessionSecurityContextRepository.SPRING_SECURITY_CONTEXT_KEY,
                new SecurityContextImpl(UsernamePasswordAuthenticationToken.authenticated(admin, null, List.of())));
        var socket = mock(WebSocketSession.class);
        when(socket.getId()).thenReturn("synthetic-liveness");
        when(socket.isOpen()).thenReturn(true);
        when(socket.getAttributes()).thenReturn(Map.of(MonitoringSocketSession.ATTRIBUTE,
                new MonitoringSocketSession(session, session.getId(), admin)));
        when(authorization.allowed(admin, Set.of())).thenReturn(true);
        var pings = new CopyOnWriteArrayList<Long>();
        var messages = new CopyOnWriteArrayList<String>();
        doAnswer(invocation -> {
            Object message = invocation.getArgument(0);
            if (message instanceof PingMessage ping) pings.add(ping.getPayload().asReadOnlyBuffer().getLong());
            if (message instanceof TextMessage text) messages.add(text.getPayload());
            return null;
        }).when(socket).sendMessage(any());
        var clock = new AtomicLong(TimeUnit.SECONDS.toNanos(1));
        try (var handler = new MonitoringSocketHandler(authorization, clock::get)) {
            handler.afterConnectionEstablished(socket);
            handler.handleTextMessage(socket, new TextMessage(
                    "{\"protocol_version\":1,\"type\":\"subscribe\",\"request_id\":\"r1\",\"device_ids\":[]}"));
            clock.addAndGet(TimeUnit.SECONDS.toNanos(30));
            await(() -> pings.size() == 1);
            handler.handlePongMessage(socket, new PongMessage(ByteBuffer.allocate(Long.BYTES)
                    .putLong(pings.getFirst()).flip()));
            clock.addAndGet(TimeUnit.SECONDS.toNanos(30));
            await(() -> pings.size() == 2 && messages.stream().anyMatch(s -> s.contains("periodic_reconciliation")));
            // A mismatched payload cannot extend the outstanding deadline.
            handler.handlePongMessage(socket, new PongMessage(ByteBuffer.allocate(Long.BYTES)
                    .putLong(pings.getLast() + 1).flip()));
            clock.addAndGet(TimeUnit.SECONDS.toNanos(90));
            await(() -> mockingDetails(socket).getInvocations().stream()
                    .anyMatch(call -> call.getMethod().getName().equals("close")));
            verify(socket, atLeastOnce()).close(CloseStatus.SESSION_NOT_RELIABLE);
            assertTrue(messages.stream().noneMatch(s -> s.contains("device.status.changed")));
        }
    }

    @Test
    void idleLeaseRevokesWholeSubscriptionWithoutAnyCommittedHint() throws Exception {
        var authorization = mock(MonitoringSocketAuthorization.class);
        var admin = new AdminPrincipal(UUID.randomUUID(), "synthetic", "hash", true, 1);
        var device = UUID.randomUUID();
        var session = new MockHttpSession();
        session.setMaxInactiveInterval(900);
        session.setAttribute(HttpSessionSecurityContextRepository.SPRING_SECURITY_CONTEXT_KEY,
                new SecurityContextImpl(UsernamePasswordAuthenticationToken.authenticated(admin, null, List.of())));
        var socket = mock(WebSocketSession.class);
        when(socket.getId()).thenReturn("synthetic-idle-lease");
        when(socket.isOpen()).thenReturn(true);
        when(socket.getAttributes()).thenReturn(Map.of(MonitoringSocketSession.ATTRIBUTE,
                new MonitoringSocketSession(session, session.getId(), admin)));
        when(authorization.allowed(admin, Set.of())).thenReturn(true);
        when(authorization.allowed(admin, Set.of(device))).thenReturn(true);
        var messages = new CopyOnWriteArrayList<String>();
        doAnswer(invocation -> {
            if (invocation.getArgument(0) instanceof TextMessage text) messages.add(text.getPayload());
            return null;
        }).when(socket).sendMessage(any());
        var clock = new AtomicLong(TimeUnit.SECONDS.toNanos(1));
        try (var handler = new MonitoringSocketHandler(authorization, clock::get)) {
            handler.afterConnectionEstablished(socket);
            handler.handleTextMessage(socket, new TextMessage(
                    "{\"protocol_version\":1,\"type\":\"subscribe\",\"request_id\":\"r1\",\"device_ids\":[\""
                    + device + "\"]}"));
            assertEquals(2, messages.size());
            // No publish/heartbeat is needed to discover lost scope.
            when(authorization.allowed(admin, Set.of(device))).thenReturn(false);
            clock.addAndGet(TimeUnit.SECONDS.toNanos(15));
            await(() -> mockingDetails(socket).getInvocations().stream()
                    .anyMatch(call -> call.getMethod().getName().equals("close")));
            verify(socket, atLeastOnce()).close(CloseStatus.POLICY_VIOLATION);
            assertEquals(2, messages.size());
            verify(authorization, atLeast(2)).allowed(admin, Set.of(device));
        }
    }

    @Test
    void sixthConnectionForSameAdministratorDeniedAndClosedSlotReusable() throws Exception {
        var authorization = mock(MonitoringSocketAuthorization.class);
        var admin = new AdminPrincipal(UUID.randomUUID(), "synthetic", "hash", true, 1);
        var session = new MockHttpSession();
        session.setMaxInactiveInterval(900);
        session.setAttribute(HttpSessionSecurityContextRepository.SPRING_SECURITY_CONTEXT_KEY,
                new SecurityContextImpl(UsernamePasswordAuthenticationToken.authenticated(admin, null, List.of())));
        var identity = new MonitoringSocketSession(session, session.getId(), admin);
        when(authorization.allowed(admin, Set.of())).thenReturn(true);
        var sockets = new java.util.ArrayList<WebSocketSession>();
        for (int i = 0; i < 7; i++) {
            var socket = mock(WebSocketSession.class);
            when(socket.getId()).thenReturn("synthetic-cap-" + i);
            when(socket.isOpen()).thenReturn(true);
            when(socket.getAttributes()).thenReturn(Map.of(MonitoringSocketSession.ATTRIBUTE, identity));
            sockets.add(socket);
        }
        try (var handler = new MonitoringSocketHandler(authorization, () -> 1L)) {
            for (int i = 0; i < 5; i++) {
                handler.afterConnectionEstablished(sockets.get(i));
                verify(sockets.get(i)).sendMessage(any(TextMessage.class));
            }
            handler.afterConnectionEstablished(sockets.get(5));
            verify(sockets.get(5)).close(CloseStatus.POLICY_VIOLATION);
            verify(sockets.get(5), never()).sendMessage(any());
            handler.afterConnectionClosed(sockets.getFirst(), CloseStatus.NORMAL);
            handler.afterConnectionEstablished(sockets.get(6));
            verify(sockets.get(6)).sendMessage(any(TextMessage.class));
        }
    }

    private static void await(java.util.function.BooleanSupplier condition) throws InterruptedException {
        long deadline = System.nanoTime() + java.util.concurrent.TimeUnit.SECONDS.toNanos(5);
        while (!condition.getAsBoolean() && System.nanoTime() < deadline) Thread.sleep(20);
        assertTrue(condition.getAsBoolean());
    }
}
