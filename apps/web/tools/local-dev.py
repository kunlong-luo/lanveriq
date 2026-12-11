#!/usr/bin/env python3
"""Explicit persistent loopback developer edge; no per-launch Caddy writes."""
import argparse
import importlib.util
import json
import grp
import pwd
import shutil
import os
from pathlib import Path
import re
import secrets
import ssl
import sys
import stat
import signal
import subprocess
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
LAUNCH_APPROVAL = Path("/etc/lanveriq-web/enrollment-development-launch.properties")
RUNTIME_PATH = "/usr/local/bin:/usr/bin:/bin"
WEB_UNIT = "lanveriq-web-enrollment.service"
WEB_CGROUP = "/system.slice/" + WEB_UNIT
SYSTEM_LAUNCH_PROPERTIES = {
    "Id": WEB_UNIT, "ControlGroup": WEB_CGROUP, "Slice": "system.slice",
    "Transient": "yes", "Type": "exec", "ActiveState": "active", "SubState": "running",
    "Restart": "no", "KillMode": "control-group", "SendSIGKILL": "yes",
    "Delegate": "no", "NoNewPrivileges": "yes",
    "RuntimeMaxUSec": "15min", "TimeoutStopUSec": "5s",
}


def protected_file(path, limit, *, private_gid=None):
    for parent in path.parents:
        st = parent.lstat()
        owner.require(stat.S_ISDIR(st.st_mode) and st.st_uid == 0
                      and not st.st_mode & 0o022, "Untrusted independent edge parent")
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        before = os.fstat(fd)
        owner.require(stat.S_ISREG(before.st_mode) and before.st_uid == 0
                      and ((private_gid is None and stat.S_IMODE(before.st_mode) in (0o444, 0o644))
                           or (private_gid is not None and before.st_gid == private_gid
                               and stat.S_IMODE(before.st_mode) in (0o440, 0o640)))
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


def protected_public(path, limit):
    return protected_file(path, limit)


def parse_edge_approval(data, uid, now, *, operator=False):
    # Never accept the former single-UID v1 approval for a new launch.
    pattern = (rb"schema_version=2\npurpose=development-web-edge\n"
               rb"operator_uid=([1-9][0-9]{0,9})\nweb_uid=([1-9][0-9]{0,9})\n"
               rb"web_gid=([1-9][0-9]{0,9})\ncontainer_id=([a-f0-9]{64})\n"
               rb"baseline_sha256=([a-f0-9]{64})\nconsole_ca_sha256=([a-f0-9]{64})\n"
               rb"materials_sha256=([a-f0-9]{64})\nnot_before_unix=([0-9]{1,12})\nexpires_unix=([0-9]{1,12})\n")
    match = re.fullmatch(pattern, data)
    owner.require(match is not None and 0 < uid < 0xffffffff,
                  "Independent edge approval malformed")
    op_uid, web_uid, web_gid, cid, baseline, ca, materials, start, end = match.groups()
    op, web, gid = map(int, (op_uid, web_uid, web_gid))
    owner.require(all(0 < value < 0xffffffff for value in (op, web, gid))
                  and op != web and uid == (op if operator else web)
                  and int(start) <= now < int(end)
                  and 0 < int(end)-int(start) <= 900,
                  "Independent edge approval expired or foreign UID")
    return cid.decode(), baseline.decode(), ca.decode(), materials.decode(), int(end), web, gid


def observe_system_unit():
    # Fixed system manager observation, never caller-selected unit or PID.
    props = (*SYSTEM_LAUNCH_PROPERTIES, "InvocationID", "MainPID")
    result = subprocess.run(
        ["/usr/bin/systemctl", "--system", "--no-pager", "show",
         "--property=" + ",".join(props), WEB_UNIT],
        env={"PATH": "/usr/bin:/bin", "LANG": "C", "LC_ALL": "C"},
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        timeout=3, check=True, close_fds=True)
    owner.require(len(result.stdout) <= 8192, "Independent Web system observation oversized")
    rows = [line.split("=", 1) for line in result.stdout.decode("ascii").splitlines()]
    owner.require(all(len(row) == 2 for row in rows) and len(rows) == len(props),
                  "Independent Web system observation malformed")
    values = dict(rows)
    owner.require(set(values) == set(props)
                  and all(values.get(k) == v for k, v in SYSTEM_LAUNCH_PROPERTIES.items())
                  and re.fullmatch(r"[1-9][0-9]{0,9}", values.get("MainPID", ""))
                  and re.fullmatch(r"[a-f0-9]{32}", values.get("InvocationID", ""))
                  and values["InvocationID"] != "0" * 32,
                  "Independent Web system invocation or containment mismatch")
    boot = Path("/proc/sys/kernel/random/boot_id").read_text().strip().replace("-", "")
    owner.require(re.fullmatch(r"[a-f0-9]{32}", boot) and boot != "0" * 32,
                  "Independent Web boot identity malformed")
    return boot, values["InvocationID"], int(values["MainPID"])


def observe_system_launch():
    # A runtime must itself be the main process of the fixed system unit.
    owner.require(Path("/proc/self/cgroup").read_text() == "0::" + WEB_CGROUP + "\n",
                  "Independent Web must be the fixed system service")
    invocation = observe_system_unit()
    owner.require(invocation[2] == os.getpid(), "Independent Web is not the system main process")
    return invocation


def observe_handoff_runtime(uid, gid):
    invocation = observe_system_unit()
    process = Path("/proc") / str(invocation[2])
    owner.require((process / "cgroup").read_text() == "0::" + WEB_CGROUP + "\n",
                  "Independent handoff cgroup mismatch")
    status = dict(line.split(":", 1) for line in (process / "status").read_text().splitlines()
                  if ":" in line)
    owner.require(status.get("Uid", "").split() == [str(uid)] * 4
                  and status.get("Gid", "").split() == [str(gid)] * 4
                  and status.get("NoNewPrivs", "").strip() == "1"
                  and all(re.fullmatch(r"0+", status.get(k, "").strip())
                          for k in ("CapInh", "CapPrm", "CapEff", "CapAmb"))
                  and observe_system_unit() == invocation,
                  "Independent handoff runtime identity changed or unsafe")
    return invocation


def await_launch_record(edge, edge_expires, gid, invocation):
    # A root operator may publish only after systemd has assigned the actual
    # invocation. Wait only for absence, not for malformed/stale approvals.
    deadline = time.monotonic() + min(120, max(0, edge_expires - time.time()))
    while time.monotonic() < deadline and time.time() < edge_expires:
        try:
            launch = protected_file(LAUNCH_APPROVAL, 1024, private_gid=gid)
        except FileNotFoundError:
            time.sleep(0.25)
            continue
        proof, expires = parse_launch_approval(launch, edge, edge_expires, int(time.time()), invocation)
        return launch, proof, expires
    raise RuntimeError("Independent Web launch publication absent or expired")


def parse_launch_approval(data, edge, edge_expires, now, invocation):
    # Root attests the active configuration and private Caddy proof after
    # operator validation. The runtime receives neither Docker nor owner state.
    pattern = (rb"schema_version=2\npurpose=development-web-launch\n"
               rb"edge_sha256=([a-f0-9]{64})\n"
               rb"boot_id=([a-f0-9]{32})\ninvocation_id=([a-f0-9]{32})\n"
               rb"main_pid=([1-9][0-9]{0,9})\n"
               rb"snippet=(/data/lanveriq-owner-dev-[a-f0-9]{32}\.caddy)\n"
               rb"active_sha256=([a-f0-9]{64})\nproof=([a-f0-9]{64})\n"
               rb"not_before_unix=([0-9]{1,12})\nexpires_unix=([0-9]{1,12})\n")
    match = re.fullmatch(pattern, data)
    owner.require(match is not None, "Independent launch approval malformed")
    edge_hash, boot, invocation_id, pid, snippet, active, proof, start, end = match.groups()
    expected = owner.render_development_enrollment(owner.development_baseline(),
                                                   snippet.decode("ascii"))
    owner.require((boot.decode(), invocation_id.decode(), int(pid)) == invocation
                  and edge_hash.decode() == owner.digest(edge)
                  and active.decode() == owner.digest(expected)
                  and int(start) <= now < int(end) <= edge_expires
                  and 0 < int(end)-int(start) <= 900,
                  "Independent launch approval mismatch or expired")
    return proof.decode("ascii"), int(end)


def require_unprivileged_runtime(uid, gid):
    owner.require(os.getresuid() == (uid, uid, uid) and os.getresgid() == (gid, gid, gid),
                  "Independent Web identity mismatch")
    groups = set(os.getgroups()) | {gid}
    forbidden = {"root", "sudo", "wheel", "admin", "docker", "lxd", "incus",
                 "disk", "libvirt", "kvm", "podman"}
    owner.require(0 not in groups and not any(g.gr_gid in groups and g.gr_name in forbidden
                                            for g in grp.getgrall()),
                  "Independent Web has privileged group membership")
    status = dict(line.split(":", 1) for line in Path("/proc/self/status").read_text().splitlines()
                  if ":" in line)
    owner.require(status.get("NoNewPrivs", "").strip() == "1"
                  and all(re.fullmatch(r"0+", status.get(k, "").strip())
                          for k in ("CapInh", "CapPrm", "CapEff", "CapAmb")),
                  "Independent Web requires no-new-privileges and no active capabilities")
    for sock in (Path("/run/docker.sock"), Path("/var/run/docker.sock")):
        owner.require(not os.access(sock, os.W_OK, effective_ids=True),
                      "Independent Web can access Docker control socket")
    for item in Path("/proc/self/fd").iterdir():
        fd = int(item.name)
        try:
            info = os.fstat(fd)
            inherited = os.get_inheritable(fd)
        except OSError:
            continue  # proc iteration may have closed its own descriptor
        owner.require(not (fd >= 3 and inherited) and not (fd < 3 and stat.S_ISSOCK(info.st_mode)),
                      "Independent Web inherited a control descriptor")


def require_live_launch(edge, launch, ca, uid, gid, expires, invocation):
    # Re-open the protected records, including their metadata, on every check.
    # Removal, replacement, permission change, or expiry stops this launch.
    now = int(time.time())
    current_edge = protected_public(EDGE_APPROVAL, 1024)
    current_launch = protected_file(LAUNCH_APPROVAL, 1024, private_gid=gid)
    owner.require(current_edge == edge and current_launch == launch
                  and protected_public(EDGE_CA, 16384) == ca and now < expires,
                  "Independent launch approval withdrawn, changed or expired")
    _, _, _, _, edge_expires, _, _ = parse_edge_approval(current_edge, uid, now)
    parse_launch_approval(current_launch, current_edge, edge_expires, now, invocation)


def run_independent_web(pnpm, env, validate):
    # Keep the unprivileged supervisor alive rather than exec-replacing it.
    # The fixed system unit additionally owns the cgroup lifecycle. The
    # polling callback itself is not an atomic business revocation boundary.
    def stop(_signum, _frame):
        raise KeyboardInterrupt

    previous = {}
    child = None
    try:
        for sig in (signal.SIGTERM, signal.SIGHUP):
            previous[sig] = signal.signal(sig, stop)
        validate()
        child = subprocess.Popen(
            [pnpm, "exec", "next", "dev", "--hostname", "127.0.0.1", "--port", "3100"],
            env=env, close_fds=True, start_new_session=True)
        while True:
            validate()
            try:
                code = child.wait(timeout=0.5)
            except subprocess.TimeoutExpired:
                continue
            owner.require(code == 0, "Independent Web process failed")
            return
    finally:
        try:
            if child is not None and child.returncode is None:
                # Fail closed on revocation: stop the launched process group.
                # No Docker, Caddy, or other unrelated process is touched.
                try:
                    os.killpg(child.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                child.wait()
        finally:
            for sig, handler in previous.items():
                signal.signal(sig, handler)


def serve_independent():
    # This branch never reads the operator profile/state, calls Docker,
    # reloads Caddy or recovers it. Root-protected records are inputs only.
    edge = protected_public(EDGE_APPROVAL, 1024)
    _, baseline, ca_sha, _, edge_expires, uid, gid = parse_edge_approval(
        edge, os.getuid(), int(time.time()))
    require_unprivileged_runtime(uid, gid)
    invocation = observe_system_launch()
    launch, proof, expires = await_launch_record(edge, edge_expires, gid, invocation)
    context, ca = independent_context()
    owner.require(owner.digest(owner.development_baseline()) == baseline
                  and owner.digest(ca) == ca_sha, "Independent launch CA/baseline mismatch")
    account = pwd.getpwuid(uid)
    home = Path(account.pw_dir)
    st = home.lstat()
    owner.require(home.is_absolute() and stat.S_ISDIR(st.st_mode)
                  and st.st_uid == uid and not st.st_mode & 0o077,
                  "Independent Web requires its own private home")
    # No inherited owner PATH, Docker endpoint, Node options or application
    # settings. This does not attest all host ACLs or local dotenv files.
    env = {"PATH": RUNTIME_PATH, "HOME": str(home), "USER": account.pw_name,
           "LOGNAME": account.pw_name, "LANG": "C.UTF-8",
           "NEXT_TELEMETRY_DISABLED": "1"}
    os.environ.clear()
    os.environ.update(env)
    owner.require(owner.ports(443, True) and owner.ports(8443, True)
                  and owner.ports(3100, False), "Expected loopback edge/backend and free Web port")
    owner.require(owner.development_negative(context, next_ready=False),
                  "Independent edge HTTPS/anonymous route denial failed")
    web = Path(__file__).resolve().parent.parent
    owner.require((web / "node_modules/next").is_dir(),
                  "Independent checkout requires existing locked dependencies")
    pnpm = shutil.which("pnpm", path=RUNTIME_PATH)
    owner.require(pnpm is not None, "Independent Web needs pnpm on the fixed runtime PATH")
    require_live_launch(edge, launch, ca, uid, gid, expires, invocation)
    owner.require(observe_system_launch() == invocation, "Independent system invocation changed")
    require_unprivileged_runtime(uid, gid)
    env.update(LANVERIQ_LOCAL_DEV="1", LANVERIQ_LOCAL_DEV_PROOF=proof,
               LANVERIQ_LOCAL_DEV_ENROLLMENT="1", LANVERIQ_LOCAL_DEV_ENROLLMENT_EXPIRES=str(expires),
               LANVERIQ_LOCAL_DEV_WEB_UID=str(uid), LANVERIQ_LOCAL_DEV_WEB_GID=str(gid),
               LANVERIQ_LOCAL_DEV_EDGE_SHA256=owner.digest(edge),
               LANVERIQ_LOCAL_DEV_LAUNCH_SHA256=owner.digest(launch),
               LANVERIQ_LOCAL_DEV_CA_SHA256=owner.digest(ca))
    print("PASS: Independent Web runtime preconditions; no Docker management in runtime", flush=True)
    os.chdir(web)
    run_independent_web(pnpm, env, lambda: require_live_launch(edge, launch, ca, uid, gid, expires, invocation))


def independent_context():
    ca = protected_public(EDGE_CA, 16384)
    # No system trust fallback in independent mode.
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.minimum_version = ssl.TLSVersion.TLSv1_3
    context.load_verify_locations(cadata=ca.decode("ascii"))
    return context, ca


def require_independent_edge(container, cid, original, ca):
    observed = protected_public(EDGE_APPROVAL, 1024)
    approved_cid, baseline, ca_sha, materials, expires, _, _ = parse_edge_approval(
        observed, os.getuid(), int(time.time()), operator=True)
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
    if independent:
        print("Independent edge operator only; separate root-approved Web launch required.")
    else:
        print("Run pnpm dev independently; start the dedicated backend when real data is needed.")
    print("Run pnpm dev:off before formal acceptance or to close the developer edge.")


def prepare_launch_handoff(config, container, state, context, ca):
    # Edge operator prepares a private candidate, never publishes root authority.
    # No Docker/Caddy mutation, process launch, role grant or approval issuance.
    owner.private_dir(state)
    edge = protected_public(EDGE_APPROVAL, 1024)
    cid, baseline, ca_sha, _, edge_expires, uid, gid = parse_edge_approval(
        edge, os.getuid(), int(time.time()), operator=True)
    record = json.loads((state / "record.json").read_text())
    owner.require(record.get("independent_enrollment") is True
                  and record.get("config") == str(config)
                  and record.get("container") == cid == owner.mounted(config, container),
                  "Independent handoff does not match operator state")
    original = (state / "Caddyfile.original").read_bytes()
    snippet = record.get("snippet", "")
    owner.require(re.fullmatch(r"/data/lanveriq-owner-dev-[a-f0-9]{32}\.caddy", snippet)
                  and owner.digest(original) == record.get("original") == baseline
                  and owner.digest(ca) == ca_sha, "Independent handoff baseline mismatch")
    active = owner.render_development_enrollment(original, snippet)
    owner.require(owner.digest(active) == record.get("active")
                  and config.read_bytes() == active
                  and owner.docker(container, "cat", "/etc/caddy/Caddyfile") == active,
                  "Independent handoff active configuration mismatch")
    proof_file = state / "proof.caddy"
    proof_stat = proof_file.lstat()
    owner.require(stat.S_ISREG(proof_stat.st_mode) and proof_stat.st_uid == os.getuid()
                  and stat.S_IMODE(proof_stat.st_mode) == 0o600 and proof_stat.st_nlink == 1
                  and proof_stat.st_size == 103, "Independent handoff proof metadata mismatch")
    proof_bytes = proof_file.read_bytes()
    proof = re.fullmatch(rb"header_up X-Lanveriq-Local-Probe-Edge ([a-f0-9]{64})\n", proof_bytes)
    owner.require(proof and owner.docker(container, "cat", snippet) == proof_bytes,
                  "Independent handoff proof mismatch")
    require_independent_edge(container, cid, original, ca)
    owner.require(owner.ports(443, True) and owner.ports(8443, True) and owner.ports(3100, False)
                  and owner.development_negative(context, next_ready=False),
                  "Independent handoff requires waiting runtime and closed business probe")
    invocation = observe_handoff_runtime(uid, gid)
    now = int(time.time())
    expiry = min(now + 120, edge_expires)
    data = ("schema_version=2\npurpose=development-web-launch\n"
            + "edge_sha256=" + owner.digest(edge) + "\n"
            + "boot_id=" + invocation[0] + "\ninvocation_id=" + invocation[1]
            + "\nmain_pid=" + str(invocation[2]) + "\nsnippet=" + snippet
            + "\nactive_sha256=" + owner.digest(active) + "\nproof=" + proof.group(1).decode("ascii")
            + "\nnot_before_unix=" + str(now) + "\nexpires_unix=" + str(expiry) + "\n").encode("ascii")
    parse_launch_approval(data, edge, edge_expires, now, invocation)
    owner.require(protected_public(EDGE_APPROVAL, 1024) == edge
                  and protected_public(EDGE_CA, 16384) == ca
                  and observe_handoff_runtime(uid, gid) == invocation
                  and time.time() < expiry, "Independent handoff observation changed")
    # One immutable candidate per invocation in the already private state.
    # Retain prior candidates for review; never overwrite or expose proof.
    target = state / ("launch-" + invocation[1] + ".candidate")
    fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "wb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    print("PASS: Private launch candidate prepared; independent root review/publication required")
    print("Candidate path: " + str(target))
    print("No launch approval was published.")


def offline_negative(context):
    # An absent backend is not an authenticated session. The exact existing
    # Caddy routes must fail closed; no proof or protected HTML on proxy errors.
    upstream_get = ("/devices", "/api/v1/auth/session", "/api/v1/auth/csrf",
                    "/api/v1/devices", owner.DETAIL_PROBE, owner.DETAIL_PROBE + "/network")
    blocked_get = ("/api/v1/monitoring/overview", "/devices/not-a-device",
                   "/api/v1/devices/not-a-device", owner.DETAIL_PROBE + "/inventory")
    document = {"Sec-Fetch-Mode": "navigate", "Sec-Fetch-Dest": "document"}
    return (all(owner.https_status(context, p) == 502 for p in upstream_get)
            and all(owner.https_status(context, p) == 404 for p in blocked_get)
            and owner.https_status(context, "/devices", headers=document) == 502
            and owner.https_status(context, "/devices", headers={**document, "RSC": "1"}) == 502
            and owner.https_status(context, "/devices", headers={owner.HEADER: "0" * 64}) == 502
            and all(owner.https_status(context, p, "POST") == 404
                    for p in ("/api/v1/devices", owner.DETAIL_PROBE)))


def daily_preflight(container, context):
    owner.require(owner.ports(443, True) and owner.ports(3100, False),
                  "Expected loopback Caddy and free 3100")
    # The backend may be absent, but never accept a non-loopback listener.
    backend_absent = owner.ports(8443, False)
    owner.require(backend_absent or owner.ports(8443, True),
                  "Expected absent or loopback backend on 8443")
    owner.validate(container)
    owner.require(owner.https_status(context, "/login") == 502,
                  "Expected trusted developer HTTPS with Next stopped")
    if backend_absent:
        owner.require(offline_negative(context),
                      "Expected unavailable backend and denied unsupported routes; check developer edge")
        print("PASS: Trusted HTTPS; backend not running; Web starts independently", flush=True)
        print("Start Server when needed; revalidate the session explicitly before using real data.", flush=True)
    else:
        owner.require(owner.negative(context, next_ready=False),
                      "Expected anonymous session/detail and unsupported route/method denials; check dedicated backend")
        print("PASS: Trusted HTTPS anonymous device/detail and unsupported route/method denials", flush=True)


def serve(config, container, state, context, *, independent=False, ca=None):
    owner.require(not independent, "Independent Web must use its separately approved runtime")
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
    expected = owner.render(original, record["snippet"], daily=True)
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
    daily_preflight(container, context)
    web = Path(__file__).resolve().parent.parent
    owner.require((web / "node_modules/next").is_dir(),
                  "Install dependencies once with pnpm install --frozen-lockfile")
    env = dict(os.environ)
    env.pop("LANVERIQ_PAGES_STATIC_EXPORT", None)
    # The ordinary daily launcher must never inherit the separate enrollment UI mount.
    env.pop("LANVERIQ_LOCAL_DEV_ENROLLMENT", None)
    env.pop("LANVERIQ_LOCAL_DEV_ENROLLMENT_EXPIRES", None)
    for key in ("WEB_UID", "WEB_GID", "EDGE_SHA256", "LAUNCH_SHA256", "CA_SHA256"):
        env.pop("LANVERIQ_LOCAL_DEV_" + key, None)
    env.update(LANVERIQ_LOCAL_DEV="1", LANVERIQ_LOCAL_DEV_PROOF=match.group(1).decode(),
               NEXT_TELEMETRY_DISABLED="1")
    print("Local Web: https://console.lanveriq.internal/login", flush=True)
    print("Native Next.js HMR; Ctrl+C stops Next only. No per-run Caddy edits.", flush=True)
    os.chdir(web)
    os.execvpe("pnpm", ["pnpm", "exec", "next", "dev", "--hostname", "127.0.0.1",
                        "--port", "3100"], env)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("enable", "serve", "disable", "prepare-launch"))
    parser.add_argument("--independent-enrollment", action="store_true",
                        help="Separately approved independent closed baseline only")
    args = parser.parse_args()
    owner.require(args.action != "prepare-launch" or args.independent_enrollment,
                  "Launch handoff requires explicit independent mode")
    owner.require(os.getuid() != 0 and not os.environ.get("CI") and
                  os.environ.get("GITHUB_ACTIONS") != "true", "Non-root local developer only")
    os.umask(0o077)
    if args.action == "serve" and args.independent_enrollment:
        serve_independent()
        return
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
            owner.require(not prior, "Independent edge cannot start Web as its operator; use separate runtime")
    context, ca = independent_context() if independent else (ssl.create_default_context(cafile=settings["ca"]),None)
    if args.action == "enable":
        enable(config, container, state, context, independent=independent, ca=ca)
    elif args.action == "prepare-launch":
        owner.require(state.exists(), "Independent edge is not configured")
        prepare_launch_handoff(config, container, state, context, ca)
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
