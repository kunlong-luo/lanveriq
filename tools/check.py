#!/usr/bin/env python3
"""Common development checks: read-only readiness or isolated CI core L1."""
import argparse
import json
import os
from pathlib import Path
import pwd
import re
import secrets
import subprocess
import tempfile
import time
import sys

ROOT = Path(__file__).resolve().parents[1]
RUST = ("cargo", "+1.100.0")
# Fixed native commands: keep specialized workflow security checks and L2/L3
# outside this runner. Never accept arbitrary commands, flags or directories.
SUITES = {
    "web": (
        ("unit", ("pnpm", "test")),
        ("typecheck", ("pnpm", "typecheck")),
        ("build", ("pnpm", "build")),
    ),
    "server": (
        ("unit", ("./gradlew", "test")),
    ),
    "agent": (
        ("format", RUST + ("fmt", "--all", "--", "--check")),
        ("unit", RUST + ("test", "--workspace", "--locked")),
        ("connection_probe", RUST + ("test", "--locked", "--example", "local_connection_probe")),
        ("enrollment_rehearsal", RUST + ("test", "--locked", "--example", "linux_enrollment_rehearsal")),
        ("clippy", RUST + ("clippy", "--workspace", "--all-targets", "--locked", "--", "-D", "warnings")),
    ),
    "desktop": (
        ("library", RUST + ("test", "--locked", "--lib")),
        ("binary", RUST + ("test", "--locked", "--bin", "lanveriq-desktop-gpui-candidate")),
    ),
}
PORTS = {"caddy": 443, "server": 8443, "web": 3100}


def source():
    sha = subprocess.check_output(
        ("git", "rev-parse", "--verify", "HEAD"), cwd=ROOT, text=True).strip()
    if not re.fullmatch(r"[0-9a-f]{40}", sha):
        raise RuntimeError("Unrecognized Git source")
    return sha


def report(kind, sha, scope, checks):
    states = [entry["status"] for entry in checks.values()]
    overall = ("FAIL" if "FAIL" in states else
               "NOT_RUN" if "NOT_RUN" in states else "PASS")
    return {"schema_version": 1, "source": sha, "kind": kind, "scope": scope,
            "status": overall, "checks": checks,
            "production_approval": False}


def ci_allowed(env, uid):
    return (uid != 0 and env.get("CI") == "true"
            and env.get("GITHUB_ACTIONS") == "true")


def run_unit(scope, sha, execute=subprocess.run):
    checks = {}
    failed = False
    for name, argv in SUITES[scope]:
        if failed:
            checks[name] = {"status": "NOT_RUN"}
            continue
        print(f"=== {scope}:{name} ===", flush=True)
        try:
            result = execute(argv, cwd=ROOT / "apps" / scope, check=False)
            code = result.returncode
        except OSError:
            code = 127
        checks[name] = {"status": "PASS" if code == 0 else "FAIL", "exit_code": code}
        failed = code != 0
    return report("L1_CORE", sha, scope, checks)


def listener_state(rows, port):
    # ss -H -ltn, no PID, user, command-line or connection content.
    addresses = []
    for row in rows.splitlines():
        fields = row.split()
        if len(fields) < 5 or fields[0] != "LISTEN":
            return "FAIL", "UNEXPECTED_LISTENER_FORMAT"
        address = fields[3]
        if address.endswith(":" + str(port)):
            addresses.append(address)
    if not addresses:
        return "NOT_RUN", "NOT_LISTENING"
    loopback = {f"127.0.0.1:{port}", f"[::ffff:127.0.0.1]:{port}", f"[::1]:{port}"}
    if any(address not in loopback for address in addresses):
        return "FAIL", "NON_LOOPBACK_LISTENER"
    return "PASS", "LOOPBACK_LISTENER_ONLY"


