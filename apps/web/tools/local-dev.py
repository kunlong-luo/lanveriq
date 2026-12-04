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
import stat
import time

spec = importlib.util.spec_from_file_location("owner", Path(__file__).with_name("local-owner-web.py"))
owner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(owner)



# Independent root-owned observation; not written or installed by this helper.
# Exact bytes of the closed Caddy baseline and public trust material are
# approved before opening a candidate route. The normal owner profile is not
# changed, and no key, CA or system trust is generated or imported.
EDGE_APPROVAL = Path("/etc/lanveriq-web/enrollment-development-edge.properties")
EDGE_CA = Path("/etc/lanveriq-web/enrollment-development-console-ca.crt")


def protected_public(path, limit):
    for parent in path.parents:
        st = parent.lstat()
        owner.require(stat.S_ISDIR(st.st_mode) and st.st_uid == 0
                      and not st.st_mode & 0o022, "Untrusted independent edge parent")
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        before = os.fstat(fd)
        owner.require(stat.S_ISREG(before.st_mode) and before.st_uid == 0
                      and stat.S_IMODE(before.st_mode) in (0o444, 0o644)
                      and before.st_nlink == 1 and 0 < before.st_size <= limit,
                      "Untrusted independent edge record")
        with os.fdopen(fd, "rb", closefd=False) as stream:
            data = stream.read(limit + 1)
        after = os.fstat(fd)
        pathstat = path.lstat()
        owner.require(len(data) == before.st_size
                      and (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns, before.st_ctime_ns)
                      == (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns)
                      == (pathstat.st_dev, pathstat.st_ino, pathstat.st_size, pathstat.st_mtime_ns, pathstat.st_ctime_ns),
                      "Independent edge record changed")
        return data
    finally:
        os.close(fd)


def parse_edge_approval(data, uid, now):
    pattern = (rb"schema_version=1\npurpose=development-web-edge\n"
               rb"web_uid=([1-9][0-9]{0,9})\ncontainer_id=([a-f0-9]{64})\n"
               rb"baseline_sha256=([a-f0-9]{64})\nconsole_ca_sha256=([a-f0-9]{64})\n"
               rb"materials_sha256=([a-f0-9]{64})\nnot_before_unix=([0-9]{1,12})\nexpires_unix=([0-9]{1,12})\n")
    match = re.fullmatch(pattern, data)
    owner.require(match is not None and 0 < uid < 0xffffffff,
                  "Independent edge approval malformed")
    web_uid, cid, baseline, ca, materials, start, end = match.groups()
    owner.require(int(web_uid) == uid and int(start) <= now < int(end)
                  and 0 < int(end)-int(start) <= 900,
                  "Independent edge approval expired or foreign UID")
    return cid.decode(), baseline.decode(), ca.decode(), materials.decode(), int(end)


def independent_context():
    ca = protected_public(EDGE_CA, 16384)
    # No system trust fallback in independent mode.
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.minimum_version = ssl.TLSVersion.TLSv1_3
    context.load_verify_locations(cadata=ca.decode("ascii"))
    return context, ca


def require_independent_edge(container, cid, original, ca):
    observed = protected_public(EDGE_APPROVAL, 1024)
    approved_cid, baseline, ca_sha, materials, expires = parse_edge_approval(
        observed, os.getuid(), int(time.time()))
    owner.require(cid == approved_cid and original == owner.development_baseline()
                  and owner.digest(original) == baseline and owner.digest(ca) == ca_sha,
                  "Independent edge approval does not bind this baseline/container/CA")
    rows = []
    distinct = {owner.digest(ssl.PEM_cert_to_DER_cert(ca.decode("ascii")))}
    for name in owner.DEVELOPMENT_PUBLIC_MATERIALS:
        public = owner.docker(container, "cat", owner.DEVELOPMENT_TLS + "/" + name)
        owner.require(0 < len(public) <= 16384
                      and public.count(b"-----BEGIN CERTIFICATE-----") == 1
                      and b"PRIVATE KEY" not in public, "Independent public material malformed")
        der = owner.digest(ssl.PEM_cert_to_DER_cert(public.decode("ascii")))
        owner.require(der not in distinct, "Independent TLS purposes reuse certificate")
        distinct.add(der)
        rows.append(name + "=" + der + "\n")
    owner.require(owner.digest("".join(rows).encode("ascii")) == materials
                  and protected_public(EDGE_APPROVAL, 1024) == observed
                  and int(time.time()) < expires, "Independent material approval mismatch")
    return expires


def paths():
    root = Path(os.environ.get("XDG_STATE_HOME", str(Path.home() / ".local/state")))
    owner.require(root.is_absolute(), "Invalid state root")
    return root / "lanveriq/web-dev", root / "lanveriq/acceptance/mvp13-web-session"


def persistent_data(container):
    info = json.loads(owner.command("docker", "inspect", container))[0]
    owner.require(any(m["Destination"] == "/data" and m.get("RW") and
                      m["Type"] in ("volume", "bind") for m in info["Mounts"]),
                  "Expected persistent writable Caddy /data mount")


