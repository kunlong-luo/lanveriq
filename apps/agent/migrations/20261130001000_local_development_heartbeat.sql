-- MVP-15 Plan A: local-only development history, NOT a reviewer or trust pin.
ALTER TABLE agent_state ADD COLUMN local_development_heartbeat_seen
    INTEGER NOT NULL DEFAULT 0 CHECK(local_development_heartbeat_seen IN (0,1));
CREATE TABLE local_development_heartbeat (
    singleton INTEGER PRIMARY KEY CHECK(singleton=1),
    device_id TEXT NOT NULL,
    credential_epoch_id TEXT NOT NULL,
    cert_sha256_fingerprint TEXT NOT NULL CHECK(length(cert_sha256_fingerprint)=64
        AND cert_sha256_fingerprint NOT GLOB '*[^0-9a-f]*'),
    ca_sha256 TEXT NOT NULL CHECK(length(ca_sha256)=64 AND ca_sha256 NOT GLOB '*[^0-9a-f]*'),
    state_json TEXT NOT NULL CHECK(json_valid(state_json)
        AND length(CAST(state_json AS BLOB)) BETWEEN 2 AND 2048),
    generation INTEGER NOT NULL CHECK(generation > 0 AND generation < 9223372036854775807)
);
CREATE TRIGGER local_development_heartbeat_no_delete
BEFORE DELETE ON local_development_heartbeat
BEGIN
    SELECT RAISE(ABORT, 'local development history cannot be deleted');
END;
CREATE TRIGGER local_development_heartbeat_binding_immutable
BEFORE UPDATE ON local_development_heartbeat
WHEN NEW.singleton != OLD.singleton OR NEW.device_id != OLD.device_id
    OR NEW.credential_epoch_id != OLD.credential_epoch_id
    OR NEW.cert_sha256_fingerprint != OLD.cert_sha256_fingerprint
    OR NEW.ca_sha256 != OLD.ca_sha256 OR NEW.generation != OLD.generation + 1
BEGIN
    SELECT RAISE(ABORT, 'local development identity or generation mismatch');
END;
CREATE TRIGGER local_development_heartbeat_seen_sticky
BEFORE UPDATE OF local_development_heartbeat_seen ON agent_state
WHEN OLD.local_development_heartbeat_seen=1 AND NEW.local_development_heartbeat_seen!=1
BEGIN
    SELECT RAISE(ABORT, 'local development history cannot be reset');
END;
CREATE TRIGGER local_development_heartbeat_excludes_prior
BEFORE INSERT ON local_development_heartbeat
WHEN EXISTS (SELECT 1 FROM agent_state WHERE singleton=1 AND
    (heartbeat_schedule_seen!=0 OR heartbeat_credential_pin_seen!=0
     OR heartbeat_reviewer_public_key_seen!=0 OR heartbeat_first_pin_review_seen!=0
     OR local_development_heartbeat_seen!=0))
    OR EXISTS (SELECT 1 FROM heartbeat_schedule_checkpoint)
    OR EXISTS (SELECT 1 FROM heartbeat_credential_pin)
    OR EXISTS (SELECT 1 FROM heartbeat_reviewer_public_key_pin)
    OR EXISTS (SELECT 1 FROM heartbeat_first_pin_review_usage)
BEGIN
    SELECT RAISE(ABORT, 'existing heartbeat or reviewer history excludes development');
END;
CREATE TRIGGER local_development_excludes_0_insert
BEFORE INSERT ON heartbeat_schedule_checkpoint
WHEN EXISTS (SELECT 1 FROM local_development_heartbeat)
    OR EXISTS (SELECT 1 FROM agent_state WHERE singleton=1 AND local_development_heartbeat_seen!=0)
BEGIN
    SELECT RAISE(ABORT, 'local development history cannot enter formal or legacy mode');
END;
CREATE TRIGGER local_development_excludes_0_update
BEFORE UPDATE ON heartbeat_schedule_checkpoint
WHEN EXISTS (SELECT 1 FROM local_development_heartbeat)
    OR EXISTS (SELECT 1 FROM agent_state WHERE singleton=1 AND local_development_heartbeat_seen!=0)
BEGIN
    SELECT RAISE(ABORT, 'local development history cannot enter formal or legacy mode');
END;
CREATE TRIGGER local_development_excludes_1_insert
BEFORE INSERT ON heartbeat_credential_pin
WHEN EXISTS (SELECT 1 FROM local_development_heartbeat)
    OR EXISTS (SELECT 1 FROM agent_state WHERE singleton=1 AND local_development_heartbeat_seen!=0)
BEGIN
    SELECT RAISE(ABORT, 'local development history cannot enter formal or legacy mode');
END;
CREATE TRIGGER local_development_excludes_1_update
BEFORE UPDATE ON heartbeat_credential_pin
WHEN EXISTS (SELECT 1 FROM local_development_heartbeat)
    OR EXISTS (SELECT 1 FROM agent_state WHERE singleton=1 AND local_development_heartbeat_seen!=0)
BEGIN
    SELECT RAISE(ABORT, 'local development history cannot enter formal or legacy mode');
END;
CREATE TRIGGER local_development_excludes_2_insert
BEFORE INSERT ON heartbeat_reviewer_public_key_pin
WHEN EXISTS (SELECT 1 FROM local_development_heartbeat)
    OR EXISTS (SELECT 1 FROM agent_state WHERE singleton=1 AND local_development_heartbeat_seen!=0)
BEGIN
    SELECT RAISE(ABORT, 'local development history cannot enter formal or legacy mode');
END;
CREATE TRIGGER local_development_excludes_2_update
BEFORE UPDATE ON heartbeat_reviewer_public_key_pin
WHEN EXISTS (SELECT 1 FROM local_development_heartbeat)
    OR EXISTS (SELECT 1 FROM agent_state WHERE singleton=1 AND local_development_heartbeat_seen!=0)
BEGIN
    SELECT RAISE(ABORT, 'local development history cannot enter formal or legacy mode');
END;
CREATE TRIGGER local_development_excludes_3_insert
BEFORE INSERT ON heartbeat_first_pin_review_usage
WHEN EXISTS (SELECT 1 FROM local_development_heartbeat)
    OR EXISTS (SELECT 1 FROM agent_state WHERE singleton=1 AND local_development_heartbeat_seen!=0)
BEGIN
    SELECT RAISE(ABORT, 'local development history cannot enter formal or legacy mode');
END;
CREATE TRIGGER local_development_excludes_3_update
BEFORE UPDATE ON heartbeat_first_pin_review_usage
WHEN EXISTS (SELECT 1 FROM local_development_heartbeat)
    OR EXISTS (SELECT 1 FROM agent_state WHERE singleton=1 AND local_development_heartbeat_seen!=0)
BEGIN
    SELECT RAISE(ABORT, 'local development history cannot enter formal or legacy mode');
END;
