"""Disposable PF-01 real HTTP/TLS probe. No SQL fixture identities or CA secrets in output."""
import hashlib
import json
import os
import re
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


def deliver_reviewed_leaf(source, destination, trusted_ca, private_key, device, expected):
    # Independent public issuer trust and the exact authenticated review receipt
    # are both required. The signer output is outside the client key bundle.
    # This is an isolated fixture transfer, not a production import API.
    material = source.read_bytes()
    if (not 0 < len(material) <= 16384
            or material.count(b"-----BEGIN CERTIFICATE-----") != 1
            or not material.startswith(b"-----BEGIN CERTIFICATE-----")
            or not material.rstrip().endswith(b"-----END CERTIFICATE-----")
            or b"PRIVATE KEY" in material
            or not re.fullmatch(r"[0-9a-f]{64}", expected)
            or leaf_fingerprint(source) != expected):
        raise ValueError("reviewed fingerprint not confirmed")
    public_openssl("verify", "-purpose", "sslclient", "-CAfile", trusted_ca,
                   "-no-CApath", "-no-CAstore", source)
    san = public_openssl("x509", "-in", source, "-noout", "-ext", "subjectAltName")
    if [line.strip() for line in san.decode("ascii").splitlines()] != [
            "X509v3 Subject Alternative Name:", "URI:urn:uuid:" + device]:
        raise ValueError("wrong leaf device binding")
    if public_openssl("x509", "-in", source, "-pubkey", "-noout") != public_openssl(
            "pkey", "-in", private_key, "-pubout"):
        raise ValueError("wrong leaf key binding")
    # Exclusive creation: never overwrite any existing public leaf or key.
    # The private CI directory is already owner-only.
    fd = os.open(destination, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "wb") as out:
        out.write(material)
        out.flush()
        os.fsync(out.fileno())
    directory = os.open(destination.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)


def expect_delivery_rejected(*args):
    try:
        deliver_reviewed_leaf(*args)
    except (ValueError, FileExistsError):
        return
    raise AssertionError("unverified or duplicate public leaf was accepted")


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
native_mode = os.environ.get("LANVERIQ_SYNTHETIC_PF01_NATIVE", "0")
if native_mode not in ("0", "1"):
    raise SystemExit("FAIL: invalid native pairing mode")
if native_mode == "1":
    repo = Path(__file__).resolve().parents[3]
    helper = repo / "apps/desktop/tools/pairing_live_smoke.py"
    cmd = ["/usr/bin/xvfb-run", "-a", "-s", "-screen 0 1280x800x24 -nolisten tcp",
           "/usr/bin/dbus-run-session", "--", "/usr/bin/python3", str(helper),
           str(parent), ca]
else:
    cmd = [rust, str(parent), ca]
result = subprocess.run(cmd, input=(token + "\n").encode(),
                        capture_output=True, check=False, timeout=150 if native_mode == "1" else 30)
if result.returncode:
    raise SystemExit("FAIL: native consent/real Rust pairing receipt" if native_mode == "1"
                     else "FAIL: real Rust pairing submission/receipt")
if native_mode == "1":
    # Do not surface raw child logs, headers, token, private paths or pixels.
    assert b"PASS: actual native consent triggered exactly one real Rust pairing" in result.stdout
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
issuer = pki / "approved-client-ca.crt"
wrong_fp = "0" * 64 if fingerprint != "0" * 64 else "1" * 64
expect_delivery_rejected(signer_leaf, leaf, issuer, key, device, wrong_fp)
assert not leaf.exists()
# A different valid leaf under the same CA must not be imported, even when
# its own fingerprint is provided: the pending device/key binding fails.
other = pki / "agent.crt"
expect_delivery_rejected(other, leaf, issuer, key, device, leaf_fingerprint(other))
assert not leaf.exists()
deliver_reviewed_leaf(signer_leaf, leaf, issuer, key, device, fingerprint)
assert stat.S_IMODE(leaf.stat().st_mode) == 0o600
expect_delivery_rejected(signer_leaf, leaf, issuer, key, device, fingerprint)
assert leaf_fingerprint(leaf) == fingerprint
print("PASS: verified public leaf delivery, wrong fingerprint/device and overwrite denied")
assert sql(f"SELECT enrollment_state FROM devices WHERE id='{device}'") == "pending_certificate"
assert sql(f"SELECT status FROM device_credentials WHERE device_id='{device}'") == "pending"
http(agent, activation_path, 403, activation,
     cert=(pki / "agent.crt", pki / "agent.key"))
activated = http(agent, activation_path, 200, activation, cert=(leaf, key))
assert activated["device_id"] == device and activated["request_id"] == activation["request_id"]
assert activated["enrollment_state"] == "active"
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
