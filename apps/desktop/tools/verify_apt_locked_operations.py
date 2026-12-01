#!/usr/bin/env python3
"""Read-only APT v3 pre-dpkg guard for the existing disposable OCI fixture.

Not an installer, policy, or host lock manager. APT owns the native lock.
No user path, action, or authority input enters from a product interface.
"""
import hashlib
import os
from pathlib import Path
import re
import stat
import sys
import unittest

OLD = "0.1.0~dev0"
NEW = "0.1.0~dev1"
PACKAGES = {"lanveriq-agent", "lanveriq-agent-offline-preview"}
LIMIT = 1024 * 1024
LOCK = Path("/var/lib/dpkg/lock-frontend")
LAB = Path("/mnt/lanveriq-lab/repo")


def require(condition):
    if not condition:
        raise ValueError("unverified native APT transaction")


def operations(payload, action, package):
    """Return the sole archive path or None for a fixed removal."""
    require(package in PACKAGES)
    require(action in {"install", "upgrade", "remove"})
    require(len(payload) <= LIMIT and payload.startswith("VERSION 3\n"))
    config, sep, body = payload.partition("\n\n")
    require(sep and all("=" in line for line in config.splitlines()[1:]))
    require(body.endswith("\n"))
    rows = [line.split() for line in body.splitlines()]
    old = ["-", "-", "none"] if action == "install" else [
        OLD if action == "upgrade" else NEW, "amd64", "none",
    ]
    if action == "remove":
        require(rows == [[package, *old, ">", "-", "-", "none", "**REMOVE**"]])
        return None
    new = [OLD if action == "install" else NEW, "amd64", "none"]
    prefix = [package, *old, "<", *new]
    require(len(rows) == 2 and len(rows[0]) == 9)
    require(rows[0][:-1] == prefix and rows[1] == [*prefix, "**CONFIGURE**"])
    require(rows[0][-1].startswith("/"))
    return rows[0][-1]


def frontend_owner():
    # Confirm the kernel POSIX write lock belongs to this hook's actual
    # apt-get ancestor, rather than trusting an environment marker alone.
    info = LOCK.lstat()
    require(stat.S_ISREG(info.st_mode) and info.st_uid == 0)
    key = (os.major(info.st_dev), os.minor(info.st_dev), info.st_ino)
    owners = []
    for line in Path("/proc/locks").read_text().splitlines():
        fields = line.split()
        if len(fields) != 8 or fields[1:4] != ["POSIX", "ADVISORY", "WRITE"]:
            continue
        major, minor, inode = fields[5].split(":")
        if (int(major, 16), int(minor, 16), int(inode)) == key:
            require(fields[6:] == ["0", "EOF"])
            owners.append(int(fields[4]))
    require(len(owners) == 1)
    pid = os.getppid()
    for _ in range(8):
        require(pid > 1)
        if pid == owners[0]:
            require(os.readlink(f"/proc/{pid}/exe") == "/usr/bin/apt-get")
            return
        tail = Path(f"/proc/{pid}/stat").read_text().rsplit(") ", 1)[1]
        pid = int(tail.split()[1])
    raise ValueError("native APT frontend lock owner is not an ancestor")


def archive_matches(path, package, version, expected):
    require(re.fullmatch("[a-f0-9]{64}", expected))
    name = f"{package}_{version}_amd64.deb"
    resolved = Path(path).resolve(strict=True)
    require(resolved in {
        LAB / "pool/main/l" / package / name,
        Path("/var/cache/apt/archives") / name,
    })
    info = resolved.lstat()
    require(stat.S_ISREG(info.st_mode) and 0 < info.st_size <= 128 * 1024 * 1024)
    with resolved.open("rb") as stream:
        actual = hashlib.file_digest(stream, "sha256").hexdigest()
    require(actual == expected)


def main():
    require(os.environ.get("LANVERIQ_LOCKED_APT_REVIEW") == "disposable-only")
    require(os.getresuid() == (0, 0, 0) and Path("/.dockerenv").is_file())
    require(not Path("/run/systemd/system").exists())
    require(Path("/proc/1/comm").read_text().strip() != "systemd")
    mounts = [line.split() for line in Path("/proc/self/mountinfo").read_text().splitlines()]
    for path in ("/mnt/lanveriq-lab", "/mnt/lanveriq-anchor",
                 "/mnt/lanveriq-broker-source", "/mnt/rust-broker-test"):
        require(any(row[4] == path and "ro" in row[5].split(",") for row in mounts))
    require(os.environ.get("APT_HOOK_INFO_FD") == "0")
    require(os.environ.get("DPKG_FRONTEND_LOCKED") == "true")
    frontend_owner()
    action = os.environ["LANVERIQ_LOCKED_APT_ACTION"]
    package = os.environ["LANVERIQ_LOCKED_APT_PACKAGE"]
    payload = sys.stdin.buffer.read(LIMIT + 1).decode("utf-8", errors="strict")
    archive = operations(payload, action, package)
    if archive is not None:
        archive_matches(archive, package, OLD if action == "install" else NEW,
                        os.environ["LANVERIQ_LOCKED_APT_ARCHIVE"])
    frontend_owner()
    print("PASS: native APT locked operation reviewed", flush=True)


class OperationTests(unittest.TestCase):
    def test_exact_and_adversarial_rows(self):
        package = "lanveriq-agent"
        head = "VERSION 3\nAPT::Get::Assume-Yes=1\n\n"
        prefix = f"{package} - - none < {OLD} amd64 none"
        good = head + prefix + " /archive.deb\n" + prefix + " **CONFIGURE**\n"
        self.assertEqual(operations(good, "install", package), "/archive.deb")
        upgrade = good.replace("- - none <", f"{OLD} amd64 none <").replace(
            f"< {OLD}", f"< {NEW}")
        self.assertEqual(operations(upgrade, "upgrade", package), "/archive.deb")
        remove = head + f"{package} {NEW} amd64 none > - - none **REMOVE**\n"
        self.assertIsNone(operations(remove, "remove", package))
        for bad in (good.replace("VERSION 3", "VERSION 2"),
                    good.replace("amd64", "arm64"), good.replace(package, "other"),
                    good.replace(OLD, NEW), good + prefix + " **CONFIGURE**\n",
                    good.replace("**CONFIGURE**", "**REMOVE**"),
                    good.replace("/archive.deb", "relative.deb")):
            with self.assertRaises(ValueError):
                operations(bad, "install", package)
        with self.assertRaises(ValueError):
            operations(remove.replace(NEW, OLD), "remove", package)


if __name__ == "__main__":
    if sys.argv[1:] == ["--self-test"]:
        unittest.main(argv=[sys.argv[0]])
    elif not sys.argv[1:]:
        try:
            main()
        except (OSError, ValueError, KeyError, IndexError):
            sys.exit("REFUSED: native APT locked operation unverified")
    else:
        sys.exit("REFUSED: unexpected arguments")
