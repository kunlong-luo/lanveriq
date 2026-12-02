"""Disposable PF-01 real HTTP/TLS probe. No SQL fixture identities or CA secrets in output."""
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


http(console, "/api/v1/enrollments/selection", 401)
csrf()
http(console, "/api/v1/auth/login", 204, "username=synthetic-owner&password=" + password,
     csrf=True, login=True)
del password
csrf()
assert http(console, "/api/v1/auth/session", 200)["login"] == "synthetic-owner"
selection = http(console, "/api/v1/enrollments/selection", 200)
assert not selection["pending"]
groups = [g for g in selection["groups"] if g["name"] == "SyntheticQA"]
assert len(groups) == 1
group = str(uuid.UUID(groups[0]["id"]))
assert sql("SELECT count(*) FROM devices") == "0"
receipt = http(console, "/api/v1/enrollments", 201, {"group_id": group}, csrf=True)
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
identity = json.loads(pending.read_bytes())
device = str(uuid.UUID(identity["device_id"]))
assert uuid.UUID(device).version == 7 and identity["enrollment_state"] == "pending_certificate"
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
selection = http(console, "/api/v1/enrollments/selection", 200)
assert any(p["deviceId"] == device and p["groupId"] == group for p in selection["pending"])
review = http(console, f"/api/v1/devices/{device}/enrollment-csr", 200)
assert review["deviceId"] == device and review["groupId"] == group
assert review["publicPem"] == csr.read_text()
assert re.fullmatch(r"[0-9a-f]{64}", review["csrSha256"])
print("PASS: real admin issue -> Rust TLS CSR -> one pending PG18 identity; replay denied")
# The synthetic offline signer operates on the exact administrator-reviewed
# public CSR. Private issuer material is never sent to Spring or the browser.
extensions = bundle / "client.ext"
extensions.write_text("basicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature\n"
                      "extendedKeyUsage=clientAuth\nsubjectAltName=URI:urn:uuid:" + device + "\n")
leaf = bundle / "leaf.crt"
pki = root / "pki"
signed = subprocess.run(["openssl", "x509", "-req", "-in", str(csr),
                         "-CA", str(pki / "approved-client-ca.crt"),
                         "-CAkey", str(pki / "approved-client-ca.key"),
                         "-set_serial", "0x" + os.urandom(16).hex(), "-out", str(leaf),
                         "-days", "1", "-sha256", "-extfile", str(extensions)],
                        capture_output=True, check=False)
assert signed.returncode == 0
activation = {"schema_version": 1, "device_id": device, "agent_version": "0.1.0",
              "request_id": str(uuid.uuid4())}
activation_path = f"/api/v1/devices/{device}/activate"
http(agent, activation_path, 403, activation, cert=(leaf, key))
cert_path = f"/api/v1/devices/{device}/client-certificates"
wrong = "0" * 64 if review["csrSha256"] != "0" * 64 else "1" * 64
http(console, cert_path, 404, {"csr_sha256": wrong, "certificate_chain_pem": leaf.read_text()},
     csrf=True)
assert sql("SELECT count(*) FROM device_credentials") == "0"
registered = http(console, cert_path, 201, {"csr_sha256": review["csrSha256"],
                                           "certificate_chain_pem": leaf.read_text()}, csrf=True)
assert registered["deviceId"] == device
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
http(console, "/api/v1/auth/logout", 204, csrf=True, extra=("-X", "POST"))
http(console, "/api/v1/enrollments/selection", 401)
print("PASS: independently signed leaf, scoped registration, exact mTLS activation, logout")
print("NOT PROVEN: actual GPUI/browser interaction, production deployment or independent L3")
