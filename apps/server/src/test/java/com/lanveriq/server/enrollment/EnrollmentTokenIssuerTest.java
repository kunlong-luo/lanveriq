package com.lanveriq.server.enrollment;

import static org.junit.jupiter.api.Assertions.assertArrayEquals;
import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

import java.time.Duration;
import java.util.UUID;
import org.junit.jupiter.api.Test;
import org.mockito.ArgumentCaptor;
import org.mockito.Mockito;
import org.springframework.security.access.AccessDeniedException;

class EnrollmentTokenIssuerTest {

    private final EnrollmentTokenRepository repository = Mockito.mock(EnrollmentTokenRepository.class);
    private final EnrollmentTokenIssuer issuer =
            new EnrollmentTokenIssuer(repository, new EnrollmentTokenCodec());
    private final UUID actor = UUID.randomUUID();
    private final UUID group = UUID.randomUUID();

    @Test
    void passesOnlyVerifierAndScopedActorToPersistence() {
        UUID tokenId = UUID.randomUUID();
        when(repository.insertForScopedAdmin(eq(actor), eq(group), eq(3L), eq(900), any(byte[].class)))
                .thenReturn(tokenId);

        var issued = issuer.issue(actor, group, 3, Duration.ofMinutes(15));

        assertEquals(tokenId, issued.id());
        assertEquals(Duration.ofMinutes(15), issued.lifetime());
        assertFalse(issued.toString().contains(issued.plaintext()));
        var verifier = ArgumentCaptor.forClass(byte[].class);
        verify(repository).insertForScopedAdmin(eq(actor), eq(group), eq(3L), eq(900), verifier.capture());
        assertArrayEquals(new EnrollmentTokenCodec().verifierFor(issued.plaintext()), verifier.getValue());
    }

    @Test
    void rejectsUnapprovedLifetimeAndMissingPolicyWithoutPersisting() {
        assertThrows(IllegalArgumentException.class,
                () -> issuer.issue(actor, group, 0, Duration.ofMinutes(5)));
        assertThrows(IllegalArgumentException.class,
                () -> issuer.issue(actor, group, 1, Duration.ofSeconds(59)));
        assertThrows(IllegalArgumentException.class,
                () -> issuer.issue(actor, group, 1, Duration.ofSeconds(901)));
        assertThrows(IllegalArgumentException.class,
                () -> issuer.issue(actor, group, 1, Duration.ofSeconds(61).plusMillis(1)));
        assertThrows(NullPointerException.class,
                () -> issuer.issue(null, group, 1, Duration.ofMinutes(5)));
        verify(repository, never()).insertForScopedAdmin(any(), any(), any(Long.class), any(Integer.class), any());
    }

    @Test
    void deniesUnauthorizedGroupWithoutLeakingIssuedSecret() {
        when(repository.insertForScopedAdmin(eq(actor), eq(group), eq(1L), eq(300), any(byte[].class)))
                .thenThrow(new AccessDeniedException("Enrollment token creation not authorized"));
        assertThrows(AccessDeniedException.class,
                () -> issuer.issue(actor, group, 1, Duration.ofMinutes(5)));
    }

    @Test
    void developmentPreparationReturnsOnlyVerifierAndIssuesExactSecretOnce() {
        var selection=Mockito.mock(EnrollmentSelectionService.class);
        var service=new EnrollmentTokenIssuer(repository,new EnrollmentTokenCodec(),selection);
        long now=java.time.Instant.now().getEpochSecond();
        var baseline=new DevelopmentEnrollmentApproval.Baseline(1001,actor,group,4,now-5,now+600);
        var ttl=Duration.ofMinutes(5);
        when(selection.requireDevelopmentIssuePreparation(group)).thenReturn(baseline);
        var descriptor=service.prepareDevelopmentIssue(group,3,ttl);
        assertEquals(actor,descriptor.adminId());
        assertEquals(group,descriptor.groupId());
        assertEquals(4,descriptor.sessionVersion());
        assertEquals(64,descriptor.verifierSha256().length());
        assertFalse(descriptor.toString().contains(descriptor.verifierSha256()));
        verify(repository,never()).insertApprovedDevelopment(any(),any());
        assertThrows(AccessDeniedException.class,()->service.prepareDevelopmentIssue(group,3,ttl));
        var approval=new DevelopmentEnrollmentApproval.IssueTokenApproval(baseline,UUID.randomUUID(),3,300,
                descriptor.preparedAt(),descriptor.expiresAt());
        when(selection.requireLockedIssueTokenScope(group,3,ttl)).thenReturn(approval);
        UUID token=UUID.randomUUID();
        when(repository.insertApprovedDevelopment(eq(approval),any())).thenReturn(token);
        var result=service.issueApprovedDevelopment(group,3,ttl);
        assertEquals(token,result.id());
        assertEquals(descriptor.verifierSha256(),java.util.HexFormat.of().formatHex(
                new EnrollmentTokenCodec().verifierFor(result.plaintext())));
        var captured=ArgumentCaptor.forClass(byte[].class);
        verify(repository).insertApprovedDevelopment(eq(approval),captured.capture());
        assertEquals(descriptor.verifierSha256(),java.util.HexFormat.of().formatHex(captured.getValue()));
        assertThrows(AccessDeniedException.class,()->service.issueApprovedDevelopment(group,3,ttl));
    }

