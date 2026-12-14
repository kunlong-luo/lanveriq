-- EQ-04 A2 only. No seeded users, grants, settings or host deployment.
-- The target is an opaque invitation subject until it authenticates itself;
-- no FK/account-existence oracle at request time. All role writes use the
-- existing user_role_scopes transaction, never this ledger as a grant.
CREATE TABLE admin_member_admission (
    id uuid PRIMARY KEY,
    device_group_id uuid NOT NULL REFERENCES device_groups(id),
    requested_by uuid NOT NULL REFERENCES users(id),
    requester_epoch bigint NOT NULL CHECK (requester_epoch >= 0),
    target_id uuid NOT NULL,
    role_code text NOT NULL CHECK (role_code IN ('it_operator','security_auditor')),
    requested_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    expires_at timestamptz NOT NULL DEFAULT (CURRENT_TIMESTAMP + interval '10 minutes'),
    approved_by uuid REFERENCES users(id),
    approver_epoch bigint CHECK (approver_epoch >= 0),
    state text NOT NULL DEFAULT 'pending'
        CHECK (state IN ('pending','approved','consumed','revoked')),
    CHECK (target_id <> requested_by),
    CHECK (approved_by IS NULL OR (approved_by <> requested_by AND approved_by <> target_id)),
    CHECK ((approved_by IS NULL) = (approver_epoch IS NULL)),
    CHECK ((state <> 'pending' OR approved_by IS NULL)
        AND (state NOT IN ('approved','consumed') OR approved_by IS NOT NULL)),
    CHECK (expires_at > requested_at AND expires_at-requested_at <= interval '10 minutes')
);
CREATE UNIQUE INDEX admin_member_admission_open_idx
    ON admin_member_admission(device_group_id,target_id)
    WHERE state IN ('pending','approved');

CREATE FUNCTION guard_admin_member_admission_history() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog AS $$
BEGIN
    IF TG_OP <> 'UPDATE' THEN
        RAISE EXCEPTION USING ERRCODE='42501', MESSAGE='membership invitation history is retained';
    END IF;
    IF ROW(NEW.id,NEW.device_group_id,NEW.requested_by,NEW.requester_epoch,
           NEW.target_id,NEW.role_code,NEW.requested_at,NEW.expires_at)
       IS DISTINCT FROM ROW(OLD.id,OLD.device_group_id,OLD.requested_by,OLD.requester_epoch,
           OLD.target_id,OLD.role_code,OLD.requested_at,OLD.expires_at)
       OR NOT ((OLD.state='pending' AND NEW.state='approved')
            OR (OLD.state='pending' AND NEW.state='revoked'
                AND NEW.approved_by IS NULL AND NEW.approver_epoch IS NULL)
            OR (OLD.state='approved' AND NEW.state IN ('consumed','revoked')
                AND NEW.approved_by IS NOT DISTINCT FROM OLD.approved_by
                AND NEW.approver_epoch IS NOT DISTINCT FROM OLD.approver_epoch)) THEN
        RAISE EXCEPTION USING ERRCODE='42501', MESSAGE='invalid membership invitation transition';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER admin_member_admission_history BEFORE UPDATE OR DELETE
    ON admin_member_admission FOR EACH ROW EXECUTE FUNCTION guard_admin_member_admission_history();
CREATE TRIGGER admin_member_admission_no_truncate BEFORE TRUNCATE
    ON admin_member_admission FOR EACH STATEMENT EXECUTE FUNCTION guard_admin_member_admission_history();
