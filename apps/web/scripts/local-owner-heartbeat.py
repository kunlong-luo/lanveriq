#!/usr/bin/env python3
"""MVP-15 Plan A owner-only foreground heartbeat, not a deployment tool."""
import argparse
import getpass
import hashlib
import http.client
import importlib.util
import json
import os
from pathlib import Path
import re
import signal
import socket
import ssl
import subprocess
import sys
import uuid

spec = importlib.util.spec_from_file_location("owner_web", Path(__file__).with_name("local-owner-web.py"))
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


def configure(path):
    agent = xdg("XDG_DATA_HOME", ".local/share") / "agent"
    id_path = agent / "device-id.txt"
    private_file(id_path)
    default_device = device_id(id_path.read_text().strip())
    default_database = agent / "devices" / default_device / "outbox.db"
    if not default_database.exists() and not default_database.is_symlink():
        # The global local identifier can differ from an enrolled test device.
        # Never guess from directory enumeration or change device-id.txt.
        print("Existing default device database not found; select the previously approved test device.")
        database = Path(getpass.getpass("Existing approved device outbox.db absolute path: "))
    else:
        database = default_database
    device, database = selected_database(agent, database)
    pin = xdg("XDG_CONFIG_HOME", ".config") / "agent/edge-ca.sha256"
    private_file(pin)
    ca = Path(getpass.getpass("Existing approved Agent edge CA PEM absolute path: "))
    identity = Path(getpass.getpass("Existing private combined Agent identity PEM absolute path: "))
    private_file(identity)
    value = {"schema_version": 2, "device_id": device, "policy_version": 1,
             "state_file": str(database), "ca_pem": str(ca), "identity_pem": str(identity),
             "approved_ca_sha256": pin.read_text().strip()}
    tls_context(value)
    require(input("Confirm this is the previously approved registered test device and local policy version 1? Type yes: ") == "yes",
            "Owner confirmation required")
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    web.private_dir(path.parent)
    with path.open("x") as f:
        for key, item in value.items():
            f.write(f"{key} = {json.dumps(item)}\n")
    print("PROFILE_READY=PASS; no service or database changed")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("configure", "run", "recover"))
    args = parser.parse_args()
    require(os.getuid() != 0 and sys.stdin.isatty() and not os.environ.get("CI")
            and os.environ.get("GITHUB_ACTIONS") != "true", "Interactive local owner only")
    os.umask(0o077)
    profile_path = xdg("XDG_CONFIG_HOME", ".config") / "agent/heartbeat-local.toml"
    state = xdg("XDG_STATE_HOME", ".local/state") / "acceptance/mvp15-heartbeat"
    if args.action == "configure":
        require(not state.exists(), "Existing heartbeat session; recover first")
        configure(profile_path)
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
    root = Path(web.command("git", "rev-parse", "--show-toplevel").decode().strip())
    sha = web.command("git", "-C", str(root), "rev-parse", "HEAD").decode().strip()
    require(web.command("git", "-C", str(root), "branch", "--show-current").strip() == b"main",
            "Expected main branch")
    for name in ("local-owner-web.py", "local-owner-heartbeat.py"):
        rel = "apps/web/scripts/" + name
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