    @Test
    void developmentIssueRejectsMissingPreparationMismatchedScopeAndExpiredWindow() {
        var selection=Mockito.mock(EnrollmentSelectionService.class);
        var service=new EnrollmentTokenIssuer(repository,new EnrollmentTokenCodec(),selection);
        var ttl=Duration.ofMinutes(5);
        long now=java.time.Instant.now().getEpochSecond();
        var baseline=new DevelopmentEnrollmentApproval.Baseline(1001,actor,group,4,now-5,now+600);
        when(selection.requireDevelopmentIssuePreparation(group)).thenReturn(baseline);
        var initial=new DevelopmentEnrollmentApproval.IssueTokenApproval(baseline,UUID.randomUUID(),3,300,now,now+60);
        when(selection.requireLockedIssueTokenScope(group,3,ttl)).thenReturn(initial);
        assertThrows(AccessDeniedException.class,()->service.issueApprovedDevelopment(group,3,ttl));
        var descriptor=service.prepareDevelopmentIssue(group,3,ttl);
        var wrong=new DevelopmentEnrollmentApproval.Baseline(1001,actor,group,5,now-5,now+600);
        when(selection.requireLockedIssueTokenScope(group,3,ttl)).thenReturn(
                new DevelopmentEnrollmentApproval.IssueTokenApproval(wrong,UUID.randomUUID(),3,300,
                        descriptor.preparedAt(),descriptor.expiresAt()));
        assertThrows(AccessDeniedException.class,()->service.issueApprovedDevelopment(group,3,ttl));
        var next=service.prepareDevelopmentIssue(group,3,ttl);
        when(selection.requireLockedIssueTokenScope(group,3,ttl)).thenReturn(
                new DevelopmentEnrollmentApproval.IssueTokenApproval(baseline,UUID.randomUUID(),3,300,
                        next.preparedAt(),next.expiresAt()+1));
        assertThrows(AccessDeniedException.class,()->service.issueApprovedDevelopment(group,3,ttl));
        verify(repository,never()).insertApprovedDevelopment(any(),any());
    }

    @Test
    void developmentIssueFailureDiscardsPreparedSecretWithoutRetry() {
        var selection=Mockito.mock(EnrollmentSelectionService.class);
        var service=new EnrollmentTokenIssuer(repository,new EnrollmentTokenCodec(),selection);
        var ttl=Duration.ofMinutes(5);
        long now=java.time.Instant.now().getEpochSecond();
        var baseline=new DevelopmentEnrollmentApproval.Baseline(1001,actor,group,4,now-5,now+600);
        when(selection.requireDevelopmentIssuePreparation(group)).thenReturn(baseline);
        var descriptor=service.prepareDevelopmentIssue(group,3,ttl);
        var approval=new DevelopmentEnrollmentApproval.IssueTokenApproval(baseline,UUID.randomUUID(),3,300,
                descriptor.preparedAt(),descriptor.expiresAt());
        when(selection.requireLockedIssueTokenScope(group,3,ttl)).thenReturn(approval);
        when(repository.insertApprovedDevelopment(eq(approval),any())).thenThrow(
                new AccessDeniedException("Synthetic rollback"));
        assertThrows(AccessDeniedException.class,()->service.issueApprovedDevelopment(group,3,ttl));
        assertThrows(AccessDeniedException.class,()->service.issueApprovedDevelopment(group,3,ttl));
        verify(repository).insertApprovedDevelopment(eq(approval),any());
    }

}
