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
         extra=(), session=None):
    cmd = ["curl", "--silent", "--show-error", "--noproxy", "*", "--http1.1",
           "--max-time", "15", "--tlsv1.3", "--tls-max", "1.3",
           "--cacert", ca, "--resolve", f"{host}:443:127.0.0.1",
           "-D", str(headers), "-o", str(body_file), "-w", "%{http_code}"]
    jar, csrf_config = session if session is not None else (cookies, csrf_file)
    if host == console:
        cmd += ["--cookie", str(jar), "--cookie-jar", str(jar)]
    if csrf:
        cmd += ["--config", str(csrf_config), "-H", f"Origin: https://{console}",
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


def csrf(session=None):
    value = http(console, "/api/v1/auth/csrf", 200, session=session)["csrfToken"]
    if not re.fullmatch(r"[A-Za-z0-9_+/=-]{8,4096}", value):
        raise SystemExit("FAIL: invalid CSRF")
    config = session[1] if session is not None else csrf_file
    config.write_text('header = "X-CSRF-TOKEN: ' + value + '"\n')


def sql(query):
    result = subprocess.run(["docker", "exec", db, "psql", "-U", "lanveriq",
                             "-d", "lanveriq", "-XAtq", "-v", "ON_ERROR_STOP=1",
                             "-c", query], capture_output=True, check=False)
    if result.returncode:
        raise SystemExit("FAIL: isolated PostgreSQL fixture operation")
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
# Only the core TLS fixture adds a second genuine authenticated account and
# scope. Keep the existing browser/native fixture's one-device contract.
# This DB has just been bootstrapped in the disposable pairing container.
# Reuse its one-time synthetic password hash; never copy a real credential.
other_session = None
if browser is None:
    assert sql("SELECT count(*) FROM users") == "1"
    assert sql("SELECT count(*) FROM devices") == "0"
    created = sql("""
        WITH new_group AS (
            INSERT INTO device_groups(name) VALUES ('SyntheticOutside') RETURNING id
        ), new_user AS (
            INSERT INTO users(normalized_login,password_hash)
            SELECT 'synthetic-other-owner',password_hash FROM users
            WHERE normalized_login='synthetic-owner' AND disabled_at IS NULL
            RETURNING id
        ), granted AS (
            INSERT INTO user_role_scopes(user_id,role_id,device_group_id)
            SELECT new_user.id,roles.id,new_group.id
            FROM new_user CROSS JOIN new_group CROSS JOIN roles
            WHERE roles.code='owner_security_admin'
            RETURNING device_group_id,user_id
        )
        SELECT device_group_id::text || '|' || user_id::text FROM granted
    """)
    other_group, other_owner = (str(uuid.UUID(v)) for v in created.split("|"))
    other_session = (root / "pairing-other-cookies", root / "pairing-other-csrf.curlrc")
    other_session[0].touch(mode=0o600)
    csrf(other_session)
    http(console, "/api/v1/auth/login", 204,
         "username=synthetic-other-owner&password=" + password,
         csrf=True, login=True, session=other_session)
    csrf(other_session)
    assert http(console, "/api/v1/auth/session", 200,
                session=other_session)["login"] == "synthetic-other-owner"
    outside = http(console, "/api/v1/enrollments/selection", 200, session=other_session)
    assert {g["id"] for g in outside["groups"]} == {other_group} and not outside["pending"]
del password
assert not selection["pending"]
groups = [g for g in selection["groups"] if g["name"] == "SyntheticQA"]
assert len(groups) == 1
group = str(uuid.UUID(groups[0]["id"]))
assert sql("SELECT count(*) FROM devices") == "0"
if other_session is not None:
    assert {g["id"] for g in http(console, "/api/v1/enrollments/selection", 200)["groups"]} == {group}
    http(console, "/api/v1/enrollments", 404, {"group_id": other_group}, csrf=True)
    http(console, "/api/v1/enrollments", 404, {"group_id": group},
         csrf=True, session=other_session)
    assert sql("SELECT count(*) FROM enrollment_tokens") == "0"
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
    actual_mode = os.environ.get("LANVERIQ_SYNTHETIC_PF01_ACTUAL_AGENT", "0")
    if actual_mode not in ("0", "1"):
        raise SystemExit("FAIL: invalid actual Agent fixture mode")
    if actual_mode == "1":
        # Only the dedicated hosted core job builds this temporary image.
        # Host networking is required to reach its existing loopback Caddy
        # (the Agent itself hard-resolves 127.0.0.1). No host /etc, Docker
        # socket, live configuration, private issuer or credentials mounted.
        assert browser_mode == "0" and native_mode == "0" and os.getuid() != 0
        assert os.environ.get("RUNNER_OS") == "Linux"
        run_id = os.environ.get("GITHUB_RUN_ID", "")
        attempt = os.environ.get("GITHUB_RUN_ATTEMPT", "")
        assert run_id.isdecimal() and attempt.isdecimal()
        image = f"lanveriq-pf01-pair-ci:{run_id}-{attempt}"
        executable = Path(rust).resolve().parents[1] / "lanveriq-agent"
        assert executable.is_file() and executable.stat().st_uid == os.getuid()
        bridge = executable.with_name("pf01-pair-bridge")
        assert bridge.is_file() and bridge.stat().st_uid == os.getuid()
        assert not (parent / "agent").exists()
        config = {
            "uid": os.getuid(),
            # Synthetic declared original UID; actual host custody is NOT
            # established by this disposable fixture.
            "original_uid": 1000 if os.getuid() == 65534 else 65534,
            "bundle_path_sha256": hashlib.sha256(b"/mnt/data/lanveriq/enrollment/agent").hexdigest(),
            "token_sha256": hashlib.sha256(token.encode("ascii")).hexdigest(),
            "server_ca_sha256": hashlib.sha256(Path(ca).read_bytes()).hexdigest(),
            "policy_notice_version": 1,
        }
        # Only public CA and synthetic approval inputs are passed as files.
        # Token remains in anonymous pipes. Root in this disposable OCI
        # approves the public CSR only AFTER a distinct offline preparation.
        approval = root / "pair-loopback-approval.json"
        approval.write_text(json.dumps(config))
        approval.chmod(0o600)
        driver = """
import hashlib, json, os, pathlib, shutil, subprocess, sys, time
assert os.getuid() == 0
shutil.copyfile('/mnt/agent', '/usr/bin/lanveriq-agent')
os.chmod('/usr/bin/lanveriq-agent', 0o755)
root = pathlib.Path('/etc/lanveriq-agent')
policy = root / 'enrollment-pair-loopback.json'
prepare_policy = root / 'enrollment-prepare.json'
ca = root / 'enrollment-pair-server-ca.pem'
assert not policy.exists() and not prepare_policy.exists() and not ca.exists()
ca.write_bytes(pathlib.Path('/mnt/ca').read_bytes())
ca.chmod(0o644)
inputs = json.loads(pathlib.Path('/mnt/approval').read_bytes())
uid = inputs['uid']
gid = int(sys.argv[1])
assert uid > 0 and gid > 0 and uid != inputs['original_uid']
parent = pathlib.Path('/mnt/data/lanveriq/enrollment')
assert parent.stat().st_uid == uid and parent.stat().st_mode & 0o777 == 0o700
target = parent / 'agent'
frame = sys.stdin.buffer.read(45)
assert len(frame) == 44
command = ['/usr/bin/setpriv', '--reuid='+str(uid), '--regid='+str(gid),
           '--clear-groups', '--no-new-privs', '/usr/bin/env', '-i',
           'XDG_DATA_HOME=/mnt/data', '/usr/bin/lanveriq-agent', 'enrollment-pair-loopback']
def call(body, confirm=True):
    return subprocess.run(command+(['--confirm'] if confirm else []),
                          input=body, capture_output=True, timeout=25)
def snapshot():
    return {p.name:p.read_bytes() for p in target.iterdir()} if target.exists() else {}
def deny(body=frame, confirm=True):
    before = snapshot()
    out = call(body, confirm)
    assert out.returncode != 0 and not out.stdout
    assert snapshot() == before
def provision(path, value):
    path.write_text(json.dumps(value))
    path.chmod(0o644)
def prepare(confirm=True):
    return subprocess.run(command[:-1]+['enrollment-prepare']+(['--confirm'] if confirm else []),
                          stdin=subprocess.DEVNULL, capture_output=True, timeout=12)
def deny_prepare(confirm=True):
    before = snapshot()
    out = prepare(confirm)
    assert out.returncode != 0 and not out.stdout
    assert snapshot() == before
def handoff(bridge=False):
    args = (command[:-2]+['/mnt/bridge','--prepared-handoff'] if bridge
            else command[:-1]+['enrollment-prepared-handoff'])
    return subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True, timeout=12)
def deny_handoff(bridge=False):
    before = snapshot()
    out = handoff(bridge)
    if bridge:
        assert out.returncode == 0 and out.stdout == b'Unconfirmed\\n' and not out.stderr
    else:
        assert out.returncode != 0 and not out.stdout
    assert snapshot() == before
deny()
deny_prepare()
deny_handoff()
deny_handoff(True)
now = int(time.time())
prepare_id = '018f0000-0000-7000-8000-000000000001'
prep = {k:inputs[k] for k in ('uid','original_uid','bundle_path_sha256')}
prep.update(schema_version=1,purpose='development-prepare',approval_id=prepare_id,
            not_before_unix=now-1,expires_unix=now+119)
provision(prepare_policy, prep)
deny_prepare(False)
provision(prepare_policy,dict(prep,original_uid=uid))
deny_prepare()
provision(prepare_policy,prep)
prepare_policy.chmod(0o666)
deny_prepare()
prepare_policy.chmod(0o644)
assert not target.exists()
result = prepare()
assert result.returncode == 0 and result.stdout == b'CSR_PREPARED\\n' and not result.stderr
assert target.is_dir()
deny_prepare()
prepared = json.loads((target/'development-prepared.json').read_bytes())
assert prepared['approval_id'] == prepare_id and prepared['uid'] == uid
def openssl(args, body=None):
    return subprocess.run(['/usr/bin/openssl']+args, input=body, capture_output=True, check=True).stdout
csr = target/'device-p256-request.pem'
csr_der = openssl(['req','-in',str(csr),'-outform','DER'])
pub = openssl(['req','-in',str(csr),'-pubkey','-noout'])
spki_der = openssl(['pkey','-pubin','-outform','DER'],pub)
assert hashlib.sha256(csr_der).hexdigest() == prepared['csr_sha256']
assert hashlib.sha256(spki_der).hexdigest() == prepared['spki_sha256']
# Observe exactly what the ordinary Desktop adapter delivers to an
# independent approver. Fixture verification of original bytes remains
# separate; the displayed descriptor itself never grants authority.
status_pin = root / 'enrollment-status.sha256'
digest = hashlib.sha256(pathlib.Path('/usr/bin/lanveriq-agent').read_bytes()).hexdigest()
assert not status_pin.exists()
deny_handoff(True)
status_pin.write_text('0'*64+'\\n')
status_pin.chmod(0o644)
deny_handoff(True)
status_pin.write_text(digest+'\\n')
status_pin.chmod(0o666)
deny_handoff(True)
status_pin.chmod(0o644)
before_handoff = snapshot()
observed = handoff(True)
direct = handoff()
assert observed.returncode == direct.returncode == 0 and not observed.stderr and not direct.stderr
expected = ('schema_version=1\\npurpose=prepared-enrollment-observation\\n'
            + 'uid='+str(uid)+'\\noriginal_uid='+str(inputs['original_uid'])
            + '\\nprepare_approval_id='+prepare_id
            + '\\nbundle_path_sha256='+inputs['bundle_path_sha256']
            + '\\ncsr_sha256='+hashlib.sha256(csr_der).hexdigest()
            + '\\nspki_sha256='+hashlib.sha256(spki_der).hexdigest()+'\\n').encode('ascii')
assert observed.stdout == direct.stdout == expected
assert snapshot() == before_handoff
public = dict(line.split('=',1) for line in observed.stdout.decode('ascii').splitlines())
assert public['prepare_approval_id'] == prepared['approval_id']
# Root synthetic reviewer approves only the already cross-checked public
# observation. No token or private material is included in the descriptor.
now = int(time.time())
approved = dict(inputs, schema_version=2, purpose='development-pair',
    approval_id='018f0000-0000-7000-8000-000000000002',
    prepare_approval_id=public['prepare_approval_id'], csr_sha256=public['csr_sha256'],
    spki_sha256=public['spki_sha256'], not_before_unix=now-1, expires_unix=now+119)
deny()
provision(policy, approved)
deny(confirm=False)
for key, value in [('schema_version',1), ('uid',uid+1), ('original_uid',uid),
                   ('bundle_path_sha256','0'*64), ('csr_sha256','0'*64), ('spki_sha256','0'*64),
                   ('token_sha256','0'*64), ('server_ca_sha256','0'*64),
                   ('expires_unix',1), ('policy_notice_version',0)]:
    provision(policy,dict(approved, **{key:value}))
    deny()
provision(policy,approved)
policy.chmod(0o666)
deny()
policy.chmod(0o644)
deny(b'A'*42+b'B\\n')
def desktop(body=frame):
    out = subprocess.run(command[:-2]+['/mnt/bridge'], input=body,
                         capture_output=True, timeout=27)
    assert out.returncode == 0 and not out.stderr
    return out.stdout
pin = root / 'enrollment-pair.sha256'
before = snapshot()
assert desktop() == b'Unconfirmed\\n' and snapshot() == before
pin.write_text('0'*64+'\\n')
pin.chmod(0o644)
assert desktop() == b'Unconfirmed\\n' and snapshot() == before
pin.write_text(digest+'\\n')
provision(policy,dict(approved,uid=uid+1))
assert desktop() == b'Unconfirmed\\n' and snapshot() == before
provision(policy,approved)
assert desktop(b'A'*42+b'B\\n') == b'Unconfirmed\\n' and snapshot() == before
assert desktop() == b'Pending\\n'
assert target.is_dir() and (target/'development-pair-attempt.json').is_file()
assert (target/'device-p256-private.pem').read_bytes() == before['device-p256-private.pem']
assert (target/'device-p256-request.pem').read_bytes() == before['device-p256-request.pem']
original = snapshot()
again = call(frame)
assert again.returncode != 0 and not again.stdout
assert desktop() == b'Unconfirmed\\n'
deny_handoff()
deny_handoff(True)
assert snapshot() == original
print('PASS: actual non-root Agent independent loopback pairing and replay refusal', flush=True)
"""
        name = f"lanveriq-pf01-pair-{run_id}-{attempt}"
        try:
            result = subprocess.run([
                "docker", "run", "--rm", "-i", "--name", name, "--network", "host",
                "--cap-drop", "ALL", "--cap-add", "SETUID", "--cap-add", "SETGID",
                "--cap-add", "DAC_OVERRIDE", "--cap-add", "FOWNER",
                "--security-opt", "no-new-privileges", "--pids-limit", "128", "--memory", "512m",
                "--mount", f"type=bind,src={executable},dst=/mnt/agent,readonly",
                "--mount", f"type=bind,src={bridge},dst=/mnt/bridge,readonly",
                "--mount", f"type=bind,src={Path(ca).resolve()},dst=/mnt/ca,readonly",
                "--mount", f"type=bind,src={approval},dst=/mnt/approval,readonly",
                "--mount", f"type=bind,src={parent},dst=/mnt/data/lanveriq/enrollment",
                image, "/usr/bin/python3", "-c", driver, str(os.getgid()),
            ], input=(token + "\n").encode(), capture_output=True, check=False, timeout=75)
            if result.returncode or result.stdout != b"PASS: actual non-root Agent independent loopback pairing and replay refusal\n":
                raise SystemExit("FAIL: actual independently approved Agent pairing fixture")
            print("PASS: actual non-root Agent independent loopback pairing and replay refusal")
            print("PASS: same-source desktop pairing bridge required separate executable pin and independent approval")
            print("PASS: actual prepared handoff matched independent CSR/SPKI observations, denied missing/unsafe pins and post-attempt reads")
        finally:
            subprocess.run(["docker", "rm", "-f", name], stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, check=False, timeout=15)
            approval.unlink(missing_ok=True)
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
# When the actual independently approved Agent fixture ran, compare its
# pre-network DER hashes with the Server's exact PKCS#10/SPKI convention.
if (bundle / "development-prepared.json").is_file():
    prepared = json.loads((bundle / "development-prepared.json").read_bytes())
    assert review["csrSha256"] == prepared["csr_sha256"]
    assert review["spkiSha256"] == prepared["spki_sha256"]
print("PASS: real admin issue -> Rust TLS CSR -> one pending PG18 identity; replay denied")
# Run the Owner tool in its own process using only a disposable signer.
# Spring/Chromium only receive the public certificate and Rust keeps its key.
leaf = bundle / "client-leaf.pem"
pki = root / "pki"
issuer = pki / "approved-client-ca.crt"
review_file = root / "so01-public-review.json"
review_file.write_text(json.dumps(review))
public_review = ["/usr/bin/python3", str(Path(__file__).with_name("issue-single-owner-leaf.py")),
                 "--review", str(review_file), "--device", device, "--ca-cert", str(issuer),
                 "--issuer-sha256", leaf_fingerprint(issuer)]
checked = subprocess.run(public_review + ["--check-only"], capture_output=True, timeout=10)
assert checked.returncode == 0 and checked.stdout == b"PUBLIC_REVIEW_VALID_NO_ISSUANCE\n"
assert not list(pki.glob("issued-*.pem"))
signer = public_review + ["--ca-key", str(pki / "approved-client-ca.key")]
for overrides in ([], ["--approve-issuance", "--device", str(uuid.uuid4())],
                  ["--approve-issuance", "--issuer-sha256", "0" * 64]):
    denied = subprocess.run(signer + overrides, capture_output=True, check=False, timeout=10)
    assert denied.returncode and not denied.stdout
assert not list(pki.glob("issued-*.pem"))
for field in ("csrSha256", "spkiSha256"):
    review_file.write_text(json.dumps(dict(review, **{field: "0" * 64})))
    denied = subprocess.run(signer + ["--approve-issuance"], capture_output=True, check=False, timeout=10)
    assert denied.returncode and not denied.stdout
review_file.write_text(json.dumps(review))
signed = subprocess.run(signer + ["--approve-issuance"], capture_output=True, check=False, timeout=10)
assert signed.returncode == 0
signer_leaf = Path(signed.stdout.decode().strip())
assert signer_leaf.parent == pki and signer_leaf.is_file()
before_leaf = signer_leaf.read_bytes()
duplicate = subprocess.run(signer + ["--approve-issuance"], capture_output=True, check=False, timeout=10)
assert duplicate.returncode and not duplicate.stdout and signer_leaf.read_bytes() == before_leaf
assert list(pki.glob("issued-*.pem")) == [signer_leaf]
print("PASS: Owner signer requires explicit approval, exact device/issuer/CSR/SPKI and refuses duplicate issuance")
# Retain the existing wrong-issuer leaf negative fixture.
extensions = bundle / "client.ext"
extensions.write_text("basicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature\n"
                      "extendedKeyUsage=clientAuth\nsubjectAltName=URI:urn:uuid:" + device + "\n")
activation = {"schema_version": 1, "device_id": device, "agent_version": "0.1.0",
              "request_id": str(uuid.uuid4())}
activation_path = f"/api/v1/devices/{device}/activate"
http(agent, activation_path, 403, activation, cert=(signer_leaf, key))
cert_path = f"/api/v1/devices/{device}/client-certificates"
wrong = "0" * 64 if review["csrSha256"] != "0" * 64 else "1" * 64
if other_session is not None:
    outside = http(console, "/api/v1/enrollments/selection", 200, session=other_session)
    assert not outside["pending"]
    http(console, f"/api/v1/devices/{device}/enrollment-csr", 404, session=other_session)
    http(console, cert_path, 404, {"csr_sha256": review["csrSha256"],
         "certificate_chain_pem": signer_leaf.read_text()}, csrf=True, session=other_session)
    assert sql("SELECT count(*) FROM device_credentials") == "0"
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
if not browser:
    http(console, cert_path, 404, {"csr_sha256": review["csrSha256"],
                                   "certificate_chain_pem": signer_leaf.read_text()}, csrf=True)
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
    # Verify the ordinary no-argument editor and real fixed Agent import
    # against the original pending identity in a networkless tmpfs copy.
    # The original remains untouched for the existing continuous fixture.
    helper = Path(__file__).resolve().parents[3] / "apps/desktop/tools/ordinary_recovery_smoke.py"
    ordinary_import = subprocess.run(
        ["/usr/bin/python3", str(helper), "--import", str(parent), str(signer_leaf)],
        input=fingerprint.encode("ascii"), capture_output=True, check=False, timeout=250)
    import_marker = b"PASS: ordinary no-argument GPUI offline import denied without pin, cancelled with pin, accepted with pin; original pending bundle unchanged"
    for line in ordinary_import.stdout.splitlines():
        if re.fullmatch(rb"PF01_RESTART_STAGE=(?:host_preflight|host_material|host_container|oci_setup|oci_account|oci_denied|oci_cancel|oci_approved|cli_preflight|window_start|navigation|consent|agent_exec|window_done|import_focus|import_consent|import_clipboard_ready|import_paste_sent|import_copy_sent|import_cancel_start|import_cancel_verified|import_input_verified|import_submit|import_exec|import_leaf|import_verified)|PF01_RESTART_FAILURE=(?:ordinary_recovery_smoke|window_smoke|ui_interaction_smoke):[0-9]{1,5}|PF01_RESTART_OCI_EXIT=-?[0-9]{1,3}", line):
            print(line.decode("ascii"), flush=True)
    if ordinary_import.returncode or ordinary_import.stdout.splitlines().count(import_marker) != 1:
        raise SystemExit("FAIL: ordinary offline import window not confirmed")
    assert not leaf.exists()
    assert hashlib.sha256(key.read_bytes()).digest() == before_key
    print(import_marker.decode("ascii"), flush=True)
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
elif os.environ.get("LANVERIQ_SYNTHETIC_PF01_ACTUAL_AGENT", "0") == "1":
    # Reuse the already isolated actual pairing fixture image. Independently
    # approve this exact reviewed identity only now, after server registration.
    assert browser_mode == "0" and os.getuid() != 0
    assert os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted"
    assert os.environ.get("RUNNER_OS") == "Linux"
    issuer_copy = parent / "reviewed-client-ca.pem"
    assert not issuer_copy.exists()
    issuer_copy.write_bytes((pki / "approved-client-ca.crt").read_bytes())
    issuer_copy.chmod(0o600)
    approval = root / "activation-loopback-approval.json"
    prepared = json.loads((bundle / "development-prepared.json").read_bytes())
    pair_attempt = json.loads((bundle / "development-pair-attempt.json").read_bytes())
    assert pair_attempt["preparation"] == prepared
    now = int(time.time())
    config = {
        "schema_version": 2,
        "uid": os.getuid(),
        "device_id": device,
        "bundle_path_sha256": hashlib.sha256(b"/mnt/data/lanveriq/enrollment/agent").hexdigest(),
        "development": {
            "purpose": "development-activate",
            "approval_id": "018f0000-0000-7000-8000-000000000003",
            "prepare_approval_id": prepared["approval_id"],
            "pair_approval_id": pair_attempt["approval_id"],
            "original_uid": prepared["original_uid"],
            "bundle_path_sha256": hashlib.sha256(b"/mnt/data/lanveriq/enrollment/agent").hexdigest(),
            "csr_sha256": prepared["csr_sha256"],
            "spki_sha256": prepared["spki_sha256"],
            "not_before_unix": now,
        },
        "leaf_sha256": fingerprint,
        "issuer_pem_sha256": hashlib.sha256(issuer_copy.read_bytes()).hexdigest(),
        "server_ca_sha256": hashlib.sha256(Path(ca).read_bytes()).hexdigest(),
        "expires_unix": now + 120,
    }
    assert not approval.exists()
    approval.write_text(json.dumps(config))
    approval.chmod(0o600)
    # Synthetic approval is separate from the previous pairing/import
    # authority. No host /etc, Docker socket or issuer private key is mounted.
    # Separate synthetic reviewer delivery from the registered public
    # leaf and approved issuer, not from the activation policy.
    review_delivery = root / "reviewed-status-approval.json"
    review_pin_delivery = root / "reviewed-status-executable.sha256"
    with review_delivery.open("x") as output:
        json.dump({
            "schema_version": 1,
            "uid": os.getuid(),
            "device_id": registered["deviceId"],
            "leaf_sha256": registered["fingerprint"],
            "issuer_pem_sha256": hashlib.sha256((pki / "approved-client-ca.crt").read_bytes()).hexdigest(),
            "expires_unix": int(time.time()) + 240,
        }, output)
    review_delivery.chmod(0o600)
    with review_pin_delivery.open("x") as output:
        output.write(hashlib.sha256(executable.read_bytes()).hexdigest() + "\n")
    review_pin_delivery.chmod(0o600)
    # Separately delivered observation-only record, based on actual server
    # registration, not local receipt bytes or the activation approval.
    history_delivery = root / "historical-observation-approval.json"
    history_pin_delivery = root / "historical-observation-executable.sha256"
    issued = int(time.time())
    with history_delivery.open("x") as output:
        json.dump({
            "schema_version": 1,
            "purpose": "historical-observation",
            "uid": os.getuid(),
            "device_id": registered["deviceId"],
            "bundle_path_sha256": hashlib.sha256(b"/mnt/data/lanveriq/enrollment/agent").hexdigest(),
            "leaf_sha256": registered["fingerprint"],
            "issuer_pem_sha256": hashlib.sha256((pki / "approved-client-ca.crt").read_bytes()).hexdigest(),
            "issued_unix": issued,
            "expires_unix": issued + 172800,
        }, output)
    history_delivery.chmod(0o600)
    with history_pin_delivery.open("x") as output:
        output.write(hashlib.sha256(executable.read_bytes()).hexdigest() + "\n")
    history_pin_delivery.chmod(0o600)
    activation_bridge = executable.with_name("pf01-activate-bridge")
    assert activation_bridge.is_file() and activation_bridge.stat().st_uid == os.getuid()
    driver = """
import hashlib, json, os, pathlib, shutil, subprocess, sys
assert os.getuid() == 0
shutil.copyfile('/mnt/agent', '/usr/bin/lanveriq-agent')
os.chmod('/usr/bin/lanveriq-agent', 0o755)
root = pathlib.Path('/etc/lanveriq-agent')
policy = root / 'enrollment-activate-loopback.json'
ca = root / 'enrollment-activate-server-ca.pem'
assert not policy.exists() and not ca.exists()
ca.write_bytes(pathlib.Path('/mnt/ca').read_bytes())
ca.chmod(0o644)
approved = json.loads(pathlib.Path('/mnt/approval').read_bytes())
uid = approved['uid']
gid = int(sys.argv[1])
assert uid > 0 and gid > 0
parent = pathlib.Path('/mnt/data/lanveriq/enrollment')
assert parent.stat().st_uid == uid and parent.stat().st_mode & 0o777 == 0o700
target = parent / 'agent'
before = {p.name:p.read_bytes() for p in target.iterdir()}
intent = target / 'activation-intent.json'
accepted = target / 'activation-accepted.json'
assert not intent.exists() and not accepted.exists()
command = ['/usr/bin/setpriv', '--reuid='+str(uid), '--regid='+str(gid),
           '--clear-groups', '--no-new-privs', '/usr/bin/env', '-i',
           'XDG_DATA_HOME=/mnt/data', '/usr/bin/lanveriq-agent', 'enrollment-activate-loopback']
def call(body=b'ACTIVATE\\n', confirm=True):
    return subprocess.run(command+(['--confirm'] if confirm else []),
                          input=body, capture_output=True, timeout=25)
def deny(body=b'ACTIVATE\\n', confirm=True):
    out = call(body, confirm)
    assert out.returncode != 0 and not out.stdout
    assert {p.name:p.read_bytes() for p in target.iterdir()} == before
def provision(value):
    policy.write_text(json.dumps(value))
    policy.chmod(0o644)
deny()
# Import approval, even with all its correct original fields, is not
# activation approval. Wrong operation schema must be denied.
provision({k:approved[k] for k in ('schema_version','uid','device_id',
                                 'leaf_sha256','issuer_pem_sha256','expires_unix')})
deny()
provision(approved)
deny(confirm=False)
legacy = {k:v for k,v in approved.items() if k != 'development'}
provision(dict(legacy, schema_version=1))
deny()
for key, value in [('purpose','development-import'), ('original_uid',uid),
                   ('prepare_approval_id','00000000-0000-7000-8000-000000000001'),
                   ('pair_approval_id','00000000-0000-7000-8000-000000000002'),
                   ('csr_sha256','0'*64), ('spki_sha256','0'*64)]:
    provision(dict(approved,development=dict(approved['development'],**{key:value})))
    deny()
for key, value in [('uid',uid+1), ('device_id','00000000-0000-7000-8000-000000000001'),
                   ('bundle_path_sha256','0'*64), ('leaf_sha256','0'*64),
                   ('issuer_pem_sha256','0'*64), ('server_ca_sha256','0'*64),
                   ('expires_unix',1)]:
    provision(dict(approved, **{key:value}))
    deny()
provision(approved)
policy.chmod(0o666)
deny()
policy.chmod(0o644)
deny(b'ACTIVATE')
deny(b'ACTIVATE\\nextra')
def desktop(confirm=True):
    out = subprocess.run(command[:-2]+['/mnt/activate-bridge']+(['--confirm'] if confirm else []),
                         input=b'', capture_output=True, timeout=27)
    assert out.returncode == 0 and not out.stderr
    return out.stdout
def bridge_deny(confirm=True):
    assert desktop(confirm) == b'Unconfirmed\\n'
    assert {p.name:p.read_bytes() for p in target.iterdir()} == before
pin = root / 'enrollment-activate.sha256'
digest = hashlib.sha256(pathlib.Path('/usr/bin/lanveriq-agent').read_bytes()).hexdigest()
for other in ('enrollment-status.sha256','enrollment-pair.sha256','enrollment-import.sha256'):
    (root / other).write_text(digest+'\\n')
    (root / other).chmod(0o644)
bridge_deny()
pin.write_text('0'*64+'\\n')
pin.chmod(0o644)
bridge_deny()
pin.write_text(digest+'\\n')
bridge_deny(False)
provision(dict(approved, uid=uid+1))
bridge_deny()
provision(approved)
# A distinct read-only CLI reuses the independent review approval, not
# the activation approval or a fingerprint supplied by the local bundle.
review = root / 'enrollment-review.json'
assert not review.exists()
reviewed = json.loads(pathlib.Path('/mnt/review-approval').read_bytes())
review_pin = root / 'enrollment-reviewed-status.sha256'
delivered_pin = pathlib.Path('/mnt/review-pin').read_bytes()
assert delivered_pin == (digest+'\\n').encode('ascii')
assert not review_pin.exists()
def desktop_recovery(expected, snapshot):
    out = subprocess.run(command[:-2]+['/mnt/activate-bridge','--recovery'],
                         stdin=subprocess.DEVNULL, capture_output=True, timeout=20)
    assert out.returncode == 0 and not out.stderr and out.stdout == expected+b'\\n'
    assert {p.name:p.read_bytes() for p in target.iterdir()} == snapshot
def recovery(expected, snapshot, ordinary=False):
    operation = 'enrollment-status' if ordinary else 'enrollment-reviewed-status'
    out = subprocess.run(command[:-1]+[operation], stdin=subprocess.DEVNULL,
                         capture_output=True, timeout=10)
    assert out.returncode == 0 and not out.stderr and out.stdout == expected+b'\\n'
    assert {p.name:p.read_bytes() for p in target.iterdir()} == snapshot
def review_provision(value):
    review.write_text(json.dumps(value))
    review.chmod(0o644)
history = root / 'enrollment-history.json'
history_pin = root / 'enrollment-history.sha256'
assert not history.exists() and not history_pin.exists()
history_bytes = pathlib.Path('/mnt/history-approval').read_bytes()
history_record = json.loads(history_bytes)
history_pin_bytes = pathlib.Path('/mnt/history-pin').read_bytes()
assert history_pin_bytes == (digest+'\\n').encode('ascii')
def history_query(expected, snapshot):
    out = subprocess.run(command[:-1]+['enrollment-historical-status'],
                         stdin=subprocess.DEVNULL, capture_output=True, timeout=10)
    assert out.returncode == 0 and not out.stderr and out.stdout == expected+b'\\n'
    assert {p.name:p.read_bytes() for p in target.iterdir()} == snapshot
def history_provision(value):
    history.write_text(json.dumps(value))
    history.chmod(0o644)
history_query(b'RECONCILIATION_REQUIRED', before)
recovery(b'RECONCILIATION_REQUIRED', before)
desktop_recovery(b'ReconciliationRequired', before)
review_provision(approved)
recovery(b'RECONCILIATION_REQUIRED', before)
review_provision(reviewed)
recovery(b'REVIEWED_LEAF', before)
desktop_recovery(b'ReconciliationRequired', before)
with review_pin.open('xb') as output:
    output.write(b'0'*64+b'\\n')
review_pin.chmod(0o644)
desktop_recovery(b'ReconciliationRequired', before)
review_pin.unlink()
with review_pin.open('xb') as output:
    output.write(delivered_pin)
review_pin.chmod(0o644)
desktop_recovery(b'ReviewedLeaf', before)
recovery(b'RECONCILIATION_REQUIRED', before, ordinary=True)
for key, value in [('uid',uid+1), ('device_id','00000000-0000-7000-8000-000000000001'),
                   ('leaf_sha256','0'*64), ('issuer_pem_sha256','0'*64), ('expires_unix',1)]:
    review_provision(dict(reviewed, **{key:value}))
    recovery(b'RECONCILIATION_REQUIRED', before)
    desktop_recovery(b'ReconciliationRequired', before)
review_provision(reviewed)
review.chmod(0o666)
recovery(b'RECONCILIATION_REQUIRED', before)
review.chmod(0o644)
# Observation approval is not a substitute for an activation or import
# approval and cannot promote a merely reviewed leaf.
provision(history_record)
deny()
provision(approved)
review_provision(history_record)
history_provision(history_record)
history_pin.write_bytes(history_pin_bytes)
history_pin.chmod(0o644)
recovery(b'RECONCILIATION_REQUIRED', before)
history_query(b'RECONCILIATION_REQUIRED', before)
desktop_recovery(b'ReconciliationRequired', before)
history.unlink()
history_pin.unlink()
review_provision(reviewed)
assert desktop() == b'Confirmed\\n'
assert intent.is_file() and accepted.is_file()
assert all((target/name).read_bytes() == value for name,value in before.items())
assert set(p.name for p in target.iterdir()) == set(before) | {intent.name,accepted.name}
after = {p.name:p.read_bytes() for p in target.iterdir()}
recovery(b'HISTORICAL_ACCEPTANCE', after)
desktop_recovery(b'HistoricalAcceptance', after)
recovery(b'RECONCILIATION_REQUIRED', after, ordinary=True)
review.unlink()
recovery(b'RECONCILIATION_REQUIRED', after)
desktop_recovery(b'ReconciliationRequired', after)
# Preserve the existing repeat-denial test while the activation policy
# is still valid, before testing absence of all action approvals.
again = call()
assert again.returncode != 0 and not again.stdout
assert desktop() == b'Unconfirmed\\n'
assert {p.name:p.read_bytes() for p in target.iterdir()} == after
# Remove short-lived action approvals. The independent history record may
# verify the original receipt but may not grant any new operation.
policy.unlink()
history_query(b'RECONCILIATION_REQUIRED', after)
with history.open('xb') as output:
    output.write(history_bytes)
history.chmod(0o644)
history_query(b'HISTORICAL_ACCEPTANCE', after)
desktop_recovery(b'ReconciliationRequired', after)
history_pin.write_text('0'*64+'\\n')
history_pin.chmod(0o644)
desktop_recovery(b'ReconciliationRequired', after)
history_pin.write_bytes(history_pin_bytes)
desktop_recovery(b'HistoricalAcceptance', after)
review_pin.unlink()
desktop_recovery(b'HistoricalAcceptance', after)
for key, value in [('purpose','import'), ('uid',uid+1),
                   ('device_id','00000000-0000-7000-8000-000000000001'),
                   ('bundle_path_sha256','0'*64), ('leaf_sha256','0'*64),
                   ('issuer_pem_sha256','0'*64), ('expires_unix',1),
                   ('issued_unix',history_record['expires_unix']), ('extra',True)]:
    history_provision(dict(history_record, **{key:value}))
    history_query(b'RECONCILIATION_REQUIRED', after)
    desktop_recovery(b'ReconciliationRequired', after)
history_provision(history_record)
history.chmod(0o666)
history_query(b'RECONCILIATION_REQUIRED', after)
desktop_recovery(b'ReconciliationRequired', after)
history.chmod(0o644)
history_query(b'HISTORICAL_ACCEPTANCE', after)
desktop_recovery(b'HistoricalAcceptance', after)
# A local withdrawal of the history record is not remote revocation.
history.unlink()
history_query(b'RECONCILIATION_REQUIRED', after)
desktop_recovery(b'ReconciliationRequired', after)
history_pin.unlink()
again = call()
assert again.returncode != 0 and not again.stdout
assert desktop() == b'Unconfirmed\\n'
assert {p.name:p.read_bytes() for p in target.iterdir()} == after
print('PASS: actual non-root Agent independent activation and repeat denial', flush=True)
print('PASS: independently delivered historical observation after action approval withdrawal; denied promotion and mismatches', flush=True)
"""
    # Keep Docker's run attempt number separate from the persisted pair record.
    assert run_id.isdecimal() and attempt.isdecimal()
    name = f"lanveriq-pf01-activate-{run_id}-{attempt}"
    try:
        result = subprocess.run([
            "docker", "run", "--rm", "-i", "--name", name, "--network", "host",
            "--cap-drop", "ALL", "--cap-add", "SETUID", "--cap-add", "SETGID",
            "--cap-add", "DAC_OVERRIDE", "--cap-add", "FOWNER",
            "--security-opt", "no-new-privileges", "--pids-limit", "128", "--memory", "512m",
            "--mount", f"type=bind,src={executable},dst=/mnt/agent,readonly",
            "--mount", f"type=bind,src={activation_bridge},dst=/mnt/activate-bridge,readonly",
            "--mount", f"type=bind,src={review_delivery},dst=/mnt/review-approval,readonly",
            "--mount", f"type=bind,src={review_pin_delivery},dst=/mnt/review-pin,readonly",
            "--mount", f"type=bind,src={history_delivery},dst=/mnt/history-approval,readonly",
            "--mount", f"type=bind,src={history_pin_delivery},dst=/mnt/history-pin,readonly",
            "--mount", f"type=bind,src={Path(ca).resolve()},dst=/mnt/ca,readonly",
            "--mount", f"type=bind,src={approval},dst=/mnt/approval,readonly",
            "--mount", f"type=bind,src={parent},dst=/mnt/data/lanveriq/enrollment",
            image, "/usr/bin/python3", "-c", driver, str(os.getgid()),
        ], input=b"", capture_output=True, check=False, timeout=150)
        marker = b"PASS: actual non-root Agent independent activation and repeat denial\n"
        historical_marker = b"PASS: independently delivered historical observation after action approval withdrawal; denied promotion and mismatches\n"
        if result.returncode or result.stdout != marker + historical_marker:
            # Never echo captured Agent, Docker or Python output: it may
            # contain credential material. Report only an exit code and a
            # fixed driver line number for safe failure localization.
            failure_lines = re.findall(rb'File "<string>", line ([0-9]{1,5}), in [^\r\n]+', result.stderr)
            line = failure_lines[-1].decode("ascii") if failure_lines else "unknown"
            raise SystemExit(f"FAIL: actual independently approved Agent activation/history fixture "
                             f"(exit={result.returncode}; driver_line={line})")
        print(marker.decode("ascii").strip())
        print(historical_marker.decode("ascii").strip())
        print("PASS: same-source desktop activation bridge required separate executable pin and independent approval")
        print("PASS: separate synthetic reviewer delivery and desktop historical recovery on the same TLS identity")
    finally:
        subprocess.run(["docker", "rm", "-f", name], stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, check=False, timeout=15)
        approval.unlink(missing_ok=True)
        issuer_copy.unlink(missing_ok=True)
        review_delivery.unlink(missing_ok=True)
        review_pin_delivery.unlink(missing_ok=True)
        history_delivery.unlink(missing_ok=True)
        history_pin_delivery.unlink(missing_ok=True)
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
                              capture_output=True, check=False, timeout=210)
    marker = b"PASS: restarted native window observed original historical identity without networking"
    ordinary_marker = b"PASS: ordinary no-argument GPUI restart; missing pin denied, approved actual Agent recovery observed; original bundle unchanged"
    # Only forward fixed stage tokens and bounded numeric locations; no raw
    # child output, exception texts, command lines, identities or pixel data.
    stages = rb"PF01_RESTART_STAGE=(?:synthetic_window|ordinary_import|host_preflight|host_material|host_container|oci_setup|oci_account|oci_denied|oci_approved|cli_preflight|window_start|navigation|consent|agent_exec|window_done)"
    failure = rb"PF01_RESTART_FAILURE=(?:recovery_live_smoke|ordinary_recovery_smoke|window_smoke|enrollment_interaction_smoke|ui_interaction_smoke):[0-9]{1,5}"
    exit_code = rb"PF01_RESTART_OCI_EXIT=-?[0-9]{1,3}"
    for line in observed.stdout.splitlines():
        if any(re.fullmatch(pattern, line) for pattern in (stages, failure, exit_code)):
            print(line.decode("ascii"), flush=True)
    if observed.returncode or observed.stdout.splitlines().count(marker) != 1 or observed.stdout.splitlines().count(ordinary_marker) != 1:
        print(f"FAIL: native restart exit={observed.returncode}; synthetic_confirmed={marker in observed.stdout.splitlines()}; ordinary_confirmed={ordinary_marker in observed.stdout.splitlines()}", flush=True)
        raise SystemExit("FAIL: native restart status not confirmed")
    print(marker.decode("ascii"), flush=True)
    print(ordinary_marker.decode("ascii"), flush=True)
