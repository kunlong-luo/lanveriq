package com.lanveriq.server.enrollment;

import java.util.Objects;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Isolation;
import org.springframework.security.access.AccessDeniedException;

/**
 * SRV-02 internal operation: no HTTP controller until the enrollment-only
 * TLS host, notice verification and rate/size enforcement are implemented.
 */
@Service
public class PendingEnrollmentService {

    private final PendingEnrollmentRepository repository;
    private final EnrollmentTokenCodec tokens;
    private final CertificateSigningRequestValidator csrs;
    private final EnrollmentSelectionService selection;

    @Autowired
    PendingEnrollmentService(PendingEnrollmentRepository repository, EnrollmentSelectionService selection) {
        this(repository, new EnrollmentTokenCodec(), new CertificateSigningRequestValidator(),
                Objects.requireNonNull(selection));
    }

    // Existing in-package unit fixtures exercise only the legacy operation.
    PendingEnrollmentService(PendingEnrollmentRepository repository) {
        this(repository,new EnrollmentTokenCodec(),new CertificateSigningRequestValidator());
    }

    PendingEnrollmentService(PendingEnrollmentRepository repository,
                             EnrollmentTokenCodec tokens,
                             CertificateSigningRequestValidator csrs) {
        this(repository,tokens,csrs,null);
    }

    private PendingEnrollmentService(PendingEnrollmentRepository repository, EnrollmentTokenCodec tokens,
            CertificateSigningRequestValidator csrs, EnrollmentSelectionService selection) {
        this.selection = selection;
        this.repository = Objects.requireNonNull(repository, "repository");
        this.tokens = Objects.requireNonNull(tokens, "tokens");
        this.csrs = Objects.requireNonNull(csrs, "csrs");
    }

    /**
     * The notice version must come from an approved, disclosed enrollment
     * screen. A matching integer alone is NOT evidence of organizational consent.
     */
    @Transactional
    public PendingEnrollmentRepository.PendingDevice register(
            String token, long acknowledgedNoticeVersion, String csrPem) {
        if (acknowledgedNoticeVersion < 1) {
            throw new IllegalArgumentException("Missing approved notice version");
        }
        byte[] verifier = tokens.verifierFor(token);
        var csr = csrs.validate(csrPem);
        return repository.consumeAndRegister(verifier, acknowledgedNoticeVersion, csr);
    }

    /** Independent development pairing; no HTTP mapping or trust grant. */
    @Transactional(propagation = Propagation.REQUIRES_NEW, isolation = Isolation.READ_COMMITTED)
    public PendingEnrollmentRepository.PendingDevice registerApprovedDevelopment(
            String token, long notice, String csrPem) {
        if (selection==null || notice<1) throw denied();
        byte[] verifier=tokens.verifierFor(token);
        var csr=csrs.validate(csrPem);
        var approval=DevelopmentEnrollmentApproval.currentPair(notice,csr).orElseThrow(PendingEnrollmentService::denied);
        selection.requireFreshDevelopmentIssueTimer();
        selection.applyDevelopmentPairBudget(approval);
        selection.requireApprovedDevelopmentRuntime();
        repository.lockApprovedPair(approval,verifier);
        if (DevelopmentEnrollmentApproval.currentPair(notice,csr).filter(approval::equals).isEmpty())
            throw denied();
        selection.requireApprovedDevelopmentRuntime();
        selection.requireDevelopmentWindow(approval.notBefore(),approval.expires());
        return repository.registerApprovedPair(approval,verifier,csr);
    }

    private static AccessDeniedException denied() {
        return new AccessDeniedException("Development pairing not authorized");
    }
}
