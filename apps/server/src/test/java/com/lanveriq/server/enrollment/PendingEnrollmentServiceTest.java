package com.lanveriq.server.enrollment;

import static org.junit.jupiter.api.Assertions.assertArrayEquals;
import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

import jakarta.persistence.EntityManager;
import jakarta.persistence.Query;
import java.io.StringWriter;
import java.util.List;
import org.springframework.security.access.AccessDeniedException;
import java.security.KeyPairGenerator;
import java.security.spec.ECGenParameterSpec;
import java.util.UUID;
import org.bouncycastle.asn1.x500.X500Name;
import org.bouncycastle.openssl.jcajce.JcaPEMWriter;
import org.bouncycastle.operator.jcajce.JcaContentSignerBuilder;
import org.bouncycastle.pkcs.jcajce.JcaPKCS10CertificationRequestBuilder;
import org.junit.jupiter.api.Test;
import org.mockito.ArgumentCaptor;
import org.mockito.Mockito;

class PendingEnrollmentServiceTest {

    private final PendingEnrollmentRepository repository = Mockito.mock(PendingEnrollmentRepository.class);
    private final PendingEnrollmentService service = new PendingEnrollmentService(repository);
    private final EnrollmentTokenCodec tokens = new EnrollmentTokenCodec();

    @Test
    void passesVerifierAndValidatedCsrToSingleAtomicRepositoryOperation() throws Exception {
        var token = tokens.generate();
        String csr = validCsr();
        var expected = new PendingEnrollmentRepository.PendingDevice(UUID.randomUUID(), UUID.randomUUID());
        when(repository.consumeAndRegister(any(byte[].class), eq(9L),
                any(CertificateSigningRequestValidator.ValidatedCsr.class))).thenReturn(expected);

        var result = service.register(token.plaintext(), 9L, csr);

        assertEquals(expected, result);
        ArgumentCaptor<byte[]> digest = ArgumentCaptor.forClass(byte[].class);
        ArgumentCaptor<CertificateSigningRequestValidator.ValidatedCsr> request =
                ArgumentCaptor.forClass(CertificateSigningRequestValidator.ValidatedCsr.class);
        verify(repository).consumeAndRegister(digest.capture(), eq(9L), request.capture());
        assertArrayEquals(token.verifier(), digest.getValue());
        assertEquals(csr, request.getValue().publicPem());
        assertEquals(64, request.getValue().spkiSha256Digest().length());
    }

    @Test
    void invalidNoticeOrInvalidRequestCannotConsumeToken() {
        String token = tokens.generate().plaintext();
        assertThrows(IllegalArgumentException.class, () -> service.register(token, 0, "bad"));
        assertThrows(IllegalArgumentException.class, () -> service.register("bad", 1, "bad"));
        assertThrows(IllegalArgumentException.class, () -> service.register(token, 1, "bad"));
        verify(repository, never()).consumeAndRegister(any(), any(Long.class), any());
    }

    @Test
    void pendingRepositoryRequiresCurrentIssuerGrantBeforeCreatingDevice() throws Exception {
        var manager = Mockito.mock(EntityManager.class);
        var consume = Mockito.mock(Query.class);
        var grant = Mockito.mock(Query.class);
        var create = Mockito.mock(Query.class);
        var csr = new CertificateSigningRequestValidator().validate(validCsr());
        byte[] digest = tokens.generate().verifier();
        when(manager.createNativeQuery(Mockito.anyString())).thenAnswer(invocation -> {
            String sql = invocation.getArgument(0);
            if (sql.contains("UPDATE enrollment_tokens")) return consume;
            if (sql.contains("FOR SHARE OF u, s")) return grant;
            if (sql.contains("INSERT INTO devices")) return create;
            throw new AssertionError("Unexpected write");
        });
        for (Query query : List.of(consume, grant, create)) {
            when(query.setParameter(Mockito.anyString(), any())).thenReturn(query);
        }
        when(consume.executeUpdate()).thenReturn(1);
        when(grant.getResultList()).thenReturn(List.of());
        var pendingRepository = new JpaPendingEnrollmentRepository(manager);
        assertThrows(AccessDeniedException.class,
                () -> pendingRepository.consumeAndRegister(digest, 1, csr));
        verify(create, never()).getResultList();
        var statements = ArgumentCaptor.forClass(String.class);
        verify(manager, Mockito.times(2)).createNativeQuery(statements.capture());
        String lockedGrant = statements.getAllValues().get(1);
        org.junit.jupiter.api.Assertions.assertTrue(lockedGrant.contains("u.id=t.created_by"));
        org.junit.jupiter.api.Assertions.assertTrue(lockedGrant.contains("s.device_group_id=t.group_id"));
        org.junit.jupiter.api.Assertions.assertTrue(lockedGrant.contains("u.disabled_at IS NULL"));
        org.junit.jupiter.api.Assertions.assertTrue(lockedGrant.contains("r.code='owner_security_admin'"));
    }

    @Test
    void pendingRepositoryRefusesExpiryAfterGrantLockBeforeCsrInsert() throws Exception {
        var manager = Mockito.mock(EntityManager.class);
        var consume = Mockito.mock(Query.class);
        var grant = Mockito.mock(Query.class);
        var create = Mockito.mock(Query.class);
        UUID group = UUID.randomUUID();
        var csr = new CertificateSigningRequestValidator().validate(validCsr());
        byte[] digest = tokens.generate().verifier();
        when(manager.createNativeQuery(Mockito.anyString())).thenAnswer(invocation -> {
            String sql = invocation.getArgument(0);
            if (sql.contains("UPDATE enrollment_tokens")) return consume;
            if (sql.contains("FOR SHARE OF u, s")) return grant;
            if (sql.contains("INSERT INTO devices")) return create;
            throw new AssertionError("Unexpected CSR insert");
        });
        for (Query query : List.of(consume, grant, create)) {
            when(query.setParameter(Mockito.anyString(), any())).thenReturn(query);
        }
        when(consume.executeUpdate()).thenReturn(1);
        when(grant.getResultList()).thenReturn(List.of(group));
        when(create.getResultList()).thenReturn(List.of());
        assertThrows(AccessDeniedException.class,
                () -> new JpaPendingEnrollmentRepository(manager).consumeAndRegister(digest, 1, csr));
        verify(create).setParameter("group_id", group);
        var statements = ArgumentCaptor.forClass(String.class);
        verify(manager, Mockito.times(3)).createNativeQuery(statements.capture());
        org.junit.jupiter.api.Assertions.assertTrue(statements.getAllValues().get(2)
                .contains("t.expires_at>clock_timestamp()"));
    }

    private static String validCsr() throws Exception {
        KeyPairGenerator gen = KeyPairGenerator.getInstance("EC");
        gen.initialize(new ECGenParameterSpec("secp256r1"));
        var pair = gen.generateKeyPair();
        var csr = new JcaPKCS10CertificationRequestBuilder(
                new X500Name("CN=untrusted"), pair.getPublic())
                .build(new JcaContentSignerBuilder("SHA256withECDSA").build(pair.getPrivate()));
        StringWriter out = new StringWriter();
        try (JcaPEMWriter writer = new JcaPEMWriter(out)) {
            writer.writeObject(csr);
        }
        return out.toString();
    }
}
