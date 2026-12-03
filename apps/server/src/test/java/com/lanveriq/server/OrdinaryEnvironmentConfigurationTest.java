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
        for (String profile : new String[]{"agent-upstream-mtls-acceptance",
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
                "application-test.yml", "application-prod.yml"}) {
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
