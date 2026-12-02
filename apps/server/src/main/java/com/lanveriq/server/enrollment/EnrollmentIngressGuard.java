package com.lanveriq.server.enrollment;

import io.github.bucket4j.Bucket;
import jakarta.servlet.FilterChain;
import jakarta.servlet.ServletException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import java.io.IOException;
import java.security.MessageDigest;
import java.security.cert.X509Certificate;
import java.time.Duration;
import java.util.Collections;
import java.util.HexFormat;
import java.util.Locale;
import java.util.concurrent.Semaphore;
import org.springframework.web.filter.OncePerRequestFilter;

/** Dedicated pre-enrollment proxy TLS proof, not an enrolled device identity.
 * No browser session, forwarded identity assertion or Agent fingerprint is accepted.
 */
final class EnrollmentIngressGuard extends OncePerRequestFilter {
    static final String PATH = "/api/v1/devices/enroll";
    private final String host;
    private final byte[] pin;
    private final Bucket budget = Bucket.builder().addLimit(limit -> limit.capacity(12)
            .refillGreedy(12, Duration.ofMinutes(1))).build();
    private final Semaphore concurrent = new Semaphore(2, true);

    EnrollmentIngressGuard(String host, String pinHex) {
        if (host == null || !host.matches("enroll\\.[a-z0-9][a-z0-9.-]{1,240}[a-z0-9]")
                || host.contains("..") || pinHex == null || !pinHex.matches("[0-9a-f]{64}")
                || pinHex.equals("0".repeat(64))
                || pinHex.equals("e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855")) {
            throw new IllegalArgumentException("Explicit enrollment host and upstream pin required");
        }
        this.host = host;
        this.pin = HexFormat.of().parseHex(pinHex);
    }

    boolean trusted(HttpServletRequest request) {
        if (!"POST".equals(request.getMethod()) || !PATH.equals(request.getRequestURI())
                || request.getQueryString() != null || !request.isSecure()
                || !"https".equals(request.getScheme()) || !"127.0.0.1".equals(request.getRemoteAddr())) {
            return false;
        }
        var hosts = Collections.list(request.getHeaders("Host"));
        if ("HTTP/2.0".equals(request.getProtocol())) {
            if (!host.equals(request.getServerName()) || hosts.size() > 1
                    || (!hosts.isEmpty() && !host.equals(hosts.getFirst()))) return false;
        } else if (hosts.size() != 1 || !host.equals(hosts.getFirst())) return false;
        for (String name : Collections.list(request.getHeaderNames())) {
            String canonical = name.toLowerCase(Locale.ROOT).replace('_', '-');
            if (canonical.startsWith("x-lanveriq-") || canonical.startsWith("x-forwarded-")
                    || canonical.equals("forwarded") || canonical.equals("ssl-client-cert")
                    || canonical.equals("authorization") || canonical.equals("cookie")
                    || canonical.equals("origin") || canonical.startsWith("sec-fetch-")) return false;
        }
        Object peer = request.getAttribute("jakarta.servlet.request.X509Certificate");
        if (!(peer instanceof X509Certificate[] chain) || chain.length < 1
                || chain.length > 3 || chain[0] == null) return false;
        try {
            chain[0].checkValidity();
            return MessageDigest.isEqual(pin,
                    MessageDigest.getInstance("SHA-256").digest(chain[0].getEncoded()));
        } catch (java.security.GeneralSecurityException e) {
            return false;
        }
    }

    @Override
    protected void doFilterInternal(HttpServletRequest request, HttpServletResponse response,
                                    FilterChain chain) throws ServletException, IOException {
        response.setHeader("Cache-Control", "no-store");
        if (!trusted(request)) { response.setStatus(403); return; }
        long size = request.getContentLengthLong();
        if (size <= 0 || size > 32768 || request.getHeader("Transfer-Encoding") != null
                || request.getHeader("Content-Encoding") != null) { response.setStatus(413); return; }
        if (!budget.tryConsume(1) || !concurrent.tryAcquire()) {
            response.setHeader("Retry-After", "60"); response.setStatus(429); return;
        }
        try { chain.doFilter(request, response); }
        finally { concurrent.release(); }
    }
}
