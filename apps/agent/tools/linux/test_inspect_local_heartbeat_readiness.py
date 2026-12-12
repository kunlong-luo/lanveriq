"""Actual SQLite migration fixtures; no network and no real device data."""
import importlib.util
from pathlib import Path
import sqlite3
import tempfile
import unittest
import uuid

HERE = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location(
    "readiness", HERE / "inspect-local-heartbeat-readiness.py"
)
readiness = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(readiness)


class ReadinessTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "state.sqlite"
        self.device = str(uuid.uuid4())
        with sqlite3.connect(self.path) as db:
            for migration in sorted((HERE.parent.parent / "migrations").glob("*.sql")):
                db.executescript(migration.read_text())
        self.path.chmod(0o600)

    def execute(self, sql, parameters=()):
        db = sqlite3.connect(self.path)
        try:
            db.execute(sql, parameters)
            db.commit()
        finally:
            db.close()

    def inspect(self):
        return readiness.inspect(self.path, self.device, True)

    def test_empty_read_only_does_not_create_review_or_change_database(self):
        before = self.path.read_bytes()
        result = self.inspect()
        self.assertEqual(set(result.values()), {"ABSENT"})
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])

    def test_reviewer_is_observation_only_and_missing_pin_remains_absent(self):
        self.execute(
            "INSERT INTO heartbeat_reviewer_public_key_pin VALUES(1,?,?)",
            (self.device, b"x" * 32),
        )
        self.execute("UPDATE agent_state SET heartbeat_reviewer_public_key_seen=1")
        result = self.inspect()
        self.assertEqual(result["REVIEWER_ROW"], "PRESENT_UNVERIFIED")
        self.assertEqual(result["CREDENTIAL_PIN_ROW"], "ABSENT")

    def test_inconsistent_marker_is_blocked(self):
        self.execute("UPDATE agent_state SET heartbeat_credential_pin_seen=1")
        with self.assertRaisesRegex(readiness.Blocked, "INCONSISTENT_STATE"):
            self.inspect()

    def test_wrong_device_is_blocked(self):
        self.execute(
            "INSERT INTO heartbeat_reviewer_public_key_pin VALUES(1,?,?)",
            (str(uuid.uuid4()), b"x" * 32),
        )
        self.execute("UPDATE agent_state SET heartbeat_reviewer_public_key_seen=1")
        with self.assertRaisesRegex(readiness.Blocked, "DEVICE_OR_STATE_MISMATCH"):
            self.inspect()

    def test_existing_history_not_reported_as_empty(self):
        self.execute(
            "INSERT INTO heartbeat_schedule_checkpoint VALUES(1,?,'{}',1)", (self.device,)
        )
        self.execute("UPDATE agent_state SET heartbeat_schedule_seen=1")
        self.assertEqual(self.inspect()["HEARTBEAT_HISTORY"], "PRESENT_DO_NOT_RESET")

    def test_v11_preserves_legacy_rows_and_prepared_identity(self):
        # Upgrade a genuinely pre-V11 disposable SQLite DB with pending work.
        # No product database or credentials are opened.
        path = Path(self.temp.name) / "legacy.sqlite"
        migrations = sorted((HERE.parent.parent / "migrations").glob("*.sql"))
        self.assertTrue(migrations[-1].name.endswith("001100_operational_event_delivery.sql"))
        with sqlite3.connect(path) as db:
            for migration in migrations[:-1]:
                db.executescript(migration.read_text())
            db.execute(
                "INSERT INTO outbox_events(event_id,device_sequence,schema_version,source,"
                "event_type,policy_version,occurred_at_utc,payload_json,content_digest,bytes)"
                " VALUES(?,1,1,'synthetic_test','protocol_fixture',1,?, ?,?,2)",
                (str(uuid.uuid4()), "2026-10-31T00:00:00Z", "{}", "a" * 64),
            )
            db.execute("UPDATE agent_state SET next_sequence=2")
            db.execute(
                "INSERT INTO upload_batches VALUES(1,?,1,?)",
                (str(uuid.uuid4()), "b" * 64),
            )
            db.execute("INSERT INTO collector_cursors VALUES('synthetic_test',?,1)", (b"x",))
            tables = ("outbox_events", "upload_batches", "collector_cursors")
            before = {name: db.execute("SELECT * FROM " + name).fetchall() for name in tables}
            db.commit()
            db.executescript("BEGIN;\n" + migrations[-1].read_text() + "\nCOMMIT;")
            for name, rows in before.items():
                self.assertEqual(db.execute("SELECT * FROM " + name).fetchall(), rows)
            self.assertEqual(
                db.execute(
                    "SELECT next_sequence,event_delivery_mode,event_delivery_halted FROM agent_state"
                ).fetchone(),
                (2, 0, 0),
            )
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute("UPDATE agent_state SET event_delivery_mode=1")
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute(
                    "UPDATE outbox_events SET source='agent_transport',event_type='collection_gap'"
                )

    def test_sidecar_unsafe_permissions_symlink_and_unconfirmed_writers_denied(self):
        with self.assertRaisesRegex(readiness.Blocked, "WRITERS_NOT_CONFIRMED_STOPPED"):
            readiness.inspect(self.path, self.device, False)
        sidecar = Path(str(self.path) + "-wal")
        sidecar.touch()
        with self.assertRaisesRegex(readiness.Blocked, "SQLITE_SIDECARS_PRESENT"):
            self.inspect()
        sidecar.unlink()
        self.path.chmod(0o644)
        with self.assertRaisesRegex(readiness.Blocked, "UNSAFE_CUSTODY"):
            self.inspect()
        self.path.chmod(0o600)
        link = self.path.parent / "linked.sqlite"
        link.symlink_to(self.path)
        with self.assertRaisesRegex(readiness.Blocked, "UNSAFE_PATH"):
            readiness.inspect(link, self.device, True)


if __name__ == "__main__":
    unittest.main()
