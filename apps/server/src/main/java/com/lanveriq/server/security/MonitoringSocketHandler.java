package com.lanveriq.server.security;

import java.io.IOException;
import java.util.HashSet;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import java.util.concurrent.ArrayBlockingQueue;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.RejectedExecutionException;
import java.util.concurrent.ThreadPoolExecutor;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.Executors;
import java.util.concurrent.ScheduledExecutorService;
import java.util.concurrent.TimeUnit;
import org.springframework.web.socket.BinaryMessage;
import org.springframework.web.socket.CloseStatus;
import org.springframework.web.socket.TextMessage;
import org.springframework.web.socket.WebSocketSession;
import org.springframework.web.socket.handler.ConcurrentWebSocketSessionDecorator;
import org.springframework.web.socket.handler.TextWebSocketHandler;

/** Native subscription admission and bounded after-commit REST refresh hints.
 * The existing HTTP session and fresh database grants are mandatory.
 */
final class MonitoringSocketHandler extends TextWebSocketHandler implements AutoCloseable {
    static final int MAX_CONNECTIONS = 32;
    static final int MAX_PER_USER = 5;
    private final MonitoringSocketAuthorization authorization;
    private final Map<String, Connection> connections = new ConcurrentHashMap<>();
    private final ScheduledExecutorService leases = Executors.newSingleThreadScheduledExecutor(
            Thread.ofPlatform().daemon().name("monitoring-ws-lease").factory());
    // Fixed workers and one scheduled drain per connection; no unbounded
    // executor queue and no network/DB work on the committing Agent thread.
    private final ThreadPoolExecutor dispatch = new ThreadPoolExecutor(
            4, 4, 0, TimeUnit.MILLISECONDS, new ArrayBlockingQueue<>(MAX_CONNECTIONS),
            Thread.ofPlatform().daemon().name("monitoring-ws-dispatch-", 0).factory());
    private volatile boolean closed;

    private static final class Connection {
        final WebSocketSession socket;
        final MonitoringSocketSession identity;
        volatile Set<UUID> devices = Set.of();
        final Set<UUID> pending = new HashSet<>();
        final AtomicBoolean scheduled = new AtomicBoolean();
        long lastFrame;
        Connection(WebSocketSession socket, MonitoringSocketSession identity) {
            this.socket = new ConcurrentWebSocketSessionDecorator(socket, 2000, 8192);
            this.identity = identity;
        }
    }

    MonitoringSocketHandler(MonitoringSocketAuthorization authorization) {
        this.authorization = authorization;
        leases.scheduleWithFixedDelay(this::revalidate, 15, 15, TimeUnit.SECONDS);
        leases.scheduleWithFixedDelay(this::schedulePending, 250, 250, TimeUnit.MILLISECONDS);
    }

    @Override
    public void afterConnectionEstablished(WebSocketSession socket) {
        socket.setTextMessageSizeLimit(MonitoringSocketProtocol.MAX_FRAME_BYTES);
        socket.setBinaryMessageSizeLimit(MonitoringSocketProtocol.MAX_FRAME_BYTES);
        Object value = socket.getAttributes().get(MonitoringSocketSession.ATTRIBUTE);
        if (!(value instanceof MonitoringSocketSession identity) || !identity.current()) {
            closeSocket(socket, CloseStatus.POLICY_VIOLATION);
            return;
        }
        Connection connection = new Connection(socket, identity);
        boolean admitted;
        synchronized (connections) {
            admitted = !closed && connections.size() < MAX_CONNECTIONS
                    && connections.values().stream().filter(c ->
                        c.identity.admin().userId().equals(identity.admin().userId())).count() < MAX_PER_USER
                    && connections.putIfAbsent(socket.getId(), connection) == null;
        }
        if (!admitted) {
            closeSocket(socket, CloseStatus.POLICY_VIOLATION);
            return;
        }
        try {
            if (!permitted(connection, Set.of())) {
                terminate(connection, CloseStatus.POLICY_VIOLATION);
                return;
            }
            send(connection, "system.ready", Map.of("connection_id", socket.getId(),
                    "protocol_version", 1));
        } catch (RuntimeException | IOException unavailable) {
            terminate(connection, CloseStatus.SERVER_ERROR);
        }
    }

