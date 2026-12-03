package com.lanveriq.server;

import static org.assertj.core.api.Assertions.assertThat;

import java.nio.charset.StandardCharsets;
import java.util.List;
import java.util.Set;
import java.util.TreeSet;
import org.junit.jupiter.api.Test;
import org.springframework.boot.env.YamlPropertySourceLoader;
import org.springframework.core.env.EnumerablePropertySource;
import org.springframework.core.io.ByteArrayResource;
import org.springframework.core.io.ClassPathResource;
import org.springframework.core.io.Resource;
import tools.jackson.databind.json.JsonMapper;

/** Audit the resolved libraries' metadata, without starting Spring, a database or a listener. */
class BundledConfigurationMetadataTest {
    private static final String RETIRED = "server.forward-headers-strategy";
    private static final String CURRENT = "server.request.header.forwarded.strategy";

    private record Metadata(Set<String> known, Set<String> deprecated) {}

    private static Metadata resolvedMetadata() throws Exception {
        var known = new TreeSet<String>();
        var deprecated = new TreeSet<String>();
        var mapper = JsonMapper.builder().build();
        var resources = BundledConfigurationMetadataTest.class.getClassLoader()
                .getResources("META-INF/spring-configuration-metadata.json");
        while (resources.hasMoreElements()) {
            try (var stream = resources.nextElement().openStream()) {
                var properties = mapper.readTree(stream).path("properties");
                for (var entry : properties) {
                    var name = entry.path("name").asString();
                    if (name.isBlank()) {
                        continue;
                    }
                    known.add(name);
                    if (entry.hasNonNull("deprecation")
                            || entry.path("deprecated").asBoolean(false)) {
                        deprecated.add(name);
                    }
                }
            }
        }
        return new Metadata(Set.copyOf(known), Set.copyOf(deprecated));
    }

    private static Set<String> deprecatedNames(Resource resource, Metadata metadata)
            throws Exception {
        var violations = new TreeSet<String>();
        for (var source : new YamlPropertySourceLoader().load("metadata-audit", resource)) {
            if (!(source instanceof EnumerablePropertySource<?> enumerable)) {
                throw new IllegalStateException("YAML property names cannot be enumerated");
            }
            for (var key : enumerable.getPropertyNames()) {
                // Match exact metadata keys and indexed list elements. Do not
                // interpret unknown application keys or arbitrary map members.
                var name = key.replaceFirst("\\[\\d+\\]$", "");
                if (metadata.deprecated().contains(name)) {
                    violations.add(name);
                }
            }
        }
        return violations;
    }

    @Test
    void currentApplicationYamlAndExplicitTlsOverlayAvoidKnownDeprecatedProperties()
            throws Exception {
        var metadata = resolvedMetadata();
        // Non-vacuous control against the actual Spring Boot 4.2 dependency.
        assertThat(metadata.known()).contains(CURRENT, "spring.application.name",
                "spring.data.redis.database", "spring.data.redis.username", "logging.structured.format.console",
                "logging.logback.rollingpolicy.max-file-size", "logging.logback.rollingpolicy.max-history",
                "logging.logback.rollingpolicy.total-size-cap");
        assertThat(metadata.deprecated()).contains(RETIRED).doesNotContain(CURRENT);

        for (var resource : List.of(
                new ClassPathResource("application.yml"),
                new ClassPathResource("application-dev.yml"),
                new ClassPathResource("application-test.yml"),
                new ClassPathResource("application-prod.yml"),
                new ClassPathResource("application-mtls.yml"))) {
            // Only filenames and property names are emitted on failure;
            // no values, resolved placeholders, credentials or PKI contents.
            assertThat(deprecatedNames(resource, metadata))
                    .as("Known deprecated keys in %s", resource.getFilename())
                    .isEmpty();
        }
    }

    @Test
    void negativeFixtureDetectsRetiredPropertyWithoutTreatingCustomKeysAsDeprecated()
            throws Exception {
        var metadata = resolvedMetadata();
        var fixture = new ByteArrayResource("""
                server:
                  forward-headers-strategy: none
                lanveriq:
                  synthetic-unknown-key: true
                """.getBytes(StandardCharsets.UTF_8));
        assertThat(deprecatedNames(fixture, metadata)).containsExactly(RETIRED);
    }
}
