"""Disposable PF-01 real HTTP/TLS probe. No SQL fixture identities or CA secrets in output."""
import atexit
import hashlib
import json
import os
import re
import signal
import time
import stat
import subprocess
import sys
import uuid
from pathlib import Path

if (os.environ.get("GITHUB_ACTIONS"), os.environ.get("RUNNER_ENVIRONMENT"),
        os.environ.get("LANVERIQ_SYNTHETIC_PF01_PAIRING")) != ("true", "github-hosted", "1"):
    raise SystemExit("FAIL: isolated pairing gate required")
if not __debug__:
    raise SystemExit("FAIL: pairing assertions must remain enabled")
os.umask(0o077)
tmp, db, ca, rust = sys.argv[1:]
root = Path(tmp).resolve()
if not root.is_dir() or stat.S_IMODE(root.stat().st_mode) != 0o700:
    raise SystemExit("FAIL: private fixture required")
password = os.fdopen(3).read().strip()
if not re.fullmatch(r"[0-9a-f]{48}", password):
    raise SystemExit("FAIL: synthetic password format")
console = "console.lanveriq.internal"
enroll = "enroll.lanveriq.internal"
agent = "agent.lanveriq.internal"
cookies = root / "pairing-cookies"
cookies.touch(mode=0o600)
csrf_file = root / "pairing-csrf.curlrc"
headers = root / "pairing-response.headers"
body_file = root / "pairing-response.json"


def http(host, path, expected, payload=None, csrf=False, login=False, cert=None,
         extra=()):
    cmd = ["curl", "--silent", "--show-error", "--noproxy", "*", "--http1.1",
           "--max-time", "15", "--tlsv1.3", "--tls-max", "1.3",
           "--cacert", ca, "--resolve", f"{host}:443:127.0.0.1",
           "-D", str(headers), "-o", str(body_file), "-w", "%{http_code}"]
    if host == console:
        cmd += ["--cookie", str(cookies), "--cookie-jar", str(cookies)]
    if csrf:
        cmd += ["--config", str(csrf_file), "-H", f"Origin: https://{console}",
                "-H", "Sec-Fetch-Site: same-origin"]
    if cert:
        cmd += ["--cert", str(cert[0]), "--key", str(cert[1])]
    if payload is not None:
        cmd += ["-H", "Content-Type: " + ("application/x-www-form-urlencoded" if login
                else "application/json"), "--data-binary", "@-"]
        raw = payload.encode() if login else json.dumps(payload).encode()
    else:
        raw = None
    result = subprocess.run(cmd + list(extra) + [f"https://{host}{path}"],
                            input=raw, capture_output=True, check=False)
    if result.returncode or result.stdout.decode() != str(expected):
        raise SystemExit(f"FAIL: {path.split('/')[-1]} expected {expected}, got "
                         f"{result.stdout.decode(errors='replace')[:3]}")
    if expected in (200, 201, 202):
        if "no-store" not in headers.read_text().lower():
            raise SystemExit("FAIL: response must be no-store")
        return json.loads(body_file.read_bytes())
    return None


def csrf():
    value = http(console, "/api/v1/auth/csrf", 200)["csrfToken"]
    if not re.fullmatch(r"[A-Za-z0-9_+/=-]{8,4096}", value):
        raise SystemExit("FAIL: invalid CSRF")
    csrf_file.write_text('header = "X-CSRF-TOKEN: ' + value + '"\n')


def sql(query):
    result = subprocess.run(["docker", "exec", db, "psql", "-U", "lanveriq",
                             "-d", "lanveriq", "-XAtq", "-v", "ON_ERROR_STOP=1",
                             "-c", query], capture_output=True, check=False)
    if result.returncode:
        raise SystemExit("FAIL: read-only PostgreSQL assertion")
    return result.stdout.decode().strip()


