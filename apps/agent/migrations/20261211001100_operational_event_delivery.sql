-- PF-08: extend the existing outbox; preserve old rows without relabeling.
-- The new operational mode can only be selected for a pristine event history
-- with an already persisted development heartbeat identity. No auto-binding.
ALTER TABLE agent_state ADD COLUMN event_delivery_mode INTEGER NOT NULL DEFAULT 0
    CHECK(event_delivery_mode IN (0,1));
ALTER TABLE agent_state ADD COLUMN event_delivery_halted INTEGER NOT NULL DEFAULT 0
    CHECK(event_delivery_halted IN (0,1));

CREATE TABLE outbox_events_v11 (
    event_id TEXT PRIMARY KEY,
    device_sequence INTEGER NOT NULL UNIQUE CHECK(device_sequence > 0),
    schema_version INTEGER NOT NULL CHECK(schema_version=1),
    source TEXT NOT NULL,
    event_type TEXT NOT NULL,
    policy_version INTEGER NOT NULL CHECK(policy_version > 0),
    occurred_at_utc TEXT NOT NULL,
    payload_json TEXT NOT NULL CHECK(json_valid(payload_json) AND length(payload_json) <= 16384),
    content_digest TEXT NOT NULL CHECK(length(content_digest)=64),
    bytes INTEGER NOT NULL CHECK(bytes > 0 AND bytes <= 16384),
    created_at_utc TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CHECK((source='synthetic_test' AND event_type='protocol_fixture')
       OR (source='agent_transport' AND event_type='collection_gap'))
);
INSERT INTO outbox_events_v11 (
    event_id,device_sequence,schema_version,source,event_type,policy_version,
    occurred_at_utc,payload_json,content_digest,bytes,created_at_utc)
SELECT event_id,device_sequence,schema_version,source,event_type,policy_version,
    occurred_at_utc,payload_json,content_digest,bytes,created_at_utc FROM outbox_events;
DROP TABLE outbox_events;
ALTER TABLE outbox_events_v11 RENAME TO outbox_events;
CREATE INDEX outbox_sequence_idx ON outbox_events(device_sequence);

CREATE TRIGGER event_delivery_mode_no_reset
BEFORE UPDATE OF event_delivery_mode ON agent_state
WHEN OLD.event_delivery_mode=1 AND NEW.event_delivery_mode!=1
BEGIN
    SELECT RAISE(ABORT, 'operational event mode cannot be reset');
END;
CREATE TRIGGER event_delivery_mode_pristine
BEFORE UPDATE OF event_delivery_mode ON agent_state
WHEN OLD.event_delivery_mode=0 AND NEW.event_delivery_mode=1
 AND (OLD.next_sequence!=1 OR OLD.event_delivery_halted!=0
      OR OLD.local_development_heartbeat_seen!=1
      OR NOT EXISTS (SELECT 1 FROM local_development_heartbeat)
      OR EXISTS (SELECT 1 FROM outbox_events)
      OR EXISTS (SELECT 1 FROM upload_batches)
      OR EXISTS (SELECT 1 FROM collector_cursors)
      OR EXISTS (SELECT 1 FROM collection_gaps))
BEGIN
    SELECT RAISE(ABORT, 'legacy history cannot enter operational event mode');
END;
CREATE TRIGGER event_delivery_halt_sticky
BEFORE UPDATE OF event_delivery_halted ON agent_state
WHEN OLD.event_delivery_halted=1 AND NEW.event_delivery_halted!=1
BEGIN
    SELECT RAISE(ABORT, 'event delivery halt cannot be reset');
END;
CREATE TRIGGER event_delivery_source_insert
BEFORE INSERT ON outbox_events
WHEN NOT EXISTS (SELECT 1 FROM agent_state WHERE singleton=1 AND
    ((event_delivery_mode=0 AND NEW.source='synthetic_test'
      AND NEW.event_type='protocol_fixture')
     OR (event_delivery_mode=1 AND event_delivery_halted=0
      AND NEW.source='agent_transport' AND NEW.event_type='collection_gap')))
BEGIN
    SELECT RAISE(ABORT, 'event source does not match durable delivery mode');
END;
CREATE TRIGGER event_delivery_source_immutable
BEFORE UPDATE OF source,event_type ON outbox_events
WHEN NEW.source!=OLD.source OR NEW.event_type!=OLD.event_type
BEGIN
    SELECT RAISE(ABORT, 'event source cannot be relabeled');
END;
