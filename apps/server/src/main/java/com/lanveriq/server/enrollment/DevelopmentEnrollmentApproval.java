package com.lanveriq.server.enrollment;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.LinkOption;
import java.nio.file.Path;
import java.time.Duration;
import java.time.Instant;
import java.util.Map;
import java.util.Optional;
import java.util.UUID;

/**
 * Internal Linux development approval records, independently managed by root.
 * A baseline is observation-only. An issue-token match is NOT consumption
 * or an HTTP mount; the dedicated V31 transaction must consume it.
 * No provisioner or path override: ordinary application configuration cannot
 * manufacture approval. Root/package updates are outside the threat model.
 */
final class DevelopmentEnrollmentApproval {
    private static final Path APPROVAL =
            Path.of("/etc/lanveriq-server/enrollment-development-session.properties");
    private static final Path ISSUE_TOKEN_APPROVAL =
            Path.of("/etc/lanveriq-server/enrollment-development-issue-token.properties");
    private static final Path PAIR_APPROVAL =
            Path.of("/etc/lanveriq-server/enrollment-development-pair.properties");
    static final int MAX_BYTES = 1024;
    private static final long MAX_WINDOW_SECONDS = 900;
    private static final long MAX_ACTION_WINDOW_SECONDS = 120;
    private static final long ISSUE_LIFETIME_SECONDS = 300;

    private DevelopmentEnrollmentApproval() {}

    record Baseline(long uid, UUID admin, UUID group, long sessionVersion,
                    long notBefore, long expires) {
        @Override public String toString() { return "DevelopmentBaseline[REDACTED]"; }
    }

    private static Optional<Long> serverUid() {
        try {
            if (System.getenv().containsKey("CI") || System.getenv().containsKey("GITHUB_ACTIONS"))
                return Optional.empty();
            long uid = Integer.toUnsignedLong(((Number) Files.getAttribute(
                    Path.of("/proc/self"), "unix:uid")).intValue());
            return uid==0 || uid==0xffffffffL ? Optional.empty() : Optional.of(uid);
        } catch (IOException | RuntimeException ignored) { return Optional.empty(); }
    }

    static Optional<Baseline> current() {
        return serverUid().flatMap(uid -> readProtected(APPROVAL).flatMap(bytes ->
                parse(bytes,uid,Instant.now().getEpochSecond())));
    }

    record IssueTokenApproval(Baseline baseline, UUID approvalId, long noticeVersion,
                              long lifetimeSeconds, long notBefore, long expires) {
        @Override public String toString() { return "DevelopmentIssueTokenApproval[REDACTED]"; }

        boolean matches(UUID admin, UUID group, long sessionVersion,
                        long notice, Duration lifetime) {
            return baseline.admin().equals(admin) && baseline.group().equals(group)
                    && baseline.sessionVersion() == sessionVersion
                    && noticeVersion == notice && Duration.ofSeconds(lifetimeSeconds).equals(lifetime);
        }
    }

    /**
     * Observation only: no caller may treat a matching record as a consumed
     * approval. EnrollmentSelectionService reobserves it around the locked
     * precondition; the dedicated EnrollmentTokenIssuer write uses V31 to
     * durably consume the unique ID with its exact token and audit. This
     * reader alone never grants a write or mounts a route.
     */
    static Optional<IssueTokenApproval> currentIssueToken(UUID admin, UUID group,
            long sessionVersion, long notice, Duration lifetime) {
        var baseline = current();
        if (baseline.isEmpty()) return Optional.empty();
        var candidate = readProtected(ISSUE_TOKEN_APPROVAL).flatMap(bytes ->
                parseIssueToken(bytes, baseline.get(), Instant.now().getEpochSecond()));
        if (candidate.isEmpty() || !candidate.get().matches(admin, group, sessionVersion, notice, lifetime)
                || current().filter(baseline.get()::equals).isEmpty()) return Optional.empty();
        // Detect observed replacement/withdrawal or expiry, not atomic root/DB locking.
        return readProtected(ISSUE_TOKEN_APPROVAL).flatMap(bytes ->
                parseIssueToken(bytes, baseline.get(), Instant.now().getEpochSecond()))
                .filter(candidate.get()::equals);
    }

    record PairApproval(Baseline baseline, UUID approvalId, UUID issueApprovalId, UUID tokenId,
                        long noticeVersion, String csrSha256, String spkiSha256, long notBefore, long expires) {
        @Override public String toString() { return "DevelopmentPairApproval[REDACTED]"; }
    }

