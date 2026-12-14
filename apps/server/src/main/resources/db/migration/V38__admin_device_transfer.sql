-- EQ-04 A3 source retirement receipt. No identity transfer, new account,
-- seed, grant, CA, target registration, group_id update or host migration.
-- Target group is opaque until its current independent Owner approves.
CREATE TABLE admin_device_transfer (
    id uuid PRIMARY KEY,
    source_group_id uuid NOT NULL REFERENCES device_groups(id),
    target_group_id uuid NOT NULL,
    source_device_id uuid NOT NULL REFERENCES devices(id),
    source_credential_epoch uuid NOT NULL REFERENCES device_credentials(credential_epoch_id),
    requested_by uuid NOT NULL REFERENCES users(id),
    requester_epoch bigint NOT NULL CHECK (requester_epoch >= 0),
    requested_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    expires_at timestamptz NOT NULL DEFAULT (CURRENT_TIMESTAMP + interval '10 minutes'),
    approved_by uuid REFERENCES users(id),
    approver_epoch bigint CHECK (approver_epoch >= 0),
    state text NOT NULL DEFAULT 'pending' CHECK (state IN ('pending','approved','source_revoked','revoked')),
    CHECK (source_group_id <> target_group_id),
    CHECK (approved_by IS NULL OR approved_by <> requested_by),
    CHECK ((approved_by IS NULL) = (approver_epoch IS NULL)),
    CHECK (state <> 'pending' OR approved_by IS NULL),
    CHECK (state NOT IN ('approved','source_revoked') OR approved_by IS NOT NULL),
    CHECK (expires_at > requested_at AND expires_at-requested_at <= interval '10 minutes')
);
CREATE UNIQUE INDEX admin_device_transfer_live_idx
    ON admin_device_transfer(source_device_id)
    WHERE state IN ('pending','approved','source_revoked');

CREATE FUNCTION guard_admin_device_transfer_history() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog AS $$
BEGIN
    IF TG_OP <> 'UPDATE' THEN
        RAISE EXCEPTION USING ERRCODE='42501', MESSAGE='device transfer history is retained';
    END IF;
    IF ROW(NEW.id,NEW.source_group_id,NEW.target_group_id,NEW.source_device_id,
           NEW.source_credential_epoch,NEW.requested_by,NEW.requester_epoch,NEW.requested_at,NEW.expires_at)
       IS DISTINCT FROM ROW(OLD.id,OLD.source_group_id,OLD.target_group_id,OLD.source_device_id,
           OLD.source_credential_epoch,OLD.requested_by,OLD.requester_epoch,OLD.requested_at,OLD.expires_at)
       OR NOT ((OLD.state='pending' AND NEW.state='approved')
            OR (OLD.state='pending' AND NEW.state='revoked'
                AND NEW.approved_by IS NULL AND NEW.approver_epoch IS NULL)
            OR (OLD.state='approved' AND NEW.state IN ('source_revoked','revoked')
                AND NEW.approved_by IS NOT DISTINCT FROM OLD.approved_by
                AND NEW.approver_epoch IS NOT DISTINCT FROM OLD.approver_epoch)) THEN
        RAISE EXCEPTION USING ERRCODE='42501', MESSAGE='invalid device transfer transition';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER admin_device_transfer_history BEFORE UPDATE OR DELETE
    ON admin_device_transfer FOR EACH ROW EXECUTE FUNCTION guard_admin_device_transfer_history();
CREATE TRIGGER admin_device_transfer_no_truncate BEFORE TRUNCATE
    ON admin_device_transfer FOR EACH STATEMENT EXECUTE FUNCTION guard_admin_device_transfer_history();
