package com.lanveriq.server;

import static org.assertj.core.api.Assertions.assertThat;
import static org.junit.jupiter.api.Assertions.assertDoesNotThrow;
import static org.junit.jupiter.api.Assertions.assertThrows;

import org.junit.jupiter.api.Test;
import org.springframework.boot.env.YamlPropertySourceLoader;
import org.springframework.boot.test.context.runner.ApplicationContextRunner;
import org.springframework.core.io.ClassPathResource;
import org.springframework.mock.env.MockEnvironment;

class OrdinaryEnvironmentConfigurationTest {
    private static MockEnvironment dev() {
        var env = new MockEnvironment()
                .withProperty("server.address", "127.0.0.1")
                .withProperty("spring.datasource.url", "jdbc:postgresql://127.0.0.1:5432/lanveriq")
                .withProperty("spring.datasource.username", "lanveriq")
                .withProperty("spring.datasource.password", "synthetic-only");
        env.setActiveProfiles("dev");
        return env;
    }

    @Test
    void devRequiresExplicitProfileDedicatedTargetAndExternalPassword() {
        assertDoesNotThrow(() -> OrdinaryEnvironmentConfiguration.requireAllowedEnvironment(dev()));
        for (String[] profiles : new String[][]{
                {"dev", "test"}, {"dev", "agent-upstream-mtls-acceptance"},
                {"dev", "db-runtime-separation-acceptance"}, {"dev", "prod"}}) {
            var env = dev();
            env.setActiveProfiles(profiles);
            assertThrows(IllegalStateException.class,
                    () -> OrdinaryEnvironmentConfiguration.requireAllowedEnvironment(env));
        }
        for (var invalid : java.util.Map.of(
                "server.address", "0.0.0.0",
                "spring.datasource.url", "jdbc:postgresql://example.invalid/lanveriq",
                "spring.datasource.username", "root",
                "spring.datasource.hikari.jdbc-url", "jdbc:postgresql://127.0.0.1:5432/other",
                "spring.datasource.password", "").entrySet()) {
            var env = dev().withProperty(invalid.getKey(), invalid.getValue());
            assertThrows(IllegalStateException.class,
                    () -> OrdinaryEnvironmentConfiguration.requireAllowedEnvironment(env), invalid.getKey());
        }
        var implicit = dev();
        implicit.setActiveProfiles();
        implicit.setDefaultProfiles("dev");
        assertThrows(IllegalStateException.class,
                () -> OrdinaryEnvironmentConfiguration.requireAllowedEnvironment(implicit));
    }

    @Test
    void ordinaryProfilesCannotOpenEnrollmentHttpByConfigurationAlone() {
        for (String flag : new String[]{"lanveriq.enrollment.console-http-enabled",
                "lanveriq.enrollment.pairing-http-enabled"}) {
            assertThrows(IllegalStateException.class, () -> OrdinaryEnvironmentConfiguration
                    .requireAllowedEnvironment(dev().withProperty(flag, "true")));
            for (String[] profiles : new String[][]{{"dev", "mtls"}, {"test", "mtls"}}) {
                assertThrows(IllegalStateException.class, () -> OrdinaryEnvironmentConfiguration
                        .requireAllowedEnvironment(mtls(profiles).withProperty(flag, "true")));
            }
            // Preserve the standalone, isolated mTLS workflow configuration.
            // This configuration test does not grant or prove runtime isolation.
            assertDoesNotThrow(() -> OrdinaryEnvironmentConfiguration
                    .requireAllowedEnvironment(mtls("mtls").withProperty(flag, "true")));
        }
        assertDoesNotThrow(() -> OrdinaryEnvironmentConfiguration.requireAllowedEnvironment(
                dev().withProperty("lanveriq.console.auth.enabled", "true")
                        .withProperty("lanveriq.device-directory.http-enabled", "true")));
    }

