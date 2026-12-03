#!/usr/bin/env python3
"""MVP-15 Plan A owner-only foreground heartbeat, not a deployment tool."""
import argparse
import getpass
import fcntl
import stat
import hashlib
import http.client
import importlib.util
import json
import os
from pathlib import Path
import re
import signal
import socket
import sqlite3
from contextlib import closing, contextmanager
import ssl
import subprocess
import sys
import uuid

spec = importlib.util.spec_from_file_location("owner_web", Path(__file__).resolve().parents[1] / "apps/web/tools/local-owner-web.py")
web = importlib.util.module_from_spec(spec)
spec.loader.exec_module(web)
require = web.require
HOST = "agent.lanveriq.internal"


def xdg(name, default):
    path = Path(os.environ.get(name, str(Path.home() / default)))
    require(path.is_absolute(), "Invalid XDG root")
    return path / "lanveriq"


def private_file(path):
    web.private_dir(path.parent)
    require(path.is_absolute() and path.resolve(strict=True) == path
            and path.is_file() and not path.is_symlink()
            and path.stat().st_uid == os.getuid() and path.stat().st_nlink == 1
            and not path.stat().st_mode & 0o077, "Existing private file required")


def device_id(value):
    parsed = uuid.UUID(value)
    require(parsed.int != 0 and str(parsed) == value, "Invalid existing device ID")
    return value


def load_profile(path):
    private_file(path)
    require(path.stat().st_size <= 16384, "Invalid profile size")
    import tomllib
    result = tomllib.loads(path.read_text())
    require(set(result) == {"schema_version", "device_id", "policy_version", "state_file",
                            "ca_pem", "identity_pem", "approved_ca_sha256"}
            and result["schema_version"] == 2
            and type(result["policy_version"]) is int and result["policy_version"] > 0,
            "Invalid Plan A profile")
    device_id(result["device_id"])
    agent = xdg("XDG_DATA_HOME", ".local/share") / "agent"
    selected, _ = selected_database(agent, Path(result["state_file"]))
    require(selected == result["device_id"], "Profile device and database directory differ")
    private_file(Path(result["identity_pem"]))
    require(Path(result["ca_pem"]).is_absolute(), "Absolute approved CA required")
    return result


def tls_context(profile, authenticated=True):
    ca = Path(profile["ca_pem"])
    require(ca.is_file() and not ca.is_symlink() and ca.stat().st_size <= 262144,
            "Existing public CA required")
    data = ca.read_text()
    require(re.fullmatch(r"\s*-----BEGIN CERTIFICATE-----\s+[A-Za-z0-9+/=\r\n]+-----END CERTIFICATE-----\s*", data),
            "Expected one approved CA certificate")
    digest = hashlib.sha256(ssl.PEM_cert_to_DER_cert(data.strip())).hexdigest()
    require(re.fullmatch(r"[a-f0-9]{64}", profile["approved_ca_sha256"])
            and digest == profile["approved_ca_sha256"], "Approved CA digest mismatch")
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.minimum_version = context.maximum_version = ssl.TLSVersion.TLSv1_3
    context.load_verify_locations(cadata=data)
    if authenticated:
        context.load_cert_chain(profile["identity_pem"])
    return context


def status(context, path, method="GET"):
    with socket.create_connection(("127.0.0.1", 443), timeout=5) as raw:
        with context.wrap_socket(raw, server_hostname=HOST) as tls:
            conn = http.client.HTTPSConnection(HOST, timeout=5, context=context)
            conn.sock = tls
            conn.request(method, path)
            result = conn.getresponse().status
            conn.close()
            return result


def closed(context, device):
    path = f"/api/v1/devices/{device}/heartbeats"
    # A deliberately empty body is not a valid heartbeat. Verify both exact
    # methods are closed without generating any valid business request.
    return (status(context, path + "/credential-epoch") == 503
            and status(context, path, "POST") == 503)


