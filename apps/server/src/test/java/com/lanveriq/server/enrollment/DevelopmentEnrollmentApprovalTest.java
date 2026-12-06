package com.lanveriq.server.enrollment;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.junit.jupiter.api.Assertions.assertThrows;

import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Duration;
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

    private static String issueWire() {
        return """
                schema_version=1
                purpose=development-issue-token
                server_uid=1000
                admin_id=%s
                group_id=%s
                session_version=3
                baseline_not_before_unix=100
                baseline_expires_unix=1000
                approval_id=018f0000-0000-7000-8000-000000000003
                notice_version=7
                lifetime_seconds=300
                not_before_unix=200
                expires_unix=320
                """.formatted(ADMIN, GROUP);
    }

    @Test
    void issueApprovalBindsExactBaselineAndActionParameters() {
        var baseline = DevelopmentEnrollmentApproval.parse(bytes(wire()), 1000, 200).orElseThrow();
        var action = DevelopmentEnrollmentApproval.parseIssueToken(bytes(issueWire()), baseline, 200).orElseThrow();
        assertEquals(baseline, action.baseline());
        assertEquals(UUID.fromString("018f0000-0000-7000-8000-000000000003"), action.approvalId());
        assertEquals("DevelopmentIssueTokenApproval[REDACTED]", action.toString());
        assertTrue(action.matches(baseline.admin(), baseline.group(), 3, 7, Duration.ofMinutes(5)));
        assertTrue(!action.matches(baseline.group(), baseline.group(), 3, 7, Duration.ofMinutes(5)));
        assertTrue(!action.matches(baseline.admin(), baseline.admin(), 3, 7, Duration.ofMinutes(5)));
        assertTrue(!action.matches(baseline.admin(), baseline.group(), 4, 7, Duration.ofMinutes(5)));
        assertTrue(!action.matches(baseline.admin(), baseline.group(), 3, 8, Duration.ofMinutes(5)));
        assertTrue(!action.matches(baseline.admin(), baseline.group(), 3, 7, Duration.ofSeconds(299)));
        assertTrue(!action.matches(baseline.admin(), baseline.group(), 3, 7, Duration.ofSeconds(300, 1)));
        assertTrue(DevelopmentEnrollmentApproval.parseIssueToken(bytes(issueWire()), baseline, 319).isPresent());
        assertTrue(DevelopmentEnrollmentApproval.parseIssueToken(bytes(issueWire()), baseline, 320).isEmpty());
        assertTrue(DevelopmentEnrollmentApproval.parseIssueToken(bytes(issueWire()), baseline, 199).isEmpty());
    }

    @Test
    void issueApprovalRejectsDifferentBaselineAndMalformedRecords() {
        var baseline = DevelopmentEnrollmentApproval.parse(bytes(wire()), 1000, 200).orElseThrow();
        String good = issueWire();
        for (String bad : List.of(wire(), "", good + "notice_version=7\n",
                good.replace("development-issue-token", "development-register-certificate"),
                good.replace("server_uid=1000", "server_uid=1001"),
                good.replace(ADMIN, GROUP), good.replace(GROUP, ADMIN),
                good.replace("session_version=3", "session_version=4"),
                good.replace("baseline_not_before_unix=100", "baseline_not_before_unix=101"),
                good.replace("baseline_expires_unix=1000", "baseline_expires_unix=999"),
                good.replace("7000-8000-000000000003", "4000-8000-000000000003"),
                good.replace("notice_version=7", "notice_version=0"),
                good.replace("lifetime_seconds=300", "lifetime_seconds=301"),
                good.replace("expires_unix=320", "expires_unix=321"),
                good.replace("not_before_unix=200", "not_before_unix=99"),
                good.replace("\n", "\r\n"), good.stripTrailing(),
                "x".repeat(DevelopmentEnrollmentApproval.MAX_BYTES + 1))) {
            assertTrue(DevelopmentEnrollmentApproval.parseIssueToken(bytes(bad), baseline, 200).isEmpty());
        }
        assertTrue(DevelopmentEnrollmentApproval.parseIssueToken(null, baseline, 200).isEmpty());
        assertTrue(DevelopmentEnrollmentApproval.parseIssueToken(bytes(good), null, 200).isEmpty());
        // A valid short action window cannot extend the baseline's token lifetime.
        String late = good.replace("not_before_unix=200", "not_before_unix=701")
                .replace("expires_unix=320", "expires_unix=800");
        assertTrue(DevelopmentEnrollmentApproval.parseIssueToken(bytes(late), baseline, 701).isEmpty());
    }

    @Test
    void pairApprovalBindsIssuedTokenAndExactCsrAndWindow() {
        var baseline=DevelopmentEnrollmentApproval.parse(bytes(wire()),1000,200).orElseThrow();
        String pair="""
                schema_version=1
                purpose=development-pair
                server_uid=1000
                admin_id=%s
                group_id=%s
                session_version=3
                baseline_not_before_unix=100
                baseline_expires_unix=1000
                approval_id=018f0000-0000-7000-8000-000000000004
                issue_approval_id=018f0000-0000-7000-8000-000000000003
                token_id=018f0000-0000-7000-8000-000000000005
                notice_version=7
                csr_sha256=%s
                spki_sha256=%s
                not_before_unix=200
                expires_unix=320
                """.formatted(ADMIN,GROUP,"a".repeat(64),"b".repeat(64));
        var valid=DevelopmentEnrollmentApproval.parsePair(bytes(pair),baseline,200).orElseThrow();
        assertEquals("a".repeat(64),valid.csrSha256());
        assertEquals("b".repeat(64),valid.spkiSha256());
        assertEquals(UUID.fromString("018f0000-0000-7000-8000-000000000005"),valid.tokenId());
        for(String bad:List.of(issueWire(),pair.replace("development-pair","development-issue-token"),
                pair.replace("000000000004","000000000003"),pair.replace("session_version=3","session_version=4"),
                pair.replace("a".repeat(64),"A".repeat(64)),pair.replace("expires_unix=320","expires_unix=321"),
                pair+"unknown=1\\n")) {
            assertTrue(DevelopmentEnrollmentApproval.parsePair(bytes(bad),baseline,200).isEmpty());
        }
        assertTrue(DevelopmentEnrollmentApproval.parsePair(bytes(pair),baseline,320).isEmpty());
    }

    @Test
    void lifecycleApprovalBindsPurposeParentDeviceCsrAndPinnedLeaf() {
        var baseline=DevelopmentEnrollmentApproval.parse(bytes(wire()),1000,200).orElseThrow();
        String review="""
                schema_version=1
                purpose=development-review
                server_uid=1000
                admin_id=%s
                group_id=%s
                session_version=3
                baseline_not_before_unix=100
                baseline_expires_unix=1000
                approval_id=018f0000-0000-7000-8000-000000000006
                parent_approval_id=018f0000-0000-7000-8000-000000000004
                pair_approval_id=018f0000-0000-7000-8000-000000000004
                device_id=018f0000-0000-7000-8000-000000000005
                csr_sha256=%s
                spki_sha256=%s
                certificate_sha256=-
                issuer_sha256=-
                not_before_unix=200
                expires_unix=320
                """.formatted(ADMIN,GROUP,"a".repeat(64),"b".repeat(64));
        var action=DevelopmentEnrollmentApproval.Action.REVIEW;
        var valid=DevelopmentEnrollmentApproval.parseLifecycle(bytes(review),baseline,action,200).orElseThrow();
        assertEquals(valid.pairApprovalId(),valid.parentApprovalId());
        assertTrue(DevelopmentEnrollmentApproval.parseLifecycle(bytes(review),baseline,action,320).isEmpty());
        assertTrue(DevelopmentEnrollmentApproval.parseLifecycle(bytes(review),baseline,
                DevelopmentEnrollmentApproval.Action.REGISTER,200).isEmpty());
        String register=review.replace("purpose=development-review","purpose=development-register")
                .replace("parent_approval_id=018f0000-0000-7000-8000-000000000004",
                         "parent_approval_id=018f0000-0000-7000-8000-000000000007")
                .replace("certificate_sha256=-","certificate_sha256="+"c".repeat(64))
                .replace("issuer_sha256=-","issuer_sha256="+"d".repeat(64));
        assertTrue(DevelopmentEnrollmentApproval.parseLifecycle(bytes(register),baseline,
                DevelopmentEnrollmentApproval.Action.REGISTER,200).isPresent());
        for(String bad:List.of(register.replace("issuer_sha256="+"d".repeat(64),"issuer_sha256=-"),
                register.replace("session_version=3","session_version=4"),
                register.replace("expires_unix=320","expires_unix=321"),
                register.replace("csr_sha256="+"a".repeat(64),"csr_sha256="+"A".repeat(64)))) {
            assertTrue(DevelopmentEnrollmentApproval.parseLifecycle(bytes(bad),baseline,
                    DevelopmentEnrollmentApproval.Action.REGISTER,200).isEmpty());
        }
        assertTrue(DevelopmentEnrollmentApproval.parseLifecycle(bytes(register.replace("development-register","development-activate")),
                baseline,DevelopmentEnrollmentApproval.Action.ACTIVATE,200).isPresent());
    }

    @Test
    void independentClosureCanOutliveBaselineButCannotChangeExactPurposeOrStage() {
        String close="""
                schema_version=1
                purpose=development-close
                server_uid=1000
                admin_id=%s
                group_id=%s
                session_version=3
                baseline_not_before_unix=100
                baseline_expires_unix=1000
                approval_id=018f0000-0000-7000-8000-000000000006
                issue_approval_id=018f0000-0000-7000-8000-000000000003
                token_id=018f0000-0000-7000-8000-000000000007
                pair_approval_id=-
                device_id=-
                credential_id=-
                certificate_sha256=-
                not_before_unix=1100
                expires_unix=1220
                """.formatted(ADMIN,GROUP);
        var a=DevelopmentEnrollmentApproval.parseClose(bytes(close),1000,1100).orElseThrow();
        assertEquals(null,a.deviceId());
        assertEquals(1000,a.baseline().expires());
        for(String bad:List.of(close.replace("purpose=development-close","purpose=development-pair"),
                close.replace("device_id=-","device_id=018f0000-0000-7000-8000-000000000005"),
                close.replace("certificate_sha256=-","certificate_sha256="+"a".repeat(64)),
                close.replace("expires_unix=1220","expires_unix=1221"))) {
            assertTrue(DevelopmentEnrollmentApproval.parseClose(bytes(bad),1000,1100).isEmpty());
        }
        assertTrue(DevelopmentEnrollmentApproval.parseClose(bytes(close),1001,1100).isEmpty());
        assertTrue(DevelopmentEnrollmentApproval.parseClose(bytes(close),1000,1220).isEmpty());
    }

    @Test
    void transportApprovalPinsPurposeSeparatePeersIssuerRoleAndExpiry() {
        String edge=edgeWire(100,900);
        String transport=transportWire(edge,200,800);
        assertTrue(DevelopmentEnrollmentHttpMode.parse(bytes(transport),1000,200).isPresent());
        for(String invalid:List.of(transport.replace("b".repeat(64),"a".repeat(64)),
                transport.replace("schema_version=2","schema_version=1"),
                transport.replace("web_edge_sha256="+sha256(edge)+"\n",""),
                transport.replace(sha256(edge),"0".repeat(64)),
                transport.replace("https://console","http://console"),
                transport.replace("runtime_role=lanveriq_dev_runtime","runtime_role=lanveriq"),
                transport.replace("expires_unix=800","expires_unix=1101"),
                transport.replace("development-transport","development-baseline"))) {
            assertTrue(DevelopmentEnrollmentHttpMode.parse(bytes(invalid),1000,200).isEmpty());
        }
        assertTrue(DevelopmentEnrollmentHttpMode.parse(bytes(transport),1001,200).isEmpty());
        assertTrue(DevelopmentEnrollmentHttpMode.parse(bytes(transport),1000,800).isEmpty());
        var approved=DevelopmentEnrollmentHttpMode.parse(bytes(transport),1000,200).orElseThrow();
        assertTrue(DevelopmentEnrollmentHttpMode.matchesEdge(approved,bytes(edge),200));
        for(String changed:List.of(edge.replace("web_gid=1002","web_gid=1003"),edge+"\n",
                edge.replace("schema_version=2","schema_version=1"),
                edge.replace("expires_unix=900","expires_unix=899"))) {
            assertTrue(!DevelopmentEnrollmentHttpMode.matchesEdge(approved,bytes(changed),200));
        }
        assertTrue(!DevelopmentEnrollmentHttpMode.matchesEdge(approved,bytes(edge),800));
        for(String invalid:List.of(edge.replace("operator_uid=1001","operator_uid=1000"),
                edge.replace("web_uid=1002","web_uid=1000"),
                edge.replace("web_uid=1002","web_uid=1001"),edgeWire(201,900),edgeWire(100,799))) {
            var bound=DevelopmentEnrollmentHttpMode.parse(bytes(transportWire(invalid,200,800)),1000,200).orElseThrow();
            assertTrue(!DevelopmentEnrollmentHttpMode.matchesEdge(bound,bytes(invalid),200));
        }
        var request=new org.springframework.mock.web.MockHttpServletRequest();
        assertTrue(!DevelopmentEnrollmentHttpMode.trustedPeer(request,"a".repeat(64)));
        var env=new org.springframework.mock.env.MockEnvironment().withProperty("lanveriq.enrollment.development-http-enabled","true");
        assertThrows(org.springframework.security.access.AccessDeniedException.class,()->DevelopmentEnrollmentHttpMode.requireConsoleMode(env,request));
        request.addHeader(DevelopmentEnrollmentHttpMode.HEADER,"development");
        DevelopmentEnrollmentHttpMode.requireConsoleMode(env,request);
        assertThrows(org.springframework.security.access.AccessDeniedException.class,()->DevelopmentEnrollmentHttpMode.requireConsoleMode(new org.springframework.mock.env.MockEnvironment(),request));
        assertThrows(org.springframework.security.access.AccessDeniedException.class,()->DevelopmentEnrollmentHttpMode.require(env,request,DevelopmentEnrollmentHttpMode.Route.CONSOLE));
    }


    private static String sha256(String value) {
        try {
            return java.util.HexFormat.of().formatHex(java.security.MessageDigest.getInstance("SHA-256").digest(bytes(value)));
        } catch(java.security.GeneralSecurityException impossible) {throw new AssertionError(impossible);}
    }

    private static String edgeWire(long start,long end) {
        return """
                schema_version=2
                purpose=development-web-edge
                operator_uid=1001
                web_uid=1002
                web_gid=1002
                container_id=%s
                baseline_sha256=%s
                console_ca_sha256=%s
                materials_sha256=%s
                not_before_unix=%d
                expires_unix=%d
                """.formatted("1".repeat(64),"2".repeat(64),"3".repeat(64),"4".repeat(64),start,end);
    }

    private static String transportWire(String edge,long start,long end) {
        return """
                schema_version=2
                purpose=development-transport
                server_uid=1000
                console_origin=https://console.lanveriq.internal
                console_proxy_sha256=%s
                enrollment_host=enroll.lanveriq.internal
                enrollment_proxy_sha256=%s
                agent_host=agent.lanveriq.internal
                agent_proxy_sha256=%s
                issuer_sha256=%s
                runtime_role=lanveriq_dev_runtime
                web_edge_sha256=%s
                not_before_unix=%d
                expires_unix=%d
                """.formatted("a".repeat(64),"b".repeat(64),"c".repeat(64),"d".repeat(64),sha256(edge),start,end);
    }

    @Test
    void liveRuntimeRoleRejectsWithdrawnOrReplacedSharedEdgeWithoutRestart() {
        long now=java.time.Instant.now().getEpochSecond();
        String edge=edgeWire(now-10,now+300);
        String transport=transportWire(edge,now-5,now+120);
        Path edgePath=Path.of("/etc/lanveriq-web/enrollment-development-edge.properties");
        Path transportPath=Path.of("/etc/lanveriq-server/enrollment-development-transport.properties");
        try(var root=org.mockito.Mockito.mockStatic(DevelopmentEnrollmentApproval.class,
                org.mockito.Mockito.CALLS_REAL_METHODS)) {
            root.when(DevelopmentEnrollmentApproval::serverUid).thenReturn(java.util.Optional.of(1000L));
            root.when(()->DevelopmentEnrollmentApproval.readProtected(transportPath)).thenReturn(java.util.Optional.of(bytes(transport)));
            root.when(()->DevelopmentEnrollmentApproval.readProtected(edgePath)).thenReturn(java.util.Optional.of(bytes(edge)));
            assertEquals("lanveriq_dev_runtime",DevelopmentEnrollmentHttpMode.approvedRuntimeRole());
            root.when(()->DevelopmentEnrollmentApproval.readProtected(edgePath)).thenReturn(java.util.Optional.empty());
            assertThrows(org.springframework.security.access.AccessDeniedException.class,DevelopmentEnrollmentHttpMode::approvedRuntimeRole);
            root.when(()->DevelopmentEnrollmentApproval.readProtected(edgePath))
                    .thenReturn(java.util.Optional.of(bytes(edge.replace("web_gid=1002","web_gid=1003"))));
            assertThrows(org.springframework.security.access.AccessDeniedException.class,DevelopmentEnrollmentHttpMode::approvedRuntimeRole);
            // Revoke or replace the edge between its initial observation
            // and the transport recheck, with transport itself still unchanged.
            root.when(()->DevelopmentEnrollmentApproval.readProtected(edgePath))
                    .thenReturn(java.util.Optional.of(bytes(edge)),java.util.Optional.empty());
            assertThrows(org.springframework.security.access.AccessDeniedException.class,DevelopmentEnrollmentHttpMode::approvedRuntimeRole);
            root.when(()->DevelopmentEnrollmentApproval.readProtected(edgePath))
                    .thenReturn(java.util.Optional.of(bytes(edge)),
                            java.util.Optional.of(bytes(edge.replace("web_gid=1002","web_gid=1003"))));
            assertThrows(org.springframework.security.access.AccessDeniedException.class,DevelopmentEnrollmentHttpMode::approvedRuntimeRole);
            root.when(()->DevelopmentEnrollmentApproval.readProtected(edgePath)).thenReturn(java.util.Optional.of(bytes(edge)));
            root.when(()->DevelopmentEnrollmentApproval.readProtected(transportPath))
                    .thenReturn(java.util.Optional.of(bytes(transport)),java.util.Optional.empty());
            assertThrows(org.springframework.security.access.AccessDeniedException.class,DevelopmentEnrollmentHttpMode::approvedRuntimeRole);
        }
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
