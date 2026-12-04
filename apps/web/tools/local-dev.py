#!/usr/bin/env python3
"""Explicit persistent loopback developer edge; no per-launch Caddy writes."""
import argparse
import importlib.util
import json
import os
from pathlib import Path
import re
import secrets
import ssl
import sys

spec = importlib.util.spec_from_file_location("owner", Path(__file__).with_name("local-owner-web.py"))
owner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(owner)


def paths():
    root = Path(os.environ.get("XDG_STATE_HOME", str(Path.home() / ".local/state")))
    owner.require(root.is_absolute(), "Invalid state root")
    return root / "lanveriq/web-dev", root / "lanveriq/acceptance/mvp13-web-session"


def persistent_data(container):
    info = json.loads(owner.command("docker", "inspect", container))[0]
    owner.require(any(m["Destination"] == "/data" and m.get("RW") and
                      m["Type"] in ("volume", "bind") for m in info["Mounts"]),
                  "Expected persistent writable Caddy /data mount")


def enable(config, container, state, context):
    owner.require(not state.exists(), "Development edge already configured; use pnpm dev or dev:off")
    owner.require(owner.ports(443, True) and owner.ports(3100, False),
                  "Expected loopback Caddy and stopped Next.js")
    cid = owner.mounted(config, container)
    persistent_data(container)
    original = config.read_bytes()
    owner.require(owner.docker(container, "cat", "/etc/caddy/Caddyfile") == original,
                  "Container config does not match host")
    snippet = "/data/lanveriq-owner-dev-" + secrets.token_hex(16) + ".caddy"
    updated = owner.render(original, snippet, daily=True)
    owner.validate(container)
    owner.require(owner.baseline(context), "Trusted closed HTTPS baseline required")
    proof = ("header_up X-Lanveriq-Local-Probe-Edge " + secrets.token_hex(32) + "\n").encode()
    state.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    state.mkdir(mode=0o700)
    (state / "Caddyfile.original").write_bytes(original)
    (state / "proof.caddy").write_bytes(proof)
    (state / "record.json").write_text(json.dumps({
        "config": str(config), "container": cid, "snippet": snippet,
        "original": owner.digest(original), "active": owner.digest(updated)}))
    try:
        owner.docker(container, "sh", "-c", 'umask 077; set -C; cat > "$1"',
                     "sh", snippet, data=proof)
        owner.require(owner.docker(container, "cat", snippet) == proof, "Private proof mismatch")
        owner.require(owner.mounted(config, container) == cid, "Container changed")
        owner.replace_checked(config, original, updated)
        owner.require(owner.docker(container, "cat", "/etc/caddy/Caddyfile") == updated,
                      "Container config mismatch")
        owner.validate(container)
        owner.reload(container)
        owner.wait_for(lambda: owner.https_status(context, "/login") == 502,
                       "Trusted developer edge did not become active")
    except (Exception, KeyboardInterrupt):
        owner.recover(config, container, state, context, daily=True)
        raise
    print("PASS: Persistent local developer edge enabled; no automatic production permission")
    print("Start dedicated IDEA backend, then pnpm dev; stop backend when not in use.")
    print("Run pnpm dev:off before formal acceptance or to close the developer edge.")


def serve(config, container, state, context):
    owner.private_dir(state)
    record = json.loads((state / "record.json").read_text())
    owner.require(record["config"] == str(config) and
                  record["container"] == owner.mounted(config, container),
                  "Development edge target changed; review before restarting")
    persistent_data(container)
    original = (state / "Caddyfile.original").read_bytes()
    owner.require(owner.digest(original) == record["original"], "Backup digest mismatch")
    active = config.read_bytes()
    owner.require(owner.digest(active) == record["active"] and
                  active == owner.render(original, record["snippet"], daily=True) and
                  owner.docker(container, "cat", "/etc/caddy/Caddyfile") == active,
                  "Development edge changed; close and explicitly set up again")
    proof = state / "proof.caddy"
    owner.require(proof.is_file() and not proof.is_symlink() and
                  proof.stat().st_uid == os.getuid() and not proof.stat().st_mode & 0o077,
                  "Expected private development proof")
    content = proof.read_bytes()
    match = re.fullmatch(rb"header_up X-Lanveriq-Local-Probe-Edge ([a-f0-9]{64})\n", content)
    owner.require(match and owner.docker(container, "cat", record["snippet"]) == content,
                  "Development proof mismatch")
    owner.require(owner.ports(443, True) and owner.ports(8443, True) and
                  owner.ports(3100, False), "Expected loopback Caddy/IDEA and free 3100")
    owner.validate(container)
    # A closed or untrusted edge must not accept administrator credentials.
    # 502 is the expected login page status before Next starts.
    owner.require(owner.https_status(context, "/login") == 502,
                  "Expected trusted developer HTTPS with Next stopped")
    owner.require(owner.negative(context, next_ready=False),
                  "Expected anonymous session/detail and unsupported route/method denials; check dedicated backend")
    print("PASS: Trusted HTTPS anonymous device/detail and unsupported route/method denials", flush=True)
    web = Path(__file__).resolve().parent.parent
    owner.require((web / "node_modules/next").is_dir(),
                  "Install dependencies once with pnpm install --frozen-lockfile")
    env = dict(os.environ)
    env.pop("LANVERIQ_PAGES_STATIC_EXPORT", None)
    # The ordinary daily launcher must never inherit the separate enrollment UI mount.
    env.pop("LANVERIQ_LOCAL_DEV_ENROLLMENT", None)
    env.update(LANVERIQ_LOCAL_DEV="1", LANVERIQ_LOCAL_DEV_PROOF=match.group(1).decode(),
               NEXT_TELEMETRY_DISABLED="1")
    print("Local Web: https://console.lanveriq.internal/login", flush=True)
    print("Native Next.js HMR; Ctrl+C stops Next only. No per-run Caddy edits.", flush=True)
    os.chdir(web)
    os.execvpe("pnpm", ["pnpm", "exec", "next", "dev", "--hostname", "127.0.0.1",
                        "--port", "3100"], env)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("enable", "serve", "disable"))
    args = parser.parse_args()
    owner.require(os.getuid() != 0 and not os.environ.get("CI") and
                  os.environ.get("GITHUB_ACTIONS") != "true", "Non-root local developer only")
    os.umask(0o077)
    state, acceptance = paths()
    owner.require(not acceptance.exists(), "Existing acceptance session; use local-owner-web.py recover first")
    settings = owner.read_profile(owner.profile_location())
    config = Path(settings["caddyfile"]).resolve(strict=True)
    container = settings["container"]
    owner.require(re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*", container), "Invalid container")
    context = ssl.create_default_context(cafile=settings["ca"])
    if args.action == "enable":
        enable(config, container, state, context)
    elif args.action == "disable":
        owner.require(owner.ports(3100, False), "Stop Next.js first")
        owner.recover(config, container, state, context, daily=True)
    else:
        owner.require(state.exists(), "One-time setup required: pnpm dev:setup")
        serve(config, container, state, context)


if __name__ == "__main__":
    try:
        main()
    except (Exception, KeyboardInterrupt) as exc:
        print("STOP: " + (str(exc) if type(exc) is RuntimeError else type(exc).__name__),
              file=sys.stderr)
        sys.exit(1)