    static Optional<PairApproval> currentPair(long notice, CertificateSigningRequestValidator.ValidatedCsr csr) {
        var baseline = current();
        if (baseline.isEmpty() || csr == null) return Optional.empty();
        var candidate = readProtected(PAIR_APPROVAL).flatMap(bytes ->
                parsePair(bytes, baseline.get(), Instant.now().getEpochSecond()));
        if (candidate.isEmpty() || candidate.get().noticeVersion()!=notice
                || !candidate.get().csrSha256().equals(csr.csrSha256Digest())
                || !candidate.get().spkiSha256().equals(csr.spkiSha256Digest())
                || current().filter(baseline.get()::equals).isEmpty()) return Optional.empty();
        return readProtected(PAIR_APPROVAL).flatMap(bytes ->
                parsePair(bytes, baseline.get(), Instant.now().getEpochSecond())).filter(candidate.get()::equals);
    }

    static Optional<PairApproval> parsePair(byte[] bytes, Baseline baseline, long now) {
        if (!canonicalAscii(bytes) || baseline == null || now < 0) return Optional.empty();
        try {
            String[] lines = new String(bytes, StandardCharsets.US_ASCII).split("\\n", -1);
            if (lines.length != 17 || !lines[16].isEmpty()
                    || !lines[0].equals("schema_version=1")
                    || !lines[1].equals("purpose=development-pair")) return Optional.empty();
            var bound = new Baseline(decimal(value(lines[2], "server_uid")),
                    uuid(value(lines[3], "admin_id")), uuid(value(lines[4], "group_id")),
                    decimal(value(lines[5], "session_version")),
                    decimal(value(lines[6], "baseline_not_before_unix")),
                    decimal(value(lines[7], "baseline_expires_unix")));
            UUID id = uuid(value(lines[8], "approval_id"));
            UUID issue = uuid(value(lines[9], "issue_approval_id"));
            UUID token = uuid(value(lines[10], "token_id"));
            long notice = decimal(value(lines[11], "notice_version"));
            String csr = value(lines[12], "csr_sha256");
            String spki = value(lines[13], "spki_sha256");
            long start = decimal(value(lines[14], "not_before_unix"));
            long end = decimal(value(lines[15], "expires_unix"));
            if (!bound.equals(baseline) || bound.uid()<=0 || bound.uid()>=0xffffffffL
                    || bound.notBefore()>now || bound.expires()<=now
                    || bound.expires()-bound.notBefore()>MAX_WINDOW_SECONDS
                    || id.equals(issue) || notice<1 || !csr.matches("[0-9a-f]{64}")
                    || !spki.matches("[0-9a-f]{64}") || start<bound.notBefore()
                    || start>now || end<=now || end>bound.expires() || end<=start
                    || end-start>MAX_ACTION_WINDOW_SECONDS) return Optional.empty();
            return Optional.of(new PairApproval(bound,id,issue,token,notice,csr,spki,start,end));
        } catch (RuntimeException ignored) { return Optional.empty(); }
    }

    enum Action {
        REVIEW("review"), REGISTER("register"), ACTIVATE("activate");
        private final String code;
        Action(String code) { this.code=code; }
        String code() { return code; }
        Path file() { return Path.of("/etc/lanveriq-server/enrollment-development-"+code+".properties"); }
    }

    record LifecycleApproval(Baseline baseline, Action action, UUID approvalId,
            UUID parentApprovalId, UUID pairApprovalId, UUID deviceId, String csrSha256,
            String spkiSha256, String fingerprint, String issuer, long notBefore, long expires) {
        @Override public String toString() { return "DevelopmentLifecycleApproval[REDACTED]"; }
    }

    static Optional<LifecycleApproval> currentLifecycle(Action action, UUID device) {
        if (action==null || device==null) return Optional.empty();
        var baseline=current();
        if (baseline.isEmpty()) return Optional.empty();
        var candidate=readProtected(action.file()).flatMap(bytes ->
                parseLifecycle(bytes,baseline.get(),action,Instant.now().getEpochSecond()));
        if (candidate.isEmpty() || !device.equals(candidate.get().deviceId())
                || current().filter(baseline.get()::equals).isEmpty()) return Optional.empty();
        return readProtected(action.file()).flatMap(bytes ->
                parseLifecycle(bytes,baseline.get(),action,Instant.now().getEpochSecond()))
                .filter(candidate.get()::equals);
    }

