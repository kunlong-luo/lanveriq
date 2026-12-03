package com.lanveriq.server;

import static org.junit.jupiter.api.Assertions.*;

import java.time.Duration;
import java.util.UUID;
import org.junit.jupiter.api.Test;
import org.springframework.boot.test.context.runner.ApplicationContextRunner;
import org.springframework.dao.DataAccessException;
import org.springframework.data.redis.connection.RedisPassword;
import org.springframework.data.redis.connection.RedisStandaloneConfiguration;
import org.springframework.data.redis.connection.lettuce.LettuceClientConfiguration;
import org.springframework.data.redis.connection.lettuce.LettuceConnectionFactory;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.testcontainers.containers.GenericContainer;
import org.testcontainers.images.builder.Transferable;
import org.testcontainers.junit.jupiter.Container;
import org.testcontainers.junit.jupiter.Testcontainers;
import org.testcontainers.utility.DockerImageName;
import com.lanveriq.server.redis.RedisDeviceRefreshHints;
import com.lanveriq.server.redis.RedisFeatureConfiguration;

/** Disposable Redis only; no existing host service, shared volume or production secret. */
@Testcontainers
class RedisSharedAclIT {
    private static final String PREFIX = "lanveriq:v0_1:device-refetch:";
    private static final String PASSWORD = UUID.randomUUID().toString();
    private static final String ADMIN_PASSWORD = UUID.randomUUID().toString();

    @Container
    static final GenericContainer<?> REDIS = new GenericContainer<>(DockerImageName.parse("redis:8.2.11-alpine"))
            .withCopyToContainer(Transferable.of(
                    "user default off\n"
                    + "user fixture-admin on >" + ADMIN_PASSWORD + " ~* &* +@all\n"
                    + "user lanveriq on >" + PASSWORD + " ~" + PREFIX + "* resetchannels -@all"
                    + " +get +set +ping +hello +info +client|setinfo +client|setname\n"),
                    "/tmp/lanveriq-test.acl")
            .withCommand("redis-server", "--aclfile", "/tmp/lanveriq-test.acl",
                    "--save", "", "--appendonly", "no")
            .withExposedPorts(6379);

    private static LettuceConnectionFactory factory(String password) {
        var config = new RedisStandaloneConfiguration(REDIS.getHost(), REDIS.getMappedPort(6379));
        config.setUsername("lanveriq");
        config.setPassword(RedisPassword.of(password));
        var factory = new LettuceConnectionFactory(config, LettuceClientConfiguration.builder()
                .commandTimeout(Duration.ofSeconds(2)).build());
        factory.afterPropertiesSet();
        return factory;
    }

    private static String admin(String... command) throws Exception {
        var args = new String[command.length + 6];
        System.arraycopy(new String[]{"redis-cli", "--raw", "--user", "fixture-admin", "--pass", ADMIN_PASSWORD},
                0, args, 0, 6);
        System.arraycopy(command, 0, args, 6, command.length);
        var result = REDIS.execInContainer(args);
        assertEquals(0, result.getExitCode(), "isolated Redis admin fixture failed");
        return result.getStdout().strip();
    }

    @Test
    void restrictedUserCanOnlyUseExpiringHintsAndDeniedCredentialsDegrade() throws Exception {
        var device = UUID.randomUUID();
        var key = PREFIX + device;
        var foreign = "merchivra:synthetic-canary";
        assertEquals("OK", admin("SET", foreign, "unchanged"));
        var connection = factory(PASSWORD);
        var denied = factory("incorrect-disposable-password");
        try {
            var template = new StringRedisTemplate(connection);
            var badTemplate = new StringRedisTemplate(denied);
            new ApplicationContextRunner().withUserConfiguration(RedisFeatureConfiguration.class)
                    .withPropertyValues("lanveriq.redis.enabled=true")
                    .withBean(StringRedisTemplate.class, () -> template)
                    .run(context -> {
                        assertNull(context.getStartupFailure());
                        var hints = context.getBean(RedisDeviceRefreshHints.class);
                        assertFalse(hints.bestEffortHasHint(device));
                        assertTrue(hints.bestEffortMarkChanged(device));
                        assertTrue(hints.bestEffortHasHint(device));
                    });
            assertEquals("1", admin("GET", key));
            long ttl = Long.parseLong(admin("PTTL", key));
            assertTrue(ttl > 0 && ttl <= 90_000, "bounded hint TTL");
            try (var redis = connection.getConnection()) {
                assertEquals("PONG", redis.ping());
                assertNotNull(redis.serverCommands().info("server"));
            }
            assertThrows(DataAccessException.class, () -> template.opsForValue().get(foreign));
            assertThrows(DataAccessException.class, () -> template.opsForValue().set(foreign, "changed"));
            assertEquals("unchanged", admin("GET", foreign));
            // DRYRUN tests denial without executing destructive commands, even in this fixture.
            for (String[] command : new String[][]{
                    {"FLUSHALL"}, {"FLUSHDB"}, {"KEYS", "*"}, {"SCAN", "0"},
                    {"CONFIG", "GET", "*"}, {"ACL", "LIST"}, {"SELECT", "1"},
                    {"PUBLISH", "foreign", "value"}, {"DEL", key}}) {
                var dry = new String[command.length + 3];
                System.arraycopy(new String[]{"ACL", "DRYRUN", "lanveriq"}, 0, dry, 0, 3);
                System.arraycopy(command, 0, dry, 3, command.length);
                assertTrue(admin(dry).contains("no permissions"), "command must be refused: " + command[0]);
            }
            assertEquals("1", admin("PEXPIRE", key, "1"));
            // Observe the real expired key, without waiting the full production TTL.
            long deadline = System.nanoTime() + Duration.ofSeconds(3).toNanos();
            while (template.opsForValue().get(key) != null && System.nanoTime() < deadline) {
                Thread.sleep(10);
            }
            assertNull(template.opsForValue().get(key));
            new ApplicationContextRunner().withUserConfiguration(RedisFeatureConfiguration.class)
                    .withPropertyValues("lanveriq.redis.enabled=true")
                    .withBean(StringRedisTemplate.class, () -> badTemplate)
                    .run(context -> {
                        assertNull(context.getStartupFailure());
                        var hints = context.getBean(RedisDeviceRefreshHints.class);
                        assertFalse(hints.bestEffortMarkChanged(device));
                        assertFalse(hints.bestEffortHasHint(device));
                    });
            assertEquals("unchanged", admin("GET", foreign));
            assertEquals("", admin("GET", key));
        } finally {
            denied.destroy();
            connection.destroy();
        }
    }
}