assert intent_path.read_bytes() == intent and accepted_path.read_bytes() == accepted
assert hashlib.sha256(key.read_bytes()).digest() == before_key
print("PASS: Rust durable activation intent, exact ACK observation and offline reopen; duplicate refused")
assert sql(f"SELECT enrollment_state FROM devices WHERE id='{device}'") == "active"
assert sql(f"SELECT status FROM device_credentials WHERE device_id='{device}'") == "active"
assert sql("SELECT count(*) FROM devices") == "1"
assert sql("SELECT count(*) FROM enrollment_tokens WHERE consumed_at IS NOT NULL") == "1"

if other_session is not None:
    # Complete the core-only scope/expiry matrix after the original identity
    # is active. All additional records and keys die with this fixture.
    # Never advance the real clock or rewrite a live registration.
    other_material = root / "pf01-other-identity"
    other_material.mkdir(mode=0o700)
    other_key = other_material / "key.pem"
    other_csr = other_material / "request.pem"
    generated = subprocess.run(
        ["/usr/bin/openssl", "req", "-new", "-newkey", "ec",
         "-pkeyopt", "ec_paramgen_curve:P-256", "-nodes", "-sha256",
         "-keyout", str(other_key), "-out", str(other_csr),
         "-subj", "/CN=Synthetic Outside Pending"],
        capture_output=True, check=False, timeout=15)
    assert generated.returncode == 0
    assert stat.S_IMODE(other_key.stat().st_mode) == 0o600
    other_public = other_csr.read_text()

    def issue_other():
        issued = http(console, "/api/v1/enrollments", 201,
                      {"group_id": other_group}, csrf=True, session=other_session)
        assert issued["policy_notice_version"] == 1 and issued["expires_in_seconds"] == 300
        token_id = str(uuid.UUID(issued["token_id"]))
        assert re.fullmatch(r"[A-Za-z0-9_-]{43}", issued["token"])
        assert sql(f"SELECT (consumed_at IS NULL AND expires_at > CURRENT_TIMESTAMP)::int "
                   f"FROM enrollment_tokens WHERE id='{token_id}'") == "1"
        return token_id, issued["token"]

    def request_for(secret):
        return {"schema_version": 1, "token": secret, "agent_version": "0.1.0",
                "os": {"family": "linux", "arch": "x86_64"}, "capabilities": {},
                "csr_pem": other_public, "policy_notice_version": 1}

    expired_id, expired_token = issue_other()
    fresh_request = request_for(expired_token)
    http(enroll, "/api/v1/devices/enroll", 400, dict(fresh_request, policy_notice_version=2))
    http(enroll, "/api/v1/devices/enroll", 400, dict(fresh_request, csr_pem="invalid"))
    assert sql(f"SELECT (consumed_at IS NULL)::int FROM enrollment_tokens WHERE id='{expired_id}'") == "1"
    assert sql("SELECT count(*) FROM devices") == "1"
    # Advance only the fixture row's expiry, not the system/server clock.
    assert sql(f"UPDATE enrollment_tokens SET created_at=CURRENT_TIMESTAMP-INTERVAL '6 minutes', "
               f"expires_at=CURRENT_TIMESTAMP-INTERVAL '1 second' "
               f"WHERE id='{expired_id}' AND consumed_at IS NULL RETURNING id") == expired_id
    http(enroll, "/api/v1/devices/enroll", 403, fresh_request)
    assert sql(f"SELECT (consumed_at IS NULL AND expires_at < CURRENT_TIMESTAMP)::int "
               f"FROM enrollment_tokens WHERE id='{expired_id}'") == "1"
    assert sql("SELECT count(*) FROM devices") == "1"
    del expired_token, fresh_request
    print("PASS: actual TLS unused token rejects wrong notice/CSR without consumption; expired token rejected")

    fresh_id, fresh_token = issue_other()
    other_pending = http(enroll, "/api/v1/devices/enroll", 202, request_for(fresh_token))
    del fresh_token
    other_device = str(uuid.UUID(other_pending["device_id"]))
    assert other_device != device and other_pending["enrollment_state"] == "pending_certificate"
    assert sql(f"SELECT group_id::text FROM devices WHERE id='{other_device}'") == other_group
    assert sql(f"SELECT (consumed_at IS NOT NULL)::int FROM enrollment_tokens WHERE id='{fresh_id}'") == "1"
    other_selection = http(console, "/api/v1/enrollments/selection", 200, session=other_session)
    assert {p["deviceId"] for p in other_selection["pending"]} == {other_device}
    first_selection = http(console, "/api/v1/enrollments/selection", 200)
    assert {g["id"] for g in first_selection["groups"]} == {group}
    assert not first_selection["pending"]
    other_review_path = f"/api/v1/devices/{other_device}/enrollment-csr"
    other_cert_path = f"/api/v1/devices/{other_device}/client-certificates"
    http(console, other_review_path, 404)
    other_review = http(console, other_review_path, 200, session=other_session)
    assert other_review["deviceId"] == other_device and other_review["groupId"] == other_group
    assert other_review["publicPem"] == other_public
    other_ext = other_material / "client.ext"
    other_ext.write_text("basicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature\n"
                         "extendedKeyUsage=clientAuth\nsubjectAltName=URI:urn:uuid:" + other_device + "\n")
    other_leaf = other_material / "leaf.pem"
    generated = subprocess.run(
        ["/usr/bin/openssl", "x509", "-req", "-in", str(other_csr),
         "-CA", str(pki / "approved-client-ca.crt"), "-CAkey", str(pki / "approved-client-ca.key"),
         "-set_serial", "0x" + os.urandom(16).hex(), "-out", str(other_leaf),
         "-days", "1", "-sha256", "-extfile", str(other_ext)],
        capture_output=True, check=False, timeout=15)
    assert generated.returncode == 0
    other_registration = {"csr_sha256": other_review["csrSha256"],
                          "certificate_chain_pem": other_leaf.read_text()}
    http(console, other_cert_path, 404, other_registration, csrf=True)
    assert sql(f"SELECT count(*) FROM device_credentials WHERE device_id='{other_device}'") == "0"
    print("PASS: two real authenticated owners, distinct group identities; cross-group issue/read/register rejected")

    # ConsoleEnrollmentGuardFilter permits 12 operations per actor per
    # minute and 60 globally. This fixture has deliberately exercised many
    # denied and allowed calls. Let the real limiter refill before the next
    # independent phase; no reset, retry on 429, new login or policy override.
    # Keep both actual authenticated sessions and the same reviewed CSR.
    print("CHECK: allow the existing console enrollment budget to refill", flush=True)
    time.sleep(61)
    assert sql(f"SELECT (pending_expires_at > CURRENT_TIMESTAMP)::int "
               f"FROM device_enrollment_csrs WHERE device_id='{other_device}'") == "1"

    # Issue a separate unused token while the issuer still has live scope.
    # Its valid lifetime must not mask a missing consume-time scope check.
    revoked_token_id, revoked_token = issue_other()
    revoked_request = request_for(revoked_token)

    # Revoke the group grant while the CSR is still valid: expiration must
    # not mask a missing live authorization check. Preserve the role id.
    revoked_role = str(uuid.UUID(sql(
        f"DELETE FROM user_role_scopes WHERE user_id='{other_owner}' "
        f"AND device_group_id='{other_group}' RETURNING role_id")))
    assert not http(console, "/api/v1/enrollments/selection", 200, session=other_session)["groups"]
    http(console, "/api/v1/enrollments", 404, {"group_id": other_group},
         csrf=True, session=other_session)
    http(console, other_review_path, 404, session=other_session)
    http(console, other_cert_path, 404, other_registration, csrf=True, session=other_session)
    assert sql(f"SELECT count(*) FROM device_credentials WHERE device_id='{other_device}'") == "0"
    assert sql(f"SELECT (pending_expires_at > CURRENT_TIMESTAMP)::int "
               f"FROM device_enrollment_csrs WHERE device_id='{other_device}'") == "1"
    print("PASS: actual TLS revoked scope rejects issue/read/register while CSR is still valid")
    http(enroll, "/api/v1/devices/enroll", 403, revoked_request)
    assert sql(f"SELECT (consumed_at IS NULL AND expires_at > clock_timestamp())::int "
               f"FROM enrollment_tokens WHERE id='{revoked_token_id}'") == "1"
    assert sql("SELECT count(*) FROM devices") == "2"
    assert sql("SELECT count(*) FROM device_credentials") == "1"
    assert sql(f"SELECT status FROM device_credentials WHERE device_id='{device}'") == "active"
    del revoked_token, revoked_request
    print("PASS: live issuer scope loss denies unused token consumption, preserves existing records")

    # Restore only this synthetic fixture grant to independently exercise
    # CSR expiration with a currently authorized actor. Not product recovery.
    assert sql(f"INSERT INTO user_role_scopes(user_id,role_id,device_group_id) "
               f"VALUES ('{other_owner}','{revoked_role}','{other_group}') "
               f"RETURNING user_id") == other_owner
    restored = http(console, other_review_path, 200, session=other_session)
    assert restored == other_review
    assert sql(f"UPDATE device_enrollment_csrs "
               f"SET requested_at=CURRENT_TIMESTAMP-INTERVAL '25 hours', "
               f"pending_expires_at=CURRENT_TIMESTAMP-INTERVAL '1 second' "
               f"WHERE device_id='{other_device}' RETURNING device_id") == other_device
    http(console, other_review_path, 404, session=other_session)
    http(console, other_cert_path, 404, other_registration, csrf=True, session=other_session)
    selection_after_expiry = http(console, "/api/v1/enrollments/selection", 200, session=other_session)
    assert {g["id"] for g in selection_after_expiry["groups"]} == {other_group}
    assert not selection_after_expiry["pending"]
    # Finish with the original revoked state, without another HTTP request.
    assert sql(f"DELETE FROM user_role_scopes WHERE user_id='{other_owner}' "
               f"AND device_group_id='{other_group}' RETURNING role_id") == revoked_role
    assert sql(f"SELECT count(*) FROM device_credentials WHERE device_id='{other_device}'") == "0"
    assert sql(f"SELECT enrollment_state FROM devices WHERE id='{other_device}'") == "pending_certificate"
    assert sql(f"SELECT (reviewed_by IS NULL)::int FROM device_enrollment_csrs WHERE device_id='{other_device}'") == "1"
    assert sql(f"SELECT count(*) FROM admin_access_log WHERE resource_id='{other_device}' "
               f"AND action='device_certificate.register' AND outcome='allowed'") == "0"
    assert sql("SELECT count(*) FROM devices") == "2"
    assert sql("SELECT count(*) FROM device_credentials") == "1"
    assert sql("SELECT count(*) FROM enrollment_tokens WHERE consumed_at IS NOT NULL") == "2"
    assert sql(f"SELECT status FROM device_credentials WHERE device_id='{device}'") == "active"
    assert hashlib.sha256(key.read_bytes()).digest() == before_key
    assert pending.read_bytes() == before_pending
    assert intent_path.read_bytes() == intent and accepted_path.read_bytes() == accepted
    http(console, "/api/v1/auth/logout", 204, csrf=True, extra=("-X", "POST"), session=other_session)
    http(console, "/api/v1/enrollments/selection", 401, session=other_session)
    print("PASS: actual TLS expired CSR/stale review denied with current grant; original active identity unchanged")