    @Test
    void devAndLayeredMtlsReuseTheRedisTargetGuard() {
        assertDoesNotThrow(() -> OrdinaryEnvironmentConfiguration.requireAllowedEnvironment(
                dev().withProperty("lanveriq.redis.enabled", "true")
                        .withProperty("spring.data.redis.username", "lanveriq")
                        .withProperty("spring.data.redis.password", "synthetic-only")));
        assertThrows(IllegalStateException.class, () -> OrdinaryEnvironmentConfiguration.requireAllowedEnvironment(
                dev().withProperty("lanveriq.redis.enabled", "true")));
        assertThrows(IllegalStateException.class, () -> OrdinaryEnvironmentConfiguration.requireAllowedEnvironment(
                mtls("dev", "mtls").withProperty("lanveriq.redis.enabled", "true")
                        .withProperty("spring.data.redis.username", "lanveriq")
                        .withProperty("spring.data.redis.password", "synthetic-only")
                        .withProperty("spring.data.redis.url", "redis://other.invalid:6379")));
    }

    @Test
    void prodRejectsContextEvenWithExternalOverrides() {
        new ApplicationContextRunner()
                .withUserConfiguration(OrdinaryEnvironmentConfiguration.class)
                .withInitializer(context -> context.getEnvironment().setActiveProfiles("prod"))
                .withPropertyValues("spring.main.web-application-type=servlet", "spring.flyway.enabled=true")
                .run(context -> {
                    assertThat(context).hasFailed();
                    assertThat(context.getStartupFailure())
                            .hasStackTraceContaining("prod profile is blocked until independent production approval");
                });
    }

    @Test
    void defaultAndTestDoNotActivateOrdinaryGuard() {
        for (String profile : new String[]{"default", "test"}) {
            new ApplicationContextRunner()
                    .withUserConfiguration(OrdinaryEnvironmentConfiguration.class)
                    .withInitializer(context -> context.getEnvironment().setActiveProfiles(profile))
                    .run(context -> assertThat(context).doesNotHaveBean("ordinaryEnvironmentGuard"));
        }
    }

    @Test
    void retiredAcceptanceProfilesFailClosedInsteadOfFallingBackToDefaults() {
        for (String profile : new String[]{"local", "local-test", "agent-upstream-mtls-acceptance",
                "db-runtime-separation-acceptance"}) {
            assertThat(new ClassPathResource("application-" + profile + ".yml").exists()).isFalse();
            new ApplicationContextRunner()
                    .withUserConfiguration(OrdinaryEnvironmentConfiguration.class)
                    .withInitializer(context -> context.getEnvironment().setActiveProfiles(profile))
                    .run(context -> {
                        assertThat(context).hasFailed();
                        assertThat(context.getStartupFailure())
                                .hasStackTraceContaining("retired acceptance profile");
                    });
        }
    }

    @Test
    void bundledForwardedHeadersUseCurrentBootPropertyAndDenyImplicitTrust() throws Exception {
        var env = new MockEnvironment();
        var loader = new YamlPropertySourceLoader();
        for (String file : new String[]{"application.yml", "application-dev.yml",
                "application-test.yml", "application-prod.yml", "application-mtls.yml"}) {
            for (var source : loader.load(file, new ClassPathResource(file))) {
                assertThat(source.containsProperty("server.forward-headers-strategy")).isFalse();
                if (!file.equals("application.yml")) {
                    assertThat(source.containsProperty("server.request.header.forwarded.strategy")).isFalse();
                }
                env.getPropertySources().addLast(source);
            }
        }
        assertThat(env.getProperty("server.request.header.forwarded.strategy")).isEqualTo("none");
    }

    private static MockEnvironment mtls(String... profiles) {
        var env = dev().withProperty("server.port", "8443")
                .withProperty("server.ssl.enabled", "true")
                .withProperty("server.ssl.client-auth", "need")
                .withProperty("server.ssl.enabled-protocols", "TLSv1.3")
                .withProperty("server.ssl.key-store", "synthetic")
                .withProperty("server.ssl.trust-store", "synthetic")
                .withProperty("server.request.header.forwarded.strategy", "none")
                .withProperty("lanveriq.agent.ingress.assertions-enabled", "true");
        env.setActiveProfiles(profiles);
        return env;
    }

