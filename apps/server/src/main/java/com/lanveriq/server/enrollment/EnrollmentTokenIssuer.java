package com.lanveriq.server.enrollment;

import java.time.Duration;
import java.util.Objects;
import java.util.UUID;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.stereotype.Service;
import org.springframework.security.access.AccessDeniedException;
import org.springframework.transaction.annotation.Isolation;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;

/**
 * Internal SRV-02 issuance slice. No HTTP route exists until AUTH-01 binds
 * authenticated session identity to this call and applies CSRF/rate limits.
 */
@Service
public class EnrollmentTokenIssuer {

    private static final int MIN_LIFETIME_SECONDS = 60;
    private static final int MAX_LIFETIME_SECONDS = 15 * 60;

    private final EnrollmentTokenRepository repository;
    private final EnrollmentTokenCodec codec;
    private final EnrollmentSelectionService selection;
    // Single scoped, process-local preparation. No database or filesystem secret.
    private PreparedSecret prepared;

    @Autowired
    EnrollmentTokenIssuer(EnrollmentTokenRepository repository, EnrollmentSelectionService selection) {
        this(repository, new EnrollmentTokenCodec(), Objects.requireNonNull(selection));
    }

    EnrollmentTokenIssuer(EnrollmentTokenRepository repository, EnrollmentTokenCodec codec) {
        this(repository, codec, null);
    }

    EnrollmentTokenIssuer(EnrollmentTokenRepository repository, EnrollmentTokenCodec codec,
                                  EnrollmentSelectionService selection) {
        this.repository = Objects.requireNonNull(repository, "repository");
        this.codec = Objects.requireNonNull(codec, "codec");
        this.selection = selection;
    }

    /**
     * Caller must obtain authenticatedAdminId from a verified server session,
     * never from an untrusted request body. SQL separately enforces group scope.
     */
    @Transactional
    public IssuedToken issue(
            UUID authenticatedAdminId,
            UUID deviceGroupId,
            long policyNoticeVersion,
            Duration lifetime) {
        Objects.requireNonNull(authenticatedAdminId, "authenticatedAdminId");
        Objects.requireNonNull(deviceGroupId, "deviceGroupId");
        Objects.requireNonNull(lifetime, "lifetime");
        if (policyNoticeVersion < 1 || lifetime.getNano() != 0 ||
                lifetime.getSeconds() < MIN_LIFETIME_SECONDS ||
                lifetime.getSeconds() > MAX_LIFETIME_SECONDS) {
            throw new IllegalArgumentException("Invalid notice version or token lifetime");
        }

        var secret = codec.generate();
        UUID tokenId = repository.insertForScopedAdmin(
                authenticatedAdminId, deviceGroupId, policyNoticeVersion,
                Math.toIntExact(lifetime.getSeconds()), secret.verifier());
        // Do not put token/secret in toString, access audit, DB rows or logs.
        return new IssuedToken(tokenId, secret.plaintext(), lifetime);
    }

    /**
     * Explicit read-only preparation for an independent approver. Only the
     * digest is returned; no token is issued or persisted. The caller must
     * deliver this descriptor through the approved independent channel.
     * No new HTTP mapping or automatic approval is provided here.
     */
    @Transactional(readOnly = true)
    public PreparedIssue prepareDevelopmentIssue(UUID group,long notice,Duration lifetime) {
        if (selection==null || group==null || notice<1 || !Duration.ofMinutes(5).equals(lifetime))
            throw developmentDenied();
        var baseline=selection.requireDevelopmentIssuePreparation(group);
        return prepareSecret(baseline,notice);
    }

    public record PreparedIssue(UUID adminId,UUID groupId,long sessionVersion,long serverUid,
            long baselineNotBefore,long baselineExpires,long noticeVersion,long lifetimeSeconds,
            long preparedAt,long expiresAt,String verifierSha256) {
        @Override public String toString() { return "PreparedIssue[REDACTED]"; }
    }