def local_status(sha, execute=subprocess.run):
    checks = {}
    try:
        result = execute(("ss", "-H", "-ltn",
                          "( sport = :443 or sport = :8443 or sport = :3100 )"),
                         capture_output=True, text=True, timeout=5, check=False)
        if result.returncode:
            raise OSError()
    except (OSError, subprocess.TimeoutExpired):
        for name in PORTS:
            checks[name] = {"status": "NOT_RUN", "observation": "LISTENER_CHECK_UNAVAILABLE"}
    else:
        for name, port in PORTS.items():
            state, observation = listener_state(result.stdout, port)
            checks[name] = {"status": state, "observation": observation}
    checks["desktop"] = {"status": "NOT_RUN", "observation": "OWNER_WINDOW_OBSERVATION_REQUIRED"}
    return report("LOCAL_READINESS_ONLY", sha, "local", checks)


# A candidate VM readiness check, never an authorization or a launch gate.
# Hypervisor metadata is only an observation; it cannot establish independent
# ownership, absence of host shares, networking isolation or a cleanup result.
PF01_VM_TYPES = frozenset(("kvm", "qemu", "vmware", "oracle", "microsoft", "xen", "bochs"))
PF01_PORTS = (443, 5432, 6379, 8443, 3100)
PF01_SYSTEM_PATHS = ("/etc/lanveriq", "/etc/lanveriq-agent", "/var/lib/lanveriq", "/run/lanveriq")
PF01_USER_ROOTS = (("XDG_CONFIG_HOME", ".config"), ("XDG_DATA_HOME", ".local/share"),
                   ("XDG_STATE_HOME", ".local/state"), ("XDG_CACHE_HOME", ".cache"),
                   ("XDG_RUNTIME_DIR", None))


def absent_path(path):
    # lstat also rejects dangling symlinks; never read identity contents.
    try:
        path.lstat()
    except FileNotFoundError:
        return True
    return False


def pf01_readonly_query(argv):
    result = subprocess.run(argv, capture_output=True, text=True, timeout=5,
                            check=False, env={"PATH": "/usr/bin:/bin", "LANG": "C"})
    if len(result.stdout) > 32768:
        raise ValueError("oversized readiness response")
    return result.returncode, result.stdout.strip()


def pf01_candidate_readiness(sha, *, uid, euid, home, env,
                             query=pf01_readonly_query, absent=absent_path):
    names = ("ordinary_user", "virtualization", "identity_paths", "reserved_ports",
             "independent_scope_approval", "isolation_and_cleanup")
    checks = {name: {"status": "NOT_RUN"} for name in names}

    def result():
        data = report("PF01_VM_CANDIDATE_READINESS_ONLY", sha, "synthetic-development", checks)
        data.update({"execution_authorized": False, "registration_authorized": False,
                     "environment_prepared": False, "independent_l3": "NOT_APPROVED"})
        return data

    def mark(name, ok, reason):
        checks[name] = {"status": "PASS" if ok else "FAIL", "observation": reason}
        return ok

    if not mark("ordinary_user", uid > 0 and uid == euid
                and env.get("GITHUB_ACTIONS") != "true" and env.get("CI") != "true",
                "ORDINARY_NON_CI_USER_REQUIRED"):
        return result()

    try:
        vm_code, vm = query(("/usr/bin/systemd-detect-virt", "--vm"))
        container_code, container = query(("/usr/bin/systemd-detect-virt", "--container"))
        vm_ok = vm_code == 0 and vm in PF01_VM_TYPES and container_code == 1 and container == "none"
    except (OSError, ValueError, subprocess.SubprocessError):
        vm_ok = False
    if not mark("virtualization", vm_ok, "VM_METADATA_ONLY" if vm_ok else "VM_METADATA_NOT_CONFIRMED"):
        return result()

    try:
        home = Path(home)
        if not home.is_absolute() or home.resolve() != home or env.get("HOME") != str(home):
            raise ValueError("noncanonical home")
        paths = [Path(p) for p in PF01_SYSTEM_PATHS]
        for name, default in PF01_USER_ROOTS:
            fallback = str(home / default) if default is not None else f"/run/user/{uid}"
            root = Path(env.get(name) or fallback)
            # Shared or redirected XDG roots are not a fresh VM candidate.
            if not root.is_absolute() or root.resolve() != root:
                raise ValueError("noncanonical XDG root")
            if name == "XDG_RUNTIME_DIR":
                if root != Path(f"/run/user/{uid}"):
                    raise ValueError("noncanonical runtime")
            elif not root.is_relative_to(home):
                raise ValueError("XDG root outside home")
            paths.append(root / "lanveriq")
        paths.extend(home / default / "lanveriq" for _, default in PF01_USER_ROOTS if default is not None)
        identity_ok = all(absent(path) for path in paths)
    except (OSError, ValueError, RuntimeError):
        identity_ok = False
    if not mark("identity_paths", identity_ok,
                "NO_EXISTING_STANDARD_PATHS_OBSERVED" if identity_ok else "EXISTING_OR_UNVERIFIED_STATE"):
        return result()

    try:
        expression = "( " + " or ".join(f"sport = :{port}" for port in PF01_PORTS) + " )"
        code, rows = query(("/usr/bin/ss", "-H", "-ltn", expression))
        ports_ok = code == 0 and not rows
    except (OSError, ValueError, subprocess.SubprocessError):
        ports_ok = False
    mark("reserved_ports", ports_ok, "NO_LISTENERS_OBSERVED" if ports_ok else "PORTS_OCCUPIED_OR_UNVERIFIED")
    checks["independent_scope_approval"]["observation"] = "SEPARATE_APPROVAL_REQUIRED"
    checks["isolation_and_cleanup"]["observation"] = "HOST_SHARES_NETWORK_AND_CLEANUP_NOT_VERIFIED"
    return result()