def public_openssl(*args):
    result = subprocess.run(["/usr/bin/openssl", *map(str, args)],
                            capture_output=True, check=False, timeout=10)
    if result.returncode or len(result.stdout) > 32768:
        raise ValueError("public certificate validation failed")
    return result.stdout


def leaf_fingerprint(source):
    return hashlib.sha256(public_openssl("x509", "-in", source, "-outform", "DER")).hexdigest()


def rust_leaf(mode, source, expected, success):
    body = {"fingerprint": expected}
    if source is not None:
        body["pem"] = source.read_text()
    result = subprocess.run([rust, str(parent), ca, mode],
                            input=json.dumps(body).encode(),
                            capture_output=True, check=False, timeout=20)
    if success:
        assert result.returncode == 0
        assert b"PASS: reviewed public leaf verified without networking" in result.stdout
    else:
        assert result.returncode != 0


http(console, "/api/v1/enrollments/selection", 401)
browser_mode = os.environ.get("LANVERIQ_SYNTHETIC_PF01_BROWSER", "0")
if browser_mode not in ("0", "1"):
    raise SystemExit("FAIL: invalid browser pairing mode")
browser = None
if browser_mode == "1":
    from pf01_browser_fixture import BrowserEnrollment
    browser = BrowserEnrollment(password)
    selection = browser.selection()
else:
    csrf()
    http(console, "/api/v1/auth/login", 204, "username=synthetic-owner&password=" + password,
         csrf=True, login=True)
    csrf()
    assert http(console, "/api/v1/auth/session", 200)["login"] == "synthetic-owner"
    selection = http(console, "/api/v1/enrollments/selection", 200)
del password
assert not selection["pending"]
groups = [g for g in selection["groups"] if g["name"] == "SyntheticQA"]
assert len(groups) == 1
group = str(uuid.UUID(groups[0]["id"]))
assert sql("SELECT count(*) FROM devices") == "0"
receipt = (browser.issue(group) if browser else
           http(console, "/api/v1/enrollments", 201, {"group_id": group}, csrf=True))
assert receipt["policy_notice_version"] == 1 and receipt["expires_in_seconds"] == 300
token = receipt["token"]
assert re.fullmatch(r"[A-Za-z0-9_-]{43}", token)
parent = root / "lanveriq-pf01-pairing"
parent.mkdir(mode=0o700)

# Exercise the actual Rust process boundary before any identity is prepared.
# Only dummy input is used here, never the issued token in files or argv.
dummy_frame = b"A" * 43 + b"\n"
with (root / "pf01-invalid-input").open("w+b") as bad_input:
    bad_input.write(dummy_frame)
    bad_input.seek(0)
    invalid_channel = subprocess.run([rust, str(parent), ca], stdin=bad_input,
                                     capture_output=True, check=False, timeout=10)
    assert invalid_channel.returncode != 0 and not invalid_channel.stdout
(root / "pf01-invalid-input").unlink()
invalid_output = subprocess.run([rust, str(parent), ca], input=dummy_frame,
                                stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                                check=False, timeout=10)
assert invalid_output.returncode != 0
alternate_ca = root / "pf01-alternate-root.crt"
alternate_ca.symlink_to(Path(ca))
try:
    invalid_trust = subprocess.run([rust, str(parent), str(alternate_ca)],
                                   input=dummy_frame, capture_output=True,
                                   check=False, timeout=10)
    assert invalid_trust.returncode != 0 and not invalid_trust.stdout
finally:
    alternate_ca.unlink()
noncanonical = subprocess.run([rust, str(parent), ca], input=b"A" * 42 + b"B\n",
                              capture_output=True, check=False, timeout=10)
assert noncanonical.returncode != 0 and not noncanonical.stdout
assert not (parent / "agent").exists()
assert sql("SELECT count(*) FROM devices") == "0"
assert sql("SELECT count(*) FROM enrollment_tokens WHERE consumed_at IS NOT NULL") == "0"
print("PASS: Rust rejects file input, non-pipe output, alternate trust and noncanonical token before identity preparation")