def recover(config, container, state, context, device):
    web.private_dir(state)
    private_file(state / "record.json")
    private_file(state / "Caddyfile.original")
    record = json.loads((state / "record.json").read_text())
    original = (state / "Caddyfile.original").read_bytes()
    require(record["container"] == web.mounted(config, container)
            and record["config"] == str(config) and record["device"] == device
            and web.digest(original) == record["original"], "Recovery identity mismatch")
    current = config.read_bytes()
    require(current == original or web.digest(current) == record["active"],
            "Shared Caddyfile changed; preserve backup and stop")
    if current != original:
        web.replace_checked(config, current, original)
    require(web.docker(container, "cat", "/etc/caddy/Caddyfile") == original,
            "Restored Caddyfile differs in container")
    web.validate(container)
    web.reload(container)
    web.wait_for(lambda: closed(context, device), "Restored Agent 503 not verified")
    import secrets
    state.rename(state.with_name(state.name + ".closed-" + secrets.token_hex(6)))
    print("CADDY_HEARTBEAT_CLEANUP=PASS", flush=True)


def selected_database(agent, database):
    """An explicit selection never falls back to the old global outbox."""
    require(database.is_absolute() and database.name == "outbox.db"
            and database.parent.parent == agent / "devices",
            "Select an existing device-scoped outbox.db")
    device = device_id(database.parent.name)
    private_file(database)
    return device, database


def openssl(*args):
    result = subprocess.run(["openssl", *args], capture_output=True, timeout=10)
    require(result.returncode == 0, "LOCAL_CERTIFICATE_CHECK_FAILED")
    return result.stdout


def identity_candidates(data, config):
    # Only established owner paths; no recursive key search, no copying keys.
    candidates = {}
    for identity in (config / "agent/device-identity.pem", data / "pki/agent-identity.pem"):
        if not identity.exists() and not identity.is_symlink():
            continue
        private_file(identity)
        der = openssl("x509", "-in", str(identity), "-outform", "DER")
        san = openssl("x509", "-in", str(identity), "-noout", "-ext", "subjectAltName")
        match = re.fullmatch(rb"X509v3 Subject Alternative Name:[^\n]*\n\s*URI:urn:uuid:([0-9a-f-]{36})\s*", san)
        require(match is not None, "IDENTITY_SAN_NOT_CANONICAL")
        device = device_id(match[1].decode())
        database = data / "agent/devices" / device / "outbox.db"
        if not database.exists() and not database.is_symlink():
            continue
        selected_database(data / "agent", database)
        fingerprint = hashlib.sha256(der).hexdigest()
        # Identical leaf copies are not different identities; prefer config copy.
        candidates.setdefault((device, fingerprint), {
            "device_id": device, "state_file": str(database), "identity_pem": str(identity)})
    require(bool(candidates), "NO_EXISTING_DEVICE_IDENTITY_AND_DATABASE_MATCH")
    return candidates


def local_database_password(config):
    # Use the existing documented personal PG18 container, never search
    # arbitrary Docker hosts or use Spring's production connection settings.
    require(not os.environ.get("DOCKER_HOST") and not os.environ.get("DOCKER_CONTEXT"),
            "EXPLICIT_DOCKER_OVERRIDE_NOT_SUPPORTED")
    endpoint = web.command("docker", "context", "inspect", "--format",
                           "{{.Endpoints.docker.Host}}").decode().strip()
    require(endpoint.startswith("unix:///") and "\n" not in endpoint,
            "LOCAL_DOCKER_CONTEXT_REQUIRED")
    require(web.command("docker", "inspect", "-f", "{{.State.Running}}",
                        "spark-postgres").strip() == b"true", "LOCAL_POSTGRES_NOT_RUNNING")
    secret = config / "server/secrets/LANVERIQ_DB_PASSWORD"
    if secret.exists() or secret.is_symlink():
        private_file(secret)
        require(secret.stat().st_size <= 4096, "INVALID_LOCAL_DATABASE_PASSWORD_FILE")
        password = secret.read_text().rstrip("\n")
    else:
        password = getpass.getpass("Existing local PostgreSQL password (once): ")
    require(0 < len(password) <= 4096 and "\n" not in password and "\r" not in password
            and "\0" not in password, "INVALID_LOCAL_DATABASE_PASSWORD")
    return password


