"""Fresh native window observing original identity; isolated hosted CI only."""
import json
import os
import re
import stat
import subprocess
import sys
from pathlib import Path

from credential_live_smoke import RUST
from enrollment_interaction_smoke import exercise
from window_smoke import main as smoke


def main():
    gates = ("GITHUB_ACTIONS", "RUNNER_ENVIRONMENT", "RUNNER_OS",
             "LANVERIQ_SYNTHETIC_PF01_PAIRING", "LANVERIQ_SYNTHETIC_PF01_NATIVE")
    if tuple(os.environ.get(k) for k in gates) != ("true", "github-hosted", "Linux", "1", "1"):
        raise SystemExit("FAIL: explicit isolated recovery required")
    if len(sys.argv) != 3 or os.getuid() == 0 or os.geteuid() == 0:
        raise SystemExit("FAIL: invalid recovery fixture")
    parent, ca = map(Path, sys.argv[1:])
    if (not parent.is_absolute() or parent.resolve(strict=True) != parent
            or parent.name != "lanveriq-pf01-pairing" or not parent.is_dir()
            or parent.stat().st_uid != os.getuid()
            or stat.S_IMODE(parent.stat().st_mode) != 0o700
            or ca != parent.parent / "public-caddy-root.crt"
            or ca.is_symlink() or not ca.is_file()
            or not 0 < ca.stat().st_size <= 16384
            or RUST.is_symlink() or not RUST.is_file()
            or RUST.stat().st_uid != os.getuid() or not os.access(RUST, os.X_OK)):
        raise SystemExit("FAIL: unsafe recovery fixture")
    body = sys.stdin.buffer.read(1025)
    if not 0 < len(body) <= 1024:
        raise SystemExit("FAIL: invalid recovery input size")
    data = json.loads(body)
    if set(data) != {"fingerprint"} or not re.fullmatch(r"[0-9a-f]{64}", data["fingerprint"]):
        raise SystemExit("FAIL: independently reviewed fingerprint required")
    called = False
    expected = b"HISTORICAL_ACCEPTANCE\n"

    def live_reply():
        nonlocal called
        if called:
            raise RuntimeError("duplicate recovery request")
        called = True
        result = subprocess.run([str(RUST), str(parent), str(ca), "--status"],
                                input=body, capture_output=True, check=False, timeout=20)
        if result.returncode or result.stdout != expected:
            raise RuntimeError("original historical identity not confirmed")
        return result.stdout

    print("PF01_RESTART_STAGE=synthetic_window", flush=True)
    smoke(evidence=False, credential_fixture="status",
          interaction=lambda *values: exercise(*values,
              request=b"LANVERIQ_SYNTHETIC_STATUS_V1\n",
              real_reply=live_reply, expected_live=expected))
    if not called:
        raise SystemExit("FAIL: no explicit native recovery request")
    print("PASS: restarted native window observed original historical identity without networking", flush=True)
    # Reuse the genuine original identity from the same TLS fixture. The
    # separate ordinary-window lab has no synthetic GPUI parent or network.
    print("PF01_RESTART_STAGE=ordinary_import", flush=True)
    from ordinary_recovery_smoke import run_container
    run_container(parent, data["fingerprint"])


if __name__ == "__main__":
    try:
        main()
    except Exception:
        tb = sys.exc_info()[2]
        location = ("recovery_live_smoke", 0)
        while tb is not None:
            name = Path(tb.tb_frame.f_code.co_filename).stem
            if name in {"recovery_live_smoke", "ordinary_recovery_smoke", "window_smoke", "enrollment_interaction_smoke", "ui_interaction_smoke"}:
                location = (name, tb.tb_lineno)
            tb = tb.tb_next
        print(f"PF01_RESTART_FAILURE={location[0]}:{location[1]}", flush=True)
        raise SystemExit(1) from None