# Only fixed, internal fixture resource names are accepted. No arbitrary PID,
# path, shell command, resource ID or cleanup callback is exposed by the CLI.
# Service adapters must register only resources created by the same session.
PF01_RESOURCE_NAMES = frozenset(("workspace", "approval", "tls_material",
                                 "network", "postgresql", "spring", "caddy",
                                 "next", "agent", "desktop", "fixture_child"))


class PF01Cleanup:
    """Verify each registered resource's absence, even after earlier failures.

    Internal lifecycle primitive, not a permission or host isolation check.
    Remove/absence callbacks are supplied by fixed resource adapters. They
    must be bounded and must not operate on resources outside their session.
    """
    def __init__(self):
        self._resources = []
        self._closed = False
        self._results = {}

    def register(self, name, remove, verify_absent):
        if (self._closed or name not in PF01_RESOURCE_NAMES
                or any(existing == name for existing, _, _ in self._resources)
                or not callable(remove) or not callable(verify_absent)):
            raise ValueError("invalid session resource registration")
        self._resources.append((name, remove, verify_absent))

    def close(self):
        if self._closed:
            return dict(self._results)
        self._closed = True
        for name, remove, verify_absent in reversed(self._resources):
            removed = verified = False
            try:
                remove()
                removed = True
            except (Exception, KeyboardInterrupt):
                pass
            try:
                verified = verify_absent() is True
            except (Exception, KeyboardInterrupt):
                pass
            self._results[name] = "PASS" if removed and verified else "FAIL"
        return dict(self._results)


def stop_owned_child(child):
    # Only an owned Popen child, not a PID supplied by a user or read from disk.
    # This primitive covers a direct child, not arbitrary descendant processes.
    if child.poll() is None:
        child.terminate()
        try:
            child.wait(timeout=5)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait(timeout=5)


def pf01_lifecycle_result(sha, work, cleanup):
    """Run fixed internal fixture work and always verify registered cleanup."""
    outcome = "FAIL"
    try:
        if work() is True:
            outcome = "PASS"
    except (Exception, KeyboardInterrupt):
        # Do not echo child exception arguments, paths, or environment.
        pass
    finally:
        removed = cleanup.close()
    checks = {"fixture_work": {"status": outcome},
              "cleanup": {"status": "PASS" if removed and all(
                  state == "PASS" for state in removed.values()) else "FAIL"}}
    checks.update({f"cleanup_{name}": {"status": state} for name, state in removed.items()})
    data = report("PF01_LIFECYCLE_REHEARSAL_ONLY", sha, "synthetic-ci", checks)
    data.update({"execution_authorized": False, "registration_authorized": False,
                 "environment_prepared": False, "independent_l3": "NOT_APPROVED",
                 "vm_isolation": "NOT_RUN", "service_lifecycle": "NOT_RUN"})
    return data


