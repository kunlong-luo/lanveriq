package com.lanveriq.server.security;

import io.github.bucket4j.Bucket;
import com.github.benmanes.caffeine.cache.Cache;
import com.github.benmanes.caffeine.cache.Caffeine;
import jakarta.servlet.FilterChain;
import jakarta.servlet.ServletException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import java.io.IOException;
import java.time.Duration;
import java.util.UUID;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.web.filter.OncePerRequestFilter;

/** Bounds the staged single-node console enrollment operations; not a distributed ingress limiter. */
final class ConsoleEnrollmentGuardFilter extends OncePerRequestFilter {
    private final Bucket global = bucket(60);
    private final Cache<UUID, Bucket> actors = Caffeine.newBuilder().maximumSize(10000)
            .expireAfterAccess(Duration.ofMinutes(10)).build();

    private static Bucket bucket(int capacity) {
        return Bucket.builder().addLimit(limit -> limit.capacity(capacity)
                .refillGreedy(capacity, Duration.ofMinutes(1))).build();
    }

    @Override
    protected void doFilterInternal(HttpServletRequest request, HttpServletResponse response,
                                    FilterChain chain) throws ServletException, IOException {
        response.setHeader("Cache-Control", "no-store");
        if (!request.isSecure() || request.getQueryString() != null) {
            response.setStatus(403);
            return;
        }
        // Preparation is an explicit discriminator only on the existing
        // protected issue POST. Never interpret it as a different operation.
        if (request.getHeader(com.lanveriq.server.enrollment.ConsoleEnrollmentRestController.PREPARE_HEADER)!=null
                && !("POST".equals(request.getMethod()) && "/api/v1/enrollments".equals(request.getRequestURI()))) {
            response.setStatus(403);
            return;
        }
        // Cursor headers are positions for the single scoped selection GET.
        // They must not become alternate inputs to any enrollment mutation.
        if ((request.getHeader("X-Enrollment-Groups-After") != null
                || request.getHeader("X-Enrollment-Pending-After") != null)
                && !("GET".equals(request.getMethod())
                && "/api/v1/enrollments/selection".equals(request.getRequestURI()))) {
            response.setStatus(403);
            return;
        }
        if ("POST".equals(request.getMethod())) {
            long length = request.getContentLengthLong();
            if (length <= 0 || length > 65536 || request.getHeader("Transfer-Encoding") != null) {
                response.setStatus(413);
                return;
            }
        }
        var auth = SecurityContextHolder.getContext().getAuthentication();
        if (auth != null && auth.isAuthenticated() && auth.getPrincipal() instanceof AdminPrincipal admin) {
            if (!global.tryConsume(1) || !actors.get(admin.userId(), ignored -> bucket(12)).tryConsume(1)) {
                response.setHeader("Retry-After", "60");
                response.setStatus(429);
                return;
            }
        }
        chain.doFilter(request, response);
    }
}
