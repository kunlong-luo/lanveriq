package com.lanveriq.server.security;

import jakarta.servlet.http.HttpServletResponse;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.boot.autoconfigure.condition.ConditionalOnWebApplication;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.core.Ordered;
import org.springframework.core.annotation.Order;
import org.springframework.core.env.Environment;
import org.springframework.beans.factory.ObjectProvider;
import com.lanveriq.server.enrollment.DevelopmentEnrollmentHttpMode;
import com.lanveriq.server.enrollment.EnrollmentSelectionService;
import org.springframework.http.HttpMethod;
import org.springframework.security.config.annotation.web.builders.HttpSecurity;
import org.springframework.security.config.annotation.web.configurers.AbstractHttpConfigurer;
import org.springframework.security.config.http.SessionCreationPolicy;
import org.springframework.security.web.SecurityFilterChain;
import org.springframework.security.web.savedrequest.NullRequestCache;
import org.springframework.security.web.csrf.CsrfFilter;
import org.springframework.security.web.csrf.HttpSessionCsrfTokenRepository;
import org.springframework.security.web.context.SecurityContextHolderFilter;
import org.springframework.security.web.access.intercept.AuthorizationFilter;

/** Separate default-denied PF-01 console perimeter; no enrollment or Agent host routing. */
@Configuration(proxyBeanMethods = false)
@ConditionalOnWebApplication(type = ConditionalOnWebApplication.Type.SERVLET)
@ConditionalOnProperty(name = {"lanveriq.console.auth.enabled",
        "lanveriq.enrollment.console-http-enabled",
        "lanveriq.client-cert-registration.enabled"}, havingValue = "true")
public class ConsoleEnrollmentHttpSecurityConfiguration {
    @Bean
    @Order(Ordered.HIGHEST_PRECEDENCE + 8)
    SecurityFilterChain scopedEnrollmentConsole(HttpSecurity http, Environment environment,
                                                 AdminAccountRepository accounts,
                                                 ObjectProvider<EnrollmentSelectionService> selection) throws Exception {
        var origin = new ConsoleOriginPolicy(environment.getProperty("lanveriq.console.auth.origin"));
        return http
                .securityMatcher("/api/v1/enrollments", "/api/v1/enrollments/selection", "/api/v1/devices/*/enrollment-csr",
                        "/api/v1/devices/*/client-certificates")
                .addFilterBefore(ConsoleRequestGuardFilter.forConsole(origin, environment, selection),
                        DevelopmentEnrollmentHttpMode.enabled(environment)
                                ? SecurityContextHolderFilter.class : CsrfFilter.class)
                .addFilterAfter(new ConsoleSessionRevalidationFilter(accounts), SecurityContextHolderFilter.class)
                .addFilterBefore(new ConsoleEnrollmentGuardFilter(), AuthorizationFilter.class)
                .authorizeHttpRequests(auth -> {
                    if (com.lanveriq.server.enrollment.DevelopmentEnrollmentHttpMode.enabled(environment))
                        auth.requestMatchers(HttpMethod.POST,"/api/v1/devices/*/enrollment-csr").authenticated();
                    auth.requestMatchers(HttpMethod.POST, "/api/v1/enrollments",
                                "/api/v1/devices/*/client-certificates").authenticated()
                        .requestMatchers(HttpMethod.GET, "/api/v1/enrollments/selection",
                                "/api/v1/devices/*/enrollment-csr").authenticated()
                        .anyRequest().denyAll();
                })
                .csrf(csrf -> csrf.csrfTokenRepository(new HttpSessionCsrfTokenRepository()))
                .requestCache(cache -> cache.requestCache(new NullRequestCache()))
                .sessionManagement(session -> session.sessionCreationPolicy(SessionCreationPolicy.IF_REQUIRED))
                .exceptionHandling(exceptions -> exceptions.authenticationEntryPoint((request, response, error) -> {
                    response.setHeader("Cache-Control", "no-store");
                    response.setStatus(HttpServletResponse.SC_UNAUTHORIZED);
                }))
                .httpBasic(AbstractHttpConfigurer::disable)
                .formLogin(AbstractHttpConfigurer::disable)
                .logout(AbstractHttpConfigurer::disable)
                .build();
    }
}
