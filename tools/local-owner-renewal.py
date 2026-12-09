#!/usr/bin/env python3
"""Owner-only first-use local test leaf renewal candidate; never a service/issuer API."""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import secrets
import ssl
import subprocess
import sys

spec = importlib.util.spec_from_file_location("heartbeat", Path(__file__).with_name("local-owner-heartbeat.py"))
hb = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hb)
require = hb.require
ROOT = Path(__file__).resolve().parents[1]
SERVER = ROOT / "apps/server"
HEX = re.compile(r"[0-9a-f]{64}")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def crypto(*args, data=None):
    result = subprocess.run(["openssl", *args], input=data, capture_output=True, timeout=15)
    require(result.returncode == 0, "RENEWAL_CRYPTO_VALIDATION_FAILED")
    return result.stdout


def fingerprint(path):
    return digest(crypto("x509", "-in", str(path), "-outform", "DER"))


def public_key(path):
    return crypto("pkey", "-pubin", "-outform", "DER",
                  data=crypto("x509", "-in", str(path), "-noout", "-pubkey"))


def private_public_key(path):
    return crypto("pkey", "-in", str(path), "-passin", "pass:", "-pubout", "-outform", "DER")


def sync_dir(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def write_new(path, data):
    with path.open("xb") as out:
        os.fchmod(out.fileno(), 0o600)
        out.write(data)
        out.flush()
        os.fsync(out.fileno())
    sync_dir(path.parent)


def sql_identity(device, fp):
    hb.device_id(device)
    require(HEX.fullmatch(fp), "RENEWAL_INVALID_FINGERPRINT")
    return f"'{device}'::uuid", f"'{fp}'"


DB_GUARD = """SELECT CASE WHEN current_database()='lanveriq' AND current_user='lanveriq'
 AND session_user=current_user AND current_schema()='public'
 AND current_setting('server_version_num')::integer BETWEEN 180000 AND 189999
 AND current_setting('transaction_read_only')='on'
 AND EXISTS (SELECT 1 FROM pg_roles WHERE rolname=current_user AND NOT rolsuper
 AND NOT rolcreatedb AND NOT rolcreaterole AND NOT rolreplication AND NOT rolbypassrls)
 AND EXISTS (SELECT 1 FROM pg_database WHERE datname=current_database()
 AND pg_get_userbyid(datdba)=current_user AND datacl IS NOT NULL
 AND NOT EXISTS (SELECT 1 FROM aclexplode(datacl) WHERE grantee=0))
 THEN 'DB_OK' ELSE 'DB_DENIED' END;
"""


def query(password, statement):
    rows = hb.local_read_query(password, "BEGIN READ ONLY;\n" + DB_GUARD + statement + "\nCOMMIT;\n")
    require(len(rows) == 2 and rows[0] == "DB_OK", "RENEWAL_LOCAL_DATABASE_ROLE_UNVERIFIED")
    return rows[1]


def old_binding(password, device, fp):
    d, f = sql_identity(device, fp)
    row = query(password, f"""
SELECT c.credential_epoch_id || '|' || c.issuer_id || '|' || trim(c.csr_spki_digest)
FROM public.device_credentials c JOIN public.devices d ON d.id=c.device_id
JOIN public.device_groups g ON g.id=d.group_id
WHERE d.id={d} AND c.client_cert_sha256_fingerprint={f}
 AND g.name='local-test-devices' AND d.enrollment_state='active' AND d.revoked_at IS NULL
 AND c.status='active' AND c.revoked_at IS NULL AND c.issued_at<=now() AND c.expires_at<=now()
 AND (SELECT count(*) FROM public.device_credentials x WHERE x.device_id=d.id AND x.status='active')=1
 AND NOT EXISTS (SELECT 1 FROM public.device_credentials x WHERE x.device_id=d.id AND x.status='pending')
 AND NOT EXISTS (SELECT 1 FROM public.device_heartbeat_request_ids h WHERE h.device_id=d.id)
 AND NOT EXISTS (SELECT 1 FROM public.device_heartbeat_latest h WHERE h.device_id=d.id);
""")
    parts = row.split("|")
    require(len(parts) == 3 and HEX.fullmatch(parts[1]) and HEX.fullmatch(parts[2]),
            "RENEWAL_OLD_ISSUER_OR_SPKI_UNVERIFIED")
    return hb.device_id(parts[0]), parts[1], parts[2]


def proof(password, record):
    d, old = sql_identity(record["device"], record["old_fingerprint"])
    _, new = sql_identity(record["device"], record["new_fingerprint"])
    epoch = hb.device_id(record["old_epoch"])
    require(old != new, "RENEWAL_LEAF_NOT_CHANGED")
    return query(password, f"""
SELECT CASE WHEN EXISTS (
 SELECT 1 FROM public.devices d JOIN public.device_groups g ON g.id=d.group_id
 JOIN public.device_credentials o ON o.device_id=d.id
 JOIN public.device_credentials n ON n.device_id=d.id
 WHERE d.id={d} AND d.enrollment_state='active' AND d.revoked_at IS NULL
 AND g.name='local-test-devices'
 AND o.client_cert_sha256_fingerprint={old} AND o.credential_epoch_id='{epoch}'::uuid
 AND o.status='revoked' AND o.revoked_at IS NOT NULL AND o.expires_at<=o.revoked_at
 AND n.client_cert_sha256_fingerprint={new} AND n.status='active' AND n.revoked_at IS NULL
 AND n.credential_epoch_id<>o.credential_epoch_id AND n.issued_at<=now() AND n.expires_at>now()
 AND n.issuer_id=o.issuer_id AND n.csr_spki_digest=o.csr_spki_digest
 AND (SELECT count(*) FROM public.device_credentials x WHERE x.device_id=d.id AND x.status='active')=1
 AND NOT EXISTS (SELECT 1 FROM public.device_credentials x WHERE x.device_id=d.id AND x.status='pending')
 AND NOT EXISTS (SELECT 1 FROM public.device_heartbeat_request_ids h WHERE h.device_id=d.id)
 AND NOT EXISTS (SELECT 1 FROM public.device_heartbeat_latest h WHERE h.device_id=d.id)
 AND (SELECT count(*) FROM public.admin_access_log a
 WHERE a.resource_id=d.id AND a.device_group_id=d.group_id AND a.outcome='allowed'
 AND a.action='local_certificate.renew:' || o.id || ':' || n.id)=1
 ) THEN 'COMMITTED'
 WHEN EXISTS (
 SELECT 1 FROM public.devices d JOIN public.device_groups g ON g.id=d.group_id
 JOIN public.device_credentials o ON o.device_id=d.id
 WHERE d.id={d} AND d.enrollment_state='active' AND d.revoked_at IS NULL
 AND g.name='local-test-devices' AND o.client_cert_sha256_fingerprint={old}
 AND o.credential_epoch_id='{epoch}'::uuid AND o.status='active' AND o.revoked_at IS NULL
 AND o.expires_at<=now()
 AND (SELECT count(*) FROM public.device_credentials x WHERE x.device_id=d.id AND x.status='active')=1
 AND NOT EXISTS (SELECT 1 FROM public.device_credentials x WHERE x.device_id=d.id AND
 (x.status='pending' OR x.client_cert_sha256_fingerprint={new}))
 AND NOT EXISTS (SELECT 1 FROM public.device_heartbeat_request_ids h WHERE h.device_id=d.id)
 AND NOT EXISTS (SELECT 1 FROM public.device_heartbeat_latest h WHERE h.device_id=d.id)
 ) THEN 'NOT_COMMITTED' ELSE 'CONFLICT' END;
""")


def validate_ca(ca, key, identity, issuer, spki):
    hb.private_file(key)
    require(ca.is_absolute() and ca.resolve(strict=True) == ca and ca.is_file()
            and ca.stat().st_size <= 16384, "RENEWAL_CA_UNAVAILABLE")
    require(fingerprint(ca) == issuer, "RENEWAL_REGISTERED_ISSUER_MISMATCH")
    require(public_key(ca) == private_public_key(key), "RENEWAL_ISSUER_KEY_MISMATCH")
    crypto("verify", "-check_ss_sig", "-CAfile", str(ca), str(ca))
    crypto("x509", "-in", str(ca), "-checkend", "172800", "-noout")
    require(digest(public_key(identity)) == spki
            and public_key(identity) == private_public_key(identity), "RENEWAL_OLD_DEVICE_KEY_MISMATCH")
    # Historical signature evidence only for an already expired, DB-matched
    # leaf. Neither new leaf validation nor live TLS uses this option.
    crypto("verify", "-no_check_time", "-purpose", "sslclient", "-CAfile", str(ca), str(identity))


def stage_leaf(stage, identity, ca, key, device, epoch, old_fp):
    hb.device_id(device)
    hb.device_id(epoch)
    hb.private_file(identity)
    require(HEX.fullmatch(old_fp) and fingerprint(identity) == old_fp,
            "RENEWAL_ORIGINAL_LEAF_CHANGED")
    require(identity.stat().st_size <= 65536, "RENEWAL_IDENTITY_SIZE")
    original = identity.read_bytes()
    stage.mkdir(mode=0o700)
    sync_dir(stage.parent)
    write_new(stage / "old-leaf.crt", crypto("x509", "-in", str(identity), "-outform", "PEM"))
    write_new(stage / "extensions.cnf", ("[leaf]\nbasicConstraints=critical,CA:FALSE\n"
              "keyUsage=critical,digitalSignature\nextendedKeyUsage=clientAuth\n"
              f"subjectAltName=URI:urn:uuid:{device}\n").encode())
    csr = crypto("req", "-new", "-key", str(identity), "-passin", "pass:",
                 "-subj", "/CN=Lanveriq local test device", "-sha256")
    write_new(stage / "new.csr", csr)
    new = crypto("x509", "-req", "-in", str(stage / "new.csr"), "-CA", str(ca),
                 "-CAkey", str(key), "-passin", "pass:", "-set_serial", "0x01" + secrets.token_hex(19),
                 "-days", "2", "-sha256", "-extfile", str(stage / "extensions.cnf"), "-extensions", "leaf")
    write_new(stage / "new-leaf.crt", new)
    crypto("verify", "-purpose", "sslclient", "-CAfile", str(ca), str(stage / "new-leaf.crt"))
    require(public_key(stage / "new-leaf.crt") == public_key(identity),
            "RENEWAL_NEW_DEVICE_KEY_MISMATCH")
    key_bytes = crypto("pkey", "-in", str(identity), "-passin", "pass:")
    combined = new.rstrip() + b"\n" + key_bytes
    write_new(stage / "new-identity.pem", combined)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_cert_chain(stage / "new-identity.pem")
    record = {"device": device, "old_epoch": epoch, "old_fingerprint": old_fp,
              "new_fingerprint": fingerprint(stage / "new-leaf.crt"),
              "old_digest": digest(original), "new_digest": digest(combined),
              "identity": str(identity), "ca_fingerprint": fingerprint(ca)}
    require(record["new_fingerprint"] != old_fp, "RENEWAL_LEAF_NOT_CHANGED")
    write_new(stage / "renewal.properties", (f"device={device}\nold_epoch={epoch}\n"
              f"old_fingerprint={old_fp}\nnew_fingerprint={record['new_fingerprint']}\n").encode())
    write_new(stage / "record.json", json.dumps(record, sort_keys=True).encode())
    return record


def load_stage(stage, data, config):
    hb.web.private_dir(stage)
    record_path = stage / "record.json"
    hb.private_file(record_path)
    require(record_path.stat().st_size <= 4096, "RENEWAL_RECORD_TOO_LARGE")
    record = json.loads(record_path.read_text())
    require(set(record) == {"device", "old_epoch", "old_fingerprint", "new_fingerprint",
             "old_digest", "new_digest", "identity", "ca_fingerprint"}, "RENEWAL_RECORD_INVALID")
    for k in ("old_fingerprint", "new_fingerprint", "old_digest", "new_digest", "ca_fingerprint"):
        require(HEX.fullmatch(record[k]), "RENEWAL_RECORD_INVALID")
    hb.device_id(record["device"])
    hb.device_id(record["old_epoch"])
    identity = Path(record["identity"])
    require(identity in (config / "agent/device-identity.pem", data / "pki/agent-identity.pem"),
            "RENEWAL_TARGET_NOT_APPROVED_PATH")
    hb.private_file(identity)
    hb.private_file(stage / "old-leaf.crt")
    hb.private_file(stage / "new-leaf.crt")
    require(fingerprint(stage / "old-leaf.crt") == record["old_fingerprint"]
            and fingerprint(stage / "new-leaf.crt") == record["new_fingerprint"],
            "RENEWAL_STAGED_LEAF_CHANGED")
    hb.private_file(stage / "renewal.properties")
    require((stage / "renewal.properties").read_text() ==
            f"device={record['device']}\nold_epoch={record['old_epoch']}\n"
            f"old_fingerprint={record['old_fingerprint']}\nnew_fingerprint={record['new_fingerprint']}\n",
            "RENEWAL_MANIFEST_CHANGED")
    return record


def install_committed(stage, record, database_proof):
    require(database_proof() == "COMMITTED", "RENEWAL_COMMIT_NOT_PROVEN")
    identity = Path(record["identity"])
    hb.private_file(identity)
    current = digest(identity.read_bytes())
    require(current in (record["old_digest"], record["new_digest"]),
            "RENEWAL_IDENTITY_CHANGED; preserve stage")
    if current == record["old_digest"]:
        staged = stage / "new-identity.pem"
        hb.private_file(staged)
        new = staged.read_bytes()
        require(digest(new) == record["new_digest"], "RENEWAL_STAGED_IDENTITY_CHANGED")
        temp = identity.with_name(".lanveriq-renewal-install.pem")
        if temp.exists() or temp.is_symlink():
            hb.private_file(temp)
            require(digest(temp.read_bytes()) == record["new_digest"],
                    "RENEWAL_INSTALL_TEMP_CONFLICT; preserve stage")
        else:
            write_new(temp, new)
        require(database_proof() == "COMMITTED" and digest(identity.read_bytes()) == current,
                "RENEWAL_COMMIT_OR_TARGET_CHANGED")
        os.replace(temp, identity)
        sync_dir(identity.parent)
    require(digest(identity.read_bytes()) == record["new_digest"]
            and database_proof() == "COMMITTED", "RENEWAL_INSTALL_UNVERIFIED")
    temp = identity.with_name(".lanveriq-renewal-install.pem")
    if temp.exists() or temp.is_symlink():
        hb.private_file(temp)
        require(digest(temp.read_bytes()) == record["new_digest"],
                "RENEWAL_INSTALL_TEMP_CONFLICT; preserve stage")
        temp.unlink()
        sync_dir(identity.parent)
    # The active identity now holds the same key; remove only our staged copy,
    # not original credentials, database history or previous evidence.
    staged = stage / "new-identity.pem"
    if staged.exists():
        hb.private_file(staged)
        require(digest(staged.read_bytes()) == record["new_digest"], "RENEWAL_STAGED_IDENTITY_CHANGED")
        staged.unlink()
        sync_dir(stage)
    stage.rename(stage.with_name("renewal-completed-" + secrets.token_hex(8)))
    sync_dir(stage.parent)


def java_commit(stage, ca, password):
    jar = SERVER / "build/libs/lanveriq-server-0.1.0-SNAPSHOT.jar"
    require(jar.is_file() and not jar.is_symlink(), "RENEWAL_SERVER_JAR_MISSING")
    env = {k: v for k, v in os.environ.items() if k in ("PATH", "HOME", "USER", "LOGNAME",
            "JAVA_HOME", "LANG", "LC_ALL", "TERM", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_STATE_HOME")}
    env["LANVERIQ_DB_PASSWORD"] = password
    opts = ["--spring.profiles.active=default", "--spring.main.web-application-type=none",
            "--spring.datasource.url=jdbc:postgresql://127.0.0.1:5432/lanveriq",
            "--spring.datasource.username=lanveriq",
            "--spring.datasource.hikari.jdbc-url=jdbc:postgresql://127.0.0.1:5432/lanveriq",
            "--spring.datasource.hikari.username=lanveriq",
            "--spring.flyway.enabled=false", "--spring.sql.init.mode=never",
            "--spring.jpa.hibernate.ddl-auto=validate", "--lanveriq.bootstrap.enabled=false",
            "--lanveriq.local-enrollment.enabled=true", "--lanveriq.local-enrollment.personal-development=true",
            "--lanveriq.local-enrollment.action=renew", "--lanveriq.local-enrollment.renewal-approved=true",
            "--lanveriq.local-enrollment.renewal-manifest=" + str(stage / "renewal.properties"),
            "--lanveriq.client-cert-registration.enabled=true",
            "--lanveriq.client-cert-registration.trusted-ca-file=" + str(ca)]
    return subprocess.run(["java", "-jar", str(jar), *opts], cwd=SERVER, env=env).returncode


def host_guard(device):
    require(hb.web.ports(8443, False) and hb.web.ports(3100, False),
            "RENEWAL_STOP_IDEA_AND_WEB_FIRST")
    require(hb.web.command("docker", "port", "spark-postgres", "5432/tcp").strip()
            == b"127.0.0.1:5432", "RENEWAL_POSTGRES_NOT_LOOPBACK")
    settings = hb.web.read_profile(hb.web.profile_location())
    config = Path(settings["caddyfile"]).resolve(strict=True)
    container = settings["container"]
    hb.web.mounted(config, container)
    original = config.read_bytes()
    require(hb.web.docker(container, "cat", "/etc/caddy/Caddyfile") == original,
            "RENEWAL_CADDY_CONFIG_MISMATCH")
    hb.web.render_heartbeat(original, device)  # validates known closed Agent site; no writes
    hb.web.validate(container)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("renew", "recover"))
    args = parser.parse_args()
    require(sys.platform == "linux" and os.getuid() != 0 and os.geteuid() == os.getuid()
            and sys.stdin.isatty() and sys.stderr.isatty()
            and "CI" not in os.environ and "GITHUB_ACTIONS" not in os.environ, "LOCAL_OWNER_ONLY")
    os.umask(0o077)
    with hb.operation_lock(hb.xdg("XDG_CONFIG_HOME", ".config") / "agent"):
        dispatch(args)


def dispatch(args):
    require(hb.web.command("git", "-C", str(ROOT), "branch", "--show-current").strip() == b"main"
            and not hb.web.command("git", "-C", str(ROOT), "status", "--porcelain",
                 "--untracked-files=normal", "--", "apps/server", "apps/agent", "apps/web/tools",
                  "tools/local-owner-heartbeat.py", "tools/local-owner-renewal.py"),
            "RENEWAL_REVIEW_LOCAL_SOURCE_CHANGES_FIRST")
    data = hb.xdg("XDG_DATA_HOME", ".local/share")
    config = hb.xdg("XDG_CONFIG_HOME", ".config")
    stage = config / "agent/renewal-pending"
    hb.web.private_dir(stage.parent)
    heartbeat_state = hb.xdg("XDG_STATE_HOME", ".local/state") / "acceptance/mvp15-heartbeat"
    require(not heartbeat_state.exists() and not heartbeat_state.is_symlink(),
            "RENEWAL_CLOSE_HEARTBEAT_SESSION_FIRST")
    # Reuse only the existing independently approved edge CA; this is not
    # the client signing CA. Never derive a new edge pin.
    edge_pin = config / "agent/edge-ca.sha256"
    hb.private_file(edge_pin)
    hb.tls_context({"ca_pem": str(data / "pki/edge-ca.crt"),
                    "approved_ca_sha256": edge_pin.read_text().strip()}, False)
    password = hb.local_database_password(config)
    ca = data / "pki/agent-ca.crt"
    key = data / "pki/agent-ca.key"
    if args.action == "recover":
        record = load_stage(stage, data, config)
    else:
        require(not stage.exists() and not stage.is_symlink(), "RENEWAL_PENDING; use recovery")
        candidates = hb.identity_candidates(data, config)
        value = hb.select_registered(candidates, hb.credential_rows(candidates, config,
                    renewal=True, password=password), required_state="EXPIRED")
        device = value["device_id"]
        identity = Path(value["identity_pem"])
        fp = fingerprint(identity)
        epoch, issuer, spki = old_binding(password, device, fp)
        host_guard(device)
        validate_ca(ca, key, identity, issuer, spki)
        require(input("Confirm original independently approved client CA, one 48h test leaf, and ALL Agent writers stopped. Type RENEW LOCAL TEST: ")
                == "RENEW LOCAL TEST", "RENEWAL_OWNER_APPROVAL_REQUIRED")
        hb.clean_renewal_store(Path(value["state_file"]), device)
        require(subprocess.run(["./gradlew", "--offline", "bootJar"], cwd=SERVER).returncode == 0,
                "RENEWAL_OFFLINE_SERVER_BUILD_FAILED")
        # Recheck after build, before signing.
        require(old_binding(password, device, fp) == (epoch, issuer, spki), "RENEWAL_OLD_BINDING_CHANGED")
        validate_ca(ca, key, identity, issuer, spki)
        hb.clean_renewal_store(Path(value["state_file"]), device)
        record = stage_leaf(stage, identity, ca, key, device, epoch, fp)
        print("RENEWAL_LEAF_STAGED; no database change yet", flush=True)
    record = load_stage(stage, data, config)
    host_guard(record["device"])
    require(fingerprint(ca) == record["ca_fingerprint"], "RENEWAL_CA_CHANGED")
    database = data / "agent/devices" / record["device"] / "outbox.db"
    hb.selected_database(data / "agent", database)
    if args.action == "recover":
        require(input("Confirm ALL Agent writers remain stopped and recover only this recorded renewal? Type yes: ")
                == "yes", "RENEWAL_RECOVERY_APPROVAL_REQUIRED")
    hb.clean_renewal_store(database, record["device"])
    get_proof = lambda: proof(password, record)
    state = get_proof()
    if state == "NOT_COMMITTED":
        require(digest(Path(record["identity"]).read_bytes()) == record["old_digest"],
                "RENEWAL_ORIGINAL_IDENTITY_CHANGED")
        hb.private_file(stage / "new-identity.pem")
        require(digest((stage / "new-identity.pem").read_bytes()) == record["new_digest"],
                "RENEWAL_STAGED_IDENTITY_CHANGED")
        crypto("verify", "-purpose", "sslclient", "-CAfile", str(ca), str(stage / "new-leaf.crt"))
        code = java_commit(stage, ca, password)
        if code != 0 and get_proof() != "COMMITTED":
            raise RuntimeError("RENEWAL_NOT_COMMITTED; stage retained")
    else:
        require(state == "COMMITTED", "RENEWAL_DATABASE_CONFLICT; stage retained")
    hb.clean_renewal_store(database, record["device"])
    install_committed(stage, record, get_proof)
    print("LOCAL_RENEWAL=PASS; no Agent ingress opened", flush=True)


if __name__ == "__main__":
    try:
        main()
    except (Exception, KeyboardInterrupt) as exc:
        print("STOP: " + (str(exc) if type(exc) is RuntimeError else type(exc).__name__), file=sys.stderr)
        sys.exit(2)
