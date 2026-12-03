#!/usr/bin/env python3
"""Common development checks: read-only readiness or isolated CI core L1."""
import argparse
import json
import os
from pathlib import Path
import pwd
import re
import subprocess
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action")
    commands.add_parser("status", help="Read-only local listener status (default)")
    commands.add_parser("pf01-preflight", help="Read-only candidate VM metadata; never authorizes or starts PF-01")
    unit = commands.add_parser("unit", help="Core L1 commands on isolated non-root GitHub Actions only")
    unit.add_argument("scope", choices=tuple(SUITES))
    args = parser.parse_args()
    if args.action == "unit" and not ci_allowed(os.environ, os.getuid()):
        parser.error("Core runner is for isolated CI; use native component commands for local unit work")
    sha = source()
    if args.action == "unit":
        if os.environ.get("GITHUB_SHA") != sha:
            parser.error("Checked-out SHA does not match CI source")
        result = run_unit(args.scope, sha)
    elif args.action == "pf01-preflight":
        try:
            home = pwd.getpwuid(os.getuid()).pw_dir
        except KeyError:
            home = ""
        result = pf01_candidate_readiness(sha, uid=os.getuid(), euid=os.geteuid(),
                                         home=home, env=os.environ)
    else:
        result = local_status(sha)
    print(json.dumps(result, indent=2, sort_keys=True), flush=True)
    if args.action == "pf01-preflight":
        return 1 if result["status"] == "FAIL" else 2
    return 1 if result["status"] == "FAIL" else 0


if __name__ == "__main__":
    sys.exit(main())