def enable(config, container, state, context, *, independent=False, ca=None):
    owner.require(not state.exists(), "Development edge already configured; use pnpm dev or dev:off")
    owner.require(owner.ports(443, True) and owner.ports(3100, False),
                  "Expected loopback Caddy and stopped Next.js")
    cid = owner.mounted(config, container)
    persistent_data(container)
    original = config.read_bytes()
    owner.require(owner.docker(container, "cat", "/etc/caddy/Caddyfile") == original,
                  "Container config does not match host")
    snippet = "/data/lanveriq-owner-dev-" + secrets.token_hex(16) + ".caddy"
    if independent:
        require_independent_edge(container, cid, original, ca)
    updated = (owner.render_development_enrollment(original, snippet) if independent
               else owner.render(original, snippet, daily=True))
    owner.validate(container)
    owner.require(owner.baseline(context), "Trusted closed HTTPS baseline required")
    proof = ("header_up X-Lanveriq-Local-Probe-Edge " + secrets.token_hex(32) + "\n").encode()
    state.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    state.mkdir(mode=0o700)
    (state / "Caddyfile.original").write_bytes(original)
    (state / "proof.caddy").write_bytes(proof)
    (state / "record.json").write_text(json.dumps({
        "config": str(config), "container": cid, "snippet": snippet,
        "original": owner.digest(original), "active": owner.digest(updated),
        "independent_enrollment": independent}))
    try:
        owner.docker(container, "sh", "-c", 'umask 077; set -C; cat > "$1"',
                     "sh", snippet, data=proof)
        owner.require(owner.docker(container, "cat", snippet) == proof, "Private proof mismatch")
        owner.require(owner.mounted(config, container) == cid, "Container changed")
        if independent:
            require_independent_edge(container, cid, original, ca)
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


def serve(config, container, state, context, *, independent=False, ca=None):
    owner.private_dir(state)
    record = json.loads((state / "record.json").read_text())
    owner.require(record["config"] == str(config) and
                  record["container"] == owner.mounted(config, container),
                  "Development edge target changed; review before restarting")
    persistent_data(container)
    original = (state / "Caddyfile.original").read_bytes()
    owner.require(owner.digest(original) == record["original"], "Backup digest mismatch")
    active = config.read_bytes()
    owner.require(record.get("independent_enrollment", False) == independent,
                  "Development mode changed; close existing edge first")
    expected = (owner.render_development_enrollment(original, record["snippet"]) if independent
                else owner.render(original, record["snippet"], daily=True))
    owner.require(owner.digest(active) == record["active"] and
                  active == expected and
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
    if independent:
        require_independent_edge(container, record["container"], original, ca)
    # A closed or untrusted edge must not accept administrator credentials.
    # 502 is the expected login page status before Next starts.
    owner.require(owner.https_status(context, "/login") == 502,
                  "Expected trusted developer HTTPS with Next stopped")
    owner.require((owner.development_negative if independent else owner.negative)(context, next_ready=False),
                  "Expected anonymous session/detail and unsupported route/method denials; check dedicated backend")
    print("PASS: Trusted HTTPS anonymous device/detail and unsupported route/method denials", flush=True)
    web = Path(__file__).resolve().parent.parent
    owner.require((web / "node_modules/next").is_dir(),
                  "Install dependencies once with pnpm install --frozen-lockfile")
    env = dict(os.environ)
    env.pop("LANVERIQ_PAGES_STATIC_EXPORT", None)
    # The ordinary daily launcher must never inherit the separate enrollment UI mount.
    env.pop("LANVERIQ_LOCAL_DEV_ENROLLMENT", None)
    env.pop("LANVERIQ_LOCAL_DEV_ENROLLMENT_EXPIRES", None)
    if independent:
        expires = require_independent_edge(container, record["container"], original, ca)
        env.update(LANVERIQ_LOCAL_DEV_ENROLLMENT="1", LANVERIQ_LOCAL_DEV_ENROLLMENT_EXPIRES=str(expires))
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
    parser.add_argument("--independent-enrollment", action="store_true",
                        help="Separately approved independent closed baseline only")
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
    independent=args.independent_enrollment
    if state.exists():
        owner.private_dir(state)
        prior=json.loads((state / "record.json").read_text()).get("independent_enrollment",False)
        owner.require(type(prior) is bool, "Invalid development mode")
        # Recovery never requires a still-live approval.
        if args.action=="disable":
            independent=prior
        elif args.action=="serve":
            owner.require(not independent or prior, "Independent edge was not explicitly set up")
            independent=prior
    context, ca = independent_context() if independent else (ssl.create_default_context(cafile=settings["ca"]),None)
    if args.action == "enable":
        enable(config, container, state, context, independent=independent, ca=ca)
    elif args.action == "disable":
        owner.require(owner.ports(3100, False), "Stop Next.js first")
        owner.recover(config, container, state, context, daily=True)
    else:
        owner.require(state.exists(), "One-time setup required: pnpm dev:setup")
        serve(config, container, state, context, independent=independent, ca=ca)


if __name__ == "__main__":
    try:
        main()
    except (Exception, KeyboardInterrupt) as exc:
        print("STOP: " + (str(exc) if type(exc) is RuntimeError else type(exc).__name__),
              file=sys.stderr)
        sys.exit(1)
