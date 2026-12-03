package com.lanveriq.server.enrollment;

import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.boot.autoconfigure.condition.ConditionalOnWebApplication;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.core.Ordered;
import org.springframework.core.annotation.Order;
import org.springframework.core.env.Environment;
import org.springframework.http.HttpMethod;
import org.springframework.security.config.annotation.web.builders.HttpSecurity;
import org.springframework.security.config.annotation.web.configurers.AbstractHttpConfigurer;
import org.springframework.security.config.http.SessionCreationPolicy;
import org.springframework.security.web.SecurityFilterChain;
import org.springframework.security.web.access.intercept.AuthorizationFilter;
import org.springframework.security.web.savedrequest.NullRequestCache;

/** Default-OFF exact enrollment-only route; must precede directory /devices/* matcher.
 * A purpose-specific upstream mTLS peer pin is independently provisioned, never read from JSON.
 */
@Configuration(proxyBeanMethods = false)
@ConditionalOnWebApplication(type = ConditionalOnWebApplication.Type.SERVLET)
@ConditionalOnProperty(name = "lanveriq.enrollment.pairing-http-enabled", havingValue = "true")
public class EnrollmentIngressSecurityConfiguration {
    static EnrollmentIngressGuard guard(Environment env) {
        if (!env.getProperty("server.ssl.enabled", Boolean.class, false)
                || !"need".equalsIgnoreCase(env.getProperty("server.ssl.client-auth"))
                || env.getProperty("server.ssl.trust-store", "").isBlank()
                || env.getProperty("server.ssl.key-store", "").isBlank()
                || !"127.0.0.1".equals(env.getProperty("server.address"))
                || !Integer.valueOf(8443).equals(env.getProperty("server.port", Integer.class))
                || !"TLSv1.3".equals(env.getProperty("server.ssl.enabled-protocols"))
                || env.containsProperty("server.forward-headers-strategy")
                || !"none".equalsIgnoreCase(env.getProperty("server.request.header.forwarded.strategy", ""))) {
            throw new IllegalStateException("Enrollment requires isolated pinned TLSv1.3 upstream");
        }
        String pin = env.getRequiredProperty("lanveriq.enrollment.trusted-proxy-cert-sha256");
        if (pin.equals(env.getProperty("lanveriq.agent.ingress.trusted-proxy-cert-sha256"))) {
            throw new IllegalStateException("Enrollment and Agent upstream pins must be distinct");
        }
        return new EnrollmentIngressGuard(env.getRequiredProperty("lanveriq.enrollment.expected-host"), pin);
    }

    @Bean
    @Order(Ordered.HIGHEST_PRECEDENCE)
    SecurityFilterChain enrollmentOnly(HttpSecurity http, Environment env) throws Exception {
        return http.securityMatcher(EnrollmentIngressGuard.PATH)
                .addFilterBefore(guard(env), AuthorizationFilter.class)
                .authorizeHttpRequests(auth -> auth.requestMatchers(HttpMethod.POST,
                        EnrollmentIngressGuard.PATH).permitAll().anyRequest().denyAll())
                // Non-browser, no session or cookie authentication. Actual token and
                // proof-of-possession are checked in the existing transactional service.
                .csrf(AbstractHttpConfigurer::disable)
                .requestCache(cache -> cache.requestCache(new NullRequestCache()))
                .sessionManagement(session -> session.sessionCreationPolicy(SessionCreationPolicy.STATELESS))
                .httpBasic(AbstractHttpConfigurer::disable)
                .formLogin(AbstractHttpConfigurer::disable)
                .logout(AbstractHttpConfigurer::disable)
                .build();
    }
}
