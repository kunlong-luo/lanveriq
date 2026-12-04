-- PF-01 terminal, independently approved closure; no deletion, no live grants.
-- An expired/withdrawn baseline must not prevent independently authorized cleanup.
ALTER TABLE development_enrollment_approval_claims
    DROP CONSTRAINT development_enrollment_approval_claims_action_check,
    ADD CONSTRAINT development_enrollment_approval_claims_action_check
        CHECK (action IN ('issue','pair','review','register','activate','close'));

CREATE TABLE development_enrollment_close_receipts (
    approval_id UUID PRIMARY KEY REFERENCES development_enrollment_approval_claims(approval_id),
    issue_approval_id UUID NOT NULL UNIQUE REFERENCES development_enrollment_issue_receipts(approval_id),
    token_id UUID NOT NULL UNIQUE REFERENCES enrollment_tokens(id),
    pair_approval_id UUID UNIQUE REFERENCES development_enrollment_pair_receipts(approval_id),
    device_id UUID UNIQUE REFERENCES devices(id),
    credential_id UUID UNIQUE REFERENCES device_credentials(id),
    fingerprint CHAR(64) CHECK (fingerprint ~ '^[0-9a-f]{64}$'),
    action_not_before TIMESTAMPTZ NOT NULL,
    action_expires TIMESTAMPTZ NOT NULL,
    consumed_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    CHECK (approval_id<>issue_approval_id),
    CHECK ((pair_approval_id IS NULL)=(device_id IS NULL)),
    CHECK ((credential_id IS NULL)=(fingerprint IS NULL)),
    CHECK (credential_id IS NULL OR device_id IS NOT NULL),
    CHECK (action_expires>action_not_before AND action_expires-action_not_before<=INTERVAL '120 seconds'),
    CHECK (consumed_at>=action_not_before AND consumed_at<action_expires)
);
CREATE TRIGGER pf01_close_immutable BEFORE UPDATE OR DELETE ON development_enrollment_close_receipts
FOR EACH ROW EXECUTE FUNCTION pf01_reject_development_issue_history_mutation();
CREATE TRIGGER pf01_close_no_truncate BEFORE TRUNCATE ON development_enrollment_close_receipts
FOR EACH STATEMENT EXECUTE FUNCTION pf01_guard_development_issue_history_truncate();

-- Same parent/token/device order as previous actions. No live administrator
-- grant is required to reduce authority; the independent root closure record
-- must bind the original immutable issuance, not a new login/session.
CREATE FUNCTION pf01_lock_close_scope(p_issue UUID,p_token UUID) RETURNS BOOLEAN
LANGUAGE plpgsql AS $$
DECLARE i development_enrollment_issue_receipts%ROWTYPE; p development_enrollment_pair_receipts%ROWTYPE;
BEGIN
    SELECT * INTO i FROM development_enrollment_issue_receipts
      WHERE approval_id=p_issue AND token_id=p_token;
    IF i.approval_id IS NULL THEN RETURN FALSE; END IF;
    PERFORM id FROM users WHERE id=i.admin_id FOR UPDATE;
    PERFORM id FROM device_groups WHERE id=i.group_id FOR UPDATE;
    PERFORM id FROM enrollment_tokens WHERE id=i.token_id FOR UPDATE;
    SELECT * INTO p FROM development_enrollment_pair_receipts WHERE issue_approval_id=p_issue;
    IF p.approval_id IS NOT NULL THEN
        PERFORM id FROM devices WHERE id=p.device_id FOR UPDATE;
        PERFORM device_id FROM device_enrollment_csrs WHERE device_id=p.device_id FOR UPDATE;
        PERFORM id FROM device_credentials WHERE device_id=p.device_id ORDER BY id FOR UPDATE;
    END IF;
    RETURN NOT EXISTS (SELECT 1 FROM development_enrollment_close_receipts WHERE issue_approval_id=p_issue);
