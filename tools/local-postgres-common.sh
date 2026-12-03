#!/usr/bin/env bash
# Shared local PostgreSQL provisioning preflight; source from reviewed entrypoints.
# Sourcing has no Docker, SQL, service or filesystem side effects.
readonly CONTAINER='spark-postgres'
readonly ADMIN='root'

fail() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }

local_pg_require_terminal() {
    [[ $# == 0 && -t 0 && -t 1 && ! -v CI && ! -v GITHUB_ACTIONS ]] ||
        fail 'Run without arguments from an interactive local terminal, never CI.'
}

# Exact per-operation approval; caller retains its own fixed wording/token.
local_pg_confirm() {
    local choice
    printf '%s\n' "$1"
    IFS= read -r -p "Type '$2' to proceed: " choice
    [[ "$choice" == "$2" ]] || fail 'Cancelled; no further database changes.'
}

query() {
    docker exec -i "$CONTAINER" psql -X -w -At -v ON_ERROR_STOP=1 \
        -U "$ADMIN" -d postgres -c "$1"
}

# Read-only container availability; usable without administrator SQL.
local_pg_require_running() {
    local state
    command -v docker >/dev/null || fail 'Docker CLI is required.'
    state="$(docker inspect -f '{{.State.Running}}' "$CONTAINER" 2>/dev/null)" ||
        fail 'Expected existing spark-postgres container; no service will be started.'
    [[ "$state" == true ]] || fail 'spark-postgres is not running.'
}

# The sole persistent local database initializer checks loopback before admin SQL.
# Reject unknown modes before Docker.
local_pg_preflight() {
    local version
    [[ $# == 0 ]] || fail 'Unexpected PostgreSQL preflight mode.'
    local_pg_require_running
    [[ "$(docker port "$CONTAINER" 5432/tcp)" == '127.0.0.1:5432' ]] ||
        fail 'Expected PostgreSQL published only on IPv4 loopback port 5432.'
    [[ "$(query "SELECT current_database()='postgres' AND EXISTS (SELECT 1 FROM pg_roles WHERE rolname=current_user AND rolsuper)")" == t ]] ||
        fail 'Expected authorized PostgreSQL maintenance database administrator.'
    version="$(query 'SHOW server_version_num')"
    [[ "$version" =~ ^18[0-9]{4}$ ]] || fail 'Expected PostgreSQL 18.'
    [[ "$(query 'SHOW password_encryption')" == scram-sha-256 ]] ||
        fail 'Expected PostgreSQL SCRAM password encryption.'
}

# Fixed, read-only checks for the single local business role. Never print a
# password verifier or a role membership list; never repair grants here.
local_pg_require_restricted_role() {
    [[ "$(query "SELECT NOT r.rolsuper AND NOT r.rolcreatedb AND NOT r.rolcreaterole
        AND NOT r.rolreplication AND NOT r.rolbypassrls
        AND NOT EXISTS (SELECT 1 FROM pg_auth_members m WHERE m.member = r.oid)
        FROM pg_roles r WHERE r.rolname = 'lanveriq'")" == t ]] ||
        fail 'Unexpected lanveriq role privileges or memberships; manual security review required.'
}

local_pg_require_scram_role_password() {
    [[ "$(query "SELECT COALESCE(rolpassword LIKE 'SCRAM-SHA-256$%', FALSE)
        FROM pg_authid WHERE rolname = 'lanveriq'")" == t ]] ||
        fail 'Expected existing SCRAM password verifier; manual security review required.'
}
