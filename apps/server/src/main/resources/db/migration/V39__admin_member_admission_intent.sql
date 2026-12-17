-- PR-01 A2: additive intent ledger foundation; no grants or seeded identities.
-- Not an authorization path. Service integration and cutover require separate
-- affected regression evidence. V37 history remains unchanged.
CREATE TABLE admin_member_admission_intent (
    id uuid PRIMARY KEY,
    target_id uuid NOT NULL REFERENCES users(id),
    target_epoch bigint NOT NULL CHECK (target_epoch >= 0),
    device_group_id uuid NOT NULL REFERENCES device_groups(id),
    role_code text NOT NULL CHECK (role_code IN ('it_operator','security_auditor')),
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    expires_at timestamptz NOT NULL DEFAULT (CURRENT_TIMESTAMP + interval '10 minutes'),
    state text NOT NULL DEFAULT 'pending' CHECK (state IN ('pending','consumed','revoked')),
    CHECK (expires_at > created_at AND expires_at-created_at <= interval '10 minutes'),
    UNIQUE (id,target_id,target_epoch,device_group_id,role_code)
);

CREATE FUNCTION guard_admin_member_admission_intent_history() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog AS $$
BEGIN
    IF TG_OP <> 'UPDATE' THEN
        RAISE EXCEPTION USING ERRCODE='42501', MESSAGE='membership intent history is retained';
    END IF;
    IF ROW(NEW.id,NEW.target_id,NEW.target_epoch,NEW.device_group_id,
           NEW.role_code,NEW.created_at,NEW.expires_at)
       IS DISTINCT FROM ROW(OLD.id,OLD.target_id,OLD.target_epoch,OLD.device_group_id,
           OLD.role_code,OLD.created_at,OLD.expires_at)
       OR OLD.state <> 'pending' OR NEW.state NOT IN ('consumed','revoked')
       OR (NEW.state='consumed' AND OLD.expires_at<=clock_timestamp()) THEN
        RAISE EXCEPTION USING ERRCODE='42501', MESSAGE='invalid membership intent transition';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER admin_member_admission_intent_history BEFORE UPDATE OR DELETE
    ON admin_member_admission_intent FOR EACH ROW
    EXECUTE FUNCTION guard_admin_member_admission_intent_history();
CREATE TRIGGER admin_member_admission_intent_no_truncate BEFORE TRUNCATE
    ON admin_member_admission_intent FOR EACH STATEMENT
    EXECUTE FUNCTION guard_admin_member_admission_intent_history();
