-- PF-01 additive pairing lineage. No trust grant, runtime grant or host migration.
CREATE TABLE development_enrollment_approval_claims (
    approval_id UUID PRIMARY KEY CHECK (uuid_extract_version(approval_id) IS NOT DISTINCT FROM 7),
    action VARCHAR(16) NOT NULL CHECK (action IN ('issue','pair'))
);
INSERT INTO development_enrollment_approval_claims
SELECT approval_id,'issue' FROM development_enrollment_issue_receipts;
CREATE TRIGGER pf01_claim_immutable BEFORE UPDATE OR DELETE ON development_enrollment_approval_claims
FOR EACH ROW EXECUTE FUNCTION pf01_reject_development_issue_history_mutation();
CREATE TRIGGER pf01_claim_no_truncate BEFORE TRUNCATE ON development_enrollment_approval_claims
FOR EACH STATEMENT EXECUTE FUNCTION pf01_guard_development_issue_history_truncate();
CREATE FUNCTION pf01_claim_issue_approval() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    INSERT INTO development_enrollment_approval_claims VALUES (NEW.approval_id,'issue');
    IF NOT FOUND THEN
        RAISE EXCEPTION USING ERRCODE='23514', MESSAGE='development approval claim missing';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER pf01_claim_issue_approval BEFORE INSERT ON development_enrollment_issue_receipts
FOR EACH ROW EXECUTE FUNCTION pf01_claim_issue_approval();
ALTER TABLE development_enrollment_issue_receipts ADD CONSTRAINT pf01_issue_claim_fk
FOREIGN KEY (approval_id) REFERENCES development_enrollment_approval_claims(approval_id);

ALTER TABLE devices ADD COLUMN development_pair_approval_id UUID UNIQUE,
    ADD CONSTRAINT pf01_pair_device_key UNIQUE(id,development_pair_approval_id);
CREATE TABLE development_enrollment_pair_receipts (
    approval_id UUID PRIMARY KEY REFERENCES development_enrollment_approval_claims(approval_id),
    issue_approval_id UUID NOT NULL UNIQUE REFERENCES development_enrollment_issue_receipts(approval_id),
    token_id UUID NOT NULL UNIQUE REFERENCES enrollment_tokens(id),
    device_id UUID NOT NULL UNIQUE REFERENCES device_enrollment_csrs(device_id),
    csr_sha256 CHAR(64) NOT NULL CHECK (csr_sha256 ~ '^[0-9a-f]{64}$'),
    spki_sha256 CHAR(64) NOT NULL CHECK (spki_sha256 ~ '^[0-9a-f]{64}$'),
    action_not_before TIMESTAMPTZ NOT NULL,
    action_expires TIMESTAMPTZ NOT NULL,
    consumed_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    FOREIGN KEY (device_id,approval_id) REFERENCES devices(id,development_pair_approval_id),
    CHECK (approval_id<>issue_approval_id),
    CHECK (action_expires>action_not_before AND action_expires-action_not_before<=INTERVAL '120 seconds'),
    CHECK (consumed_at>=action_not_before AND consumed_at<action_expires)
);
ALTER TABLE devices ADD CONSTRAINT pf01_pair_receipt_required FOREIGN KEY (development_pair_approval_id)
REFERENCES development_enrollment_pair_receipts(approval_id) DEFERRABLE INITIALLY DEFERRED;

CREATE FUNCTION pf01_guard_pair_receipt() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    issue development_enrollment_issue_receipts%ROWTYPE;
    token enrollment_tokens%ROWTYPE;
    target devices%ROWTYPE;
    csr device_enrollment_csrs%ROWTYPE;
