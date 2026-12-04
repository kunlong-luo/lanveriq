-- PF-01: one immutable receipt per independently approved lifecycle action.
-- No issuer, permission grant, HTTP route, trust promotion or host migration.
ALTER TABLE development_enrollment_approval_claims
    DROP CONSTRAINT development_enrollment_approval_claims_action_check,
    ADD CONSTRAINT development_enrollment_approval_claims_action_check
        CHECK (action IN ('issue','pair','review','register','activate'));

CREATE TABLE development_enrollment_lifecycle_receipts (
    approval_id UUID PRIMARY KEY REFERENCES development_enrollment_approval_claims(approval_id),
    action VARCHAR(16) NOT NULL CHECK (action IN ('review','register','activate')),
    parent_approval_id UUID NOT NULL UNIQUE REFERENCES development_enrollment_approval_claims(approval_id),
    pair_approval_id UUID NOT NULL REFERENCES development_enrollment_pair_receipts(approval_id),
    device_id UUID NOT NULL REFERENCES devices(id),
    csr_sha256 CHAR(64) NOT NULL CHECK (csr_sha256 ~ '^[0-9a-f]{64}$'),
    spki_sha256 CHAR(64) NOT NULL CHECK (spki_sha256 ~ '^[0-9a-f]{64}$'),
    credential_id UUID REFERENCES device_credentials(id) DEFERRABLE INITIALLY DEFERRED,
    fingerprint CHAR(64) CHECK (fingerprint ~ '^[0-9a-f]{64}$'),
    issuer_id CHAR(64) CHECK (issuer_id ~ '^[0-9a-f]{64}$'),
    serial_number VARCHAR(128),
    issued_at TIMESTAMPTZ,
    expires_at TIMESTAMPTZ,
    action_not_before TIMESTAMPTZ NOT NULL,
    action_expires TIMESTAMPTZ NOT NULL,
    consumed_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    UNIQUE (device_id,action),
    CHECK (approval_id<>parent_approval_id),
    CHECK (action_expires>action_not_before AND action_expires-action_not_before<=INTERVAL '120 seconds'),
    CHECK (consumed_at>=action_not_before AND consumed_at<action_expires),
    CHECK ((action='review' AND credential_id IS NULL AND fingerprint IS NULL AND issuer_id IS NULL
        AND serial_number IS NULL AND issued_at IS NULL AND expires_at IS NULL)
        OR (action IN ('register','activate') AND credential_id IS NOT NULL AND fingerprint IS NOT NULL
        AND issuer_id IS NOT NULL AND serial_number IS NOT NULL AND issued_at IS NOT NULL
        AND expires_at IS NOT NULL AND expires_at>issued_at))
);
CREATE TRIGGER pf01_lifecycle_immutable BEFORE UPDATE OR DELETE ON development_enrollment_lifecycle_receipts
FOR EACH ROW EXECUTE FUNCTION pf01_reject_development_issue_history_mutation();
CREATE TRIGGER pf01_lifecycle_no_truncate BEFORE TRUNCATE ON development_enrollment_lifecycle_receipts
FOR EACH STATEMENT EXECUTE FUNCTION pf01_guard_development_issue_history_truncate();