def local_read_query(password, query):
    # Password is passed only on stdin to the fixed local container, never
    # command arguments, output, a new file, or a persisted environment.
    result = subprocess.run(["docker", "exec", "-i", "spark-postgres", "sh", "-c",
        "IFS= read -r PGPASSWORD && export PGPASSWORD && "
        "exec psql -X -w -qAt -h 127.0.0.1 -U lanveriq -d lanveriq "
        "-v ON_ERROR_STOP=1 -f -"], input=(password + "\n" + query).encode(),
        capture_output=True, timeout=20)
    require(result.returncode == 0, "LOCAL_POSTGRES_READ_ONLY_CHECK_FAILED")
    return result.stdout.decode().splitlines()


def credential_rows(candidates, config, renewal=False, password=None):
    if password is None:
        password = local_database_password(config)
    values = []
    for i, (device, fingerprint) in enumerate(candidates):
        device_id(device)
        require(re.fullmatch(r"[a-f0-9]{64}", fingerprint), "INVALID_LOCAL_FINGERPRINT")
        values.append(f"({i}, '{device}'::uuid, '{fingerprint}')")
    renewal_guard = """WHEN c.expires_at<=now() AND (
      NOT EXISTS (SELECT 1 FROM public.device_groups g WHERE g.id=d.group_id AND g.name='local-test-devices')
      OR EXISTS (SELECT 1 FROM public.device_heartbeat_request_ids h WHERE h.device_id=d.id)
      OR (SELECT count(*) FROM public.device_credentials p WHERE p.device_id=d.id AND p.status='active')<>1
      OR EXISTS (SELECT 1 FROM public.device_credentials p WHERE p.device_id=d.id AND p.status='pending')
      OR EXISTS (SELECT 1 FROM public.device_heartbeat_latest h WHERE h.device_id=d.id)
    ) THEN 'RENEWAL_SCOPE_OR_HISTORY_BLOCKED'""" if renewal else ""
    query = """BEGIN READ ONLY;
SELECT CASE WHEN current_database()='lanveriq' AND current_user='lanveriq'
 AND current_setting('server_version_num')::integer BETWEEN 180000 AND 189999
 AND current_setting('transaction_read_only')='on' THEN 'DB_OK' ELSE 'DB_DENIED' END;
WITH candidate(idx, device_id, fp) AS (VALUES """ + ",".join(values) + """)
SELECT x.idx || ':' || CASE
 WHEN d.id IS NULL OR c.id IS NULL THEN 'UNREGISTERED'
 WHEN d.enrollment_state <> 'active' OR d.revoked_at IS NOT NULL
   OR c.status <> 'active' OR c.revoked_at IS NOT NULL THEN 'INACTIVE_OR_REVOKED'
 WHEN c.issued_at > now() THEN 'NOT_YET_VALID'
 WHEN c.credential_epoch_id IS NULL
   OR c.credential_epoch_id = '00000000-0000-0000-0000-000000000000'::uuid THEN 'NO_EPOCH'
 """ + renewal_guard + """
 WHEN c.expires_at <= now() THEN 'EXPIRED'
 ELSE 'ACTIVE' END
FROM candidate x LEFT JOIN public.devices d ON d.id=x.device_id
LEFT JOIN public.device_credentials c ON c.device_id=d.id AND c.client_cert_sha256_fingerprint=x.fp
ORDER BY x.idx;
COMMIT;
"""
    return local_read_query(password, query)

def select_registered(candidates, rows, required_state="ACTIVE"):
    require(rows and rows[0] == "DB_OK" and len(rows) == len(candidates) + 1,
            "LOCAL_POSTGRES_IDENTITY_CHECK_UNVERIFIED")
    states = []
    for i, row in enumerate(rows[1:]):
        match = re.fullmatch(r"([0-9]+):(UNREGISTERED|INACTIVE_OR_REVOKED|NOT_YET_VALID|EXPIRED|NO_EPOCH|ACTIVE|RENEWAL_SCOPE_OR_HISTORY_BLOCKED)", row)
        require(match is not None and int(match[1]) == i, "LOCAL_POSTGRES_IDENTITY_CHECK_UNVERIFIED")
        states.append(match[2])
    # Never choose between multiple registered device identities, even if
    # one has expired. Owner scope is one preapproved test device only.
    matches = [i for i, state in enumerate(states) if state != "UNREGISTERED"]
    require(len(matches) == 1, "NO_UNIQUE_REGISTERED_TEST_IDENTITY")
    index = matches[0]
    require(states[index] == required_state, "DEVICE_CREDENTIAL_" + states[index])
    return list(candidates.values())[index].copy()


