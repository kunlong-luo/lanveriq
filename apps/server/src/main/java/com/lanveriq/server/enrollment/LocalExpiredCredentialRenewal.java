package com.lanveriq.server.enrollment;

import com.lanveriq.server.security.AdminPrincipal;
import jakarta.persistence.EntityManager;
import java.time.Duration;
import java.util.Objects;
import java.util.UUID;
import org.springframework.security.access.AccessDeniedException;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.support.TransactionTemplate;

/**
 * Unwired local-development renewal transaction candidate. No component,
 * bean, HTTP endpoint, signer, CA private key, CLI or production approval.
 * The caller still needs a separately approved clean local Agent state,
 * stopped writers, independent issuer custody and explicit owner approval.
 * Never use this to recover or rotate a previously bound heartbeat history.
 */
final class LocalExpiredCredentialRenewal {
    private final EntityManager manager;
    private final TransactionTemplate transaction;
    private final ClientCertificateProfileValidator validator;

    LocalExpiredCredentialRenewal(EntityManager manager, PlatformTransactionManager tx,
                                  ClientCertificateProfileValidator validator) {
        this.manager = Objects.requireNonNull(manager);
        this.transaction = new TransactionTemplate(Objects.requireNonNull(tx));
        this.validator = Objects.requireNonNull(validator);
    }

    Receipt renew(boolean approved, UUID device, UUID expectedOldEpoch,
                  String expectedOldFingerprint, String expectedNewFingerprint, String signedPublicLeaf) {
        if (!approved || device == null || device.version() != 7
                || expectedOldEpoch == null || expectedOldEpoch.equals(new UUID(0, 0))
                || expectedOldFingerprint == null || !expectedOldFingerprint.matches("[0-9a-f]{64}")
                || expectedNewFingerprint == null || !expectedNewFingerprint.matches("[0-9a-f]{64}")
                || expectedNewFingerprint.equals(expectedOldFingerprint)) {
            throw denied();
        }
        var auth = SecurityContextHolder.getContext().getAuthentication();
        if (auth == null || !auth.isAuthenticated()
                || !(auth.getPrincipal() instanceof AdminPrincipal principal) || !principal.isEnabled()) {
            throw denied();
        }
        UUID admin = principal.userId();
        return Objects.requireNonNull(transaction.execute(ignored -> replace(
                admin, device, expectedOldEpoch, expectedOldFingerprint, expectedNewFingerprint, signedPublicLeaf)));
    }

