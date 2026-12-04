package com.lanveriq.server.enrollment;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import java.util.UUID;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

class DevelopmentEnrollmentApprovalTest {
    private static final String ADMIN = "018f0000-0000-7000-8000-000000000001";
    private static final String GROUP = "018f0000-0000-7000-8000-000000000002";

    private static String wire() {
        return """
                schema_version=1
                purpose=development-baseline
                server_uid=1000
                admin_id=%s
                group_id=%s
                session_version=3
                not_before_unix=100
                expires_unix=1000
                """.formatted(ADMIN, GROUP);
    }

    private static byte[] bytes(String value) {
        return value.getBytes(StandardCharsets.US_ASCII);
    }

    @Test
    void strictApprovalBindsUidAndExactIdsSessionAndWindow() {
        var approval = DevelopmentEnrollmentApproval.parse(bytes(wire()), 1000, 100).orElseThrow();
        assertEquals(UUID.fromString(ADMIN), approval.admin());
        assertEquals(UUID.fromString(GROUP), approval.group());
        assertEquals(1000L, approval.uid());
        assertEquals(3L, approval.sessionVersion());
        assertEquals(100L, approval.notBefore());
        assertEquals(1000L, approval.expires());
        assertTrue(DevelopmentEnrollmentApproval.parse(bytes(wire()), 1000, 999).isPresent());
        assertTrue(DevelopmentEnrollmentApproval.parse(bytes(wire()), 1000, 1000).isEmpty());
        assertTrue(DevelopmentEnrollmentApproval.parse(bytes(wire()), 1000, 99).isEmpty());
        assertTrue(DevelopmentEnrollmentApproval.parse(bytes(wire()), 1001, 100).isEmpty());
        assertTrue(DevelopmentEnrollmentApproval.parse(bytes(wire()), 0, 100).isEmpty());
    }

    @Test
    void malformedUnknownDuplicateOrOverlongApprovalFailsClosed() {
        String good = wire();
        for (String bad : List.of(
                "", good + "unknown=1\n", good + "server_uid=1000\n",
                good.replace("schema_version=1", "schema_version=2"),
                good.replace("purpose=development-baseline", "purpose=issue-token"),
                good.replace("server_uid=1000", "server_uid=01000"),
                good.replace("session_version=3", "session_version=-1"),
                good.replace("session_version=3", "session_version=9223372036854775808"),
                good.replace("expires_unix=1000", "expires_unix=1001"),
                good.replace("expires_unix=1000", "expires_unix=100"),
                good.replace(ADMIN, "00000000-0000-0000-0000-000000000000"),
                good.replace(GROUP, "018f0000-0000-4000-8000-000000000002"),
                good.replace("\n", "\r\n"), good.stripTrailing(),
                good.replace("server_uid=1000", "server_uid=1000 "),
                "x".repeat(DevelopmentEnrollmentApproval.MAX_BYTES + 1))) {
            assertTrue(DevelopmentEnrollmentApproval.parse(bytes(bad), 1000, 100).isEmpty());
        }
        assertTrue(DevelopmentEnrollmentApproval.parse(null, 1000, 100).isEmpty());
    }

    @Test
    void missingRelativeUntrustedParentAndSymlinkAreRejected(@TempDir Path temp) throws Exception {
        assertTrue(DevelopmentEnrollmentApproval.readProtected(Path.of("approval.properties")).isEmpty());
        assertTrue(DevelopmentEnrollmentApproval.readProtected(temp.resolve("missing")).isEmpty());
        Path file = Files.writeString(temp.resolve("approval.properties"), wire());
        // A temporary directory is not a root-controlled /etc ancestor,
        // even on a root test runner (/tmp is group/world writable).
        assertTrue(DevelopmentEnrollmentApproval.readProtected(file).isEmpty());
        Path alias = Files.createSymbolicLink(temp.resolve("alias"), file);
        assertTrue(DevelopmentEnrollmentApproval.readProtected(alias).isEmpty());
    }
}
