import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("heartbeat", Path(__file__).with_name("local-owner-heartbeat.py"))
heartbeat = importlib.util.module_from_spec(spec)
spec.loader.exec_module(heartbeat)
DEVICE = "00000000-0000-7000-8000-000000000001"


class HeartbeatTests(unittest.TestCase):
    def test_device_and_closed_probes(self):
        self.assertEqual(heartbeat.device_id(DEVICE), DEVICE)
        for bad in ("*", DEVICE.upper().replace("0001", "000A"),
                    "00000000-0000-0000-0000-000000000000"):
            with self.assertRaises((ValueError, RuntimeError)):
                heartbeat.device_id(bad)
        with patch.object(heartbeat, "status", side_effect=[503, 503]) as status:
            self.assertTrue(heartbeat.closed(None, DEVICE))
            self.assertEqual(status.call_count, 2)
            self.assertEqual(status.call_args_list[0].args[1],
                             f"/api/v1/devices/{DEVICE}/heartbeats/credential-epoch")
            self.assertEqual(status.call_args_list[1].args[2], "POST")
        with patch.object(heartbeat, "status", return_value=200):
            self.assertFalse(heartbeat.closed(None, DEVICE))

    def test_private_custody_and_no_new_state(self):
        import os
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d)
            file = folder / "existing"
            with self.assertRaises((RuntimeError, FileNotFoundError)):
                heartbeat.private_file(file)
            self.assertFalse(file.exists())
            file.write_text("fixture")
            file.chmod(0o600)
            heartbeat.private_file(file)
            link = folder / "link"
            link.symlink_to(file)
            with self.assertRaises(RuntimeError):
                heartbeat.private_file(link)
            file.chmod(0o644)
            with self.assertRaises(RuntimeError):
                heartbeat.private_file(file)
            file.chmod(0o600)
            os.link(file, folder / "hardlink")
            with self.assertRaises(RuntimeError):
                heartbeat.private_file(file)

    def test_explicit_device_database_when_global_identifier_differs(self):
        with tempfile.TemporaryDirectory() as d:
            agent = Path(d) / "agent"
            folder = agent / "devices" / DEVICE
            folder.mkdir(parents=True, mode=0o700)
            agent.chmod(0o700)
            identifier = agent / "device-id.txt"
            identifier.write_text("00000000-0000-7000-8000-000000000002")
            identifier.chmod(0o600)
            database = folder / "outbox.db"
            database.write_bytes(b"unchanged fixture")
            database.chmod(0o600)
            self.assertEqual(heartbeat.selected_database(agent, database), (DEVICE, database))
            global_db = agent / "outbox.db"
            global_db.write_bytes(b"unrelated")
            global_db.chmod(0o600)
            for bad in (global_db, folder / "missing.db",
                        agent / "devices" / identifier.read_text() / "outbox.db"):
                with self.assertRaises((RuntimeError, FileNotFoundError)):
                    heartbeat.selected_database(agent, bad)
            self.assertEqual(identifier.read_text(), "00000000-0000-7000-8000-000000000002")
            self.assertEqual(database.read_bytes(), b"unchanged fixture")

    def test_registered_match_refuses_expired_revoked_ambiguous_and_bad_report(self):
        candidates = {(DEVICE, "a" * 64): {"identity_pem": "first"},
                      (DEVICE, "b" * 64): {"identity_pem": "second"}}
        self.assertEqual(heartbeat.select_registered(candidates,
            ["DB_OK", "0:UNREGISTERED", "1:ACTIVE"]), {"identity_pem": "second"})
        for rows in (["DB_OK", "0:UNREGISTERED", "1:EXPIRED"],
                     ["DB_OK", "0:UNREGISTERED", "1:INACTIVE_OR_REVOKED"],
                     ["DB_OK", "0:EXPIRED", "1:ACTIVE"],
                     ["DB_OK", "0:UNREGISTERED", "1:UNREGISTERED"],
                     ["DB_DENIED", "0:UNREGISTERED", "1:ACTIVE"],
                     ["DB_OK", "1:ACTIVE", "0:UNREGISTERED"]):
            with self.assertRaises(RuntimeError):
                heartbeat.select_registered(candidates, rows)

    def test_discovery_does_not_save_profile_on_expiry(self):
        with tempfile.TemporaryDirectory() as d:
            profile = Path(d) / "heartbeat-local.toml"
            with patch.object(heartbeat, "discover_profile",
                              side_effect=RuntimeError("DEVICE_CREDENTIAL_EXPIRED")):
                with self.assertRaisesRegex(RuntimeError, "DEVICE_CREDENTIAL_EXPIRED"):
                    heartbeat.configure(profile)
            self.assertFalse(profile.exists())

    def test_profile_written_as_valid_toml_once(self):
        import tomllib
        with tempfile.TemporaryDirectory() as d:
            profile = Path(d) / "heartbeat-local.toml"
            value = {"schema_version": 2, "device_id": DEVICE, "policy_version": 1,
                     "state_file": "/private/outbox.db", "ca_pem": "/private/ca.crt",
                     "identity_pem": "/private/identity.pem", "approved_ca_sha256": "a" * 64}
            with patch.object(heartbeat, "discover_profile", return_value=value), \
                 patch("builtins.input", return_value="yes"):
                heartbeat.configure(profile)
                self.assertEqual(tomllib.loads(profile.read_text()), value)
                with self.assertRaises(RuntimeError):
                    heartbeat.configure(profile)

    def test_first_use_renewal_requires_empty_history_and_bound_store(self):
        import sqlite3
        from contextlib import closing
        with tempfile.TemporaryDirectory() as d:
            database = Path(d) / "outbox.db"
            with closing(sqlite3.connect(database)) as db:
                db.execute("CREATE TABLE inventory_latest_state(singleton,device_id)")
                db.execute("INSERT INTO inventory_latest_state VALUES(1,?)", (DEVICE,))
                db.execute("CREATE TABLE agent_state(singleton,heartbeat_schedule_seen,"
                           "heartbeat_credential_pin_seen,heartbeat_reviewer_public_key_seen,"
                           "heartbeat_first_pin_review_seen)")
                db.execute("INSERT INTO agent_state VALUES(1,0,0,0,0)")
                for table in ("outbox_events", "inventory_pending", "collection_gaps", "upload_batches",
                              "heartbeat_schedule_checkpoint", "heartbeat_credential_pin",
                              "heartbeat_reviewer_public_key_pin", "heartbeat_first_pin_review_usage"):
                    db.execute(f"CREATE TABLE {table}(id)")
                db.commit()
            database.chmod(0o600)
            before = database.read_bytes()
            heartbeat.clean_renewal_store(database, DEVICE)
            self.assertEqual(database.read_bytes(), before)
            with closing(sqlite3.connect(database)) as db:
                db.execute("UPDATE agent_state SET heartbeat_schedule_seen=1")
                db.commit()
            with self.assertRaisesRegex(RuntimeError, "RENEWAL_HEARTBEAT_HISTORY_MARKER"):
                heartbeat.clean_renewal_store(database, DEVICE)

    def test_expired_selection_is_only_for_readiness_planning(self):
        candidates = {(DEVICE, "a" * 64): {"identity_pem": "fixture"}}
        self.assertEqual(heartbeat.select_registered(candidates, ["DB_OK", "0:EXPIRED"],
                                                     required_state="EXPIRED"),
                         {"identity_pem": "fixture"})
        for state in ("ACTIVE", "RENEWAL_SCOPE_OR_HISTORY_BLOCKED", "INACTIVE_OR_REVOKED"):
            with self.assertRaises(RuntimeError):
                heartbeat.select_registered(candidates, ["DB_OK", "0:" + state],
                                             required_state="EXPIRED")

    def test_recovery_refuses_changed_shared_config(self):
        import json
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            state = root / "state"
            state.mkdir(mode=0o700)
            config = root / "Caddyfile"
            config.write_bytes(b"someone else's config")
            original = b"closed"
            (state / "Caddyfile.original").write_bytes(original)
            (state / "record.json").write_text(json.dumps({
                "config": str(config), "container": "container-id", "device": DEVICE,
                "original": heartbeat.web.digest(original),
                "active": heartbeat.web.digest(b"opened"),
            }))
            for file in state.iterdir():
                file.chmod(0o600)
            with patch.object(heartbeat.web, "mounted", return_value="container-id"), \
                 patch.object(heartbeat.web, "replace_checked") as replace:
                with self.assertRaises(RuntimeError):
                    heartbeat.recover(config, "caddy", state, None, DEVICE)
                replace.assert_not_called()
            self.assertEqual(config.read_bytes(), b"someone else's config")
            self.assertTrue(state.exists())


if __name__ == "__main__":
    unittest.main()