    private record PreparedSecret(DevelopmentEnrollmentApproval.Baseline baseline,
            PreparedIssue descriptor,EnrollmentTokenCodec.IssuedSecret secret,long startedNanos) {
        @Override public String toString() { return "PreparedSecret[REDACTED]"; }
    }

    private synchronized PreparedIssue prepareSecret(DevelopmentEnrollmentApproval.Baseline baseline,long notice) {
        long now=java.time.Instant.now().getEpochSecond();
        long deadline=Math.min(now+120,baseline.expires()-300);
        if (prepared!=null && !expired(prepared,now)) throw developmentDenied();
        prepared=null;
        if (now<baseline.notBefore() || deadline<=now) throw developmentDenied();
        var secret=codec.generate();
        var descriptor=new PreparedIssue(baseline.admin(),baseline.group(),baseline.sessionVersion(),
                baseline.uid(),baseline.notBefore(),baseline.expires(),notice,300,now,deadline,
                java.util.HexFormat.of().formatHex(secret.verifier()));
        prepared=new PreparedSecret(baseline,descriptor,secret,System.nanoTime());
        return descriptor;
    }

    private static boolean expired(PreparedSecret p,long now) {
        return now<p.descriptor().preparedAt() || now>=p.descriptor().expiresAt()
                || System.nanoTime()-p.startedNanos()>=Duration.ofSeconds(
                    p.descriptor().expiresAt()-p.descriptor().preparedAt()).toNanos();
    }

    private synchronized EnrollmentTokenCodec.IssuedSecret takePrepared(
            DevelopmentEnrollmentApproval.IssueTokenApproval approval) {
        var p=prepared;
        // One attempt only, including a denied/rolled-back DB transaction.
        prepared=null;
        long now=java.time.Instant.now().getEpochSecond();
        if (p==null || expired(p,now) || !p.baseline().equals(approval.baseline())
                || p.descriptor().noticeVersion()!=approval.noticeVersion()
                || p.descriptor().lifetimeSeconds()!=approval.lifetimeSeconds()
                || approval.notBefore()<p.descriptor().preparedAt()
                || approval.expires()>p.descriptor().expiresAt()) throw developmentDenied();
        return p.secret();
    }

    private static AccessDeniedException developmentDenied() {
        return new AccessDeniedException("Development enrollment scope not ready");
    }

    /**
     * Dedicated development issue operation. The independently managed root
     * record and DB approval must bind the same prepared verifier. No random
     * secret is generated here, and the caller cannot supply an approval.
     * REQUIRES_NEW owns the
     * entire issue/receipt/audit commit before returning the plaintext.
     */
    @Transactional(propagation = Propagation.REQUIRES_NEW, isolation = Isolation.READ_COMMITTED)
    public IssuedToken issueApprovedDevelopment(UUID group, long notice, Duration lifetime) {
        if (selection == null || group == null || notice < 1
                || !Duration.ofMinutes(5).equals(lifetime)) {
            throw new AccessDeniedException("Development enrollment scope not ready");
        }
        selection.requireFreshDevelopmentIssueTimer();
        var approval = selection.requireLockedIssueTokenScope(group, notice, lifetime);
        var secret = takePrepared(approval);
        UUID tokenId = repository.insertApprovedDevelopment(approval, secret.verifier());
        if (tokenId == null) throw new AccessDeniedException("Development enrollment scope not ready");
        return new IssuedToken(tokenId, secret.plaintext(), lifetime);
    }

    public static final class IssuedToken {
        private final UUID id;
        private final String plaintext;
        private final Duration lifetime;

        private IssuedToken(UUID id, String plaintext, Duration lifetime) {
            this.id = Objects.requireNonNull(id, "id");
            this.plaintext = plaintext;
            this.lifetime = lifetime;
        }

        public UUID id() {
            return id;
        }

        public String plaintext() {
            return plaintext;
        }

        public Duration lifetime() {
            return lifetime;
        }

        @Override
        public String toString() {
            return "IssuedToken[id=" + id + ", plaintext=REDACTED]";
        }
    }
}