    @Test
    void mtlsCanOnlyBeExplicitlyLayeredLastAndRetainsTlsAndDatabaseGuards() {
        for (String[] profiles : new String[][]{{"mtls"}, {"dev", "mtls"}, {"test", "mtls"}}) {
            assertDoesNotThrow(() -> OrdinaryEnvironmentConfiguration.requireAllowedEnvironment(mtls(profiles)));
        }
        for (String[] profiles : new String[][]{{"mtls", "test"}, {"mtls", "dev"},
                {"prod", "mtls"}, {"dev", "test", "mtls"}, {"mtls", "other"}, {"local", "mtls"}}) {
            assertThrows(IllegalStateException.class,
                    () -> OrdinaryEnvironmentConfiguration.requireAllowedEnvironment(mtls(profiles)));
        }
        for (var invalid : java.util.Map.of(
                "server.address", "0.0.0.0", "server.port", "18081",
                "server.ssl.enabled", "false", "server.ssl.client-auth", "want",
                "server.ssl.enabled-protocols", "TLSv1.2", "server.ssl.key-store", "",
                "server.ssl.trust-store", "", "server.request.header.forwarded.strategy", "framework",
                "lanveriq.agent.ingress.assertions-enabled", "false",
                "spring.datasource.url", "jdbc:postgresql://example.invalid/other").entrySet()) {
            assertThrows(IllegalStateException.class, () -> OrdinaryEnvironmentConfiguration
                    .requireAllowedEnvironment(mtls("test", "mtls").withProperty(invalid.getKey(), invalid.getValue())));
        }
        var implicit = mtls();
        implicit.setDefaultProfiles("mtls");
        assertThrows(IllegalStateException.class,
                () -> OrdinaryEnvironmentConfiguration.requireAllowedEnvironment(implicit));
    }

    @Test
    void bootLoadsProfileFilesInExplicitOrderWithoutStartingDatabaseOrListener() {
        var runner = new ApplicationContextRunner()
                .withInitializer(new org.springframework.boot.test.context.ConfigDataApplicationContextInitializer())
                .withUserConfiguration(OrdinaryEnvironmentConfiguration.class, LocalTestProfileConfiguration.class)
                .withPropertyValues("spring.config.location=classpath:/",
                        "LANVERIQ_DB_PASSWORD=synthetic-only",
                        "LANVERIQ_BACKEND_TLS_KEYSTORE=synthetic-key.p12",
                        "LANVERIQ_BACKEND_TLS_KEYSTORE_PASSWORD=synthetic-only",
                        "LANVERIQ_BACKEND_TLS_CADDY_CLIENT_TRUSTSTORE=synthetic-trust.p12",
                        "LANVERIQ_BACKEND_TLS_CADDY_CLIENT_TRUSTSTORE_PASSWORD=synthetic-only",
                        "LANVERIQ_CADDY_UPSTREAM_CLIENT_DER_SHA256=" + "a".repeat(64));
        runner.withPropertyValues("spring.profiles.active=test").run(context -> {
            assertThat(context).hasNotFailed();
            var env = context.getEnvironment();
            assertThat(env.getProperty("server.port", Integer.class)).isEqualTo(18081);
            assertThat(env.getProperty("server.ssl.enabled", Boolean.class, false)).isFalse();
            assertThat(env.getProperty("lanveriq.agent.ingress.assertions-enabled", Boolean.class)).isFalse();
        });
        for (String profiles : new String[]{"dev,mtls", "test,mtls"}) {
            runner.withPropertyValues("spring.profiles.active=" + profiles).run(context -> {
                assertThat(context).hasNotFailed();
                var env = context.getEnvironment();
                assertThat(env.getProperty("server.port", Integer.class)).isEqualTo(8443);
                assertThat(env.getProperty("server.ssl.client-auth")).isEqualTo("need");
                assertThat(env.getProperty("spring.datasource.url"))
                        .isEqualTo("jdbc:postgresql://127.0.0.1:5432/lanveriq");
                assertThat(env.getProperty("lanveriq.agent.ingress.assertions-enabled", Boolean.class)).isTrue();
            });
        }
        for (String profiles : new String[]{"mtls,test", "prod,mtls", "local"}) {
            runner.withPropertyValues("spring.profiles.active=" + profiles)
                    .run(context -> assertThat(context).hasFailed());
        }
    }

