package com.lanveriq.server.security;

import com.lanveriq.server.enrollment.DevelopmentEnrollmentHttpMode;
import jakarta.servlet.http.HttpServletResponse;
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
import org.springframework.security.web.context.SecurityContextHolderFilter;
import org.springframework.security.web.csrf.CsrfFilter;
import org.springframework.security.web.csrf.HttpSessionCsrfTokenRepository;
import org.springframework.security.web.savedrequest.NullRequestCache;

/** Dedicated ordinary group-owner API; no wildcard admin access. */
@Configuration(proxyBeanMethods = false)
@ConditionalOnWebApplication(type = ConditionalOnWebApplication.Type.SERVLET)
@ConditionalOnProperty(name = {"lanveriq.console.auth.enabled",
        "lanveriq.device-directory.enabled", "lanveriq.device-directory.http-enabled",
        "lanveriq.admin-management.http-enabled"},
        havingValue = "true")
public class AdminManagementHttpSecurityConfiguration {
    @Bean
    @Order(Ordered.HIGHEST_PRECEDENCE + 10)
    SecurityFilterChain scopedAdminManagement(HttpSecurity http, Environment environment,
                                               AdminAccountRepository accounts) throws Exception {
        var origin = new ConsoleOriginPolicy(environment.getProperty("lanveriq.console.auth.origin"));
        return http
                .securityMatcher("/api/v1/admin/groups", "/api/v1/admin/groups/*/members",
                        "/api/v1/admin/groups/*/audit",
                        "/api/v1/admin/groups/*/members/*/roles/*/*",
                        "/api/v1/admin/groups/*/rename",
                        "/api/v1/admin/groups/*/members/*/revoke-sessions",
                        "/api/v1/admin/groups/*/members/*/remove",
                        "/api/v1/admin/member-admissions/request",
                        "/api/v1/admin/member-admissions/self",
                        "/api/v1/admin/member-admissions/inspect",
                        "/api/v1/admin/member-admissions/approve",
                        "/api/v1/admin/member-admissions/accept",
                        "/api/v1/admin/member-admissions/revoke")
                .addFilterBefore(new ConsoleRequestGuardFilter(origin), CsrfFilter.class)
                .addFilterAfter(new ConsoleSessionRevalidationFilter(accounts), SecurityContextHolderFilter.class)
                .authorizeHttpRequests(auth -> {
                    // Independent PF-01 never admits ordinary management operations.
                    if (!DevelopmentEnrollmentHttpMode.enabled(environment)) {
                        auth.requestMatchers(HttpMethod.GET, "/api/v1/admin/groups",
                                "/api/v1/admin/groups/*/members", "/api/v1/admin/groups/*/audit").authenticated()
                            .requestMatchers(HttpMethod.POST,
                                "/api/v1/admin/groups/*/members/*/roles/*/*",
                                "/api/v1/admin/groups/*/rename",
                                "/api/v1/admin/groups/*/members/*/revoke-sessions",
                                "/api/v1/admin/groups/*/members/*/remove").authenticated();
                        if (environment.getProperty("lanveriq.admin-management.member-admission-enabled", Boolean.class, false)
                                && environment.getProperty("lanveriq.admin-management.member-admission-http-enabled", Boolean.class, false)
                                && !environment.matchesProfiles("prod")) {
                            auth.requestMatchers(HttpMethod.POST, "/api/v1/admin/member-admissions/request",
                        "/api/v1/admin/member-admissions/self",
                        "/api/v1/admin/member-admissions/inspect",
                        "/api/v1/admin/member-admissions/approve",
                        "/api/v1/admin/member-admissions/accept",
                        "/api/v1/admin/member-admissions/revoke").authenticated();
                        }
                    }
                    auth.anyRequest().denyAll();
                })
                .addFilterAfter(new ConsoleSessionRevocationRateFilter(),
                        org.springframework.security.web.access.intercept.AuthorizationFilter.class)
                .csrf(csrf -> csrf.csrfTokenRepository(new HttpSessionCsrfTokenRepository()))
                .requestCache(cache -> cache.requestCache(new NullRequestCache()))
                .sessionManagement(session -> session.sessionCreationPolicy(SessionCreationPolicy.IF_REQUIRED))
                .exceptionHandling(exceptions -> exceptions
                        .authenticationEntryPoint((request, response, error) -> {
                            response.setHeader("Cache-Control", "no-store");
                            response.setStatus(HttpServletResponse.SC_UNAUTHORIZED);
                        })
                        .accessDeniedHandler((request, response, error) -> {
                            response.setHeader("Cache-Control", "no-store");
                            response.setStatus(HttpServletResponse.SC_FORBIDDEN);
                        }))
                .httpBasic(AbstractHttpConfigurer::disable)
                .formLogin(AbstractHttpConfigurer::disable)
                .logout(AbstractHttpConfigurer::disable)
                .build();
    }
}
