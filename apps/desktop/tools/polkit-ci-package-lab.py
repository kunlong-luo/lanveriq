#!/usr/bin/python3
"""MVP-11 test-only fixed APT transaction in disposable networkless OCI.

Separate from the marker-only fixture and permanent-deny ReviewLab.
No release root, GUI IPC, arbitrary commands, live systemd or host installer.
"""
import hashlib
import importlib.util
import os
import pathlib
import pwd
import sqlite3
import subprocess
import sys

import dbus
import dbus.mainloop.glib
from gi.repository import GLib

ROOT = pathlib.Path("/mnt/lanveriq-broker-source")
spec = importlib.util.spec_from_file_location("lifecycle_fixture", ROOT / "polkit-ci-lifecycle-lab.py")
fixture = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fixture)
BASE = pathlib.Path("/run/lanveriq-ci-package")
DB = BASE / "transactions.sqlite"
REPO = pathlib.Path("/mnt/lanveriq-lab")
ANCHOR = pathlib.Path("/mnt/lanveriq-anchor")
NAME = "lanveriq-agent-offline-preview"
VERSION = "0.1.0~dev1"
DEB = REPO / "repo/pool/main/l/lanveriq-agent-offline-preview" / (NAME + "_" + VERSION + "_amd64.deb")
RELEASE = REPO / "repo/dists/lab/InRelease"
BIN = pathlib.Path("/usr/bin/lanveriq-agent")
UNIT = pathlib.Path("/usr/lib/systemd/system/lanveriq-agent.service")
BOOT = pathlib.Path("/etc/systemd/system/multi-user.target.wants/lanveriq-agent.service")
CONFIG = pathlib.Path("/etc/lanveriq-agent/agent.toml")
STATE = pathlib.Path("/var/lib/private/lanveriq-agent/ci-state")
APT = ["/usr/bin/apt-get",
       "-oDir::Etc::sourcelist=/mnt/lanveriq-lab/lab.sources",
       "-oDir::Etc::sourceparts=-", "-oDir::Etc::trusted=/dev/null",
       "-oDir::Etc::trustedparts=-", "-oAcquire::Languages=none",
       "-oAcquire::AllowInsecureRepositories=false",
       "-oAPT::Get::AllowUnauthenticated=false",
       "-oAcquire::Check-Valid-Until=true", "-oAcquire::Check-Date=true",
       "-oAPT::Update::Error-Mode=any", "-oAPT::Sandbox::User=root"]


def safe_scope():
    return (os.geteuid() == 0 and pathlib.Path("/.dockerenv").is_file()
            and os.environ.get("LANVERIQ_CI_PACKAGE_TRANSACTION_L2") == "disposable-oci-only"
            and os.environ.get("LANVERIQ_LIFECYCLE_AUTH_L2") == "disposable-oci-only"
            and not pathlib.Path("/run/systemd/system").exists()
            and all(os.statvfs(p).f_flag & os.ST_RDONLY for p in (ROOT, REPO, ANCHOR)))


