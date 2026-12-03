"""Static safety and SQL-client portability checks for manual database bootstrap.

No PostgreSQL, Docker, shared spark-db service, role or database is touched.
This deliberately does not replace a manual, disposable PostgreSQL acceptance.
"""

from pathlib import Path
import re
import os
import subprocess
import unittest


SQL_FILE = Path(__file__).with_name("provision-lanveriq-database.sql")


def active_sql() -> str:
    return "\n".join(
        line for line in SQL_FILE.read_text(encoding="utf-8").splitlines()
        if not line.lstrip().startswith("--")
    )


class ProvisioningSqlTest(unittest.TestCase):
    def test_only_standard_sql_and_no_psql_meta_commands(self):
        sql = active_sql()
        # A psql-only \set is rejected by JDBC/IDEA/DataGrip as SQLSTATE 42601.
        self.assertNotRegex(sql, r"(?m)^\s*\\")
        self.assertNotIn(":ON_ERROR_STOP", sql)
        self.assertEqual(sql.count("CREATE DATABASE lanveriq OWNER lanveriq;"), 1)
        self.assertNotRegex(sql, r"(?im)^\s*BEGIN\s*;")
        self.assertNotRegex(sql, r"(?im)^\s*COMMIT\s*;")

    def test_rejects_unintended_database_or_existing_objects(self):
        sql = active_sql()
        self.assertIn("current_database() <> 'postgres'", sql)
        self.assertIn("rolname = current_user AND rolsuper", sql)
        self.assertIn("pg_roles WHERE rolname = 'lanveriq'", sql)
        self.assertIn("pg_database WHERE datname = 'lanveriq'", sql)
        self.assertGreaterEqual(sql.count("RAISE EXCEPTION"), 4)
        self.assertLess(sql.index("pg_database WHERE datname = 'lanveriq'"),
                        sql.index("CREATE ROLE lanveriq"))

    def test_creates_only_login_disabled_database_owner(self):
        sql = active_sql()
        self.assertIn("CREATE ROLE lanveriq\n    NOLOGIN", sql)
        for policy in ("NOSUPERUSER", "NOCREATEDB", "NOCREATEROLE", "NOREPLICATION", "NOBYPASSRLS"):
            self.assertIn(policy, sql)
        self.assertIn("REVOKE ALL ON DATABASE lanveriq FROM PUBLIC;", sql)
        self.assertLess(sql.index("END\n$lanveriq_preflight$;"),
                        sql.index("CREATE DATABASE lanveriq OWNER lanveriq;"))

    def test_never_hardcodes_secrets_or_modifies_shared_database(self):
        sql = active_sql()
        self.assertNotRegex(sql, r"(?i)\bPASSWORD\s+['\"]")
        self.assertNotRegex(sql, r"(?i)\b(?:DROP|TRUNCATE|DELETE)\b")
        self.assertNotRegex(sql, r"(?i)\b(?:ALTER\s+ROLE|GRANT\s+ALL)\b")
        self.assertNotIn("iot_farm", sql)



