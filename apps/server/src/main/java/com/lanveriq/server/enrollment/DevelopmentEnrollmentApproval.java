package com.lanveriq.server.enrollment;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.LinkOption;
import java.nio.file.Path;
import java.time.Instant;
import java.util.Map;
import java.util.Optional;
import java.util.UUID;

/**
 * Internal Linux development baseline approval, independently managed by root.
 * This is NOT an action approval, bearer token, write permit or HTTP mount.
 * No provisioner or path override: ordinary application configuration cannot
 * manufacture approval. Root/package updates are outside the threat model.
 */
final class DevelopmentEnrollmentApproval {
    private static final Path APPROVAL =
            Path.of("/etc/lanveriq-server/enrollment-development-session.properties");
    static final int MAX_BYTES = 1024;
    private static final long MAX_WINDOW_SECONDS = 900;

    private DevelopmentEnrollmentApproval() {}

    record Baseline(long uid, UUID admin, UUID group, long sessionVersion,
                    long notBefore, long expires) {
        @Override public String toString() { return "DevelopmentBaseline[REDACTED]"; }
    }

    static Optional<Baseline> current() {
        try {
            if (System.getenv().containsKey("CI") || System.getenv().containsKey("GITHUB_ACTIONS")) {
                return Optional.empty();
            }
            long uid = Integer.toUnsignedLong(((Number) Files.getAttribute(
                    Path.of("/proc/self"), "unix:uid")).intValue());
            if (uid == 0 || uid == 0xffffffffL) return Optional.empty();
            return readProtected(APPROVAL).flatMap(bytes ->
                    parse(bytes, uid, Instant.now().getEpochSecond()));
        } catch (IOException | RuntimeException ignored) {
            return Optional.empty();
        }
    }

    // The only production caller uses the constant above. Package visibility
    // permits rejection tests without installing files into /etc.
    static Optional<byte[]> readProtected(Path path) {
        try {
            if (!path.isAbsolute() || !path.equals(path.normalize())) return Optional.empty();
            for (Path parent = path.getParent(); parent != null; parent = parent.getParent()) {
                var a = Files.readAttributes(parent, "unix:uid,mode", LinkOption.NOFOLLOW_LINKS);
                if (number(a, "uid") != 0 || (number(a, "mode") & 0170000) != 0040000
                        || (number(a, "mode") & 0022) != 0) return Optional.empty();
            }
            var before = fileAttributes(path);
            if (!protectedFile(before)) return Optional.empty();
            byte[] bytes;
            try (var input = Files.newInputStream(path, LinkOption.NOFOLLOW_LINKS)) {
                bytes = input.readNBytes(MAX_BYTES + 1);
            }
            var after = fileAttributes(path);
            if (bytes.length == 0 || bytes.length > MAX_BYTES
                    || bytes.length != number(before, "size") || !before.equals(after)) {
                return Optional.empty();
            }
            return Optional.of(bytes);
        } catch (IOException | RuntimeException ignored) {
            // Never expose file data, path input or exceptions to callers/logs.
            return Optional.empty();
        }
    }

    private static Map<String, Object> fileAttributes(Path path) throws IOException {
        return Files.readAttributes(path, "unix:uid,mode,nlink,size,ino,dev,lastModifiedTime",
                LinkOption.NOFOLLOW_LINKS);
    }

    private static long number(Map<String, Object> attributes, String name) {
        return ((Number) attributes.get(name)).longValue();
    }

    private static boolean protectedFile(Map<String, Object> a) {
        long mode = number(a, "mode");
        return number(a, "uid") == 0 && (mode & 0170000) == 0100000
                && ((mode & 07777) == 0644 || (mode & 07777) == 0444)
                && number(a, "nlink") == 1 && number(a, "size") > 0
                && number(a, "size") <= MAX_BYTES;
    }

    // Canonical fixed-order ASCII properties, no duplicate/unknown fields,
    // escape syntax, comments, CRLF, whitespace or optional fields.
    static Optional<Baseline> parse(byte[] bytes, long uid, long now) {
        if (bytes == null || bytes.length == 0 || bytes.length > MAX_BYTES
                || uid <= 0 || uid >= 0xffffffffL || now < 0) return Optional.empty();
        for (byte b : bytes) {
            if (b != '\n' && (b < 0x20 || b > 0x7e)) return Optional.empty();
        }
        try {
            String[] lines = new String(bytes, StandardCharsets.US_ASCII).split("\n", -1);
            if (lines.length != 9 || !lines[8].isEmpty()
                    || !lines[0].equals("schema_version=1")
                    || !lines[1].equals("purpose=development-baseline")) return Optional.empty();
            long approvedUid = decimal(value(lines[2], "server_uid"));
            UUID admin = uuid(value(lines[3], "admin_id"));
            UUID group = uuid(value(lines[4], "group_id"));
            long session = decimal(value(lines[5], "session_version"));
            long notBefore = decimal(value(lines[6], "not_before_unix"));
            long expires = decimal(value(lines[7], "expires_unix"));
            if (approvedUid != uid || notBefore > now || expires <= now
                    || expires <= notBefore || expires - notBefore > MAX_WINDOW_SECONDS) {
                return Optional.empty();
            }
            return Optional.of(new Baseline(uid, admin, group, session, notBefore, expires));
        } catch (RuntimeException ignored) {
            return Optional.empty();
        }
    }

    private static String value(String line, String key) {
        String prefix = key + "=";
        if (!line.startsWith(prefix)) throw new IllegalArgumentException();
        return line.substring(prefix.length());
    }

    private static long decimal(String raw) {
        if (!raw.matches("0|[1-9][0-9]{0,18}")) throw new IllegalArgumentException();
        return Long.parseLong(raw);
    }

    private static UUID uuid(String raw) {
        UUID id = UUID.fromString(raw);
        if (!id.toString().equals(raw) || id.version() != 7 || id.variant() != 2) {
            throw new IllegalArgumentException();
        }
        return id;
    }
}