def first_heartbeat():
    # Only the disposable OCI filesystem receives an OS-protected grant.
    # The Agent sees its original read-only bundle and public trust, never
    # the signing key, SQL credentials or any writable enrollment material.
    run = os.environ["GITHUB_RUN_ID"]
    attempt = os.environ["GITHUB_RUN_ATTEMPT"]
    assert run.isdecimal() and attempt.isdecimal() and os.getuid() != 0
    kind = "ordinary" if native_mode == "1" else "pair"
    image = f"lanveriq-pf01-{kind}-ci:{run}-{attempt}"
    executable = Path(rust).resolve().parents[1] / "lanveriq-agent"
    assert executable.is_file() and executable.stat().st_uid == os.getuid()
    epoch = str(uuid.UUID(sql(f"SELECT credential_epoch_id FROM device_credentials "
                              f"WHERE device_id='{device}' AND status='active'")))
    assert sql(f"SELECT count(*) FROM device_heartbeat_request_ids WHERE device_id='{device}'") == "0"
    now = int(time.time())
    grant = {
        "schema_version": 1, "purpose": "first-heartbeat-loopback", "uid": os.getuid(),
        "device_id": device, "credential_epoch_id": epoch, "leaf_sha256": fingerprint,
        "bundle_path_sha256": hashlib.sha256(b"/mnt/data/lanveriq/enrollment/agent").hexdigest(),
        "issuer_pem_sha256": hashlib.sha256(issuer.read_bytes()).hexdigest(),
        "server_ca_sha256": hashlib.sha256(Path(ca).read_bytes()).hexdigest(),
        "policy_version": 1, "issued_unix": now, "expires_unix": now + 120,
    }
    driver = r"""
import json, os, pathlib, pty, sqlite3, subprocess, sys
assert os.getuid() == 0
grant = json.load(sys.stdin)
uid, gid = grant['uid'], int(sys.argv[1])
assert uid > 0 and gid > 0
root = pathlib.Path('/mnt/data/lanveriq')
parent = root / 'enrollment'
issuer = parent / 'reviewed-client-ca.pem'
issuer.write_bytes(pathlib.Path('/mnt/issuer').read_bytes())
for item, mode in [(root, 0o700), (parent, 0o700), (issuer, 0o600)]:
    item.chmod(mode)
    os.chown(item, uid, gid)
etc = pathlib.Path('/etc/lanveriq-agent')
etc.mkdir(mode=0o755, exist_ok=True)
policy = etc / 'enrollment-heartbeat-loopback.json'
ca = etc / 'enrollment-heartbeat-server-ca.pem'
assert not policy.exists() and not ca.exists()
ca.write_bytes(pathlib.Path('/mnt/ca').read_bytes())
ca.chmod(0o644)
cmd = ['/usr/bin/setpriv', '--reuid='+str(uid), '--regid='+str(gid), '--clear-groups',
       '--no-new-privs', '/usr/bin/env', '-i', 'XDG_DATA_HOME=/mnt/data', '/mnt/agent',
       'enrollment-heartbeat-loopback']
master, terminal = pty.openpty()
def pulse(confirm=True, tty=True):
    return subprocess.run(cmd + (['--confirm'] if confirm else []), capture_output=True,
                          stdin=terminal if tty else subprocess.DEVNULL, timeout=32)
def refuse(**options):
    result = pulse(**options)
    assert result.returncode and not result.stdout and not (root / 'agent').exists()
def provide(**changes):
    policy.write_text(json.dumps(dict(grant, **changes)))
    policy.chmod(0o644)
refuse()
provide()
refuse(confirm=False)
refuse(tty=False)
policy.chmod(0o666)
refuse()
for field, value in [('purpose','historical-observation'), ('uid',uid+1),
                     ('leaf_sha256','0'*64), ('issuer_pem_sha256','0'*64),
                     ('bundle_path_sha256','0'*64), ('server_ca_sha256','0'*64),
                     ('expires_unix',1), ('device_id','00000000-0000-7000-8000-000000000001')]:
    provide(**{field:value})
    refuse()
provide(credential_epoch_id='00000000-0000-7000-8000-000000000002')
denied = pulse()
assert denied.returncode and b'CREDENTIAL_EPOCH_REJECTED' in denied.stderr
assert not (root / 'agent').exists()
provide()
result = pulse()
assert result.returncode == 0 and result.stdout == b'ACKNOWLEDGED\n'
db = root / 'agent/outbox.sqlite'
assert db.stat().st_uid == uid and db.stat().st_mode & 0o777 == 0o600
before = db.read_bytes()
again = pulse()
assert again.returncode and not again.stdout and before == db.read_bytes()
with sqlite3.connect(db.as_uri()+'?mode=ro&immutable=1',uri=True) as conn:
    owner, checkpoint, generation = conn.execute(
        'SELECT device_id,state_json,generation FROM heartbeat_schedule_checkpoint').fetchone()
    record = json.loads(checkpoint)
    assert generation == 2 and owner == record['device_id'] == grant['device_id']
    assert record['last_acknowledged_at'] and record['pending_request_id'] is None
    assert record['halted'] is None
    for table in ('inventory_latest_state','inventory_pending','outbox_events'):
        assert conn.execute('SELECT count(*) FROM '+table).fetchone() == (0,)
print('FIRST_HEARTBEAT_VERIFIED')
"""
    name = f"lanveriq-so01-heartbeat-{run}-{attempt}"
    try:
        out = subprocess.run([
            "docker", "run", "--rm", "-i", "--name", name, "--network", "host",
            "--cap-drop", "ALL", "--cap-add", "SETUID", "--cap-add", "SETGID",
            "--cap-add", "CHOWN", "--cap-add", "DAC_OVERRIDE", "--cap-add", "FOWNER",
            "--security-opt", "no-new-privileges", "--pids-limit", "128", "--memory", "512m",
            "--mount", f"type=bind,src={executable},dst=/mnt/agent,readonly",
            "--mount", f"type=bind,src={bundle},dst=/mnt/data/lanveriq/enrollment/agent,readonly",
            "--mount", f"type=bind,src={issuer},dst=/mnt/issuer,readonly",
            "--mount", f"type=bind,src={Path(ca).resolve()},dst=/mnt/ca,readonly",
            image, "/usr/bin/python3", "-c", driver, str(os.getgid()),
        ], input=json.dumps(grant).encode(), capture_output=True, timeout=100)
        if out.returncode or out.stdout != b"FIRST_HEARTBEAT_VERIFIED\n":
            lines = re.findall(rb'File "<string>", line ([0-9]{1,5}), in ', out.stderr)
            line = lines[-1].decode("ascii") if lines else "unknown"
            raise SystemExit(f"FAIL: first heartbeat OCI exit={out.returncode} driver_line={line}")
    finally:
        subprocess.run(["docker", "rm", "-f", name], stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, check=False, timeout=15)
    assert sql(f"SELECT count(*) FROM device_heartbeat_request_ids WHERE device_id='{device}'") == "1"
    assert sql(f"SELECT count(*) FROM device_heartbeat_request_ids WHERE device_id='{device}' "
               f"AND credential_epoch_id='{epoch}' AND client_cert_sha256_fingerprint='{fingerprint}'") == "1"
    assert intent_path.read_bytes() == intent and accepted_path.read_bytes() == accepted
    assert hashlib.sha256(key.read_bytes()).digest() == before_key
    print("PASS: actual first heartbeat CLI, current mTLS epoch, exact SQLite ACK, no inventory or replay")


if browser:
    browser.expect_connectivity(device, "offline", "离线", heartbeat_received=False)
if browser or os.environ.get("LANVERIQ_SYNTHETIC_PF01_ACTUAL_AGENT") == "1":
    first_heartbeat()
if browser:
    browser.expect_connectivity(device, "online", "在线", heartbeat_received=True)
    assert sql(f"""
        WITH aged AS (
            UPDATE device_heartbeat_latest SET received_at=clock_timestamp()-interval '301 seconds'
            WHERE device_id='{device}' RETURNING device_id
        ) SELECT count(*) FROM aged
    """) == "1"
    browser.expect_connectivity(device, "offline", "离线", heartbeat_received=True)
    browser.finish(device)
    print("PASS: one enrolled device, durable exact heartbeat and Chromium online/aged-offline state")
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
