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

/** Bounded single-node limiter for explicit session rotation, never an authorization cache. */
final class ConsoleSessionRevocationRateFilter extends OncePerRequestFilter {
    private final Bucket global = bucket(60);
    private final Cache<UUID, Bucket> actors = Caffeine.newBuilder()
            .maximumSize(10000).expireAfterAccess(Duration.ofMinutes(10)).build();

    private static Bucket bucket(int capacity) {
        return Bucket.builder().addLimit(limit -> limit.capacity(capacity)
                .refillIntervally(capacity, Duration.ofMinutes(1))).build();
    }

    @Override
    protected void doFilterInternal(HttpServletRequest request, HttpServletResponse response,
                                    FilterChain chain) throws IOException, ServletException {
        if ("POST".equals(request.getMethod()) && request.getRequestURI().endsWith("/revoke-sessions")) {
            var auth = SecurityContextHolder.getContext().getAuthentication();
            if (auth != null && auth.isAuthenticated() && auth.getPrincipal() instanceof AdminPrincipal actor
                    && (!global.tryConsume(1) || !actors.get(actor.userId(), ignored -> bucket(12)).tryConsume(1))) {
                response.setHeader("Cache-Control", "no-store");
                response.setHeader("Retry-After", "60");
                response.setStatus(429);
                return;
            }
        }
        chain.doFilter(request, response);
    }
}
