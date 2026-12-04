-- PF-01: additive, development-only issuance lineage and durable consumption.
-- Existing tokens retain NULL; no old identity, credential or trust is changed.
-- SQL binds records but cannot authenticate a root-managed approval file.
-- No runtime grants or production permission are conferred.
ALTER TABLE enrollment_tokens
    ADD COLUMN development_approval_id UUID UNIQUE,
    ADD CONSTRAINT development_issue_token_pair UNIQUE (id, development_approval_id);

CREATE TABLE development_enrollment_issue_receipts (
    approval_id UUID PRIMARY KEY CHECK (uuid_extract_version(approval_id) IS NOT DISTINCT FROM 7),
    token_id UUID NOT NULL UNIQUE,
    server_uid BIGINT NOT NULL CHECK (server_uid BETWEEN 1 AND 4294967294),
    admin_id UUID NOT NULL REFERENCES users(id),
    group_id UUID NOT NULL REFERENCES device_groups(id),
    session_version BIGINT NOT NULL CHECK (session_version >= 0),
    notice_version BIGINT NOT NULL CHECK (notice_version > 0),
    lifetime_seconds INTEGER NOT NULL CHECK (lifetime_seconds = 300),
    baseline_not_before TIMESTAMPTZ NOT NULL,
    baseline_expires TIMESTAMPTZ NOT NULL,
    action_not_before TIMESTAMPTZ NOT NULL,
    action_expires TIMESTAMPTZ NOT NULL,
    consumed_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    CONSTRAINT development_issue_receipt_token FOREIGN KEY (token_id, approval_id)
        REFERENCES enrollment_tokens(id, development_approval_id),
    CHECK (baseline_expires > baseline_not_before
        AND baseline_expires - baseline_not_before <= INTERVAL '900 seconds'),
    CHECK (action_not_before >= baseline_not_before AND action_expires <= baseline_expires
        AND action_expires > action_not_before
        AND action_expires - action_not_before <= INTERVAL '120 seconds'),
    CHECK (consumed_at >= action_not_before AND consumed_at < action_expires
        AND consumed_at < baseline_expires)
);

-- An approved token cannot commit without its exact receipt, even if a caller
-- forgets the second statement. The reverse FK above fixes its token ID.
ALTER TABLE enrollment_tokens
    ADD CONSTRAINT development_issue_receipt_required FOREIGN KEY (development_approval_id)
        REFERENCES development_enrollment_issue_receipts(approval_id)
        DEFERRABLE INITIALLY DEFERRED;

CREATE FUNCTION pf01_guard_development_issue_receipt()
RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    token enrollment_tokens%ROWTYPE;
BEGIN
    NEW.consumed_at := clock_timestamp();
    SELECT * INTO token FROM enrollment_tokens WHERE id=NEW.token_id;
    IF token.id IS NULL OR token.development_approval_id IS DISTINCT FROM NEW.approval_id
       OR token.created_by IS DISTINCT FROM NEW.admin_id
       OR token.group_id IS DISTINCT FROM NEW.group_id
       OR token.policy_notice_version IS DISTINCT FROM NEW.notice_version
       OR token.consumed_at IS NOT NULL
       OR token.created_at < NEW.action_not_before OR token.created_at >= NEW.action_expires
       OR token.created_at > NEW.consumed_at
       OR token.expires_at IS DISTINCT FROM token.created_at + NEW.lifetime_seconds * INTERVAL '1 second'
       OR token.expires_at > NEW.baseline_expires
       OR token.expires_at <= NEW.consumed_at
       OR NOT EXISTS (
           SELECT 1 FROM users u
           JOIN user_role_scopes s ON s.user_id=u.id
           JOIN roles r ON r.id=s.role_id
           JOIN device_groups g ON g.id=s.device_group_id
           WHERE u.id=NEW.admin_id AND g.id=NEW.group_id
             AND u.disabled_at IS NULL AND u.session_version=NEW.session_version
             AND u.normalized_login<>'local-test-admin' AND g.name<>'local-test-devices'
             AND r.code='owner_security_admin'
           FOR SHARE OF u,s,r,g
       ) THEN
        RAISE EXCEPTION USING ERRCODE='23514',
            MESSAGE='development issuance receipt is not bound to live token scope';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER pf01_development_issue_receipt_guard
