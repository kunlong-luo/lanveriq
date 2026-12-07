package com.lanveriq.server.security;

import jakarta.servlet.http.HttpSession;
import org.springframework.security.core.context.SecurityContext;
import org.springframework.security.web.context.HttpSessionSecurityContextRepository;

/** Binds the actual existing HttpSession, never a browser-supplied identity.
 * Logout, session rotation, expiration and a changed principal fail closed.
 */
record MonitoringSocketSession(HttpSession session, String sessionId, AdminPrincipal admin) {
    static final String ATTRIBUTE = MonitoringSocketSession.class.getName();

    boolean current() {
        try {
            if (!admin.isEnabled() || !sessionId.equals(session.getId())) return false;
            int idle = session.getMaxInactiveInterval();
            if (idle <= 0 || System.currentTimeMillis() - session.getLastAccessedTime()
                    >= (long) idle * 1000) return false;
            Object value = session.getAttribute(
                    HttpSessionSecurityContextRepository.SPRING_SECURITY_CONTEXT_KEY);
            if (!(value instanceof SecurityContext context)) return false;
            var authentication = context.getAuthentication();
            return authentication != null && authentication.isAuthenticated()
                    && authentication.getPrincipal() instanceof AdminPrincipal principal
                    && principal.isEnabled() && admin.userId().equals(principal.userId())
                    && admin.sessionVersion() == principal.sessionVersion();
        } catch (RuntimeException invalidated) {
            return false;
        }
    }
}
