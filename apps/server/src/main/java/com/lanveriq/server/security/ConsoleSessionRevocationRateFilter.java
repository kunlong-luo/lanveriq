package com.lanveriq.server.security;

import com.github.benmanes.caffeine.cache.Cache;
import com.github.benmanes.caffeine.cache.Caffeine;
import io.github.bucket4j.Bucket;
import jakarta.servlet.FilterChain;
import jakarta.servlet.ServletException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import java.io.IOException;
import java.time.Duration;
import java.util.UUID;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.web.filter.OncePerRequestFilter;

/** Bounded single-node limiter for session rotation and member admission; never an authorization cache. */
final class ConsoleSessionRevocationRateFilter extends OncePerRequestFilter {
    private final Bucket global = bucket(60);
    private final Cache<UUID, Bucket> actors = Caffeine.newBuilder()
            .maximumSize(10000).expireAfterAccess(Duration.ofMinutes(10)).build();

    private final Bucket admissionGlobal = bucket(60);
    private final Cache<UUID, Bucket> admissionActors = Caffeine.newBuilder()
            .maximumSize(10000).expireAfterAccess(Duration.ofMinutes(10)).build();
    private static final java.util.Set<String> ADMISSION_PATHS = java.util.Set.of(
            "/api/v1/admin/member-admissions/request","/api/v1/admin/member-admissions/inspect",
            "/api/v1/admin/member-admissions/self",
            "/api/v1/admin/member-admissions/approve","/api/v1/admin/member-admissions/accept",
            "/api/v1/admin/member-admissions/revoke");

    private static Bucket bucket(int capacity) {
        return Bucket.builder().addLimit(limit -> limit.capacity(capacity)
                .refillIntervally(capacity, Duration.ofMinutes(1))).build();
    }

    @Override
    protected void doFilterInternal(HttpServletRequest request, HttpServletResponse response,
                                    FilterChain chain) throws IOException, ServletException {
        boolean admission = ADMISSION_PATHS.contains(request.getServletPath().isEmpty()
                ? request.getRequestURI() : request.getServletPath());
        boolean rotation = request.getRequestURI().endsWith("/revoke-sessions");
        if ("POST".equals(request.getMethod()) && (rotation || admission)) {
            Bucket total = admission ? admissionGlobal : global;
            Cache<UUID,Bucket> perActor = admission ? admissionActors : actors;
            var auth = SecurityContextHolder.getContext().getAuthentication();
            if (auth != null && auth.isAuthenticated() && auth.getPrincipal() instanceof AdminPrincipal actor
                    && (!total.tryConsume(1) || !perActor.get(actor.userId(), ignored -> bucket(12)).tryConsume(1))) {
                response.setHeader("Cache-Control", "no-store");
                response.setHeader("Retry-After", "60");
                response.setStatus(429);
                return;
            }
        }
        chain.doFilter(request, response);
    }
}