    @Override
    protected void handleTextMessage(WebSocketSession socket, TextMessage message) {
        Connection c = connections.get(socket.getId());
        if (c == null) { closeSocket(socket, CloseStatus.POLICY_VIOLATION); return; }
        synchronized (c) {
            try {
                long now = System.nanoTime();
                if (c.lastFrame != 0 && now - c.lastFrame < TimeUnit.MILLISECONDS.toNanos(250)) {
                    terminate(c, CloseStatus.POLICY_VIOLATION);
                    return;
                }
                c.lastFrame = now;
                var request = MonitoringSocketProtocol.parse(message.getPayload());
                var desired = new HashSet<>(c.devices);
                if ("subscribe".equals(request.type())) desired.addAll(request.deviceIds());
                else desired.removeAll(request.deviceIds());
                // Check requested IDs as well as the resulting set, including
                // unsubscribe. Unauthorized/unknown IDs have identical replies.
                var checked = new HashSet<>(desired);
                checked.addAll(request.deviceIds());
                if (!permitted(c, checked)) {
                    if (c.identity.current()) send(c, "subscription.rejected",
                            Map.of("request_id", request.requestId()));
                    terminate(c, CloseStatus.POLICY_VIOLATION);
                    return;
                }
                c.devices = Set.copyOf(desired);
                send(c, "subscription.accepted", Map.of("request_id", request.requestId(),
                        "device_ids", c.devices.stream().map(UUID::toString).sorted().toList()));
            } catch (IllegalArgumentException invalid) {
                terminate(c, CloseStatus.BAD_DATA);
            } catch (RuntimeException | IOException unavailable) {
                terminate(c, CloseStatus.SERVER_ERROR);
            }
        }
    }

    /** Called after a committed write: only coalesce bounded metadata in
     * memory. Never hold the connection's network/authorization monitor. */
    void committed(UUID deviceId) {
        if (closed || deviceId == null) return;
        for (Connection c : connections.values()) {
            synchronized (c.pending) {
                Set<UUID> current = c.devices;
                c.pending.retainAll(current);
                if (current.contains(deviceId)) c.pending.add(deviceId);
            }
        }
    }

    private void schedulePending() {
        if (closed) return;
        for (Connection c : connections.values()) {
            synchronized (c.pending) {
                if (c.pending.isEmpty() || !c.scheduled.compareAndSet(false, true)) continue;
            }
            try {
                dispatch.execute(() -> {
                    try { drain(c); }
                    finally { c.scheduled.set(false); }
                });
            } catch (RejectedExecutionException busy) {
                // Leave the bounded pending set for the next tick. No ACK
                // waits, no queue growth and no unbounded retry tasks.
                c.scheduled.set(false);
            }
        }
    }

    private void drain(Connection c) {
        synchronized (c) {
            boolean changed;
            synchronized (c.pending) {
                changed = c.pending.stream().anyMatch(c.devices::contains);
                c.pending.clear();
            }
            if (!changed) return;
            try {
                if (!permitted(c, c.devices)) {
                    terminate(c, CloseStatus.POLICY_VIOLATION);
                    return;
                }
                // No device identifier or value is exposed in a hint. REST
                // remains the authority even when hints are lost/reordered.
                send(c, "system.resync_required", Map.of("reason", "committed_health_change"));
            } catch (RuntimeException | IOException unavailable) {
                terminate(c, CloseStatus.SERVER_ERROR);
            }
        }
    }

    private boolean permitted(Connection c, Set<UUID> ids) {
        return !closed && connections.get(c.socket.getId()) == c && c.identity.current()
                && ids.size() <= MonitoringSocketProtocol.MAX_DEVICES
                && authorization.allowed(c.identity.admin(), ids) && c.identity.current();
    }

    private void send(Connection c, String type, Map<String, ?> payload) throws IOException {
        if (!c.identity.current() || connections.get(c.socket.getId()) != c) {
            terminate(c, CloseStatus.POLICY_VIOLATION);
            return;
        }
        c.socket.sendMessage(new TextMessage(MonitoringSocketProtocol.response(type, payload)));
    }

    private void revalidate() {
        for (Connection c : connections.values()) {
            try {
                // Snapshot subscription membership, then reject stale results
                // conservatively. No database I/O under the global admission lock.
                if (!permitted(c, c.devices)) terminate(c, CloseStatus.POLICY_VIOLATION);
            } catch (RuntimeException unavailable) {
                terminate(c, CloseStatus.SERVER_ERROR);
            }
        }
    }

    @Override
    protected void handleBinaryMessage(WebSocketSession socket, BinaryMessage message) {
        Connection c = connections.get(socket.getId());
        if (c != null) terminate(c, CloseStatus.NOT_ACCEPTABLE);
        else closeSocket(socket, CloseStatus.NOT_ACCEPTABLE);
    }

    @Override
    public void handleTransportError(WebSocketSession socket, Throwable failure) {
        Connection c = connections.get(socket.getId());
        if (c != null) terminate(c, CloseStatus.SERVER_ERROR);
        else closeSocket(socket, CloseStatus.SERVER_ERROR);
    }

    @Override
    public void afterConnectionClosed(WebSocketSession socket, CloseStatus status) {
        connections.remove(socket.getId());
    }

    private void terminate(Connection c, CloseStatus status) {
        connections.remove(c.socket.getId(), c);
        closeSocket(c.socket, status);
    }

    private static void closeSocket(WebSocketSession socket, CloseStatus status) {
        try { if (socket.isOpen()) socket.close(status); }
        catch (IOException | RuntimeException ignored) { /* no raw transport logs */ }
    }

    @Override
    public void close() {
        synchronized (connections) { closed = true; }
        leases.shutdownNow();
        dispatch.shutdownNow();
        connections.values().forEach(c -> terminate(c, CloseStatus.GOING_AWAY));
    }
}