BEFORE INSERT ON development_enrollment_issue_receipts
FOR EACH ROW EXECUTE FUNCTION pf01_guard_development_issue_receipt();

-- New approved tokens are deliberately unspendable through legacy pairing.
-- A later separately approved pairing transition must explicitly preserve
-- this immutable lineage. No old token UPDATE is affected.
CREATE FUNCTION pf01_protect_development_issue_token()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF OLD.development_approval_id IS NOT NULL
       OR NEW.development_approval_id IS DISTINCT FROM OLD.development_approval_id THEN
        RAISE EXCEPTION USING ERRCODE='23514',
            MESSAGE='development issuance token cannot be rebound or consumed by legacy path';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER pf01_development_issue_token_immutable
BEFORE UPDATE ON enrollment_tokens
FOR EACH ROW EXECUTE FUNCTION pf01_protect_development_issue_token();

CREATE FUNCTION pf01_reject_development_issue_history_mutation()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION USING ERRCODE='23514',
        MESSAGE='committed development issuance history is immutable';
END;
$$;
CREATE TRIGGER pf01_development_issue_receipt_immutable
BEFORE UPDATE OR DELETE ON development_enrollment_issue_receipts
FOR EACH ROW EXECUTE FUNCTION pf01_reject_development_issue_history_mutation();

CREATE FUNCTION pf01_guard_development_issue_history_truncate()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF EXISTS (SELECT 1 FROM development_enrollment_issue_receipts) THEN
        RAISE EXCEPTION USING ERRCODE='23514',
            MESSAGE='committed development issuance history cannot be truncated';
    END IF;
    RETURN NULL;
END;
$$;
CREATE TRIGGER pf01_development_issue_receipt_no_truncate
BEFORE TRUNCATE ON development_enrollment_issue_receipts
FOR EACH STATEMENT EXECUTE FUNCTION pf01_guard_development_issue_history_truncate();

-- Audit is created by the database for the exact token and actor/group, even
-- for direct INSERT; a suppressing trigger must abort token + receipt together.
CREATE UNIQUE INDEX pf01_development_issue_audit_once
    ON admin_access_log(resource_id) WHERE action='development_enrollment_token.issue';
CREATE FUNCTION pf01_audit_development_issue()
RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE audit_id UUID;
BEGIN
    INSERT INTO admin_access_log(principal_id,resource_id,device_group_id,action,outcome,recorded_at)
    VALUES (NEW.admin_id,NEW.token_id,NEW.group_id,
            'development_enrollment_token.issue','allowed',clock_timestamp())
    RETURNING id INTO audit_id;
    IF audit_id IS NULL THEN
        RAISE EXCEPTION USING ERRCODE='23514',
            MESSAGE='development issuance audit cannot be suppressed';
    END IF;
    RETURN NULL;
END;
$$;
CREATE TRIGGER pf01_development_issue_audit
AFTER INSERT ON development_enrollment_issue_receipts
FOR EACH ROW EXECUTE FUNCTION pf01_audit_development_issue();

CREATE FUNCTION pf01_protect_development_issue_audit()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP='DELETE' THEN
        IF OLD.action='development_enrollment_token.issue' THEN
            RAISE EXCEPTION USING ERRCODE='23514', MESSAGE='development issuance audit is immutable';
        END IF;
        RETURN OLD;
    END IF;
    IF OLD.action='development_enrollment_token.issue'
       OR NEW.action='development_enrollment_token.issue' THEN
        RAISE EXCEPTION USING ERRCODE='23514', MESSAGE='development issuance audit cannot be rebound';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER pf01_development_issue_audit_immutable
BEFORE UPDATE OR DELETE ON admin_access_log
FOR EACH ROW EXECUTE FUNCTION pf01_protect_development_issue_audit();
CREATE TRIGGER pf01_development_issue_audit_no_truncate
BEFORE TRUNCATE ON admin_access_log
FOR EACH STATEMENT EXECUTE FUNCTION pf01_guard_development_issue_history_truncate();
-- A database owner/migrator remains capable of DDL; this is not independent WORM.