def pf01_lifecycle_rehearsal(sha):
    # Real but harmless, bounded CI rehearsal of owned workspace and child
    # cleanup only. No network, service startup, installation or credentials.
    cleanup = PF01Cleanup()

    def work():
        directory = tempfile.TemporaryDirectory(prefix="lanveriq-pf01-lifecycle-")
        root = Path(directory.name)
        cleanup.register("workspace", directory.cleanup, lambda: absent_path(root))
        if not root.is_dir() or root.stat().st_uid != os.getuid() or root.stat().st_mode & 0o077:
            return False
        # Constant code, no input, no descendants; no inherited user env.
        child = subprocess.Popen(
            (sys.executable, "-I", "-c", "import time; time.sleep(60)"),
            cwd=root, env={"PATH": "/usr/bin:/bin", "LANG": "C"},
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        cleanup.register("fixture_child", lambda: stop_owned_child(child),
                         lambda: child.poll() is not None)
        return child.poll() is None

    return pf01_lifecycle_result(sha, work, cleanup)


# Same PostgreSQL version as the existing real upstream TLS fixture. This
# adapter is an isolated CI rehearsal, not the persistent business database.
PF01_POSTGRES_IMAGE = "postgres:18.7"
PF01_SESSION_LABEL = "org.lanveriq.pf01.rehearsal"
PF01_PGDATA_ROOT = "/var/lib/postgresql"


def pf01_docker(args, *, timeout=15):
    # Explicit local runner socket, no inherited DOCKER_HOST/context or
    # caller-supplied command. Never emit inspect, credentials or child output.
    result = subprocess.run(("/usr/bin/docker", "--host", "unix:///var/run/docker.sock", *args),
                            capture_output=True, text=True, check=True, timeout=timeout,
                            env={"PATH": "/usr/bin:/bin", "LANG": "C"})
    if len(result.stdout) > 65536:
        raise ValueError("oversized container response")
    return result.stdout.strip()



def pf01_local_readiness(sha, *, uid, euid, home, env,
                         query=pf01_readonly_query, absent=absent_path, docker=pf01_docker):
    """Redacted metadata only, for the existing owner development machine.

    No service start/stop, identity reads, password prompt, SQL mutation or
    provisioning. A present original identity is expected, never a grant.
    """
    names = ("ordinary_user", "checkout", "identity_metadata", "listeners",
             "postgresql", "flyway_v34", "independent_runtime",
             "independent_trust", "owner_approval_and_cleanup")
    checks = {name: {"status": "NOT_RUN"} for name in names}

    def mark(name, status, observation):
        checks[name] = {"status": status, "observation": observation}

    def finish():
        data = report("PF01_LOCAL_READINESS_ONLY", sha, "existing-local-development", checks)
        data.update(execution_authorized=False, registration_authorized=False,
                    environment_prepared=False, independent_l3="NOT_APPROVED")
        return data

    if uid <= 0 or uid != euid or "CI" in env or "GITHUB_ACTIONS" in env:
        mark("ordinary_user", "FAIL", "ORDINARY_NON_CI_USER_REQUIRED")
        return finish()
    mark("ordinary_user", "PASS", "ORDINARY_USER_METADATA_ONLY")
    try:
        code, rows = query(("/usr/bin/git", "--no-optional-locks", "-C", str(ROOT),
                            "status", "--porcelain=v1", "--untracked-files=normal"))
        mark("checkout", "PASS" if code == 0 and not rows else "FAIL",
             "CLEAN_CHECKOUT" if code == 0 and not rows else "DIRTY_OR_UNVERIFIED_CHECKOUT")
    except (OSError, ValueError, subprocess.SubprocessError):
        mark("checkout", "NOT_RUN", "GIT_STATUS_UNAVAILABLE")
    try:
        home = Path(home)
        if not home.is_absolute() or home.resolve() != home or env.get("HOME") != str(home):
            raise ValueError("noncanonical home")
        paths = [Path(p) for p in PF01_SYSTEM_PATHS]
        for name, default in PF01_USER_ROOTS:
            fallback = str(home / default) if default is not None else f"/run/user/{uid}"
            root = Path(env.get(name) or fallback)
            if (not root.is_absolute() or root.resolve() != root or
                    (name == "XDG_RUNTIME_DIR" and root != Path(f"/run/user/{uid}")) or
                    (name != "XDG_RUNTIME_DIR" and not root.is_relative_to(home))):
                raise ValueError("noncanonical XDG root")
            paths.append(root / "lanveriq")
        paths.extend(home / default / "lanveriq" for _, default in PF01_USER_ROOTS if default is not None)
        # Do not read contents, follow final symlinks, or disclose locations.
        observed = [not absent(path) for path in dict.fromkeys(paths)]
        mark("identity_metadata", "NOT_RUN",
             "EXISTING_PATHS_REQUIRE_PROTECTION" if any(observed) else "NO_STANDARD_PATHS_OBSERVED_NOT_PROOF")
    except (OSError, ValueError, RuntimeError):
        mark("identity_metadata", "NOT_RUN", "IDENTITY_PATHS_UNVERIFIED")
    try:
        expression = "( " + " or ".join(f"sport = :{port}" for port in PF01_PORTS) + " )"
        code, rows = query(("/usr/bin/ss", "-H", "-ltn", expression))
        states = [listener_state(rows, port) for port in PF01_PORTS] if code == 0 else []
        if not states:
            mark("listeners", "NOT_RUN", "LISTENER_QUERY_UNAVAILABLE")
        elif any(state == "FAIL" for state, _ in states):
            mark("listeners", "FAIL", "NON_LOOPBACK_OR_UNVERIFIED_LISTENER")
        else:
            mark("listeners", "PASS", "OBSERVED_LISTENERS_LOOPBACK_OR_ABSENT")
        checks["listeners"]["ports"] = {str(port): observation
                                       for port, (_, observation) in zip(PF01_PORTS, states)}
    except (OSError, ValueError, subprocess.SubprocessError):
        mark("listeners", "NOT_RUN", "LISTENER_QUERY_UNAVAILABLE")

    try:
        # Existing project container only. Never start it, use remote Docker,
        # inspect environment/passwords or run arbitrary user-provided SQL.
        info = docker(("container", "inspect", "--format",
                       "{{.Id}}|{{.Name}}|{{.State.Running}}", "spark-postgres"))
        match = re.fullmatch(r"([a-f0-9]{64})\|/spark-postgres\|true", info)
        if not match:
            raise ValueError("expected existing running container")
        cid = match.group(1)
        if docker(("port", cid, "5432/tcp")) != "127.0.0.1:5432":
            raise ValueError("unexpected database bind")

        def sql(statement):
            return docker(("exec", "-e",
                           "PGOPTIONS=-c default_transaction_read_only=on -c statement_timeout=3000 -c lock_timeout=1000",
                           cid, "psql", "-X", "-w", "-qAt", "-v", "ON_ERROR_STOP=1",
                           "-U", "root", "-d", "lanveriq", "-c",
                           "BEGIN READ ONLY; " + statement + "; COMMIT"), timeout=10)

        metadata = sql("""SELECT current_database()='lanveriq',
            current_setting('server_version_num')::int BETWEEN 180000 AND 189999,
            EXISTS (SELECT 1 FROM pg_database WHERE datname=current_database()
                    AND pg_get_userbyid(datdba)='lanveriq'),
            current_setting('transaction_read_only')='on',
            to_regclass('public.flyway_schema_history') IS NOT NULL""")
        if metadata not in ("t|t|t|t|t", "t|t|t|t|f"):
            mark("postgresql", "FAIL", "EXPECTED_DATABASE_OWNER_VERSION_OR_READONLY_NOT_CONFIRMED")
        else:
            mark("postgresql", "PASS", "EXISTING_LOOPBACK_PG18_METADATA_ONLY")
            if metadata.endswith("|f"):
                mark("flyway_v34", "NOT_RUN", "FLYWAY_HISTORY_ABSENT_REVIEW_REQUIRED")
            else:
                migration = sql("""SELECT count(*) FILTER (WHERE version='34' AND success)=1,
                    count(*) FILTER (WHERE NOT success)=0,
                    to_regclass('public.development_enrollment_close_receipts') IS NOT NULL
                    FROM public.flyway_schema_history""")
                mark("flyway_v34", "PASS" if migration == "t|t|t" else "FAIL",
                     "V34_SUCCESS_ROW_AND_CLOSE_TABLE_OBSERVED_NOT_VALIDATION" if migration == "t|t|t"
                     else "V34_ABSENT_OR_UNVERIFIED_REVIEW_REQUIRED")
    except (OSError, ValueError, subprocess.SubprocessError):
        mark("postgresql", "NOT_RUN", "EXISTING_LOCAL_DATABASE_METADATA_UNAVAILABLE")
    mark("independent_runtime", "NOT_RUN", "SEPARATE_ROLE_AND_SCOPE_REVIEW_REQUIRED")
    mark("independent_trust", "NOT_RUN", "SEPARATE_PKI_AND_TLS_REVIEW_REQUIRED")
    mark("owner_approval_and_cleanup", "NOT_RUN", "SEPARATE_APPROVAL_AND_RECOVERY_REQUIRED")
    return finish()


class PF01Postgres:
    """Own a single fixed, networkless synthetic PostgreSQL container."""
    def __init__(self, session, password_file, docker=pf01_docker):
        if not re.fullmatch(r"[0-9a-f]{32}", session):
            raise ValueError("invalid fixture session")
        self.session = session
        self.name = "lanveriq-pf01-pg-" + session
        self.password_file = password_file
        self.docker = docker
        self.created_id = None

    def lookup(self):
        # A successful empty list, not an arbitrary inspect failure, proves
        # absence at the time of this query.
        rows = self.docker(("container", "ls", "--all", "--no-trunc",
                            "--filter", "name=^/" + self.name + "$", "--format", "{{.ID}}"))
        if not rows:
            return None
        if not re.fullmatch(r"[0-9a-f]{64}", rows):
            raise ValueError("ambiguous container identity")
        details = json.loads(self.docker(("container", "inspect", rows)))
        if not isinstance(details, list) or len(details) != 1:
            raise ValueError("ambiguous container inspection")
        info = details[0]
        if (info.get("Id") != rows or info.get("Name") != "/" + self.name
                or info.get("Config", {}).get("Labels", {}).get(PF01_SESSION_LABEL) != self.session
                or (self.created_id is not None and self.created_id != rows)):
            raise ValueError("container ownership mismatch")
        return info

    def verify_configuration(self, info):
        host = info["HostConfig"]
        if (host.get("NetworkMode") != "none" or host.get("PortBindings")
                or host.get("Privileged") is not False
                or set(host.get("Tmpfs") or {}) != {PF01_PGDATA_ROOT}
                or info["Config"].get("Image") != PF01_POSTGRES_IMAGE):
            raise ValueError("unexpected database isolation configuration")
        # Image-declared volumes must be replaced with tmpfs. Permit only the
        # session's readonly password mount and the explicitly fixed tmpfs.
        binds = [m for m in info["Mounts"] if m.get("Type") == "bind"]
        others = [m for m in info["Mounts"] if m.get("Type") != "bind"]
        if (len(binds) != 1 or binds[0].get("Source") != str(self.password_file)
                or binds[0].get("Destination") != "/run/secrets/synthetic-password"
                or binds[0].get("RW") is not False
                or any(m.get("Type") != "tmpfs" or m.get("Destination") != PF01_PGDATA_ROOT
                       for m in others)):
            raise ValueError("unexpected database mounts")

    def create(self, cleanup):
        if self.lookup() is not None:
            raise ValueError("fixture name already occupied")
        # Register before create so a lost create response cannot skip
        # cleanup of a subsequently visible, exactly labelled resource.
        cleanup.register("postgresql", self.remove, self.absent)
        created = self.docker(("container", "create", "--pull=never", "--name", self.name,
            "--label", PF01_SESSION_LABEL + "=" + self.session,
            "--network", "none", "--security-opt", "no-new-privileges",
            "--tmpfs", PF01_PGDATA_ROOT + ":rw,nosuid,nodev,noexec,size=256m",
            "--mount", "type=bind,src=" + str(self.password_file) +
            ",dst=/run/secrets/synthetic-password,readonly",
            "--env", "POSTGRES_DB=lanveriq", "--env", "POSTGRES_USER=lanveriq",
            "--env", "POSTGRES_PASSWORD_FILE=/run/secrets/synthetic-password",
            PF01_POSTGRES_IMAGE), timeout=30)
        if not re.fullmatch(r"[0-9a-f]{64}", created):
            raise ValueError("invalid create result")
        self.created_id = created
        info = self.lookup()
        if info is None:
            raise ValueError("created container not found")
        self.verify_configuration(info)
        self.docker(("container", "start", self.created_id), timeout=30)

    def ready(self):
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            try:
                # The TCP check is inside the networkless container; the SQL
                # query uses its private local Unix socket, no host connection.
                self.docker(("container", "exec", self.created_id, "pg_isready",
                             "-h", "127.0.0.1", "-U", "lanveriq", "-d", "lanveriq"), timeout=5)
                value = self.docker(("container", "exec", self.created_id, "psql",
                    "-U", "lanveriq", "-d", "lanveriq", "-XAtq", "-v", "ON_ERROR_STOP=1",
                    "-c", "SELECT current_database(), current_setting('server_version_num')"), timeout=5)
                return value == "lanveriq|180007"
            except subprocess.CalledProcessError:
                time.sleep(1)
        return False

    def remove(self):
        info = self.lookup()
        if info is not None:
            self.docker(("container", "rm", "--force", "--volumes", info["Id"]), timeout=30)

    def absent(self):
        return self.lookup() is None


def pf01_postgres_rehearsal(sha):
    cleanup = PF01Cleanup()

    def work():
        directory = tempfile.TemporaryDirectory(prefix="lanveriq-pf01-pg-")
        root = Path(directory.name)
        cleanup.register("workspace", directory.cleanup, lambda: absent_path(root))
        if root.stat().st_uid != os.getuid() or root.stat().st_mode & 0o077:
            return False
        password = root / "postgres-password"
        with os.fdopen(os.open(password, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                              0o600), "w") as out:
            out.write(secrets.token_hex(24))
        db = PF01Postgres(secrets.token_hex(16), password)
        db.create(cleanup)
        return db.ready()

    data = pf01_lifecycle_result(sha, work, cleanup)
    data["kind"] = "PF01_POSTGRES_LIFECYCLE_REHEARSAL_ONLY"
    data["postgresql_scope"] = "NETWORKLESS_SYNTHETIC_ONLY"
    return data


def pf01_next_port_absent(query=pf01_readonly_query):
    code, rows = query(("/usr/bin/ss", "-H", "-ltn", "( sport = :3100 )"))
    return code == 0 and not rows


def pf01_browser_session(sha):
    # Existing browser/native workflows only. Fixed application, port,
    # command and synthetic environment; never a general process launcher.
    cleanup = PF01Cleanup()

    def work():
        if (os.environ.get("LANVERIQ_SYNTHETIC_PF01_PAIRING") != "1"
                or os.environ.get("LANVERIQ_SYNTHETIC_PF01_BROWSER") != "1"
                or os.environ.get("LANVERIQ_SYNTHETIC_NEXTJS_PROBE") != "1"
                or not pf01_next_port_absent()):
            return False
        directory = tempfile.TemporaryDirectory(prefix="lanveriq-pf01-browser-")
        root = Path(directory.name)
        cleanup.register("workspace", directory.cleanup, lambda: absent_path(root))
        if root.stat().st_uid != os.getuid() or root.stat().st_mode & 0o077:
            return False
        env = dict(os.environ)
        env["LANVERIQ_SYNTHETIC_EDGE_SECRET"] = secrets.token_hex(32)
        # Start Node itself, not a pnpm or shell wrapper. Never signal an
        # externally supplied PID or claim this proves process-tree absence.
        with (root / "next.log").open("xb") as log:
            child = subprocess.Popen(("node", "node_modules/next/dist/bin/next",
                                      "start", "--hostname", "127.0.0.1", "--port", "3100"),
                                     cwd=ROOT / "apps/web", env=env,
                                     stdin=subprocess.DEVNULL, stdout=log, stderr=log)
        cleanup.register("next", lambda: stop_owned_child(child),
                         lambda: child.poll() is not None and pf01_next_port_absent())
        for _ in range(80):
            if child.poll() is not None:
                return False
            probe = subprocess.run(("/usr/bin/curl", "--silent", "--fail", "--noproxy", "*",
                                    "--max-time", "3", "-o", "/dev/null",
                                    "http://127.0.0.1:3100/synthetic-pf01-enrollment"),
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                   timeout=5, check=False)
            if probe.returncode == 0:
                break
            time.sleep(0.5)
        else:
            return False
        # The existing TLS orchestrator retains its own hosted guards and
        # business/cleanup failure status. No credentials in argv or report.
        subprocess.run(("python3", "-m", "py_compile",
                        "apps/server/tools/pf01_browser_fixture.py",
                        "apps/server/tools/verify-pf01-pairing.py",
                        "apps/desktop/tools/ordinary_recovery_smoke.py"),
                       cwd=ROOT, env=env, check=True, timeout=30)
        result = subprocess.run(("bash", "tools/verify-agent-upstream-tls.sh"),
                                cwd=ROOT, env=env, check=False)
        return result.returncode == 0

    data = pf01_lifecycle_result(sha, work, cleanup)
    data["kind"] = "PF01_BROWSER_SESSION_ONLY"
    data["next_cleanup_scope"] = "DIRECT_CHILD_AND_LISTENER"
    return data


def pf01_rehearsal_allowed(env, uid, euid):
    return (uid == euid and ci_allowed(env, uid)
            and env.get("RUNNER_ENVIRONMENT") == "github-hosted"
            and env.get("RUNNER_OS") == "Linux")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action")
    commands.add_parser("status", help="Read-only local listener status (default)")
    preflight = commands.add_parser("pf01-preflight", help="Read-only candidate metadata; never authorizes or starts PF-01")
    preflight.add_argument("--local", action="store_true", help="Existing local development machine, not empty VM")
    commands.add_parser("pf01-lifecycle-rehearsal", help="Hosted Linux CI only: verify owned dummy child and private workspace cleanup")
    commands.add_parser("pf01-postgres-rehearsal", help="Hosted Linux CI only: verify networkless temporary PostgreSQL lifecycle")
    commands.add_parser("pf01-browser-session", help="Hosted Linux CI only: own Next.js around existing PF-01 TLS probe")
    unit = commands.add_parser("unit", help="Core L1 commands on isolated non-root GitHub Actions only")
    unit.add_argument("scope", choices=tuple(SUITES))
    args = parser.parse_args()
    if args.action == "unit" and not ci_allowed(os.environ, os.getuid()):
        parser.error("Core runner is for isolated CI; use native component commands for local unit work")
    if args.action in ("pf01-lifecycle-rehearsal", "pf01-postgres-rehearsal", "pf01-browser-session") and not pf01_rehearsal_allowed(
            os.environ, os.getuid(), os.geteuid()):
        parser.error("PF-01 lifecycle rehearsal is isolated hosted Linux CI only")
    sha = source()
    if args.action == "unit":
        if os.environ.get("GITHUB_SHA") != sha:
            parser.error("Checked-out SHA does not match CI source")
        result = run_unit(args.scope, sha)
    elif args.action in ("pf01-lifecycle-rehearsal", "pf01-postgres-rehearsal", "pf01-browser-session"):
        if os.environ.get("GITHUB_SHA") != sha:
            parser.error("Checked-out SHA does not match CI source")
        result = {"pf01-lifecycle-rehearsal": pf01_lifecycle_rehearsal,
                  "pf01-postgres-rehearsal": pf01_postgres_rehearsal,
                  "pf01-browser-session": pf01_browser_session}[args.action](sha)
    elif args.action == "pf01-preflight":
        try:
            home = pwd.getpwuid(os.getuid()).pw_dir
        except KeyError:
            home = ""
        observe = pf01_local_readiness if args.local else pf01_candidate_readiness
        result = observe(sha, uid=os.getuid(), euid=os.geteuid(),
                         home=home, env=os.environ)
    else:
        result = local_status(sha)
    print(json.dumps(result, indent=2, sort_keys=True), flush=True)
    if args.action == "pf01-preflight":
        return 1 if result["status"] == "FAIL" else 2
    return 1 if result["status"] == "FAIL" else 0


if __name__ == "__main__":
    sys.exit(main())