END;
$$;
CREATE FUNCTION pf01_guard_close_receipt() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    i development_enrollment_issue_receipts%ROWTYPE;
    p development_enrollment_pair_receipts%ROWTYPE;
    c development_enrollment_lifecycle_receipts%ROWTYPE;
BEGIN
    IF NOT pf01_lock_close_scope(NEW.issue_approval_id,NEW.token_id) THEN
        RAISE EXCEPTION USING ERRCODE='23514',MESSAGE='development closure scope invalid or closed';
    END IF;
    SELECT * INTO i FROM development_enrollment_issue_receipts WHERE approval_id=NEW.issue_approval_id;
    SELECT * INTO p FROM development_enrollment_pair_receipts WHERE issue_approval_id=i.approval_id;
    SELECT * INTO c FROM development_enrollment_lifecycle_receipts WHERE device_id=p.device_id AND action='register';
    NEW.consumed_at:=clock_timestamp();
    IF NEW.action_not_before<i.baseline_not_before OR NEW.consumed_at<i.consumed_at
       OR NEW.consumed_at<NEW.action_not_before OR NEW.consumed_at>=NEW.action_expires
       OR NEW.pair_approval_id IS DISTINCT FROM p.approval_id OR NEW.device_id IS DISTINCT FROM p.device_id
       OR NEW.credential_id IS DISTINCT FROM c.credential_id OR NEW.fingerprint IS DISTINCT FROM c.fingerprint
       OR NOT EXISTS (SELECT 1 FROM enrollment_tokens t WHERE t.id=i.token_id
            AND t.development_approval_id=i.approval_id AND t.group_id=i.group_id AND t.created_by=i.admin_id
            AND t.consumed_at IS NOT DISTINCT FROM p.consumed_at)
       OR (p.device_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM devices d WHERE d.id=p.device_id
            AND d.development_pair_approval_id=p.approval_id AND d.group_id=i.group_id
            AND d.enrollment_state IN ('pending_certificate','active') AND d.revoked_at IS NULL))
       OR EXISTS (SELECT 1 FROM device_credentials x WHERE x.device_id=p.device_id
            AND x.id IS DISTINCT FROM c.credential_id)
       OR (c.credential_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM device_credentials x
            WHERE x.id=c.credential_id AND x.device_id=p.device_id AND x.status IN ('pending','active')
              AND x.revoked_at IS NULL AND x.client_cert_sha256_fingerprint=c.fingerprint AND x.issuer_id=c.issuer_id)) THEN
        RAISE EXCEPTION USING ERRCODE='23514',MESSAGE='development closure exact lineage invalid';
    END IF;
    INSERT INTO development_enrollment_approval_claims VALUES(NEW.approval_id,'close');
    IF NOT FOUND THEN RAISE EXCEPTION USING ERRCODE='23514',MESSAGE='development closure claim missing'; END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER pf01_close_guard BEFORE INSERT ON development_enrollment_close_receipts
FOR EACH ROW EXECUTE FUNCTION pf01_guard_close_receipt();

-- These checks run AFTER the existing BEFORE guards acquired scope locks;
-- a pre-existing close must win even for a direct INSERT bypassing JPA.
CREATE FUNCTION pf01_deny_closed_pair() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF EXISTS (SELECT 1 FROM development_enrollment_close_receipts WHERE issue_approval_id=NEW.issue_approval_id) THEN
        RAISE EXCEPTION USING ERRCODE='23514',MESSAGE='development enrollment scope is closed';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER pf01_pair_receipt_z_closed BEFORE INSERT ON development_enrollment_pair_receipts
FOR EACH ROW EXECUTE FUNCTION pf01_deny_closed_pair();
CREATE FUNCTION pf01_deny_closed_lifecycle() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF EXISTS (SELECT 1 FROM development_enrollment_close_receipts WHERE pair_approval_id=NEW.pair_approval_id) THEN
        RAISE EXCEPTION USING ERRCODE='23514',MESSAGE='development enrollment scope is closed';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER pf01_lifecycle_z_closed BEFORE INSERT ON development_enrollment_lifecycle_receipts
