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

local_pg_preflight() {
    local version
    local_pg_require_running
    [[ "$(query "SELECT current_database()='postgres' AND EXISTS (SELECT 1 FROM pg_roles WHERE rolname=current_user AND rolsuper)")" == t ]] ||
        fail 'Expected authorized PostgreSQL maintenance database administrator.'
    version="$(query 'SHOW server_version_num')"
    [[ "$version" =~ ^18[0-9]{4}$ ]] || fail 'Expected PostgreSQL 18.'
    [[ "$(query 'SHOW password_encryption')" == scram-sha-256 ]] ||
        fail 'Expected PostgreSQL SCRAM password encryption.'
}
