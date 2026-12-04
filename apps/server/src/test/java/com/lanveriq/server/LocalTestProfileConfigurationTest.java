package com.lanveriq.server;

import static org.junit.jupiter.api.Assertions.assertDoesNotThrow;
import static org.junit.jupiter.api.Assertions.assertThrows;

import java.util.List;
import java.util.Map;
import org.springframework.boot.env.YamlPropertySourceLoader;
import org.springframework.core.io.ClassPathResource;
import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import org.junit.jupiter.api.Test;
import org.springframework.boot.test.context.runner.ApplicationContextRunner;
import org.springframework.mock.env.MockEnvironment;

class LocalTestProfileConfigurationTest {
    private static MockEnvironment valid() {
        var env = new MockEnvironment()
                .withProperty("server.address", "127.0.0.1")
                .withProperty("spring.datasource.url", "jdbc:postgresql://127.0.0.1:5432/lanveriq")
                .withProperty("spring.datasource.username", "lanveriq");
        env.setActiveProfiles("test");
        return env;
    }

    @Test
    void bundledTestProfileContainsOnlyOptInFixtureDefaults() throws Exception {
        var resource = new ClassPathResource("application-test.yml");
        var env = new MockEnvironment();
        for (var source : new YamlPropertySourceLoader().load("bundled-test", resource)) {
            env.getPropertySources().addLast(source);
        }
        assertEquals("local-test-admin", env.getProperty("lanveriq.bootstrap.login"));
        assertEquals("local-test-devices", env.getProperty("lanveriq.bootstrap.group"));
        assertFalse(env.getProperty("lanveriq.bootstrap.enabled", Boolean.class, true));
        assertEquals("lanveriq", env.getProperty("spring.datasource.password"));
        assertEquals("Lvq!7mK9#qT4vR2x", env.getProperty("lanveriq.test-credentials.admin.password"));
        assertFalse(new ClassPathResource("application-local-test.yml").exists());
    }

    @Test
    void defaultApplicationDoesNotMountTestGuard() {
        new ApplicationContextRunner()
                .withUserConfiguration(LocalTestProfileConfiguration.class)
                .run(context -> org.assertj.core.api.Assertions.assertThat(context)
                        .doesNotHaveBean("localTestTargetGuard"));
    }

    @Test
    void redisRequiresExplicitAuthenticatedSingleLocalTarget() {
        assertDoesNotThrow(() -> LocalTestProfileConfiguration.requireLocalTarget(valid()));
        var enabled = valid().withProperty("lanveriq.redis.enabled", "true")
                .withProperty("spring.data.redis.username", "lanveriq")
                .withProperty("spring.data.redis.password", "synthetic-only");
        assertDoesNotThrow(() -> LocalTestProfileConfiguration.requireLocalTarget(enabled));
        for (var entry : List.of(
                Map.entry("spring.data.redis.host", "other.invalid"),
                Map.entry("spring.data.redis.port", "6380"),
                Map.entry("spring.data.redis.port", "invalid-secret-canary"),
                Map.entry("spring.data.redis.database", "1"),
                Map.entry("spring.data.redis.password", " "),
                Map.entry("spring.data.redis.username", "default"),
                Map.entry("spring.data.redis.username", "merchivra"),
                Map.entry("spring.data.redis.username", ""),
                Map.entry("spring.data.redis.repositories.enabled", "true"),
                Map.entry("spring.data.redis.url", "redis://secret-canary@other.invalid:6379"),
                Map.entry("spring.data.redis.sentinel.master", "other"),
                Map.entry("spring.data.redis.sentinel.nodes[0]", "other.invalid:26379"),
                Map.entry("spring.data.redis.cluster.nodes[0]", "other.invalid:6379"),
                Map.entry("management.health.redis.enabled", "false"))) {
            var invalid = valid().withProperty("lanveriq.redis.enabled", "true")
                    .withProperty("spring.data.redis.username", "lanveriq")
                .withProperty("spring.data.redis.password", "synthetic-only")
                    .withProperty(entry.getKey(), entry.getValue());
            var failure = assertThrows(IllegalStateException.class, () ->
                    LocalTestProfileConfiguration.requireLocalTarget(invalid), entry.getKey());
            assertFalse(failure.toString().contains("secret-canary"));
            assertEquals(null, failure.getCause());
        }
        assertThrows(IllegalStateException.class, () -> LocalTestProfileConfiguration.requireLocalTarget(
                valid().withProperty("lanveriq.redis.enabled", "true")));
        assertThrows(IllegalStateException.class, () -> LocalTestProfileConfiguration.requireLocalTarget(
                valid().withProperty("management.health.redis.enabled", "true")));
        assertThrows(IllegalStateException.class, () -> LocalTestProfileConfiguration.requireLocalTarget(
                valid().withProperty("lanveriq.redis.enabled", "true")
                        .withProperty("spring.data.redis.password", "synthetic-only")));
        var relaxed = valid();
        relaxed.getPropertySources().addFirst(new org.springframework.core.env.SystemEnvironmentPropertySource(
                "synthetic-env", Map.of("LANVERIQ_REDIS_ENABLED", "true",
                        "SPRING_DATA_REDIS_USERNAME", "lanveriq", "SPRING_DATA_REDIS_PASSWORD", "synthetic-only", "SPRING_DATA_REDIS_DATABASE", "2")));
        assertThrows(IllegalStateException.class, () -> LocalTestProfileConfiguration.requireLocalTarget(relaxed));
    }