def check_leaf(value):
    identity = Path(value["identity_pem"])
    private_file(identity)
    result = subprocess.run(["openssl", "x509", "-in", str(identity), "-checkend", "0", "-noout"],
                            capture_output=True, timeout=10)
    require(result.returncode == 0, "DEVICE_LEAF_EXPIRED_OR_INVALID")
    # SSL verifies certificate/key consistency; the server performs actual
    # PKIX, current epoch, revocation and device authorization on every send.
    tls_context(value)


def discover_profile():
    data = xdg("XDG_DATA_HOME", ".local/share")
    config = xdg("XDG_CONFIG_HOME", ".config")
    pin = config / "agent/edge-ca.sha256"
    require(pin.is_file(), "APPROVED_EDGE_CA_PIN_MISSING")
    private_file(pin)
    ca = data / "pki/edge-ca.crt"
    value = {"schema_version": 2, "policy_version": 1,
             "ca_pem": str(ca), "approved_ca_sha256": pin.read_text().strip()}
    tls_context(value, False)
    print("EDGE_CA=PASS", flush=True)
    candidates = identity_candidates(data, config)
    print("LOCAL_IDENTITY_CANDIDATES=PASS", flush=True)
    value.update(select_registered(candidates, credential_rows(candidates, config)))
    check_leaf(value)
    print("REGISTERED_DEVICE_AND_CREDENTIAL=PASS", flush=True)
    return value