BEGIN
    SELECT * INTO issue FROM development_enrollment_issue_receipts WHERE approval_id=NEW.issue_approval_id;
    IF issue.approval_id IS NULL THEN
        RAISE EXCEPTION USING ERRCODE='23514', MESSAGE='development pairing issue missing';
    END IF;
    PERFORM id FROM users WHERE id=issue.admin_id FOR UPDATE;
    PERFORM id FROM device_groups WHERE id=issue.group_id FOR UPDATE;
    PERFORM s.user_id FROM user_role_scopes s JOIN roles r ON r.id=s.role_id
      WHERE s.user_id=issue.admin_id AND s.device_group_id=issue.group_id
        AND r.code='owner_security_admin' FOR SHARE OF s,r;
    PERFORM user_id FROM user_data_grants WHERE user_id=issue.admin_id OR device_group_id=issue.group_id
      ORDER BY user_id,device_group_id,classification FOR UPDATE;
    SELECT * INTO token FROM enrollment_tokens WHERE id=NEW.token_id FOR UPDATE;
    SELECT * INTO target FROM devices WHERE id=NEW.device_id FOR UPDATE;
    SELECT * INTO csr FROM device_enrollment_csrs WHERE device_id=NEW.device_id FOR UPDATE;
    NEW.consumed_at := clock_timestamp();
    IF token.id IS NULL OR target.id IS NULL OR csr.device_id IS NULL
       OR issue.token_id IS DISTINCT FROM token.id
       OR token.development_approval_id IS DISTINCT FROM issue.approval_id
       OR token.consumed_at IS NOT NULL OR token.expires_at<=NEW.consumed_at
       OR NEW.action_not_before<issue.baseline_not_before OR NEW.action_expires>issue.baseline_expires
       OR NEW.consumed_at<issue.consumed_at OR NEW.consumed_at>=issue.baseline_expires
       OR target.group_id IS DISTINCT FROM issue.group_id
       OR target.development_pair_approval_id IS DISTINCT FROM NEW.approval_id
       OR target.enrollment_state<>'pending_certificate' OR target.revoked_at IS NOT NULL
       OR target.enrolled_at IS NOT NULL OR target.replaces_device_id IS NOT NULL
       OR target.created_at<NEW.action_not_before OR target.created_at>NEW.consumed_at
       OR csr.requested_at<NEW.action_not_before OR csr.requested_at>NEW.consumed_at
       OR csr.pending_expires_at<=NEW.consumed_at
       OR csr.csr_sha256_digest IS DISTINCT FROM NEW.csr_sha256
       OR csr.csr_spki_digest IS DISTINCT FROM NEW.spki_sha256
       OR csr.reviewed_by IS NOT NULL OR csr.reviewed_at IS NOT NULL
       OR EXISTS (SELECT 1 FROM device_credentials c WHERE c.device_id=target.id)
       OR EXISTS (SELECT 1 FROM devices d WHERE d.group_id=issue.group_id AND d.id<>target.id)
       OR EXISTS (SELECT 1 FROM enrollment_tokens t
                    WHERE (t.group_id=issue.group_id OR t.created_by=issue.admin_id) AND t.id<>token.id)
       OR NOT EXISTS (
          SELECT 1 FROM users u JOIN user_role_scopes s ON s.user_id=u.id
          JOIN roles r ON r.id=s.role_id JOIN device_groups g ON g.id=s.device_group_id
          WHERE u.id=issue.admin_id AND g.id=issue.group_id
            AND u.disabled_at IS NULL AND u.session_version=issue.session_version
            AND u.normalized_login<>'local-test-admin' AND g.name<>'local-test-devices'
            AND r.code='owner_security_admin'
            AND NOT EXISTS (SELECT 1 FROM user_role_scopes x
              WHERE (x.user_id=u.id OR x.device_group_id=g.id)
                AND (x.user_id<>u.id OR x.device_group_id<>g.id OR x.role_id<>s.role_id))
            AND NOT EXISTS (SELECT 1 FROM user_data_grants x
              WHERE (x.user_id=u.id OR x.device_group_id=g.id) AND x.revoked_at IS NULL)
       ) THEN
        RAISE EXCEPTION USING ERRCODE='23514', MESSAGE='development pairing lineage invalid';
    END IF;
    INSERT INTO development_enrollment_approval_claims VALUES (NEW.approval_id,'pair');
    IF NOT FOUND THEN
        RAISE EXCEPTION USING ERRCODE='23514', MESSAGE='development approval claim missing';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER pf01_pair_receipt_guard BEFORE INSERT ON development_enrollment_pair_receipts
FOR EACH ROW EXECUTE FUNCTION pf01_guard_pair_receipt();
CREATE OR REPLACE FUNCTION pf01_protect_development_issue_token()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.development_approval_id IS DISTINCT FROM OLD.development_approval_id
       OR (OLD.development_approval_id IS NOT NULL AND NOT (
           OLD.consumed_at IS NULL AND NEW.consumed_at IS NOT NULL
           AND (to_jsonb(NEW)-'consumed_at')=(to_jsonb(OLD)-'consumed_at')
           AND EXISTS (SELECT 1 FROM development_enrollment_pair_receipts p
               WHERE p.token_id=OLD.id AND p.issue_approval_id=OLD.development_approval_id
                 AND p.consumed_at=NEW.consumed_at
                 AND p.action_expires>clock_timestamp() AND OLD.expires_at>clock_timestamp())
       )) THEN
        RAISE EXCEPTION USING ERRCODE='23514', MESSAGE='development token cannot be rebound or consumed without pairing receipt';
    END IF;
    RETURN NEW;