-- Same lock order as V32. Invoker privileges only, no SECURITY DEFINER.
-- Reusable before the final root-file observation and inside the DB write.
CREATE FUNCTION pf01_lock_lifecycle_scope(p_pair UUID,p_device UUID) RETURNS BOOLEAN
LANGUAGE plpgsql AS $$
DECLARE i development_enrollment_issue_receipts%ROWTYPE;
BEGIN
    SELECT issue.* INTO i FROM development_enrollment_pair_receipts p
    JOIN development_enrollment_issue_receipts issue ON issue.approval_id=p.issue_approval_id
    WHERE p.approval_id=p_pair AND p.device_id=p_device;
    IF i.approval_id IS NULL THEN RETURN FALSE; END IF;
    PERFORM id FROM users WHERE id=i.admin_id FOR UPDATE;
    PERFORM id FROM device_groups WHERE id=i.group_id FOR UPDATE;
    PERFORM s.user_id FROM user_role_scopes s JOIN roles r ON r.id=s.role_id
      WHERE s.user_id=i.admin_id AND s.device_group_id=i.group_id
        AND r.code='owner_security_admin' FOR SHARE OF s,r;
    PERFORM user_id FROM user_data_grants WHERE user_id=i.admin_id OR device_group_id=i.group_id
      ORDER BY user_id,device_group_id,classification FOR UPDATE;
    PERFORM id FROM enrollment_tokens WHERE id=i.token_id FOR UPDATE;
    PERFORM id FROM devices WHERE id=p_device FOR UPDATE;
    PERFORM device_id FROM device_enrollment_csrs WHERE device_id=p_device FOR UPDATE;
    PERFORM id FROM device_credentials WHERE device_id=p_device ORDER BY id FOR UPDATE;
    RETURN EXISTS (
       SELECT 1 FROM users u JOIN user_role_scopes s ON s.user_id=u.id
       JOIN roles r ON r.id=s.role_id JOIN device_groups g ON g.id=s.device_group_id
       JOIN devices d ON d.group_id=g.id JOIN development_enrollment_pair_receipts p ON p.device_id=d.id
       JOIN enrollment_tokens t ON t.id=i.token_id AND t.id=p.token_id
       JOIN device_enrollment_csrs c ON c.device_id=d.id
       WHERE u.id=i.admin_id AND g.id=i.group_id AND d.id=p_device AND p.approval_id=p_pair
         AND d.development_pair_approval_id=p.approval_id AND t.development_approval_id=i.approval_id
         AND t.consumed_at=p.consumed_at AND d.enrollment_state='pending_certificate'
         AND d.revoked_at IS NULL AND c.pending_expires_at>clock_timestamp()
         AND c.csr_sha256_digest=p.csr_sha256 AND c.csr_spki_digest=p.spki_sha256
         AND i.baseline_expires>clock_timestamp() AND u.disabled_at IS NULL
         AND u.session_version=i.session_version AND u.normalized_login<>'local-test-admin'
         AND g.name<>'local-test-devices' AND r.code='owner_security_admin'
         AND NOT EXISTS (SELECT 1 FROM user_role_scopes x
           WHERE (x.user_id=u.id OR x.device_group_id=g.id)
           AND (x.user_id<>u.id OR x.device_group_id<>g.id OR x.role_id<>s.role_id))
         AND NOT EXISTS (SELECT 1 FROM user_data_grants x
           WHERE (x.user_id=u.id OR x.device_group_id=g.id) AND x.revoked_at IS NULL)
         AND NOT EXISTS (SELECT 1 FROM devices x WHERE x.group_id=g.id AND x.id<>d.id)
         AND NOT EXISTS (SELECT 1 FROM enrollment_tokens x
           WHERE (x.group_id=g.id OR x.created_by=u.id) AND x.id<>t.id)
    );
END;
$$;

CREATE FUNCTION pf01_guard_lifecycle_receipt() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    i development_enrollment_issue_receipts%ROWTYPE;
    p development_enrollment_pair_receipts%ROWTYPE;
    prior development_enrollment_lifecycle_receipts%ROWTYPE;
    csr device_enrollment_csrs%ROWTYPE;