def digest(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError("expected regular fixture")
    return hashlib.sha256(path.read_bytes()).hexdigest()


def approved(key):
    value = (ANCHOR / (key + ".sha256")).read_text(encoding="ascii").strip()
    if len(value) != 64 or any(c not in "0123456789abcdef" for c in value):
        raise ValueError("bad CI anchor")
    return value


def package_state():
    result = subprocess.run(
        ["/usr/bin/dpkg-query", "-W", "-f=${Status}|${Version}", NAME],
        text=True, capture_output=True, timeout=5, check=False)
    if result.returncode == 1 and not BIN.exists() and not UNIT.exists():
        return "absent"
    if result.returncode == 0 and result.stdout == "install ok installed|" + VERSION:
        if digest(BIN) == approved("elf") and digest(UNIT) == approved("unit"):
            return "installed"
    raise ValueError("unexpected package state")


def run_apt(*args):
    subprocess.run(APT + list(args), env={"DEBIAN_FRONTEND": "noninteractive",
                                         "PATH": "/usr/sbin:/usr/bin:/sbin:/bin"},
                   stdin=subprocess.DEVNULL, timeout=45, check=True)


def transact_package(operation):
    # All inputs are fixed, root-owned, or separate read-only CI anchors.
    # Never fall back to a local unsigned archive, arbitrary URI or shell.
    if not safe_scope() or BOOT.exists() or BOOT.is_symlink():
        raise ValueError("scope changed")
    if digest(DEB) != approved("deb") or digest(RELEASE) != approved("release"):
        return "ARTIFACT_DENIED"
    before = package_state()
    retained = tuple(digest(p) if p.exists() else None for p in (CONFIG, STATE))
    if operation == "install" and before == "absent":
        run_apt("update")
        run_apt("--no-install-recommends", "-y", "install", NAME + "=" + VERSION)
        expected = "installed"
    elif operation == "remove" and before == "installed":
        run_apt("-y", "remove", NAME)
        expected = "absent"
    else:
        return "STATE_DENIED"
    if (package_state() != expected or BOOT.exists() or BOOT.is_symlink()
            or tuple(digest(p) if p.exists() else None for p in (CONFIG, STATE)) != retained):
        raise ValueError("unexpected package or retained state")
    return "PACKAGE_COMMITTED"


def initialize():
    BASE.mkdir(mode=0o700)
    if package_state() != "absent" or BOOT.exists() or BOOT.is_symlink():
        raise ValueError("not clean")
    uid = pwd.getpwnam("nobody").pw_uid
    with sqlite3.connect(DB) as conn:
        conn.execute("CREATE TABLE grants(nonce TEXT PRIMARY KEY, uid INTEGER NOT NULL, "
                     "operation TEXT NOT NULL, status TEXT NOT NULL)")
        for i, op in enumerate(("install", "install", "remove", "remove", "install", "install", "install"), 1):
            conn.execute("INSERT INTO grants VALUES (?, ?, ?, 'pending')",
                         (f"{i:032x}", uid, op))
    DB.chmod(0o600)


class PackageLab(fixture.LifecycleLab):
    def transact(self, operation, nonce, sender, cancel):
        operation, nonce = str(operation), str(nonce)
        if operation not in ("install", "remove") or fixture.NONCE.fullmatch(nonce) is None:
            return "INVALID"
        try:
            if not safe_scope():
                return "UNVERIFIED"
            uid, pid = self.peer(sender)
            # Reserve the grant durably before any non-atomic OS transaction.
            # A crash or failure cannot cause automatic replay/retry.
            with sqlite3.connect(DB, timeout=2) as conn:
                conn.execute("BEGIN IMMEDIATE")
                row = conn.execute("SELECT uid, operation, status FROM grants WHERE nonce=?",
                                   (nonce,)).fetchone()
                if row is None or row[:2] != (uid, operation):
                    return "NO_GRANT"
                if row[2] != "pending":
                    return "REPLAY_DENIED"
                if cancel:
                    conn.execute("UPDATE grants SET status='cancelled' WHERE nonce=?", (nonce,))
                    return "CANCELLED"
                # An interrupted OS transaction needs manual reconciliation.
                # A fresh grant must not bypass an unresolved prior operation.
                if conn.execute("SELECT 1 FROM grants WHERE status='executing' LIMIT 1").fetchone():
                    return "RECOVERY_REQUIRED"
                result = subprocess.run(
                    ["/usr/bin/pkcheck", "--action-id", fixture.PREFIX + operation,
                     "--system-bus-name", sender], env={}, stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    timeout=5, check=False)
                if result.returncode == 1:
                    return "POLKIT_DENIED"
                if result.returncode != 0 or self.peer(sender) != (uid, pid):
                    return "UNVERIFIED"
                conn.execute("UPDATE grants SET status='executing' WHERE nonce=?", (nonce,))
            outcome = "UNVERIFIED"
            try:
                outcome = transact_package(operation)
            except (OSError, ValueError, subprocess.SubprocessError) as exc:
                print(f"CI package transaction failed: {type(exc).__name__}", flush=True)
            with sqlite3.connect(DB, timeout=2) as conn:
                conn.execute("UPDATE grants SET status=? WHERE nonce=? AND status='executing'",
                             ("committed" if outcome == "PACKAGE_COMMITTED" else "failed", nonce))
            return outcome
        except (dbus.DBusException, OSError, ValueError, sqlite3.Error,
                subprocess.SubprocessError):
            return "UNVERIFIED"


def main():
    if not safe_scope():
        return 2
    os.umask(0o077)
    if sys.argv[1:] == ["init"]:
        initialize()
        return 0
    if sys.argv[1:]:
        return 2
    dbus.mainloop.glib.DBusGMainLoop(set_as_default=True)
    service = PackageLab()
    print("CI_PACKAGE_LIFECYCLE_READY", flush=True)
    GLib.MainLoop().run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