    static Optional<LifecycleApproval> parseLifecycle(byte[] bytes, Baseline baseline, Action action, long now) {
        if (!canonicalAscii(bytes) || baseline==null || action==null || now<0) return Optional.empty();
        try {
            String[] lines=new String(bytes,StandardCharsets.US_ASCII).split("\\n",-1);
            if (lines.length!=19 || !lines[18].isEmpty() || !lines[0].equals("schema_version=1")
                    || !lines[1].equals("purpose=development-"+action.code())) return Optional.empty();
            var bound=new Baseline(decimal(value(lines[2],"server_uid")),uuid(value(lines[3],"admin_id")),
                    uuid(value(lines[4],"group_id")),decimal(value(lines[5],"session_version")),
                    decimal(value(lines[6],"baseline_not_before_unix")),decimal(value(lines[7],"baseline_expires_unix")));
            UUID id=uuid(value(lines[8],"approval_id"));
            UUID parent=uuid(value(lines[9],"parent_approval_id"));
            UUID pair=uuid(value(lines[10],"pair_approval_id"));
            UUID device=uuid(value(lines[11],"device_id"));
            String csr=value(lines[12],"csr_sha256"),spki=value(lines[13],"spki_sha256");
            String fingerprint=value(lines[14],"certificate_sha256"),issuer=value(lines[15],"issuer_sha256");
            long start=decimal(value(lines[16],"not_before_unix")),end=decimal(value(lines[17],"expires_unix"));
            if (!bound.equals(baseline) || bound.uid()<=0 || bound.uid()>=0xffffffffL
                    || bound.notBefore()>now || bound.expires()<=now || bound.expires()-bound.notBefore()>MAX_WINDOW_SECONDS
                    || id.equals(parent) || id.equals(pair)
                    || (action==Action.REVIEW)!=parent.equals(pair)
                    || !csr.matches("[0-9a-f]{64}") || !spki.matches("[0-9a-f]{64}")
                    || start<bound.notBefore() || start>now || end<=now || end>bound.expires()
                    || end<=start || end-start>MAX_ACTION_WINDOW_SECONDS) return Optional.empty();
            if (action==Action.REVIEW ? !("-".equals(fingerprint) && "-".equals(issuer))
                    : !(fingerprint.matches("[0-9a-f]{64}") && issuer.matches("[0-9a-f]{64}"))) return Optional.empty();
            return Optional.of(new LifecycleApproval(bound,action,id,parent,pair,device,csr,spki,
                    fingerprint,issuer,start,end));
        } catch (RuntimeException ignored) { return Optional.empty(); }
    }

    /**
     * Terminal reduction of authority. Unlike enrollment actions, a close
     * approval may outlive the original baseline and is independently
     * root-managed. Bind the old immutable issue tuple and exact reached stage.
     */
    record CloseApproval(Baseline baseline,UUID approvalId,UUID issueApprovalId,UUID tokenId,
            UUID pairApprovalId,UUID deviceId,UUID credentialId,String fingerprint,long notBefore,long expires) {
        @Override public String toString() { return "DevelopmentCloseApproval[REDACTED]"; }
    }

    private static final Path CLOSE_APPROVAL =
            Path.of("/etc/lanveriq-server/enrollment-development-close.properties");

    static Optional<CloseApproval> currentClose(UUID issue) {
        return serverUid().flatMap(uid -> readProtected(CLOSE_APPROVAL).flatMap(bytes ->
                parseClose(bytes,uid,Instant.now().getEpochSecond())))
                .filter(a -> a.issueApprovalId().equals(issue));
    }