FOR EACH ROW EXECUTE FUNCTION pf01_deny_closed_lifecycle();

CREATE OR REPLACE FUNCTION pf01_protect_pair_credential() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP='UPDATE' THEN
        IF OLD.status IN ('pending','active') AND OLD.revoked_at IS NULL
           AND NEW.status='revoked'
           AND (to_jsonb(NEW)-'status'-'revoked_at')=(to_jsonb(OLD)-'status'-'revoked_at')
           AND EXISTS (SELECT 1 FROM development_enrollment_close_receipts c
             WHERE c.credential_id=OLD.id AND c.device_id=OLD.device_id
               AND c.fingerprint=OLD.client_cert_sha256_fingerprint
               AND c.consumed_at=NEW.revoked_at AND c.action_expires>clock_timestamp()) THEN
            RETURN NEW;
        END IF;
    END IF;
    IF EXISTS (SELECT 1 FROM devices WHERE id=NEW.device_id AND development_pair_approval_id IS NOT NULL) THEN
        IF TG_OP='INSERT' THEN
            IF NOT EXISTS (SELECT 1 FROM development_enrollment_lifecycle_receipts l
              WHERE l.action='register' AND l.credential_id=NEW.id AND l.device_id=NEW.device_id
                AND l.fingerprint=NEW.client_cert_sha256_fingerprint AND l.issuer_id=NEW.issuer_id
                AND l.serial_number=NEW.serial_number AND l.spki_sha256=NEW.csr_spki_digest
                AND l.issued_at=NEW.issued_at AND l.expires_at=NEW.expires_at
                AND NEW.status='pending' AND NEW.revoked_at IS NULL AND l.action_expires>clock_timestamp()) THEN
                RAISE EXCEPTION USING ERRCODE='23514',MESSAGE='development credential requires registration approval';
            END IF;
        ELSIF NOT (OLD.status='pending' AND NEW.status='active' AND NEW.revoked_at IS NULL
            AND (to_jsonb(NEW)-'status')=(to_jsonb(OLD)-'status')
            AND EXISTS (SELECT 1 FROM development_enrollment_lifecycle_receipts l
              WHERE l.action='activate' AND l.credential_id=OLD.id AND l.device_id=OLD.device_id
                AND l.fingerprint=OLD.client_cert_sha256_fingerprint
                AND l.action_expires>clock_timestamp() AND OLD.expires_at>clock_timestamp())) THEN
            RAISE EXCEPTION USING ERRCODE='23514',MESSAGE='development credential transition requires separate approval';
        END IF;
    END IF;
    RETURN NEW;
END;
$$;

CREATE OR REPLACE FUNCTION pf01_protect_pair_device() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF OLD.development_pair_approval_id IS NOT NULL
       AND OLD.enrollment_state IN ('pending_certificate','active') AND OLD.revoked_at IS NULL
       AND NEW.enrollment_state='revoked'
       AND (to_jsonb(NEW)-'enrollment_state'-'revoked_at')=(to_jsonb(OLD)-'enrollment_state'-'revoked_at')
       AND EXISTS (SELECT 1 FROM development_enrollment_close_receipts c
          WHERE c.device_id=OLD.id AND c.pair_approval_id=OLD.development_pair_approval_id
            AND c.consumed_at=NEW.revoked_at AND c.action_expires>clock_timestamp()) THEN
        RETURN NEW;
    END IF;
    IF NEW.development_pair_approval_id IS DISTINCT FROM OLD.development_pair_approval_id
       OR (OLD.development_pair_approval_id IS NOT NULL AND NOT (
          OLD.enrollment_state='pending_certificate' AND NEW.enrollment_state='active'
          AND OLD.enrolled_at IS NULL
          AND (to_jsonb(NEW)-'enrolled_at'-'enrollment_state')=(to_jsonb(OLD)-'enrolled_at'-'enrollment_state')
          AND EXISTS (SELECT 1 FROM development_enrollment_lifecycle_receipts l
              JOIN device_credentials c ON c.id=l.credential_id
              WHERE l.action='activate' AND l.device_id=OLD.id AND l.consumed_at=NEW.enrolled_at
                AND c.device_id=OLD.id AND c.status='active' AND c.expires_at>clock_timestamp()
                AND l.action_expires>clock_timestamp())
       )) THEN
        RAISE EXCEPTION USING ERRCODE='23514',MESSAGE='development device transition requires separate approval';
    END IF;
    RETURN NEW;
