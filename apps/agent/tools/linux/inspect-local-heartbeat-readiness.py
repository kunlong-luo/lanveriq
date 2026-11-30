#!/usr/bin/env python3
"""Offline owner diagnostic only; never an identity approval or send permit."""
import getpass
import os
from pathlib import Path
import sqlite3
import stat
import sys
import uuid
import warnings
from contextlib import closing


class Blocked(Exception):
    """Fixed redacted diagnostic; never include paths or raw database values."""


def snapshot(path):
    if not path.is_absolute() or path.resolve(strict=True) != path:
        raise Blocked("UNSAFE_PATH")
    parent = path.parent.stat()
    file = path.lstat()
    if (
        not stat.S_ISREG(file.st_mode)
        or file.st_uid != os.getuid()
        or file.st_mode & 0o077
        or file.st_nlink != 1
        or parent.st_uid != os.getuid()
        or parent.st_mode & 0o077
    ):
        raise Blocked("UNSAFE_CUSTODY")
    # immutable=1 deliberately ignores locking/WAL. Never use on a live DB,
    # a database with sidecars, or a copy supplied as a replacement for it.
    if any(os.path.lexists(str(path) + suffix) for suffix in ("-wal", "-shm", "-journal")):
        raise Blocked("SQLITE_SIDECARS_PRESENT")
    return (file.st_dev, file.st_ino, file.st_size, file.st_mtime_ns, file.st_ctime_ns)


def inspect(path, device, writers_stopped):
    if not writers_stopped:
        raise Blocked("WRITERS_NOT_CONFIRMED_STOPPED")
    device = str(uuid.UUID(device))
    if uuid.UUID(device).int == 0:
        raise Blocked("INVALID_DEVICE")
    before = snapshot(path)
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        db.execute("PRAGMA query_only=ON")
        db.execute("PRAGMA trusted_schema=OFF")
        tables = (
            "heartbeat_reviewer_public_key_pin",
            "heartbeat_credential_pin",
            "heartbeat_first_pin_review_usage",
            "heartbeat_schedule_checkpoint",
        )
        markers = db.execute(
            "SELECT heartbeat_reviewer_public_key_seen, heartbeat_credential_pin_seen,"
            " heartbeat_first_pin_review_seen, heartbeat_schedule_seen FROM agent_state"
        ).fetchall()
        if len(markers) != 1:
            raise Blocked("INCONSISTENT_STATE")
        counts = []
        for table in tables:
            rows = db.execute(f"SELECT singleton,device_id FROM {table} LIMIT 2").fetchall()
            if len(rows) > 1 or any(row != (1, device) for row in rows):
                raise Blocked("DEVICE_OR_STATE_MISMATCH")
            counts.append(len(rows))
        if tuple(counts) != markers[0]:
            raise Blocked("INCONSISTENT_STATE")
        for table in ("inventory_latest_state", "inventory_schedule_checkpoint"):
            rows = db.execute(f"SELECT singleton,device_id FROM {table} LIMIT 2").fetchall()
            if len(rows) > 1 or any(row != (1, device) for row in rows):
                raise Blocked("DEVICE_OR_STATE_MISMATCH")
        reviewer, pin, review, history = counts
        if pin != review or (pin and not reviewer):
            raise Blocked("INCONSISTENT_STATE")
        if pin:
            matches = db.execute(
                "SELECT COUNT(*) FROM heartbeat_credential_pin p"
                " JOIN heartbeat_first_pin_review_usage a ON p.singleton=a.singleton"
                " AND p.device_id=a.device_id AND p.credential_epoch_id=a.credential_epoch_id"
                " AND p.cert_sha256_fingerprint=a.cert_sha256_fingerprint"
            ).fetchone()[0]
            if matches != 1:
                raise Blocked("INCONSISTENT_STATE")
    if snapshot(path) != before:
        raise Blocked("STATE_CHANGED")
    return {
        "REVIEWER_ROW": "PRESENT_UNVERIFIED" if reviewer else "ABSENT",
        "CREDENTIAL_PIN_ROW": "PRESENT_UNVERIFIED" if pin else "ABSENT",
        "REVIEW_USAGE_ROW": "PRESENT_UNVERIFIED" if review else "ABSENT",
        "HEARTBEAT_HISTORY": "PRESENT_DO_NOT_RESET" if history else "ABSENT",
    }


def main():
    if sys.platform != "linux" or os.getuid() == 0 or os.geteuid() != os.getuid():
        print("STOP: ORDINARY_LINUX_OWNER_REQUIRED")
        return 2
    if not sys.stdin.isatty() or not sys.stderr.isatty():
        print("STOP: INTERACTIVE_TERMINAL_REQUIRED")
        return 2
    try:
        if input("All writers of the existing SQLite file stopped? Type yes: ") != "yes":
            raise Blocked("WRITERS_NOT_CONFIRMED_STOPPED")
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            path = Path(getpass.getpass("Existing private SQLite absolute path: "))
            device = getpass.getpass("Existing test device UUID: ")
        result = inspect(path, device, True)
    except Blocked as exc:
        print("STOP:", exc)
        return 2
    except (OSError, ValueError, sqlite3.Error, EOFError, KeyboardInterrupt, getpass.GetPassWarning):
        print("STOP: INPUT_OR_SCHEMA_UNAVAILABLE")
        return 2
    for key, value in result.items():
        print(f"{key}={value}")
    print("OBSERVATION_ONLY=NO_SEND_AUTHORIZATION")
    return 0


if __name__ == "__main__":
    sys.exit(main())