    @Test
    void ordinaryTestRejectsEnrollmentHttpOverridesBeforeDatabaseInitialization() {
        for (String flag : List.of("lanveriq.enrollment.console-http-enabled",
                "lanveriq.enrollment.pairing-http-enabled")) {
            assertDoesNotThrow(() -> LocalTestProfileConfiguration.requireLocalTarget(
                    valid().withProperty(flag, "false")));
            for (String value : List.of("true", "yes", "1", "", "invalid-secret-canary")) {
                var failure = assertThrows(IllegalStateException.class, () ->
                        LocalTestProfileConfiguration.requireLocalTarget(valid().withProperty(flag, value)));
                assertFalse(failure.toString().contains("secret-canary"));
            }
        }
        var relaxed = valid();
        relaxed.getPropertySources().addFirst(new org.springframework.core.env.SystemEnvironmentPropertySource(
                "synthetic-enrollment", Map.of("LANVERIQ_ENROLLMENT_CONSOLE_HTTP_ENABLED", "true")));
        assertThrows(IllegalStateException.class,
                () -> LocalTestProfileConfiguration.requireLocalTarget(relaxed));
        new ApplicationContextRunner()
                .withUserConfiguration(LocalTestProfileConfiguration.class)
                .withInitializer(context -> context.getEnvironment().setActiveProfiles("test"))
                .withPropertyValues("server.address=127.0.0.1",
                        "spring.datasource.url=jdbc:postgresql://127.0.0.1:5432/lanveriq",
                        "spring.datasource.username=lanveriq",
                        "lanveriq.enrollment.pairing-http-enabled=true")
                .run(context -> org.assertj.core.api.Assertions.assertThat(context).hasFailed());
    }

    @Test
    void onlyDedicatedLocalTargetsAllowed() {
        assertDoesNotThrow(() -> LocalTestProfileConfiguration.requireLocalTarget(valid()));
        var layered = valid();
        layered.setActiveProfiles("test", "mtls");
        assertDoesNotThrow(() -> LocalTestProfileConfiguration.requireLocalTarget(layered));
        var tls = valid();
        tls.setActiveProfiles("test", "agent-upstream-mtls-acceptance");
        assertThrows(IllegalStateException.class,
                () -> LocalTestProfileConfiguration.requireLocalTarget(tls));
        for (var entry : Map.of(
                "server.address", "0.0.0.0",
                "spring.datasource.url", "jdbc:postgresql://example.invalid/lanveriq",
                "spring.datasource.username", "root",
                "spring.datasource.hikari.jdbc-url", "jdbc:postgresql://127.0.0.1:5432/iot_farm",
                "spring.datasource.hikari.username", "root",
                "spring.flyway.url", "jdbc:postgresql://127.0.0.1:5432/iot_farm",
                "spring.flyway.user", "root",
                "spring.datasource.jndi-name", "other").entrySet()) {
            var env = valid().withProperty(entry.getKey(), entry.getValue());
            assertThrows(IllegalStateException.class,
                    () -> LocalTestProfileConfiguration.requireLocalTarget(env), entry.getKey());
        }
        var prod = valid();
        prod.setActiveProfiles("test", "prod");
        assertThrows(IllegalStateException.class,
                () -> LocalTestProfileConfiguration.requireLocalTarget(prod));
    }
}