BEGIN
    IF NOT pf01_lock_lifecycle_scope(NEW.pair_approval_id,NEW.device_id) THEN
        RAISE EXCEPTION USING ERRCODE='23514',MESSAGE='development lifecycle scope invalid';
    END IF;
    SELECT * INTO p FROM development_enrollment_pair_receipts WHERE approval_id=NEW.pair_approval_id;
    SELECT * INTO i FROM development_enrollment_issue_receipts WHERE approval_id=p.issue_approval_id;
    SELECT * INTO csr FROM device_enrollment_csrs WHERE device_id=NEW.device_id;
    NEW.consumed_at:=clock_timestamp();
    IF NEW.action_not_before<i.baseline_not_before OR NEW.action_expires>i.baseline_expires
       OR NEW.consumed_at<p.consumed_at OR NEW.consumed_at>=i.baseline_expires
       OR NEW.consumed_at<NEW.action_not_before OR NEW.consumed_at>=NEW.action_expires
       OR NEW.csr_sha256 IS DISTINCT FROM p.csr_sha256 OR NEW.spki_sha256 IS DISTINCT FROM p.spki_sha256
       OR csr.pending_expires_at<=NEW.consumed_at THEN
        RAISE EXCEPTION USING ERRCODE='23514',MESSAGE='development lifecycle lineage or window invalid';
    END IF;
    IF NEW.action='review' THEN
        IF NEW.parent_approval_id IS DISTINCT FROM p.approval_id
           OR csr.reviewed_at IS NOT NULL OR csr.reviewed_by IS NOT NULL
           OR EXISTS (SELECT 1 FROM device_credentials WHERE device_id=NEW.device_id) THEN
            RAISE EXCEPTION USING ERRCODE='23514',MESSAGE='development review parent invalid';
        END IF;
    ELSE
        SELECT * INTO prior FROM development_enrollment_lifecycle_receipts
        WHERE approval_id=NEW.parent_approval_id AND device_id=NEW.device_id
          AND pair_approval_id=NEW.pair_approval_id;
        IF prior.approval_id IS NULL OR prior.consumed_at>NEW.consumed_at
           OR csr.reviewed_by IS DISTINCT FROM i.admin_id OR csr.reviewed_at IS NULL THEN
            RAISE EXCEPTION USING ERRCODE='23514',MESSAGE='development lifecycle parent invalid';
        END IF;
        IF NEW.action='register' THEN
            IF prior.action<>'review' OR csr.reviewed_at IS DISTINCT FROM prior.consumed_at
               OR NEW.credential_id IS NOT NULL OR NEW.serial_number IS NULL
               OR NEW.serial_number !~ '^[0-9a-f]{1,128}$'
               OR NEW.issued_at IS NULL OR NEW.expires_at IS NULL
               OR NEW.issued_at>NEW.consumed_at OR NEW.expires_at<=NEW.consumed_at
               OR NEW.expires_at-NEW.issued_at>INTERVAL '90 days'
               OR EXISTS (SELECT 1 FROM device_credentials WHERE device_id=NEW.device_id) THEN
                RAISE EXCEPTION USING ERRCODE='23514',MESSAGE='development registration parent or leaf invalid';
            END IF;
            NEW.credential_id:=uuidv7();
        ELSIF NEW.action='activate' THEN
            IF prior.action<>'register' OR NEW.fingerprint IS DISTINCT FROM prior.fingerprint
               OR NEW.issuer_id IS DISTINCT FROM prior.issuer_id
               OR NOT EXISTS (SELECT 1 FROM device_credentials c WHERE c.id=prior.credential_id
                   AND c.device_id=NEW.device_id AND c.status='pending' AND c.revoked_at IS NULL
                   AND c.client_cert_sha256_fingerprint=prior.fingerprint AND c.issuer_id=prior.issuer_id
                   AND c.csr_spki_digest=p.spki_sha256 AND c.issued_at<=NEW.consumed_at
                   AND c.expires_at>NEW.consumed_at) THEN
                RAISE EXCEPTION USING ERRCODE='23514',MESSAGE='development activation credential invalid';
            END IF;
            NEW.credential_id:=prior.credential_id;
            NEW.serial_number:=prior.serial_number;
            NEW.issued_at:=prior.issued_at;
            NEW.expires_at:=prior.expires_at;
        ELSE
            RAISE EXCEPTION USING ERRCODE='23514',MESSAGE='development action invalid';
        END IF;
    END IF;
    INSERT INTO development_enrollment_approval_claims VALUES (NEW.approval_id,NEW.action);
    IF NOT FOUND THEN RAISE EXCEPTION USING ERRCODE='23514',MESSAGE='development claim missing'; END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER pf01_lifecycle_guard BEFORE INSERT ON development_enrollment_lifecycle_receipts
FOR EACH ROW EXECUTE FUNCTION pf01_guard_lifecycle_receipt();

-- Replace V32's unconditional freeze only for the exact next transition.
CREATE OR REPLACE FUNCTION pf01_protect_pair_csr() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF EXISTS (SELECT 1 FROM devices WHERE id IN (OLD.device_id,NEW.device_id) AND development_pair_approval_id IS NOT NULL)
       AND NOT (OLD.reviewed_at IS NULL AND OLD.reviewed_by IS NULL
         AND (to_jsonb(NEW)-'reviewed_at'-'reviewed_by')=(to_jsonb(OLD)-'reviewed_at'-'reviewed_by')
         AND EXISTS (SELECT 1 FROM development_enrollment_lifecycle_receipts l
           JOIN development_enrollment_pair_receipts p ON p.approval_id=l.pair_approval_id
           JOIN development_enrollment_issue_receipts i ON i.approval_id=p.issue_approval_id
           WHERE l.device_id=OLD.device_id AND l.action='review' AND l.consumed_at=NEW.reviewed_at
             AND i.admin_id=NEW.reviewed_by AND l.action_expires>clock_timestamp())) THEN
        RAISE EXCEPTION USING ERRCODE='23514',MESSAGE='development CSR transition requires separate approval';
    END IF;
    RETURN NEW;