    static Optional<CloseApproval> parseClose(byte[] bytes,long uid,long now) {
        if (!canonicalAscii(bytes) || uid<=0 || uid>=0xffffffffL || now<0) return Optional.empty();
        try {
            String[] lines=new String(bytes,StandardCharsets.US_ASCII).split("\\n",-1);
            if (lines.length!=18 || !lines[17].isEmpty() || !lines[0].equals("schema_version=1")
                    || !lines[1].equals("purpose=development-close")) return Optional.empty();
            var b=new Baseline(decimal(value(lines[2],"server_uid")),uuid(value(lines[3],"admin_id")),
                    uuid(value(lines[4],"group_id")),decimal(value(lines[5],"session_version")),
                    decimal(value(lines[6],"baseline_not_before_unix")),decimal(value(lines[7],"baseline_expires_unix")));
            UUID approval=uuid(value(lines[8],"approval_id")),issue=uuid(value(lines[9],"issue_approval_id")),
                    token=uuid(value(lines[10],"token_id"));
            UUID pair=optionalUuid(value(lines[11],"pair_approval_id")),device=optionalUuid(value(lines[12],"device_id")),
                    credential=optionalUuid(value(lines[13],"credential_id"));
            String fingerprint=value(lines[14],"certificate_sha256");
            long start=decimal(value(lines[15],"not_before_unix")),end=decimal(value(lines[16],"expires_unix"));
            if (b.uid()!=uid || b.notBefore()>now || b.expires()<=b.notBefore()
                    || b.expires()-b.notBefore()>MAX_WINDOW_SECONDS || approval.equals(issue)
                    || (pair==null)!=(device==null) || (credential!=null && device==null)
                    || (credential==null ? !"-".equals(fingerprint) : !fingerprint.matches("[0-9a-f]{64}"))
                    || start<b.notBefore() || start>now || end<=now || end<=start
                    || end-start>MAX_ACTION_WINDOW_SECONDS) return Optional.empty();
            return Optional.of(new CloseApproval(b,approval,issue,token,pair,device,credential,
                    fingerprint,start,end));
        } catch (RuntimeException ignored) { return Optional.empty(); }
    }

    private static UUID optionalUuid(String raw) { return "-".equals(raw)?null:uuid(raw); }

    // Runtime readers use only the constants above. Package visibility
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
        if (!canonicalAscii(bytes) || uid <= 0 || uid >= 0xffffffffL || now < 0)
            return Optional.empty();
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

    // Separate purpose and file: a baseline record cannot authorize issuance.
    // Bind the complete baseline tuple, not just the administrator/group.
    static Optional<IssueTokenApproval> parseIssueToken(byte[] bytes, Baseline baseline, long now) {
        if (!canonicalAscii(bytes) || baseline == null || now < 0) return Optional.empty();
        try {
            String[] lines = new String(bytes, StandardCharsets.US_ASCII).split("\n", -1);
            if (lines.length != 14 || !lines[13].isEmpty()
                    || !lines[0].equals("schema_version=1")
                    || !lines[1].equals("purpose=development-issue-token")) return Optional.empty();
            var bound = new Baseline(decimal(value(lines[2], "server_uid")),
                    uuid(value(lines[3], "admin_id")), uuid(value(lines[4], "group_id")),
                    decimal(value(lines[5], "session_version")),
                    decimal(value(lines[6], "baseline_not_before_unix")),
                    decimal(value(lines[7], "baseline_expires_unix")));
            UUID approvalId = uuid(value(lines[8], "approval_id"));
            long notice = decimal(value(lines[9], "notice_version"));
            long lifetime = decimal(value(lines[10], "lifetime_seconds"));
            long notBefore = decimal(value(lines[11], "not_before_unix"));
            long expires = decimal(value(lines[12], "expires_unix"));
            if (!bound.equals(baseline) || bound.uid() <= 0 || bound.uid() >= 0xffffffffL
                    || bound.notBefore() > now || bound.expires() <= now
                    || bound.expires() <= bound.notBefore()
                    || bound.expires() - bound.notBefore() > MAX_WINDOW_SECONDS
                    || notice < 1 || lifetime != ISSUE_LIFETIME_SECONDS
                    || notBefore < bound.notBefore() || notBefore > now || expires <= now
                    || expires > bound.expires() || expires <= notBefore
                    || expires - notBefore > MAX_ACTION_WINDOW_SECONDS
                    || bound.expires() - now < lifetime) return Optional.empty();
            return Optional.of(new IssueTokenApproval(bound, approvalId, notice, lifetime, notBefore, expires));
        } catch (RuntimeException ignored) {
            return Optional.empty();
        }
    }

    private static boolean canonicalAscii(byte[] bytes) {
        if (bytes == null || bytes.length == 0 || bytes.length > MAX_BYTES) return false;
        for (byte b : bytes) {
            if (b != '\n' && (b < 0x20 || b > 0x7e)) return false;
        }
        return true;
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