def clean_renewal_store(database, device):
    """Read-only evidence for first-use renewal. Never open a live WAL."""
    inspector_path = (Path(__file__).resolve().parents[1] / "apps/agent/tools/linux"
                      / "inspect-local-heartbeat-readiness.py")
    inspector_spec = importlib.util.spec_from_file_location("heartbeat_readiness", inspector_path)
    inspector = importlib.util.module_from_spec(inspector_spec)
    inspector_spec.loader.exec_module(inspector)
    private_file(database)
    def snapshot():
        try:
            return inspector.snapshot(database)
        except inspector.Blocked as exc:
            raise RuntimeError("RENEWAL_" + str(exc)) from exc
    before = snapshot()
    with closing(sqlite3.connect(database.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        db.execute("PRAGMA query_only=ON")
        db.execute("PRAGMA trusted_schema=OFF")
        require(db.execute("SELECT singleton,device_id FROM inventory_latest_state").fetchall()
                == [(1, device)], "RENEWAL_DATABASE_DEVICE_MISMATCH")
        for table in ("outbox_events", "inventory_pending", "collection_gaps", "upload_batches",
                      "heartbeat_schedule_checkpoint", "heartbeat_credential_pin",
                      "heartbeat_reviewer_public_key_pin", "heartbeat_first_pin_review_usage"):
            require(db.execute(f"SELECT count(*) FROM {table}").fetchone() == (0,),
                    "RENEWAL_PENDING_OR_HEARTBEAT_HISTORY")
        columns = {r[1] for r in db.execute("PRAGMA table_info(agent_state)")}
        markers = ("heartbeat_schedule_seen", "heartbeat_credential_pin_seen",
                   "heartbeat_reviewer_public_key_seen", "heartbeat_first_pin_review_seen")
        require(set(markers) <= columns, "RENEWAL_SCHEMA_UNVERIFIED")
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_schema WHERE type='table'")}
        has_local = "local_development_heartbeat_seen" in columns
        require(has_local == ("local_development_heartbeat" in tables), "RENEWAL_SCHEMA_UNVERIFIED")
        if has_local:
            markers += ("local_development_heartbeat_seen",)
            require(db.execute("SELECT count(*) FROM local_development_heartbeat").fetchone() == (0,),
                    "RENEWAL_PENDING_OR_HEARTBEAT_HISTORY")
        require(db.execute("SELECT singleton," + ",".join(markers) + " FROM agent_state").fetchall()
                == [(1,) + (0,) * len(markers)], "RENEWAL_HEARTBEAT_HISTORY_MARKER")
    require(snapshot() == before, "RENEWAL_DATABASE_CHANGED")


def renewal_plan():
    """Planning only: no signing, file writes, PG mutation or network ingress."""
    data = xdg("XDG_DATA_HOME", ".local/share")
    config = xdg("XDG_CONFIG_HOME", ".config")
    candidates = identity_candidates(data, config)
    value = select_registered(candidates, credential_rows(candidates, config, renewal=True),
                              required_state="EXPIRED")
    print("REGISTERED_EXPIRED_IDENTITY=PASS", flush=True)
    require(input("Confirm all writers of the existing Agent database are stopped? Type yes: ") == "yes",
            "RENEWAL_WRITERS_NOT_CONFIRMED_STOPPED")
    try:
        clean_renewal_store(Path(value["state_file"]), value["device_id"])
    except (OSError, sqlite3.Error) as exc:
        raise RuntimeError("RENEWAL_DATABASE_READ_ONLY_CHECK_FAILED") from exc
    print("FIRST_USE_SQLITE_HISTORY_CHECK=PASS", flush=True)
    print("RENEWAL_PLAN=READY_FOR_SEPARATE_REVIEW; NO_SIGNING_OR_MUTATION", flush=True)


def configure(path):
    require(not path.exists() and not path.is_symlink(), "Existing profile; use run or doctor")
    value = discover_profile()
    require(input("Confirm the uniquely matched, previously approved test device and local policy version 1? Type yes: ") == "yes",
            "Owner confirmation required")
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    web.private_dir(path.parent)
    with path.open("x") as f:
        for key, item in value.items():
            f.write(f"{key} = {json.dumps(item)}\n")
    print("PROFILE_READY=PASS; no service or database changed")


@contextmanager
def operation_lock(config_agent):
    """Serialize only cooperating local owner tools; never claims OS-wide writer exclusion."""
    web.private_dir(config_agent)
    path = config_agent / "local-operation.lock"
    fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        info = os.fstat(fd)
        require(stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid()
                and info.st_nlink == 1 and not info.st_mode & 0o077,
                "UNSAFE_LOCAL_OPERATION_LOCK")
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise RuntimeError("LOCAL_OPERATION_ALREADY_RUNNING") from exc
        yield
    finally:
        os.close(fd)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("doctor", "renewal-plan", "configure", "run", "recover"))
    args = parser.parse_args()
    require(os.getuid() != 0 and sys.stdin.isatty() and not os.environ.get("CI")
            and os.environ.get("GITHUB_ACTIONS") != "true", "Interactive local owner only")
    os.umask(0o077)
    if args.action in ("doctor", "renewal-plan"):
        dispatch(args)
    else:
        with operation_lock(xdg("XDG_CONFIG_HOME", ".config") / "agent"):
            dispatch(args)


def dispatch(args):
    profile_path = xdg("XDG_CONFIG_HOME", ".config") / "agent/heartbeat-local.toml"
    state = xdg("XDG_STATE_HOME", ".local/state") / "acceptance/mvp15-heartbeat"
    renewal_state = xdg("XDG_CONFIG_HOME", ".config") / "agent/renewal-pending"
    require(not renewal_state.exists() and not renewal_state.is_symlink(),
            "LOCAL_RENEWAL_PENDING; complete independent renewal recovery first")
    if args.action == "renewal-plan":
        require(not state.exists() and not state.is_symlink(), "Existing heartbeat session; recover first")
        renewal_plan()
        return
    if args.action == "doctor":
        discover_profile()
        print("IDENTITY_PREFLIGHT=PASS; no service or database changed")
        return
    if args.action == "configure" or (args.action == "run" and not profile_path.exists()):
        require(not state.exists(), "Existing heartbeat session; recover first")
        configure(profile_path)
        if args.action == "configure":
            return
    profile = load_profile(profile_path)
    context = tls_context(profile)
    settings = web.read_profile(web.profile_location())
    config = Path(settings["caddyfile"]).resolve(strict=True)
    container = settings["container"]
    require(re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*", container), "Invalid Caddy container")
    device = profile["device_id"]
    if args.action == "recover":
        recover(config, container, state, context, device)
        return
    require(not state.exists() and not state.is_symlink(), "Existing heartbeat session; recover first")
    check_leaf(profile)
    root = Path(web.command("git", "rev-parse", "--show-toplevel").decode().strip())
    sha = web.command("git", "-C", str(root), "rev-parse", "HEAD").decode().strip()
    require(web.command("git", "-C", str(root), "branch", "--show-current").strip() == b"main",
            "Expected main branch")
    for rel in ("apps/web/tools/local-owner-web.py", "tools/local-owner-heartbeat.py"):
        require(web.command("git", "-C", str(root), "show", f"{sha}:{rel}")
                == (root / rel).read_bytes(), "Use committed helpers only")
    require(not web.command("git", "-C", str(root), "status", "--porcelain",
                            "--untracked-files=normal", "--", "apps/agent"),
            "Review local Agent source changes first")
    require(input("All writers of the existing Agent DB stopped; approve one local heartbeat session? Type yes: ")
            == "yes", "Explicit session approval required")
    # Compile before opening any route. No network dependency installation.
    agent = root / "apps/agent"
    build = ["cargo", "+1.100.0", "build", "--locked", "--offline", "--example",
             "local_heartbeat_session"]
    require(subprocess.run(build, cwd=agent).returncode == 0, "Offline Agent build failed")
    require(web.ports(443, True) and web.ports(8443, True), "Expected loopback Caddy and dedicated Spring")
    cid = web.mounted(config, container)
    original = config.read_bytes()
    require(web.docker(container, "cat", "/etc/caddy/Caddyfile") == original,
            "Container config does not match host")
    updated = web.render_heartbeat(original, device)
    web.validate(container)
    require(closed(context, device), "Existing Agent HTTPS baseline is not closed")
    state.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    state.mkdir(mode=0o700)
    (state / "Caddyfile.original").write_bytes(original)
    (state / "record.json").write_text(json.dumps({
        "config": str(config), "container": cid, "device": device,
        "original": web.digest(original), "active": web.digest(updated)}))
    child = None
    try:
        require(web.mounted(config, container) == cid, "Container changed")
        web.replace_checked(config, original, updated)
        require(web.docker(container, "cat", "/etc/caddy/Caddyfile") == updated,
                "Container config mismatch")
        web.validate(container)
        web.reload(container)
        path = f"/api/v1/devices/{device}/heartbeats"
        web.wait_for(lambda: status(context, path + "/credential-epoch") == 200,
                     "Active current credential epoch GET failed")
        other = "00000000-0000-7000-8000-000000000000"
        require(status(context, f"/api/v1/devices/{other}/heartbeats/credential-epoch") == 503
                and status(context, f"/api/v1/devices/{other}/heartbeats", "POST") == 503
                and status(context, path) == 503
                and status(context, path + "/requests/" + other) == 503,
                "Restricted route negative failed")
        try:
            status(tls_context(profile, False), path + "/credential-epoch")
        except ssl.SSLError:
            pass
        else:
            raise RuntimeError("Missing certificate was not rejected")
        print("HEARTBEAT_EDGE=PASS; Ctrl+C stops the session and closes the route", flush=True)
        child = subprocess.Popen(
            ["cargo", "+1.100.0", "run", "--locked", "--offline", "--example",
             "local_heartbeat_session", "--", "--approve-local-session", "--profile", str(profile_path)],
            cwd=agent, start_new_session=True)
        try:
            code = child.wait()
        except KeyboardInterrupt:
            os.killpg(child.pid, signal.SIGTERM)
            code = child.wait(timeout=45)
        require(code == 0, "Agent session refused or uncertain")
    finally:
        if child is not None and child.poll() is None:
            os.killpg(child.pid, signal.SIGTERM)
            try:
                child.wait(timeout=45)
            except subprocess.TimeoutExpired:
                os.killpg(child.pid, signal.SIGKILL)
                child.wait()
        recover(config, container, state, context, device)
    print("NEXT: Stop dedicated IDEA and Web when finished; ordinary Spring flags remain OFF")


if __name__ == "__main__":
    def terminate(_signum, _frame):
        raise KeyboardInterrupt()
    signal.signal(signal.SIGTERM, terminate)
    try:
        main()
    except (Exception, KeyboardInterrupt) as exc:
        print("STOP: " + (str(exc) if type(exc) is RuntimeError else type(exc).__name__),
              file=sys.stderr)
        sys.exit(2)