def rust_status(fingerprint, expected):
    result = subprocess.run([rust, str(parent), ca, "--status"],
                            input=json.dumps({"fingerprint": fingerprint}).encode(),
                            capture_output=True, check=False, timeout=20)
    assert result.returncode == 0 and result.stdout == expected + b"\n"


rust_status(None, b"NOT_PREPARED")
native_mode = os.environ.get("LANVERIQ_SYNTHETIC_PF01_NATIVE", "0")
if native_mode not in ("0", "1"):
    raise SystemExit("FAIL: invalid native pairing mode")
lifecycle_mode = os.environ.get("LANVERIQ_SYNTHETIC_PF01_LIFECYCLE", "0")
if lifecycle_mode not in ("0", "1") or (
        lifecycle_mode == "1" and (native_mode != "1" or browser_mode != "1")):
    raise SystemExit("FAIL: continuous native fixture requires both GUI modes")
continuous = None
status_dir = root / "pf01-native-status"


def stop_continuous():
    if continuous is not None:
        # The leader may already have exited while children still remain.
        # Signal only the dedicated session group created below, not the host.
        try:
            os.killpg(continuous.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        try:
            continuous.wait(timeout=5)
        except subprocess.TimeoutExpired:
            pass
        try:
            os.killpg(continuous.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        continuous.wait(timeout=5)
        continuous.stdin.close()



def continuous_step(body, expected):
    # Fixed-order control messages travel only between disposable fixture
    # parents. The synthetic token is typed into GPUI by the X11 fixture;
    # reviewed PEM, fingerprints and trust paths stay parent-owned.
    assert continuous is not None and continuous.poll() is None
    raw = json.dumps(body, separators=(",", ":")).encode() + b"\n"
    assert len(raw) <= 32768
    continuous.stdin.write(raw)
    continuous.stdin.flush()
    # Shell/X11/DBus output is not a machine response. Only a separately
    # published fixed marker in the private fixture root is accepted.
    stage = {b"PENDING\n": "pair", b"IMPORTED\n": "import", b"ACCEPTED\n": "activate"}[expected]
    path = status_dir / stage
    deadline = time.monotonic() + 150
    while time.monotonic() < deadline:
        try:
            meta = path.lstat()
        except FileNotFoundError:
            if continuous.poll() is not None:
                raise SystemExit("FAIL: continuous native action exited before marker: " + stage)
            time.sleep(0.1)
            continue
        if (not stat.S_ISREG(meta.st_mode) or stat.S_IMODE(meta.st_mode) != 0o600
                or meta.st_uid != os.getuid() or meta.st_nlink != 1
                or meta.st_size != len(expected)):
            raise SystemExit("FAIL: unsafe continuous native marker: " + stage)
        with path.open("rb") as marker:
            received = marker.read(32)
        if received != expected:
            raise SystemExit("FAIL: unexpected continuous native marker: " + stage)
        return
    raise SystemExit("FAIL: continuous native action timed out: " + stage)


if lifecycle_mode == "1":
    status_dir.mkdir(mode=0o700)
    repo = Path(__file__).resolve().parents[3]
    helper = repo / "apps/desktop/tools/lifecycle_live_smoke.py"
    cmd = ["/usr/bin/xvfb-run", "-a", "-s", "-screen 0 1280x800x24 -nolisten tcp",
           "/usr/bin/dbus-run-session", "--", "/usr/bin/python3", str(helper),
           str(parent), ca]
    continuous = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                  stderr=subprocess.DEVNULL, start_new_session=True)
    atexit.register(stop_continuous)
    continuous_step({"token": token}, b"PENDING\n")
elif native_mode == "1":
    repo = Path(__file__).resolve().parents[3]
    helper = repo / "apps/desktop/tools/pairing_live_smoke.py"
    cmd = ["/usr/bin/xvfb-run", "-a", "-s", "-screen 0 1280x800x24 -nolisten tcp",
           "/usr/bin/dbus-run-session", "--", "/usr/bin/python3", str(helper),
           str(parent), ca]
    result = subprocess.run(cmd, input=(token + "\n").encode(),
                            capture_output=True, check=False, timeout=150)
    if result.returncode or b"PASS: actual native consent triggered exactly one real Rust pairing" not in result.stdout:
        raise SystemExit("FAIL: native consent/real Rust pairing receipt")
else:
    result = subprocess.run([rust, str(parent), ca], input=(token + "\n").encode(),
                            capture_output=True, check=False, timeout=30)
    if result.returncode:
        raise SystemExit("FAIL: real Rust pairing submission/receipt")
if native_mode == "1":
    print("PASS: actual native consent triggered exactly one real Rust pairing", flush=True)
bundle = parent / "agent"
key = bundle / "device-p256-private.pem"
csr = bundle / "device-p256-request.pem"
pending = bundle / "pending-device.json"
assert all(stat.S_IMODE(p.stat().st_mode) == 0o600 for p in (key, csr, pending))
identity = json.loads(pending.read_bytes())["receipt"]
device = str(uuid.UUID(identity["device_id"]))
assert uuid.UUID(device).version == 7 and identity["enrollment_state"] == "pending_certificate"
# A fresh process must reopen the exact persisted pending record, never
# create a replacement key or perform an implicit second registration.
before_key = hashlib.sha256(key.read_bytes()).digest()
before_pending = pending.read_bytes()
rust_status(None, b"AWAITING_REVIEW")
reopened = subprocess.run([rust, str(parent), ca, "--inspect"], stdin=subprocess.DEVNULL,
                          capture_output=True, check=False, timeout=20)
assert reopened.returncode == 0
assert b"PASS: original pending identity reopened without networking" in reopened.stdout
assert hashlib.sha256(key.read_bytes()).digest() == before_key and pending.read_bytes() == before_pending
print("PASS: fresh Rust process reopens original private pending identity")
assert sql("SELECT count(*) FROM devices") == "1"
assert sql(f"SELECT enrollment_state FROM devices WHERE id='{device}'") == "pending_certificate"
assert sql("SELECT count(*) FROM device_credentials") == "0"
payload = {"schema_version": 1, "token": token, "agent_version": "0.1.0",
           "os": {"family": "linux", "arch": "x86_64"}, "capabilities": {},
           "csr_pem": csr.read_text(), "policy_notice_version": 1}
http(enroll, "/api/v1/devices/enroll", 403, payload)
http(enroll, "/api/v1/devices/enroll", 400, dict(payload, policy_notice_version=2))
# Flip an unused base64url pad bit without changing the decoded secret.
# The server must reject the alternate representation, not normalize it.
alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"
last = alphabet.index(token[-1])
assert last % 4 == 0
http(enroll, "/api/v1/devices/enroll", 400,
     dict(payload, token=token[:-1] + alphabet[last + 1]))
assert sql("SELECT count(*) FROM enrollment_tokens WHERE consumed_at IS NOT NULL") == "1"
http(console, "/api/v1/devices/enroll", 403, payload)
assert sql("SELECT count(*) FROM devices") == "1"
del payload, token, receipt
selection = browser.selection() if browser else http(console, "/api/v1/enrollments/selection", 200)
assert any(p["deviceId"] == device and p["groupId"] == group for p in selection["pending"])
review = (browser.review(device) if browser else
          http(console, f"/api/v1/devices/{device}/enrollment-csr", 200))
assert review["deviceId"] == device and review["groupId"] == group
assert review["publicPem"] == csr.read_text()
assert re.fullmatch(r"[0-9a-f]{64}", review["csrSha256"])
print("PASS: real admin issue -> Rust TLS CSR -> one pending PG18 identity; replay denied")
# The synthetic offline signer operates on the exact administrator-reviewed
# public CSR. Private issuer material is never sent to Spring or the browser.
extensions = bundle / "client.ext"
extensions.write_text("basicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature\n"
                      "extendedKeyUsage=clientAuth\nsubjectAltName=URI:urn:uuid:" + device + "\n")
signer_leaf = root / "offline-reviewed-leaf.crt"
leaf = bundle / "client-leaf.pem"
pki = root / "pki"
signed = subprocess.run(["openssl", "x509", "-req", "-in", str(csr),
                         "-CA", str(pki / "approved-client-ca.crt"),
                         "-CAkey", str(pki / "approved-client-ca.key"),
                         "-set_serial", "0x" + os.urandom(16).hex(), "-out", str(signer_leaf),
                         "-days", "1", "-sha256", "-extfile", str(extensions)],
                        capture_output=True, check=False)
assert signed.returncode == 0
activation = {"schema_version": 1, "device_id": device, "agent_version": "0.1.0",
              "request_id": str(uuid.uuid4())}
activation_path = f"/api/v1/devices/{device}/activate"
http(agent, activation_path, 403, activation, cert=(signer_leaf, key))
cert_path = f"/api/v1/devices/{device}/client-certificates"
wrong = "0" * 64 if review["csrSha256"] != "0" * 64 else "1" * 64
if browser:
    browser.reject_wrong_digest(device, wrong, signer_leaf.read_text())
else:
    http(console, cert_path, 404, {"csr_sha256": wrong, "certificate_chain_pem": signer_leaf.read_text()},
         csrf=True)
assert sql("SELECT count(*) FROM device_credentials") == "0"
registered = (browser.register(device, signer_leaf.read_text()) if browser else
              http(console, cert_path, 201, {"csr_sha256": review["csrSha256"],
                                            "certificate_chain_pem": signer_leaf.read_text()}, csrf=True))
assert registered["deviceId"] == device
fingerprint = registered["fingerprint"]
wrong_fp = "0" * 64 if fingerprint != "0" * 64 else "1" * 64
rust_leaf("--import-leaf", signer_leaf, wrong_fp, False)
assert not leaf.exists()
other = pki / "agent.crt"
rust_leaf("--import-leaf", other, leaf_fingerprint(other), False)
assert not leaf.exists()
# A valid independently signed leaf for the same key but a different issuer
# cannot pass even if its caller supplies its own correct fingerprint.
wrong_issuer_leaf = root / "wrong-issuer-reviewed-leaf.crt"
wrong_signed = subprocess.run(["openssl", "x509", "-req", "-in", str(csr),
                               "-CA", str(pki / "proxy-ca.crt"),
                               "-CAkey", str(pki / "proxy-ca.key"),
                               "-set_serial", "0x" + os.urandom(16).hex(),
                               "-out", str(wrong_issuer_leaf), "-days", "1",
                               "-sha256", "-extfile", str(extensions)],
                              capture_output=True, check=False)
assert wrong_signed.returncode == 0
rust_leaf("--import-leaf", wrong_issuer_leaf, leaf_fingerprint(wrong_issuer_leaf), False)
assert not leaf.exists()
def native_credential_action(action, body, marker):
    if lifecycle_mode == "1":
        continuous_step(body, b"IMPORTED\n" if action == "import" else b"ACCEPTED\n")
        if action == "activate":
            continuous.stdin.close()
            assert continuous.wait(timeout=30) == 0
            assert {path.name for path in status_dir.iterdir()} == {"pair", "import", "activate"}
            print("PASS: one continuous native window, all three explicit actions and clean exit", flush=True)
        print(marker.decode("ascii"), flush=True)
        return
    repo = Path(__file__).resolve().parents[3]
    helper = repo / "apps/desktop/tools/credential_live_smoke.py"
    cmd = ["/usr/bin/xvfb-run", "-a", "-s", "-screen 0 1280x800x24 -nolisten tcp",
           "/usr/bin/dbus-run-session", "--", "/usr/bin/python3", str(helper),
           str(parent), ca, action]
    result = subprocess.run(cmd, input=json.dumps(body).encode(),
                            capture_output=True, check=False, timeout=150)
    if result.returncode or marker not in result.stdout:
        raise SystemExit("FAIL: native explicit " + action + " not confirmed")
    print(marker.decode("ascii"), flush=True)

if native_mode == "1":
    native_credential_action("import", {"fingerprint": fingerprint, "pem": signer_leaf.read_text()},
                             b"PASS: actual native consent triggered reviewed Rust leaf import")
else:
    rust_leaf("--import-leaf", signer_leaf, fingerprint, True)
assert stat.S_IMODE(leaf.stat().st_mode) == 0o600
rust_leaf("--import-leaf", signer_leaf, fingerprint, False)
rust_leaf("--inspect-leaf", None, wrong_fp, False)
rust_leaf("--inspect-leaf", None, fingerprint, True)
assert leaf_fingerprint(leaf) == fingerprint
rust_status(fingerprint, b"REVIEWED_LEAF")
rust_status(None, b"RECONCILIATION_REQUIRED")
rust_status(wrong_fp, b"RECONCILIATION_REQUIRED")
assert hashlib.sha256(key.read_bytes()).digest() == before_key
print("PASS: Rust public leaf import and fresh-process inspection; wrong issuer/fingerprint/device and overwrite denied")
assert sql(f"SELECT enrollment_state FROM devices WHERE id='{device}'") == "pending_certificate"
assert sql(f"SELECT status FROM device_credentials WHERE device_id='{device}'") == "pending"
http(agent, activation_path, 403, activation,
     cert=(pki / "agent.crt", pki / "agent.key"))
def rust_activation(mode, expected, marker=None):
    result = subprocess.run([rust, str(parent), ca, mode],
                            input=json.dumps({"fingerprint": expected}).encode(),
                            capture_output=True, check=False, timeout=25)
    if marker is None:
        assert result.returncode != 0
    else:
        assert result.returncode == 0 and marker in result.stdout

rust_activation("--inspect-activation", fingerprint)
rust_activation("--activate", wrong_fp)
assert not (bundle / "activation-intent.json").exists()
if native_mode == "1":
    native_credential_action("activate", {"fingerprint": fingerprint},
                             b"PASS: actual native consent triggered durable Rust activation")
else:
    rust_activation("--activate", fingerprint,
                    b"PASS: Rust exact activation accepted and durably recorded")
intent_path = bundle / "activation-intent.json"
accepted_path = bundle / "activation-accepted.json"
assert all(stat.S_IMODE(p.stat().st_mode) == 0o600 for p in (intent_path, accepted_path))
intent = intent_path.read_bytes()
accepted = accepted_path.read_bytes()
assert json.loads(intent) == json.loads(accepted)
assert json.loads(accepted)["device_id"] == device
assert json.loads(accepted)["leaf_sha256"] == fingerprint
rust_activation("--activate", fingerprint)
rust_activation("--inspect-activation", wrong_fp)
rust_activation("--inspect-activation", fingerprint,
                b"PASS: historical activation observation reopened without networking")
rust_status(fingerprint, b"HISTORICAL_ACCEPTANCE")
rust_status(None, b"RECONCILIATION_REQUIRED")
rust_status(wrong_fp, b"RECONCILIATION_REQUIRED")

# Only in this disposable, exclusive fixture: temporarily hide the genuine
# acceptance observation, retaining the original identity and intent. This
# simulates missing local evidence, not a real lost ACK or a server rollback.
held_accepted = root / "pf01-held-accepted.json"
held_intent = root / "pf01-held-intent.json"
assert not held_accepted.exists() and not held_intent.exists()
accepted_path.rename(held_accepted)
try:
    rust_status(fingerprint, b"ACTIVATION_UNCONFIRMED")
    rust_activation("--activate", fingerprint)
    assert not accepted_path.exists() and intent_path.read_bytes() == intent
    intent_path.rename(held_intent)
    try:
        record = json.loads(intent)
        for invalid in (
                b"not json",
                json.dumps({**record, "schema_version": 2}).encode(),
                json.dumps({**record, "device_id": str(uuid.uuid4())}).encode(),
                json.dumps({**record, "request_id": str(uuid.uuid4())}).encode(),
                json.dumps({**record, "leaf_sha256": wrong_fp}).encode()):
            try:
                with intent_path.open("xb") as target:
                    target.write(invalid)
                rust_status(fingerprint, b"RECONCILIATION_REQUIRED")
                rust_activation("--activate", fingerprint)
                assert intent_path.read_bytes() == invalid
                assert not accepted_path.exists()
            finally:
                intent_path.unlink(missing_ok=True)
    finally:
        held_intent.rename(intent_path)
    rust_status(fingerprint, b"ACTIVATION_UNCONFIRMED")
finally:
    held_accepted.rename(accepted_path)
rust_status(fingerprint, b"HISTORICAL_ACCEPTANCE")
assert intent_path.read_bytes() == intent and accepted_path.read_bytes() == accepted
assert hashlib.sha256(key.read_bytes()).digest() == before_key
assert sql(f"SELECT enrollment_state FROM devices WHERE id='{device}'") == "active"
assert sql(f"SELECT status FROM device_credentials WHERE device_id='{device}'") == "active"
print("PASS: valid intent without acceptance is uncertain; invalid intent rejected; no resend or identity replacement")

if native_mode == "1":
    repo = Path(__file__).resolve().parents[3]
    helper = repo / "apps/desktop/tools/recovery_live_smoke.py"
    cmd = ["/usr/bin/xvfb-run", "-a", "-s", "-screen 0 1280x800x24 -nolisten tcp",
           "/usr/bin/dbus-run-session", "--", "/usr/bin/python3", str(helper),
           str(parent), ca]
    observed = subprocess.run(cmd, input=json.dumps({"fingerprint": fingerprint}).encode(),
                              capture_output=True, check=False, timeout=150)
    marker = b"PASS: restarted native window observed original historical identity without networking"
    if observed.returncode or marker not in observed.stdout:
        raise SystemExit("FAIL: native restart status not confirmed")
    print(marker.decode("ascii"), flush=True)
assert intent_path.read_bytes() == intent and accepted_path.read_bytes() == accepted
assert hashlib.sha256(key.read_bytes()).digest() == before_key
print("PASS: Rust durable activation intent, exact ACK observation and offline reopen; duplicate refused")
assert sql(f"SELECT enrollment_state FROM devices WHERE id='{device}'") == "active"
assert sql(f"SELECT status FROM device_credentials WHERE device_id='{device}'") == "active"
assert sql("SELECT count(*) FROM devices") == "1"
assert sql("SELECT count(*) FROM enrollment_tokens WHERE consumed_at IS NOT NULL") == "1"
if browser:
    browser.finish(device)
else:
    http(console, "/api/v1/auth/logout", 204, csrf=True, extra=("-X", "POST"))
    http(console, "/api/v1/enrollments/selection", 401)
print("PASS: independently signed leaf, scoped registration, exact mTLS activation, logout")
print("NOT PROVEN: ordinary product enrollment, production deployment or independent L3")
if browser:
    print("PASS: real browser issue/review/registration, same Rust identity activation and logout")
if browser and native_mode == "1":
    print("PASS: actual Chromium and GPUI in ONE isolated registration, original pending identity reopened and activated")
    print("PASS: all three native consent actions triggered actual Rust pairing, import and activation")
