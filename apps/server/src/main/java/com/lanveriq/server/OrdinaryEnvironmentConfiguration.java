package com.lanveriq.server;

import java.util.Arrays;
import org.springframework.beans.factory.config.BeanFactoryPostProcessor;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.context.annotation.Profile;
import org.springframework.core.env.Environment;

/** Ordinary environment selection is not a release or business capability grant. */
@Configuration(proxyBeanMethods = false)
@Profile({"dev", "prod", "mtls", "singleowner", "local", "local-test", "agent-upstream-mtls-acceptance", "db-runtime-separation-acceptance"})
class OrdinaryEnvironmentConfiguration {
    @Bean
    static BeanFactoryPostProcessor ordinaryEnvironmentGuard(Environment environment) {
        return ignored -> requireAllowedEnvironment(environment);
    }

    static void requireAllowedEnvironment(Environment env) {
        if (env.matchesProfiles("local", "local-test", "agent-upstream-mtls-acceptance", "db-runtime-separation-acceptance")) {
            throw new IllegalStateException("retired acceptance profile; use explicit reviewed acceptance configuration");
        }
        if (env.matchesProfiles("prod")) {
            throw new IllegalStateException("prod profile is blocked until independent production approval");
        }
        String[] active = env.getActiveProfiles();
        if (env.matchesProfiles("singleowner")) {
            if (!Arrays.equals(active, new String[]{"singleowner", "mtls"})
                    || env.getProperty("lanveriq.enrollment.development-http-enabled", Boolean.class, false)
                    || env.getProperty("lanveriq.bootstrap.enabled", Boolean.class, false)) {
                throw new IllegalStateException("singleowner requires standalone mTLS without bootstrap or development enrollment");
            }
            requireMtls(env);
        } else if (env.matchesProfiles("mtls")) {
            if (!Arrays.equals(active, new String[]{"mtls"})
                    && !Arrays.equals(active, new String[]{"dev", "mtls"})
                    && !Arrays.equals(active, new String[]{"test", "mtls"})) {
                throw new IllegalStateException("mtls must be explicitly selected last, alone or with dev/test");
            }
            requireMtls(env);
        } else if (!Arrays.equals(active, new String[]{"dev"})) {
            throw new IllegalStateException("dev profile must be explicitly selected on its own");
        }
        if (env.matchesProfiles("dev", "test")) {
            LocalTestProfileConfiguration.requireDedicatedTarget(env);
        }
        if (env.matchesProfiles("dev") && env.getProperty("spring.datasource.password", "").isBlank()) {
            throw new IllegalStateException("dev profile requires an external database password");
        }
    }

    private static void requireMtls(Environment env) {
        // A profile is configuration selection, not authorization. Refuse a
        // partially overridden or plaintext connector before normal beans.
        if (!"127.0.0.1".equals(env.getProperty("server.address"))
                || !Integer.valueOf(8443).equals(env.getProperty("server.port", Integer.class))
                || !env.getProperty("server.ssl.enabled", Boolean.class, false)
                || !"need".equalsIgnoreCase(env.getProperty("server.ssl.client-auth"))
                || !"TLSv1.3".equals(env.getProperty("server.ssl.enabled-protocols"))
                || env.getProperty("server.ssl.key-store", "").isBlank()
                || env.getProperty("server.ssl.trust-store", "").isBlank()
                || env.containsProperty("server.forward-headers-strategy")
                || !"none".equalsIgnoreCase(env.getProperty("server.request.header.forwarded.strategy"))
                || !env.getProperty("lanveriq.agent.ingress.assertions-enabled", Boolean.class, false)) {
            throw new IllegalStateException("mtls profile requires the isolated pinned TLSv1.3 connector");
        }
    }
}