END;
$$;

CREATE FUNCTION pf01_commit_close_receipt() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE i development_enrollment_issue_receipts%ROWTYPE; changed UUID; audit_id UUID;
BEGIN
    SELECT * INTO i FROM development_enrollment_issue_receipts WHERE approval_id=NEW.issue_approval_id;
    IF NEW.credential_id IS NOT NULL THEN
        UPDATE device_credentials SET status='revoked',revoked_at=NEW.consumed_at
        WHERE id=NEW.credential_id AND device_id=NEW.device_id AND status IN ('pending','active') AND revoked_at IS NULL
        RETURNING id INTO changed;
        IF changed IS NULL THEN RAISE EXCEPTION USING ERRCODE='23514',MESSAGE='development credential closure failed'; END IF;
    END IF;
    IF NEW.device_id IS NOT NULL THEN
        changed:=NULL;
        UPDATE devices SET enrollment_state='revoked',revoked_at=NEW.consumed_at
        WHERE id=NEW.device_id AND enrollment_state IN ('pending_certificate','active') AND revoked_at IS NULL
        RETURNING id INTO changed;
        IF changed IS NULL THEN RAISE EXCEPTION USING ERRCODE='23514',MESSAGE='development device closure failed'; END IF;
    END IF;
    -- Principal refers to original scoped owner, not a new authenticated login.
    INSERT INTO admin_access_log(principal_id,resource_id,device_group_id,action,outcome,recorded_at)
    VALUES(i.admin_id,NEW.token_id,i.group_id,'development_enrollment_scope.close','allowed',clock_timestamp())
    RETURNING id INTO audit_id;
    IF audit_id IS NULL OR NEW.action_expires<=clock_timestamp() THEN
        RAISE EXCEPTION USING ERRCODE='23514',MESSAGE='development closure audit failed';
    END IF;
    RETURN NULL;
END;
$$;
CREATE TRIGGER pf01_close_commit AFTER INSERT ON development_enrollment_close_receipts
FOR EACH ROW EXECUTE FUNCTION pf01_commit_close_receipt();
CREATE UNIQUE INDEX pf01_close_audit_once ON admin_access_log(resource_id)
WHERE action='development_enrollment_scope.close';
CREATE OR REPLACE FUNCTION pf01_protect_development_issue_audit() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF OLD.action IN ('development_enrollment_token.issue','development_enrollment_token.pair',
       'development_enrollment_device.review','development_enrollment_device.register','development_enrollment_device.activate','development_enrollment_scope.close') THEN
        RAISE EXCEPTION USING ERRCODE='23514',MESSAGE='development enrollment audit is immutable';
    END IF;
    IF TG_OP='DELETE' THEN RETURN OLD; END IF;
    IF NEW.action IN ('development_enrollment_token.issue','development_enrollment_token.pair',
       'development_enrollment_device.review','development_enrollment_device.register','development_enrollment_device.activate','development_enrollment_scope.close') THEN
        RAISE EXCEPTION USING ERRCODE='23514',MESSAGE='development enrollment audit cannot be rebound';
    END IF;
    RETURN NEW;
END;
$$;
-- Never remove old scope, CSR, token verifier or receipt to 'reset' the session.
-- Root/DB owner authority and actual file/ingress shutdown remain separate.
