package com.lanveriq.server.security;

import java.io.IOException;
import java.nio.ByteBuffer;
import java.util.function.LongSupplier;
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
import org.springframework.web.socket.PingMessage;
import org.springframework.web.socket.PongMessage;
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
    private static final long LEASE = TimeUnit.SECONDS.toNanos(15);
    private static final long PING = TimeUnit.SECONDS.toNanos(30);
    private static final long PONG_TIMEOUT = TimeUnit.SECONDS.toNanos(90);
    private static final long RECONCILE = TimeUnit.SECONDS.toNanos(60);
    private final MonitoringSocketAuthorization authorization;
    private final LongSupplier nanoTime;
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
        volatile boolean ready;
        volatile boolean subscribed;
        volatile long nextLease;
        volatile long nextPing;
        volatile long nextReconcile;
        volatile Long outstandingPing;
        volatile long pongDeadline;
        long lastFrame;
        Connection(WebSocketSession socket, MonitoringSocketSession identity, long now) {
            nextLease = now + LEASE;
            nextPing = now + PING;
            nextReconcile = now + RECONCILE;
            this.socket = new ConcurrentWebSocketSessionDecorator(socket, 2000, 8192);
            this.identity = identity;
        }
    }

    MonitoringSocketHandler(MonitoringSocketAuthorization authorization) {
        this(authorization, System::nanoTime);
    }

    MonitoringSocketHandler(MonitoringSocketAuthorization authorization, LongSupplier nanoTime) {
        this.authorization = authorization;
        this.nanoTime = nanoTime;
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
        Connection connection = new Connection(socket, identity, nanoTime.getAsLong());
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
            synchronized (connection) {
                send(connection, "system.ready", Map.of("connection_id", socket.getId(),
                        "protocol_version", 1));
                connection.ready = connections.get(socket.getId()) == connection;
            }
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
                if (!c.ready) {
                    terminate(c, CloseStatus.POLICY_VIOLATION);
                    return;
                }
                long now = nanoTime.getAsLong();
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
                c.subscribed = true;
                c.nextReconcile = now + RECONCILE;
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
        long now = nanoTime.getAsLong();
        for (Connection c : connections.values()) {
            if (!c.ready) continue;
            synchronized (c.pending) {
                if ((c.pending.isEmpty() && !maintenanceDue(c, now))
                        || !c.scheduled.compareAndSet(false, true)) continue;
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
            long now = nanoTime.getAsLong();
            if (!c.ready || connections.get(c.socket.getId()) != c) return;
            if (c.outstandingPing != null && due(now, c.pongDeadline)) {
                terminate(c, CloseStatus.SESSION_NOT_RELIABLE);
                return;
            }
            boolean reconcile = c.subscribed && due(now, c.nextReconcile);
            boolean ping = c.outstandingPing == null && due(now, c.nextPing);
            if (!changed && !maintenanceDue(c, now)) return;
            try {
                if (!permitted(c, c.devices)) {
                    terminate(c, CloseStatus.POLICY_VIOLATION);
                    return;
                }
                c.nextLease = nanoTime.getAsLong() + LEASE;
                // No device identifier or value is exposed in a hint. A
                // periodic refresh is not a claimed status-transition event.
                if (changed || reconcile) {
                    send(c, "system.resync_required", Map.of("reason",
                            changed ? "committed_health_change" : "periodic_reconciliation"));
                    c.nextReconcile = nanoTime.getAsLong() + RECONCILE;
                }
                if (ping && c.identity.current() && connections.get(c.socket.getId()) == c) {
                    long sent = nanoTime.getAsLong();
                    c.pongDeadline = sent + PONG_TIMEOUT;
                    c.outstandingPing = sent;
                    c.socket.sendMessage(new PingMessage(ByteBuffer.allocate(Long.BYTES)
                            .putLong(sent).flip()));
                }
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

    private static boolean due(long now, long deadline) {
        return now - deadline >= 0;
    }

    private static boolean maintenanceDue(Connection c, long now) {
        return due(now, c.nextLease) || (c.subscribed && due(now, c.nextReconcile))
                || (c.outstandingPing == null ? due(now, c.nextPing) : due(now, c.pongDeadline));
    }

    @Override
    protected void handlePongMessage(WebSocketSession socket, PongMessage message) {
        Connection c = connections.get(socket.getId());
        if (c == null) return;
        synchronized (c) {
            long now = nanoTime.getAsLong();
            var payload = message.getPayload().asReadOnlyBuffer();
            if (c.outstandingPing != null && !due(now, c.pongDeadline)
                    && payload.remaining() == Long.BYTES && payload.getLong() == c.outstandingPing) {
                c.nextPing = now + PING;
                c.outstandingPing = null;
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
