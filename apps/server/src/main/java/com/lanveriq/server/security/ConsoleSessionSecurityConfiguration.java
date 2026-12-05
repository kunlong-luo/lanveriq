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
import org.springframework.security.authentication.AuthenticationProvider;
import org.springframework.security.config.annotation.web.builders.HttpSecurity;
import org.springframework.security.config.http.SessionCreationPolicy;
import org.springframework.security.web.SecurityFilterChain;
import org.springframework.security.web.savedrequest.NullRequestCache;
import org.springframework.security.web.csrf.CsrfFilter;
import org.springframework.security.web.context.SecurityContextHolderFilter;
import org.springframework.security.web.authentication.UsernamePasswordAuthenticationFilter;
import org.springframework.security.web.csrf.HttpSessionCsrfTokenRepository;

/**
 * Staged browser session design. Disabled by default. No business REST/WSS
 * permissions are granted, even when the operator explicitly enables this
 * narrow console authentication slice in a synthetic TLS acceptance sandbox.
 *
 * DO NOT enable before trusted console TLS, full audit and browser
 * negative tests. This feature flag is not a production approval.
 */
@Configuration(proxyBeanMethods = false)
@ConditionalOnWebApplication(type = ConditionalOnWebApplication.Type.SERVLET)
@ConditionalOnProperty(prefix = "lanveriq.console.auth", name = "enabled", havingValue = "true")
public class ConsoleSessionSecurityConfiguration {

    @Bean
    @Order(Ordered.HIGHEST_PRECEDENCE)
    SecurityFilterChain consoleAuthenticationOnly(
            HttpSecurity http, AuthenticationProvider adminAuthenticationProvider,
            Environment environment, AdminAccountRepository accounts,
            AdminAuthenticationAudit audit,
            ObjectProvider<EnrollmentSelectionService> selection) throws Exception {
        var policy = new ConsoleOriginPolicy(
                environment.getProperty("lanveriq.console.auth.origin"));
        var csrfTokens = new HttpSessionCsrfTokenRepository();
        var handlers = new ConsoleSessionEventHandlers(audit);

        return http
                .securityMatcher("/api/v1/auth/**")
                .addFilterBefore(ConsoleRequestGuardFilter.forConsole(policy, environment, selection),
                        DevelopmentEnrollmentHttpMode.enabled(environment)
                                ? SecurityContextHolderFilter.class : CsrfFilter.class)
                .addFilterAfter(new ConsoleSessionRevalidationFilter(accounts),
                        SecurityContextHolderFilter.class)
                .addFilterBefore(new ConsoleLoginRateLimitFilter(new ConsoleLoginRateLimiter(), audit),
                        UsernamePasswordAuthenticationFilter.class)
                .authenticationProvider(adminAuthenticationProvider)
                .authorizeHttpRequests(requests -> requests
                        .requestMatchers(HttpMethod.GET, "/api/v1/auth/csrf").permitAll()
                        .requestMatchers(HttpMethod.GET, "/api/v1/auth/session").authenticated()
                        .anyRequest().denyAll())
                .csrf(csrf -> csrf.csrfTokenRepository(csrfTokens))
                // This JSON API never redirects to a saved URL. The default
                // HttpSessionRequestCache creates a session on anonymous 401,
                // which sends the cookie before explicit /auth/csrf bootstrap.
                // Keep HttpSession auth for login; disable only request replay.
                .requestCache(cache -> cache.requestCache(new NullRequestCache()))
                .sessionManagement(session -> session
                        .sessionCreationPolicy(SessionCreationPolicy.IF_REQUIRED)
                        .sessionFixation(fixation -> fixation.changeSessionId()))
                // React must get a stable 401, not an HTML login redirect.
                .exceptionHandling(exceptions -> exceptions.authenticationEntryPoint(
                        (request, response, error) -> {
                            response.setHeader("Cache-Control", "no-store");
                            response.setStatus(HttpServletResponse.SC_UNAUTHORIZED);
                        }))
                .formLogin(login -> login
                        .loginProcessingUrl("/api/v1/auth/login")
                        .successHandler(handlers.loginSuccess())
                        .failureHandler(handlers.loginFailure())
                        .permitAll())
                .logout(logout -> logout
                        .logoutUrl("/api/v1/auth/logout")
                        .invalidateHttpSession(true)
                        .clearAuthentication(true)
                        .logoutSuccessHandler(handlers.logoutSuccess()))
                .build();
    }
}
