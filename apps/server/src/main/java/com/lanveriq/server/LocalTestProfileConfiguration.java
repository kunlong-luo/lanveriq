package com.lanveriq.server;

import java.util.Arrays;
import org.springframework.boot.context.properties.bind.Bindable;
import org.springframework.boot.context.properties.bind.Binder;
import org.springframework.beans.factory.config.BeanFactoryPostProcessor;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.context.annotation.Profile;
import org.springframework.core.env.Environment;

/** Prevent accidental use of the public disposable test defaults against another target. */
@Configuration(proxyBeanMethods = false)
@Profile("test")
class LocalTestProfileConfiguration {
    private static final String URL = "jdbc:postgresql://127.0.0.1:5432/lanveriq";
    private static final String USER = "lanveriq";

    @Bean
    static BeanFactoryPostProcessor localTestTargetGuard(Environment environment) {
        return ignored -> requireLocalTarget(environment);
    }

    static void requireLocalTarget(Environment env) {
        if (!Arrays.equals(env.getActiveProfiles(), new String[]{"test"})
                && !Arrays.equals(env.getActiveProfiles(), new String[]{"test", "mtls"})) {
            throw new IllegalStateException("test profile requires the dedicated loopback development database and listener");
        }
        requireDedicatedTarget(env);
    }

    static void requireDedicatedTarget(Environment env) {
        if (!"127.0.0.1".equals(env.getProperty("server.address"))
                || !URL.equals(env.getProperty("spring.datasource.url"))
                || !USER.equals(env.getProperty("spring.datasource.username"))
                || !URL.equals(env.getProperty("spring.datasource.hikari.jdbc-url", URL))
                || !USER.equals(env.getProperty("spring.datasource.hikari.username", USER))
                || !URL.equals(env.getProperty("spring.flyway.url", URL))
                || !USER.equals(env.getProperty("spring.flyway.user", USER))
                || !env.getProperty("spring.datasource.jndi-name", "").isBlank()) {
            throw new IllegalStateException("development profiles require the dedicated loopback development database and listener");
        }
        requireSharedRedis(env);
    }

    private static void requireSharedRedis(Environment env) {
        // Inspect effective relaxed binding, not only literal YAML. No network
        // access here. Keep credentials and potentially sensitive URLs out of errors.
        boolean valid;
        try {
            var binder = Binder.get(env);
            boolean enabled = binder.bind("lanveriq.redis.enabled", Boolean.class).orElse(false);
            boolean health = binder.bind("management.health.redis.enabled", Boolean.class).orElse(enabled);
            valid = health == enabled && (!enabled || (
                    "127.0.0.1".equals(binder.bind("spring.data.redis.host", String.class).orElse("127.0.0.1"))
                    && binder.bind("spring.data.redis.port", Integer.class).orElse(6379) == 6379
                    && binder.bind("spring.data.redis.database", Integer.class).orElse(0) == 0
                    && "lanveriq".equals(binder.bind("spring.data.redis.username", String.class).orElse(""))
                    && !binder.bind("spring.data.redis.password", String.class).orElse("").isBlank()
                    && !binder.bind("spring.data.redis.repositories.enabled", Boolean.class).orElse(false)
                    && !binder.bind("spring.data.redis.url", String.class).isBound()
                    && !binder.bind("spring.data.redis.sentinel.master", String.class).isBound()
                    && !binder.bind("spring.data.redis.sentinel.nodes", Bindable.listOf(String.class)).isBound()
                    && !binder.bind("spring.data.redis.cluster.nodes", Bindable.listOf(String.class)).isBound()));
        } catch (RuntimeException ignored) {
            // Binding exceptions can contain the original input value.
            throw new IllegalStateException("invalid local Redis configuration");
        }
        if (!valid) {
            throw new IllegalStateException("local Redis requires the single authenticated loopback service and consistent health gate");
        }
    }
}