    private Receipt replace(UUID admin, UUID device, UUID epoch, String fingerprint, String expectedNewFingerprint, String pem) {
        // Serialize with the existing heartbeat, inventory and device
        // revocation paths. Do not resurrect revoked/retired devices.
        var locked = manager.createNativeQuery("""
                SELECT d.id FROM devices d JOIN device_groups g ON g.id=d.group_id
                WHERE d.id=:device AND d.enrollment_state='active'
                  AND d.revoked_at IS NULL AND g.name='local-test-devices'
                FOR UPDATE OF d FOR SHARE OF g
                """).setParameter("device", device).getResultList();
        if (locked.size() != 1) {
            throw denied();
        }
        var grants = manager.createNativeQuery("""
                SELECT s.user_id FROM users u
                JOIN user_role_scopes s ON s.user_id=u.id
                JOIN roles r ON r.id=s.role_id
                JOIN devices d ON d.group_id=s.device_group_id
                WHERE d.id=:device AND u.id=:admin AND u.disabled_at IS NULL
                  AND r.code='owner_security_admin'
                FOR SHARE OF u,s
                """).setParameter("device", device).setParameter("admin", admin).getResultList();
        if (grants.size() != 1) {
            throw denied();
        }

        var old = manager.createNativeQuery("""
                SELECT id, credential_epoch_id, trim(client_cert_sha256_fingerprint),
                       trim(csr_spki_digest), issuer_id,
                       (issued_at<=clock_timestamp() AND expires_at<=clock_timestamp())
                FROM device_credentials
                WHERE device_id=:device AND status='active' AND revoked_at IS NULL
                FOR UPDATE
                """).setParameter("device", device).getResultList();
        if (old.size() != 1) {
            throw denied();
        }
        Object[] row = (Object[]) old.getFirst();
        UUID oldId = (UUID) row[0];
        if (!epoch.equals(row[1]) || !fingerprint.equals(row[2]) || !Boolean.TRUE.equals(row[5])) {
            throw denied();
        }
        // No replacement if a second pending credential or any accepted
        // heartbeat exists. This is first-use local development only,
        // not credential rotation for an already used heartbeat epoch.
        Object clean = manager.createNativeQuery("""
                SELECT NOT EXISTS (SELECT 1 FROM device_credentials
                   WHERE device_id=:device AND status='pending')
                AND NOT EXISTS (SELECT 1 FROM device_heartbeat_request_ids
                   WHERE device_id=:device)
                AND NOT EXISTS (SELECT 1 FROM device_heartbeat_latest WHERE device_id=:device)
                """).setParameter("device", device).getSingleResult();
        if (!Boolean.TRUE.equals(clean)) {
            throw denied();
        }
        var leaf = validator.validate(pem, device, (String) row[3]);
        if (!leaf.issuerId().equals(row[4]) || !leaf.fingerprint().equals(expectedNewFingerprint)
                || leaf.fingerprint().equals(fingerprint)
                || Duration.between(leaf.issuedAt(), leaf.expiresAt()).compareTo(Duration.ofHours(48)) > 0) {
            throw denied();
        }
        int revoked = manager.createNativeQuery("""
                UPDATE device_credentials SET status='revoked', revoked_at=clock_timestamp()
                WHERE id=:old AND device_id=:device AND credential_epoch_id=:epoch
                  AND status='active' AND revoked_at IS NULL AND expires_at<=clock_timestamp()
                """).setParameter("old", oldId).setParameter("device", device)
                .setParameter("epoch", epoch).executeUpdate();
        if (revoked != 1) {
            throw denied();
        }
        var inserted = manager.createNativeQuery("""
                INSERT INTO device_credentials(device_id,client_cert_sha256_fingerprint,
                    issuer_id,serial_number,csr_spki_digest,status,issued_at,expires_at)
                SELECT :device,:fingerprint,:issuer,:serial,:spki,'active',
                    CAST(:issued AS timestamptz),CAST(:expires AS timestamptz)
                WHERE CAST(:issued AS timestamptz)<=clock_timestamp()
                  AND CAST(:expires AS timestamptz)>clock_timestamp()
                RETURNING id,credential_epoch_id
                """).setParameter("device", device).setParameter("fingerprint", leaf.fingerprint())
                .setParameter("issuer", leaf.issuerId()).setParameter("serial", leaf.serial())
                .setParameter("spki", leaf.csrSpkiSha256())
                .setParameter("issued", leaf.issuedAt().toString())
                .setParameter("expires", leaf.expiresAt().toString()).getResultList();
        if (inserted.size() != 1) {
            throw denied();
        }
        Object[] next = (Object[]) inserted.getFirst();
        UUID newId = (UUID) next[0];
        UUID newEpoch = (UUID) next[1];
        if (newEpoch == null || newEpoch.equals(epoch) || newEpoch.equals(new UUID(0, 0))) {
            throw denied();
        }
        // Pair of credential IDs bound into a single existing audit row;
        // the original certificate identity/epoch rows remain immutable.
        String action = "local_certificate.renew:" + oldId + ":" + newId;
        int audited = manager.createNativeQuery("""
                INSERT INTO admin_access_log(principal_id,resource_id,device_group_id,action,outcome)
                SELECT :admin,id,group_id,:action,'allowed' FROM devices WHERE id=:device
                """).setParameter("admin", admin).setParameter("device", device)
                .setParameter("action", action).executeUpdate();
        if (audited != 1) {
            throw denied();
        }
        return new Receipt(oldId, newId, epoch, newEpoch);
    }

    record Receipt(UUID oldCredential, UUID newCredential, UUID oldEpoch, UUID newEpoch) {}

    private static AccessDeniedException denied() {
        return new AccessDeniedException("Local expired credential renewal denied");
    }
}