    @Test
    void privateDevYamlSuppliesLocalSettingsWithoutEnvironmentVariables(
            @org.junit.jupiter.api.io.TempDir java.nio.file.Path directory) throws Exception {
        // Same external profile file for plain dev and explicit dev,mtls.
        // Synthetic values only; no actual key store, database or listener.
        var file = directory.resolve("application-dev.yml");
        var yaml = """
                spring:
                  datasource:
                    password: synthetic-only
                ---
                spring:
                  config:
                    activate:
                      on-profile: mtls
                server:
                  ssl:
                    key-store: synthetic-key.p12
                    key-store-password: synthetic-only
                    trust-store: synthetic-trust.p12
                    trust-store-password: synthetic-only
                lanveriq:
                  agent:
                    ingress:
                      trusted-proxy-cert-sha256: "%s"
                  console:
                    auth:
                      enabled: true
                      origin: https://console.lanveriq.internal
                  device-directory:
                    enabled: true
                    http-enabled: true
                """.formatted("a".repeat(64));
        java.nio.file.Files.writeString(file, yaml);
        var runner = new ApplicationContextRunner()
                .withInitializer(context -> {
                    context.getEnvironment().getPropertySources().remove("systemEnvironment");
                    new org.springframework.boot.test.context.ConfigDataApplicationContextInitializer()
                            .initialize(context);
                })
                .withUserConfiguration(OrdinaryEnvironmentConfiguration.class, LocalTestProfileConfiguration.class)
                .withPropertyValues("spring.config.location=classpath:/",
                        "spring.config.additional-location=" + directory.toUri());
        runner.withPropertyValues("spring.profiles.active=dev").run(context -> {
            assertThat(context).hasNotFailed();
            var env = context.getEnvironment();
            assertThat(env.getProperty("spring.datasource.password")).isEqualTo("synthetic-only");
            assertThat(env.getProperty("server.port", Integer.class)).isEqualTo(18081);
            assertThat(env.getProperty("server.ssl.enabled", Boolean.class, false)).isFalse();
            assertThat(env.getProperty("lanveriq.console.auth.enabled", Boolean.class)).isFalse();
            assertThat(env.getProperty("lanveriq.device-directory.http-enabled", Boolean.class)).isFalse();
        });
        runner.withPropertyValues("spring.profiles.active=dev,mtls").run(context -> {
            assertThat(context).hasNotFailed();
            var env = context.getEnvironment();
            assertThat(env.getProperty("spring.datasource.password")).isEqualTo("synthetic-only");
            assertThat(env.getProperty("server.port", Integer.class)).isEqualTo(8443);
            assertThat(env.getProperty("server.ssl.key-store")).isEqualTo("synthetic-key.p12");
            assertThat(env.getProperty("server.ssl.trust-store")).isEqualTo("synthetic-trust.p12");
            assertThat(env.getProperty("server.ssl.key-store-password")).isEqualTo("synthetic-only");
            assertThat(env.getProperty("server.ssl.trust-store-password")).isEqualTo("synthetic-only");
            assertThat(env.getProperty("server.ssl.client-auth")).isEqualTo("need");
            assertThat(env.getProperty("lanveriq.agent.ingress.trusted-proxy-cert-sha256")).isEqualTo("a".repeat(64));
            assertThat(env.getProperty("lanveriq.console.auth.enabled", Boolean.class)).isTrue();
            assertThat(env.getProperty("lanveriq.device-directory.http-enabled", Boolean.class)).isTrue();
            assertThat(env.getProperty("lanveriq.enrollment.console-http-enabled", Boolean.class)).isFalse();
            assertThat(env.getProperty("lanveriq.redis.enabled", Boolean.class)).isFalse();
        });
        // External YAML must not become an alternate enrollment or TLS grant.
        java.nio.file.Files.writeString(file, yaml.replace("key-store: synthetic-key.p12",
                "client-auth: want\n    key-store: synthetic-key.p12"));
        runner.withPropertyValues("spring.profiles.active=dev,mtls")
                .run(context -> assertThat(context).hasFailed());
    }

