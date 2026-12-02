"""CI-only explicit native import or activation; no private material enters GPUI."""
import json
import os
import re
import stat
import subprocess
import sys
from pathlib import Path

from enrollment_interaction_smoke import exercise
from window_smoke import main as smoke

ROOT = Path(__file__).resolve().parents[3]
RUST = ROOT / "apps/agent/target/debug/examples/linux_pairing_synthetic"
ACTIONS = {
    "import": ("--import-leaf", b"LANVERIQ_SYNTHETIC_IMPORT_V1\n", b"IMPORTED\n",
               b"PASS: reviewed public leaf verified without networking",
               "PASS: actual native consent triggered reviewed Rust leaf import"),
    "activate": ("--activate", b"LANVERIQ_SYNTHETIC_ACTIVATE_V1\n", b"ACCEPTED\n",
                 b"PASS: Rust exact activation accepted and durably recorded",
                 "PASS: actual native consent triggered durable Rust activation"),
}


def main():
    if (os.environ.get("GITHUB_ACTIONS"), os.environ.get("RUNNER_ENVIRONMENT"),
            os.environ.get("RUNNER_OS"), os.environ.get("LANVERIQ_SYNTHETIC_PF01_PAIRING"),
            os.environ.get("LANVERIQ_SYNTHETIC_PF01_NATIVE")) != (
                "true", "github-hosted", "Linux", "1", "1"):
        raise SystemExit("FAIL: isolated native credential gates required")
    if len(sys.argv) != 4 or os.getuid() == 0 or os.geteuid() == 0:
        raise SystemExit("FAIL: invalid synthetic credential fixture")
    parent, ca = map(Path, sys.argv[1:3])
    action = sys.argv[3]
    if action not in ACTIONS:
        raise SystemExit("FAIL: unsupported fixed action")
    if (not parent.is_absolute() or parent.resolve(strict=True) != parent
            or parent.name != "lanveriq-pf01-pairing" or not parent.is_dir()
            or parent.stat().st_uid != os.getuid()
            or stat.S_IMODE(parent.stat().st_mode) != 0o700
            or ca != parent.parent / "public-caddy-root.crt"
            or ca.is_symlink() or not ca.is_file()
            or not 0 < ca.stat().st_size <= 16384
            or RUST.is_symlink() or not RUST.is_file()
            or RUST.stat().st_uid != os.getuid() or not os.access(RUST, os.X_OK)):
        raise SystemExit("FAIL: unsafe native credential fixture")
    bundle = parent / "agent"
    if (bundle.is_symlink() or not bundle.is_dir()
            or bundle.stat().st_uid != os.getuid()
            or stat.S_IMODE(bundle.stat().st_mode) != 0o700):
        raise SystemExit("FAIL: private original bundle required")
    body = sys.stdin.buffer.read(32769)
    if not 0 < len(body) <= 32768:
        raise SystemExit("FAIL: invalid public material bounds")
    data = json.loads(body)
    if (set(data) != ({"fingerprint", "pem"} if action == "import" else {"fingerprint"})
            or not re.fullmatch(r"[0-9a-f]{64}", data["fingerprint"])):
        raise SystemExit("FAIL: invalid bounded credential material")
    if action == "import" and (not isinstance(data["pem"], str)
                               or "PRIVATE KEY" in data["pem"] or len(data["pem"]) > 16384):
        raise SystemExit("FAIL: only bounded public PEM allowed")
    del data
    mode, request, reply, rust_marker, marker = ACTIONS[action]
    called = False

    def live_reply():
        nonlocal called, body
        if called:
            raise RuntimeError("duplicate native credential request")
        called = True
        try:
            result = subprocess.run([str(RUST), str(parent), str(ca), mode], input=body,
                                    capture_output=True, check=False, timeout=30)
        finally:
            body = b""
        if result.returncode or result.stdout != rust_marker + b"\n":
            raise RuntimeError("Rust credential operation not confirmed")
        return reply

    smoke(evidence=False, credential_fixture=action,
          interaction=lambda *values: exercise(*values, request=request, real_reply=live_reply,
                                               expected_live=reply))
    if not called:
        raise SystemExit("FAIL: native action did not happen")
    print(marker, flush=True)


if __name__ == "__main__":
    main()
