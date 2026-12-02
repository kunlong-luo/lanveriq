"""One continuous GPUI window, three explicit consent actions, disposable CI only.

The authenticated Web registration fixture supplies token and reviewed public
material through this trusted parent's bounded stdin. The disposable native
input receives the token via X11 typing and returns it once on an anonymous
pipe; reviewed trust and certificate paths remain outside GPUI.
"""
import json
import os
import re
import stat
import subprocess
import sys
from pathlib import Path

from credential_live_smoke import ACTIONS, RUST
from enrollment_interaction_smoke import exercise
from window_smoke import main as smoke


def main():
    gates = ("GITHUB_ACTIONS", "RUNNER_ENVIRONMENT", "RUNNER_OS",
             "LANVERIQ_SYNTHETIC_PF01_PAIRING", "LANVERIQ_SYNTHETIC_PF01_NATIVE",
             "LANVERIQ_SYNTHETIC_PF01_BROWSER", "LANVERIQ_SYNTHETIC_PF01_LIFECYCLE")
    if tuple(os.environ.get(k) for k in gates) != ("true", "github-hosted", "Linux", "1", "1", "1", "1"):
        raise SystemExit("FAIL: explicit disposable continuous lifecycle required")
    if len(sys.argv) != 3 or os.getuid() == 0 or os.geteuid() == 0:
        raise SystemExit("FAIL: invalid lifecycle arguments")
    parent, ca = map(Path, sys.argv[1:])
    if (not parent.is_absolute() or parent.resolve(strict=True) != parent
            or parent.name != "lanveriq-pf01-pairing" or not parent.is_dir()
            or parent.stat().st_uid != os.getuid()
            or stat.S_IMODE(parent.stat().st_mode) != 0o700 or list(parent.iterdir())
            or ca != parent.parent / "public-caddy-root.crt"
            or ca.is_symlink() or not ca.is_file()
            or not 0 < ca.stat().st_size <= 16384
            or RUST.is_symlink() or not RUST.is_file()
            or RUST.stat().st_uid != os.getuid() or not os.access(RUST, os.X_OK)):
        raise SystemExit("FAIL: unsafe lifecycle fixture")
    status_dir = parent.parent / "pf01-native-status"
    if (status_dir.resolve(strict=True) != status_dir
            or not status_dir.is_dir() or status_dir.stat().st_uid != os.getuid()
            or stat.S_IMODE(status_dir.stat().st_mode) != 0o700
            or list(status_dir.iterdir())):
        raise SystemExit("FAIL: unsafe private status channel")
    completed = []

    def publish_status(action, reply):
        # The only contents are these three exact public status strings.
        # Keep stdout/stderr independent of machine-readable evidence.
        expected = {"pair": b"PENDING\n", "import": b"IMPORTED\n", "activate": b"ACCEPTED\n"}
        if expected.get(action) != reply:
            raise RuntimeError("invalid stage status")
        stage = status_dir / (action + ".staging")
        target = status_dir / action
        fd = os.open(stage, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "wb") as out:
            out.write(reply)
            out.flush()
            os.fsync(out.fileno())
        # Rename within a private single-writer fixture, with target absence
        # checked first. No marker may be reused across stages or runs.
        if target.exists() or target.is_symlink():
            raise RuntimeError("duplicate stage status")
        os.rename(stage, target)
        directory = os.open(status_dir, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)

    def read_input(action):
        raw = sys.stdin.buffer.readline(32769)
        if not 0 < len(raw) <= 32768 or not raw.endswith(b"\n"):
            raise RuntimeError("missing bounded lifecycle input")
        data = json.loads(raw)
        if action == "pair":
            if set(data) != {"token"} or not re.fullmatch(r"[A-Za-z0-9_-]{43}", data["token"]):
                raise RuntimeError("invalid synthetic pairing material")
            return (data["token"] + "\n").encode()
        if (set(data) != ({"fingerprint", "pem"} if action == "import" else {"fingerprint"})
                or not re.fullmatch(r"[0-9a-f]{64}", data["fingerprint"])):
            raise RuntimeError("invalid reviewed material")
        if action == "import" and (not isinstance(data["pem"], str)
                                   or "PRIVATE KEY" in data["pem"] or len(data["pem"]) > 16384):
            raise RuntimeError("only bounded public leaf accepted")
        return json.dumps(data).encode()

    def interaction(*values):
        for action in ("pair", "import", "activate"):
            body = read_input(action)
            if action == "pair":
                mode, request, reply = None, b"LANVERIQ_SYNTHETIC_INPUT_PAIRING_V1\n" + body, b"PENDING\n"
                marker = b"PASS: pending receipt saved with owner-private CSR bundle"
            else:
                mode, request, reply, marker, _ = ACTIONS[action]
            called = False

            def live_reply():
                nonlocal called, body
                if called:
                    raise RuntimeError("duplicate continuous native action")
                called = True
                cmd = [str(RUST), str(parent), str(ca)] + ([mode] if mode else [])
                try:
                    result = subprocess.run(cmd, input=body, capture_output=True,
                                            check=False, timeout=30)
                finally:
                    body = b""
                if result.returncode or result.stdout != marker + b"\n":
                    raise RuntimeError("actual Rust operation unconfirmed")
                return reply

            exercise(*values, request=request, real_reply=live_reply, expected_live=reply,
                     retain_session=True, resume_session=action != "pair",
                     pairing_token=body[:-1] if action == "pair" else None)
            if not called:
                raise RuntimeError("missing explicit action")
            completed.append(action)
            publish_status(action, reply)
        # Closing the parent input to GPUI after the final confirmed action is
        # safe; the view can only show historical acceptance, never send again.
        app = values[0]
        app.stdin.close()

    smoke(evidence=False, credential_fixture="input-lifecycle", interaction=interaction)
    if completed != ["pair", "import", "activate"]:
        raise SystemExit("FAIL: incomplete native lifecycle")


if __name__ == "__main__":
    main()
