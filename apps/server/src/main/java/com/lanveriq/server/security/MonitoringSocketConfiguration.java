package com.lanveriq.server.security;

import com.lanveriq.server.enrollment.DevelopmentEnrollmentHttpMode;
import jakarta.annotation.PreDestroy;
import jakarta.servlet.http.HttpServletResponse;
import java.util.List;
import java.util.Map;
import java.util.Set;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.boot.autoconfigure.condition.ConditionalOnWebApplication;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.context.event.EventListener;
import org.springframework.core.Ordered;
import org.springframework.core.annotation.Order;
import org.springframework.core.env.Environment;
import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpMethod;
import org.springframework.http.HttpStatus;
import org.springframework.http.server.ServerHttpRequest;
import org.springframework.http.server.ServerHttpResponse;
import org.springframework.http.server.ServletServerHttpRequest;
import org.springframework.security.config.annotation.web.builders.HttpSecurity;
import org.springframework.security.config.annotation.web.configurers.AbstractHttpConfigurer;
import org.springframework.security.config.http.SessionCreationPolicy;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.security.web.SecurityFilterChain;
import org.springframework.security.web.context.SecurityContextHolderFilter;
import org.springframework.security.web.csrf.CsrfFilter;
import org.springframework.security.web.savedrequest.NullRequestCache;
import org.springframework.web.socket.WebSocketHandler;
import org.springframework.web.socket.config.annotation.EnableWebSocket;
import org.springframework.web.socket.config.annotation.WebSocketConfigurer;
import org.springframework.web.socket.config.annotation.WebSocketHandlerRegistry;
import org.springframework.web.socket.server.HandshakeInterceptor;

/** Explicitly opt-in native WSS candidate; absent flag means no /ws mapping.
 * Does not configure Caddy or grant production/independent enrollment access.
 */
@Configuration(proxyBeanMethods = false)
@ConditionalOnWebApplication(type = ConditionalOnWebApplication.Type.SERVLET)
@ConditionalOnProperty(name = {"lanveriq.console.auth.enabled",
        "lanveriq.device-directory.enabled", "lanveriq.device-directory.http-enabled",
        "lanveriq.monitoring.overview-http-enabled", "lanveriq.monitoring.websocket-enabled"},
        havingValue = "true")
@EnableWebSocket
class MonitoringSocketConfiguration implements WebSocketConfigurer {
    private final ConsoleOriginPolicy origin;
    private final MonitoringSocketAuthorization authorization;
    private final MonitoringSocketHandler handler;

    MonitoringSocketConfiguration(Environment environment, MonitoringSocketAuthorization authorization) {
        if (DevelopmentEnrollmentHttpMode.enabled(environment) || environment.matchesProfiles("prod")) {
            throw new IllegalStateException("Monitoring socket is not approved in this runtime");
        }
        this.origin = new ConsoleOriginPolicy(environment.getProperty("lanveriq.console.auth.origin"));
        this.authorization = authorization;
        this.handler = new MonitoringSocketHandler(authorization);
    }

    @Bean
    @Order(Ordered.HIGHEST_PRECEDENCE + 11)
    SecurityFilterChain monitoringSocketSecurity(HttpSecurity http, AdminAccountRepository accounts)
            throws Exception {
        return http.securityMatcher("/ws")
                .addFilterBefore(new ConsoleRequestGuardFilter(origin), CsrfFilter.class)
                .addFilterAfter(new ConsoleSessionRevalidationFilter(accounts),
                        SecurityContextHolderFilter.class)
                .authorizeHttpRequests(auth -> auth.requestMatchers(HttpMethod.GET, "/ws")
                        .authenticated().anyRequest().denyAll())
                .requestCache(cache -> cache.requestCache(new NullRequestCache()))
                .sessionManagement(session -> session.sessionCreationPolicy(SessionCreationPolicy.NEVER))
                .exceptionHandling(exceptions -> exceptions.authenticationEntryPoint((request, response, error) -> {
                    response.setHeader("Cache-Control", "no-store");
                    response.setStatus(HttpServletResponse.SC_UNAUTHORIZED);
                }))
                .httpBasic(AbstractHttpConfigurer::disable)
                .formLogin(AbstractHttpConfigurer::disable)
                .logout(AbstractHttpConfigurer::disable).build();
    }

    @Override
    public void registerWebSocketHandlers(WebSocketHandlerRegistry registry) {
        registry.addHandler(handler, "/ws").setAllowedOrigins(origin.origin())
                .addInterceptors(new HandshakeInterceptor() {
                    @Override
                    public boolean beforeHandshake(ServerHttpRequest request, ServerHttpResponse response,
                            WebSocketHandler ignored, Map<String, Object> attributes) {
                        response.getHeaders().setCacheControl("no-store");
                        if (!(request instanceof ServletServerHttpRequest servlet)
                                || !servlet.getServletRequest().isSecure()
                                || request.getURI().getRawQuery() != null
                                || !List.of(origin.origin()).equals(request.getHeaders().get(HttpHeaders.ORIGIN))) {
                            response.setStatusCode(HttpStatus.FORBIDDEN);
                            return false;
                        }
                        var authentication = SecurityContextHolder.getContext().getAuthentication();
                        var session = servlet.getServletRequest().getSession(false);
                        if (session == null || authentication == null || !authentication.isAuthenticated()
                                || !(authentication.getPrincipal() instanceof AdminPrincipal admin)) {
                            response.setStatusCode(HttpStatus.UNAUTHORIZED);
                            return false;
                        }
                        try {
                            var binding = new MonitoringSocketSession(session, session.getId(), admin);
                            if (!binding.current() || !authorization.allowed(admin, Set.of()) || !binding.current()) {
                                response.setStatusCode(HttpStatus.FORBIDDEN);
                                return false;
                            }
                            attributes.put(MonitoringSocketSession.ATTRIBUTE, binding);
                            return true;
                        } catch (RuntimeException unavailable) {
                            response.setStatusCode(HttpStatus.SERVICE_UNAVAILABLE);
                            return false;
                        }
                    }

                    @Override
                    public void afterHandshake(ServerHttpRequest request, ServerHttpResponse response,
                            WebSocketHandler ignored, Exception failure) {}
                });
    }

    @EventListener
    void committed(MonitoringChangePublisher.Change change) {
        handler.committed(change.deviceId());
    }

    @PreDestroy
    void shutdown() { handler.close(); }
}
