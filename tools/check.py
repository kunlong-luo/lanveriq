#!/usr/bin/env python3
"""Common development check entry: local read-only status, or CI core L1 tests."""
import argparse
import json
import os
from pathlib import Path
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action")
    commands.add_parser("status", help="Read-only local listener status (default)")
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
    else:
        result = local_status(sha)
    print(json.dumps(result, indent=2, sort_keys=True), flush=True)
    return 1 if result["status"] == "FAIL" else 0


if __name__ == "__main__":
    sys.exit(main())
