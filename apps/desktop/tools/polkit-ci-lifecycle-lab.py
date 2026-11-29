#!/usr/bin/python3
"""MVP-11 CI-only authorization transaction fixture, NOT an installer.

Real system D-Bus and polkitd; only SQLite synthetic records can change.
No APT, systemctl, commands from clients, product policy or release authority.
"""
import hashlib
import os
import pathlib
import re
import sqlite3
import subprocess
import sys

import dbus
import dbus.mainloop.glib
import dbus.service
from gi.repository import GLib

BUS = "org.lanveriq.CI.LifecycleLab"
PATH = "/org/lanveriq/CI/LifecycleLab"
PREFIX = "org.lanveriq.ci.lifecycle."
OPS = ("install", "start", "enable", "stop", "disable", "upgrade", "remove")
BASE = pathlib.Path("/run/lanveriq-ci-lifecycle")
DB = BASE / "synthetic.sqlite"
ARTIFACT = BASE / "synthetic-artifact"
NONCE = re.compile(r"[0-9a-f]{32}", re.ASCII)
FIXTURE = b"lanveriq-ci-only synthetic artifact v1\n"
DIGEST = hashlib.sha256(FIXTURE).hexdigest()


def guarded():
    return (os.geteuid() == 0 and
            os.environ.get("LANVERIQ_LIFECYCLE_AUTH_L2") == "disposable-oci-only" and
            pathlib.Path("/.dockerenv").is_file() and
            not pathlib.Path("/run/systemd/system").exists() and
            not pathlib.Path("/usr/bin/lanveriq-agent").exists() and
            pathlib.Path("/mnt/lanveriq-broker-source/polkit-ci-lifecycle-lab.py").is_file())


def initialize():
    # Explicit independent *synthetic* grants created by the CI orchestrator,
    # never by the D-Bus client. The database is private to container root.
    import pwd
    BASE.mkdir(mode=0o700)
    ARTIFACT.write_bytes(FIXTURE)
    ARTIFACT.chmod(0o600)
    uid = pwd.getpwnam("nobody").pw_uid
    with sqlite3.connect(DB) as conn:
        conn.execute("CREATE TABLE grants (nonce TEXT PRIMARY KEY, uid INTEGER NOT NULL, "
                     "operation TEXT NOT NULL, digest TEXT NOT NULL, status TEXT NOT NULL)")
        for i, op in enumerate((*OPS, "install", "install", "install"), 1):
            conn.execute("INSERT INTO grants VALUES (?, ?, ?, ?, 'pending')",
                         (f"{i:032x}", uid, op, DIGEST))
    DB.chmod(0o600)


class LifecycleLab(dbus.service.Object):
    def __init__(self):
        self.bus = dbus.SystemBus()
        self.name = dbus.service.BusName(BUS, self.bus, do_not_queue=True)
        super().__init__(self.name, PATH)
        self.daemon = dbus.Interface(self.bus.get_object(
            "org.freedesktop.DBus", "/org/freedesktop/DBus"),
            "org.freedesktop.DBus")

    def peer(self, sender):
        if not sender or not sender.startswith(":"):
            raise ValueError("missing unique sender")
        uid = int(self.daemon.GetConnectionUnixUser(sender))
        pid = int(self.daemon.GetConnectionUnixProcessID(sender))
        if uid <= 0 or pid <= 0:
            raise ValueError("root or missing peer")
        return uid, pid

    def transact(self, operation, nonce, sender, cancel):
        operation, nonce = str(operation), str(nonce)
        if operation not in OPS or NONCE.fullmatch(nonce) is None:
            return "INVALID"
        try:
            uid, pid = self.peer(sender)
            with sqlite3.connect(DB, timeout=2, isolation_level="IMMEDIATE") as conn:
                conn.execute("BEGIN IMMEDIATE")
                row = conn.execute(
                    "SELECT uid, operation, digest, status FROM grants WHERE nonce=?",
                    (nonce,)).fetchone()
                if row is None or row[:2] != (uid, operation):
                    return "NO_GRANT"
                if row[3] != "pending":
                    return "REPLAY_DENIED"
                if cancel:
                    conn.execute("UPDATE grants SET status='cancelled' WHERE nonce=?", (nonce,))
                    return "CANCELLED"
                # Bind real OS authorization to the actual bus sender.
                result = subprocess.run(
                    ["/usr/bin/pkcheck", "--action-id", PREFIX + operation,
                     "--system-bus-name", sender], env={}, stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    timeout=5, check=False)
                if result.returncode == 1:
                    return "POLKIT_DENIED"
                if result.returncode != 0 or self.peer(sender) != (uid, pid):
                    return "UNVERIFIED"
                if hashlib.sha256(ARTIFACT.read_bytes()).hexdigest() != row[2]:
                    return "ARTIFACT_DENIED"
                # Atomic SQLite state change is the ONLY positive effect.
                # No real installation, boot configuration or service action.
                conn.execute("UPDATE grants SET status='committed' WHERE nonce=?", (nonce,))
                return "SYNTHETIC_COMMITTED"
        except (dbus.DBusException, OSError, ValueError, sqlite3.Error,
                subprocess.TimeoutExpired):
            return "UNVERIFIED"

    @dbus.service.method(BUS, in_signature="ss", out_signature="s", sender_keyword="sender")
    def Execute(self, operation, nonce, sender=None):
        return self.transact(operation, nonce, sender, False)

    @dbus.service.method(BUS, in_signature="ss", out_signature="s", sender_keyword="sender")
    def Cancel(self, operation, nonce, sender=None):
        return self.transact(operation, nonce, sender, True)


def main():
    if not guarded():
        print("NOT_APPROVED: isolated OCI lifecycle fixture only", file=sys.stderr)
        return 2
    os.umask(0o077)
    if sys.argv[1:] == ["init"]:
        initialize()
        return 0
    if sys.argv[1:]:
        return 2
    dbus.mainloop.glib.DBusGMainLoop(set_as_default=True)
    service = LifecycleLab()
    print("SYNTHETIC_LIFECYCLE_READY", flush=True)
    GLib.MainLoop().run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