    @Test
    void sharedDatabaseRedisAndLoggingDefaultsAreInherited() throws Exception {
        var loader = new YamlPropertySourceLoader();
        for (String profile : new String[]{"dev", "test", "mtls"}) {
            var env = new MockEnvironment().withProperty("LANVERIQ_DB_PASSWORD", "synthetic-only");
            for (var source : loader.load(profile, new ClassPathResource("application-" + profile + ".yml"))) {
                assertThat(source.containsProperty("spring.datasource.url")).isFalse();
                assertThat(source.containsProperty("spring.datasource.username")).isFalse();
                assertThat(source.containsProperty("spring.data.redis.host")).isFalse();
                assertThat(source.containsProperty("logging.level.root")).isFalse();
                env.getPropertySources().addLast(source);
            }
            for (var source : loader.load("base", new ClassPathResource("application.yml"))) {
                env.getPropertySources().addLast(source);
            }
            assertThat(env.getProperty("spring.datasource.url")).isEqualTo("jdbc:postgresql://127.0.0.1:5432/lanveriq");
            assertThat(env.getProperty("spring.datasource.username")).isEqualTo("lanveriq");
            assertThat(env.getProperty("spring.data.redis.host")).isEqualTo("127.0.0.1");
            assertThat(env.getProperty("spring.data.redis.port", Integer.class)).isEqualTo(6379);
            assertThat(env.getProperty("spring.data.redis.database", Integer.class)).isZero();
            assertThat(env.getProperty("spring.data.redis.username")).isEqualTo("lanveriq");
            assertThat(env.getProperty("spring.data.redis.repositories.enabled", Boolean.class)).isFalse();
            assertThat(env.getProperty("lanveriq.redis.enabled", Boolean.class)).isFalse();
            assertThat(env.getProperty("management.health.redis.enabled", Boolean.class)).isFalse();
            env.setProperty("lanveriq.redis.enabled", "true");
            assertThat(env.getProperty("management.health.redis.enabled", Boolean.class)).isTrue();
            assertThat(env.getProperty("logging.level.root")).isEqualTo("INFO");
            for (String logger : new String[]{"org.hibernate.SQL", "org.hibernate.orm.jdbc.bind",
                    "org.hibernate.orm.jdbc.extract", "org.springframework.jdbc.core.StatementCreatorUtils",
                    "org.apache.http.wire", "org.apache.hc.client5.http.wire", "okhttp3.logging"}) {
                assertThat(env.getProperty("logging.level." + logger)).isEqualTo("OFF");
            }
            assertThat(env.getProperty("logging.logback.rollingpolicy.max-file-size")).isEqualTo("10MB");
            assertThat(env.getProperty("logging.logback.rollingpolicy.max-history", Integer.class)).isEqualTo(7);
            assertThat(env.getProperty("logging.logback.rollingpolicy.total-size-cap")).isEqualTo("100MB");
            assertThat(env.containsProperty("logging.file.name")).isFalse();
        }
        var prod = new MockEnvironment();
        for (var source : loader.load("prod", new ClassPathResource("application-prod.yml"))) {
            prod.getPropertySources().addLast(source);
        }
        assertThat(prod.getProperty("logging.structured.format.console")).isEqualTo("ecs");
    }

    @Test
    void bundledDevAndProdContainNoFixtureCredentialsOrCapabilityOverrides() throws Exception {
        var loader = new YamlPropertySourceLoader();
        for (String profile : new String[]{"dev", "prod"}) {
            var sources = loader.load(profile, new ClassPathResource("application-" + profile + ".yml"));
            var env = new MockEnvironment().withProperty("LANVERIQ_DB_PASSWORD", "external-synthetic");
            for (var source : sources) {
                env.getPropertySources().addLast(source);
                assertThat(source).isInstanceOf(org.springframework.core.env.EnumerablePropertySource.class);
                var names = ((org.springframework.core.env.EnumerablePropertySource<?>) source).getPropertyNames();
                assertThat(names).noneMatch(name -> name.startsWith("lanveriq.") || name.startsWith("spring.profiles."));
            }
            assertThat(env.getProperty("spring.datasource.password")).isEqualTo("external-synthetic");
            if (profile.equals("prod")) {
                assertThat(env.getProperty("spring.main.web-application-type")).isEqualTo("none");
                assertThat(env.getProperty("spring.flyway.enabled", Boolean.class)).isFalse();
            }
        }
    }
}
