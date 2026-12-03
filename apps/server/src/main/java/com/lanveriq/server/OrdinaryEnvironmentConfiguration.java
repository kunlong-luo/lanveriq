package com.lanveriq.server;

import java.util.Arrays;
import org.springframework.beans.factory.config.BeanFactoryPostProcessor;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.context.annotation.Profile;
import org.springframework.core.env.Environment;

/** Ordinary environment selection is not a release or business capability grant. */
@Configuration(proxyBeanMethods = false)
@Profile({"dev", "prod", "agent-upstream-mtls-acceptance", "db-runtime-separation-acceptance"})
class OrdinaryEnvironmentConfiguration {
    @Bean
    static BeanFactoryPostProcessor ordinaryEnvironmentGuard(Environment environment) {
        return ignored -> requireAllowedEnvironment(environment);
    }

    static void requireAllowedEnvironment(Environment env) {
        if (env.matchesProfiles("agent-upstream-mtls-acceptance", "db-runtime-separation-acceptance")) {
            throw new IllegalStateException("retired acceptance profile; use explicit reviewed acceptance configuration");
        }
        if (env.matchesProfiles("prod")) {
            throw new IllegalStateException("prod profile is blocked until independent production approval");
        }
        if (!Arrays.equals(env.getActiveProfiles(), new String[]{"dev"})) {
            throw new IllegalStateException("dev profile must be explicitly selected on its own");
        }
        LocalTestProfileConfiguration.requireDedicatedTarget(env);
        if (env.getProperty("spring.datasource.password", "").isBlank()) {
            throw new IllegalStateException("dev profile requires an external database password");
        }
    }
}