class SharedProvisioningPreflightTest(unittest.TestCase):
    ROOT = Path(__file__).resolve().parents[3]
    HELPER = ROOT / "tools/local-postgres-common.sh"

    def test_entrypoints_reuse_preflight_before_role_changes(self):
        for name in ("setup-local-postgres.sh",):
            with self.subTest(name=name):
                source = Path(__file__).with_name(name).read_text(encoding="utf-8")
                self.assertIn("/tools/local-postgres-common.sh", source)
                self.assertIn('local_pg_require_terminal "$@"', source)
                self.assertIn("local_pg_preflight", source)
                self.assertIn("local_pg_confirm", source)
                self.assertNotIn("SHOW server_version_num", source)
                self.assertNotIn("SHOW password_encryption", source)
                self.assertLess(source.index("local_pg_preflight"), source.index("CREATE "))

    def test_common_preflight_accepts_only_expected_synthetic_responses(self):
        # A shell function shadows Docker: this test never opens a Docker socket.
        fixture = """
set -euo pipefail
source "$1"
docker() {
    case "$1" in
        inspect) printf '%s\\n' "$RUNNING" ;;
        port) printf '127.0.0.1:5432\\n' ;;
        exec)
            [[ "$*" == *"spark-postgres psql -X -w -At -v ON_ERROR_STOP=1 -U root -d postgres -c "* ]] || exit 98
            case "${!#}" in
                SELECT*) printf '%s\\n' "$ADMIN_OK" ;;
                'SHOW server_version_num') printf '%s\\n' "$VERSION" ;;
                'SHOW password_encryption') printf '%s\\n' "$SCRAM" ;;
                *) exit 98 ;;
            esac ;;
        *) exit 98 ;;
    esac
}
local_pg_preflight
echo PREFLIGHT_OK
"""
        good = dict(RUNNING="true", ADMIN_OK="t", VERSION="180007", SCRAM="scram-sha-256")
        cases = [
            ({}, None),
            ({"RUNNING": "false"}, "not running"),
            ({"ADMIN_OK": "f"}, "administrator"),
            ({"VERSION": "170007"}, "PostgreSQL 18"),
            ({"VERSION": "18"}, "PostgreSQL 18"),
            ({"SCRAM": "md5"}, "SCRAM"),
        ]
        for override, message in cases:
            with self.subTest(override=override):
                result = subprocess.run(
                    ["bash", "-c", fixture, "preflight-test", str(self.HELPER)],
                    env={**os.environ, **good, **override},
                    capture_output=True, text=True, timeout=5,
                )
                if message is None:
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(result.stdout.strip(), "PREFLIGHT_OK")
                else:
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn(message, result.stderr)
                    self.assertNotIn("PREFLIGHT_OK", result.stdout)

    def test_loopback_checked_before_admin_sql(self):
        fixture = """
set -euo pipefail
source "$1"
docker() {
    case "$1" in
        inspect) printf 'true\\n' ;;
        port)
            [[ "$*" == 'port spark-postgres 5432/tcp' ]] || exit 98
            printf '%s\\n' "$PORT_BINDING" ;;
        exec)
            echo ADMIN_SQL >&2
            case "${!#}" in
                SELECT*) printf 't\\n' ;;
                'SHOW server_version_num') printf '180007\\n' ;;
                'SHOW password_encryption') printf 'scram-sha-256\\n' ;;
                *) exit 98 ;;
            esac ;;
        *) exit 98 ;;
    esac
}
local_pg_preflight
echo PREFLIGHT_OK
"""
        for binding in ("127.0.0.1:5432", "0.0.0.0:5432", "[::]:5432",
                        "", "127.0.0.1:5432\n0.0.0.0:5432"):
            with self.subTest(binding=binding):
                result = subprocess.run(
                    ["bash", "-c", fixture, "loopback-test", str(self.HELPER)],
                    env={**os.environ, "PORT_BINDING": binding},
                    capture_output=True, text=True, timeout=5,
                )
                if binding == "127.0.0.1:5432":
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(result.stderr.count("ADMIN_SQL"), 3)
                else:
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn("IPv4 loopback", result.stderr)
                    self.assertNotIn("ADMIN_SQL", result.stderr)
                    self.assertNotIn("PREFLIGHT_OK", result.stdout)
        source = Path(__file__).with_name("setup-local-postgres.sh").read_text()
        self.assertIn("local_pg_preflight", source)

    def test_fixed_role_checks_reject_missing_or_unexpected_evidence(self):
        fixture = """
set -euo pipefail
source "$1"
query() {
    case "$1" in
        *pg_auth_members*)
            [[ "$1" == *"m.member = r.oid"* && "$1" == *"r.rolname = 'lanveriq'"* &&
               "$1" == *"NOT r.rolsuper"* && "$1" == *"NOT r.rolcreatedb"* &&
               "$1" == *"NOT r.rolcreaterole"* && "$1" == *"NOT r.rolreplication"* &&
               "$1" == *"NOT r.rolbypassrls"* ]] || exit 98
            printf '%s\\n' "$ROLE_OK" ;;
        *pg_authid*)
            [[ "$1" == *"COALESCE(rolpassword LIKE 'SCRAM-SHA-256"* &&
               "$1" == *"rolname = 'lanveriq'"* ]] || exit 98
            printf '%s\\n' "$SCRAM_OK" ;;
        *) exit 98 ;;
    esac
}
local_pg_require_restricted_role
local_pg_require_scram_role_password
echo ROLE_OK
"""
        for role, scram in (("t", "t"), ("f", "t"), ("", "t"),
                            ("t", "f"), ("t", ""), ("unexpected", "t")):
            with self.subTest(role=role, scram=scram):
                result = subprocess.run(
                    ["bash", "-c", fixture, "role-test", str(self.HELPER)],
                    env={**os.environ, "ROLE_OK": role, "SCRAM_OK": scram},
                    capture_output=True, text=True, timeout=5,
                )
                if role == scram == "t":
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(result.stdout.strip(), "ROLE_OK")
                else:
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn("manual security review", result.stderr)
                    self.assertNotIn("ROLE_OK", result.stdout)

    def test_provisioning_checks_roles_before_recovery_and_login(self):
        source = Path(__file__).with_name("setup-local-postgres.sh").read_text()
        self.assertLess(source.index("local_pg_require_restricted_role"),
                        source.index("'RECOVER lanveriq'"))
        self.assertLess(source.index("local_pg_require_scram_role_password"),
                        source.index("lanveriq already exists and can log in"))
        self.assertIn("local_pg_require_restricted_role\nlocal_pg_require_scram_role_password\ndocker exec", source)
        self.assertNotIn("FROM pg_authid", source)

    def test_confirmation_requires_exact_operation_token(self):
        fixture = 'set -euo pipefail; source "$1"; local_pg_confirm Review "RECOVER lanveriq"; echo APPROVED'
        for reply in ("RECOVER lanveriq", "CREATE lanveriq", "yes", "", "RECOVER lanveriq "):
            with self.subTest(reply=reply):
                result = subprocess.run(
                    ["bash", "-c", fixture, "confirm-test", str(self.HELPER)],
                    input=reply + "\n", capture_output=True, text=True, timeout=5,
                )
                if reply == "RECOVER lanveriq":
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertIn("APPROVED", result.stdout)
                else:
                    self.assertNotEqual(result.returncode, 0)
                    self.assertNotIn("APPROVED", result.stdout)

    def test_readonly_device_preflight_uses_only_shared_container_gate(self):
        source = Path(__file__).with_name("preflight-local-device-identity.sh").read_text(encoding="utf-8")
        self.assertIn("/tools/local-postgres-common.sh", source)
        self.assertIn('local_pg_require_terminal "$@"', source)
        self.assertIn("local_pg_require_running", source)
        self.assertNotIn("local_pg_preflight", source)
        self.assertNotIn("docker inspect", source)
        self.assertIn("BEGIN READ ONLY;", source)
        self.assertIn("default_transaction_read_only=on", source)
        self.assertIn("-U lanveriq -d lanveriq", source)
        self.assertNotIn("-U root", source)

    def test_container_gate_never_runs_admin_queries_or_service_commands(self):
        # The only allowed operation is a fixed-container inspect.
        fixture = """
set -euo pipefail
source "$1"
docker() {
    [[ "$#" == 4 && "$1" == inspect && "$2" == -f &&
       "$3" == '{{.State.Running}}' && "$4" == spark-postgres ]] || {
        echo UNEXPECTED_DOCKER_OPERATION >&2; exit 98;
    }
    [[ "$MODE" != missing ]] || return 1
    printf '%s\\n' "$MODE"
}
local_pg_require_running
echo CONTAINER_OK
"""
        for mode in ("true", "false", "missing", "unexpected"):
            with self.subTest(mode=mode):
                result = subprocess.run(
                    ["bash", "-c", fixture, "container-gate-test", str(self.HELPER)],
                    env={**os.environ, "MODE": mode},
                    capture_output=True, text=True, timeout=5,
                )
                self.assertNotIn("UNEXPECTED_DOCKER_OPERATION", result.stderr)
                if mode == "true":
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(result.stdout.strip(), "CONTAINER_OK")
                else:
                    self.assertNotEqual(result.returncode, 0)
                    self.assertNotIn("CONTAINER_OK", result.stdout)

    def test_retired_second_database_initializer_is_absent(self):
        self.assertFalse(Path(__file__).with_name("setup-local-enrollment-postgres.sh").exists())

    def test_noninteractive_entrypoints_reject_before_docker(self):
        for name in ("setup-local-postgres.sh",
                     "preflight-local-device-identity.sh"):
            with self.subTest(name=name):
                result = subprocess.run(
                    ["bash", str(Path(__file__).with_name(name))],
                    env={**os.environ, "CI": "true"},
                    stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=5,
                )
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("never CI", result.stderr)

if __name__ == "__main__":
    unittest.main()