END;
$$;
CREATE UNIQUE INDEX pf01_pair_audit_once ON admin_access_log(resource_id)
WHERE action='development_enrollment_token.pair';
CREATE FUNCTION pf01_commit_pair_receipt() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE audit_id UUID; changed UUID;
BEGIN
    UPDATE enrollment_tokens SET consumed_at=NEW.consumed_at
    WHERE id=NEW.token_id AND consumed_at IS NULL AND expires_at>clock_timestamp()
    RETURNING id INTO changed;
    IF changed IS NULL THEN
        RAISE EXCEPTION USING ERRCODE='23514', MESSAGE='development pairing token consumption failed';
    END IF;
    INSERT INTO admin_access_log(principal_id,resource_id,device_group_id,action,outcome,recorded_at)
    SELECT admin_id,NEW.device_id,group_id,'development_enrollment_token.pair','allowed',clock_timestamp()
    FROM development_enrollment_issue_receipts WHERE approval_id=NEW.issue_approval_id
    RETURNING id INTO audit_id;
    IF audit_id IS NULL THEN
        RAISE EXCEPTION USING ERRCODE='23514', MESSAGE='development pairing audit cannot be suppressed';
    END IF;
    RETURN NULL;
END;
$$;
CREATE TRIGGER pf01_pair_receipt_commit AFTER INSERT ON development_enrollment_pair_receipts
FOR EACH ROW EXECUTE FUNCTION pf01_commit_pair_receipt();
CREATE TRIGGER pf01_pair_receipt_immutable BEFORE UPDATE OR DELETE ON development_enrollment_pair_receipts
FOR EACH ROW EXECUTE FUNCTION pf01_reject_development_issue_history_mutation();
CREATE TRIGGER pf01_pair_receipt_no_truncate BEFORE TRUNCATE ON development_enrollment_pair_receipts
FOR EACH STATEMENT EXECUTE FUNCTION pf01_guard_development_issue_history_truncate();
CREATE OR REPLACE FUNCTION pf01_protect_development_issue_audit()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP='DELETE' THEN
        IF OLD.action IN ('development_enrollment_token.issue','development_enrollment_token.pair') THEN
            RAISE EXCEPTION USING ERRCODE='23514', MESSAGE='development enrollment audit is immutable';
        END IF;
        RETURN OLD;
    END IF;
    IF OLD.action IN ('development_enrollment_token.issue','development_enrollment_token.pair')
       OR NEW.action IN ('development_enrollment_token.issue','development_enrollment_token.pair') THEN
        RAISE EXCEPTION USING ERRCODE='23514', MESSAGE='development enrollment audit cannot be rebound';
    END IF;
    RETURN NEW;
END;
$$;
-- No transition until independent review/registration/activation is implemented.
CREATE FUNCTION pf01_protect_pair_device() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF OLD.development_pair_approval_id IS NOT NULL
       OR NEW.development_pair_approval_id IS DISTINCT FROM OLD.development_pair_approval_id THEN
        RAISE EXCEPTION USING ERRCODE='23514', MESSAGE='development device transition requires separate approval';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER pf01_pair_device_guard BEFORE UPDATE ON devices
FOR EACH ROW EXECUTE FUNCTION pf01_protect_pair_device();
CREATE FUNCTION pf01_protect_pair_csr() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF EXISTS (SELECT 1 FROM devices WHERE id IN (OLD.device_id,NEW.device_id) AND development_pair_approval_id IS NOT NULL) THEN
        RAISE EXCEPTION USING ERRCODE='23514', MESSAGE='development CSR transition requires separate approval';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER pf01_pair_csr_guard BEFORE UPDATE ON device_enrollment_csrs
FOR EACH ROW EXECUTE FUNCTION pf01_protect_pair_csr();
CREATE FUNCTION pf01_protect_pair_credential() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF EXISTS (SELECT 1 FROM devices WHERE id=NEW.device_id AND development_pair_approval_id IS NOT NULL) THEN
        RAISE EXCEPTION USING ERRCODE='23514', MESSAGE='development credential requires separate approval';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER pf01_pair_credential_guard BEFORE INSERT OR UPDATE ON device_credentials
FOR EACH ROW EXECUTE FUNCTION pf01_protect_pair_credential();
-- Database-owner DDL and independent root/Agent custody are outside this evidence.
