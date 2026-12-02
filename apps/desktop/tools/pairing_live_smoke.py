"""Actual GPUI -> inherited fixed message -> Rust TLS pairing on hosted Linux CI.

No token reaches GPUI or its logs. No native command/path/token is supplied by
the desktop. This parent is the only explicit network actor and runs once.
"""
import json
import os
import re
import stat
import subprocess
import sys
import uuid
from pathlib import Path

from enrollment_interaction_smoke import exercise
from window_smoke import main as smoke

ROOT = Path(__file__).resolve().parents[3]
RUST = ROOT / "apps/agent/target/debug/examples/linux_pairing_synthetic"


def main():
    if (os.environ.get("GITHUB_ACTIONS"), os.environ.get("RUNNER_ENVIRONMENT"),
            os.environ.get("RUNNER_OS"), os.environ.get("LANVERIQ_SYNTHETIC_PF01_PAIRING"),
            os.environ.get("LANVERIQ_SYNTHETIC_PF01_NATIVE")) != (
                "true", "github-hosted", "Linux", "1", "1"):
        raise SystemExit("FAIL: native pairing CI-only gates required")
    if len(sys.argv) != 3 or os.getuid() == 0 or os.geteuid() == 0:
        raise SystemExit("FAIL: invalid synthetic native fixture")
    parent = Path(sys.argv[1])
    ca = Path(sys.argv[2])
    if (not parent.is_absolute() or parent.resolve(strict=True) != parent
            or parent.name != "lanveriq-pf01-pairing" or not parent.is_dir()
            or parent.stat().st_uid != os.getuid()
            or stat.S_IMODE(parent.stat().st_mode) != 0o700
            or list(parent.iterdir())
            or ca != parent.parent / "public-caddy-root.crt"
            or ca.is_symlink() or not ca.is_file()
            or not 0 < ca.stat().st_size <= 16384
            or RUST.is_symlink() or not RUST.is_file()
            or RUST.stat().st_uid != os.getuid() or not os.access(RUST, os.X_OK)):
        raise SystemExit("FAIL: unsafe native pairing fixture")
    token = sys.stdin.buffer.read(45)
    if not re.fullmatch(rb"[A-Za-z0-9_-]{43}\n", token):
        raise SystemExit("FAIL: invalid one-use synthetic input")
    called = False

    def live_reply():
        nonlocal called, token
        if called:
            raise RuntimeError("duplicate native request")
        called = True
        try:
            result = subprocess.run([str(RUST), str(parent), str(ca)], input=token,
                                    capture_output=True, check=False, timeout=30)
        finally:
            token = b""
        if result.returncode:
            raise RuntimeError("Rust pairing not confirmed")
        bundle = parent / "agent"
        receipt = bundle / "pending-device.json"
        if (bundle.is_symlink() or not bundle.is_dir()
                or stat.S_IMODE(bundle.stat().st_mode) != 0o700
                or receipt.is_symlink() or not receipt.is_file()
                or stat.S_IMODE(receipt.stat().st_mode) != 0o600
                or receipt.stat().st_uid != os.getuid()
                or not 0 < receipt.stat().st_size <= 2048):
            raise RuntimeError("private pending receipt not confirmed")
        data = json.loads(receipt.read_bytes())["receipt"]
        if (data.get("schema_version") != 1 or
                data.get("enrollment_state") != "pending_certificate" or
                uuid.UUID(data["device_id"]).version != 7):
            raise RuntimeError("pending identity not confirmed")
        return b"PENDING\n"

    smoke(evidence=False, pairing_fixture=True,
          interaction=lambda *values: exercise(*values,
              request=b"LANVERIQ_SYNTHETIC_PAIRING_V1\n", real_reply=live_reply))
    if not called:
        raise SystemExit("FAIL: native submission did not happen")
    print("PASS: actual native consent triggered exactly one real Rust pairing")


if __name__ == "__main__":
    main()