END;
$$;
CREATE OR REPLACE FUNCTION pf01_protect_pair_credential() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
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

CREATE FUNCTION pf01_commit_lifecycle_receipt() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE i development_enrollment_issue_receipts%ROWTYPE; changed UUID; audit_id UUID;
BEGIN
    SELECT issue.* INTO i FROM development_enrollment_pair_receipts p
    JOIN development_enrollment_issue_receipts issue ON issue.approval_id=p.issue_approval_id
    WHERE p.approval_id=NEW.pair_approval_id;
    IF NEW.action='review' THEN
        UPDATE device_enrollment_csrs SET reviewed_by=i.admin_id,reviewed_at=NEW.consumed_at
          WHERE device_id=NEW.device_id AND reviewed_by IS NULL AND reviewed_at IS NULL
            AND pending_expires_at>clock_timestamp() RETURNING device_id INTO changed;
    ELSIF NEW.action='register' THEN
        INSERT INTO device_credentials(id,device_id,client_cert_sha256_fingerprint,issuer_id,serial_number,
            csr_spki_digest,status,issued_at,expires_at)
        VALUES(NEW.credential_id,NEW.device_id,NEW.fingerprint,NEW.issuer_id,NEW.serial_number,
            NEW.spki_sha256,'pending',NEW.issued_at,NEW.expires_at) RETURNING id INTO changed;
    ELSE
        UPDATE device_credentials SET status='active'
          WHERE id=NEW.credential_id AND status='pending' AND expires_at>clock_timestamp()
          RETURNING id INTO changed;
        IF changed IS NULL THEN
            RAISE EXCEPTION USING ERRCODE='23514',MESSAGE='development credential activation failed';
        END IF;
        changed:=NULL;
        UPDATE devices SET enrollment_state='active',enrolled_at=NEW.consumed_at
          WHERE id=NEW.device_id AND enrollment_state='pending_certificate'
          RETURNING id INTO changed;
    END IF;
    IF changed IS NULL OR NEW.action_expires<=clock_timestamp() THEN
        RAISE EXCEPTION USING ERRCODE='23514',MESSAGE='development lifecycle business write failed';
    END IF;
    INSERT INTO admin_access_log(principal_id,resource_id,device_group_id,action,outcome,recorded_at)
    VALUES(i.admin_id,NEW.device_id,i.group_id,'development_enrollment_device.'||NEW.action,'allowed',clock_timestamp())
    RETURNING id INTO audit_id;
    IF audit_id IS NULL OR NEW.action_expires<=clock_timestamp() THEN
        RAISE EXCEPTION USING ERRCODE='23514',MESSAGE='development lifecycle audit failed';
    END IF;
    RETURN NULL;
END;
$$;
CREATE TRIGGER pf01_lifecycle_commit AFTER INSERT ON development_enrollment_lifecycle_receipts
FOR EACH ROW EXECUTE FUNCTION pf01_commit_lifecycle_receipt();
CREATE UNIQUE INDEX pf01_lifecycle_audit_once ON admin_access_log(resource_id,action)
WHERE action IN ('development_enrollment_device.review','development_enrollment_device.register','development_enrollment_device.activate');
CREATE OR REPLACE FUNCTION pf01_protect_development_issue_audit() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF OLD.action IN ('development_enrollment_token.issue','development_enrollment_token.pair',
       'development_enrollment_device.review','development_enrollment_device.register','development_enrollment_device.activate') THEN
        RAISE EXCEPTION USING ERRCODE='23514',MESSAGE='development enrollment audit is immutable';
    END IF;
    IF TG_OP='DELETE' THEN RETURN OLD; END IF;
    IF NEW.action IN ('development_enrollment_token.issue','development_enrollment_token.pair',
       'development_enrollment_device.review','development_enrollment_device.register','development_enrollment_device.activate') THEN
        RAISE EXCEPTION USING ERRCODE='23514',MESSAGE='development enrollment audit cannot be rebound';
    END IF;
    RETURN NEW;
END;
$$;
-- SQL records linkage, not proof of root custody/PKIX/mTLS. Runtime grants unchanged.
