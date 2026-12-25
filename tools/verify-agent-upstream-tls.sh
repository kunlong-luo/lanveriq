#!/usr/bin/env bash
# MANUAL ONLY: actual Spring Boot/Tomcat upstream TLS with synthetic PKI + PG18.
# It does not start Caddy, expose Agent APIs or authorize any endpoint data.
set -Eeuo pipefail
umask 077

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
TMP="$(mktemp -d)"
DB_CID=""
RESTORE_CID=""
RESTORE_NET=""
APP_PID=""
CADDY_CID=""
CADDY_DATA_VOLUME=""
CADDY_CONFIG_VOLUME=""
BRIDGE_MODE="${LANVERIQ_SYNTHETIC_CADDY_BRIDGE:-0}"
# Optional Linux-primary, synthetic-only Rust Agent CSR -> Caddy/Tomcat proof.
# Never invoked by a production Agent, nor available without bridge opt-in.
LINUX_CSR_MODE="${LANVERIQ_SYNTHETIC_LINUX_CSR:-0}"
# Independent, CI-only actual Rust HTTPS business request opt-in.
BUSINESS_MODE="${LANVERIQ_SYNTHETIC_AGENT_BUSINESS_LOOP:-0}"
# P0: CI-only same-device Rust write -> scoped Spring Console read.
CHAIN_READ_MODE="${LANVERIQ_SYNTHETIC_CHAIN_READ:-0}"
# P0: opt-in real Chromium reading the same Rust-origin device via Next.js.
CHAIN_UI_MODE="${LANVERIQ_SYNTHETIC_CHAIN_UI:-0}"
# P0 inventory end-to-end: separate CI-only explicit socket + outbound consent.
INVENTORY_CHAIN_MODE="${LANVERIQ_SYNTHETIC_INVENTORY_CHAIN:-0}"
# Independent opt-in: actual host OS/CPU/RAM only, disposable Linux runner.
LINUX_SAMPLE_MODE="${LANVERIQ_SYNTHETIC_LINUX_READONLY_SAMPLE:-0}"
PF02_RUNTIME_MODE="${LANVERIQ_SYNTHETIC_PF02_RUNTIME:-0}"
PF03_ASSET_MODE="${LANVERIQ_SYNTHETIC_PF03_ASSET_FIELDS:-0}"
[[ "$PF03_ASSET_MODE" == 0 || ( "$PF03_ASSET_MODE" == 1 &&
    "$BRIDGE_MODE" == 1 && "$BUSINESS_MODE" == 1 && "$INVENTORY_CHAIN_MODE" == 1 &&
    "$LINUX_SAMPLE_MODE" == 1 && "$CHAIN_UI_MODE" == 1 &&
    "${GITHUB_ACTIONS:-}" == true && "${RUNNER_OS:-}" == Linux &&
    "${RUNNER_ENVIRONMENT:-}" == github-hosted && "$(id -u)" != 0 ) ]] || {
    echo "FAIL: PF-03 requires explicit disposable hosted Batch A mode" >&2
    exit 1
}
[[ "$PF02_RUNTIME_MODE" == 0 || ( "$PF02_RUNTIME_MODE" == 1 &&
    "$BRIDGE_MODE" == 1 && "$BUSINESS_MODE" == 1 && "$INVENTORY_CHAIN_MODE" == 1 &&
    "$LINUX_SAMPLE_MODE" == 1 && "$CHAIN_UI_MODE" == 1 &&
    "${GITHUB_ACTIONS:-}" == true && "${RUNNER_OS:-}" == Linux &&
    "${RUNNER_ENVIRONMENT:-}" == github-hosted && "$(id -u)" != 0 ) ]] || {
    echo "FAIL: PF-02 requires explicit disposable hosted Batch A mode" >&2
    exit 1
}
PF08_EVENT_MODE="${LANVERIQ_SYNTHETIC_PF08_EVENTS:-0}"
[[ "$PF08_EVENT_MODE" == 0 || ( "$PF08_EVENT_MODE" == 1 &&
    "$PF02_RUNTIME_MODE" == 1 && "$PF03_ASSET_MODE" == 1 ) ]] || {
    echo "FAIL: PF-08 events require explicit disposable hosted Batch A mode" >&2
    exit 1
}
EVENTS_ENABLED=false
if [[ "$PF08_EVENT_MODE" == 1 ]]; then EVENTS_ENABLED=true; fi
PF08_METRIC_MODE="${LANVERIQ_SYNTHETIC_PF08_METRICS:-0}"
[[ "$PF08_METRIC_MODE" == 0 || ( "$PF08_METRIC_MODE" == 1 &&
    "$PF08_EVENT_MODE" == 1 && "$PF03_ASSET_MODE" == 1 ) ]] || {
    echo "FAIL: PF-08 metrics require explicit disposable hosted Batch A mode" >&2
    exit 1
}
# One-time EQ-01 measurement, never a product runtime switch.
EQ01_ACTIVE_MODE="${LANVERIQ_SYNTHETIC_EQ01_ACTIVE:-0}"
[[ "$EQ01_ACTIVE_MODE" == 0 || ( "$EQ01_ACTIVE_MODE" == 1 &&
    "$PF08_METRIC_MODE" == 1 && "${GITHUB_REF:-}" == refs/heads/main &&
    "${GITHUB_ACTIONS:-}" == true && "${RUNNER_ENVIRONMENT:-}" == github-hosted &&
    "${RUNNER_OS:-}" == Linux && "$(id -u)" != 0 ) ]] || {
    echo "FAIL: EQ-01 requires hosted main Batch A fixture" >&2
    exit 1
}
EQ01_QUEUE_MODE="${LANVERIQ_SYNTHETIC_EQ01_QUEUE:-0}"
[[ "$EQ01_QUEUE_MODE" == 0 || ( "$EQ01_QUEUE_MODE" == 1 &&
    "$PF08_METRIC_MODE" == 1 && "${GITHUB_REF:-}" == refs/heads/main &&
    "${GITHUB_ACTIONS:-}" == true && "${RUNNER_ENVIRONMENT:-}" == github-hosted &&
    "${RUNNER_OS:-}" == Linux && "$(id -u)" != 0 ) ]] || {
    echo "FAIL: EQ-01 queue requires hosted main Batch A fixture" >&2
    exit 1
}
METRICS_ENABLED=false
BUSINESS_FLYWAY_TARGET=34
if [[ "$PF08_METRIC_MODE" == 1 ]]; then
    METRICS_ENABLED=true
    BUSINESS_FLYWAY_TARGET=36
fi
INVENTORY_ENABLED=false
if [[ "$INVENTORY_CHAIN_MODE" == 1 ]]; then INVENTORY_ENABLED=true; fi
CONSOLE_MODE="${LANVERIQ_SYNTHETIC_CONSOLE_SESSION:-0}"
PAIRING_MODE="${LANVERIQ_SYNTHETIC_PF01_PAIRING:-0}"
PAIRING_NATIVE_MODE="${LANVERIQ_SYNTHETIC_PF01_NATIVE:-0}"
[[ "$PAIRING_NATIVE_MODE" == 0 || ( "$PAIRING_NATIVE_MODE" == 1 && "$PAIRING_MODE" == 1 ) ]] || {
    echo "Native pairing requires the dedicated disposable PF-01 fixture" >&2
    exit 1
}
[[ "$PAIRING_MODE" == 0 || ( "$PAIRING_MODE" == 1 &&
    "$BRIDGE_MODE" == 1 && "$LINUX_CSR_MODE" == 0 &&
    "$BUSINESS_MODE" == 0 && "$CONSOLE_MODE" == 1 &&
    "${GITHUB_ACTIONS:-}" == true && "${RUNNER_OS:-}" == Linux &&
    "${RUNNER_ENVIRONMENT:-}" == github-hosted ) ]] || {
    echo "PF-01 requires a dedicated disposable GitHub-hosted Linux fixture" >&2
    exit 1
}
BROWSER_MODE="${LANVERIQ_SYNTHETIC_BROWSER_PROBE:-0}"
NEXTJS_MODE="${LANVERIQ_SYNTHETIC_NEXTJS_PROBE:-0}"
PAIRING_BROWSER_MODE="${LANVERIQ_SYNTHETIC_PF01_BROWSER:-0}"
PAIRING_READ_ENABLED=false
[[ "$PAIRING_BROWSER_MODE" == 0 || ( "$PAIRING_BROWSER_MODE" == 1 &&
    "$PAIRING_MODE" == 1 && "$BROWSER_MODE" == 1 && "$NEXTJS_MODE" == 1 &&
    -x "${LANVERIQ_BROWSER_PYTHON:-}" ) ]] || {
    echo "PF-01 browser requires the dedicated hosted pairing/Next.js fixture" >&2
    exit 1
}
if [[ "$PAIRING_BROWSER_MODE" == 1 ]]; then PAIRING_READ_ENABLED=true; fi
AUTH_UI_MODE="${LANVERIQ_SYNTHETIC_AUTH_UI_PROBE:-0}"
MULTI_ADMIN_MODE="${LANVERIQ_SYNTHETIC_MULTI_ADMIN_PROBE:-0}"
OWNER_WEB_MODE="${LANVERIQ_SYNTHETIC_LOCAL_OWNER_WEB:-0}"
PF06_MANAGEMENT_MODE="${LANVERIQ_SYNTHETIC_PF06_MANAGEMENT:-0}"
PF06_MANAGEMENT_ENABLED=false
[[ "$PF06_MANAGEMENT_MODE" == 0 || ( "$PF06_MANAGEMENT_MODE" == 1 &&
    "$OWNER_WEB_MODE" == 1 && "${LANVERIQ_SYNTHETIC_OWNER_NATIVE:-0}" == 1 &&
    "$BRIDGE_MODE" == 1 && "$CONSOLE_MODE" == 1 && "$BROWSER_MODE" == 1 &&
    "$NEXTJS_MODE" == 1 && "$PAIRING_MODE" == 0 && "$BUSINESS_MODE" == 0 &&
    "${GITHUB_ACTIONS:-}" == true && "${RUNNER_OS:-}" == Linux &&
    "${RUNNER_ENVIRONMENT:-}" == github-hosted && "$(id -u)" != 0 ) ]] || {
    echo "FAIL: PF-06 management requires disposable hosted native Owner fixture" >&2
    exit 1
}
if [[ "$PF06_MANAGEMENT_MODE" == 1 ]]; then PF06_MANAGEMENT_ENABLED=true; fi
# Only the already-gated disposable native Owner job may opt in.
# No host or ordinary CLI invocation, and no default Flyway change.
EQ04_ADMISSION_MODE="${LANVERIQ_SYNTHETIC_EQ04_ADMISSION:-0}"
EQ04_ADMISSION_ENABLED=false
EQ04_CONSOLE_FLYWAY_TARGET=34
[[ "$EQ04_ADMISSION_MODE" == 0 || ( "$EQ04_ADMISSION_MODE" == 1 &&
    "$PF06_MANAGEMENT_MODE" == 1 && "${RUNNER_OS:-}" == Linux &&
    "${RUNNER_ENVIRONMENT:-}" == github-hosted && "${GITHUB_ACTIONS:-}" == true &&
    "$(id -u)" != 0 ) ]] || {
    echo "FAIL: EQ-04 admission requires disposable hosted native Owner fixture" >&2
    exit 1
}
if [[ "$EQ04_ADMISSION_MODE" == 1 ]]; then
    EQ04_ADMISSION_ENABLED=true
    EQ04_CONSOLE_FLYWAY_TARGET=37
fi
PF05_WSS_MODE="${LANVERIQ_SYNTHETIC_PF05_WSS:-0}"
PF05_WSS_ENABLED=false
[[ "$PF05_WSS_MODE" == 0 || ( "$PF05_WSS_MODE" == 1 &&
    "$CHAIN_UI_MODE" == 1 && "$CHAIN_READ_MODE" == 1 && "$BUSINESS_MODE" == 1 &&
    "$BRIDGE_MODE" == 1 && "$CONSOLE_MODE" == 1 && "$BROWSER_MODE" == 1 &&
    "$NEXTJS_MODE" == 1 && "$PAIRING_MODE" == 0 && "$OWNER_WEB_MODE" == 0 &&
    "${GITHUB_ACTIONS:-}" == true && "${RUNNER_OS:-}" == Linux &&
    "${RUNNER_ENVIRONMENT:-}" == github-hosted && "$(id -u)" != 0 ) ]] || {
    echo "FAIL: PF-05 WSS requires explicit disposable hosted Batch A mode" >&2
    exit 1
}
if [[ "$PF05_WSS_MODE" == 1 ]]; then PF05_WSS_ENABLED=true; fi
# EQ-02 diagnostic only; never enable product flags or combine with EQ-01.
EQ02_HTTP_MODE="${LANVERIQ_SYNTHETIC_EQ02_HTTP:-0}"
EQ02_MIXED_MODE="${LANVERIQ_SYNTHETIC_EQ02_MIXED:-0}"
EQ02_RUST_MODE="${LANVERIQ_SYNTHETIC_EQ02_RUST:-0}"
EQ02_QUEUE_MODE="${LANVERIQ_SYNTHETIC_EQ02_QUEUE:-0}"
[[ "$EQ02_QUEUE_MODE" == 0 || ( "$EQ02_QUEUE_MODE" == 1 &&
    "$EQ02_HTTP_MODE" == 0 && "$EQ02_MIXED_MODE" == 0 && "$EQ02_RUST_MODE" == 0 &&
    "$PF05_WSS_MODE" == 1 && "$PF08_METRIC_MODE" == 1 && "$PF08_EVENT_MODE" == 1 &&
    "$PF03_ASSET_MODE" == 1 && "$PF02_RUNTIME_MODE" == 1 &&
    "$EQ01_ACTIVE_MODE" == 0 && "$EQ01_QUEUE_MODE" == 0 &&
    "${GITHUB_REF:-}" == refs/heads/main && "${GITHUB_EVENT_NAME:-}" == workflow_dispatch &&
    "${GITHUB_ACTIONS:-}" == true && "${RUNNER_ENVIRONMENT:-}" == github-hosted &&
    "${RUNNER_OS:-}" == Linux && "$(id -u)" != 0 ) ]] || {
    echo "FAIL: EQ-02 queue requires exclusive hosted main Batch A manual mode" >&2
    exit 1
}
export LANVERIQ_SYNTHETIC_EQ02_QUEUE="$EQ02_QUEUE_MODE"
[[ "$EQ02_RUST_MODE" == 0 || ( "$EQ02_RUST_MODE" == 1 &&
    "$EQ02_HTTP_MODE" == 0 && "$EQ02_MIXED_MODE" == 0 &&
    "$PF05_WSS_MODE" == 1 && "$PF08_METRIC_MODE" == 1 && "$PF03_ASSET_MODE" == 1 &&
    "$EQ01_ACTIVE_MODE" == 0 && "$EQ01_QUEUE_MODE" == 0 &&
    "${GITHUB_REF:-}" == refs/heads/main && "${GITHUB_EVENT_NAME:-}" == workflow_dispatch &&
    "${GITHUB_ACTIONS:-}" == true && "${RUNNER_ENVIRONMENT:-}" == github-hosted &&
    "${RUNNER_OS:-}" == Linux && "$(id -u)" != 0 ) ]] || {
    echo "FAIL: EQ-02 Rust requires exclusive hosted main Batch A manual mode" >&2
    exit 1
}
[[ "$EQ02_MIXED_MODE" == 0 || ( "$EQ02_MIXED_MODE" == 1 && "$EQ02_HTTP_MODE" == 1 ) ]] || {
    echo "FAIL: EQ-02 mixed requires explicit HTTP mode" >&2
    exit 1
}
[[ "$EQ02_HTTP_MODE" == 0 || ( "$EQ02_HTTP_MODE" == 1 &&
    "$PF05_WSS_MODE" == 1 && "$PF08_METRIC_MODE" == 1 &&
    "$PF03_ASSET_MODE" == 1 && "$EQ01_ACTIVE_MODE" == 0 && "$EQ01_QUEUE_MODE" == 0 &&
    "${GITHUB_REF:-}" == refs/heads/main && "${GITHUB_EVENT_NAME:-}" == workflow_dispatch &&
    "${GITHUB_ACTIONS:-}" == true && "${RUNNER_ENVIRONMENT:-}" == github-hosted &&
    "${RUNNER_OS:-}" == Linux && "$(id -u)" != 0 ) ]] || {
    echo "FAIL: EQ-02 HTTP requires exclusive hosted main Batch A manual mode" >&2
    exit 1
}
# Reuse the one private trust store in the early commit probe and late
# browser acceptance. Do not recreate or accept a preexisting external DB.
prepare_browser_trust() {
    if [[ -n "${BROWSER_HOME:-}" ]]; then
        [[ "$BROWSER_HOME" == "$TMP/chromium-private-home" && -d "$BROWSER_HOME/.pki/nssdb" ]] || exit 1
        return
    fi
    # Chromium must trust this ephemeral Caddy CA through an isolated
    # NSS certificate DB. Never set ignoreHTTPSErrors or -k.
    command -v certutil >/dev/null || {
        echo "FAIL: Chromium NSS certutil prerequisite missing" >&2
        exit 1
    }
    [[ -x "${LANVERIQ_BROWSER_PYTHON:-}" ]] || {
        echo "FAIL: pinned isolated Playwright interpreter missing" >&2
        exit 1
    }
    BROWSER_HOME="$TMP/chromium-private-home"
    mkdir -p "$BROWSER_HOME/.pki/nssdb"
    chmod 700 "$BROWSER_HOME" "$BROWSER_HOME/.pki" "$BROWSER_HOME/.pki/nssdb"
    certutil -d "sql:$BROWSER_HOME/.pki/nssdb" -N --empty-password
    certutil -d "sql:$BROWSER_HOME/.pki/nssdb" -A \
        -n "Lanveriq disposable Caddy root" -t "C,," -i "$ROOT_CA"
}
BROWSER_HOME=""
[[ "${LANVERIQ_SYNTHETIC_OWNER_NATIVE:-0}" == 0 || (
    "${LANVERIQ_SYNTHETIC_OWNER_NATIVE:-0}" == 1 && "$OWNER_WEB_MODE" == 1 &&
    "${GITHUB_ACTIONS:-}" == true && "${RUNNER_OS:-}" == Linux ) ]] || exit 1
[[ "$OWNER_WEB_MODE" == 0 || ( "$OWNER_WEB_MODE" == 1 &&
    "$BRIDGE_MODE" == 1 && "$CONSOLE_MODE" == 1 && "$BROWSER_MODE" == 1 &&
    "$NEXTJS_MODE" == 1 && "$AUTH_UI_MODE" == 0 && "$MULTI_ADMIN_MODE" == 0 &&
    "$CHAIN_READ_MODE" == 0 && "$BUSINESS_MODE" == 0 &&
    "${GITHUB_ACTIONS:-}" == true && "${RUNNER_OS:-}" == Linux ) ]] || {
    echo "Owner Web browser acceptance requires the explicit isolated Linux CI mode" >&2
    exit 1
}
[[ "$MULTI_ADMIN_MODE" == 0 || "$MULTI_ADMIN_MODE" == 1 ]] || {
    echo "Synthetic multi-admin browser mode must be 0 or 1" >&2
    exit 1
}
[[ "$MULTI_ADMIN_MODE" == 0 || ( "$AUTH_UI_MODE" == 1 && "$NEXTJS_MODE" == 1 && "$BROWSER_MODE" == 1 ) ]] || {
    echo "Synthetic multi-admin browser fixture requires all three independent opt-ins" >&2
    exit 1
}
[[ "$AUTH_UI_MODE" == 0 || "$AUTH_UI_MODE" == 1 ]] || {
    echo "Synthetic auth UI mode must be 0 or 1" >&2
    exit 1
}
[[ "$AUTH_UI_MODE" == 0 || "$NEXTJS_MODE" == 1 ]] || {
    echo "Synthetic auth UI requires explicitly opted-in Next.js and browser" >&2
    exit 1
}
[[ "$NEXTJS_MODE" == 0 || "$NEXTJS_MODE" == 1 ]] || {
    echo "Synthetic Next.js mode must be 0 or 1" >&2
    exit 1
}
[[ "$NEXTJS_MODE" == 0 || "$BROWSER_MODE" == 1 ]] || {
    echo "Same-origin Next.js test requires manually opted-in real Chromium" >&2
    exit 1
}
[[ "$BROWSER_MODE" == 0 || "$BROWSER_MODE" == 1 ]] || {
    echo "Synthetic Chromium mode must be 0 or 1" >&2
    exit 1
}
[[ "$BROWSER_MODE" == 0 || "$CONSOLE_MODE" == 1 ]] || {
    echo "Synthetic Chromium mode requires isolated Console session mode" >&2
    exit 1
}
[[ "$CONSOLE_MODE" == 0 || "$CONSOLE_MODE" == 1 ]] || {
    echo "Synthetic console mode must be 0 or 1" >&2
    exit 1
}
[[ "$CONSOLE_MODE" == 0 || "$BRIDGE_MODE" == 1 ]] || {
    echo "Synthetic console mode requires explicitly enabled isolated Caddy bridge" >&2
    exit 1
}
[[ "$BRIDGE_MODE" == 0 || "$BRIDGE_MODE" == 1 ]] || {
    echo "Synthetic bridge mode must be 0 or 1" >&2
    exit 1
}
[[ "$LINUX_CSR_MODE" == 0 || "$LINUX_CSR_MODE" == 1 ]] || {
    echo "Synthetic Linux CSR mode must be 0 or 1" >&2
    exit 1
}
[[ "$LINUX_CSR_MODE" == 0 ||
    ( "$BRIDGE_MODE" == 1 && "${GITHUB_ACTIONS:-}" == true ) ]] || {
    echo "Linux Rust CSR bridge requires disposable GitHub Actions and explicit synthetic Caddy bridge" >&2
    exit 1
}
[[ "$BUSINESS_MODE" == 0 || "$BUSINESS_MODE" == 1 ]] || {
    echo "Synthetic Agent business mode must be 0 or 1" >&2
    exit 1
}
[[ "$CHAIN_READ_MODE" == 0 || "$CHAIN_READ_MODE" == 1 ]] || {
    echo "Synthetic Agent-to-Console mode must be 0 or 1" >&2
    exit 1
}
[[ "$CHAIN_UI_MODE" == 0 || "$CHAIN_UI_MODE" == 1 ]] || {
    echo "Synthetic Rust-to-Next.js mode must be 0 or 1" >&2
    exit 1
}
[[ "$INVENTORY_CHAIN_MODE" == 0 || "$INVENTORY_CHAIN_MODE" == 1 ]] || {
    echo "Synthetic inventory CI gate must be 0 or 1" >&2
    exit 1
}
[[ "$LINUX_SAMPLE_MODE" == 0 || "$LINUX_SAMPLE_MODE" == 1 ]] || {
    echo "Linux sample CI gate must be explicit 0 or 1" >&2
    exit 1
}
[[ "$LINUX_SAMPLE_MODE" == 0 ||
    ( "$INVENTORY_CHAIN_MODE" == 1 &&
      "${GITHUB_ACTIONS:-}" == true && "${RUNNER_OS:-}" == Linux ) ]] || {
    echo "Live read-only host sample restricted to isolated full-chain CI" >&2
    exit 1
}
[[ "$INVENTORY_CHAIN_MODE" == 0 ||
    ( "$CHAIN_UI_MODE" == 1 && "$CHAIN_READ_MODE" == 1 &&
      "$BUSINESS_MODE" == 1 && "$BRIDGE_MODE" == 1 &&
      "${GITHUB_ACTIONS:-}" == true && "${RUNNER_OS:-}" == Linux ) ]] || {
    echo "Inventory network probe requires disposable full-chain Linux CI" >&2
    exit 1
}
[[ "$CHAIN_UI_MODE" == 0 ||
    ( "$CHAIN_READ_MODE" == 1 && "$BROWSER_MODE" == 1 &&
      "$NEXTJS_MODE" == 1 && "${LANVERIQ_BROWSER_PYTHON:-}" != "" ) ]] || {
    echo "Rust-to-Next.js proof requires actual Chromium, Next.js and scoped Rust read" >&2
    exit 1
}
[[ "$CHAIN_READ_MODE" == 0 ||
    ( "$BUSINESS_MODE" == 1 && "$CONSOLE_MODE" == 1 &&
      ( ( "$BROWSER_MODE" == 0 && "$NEXTJS_MODE" == 0 && "$CHAIN_UI_MODE" == 0 )
        || ( "$BROWSER_MODE" == 1 && "$NEXTJS_MODE" == 1 && "$CHAIN_UI_MODE" == 1 ) ) &&
      "$AUTH_UI_MODE" == 0 && "$MULTI_ADMIN_MODE" == 0 &&
      "${GITHUB_ACTIONS:-}" == true && "${RUNNER_OS:-}" == Linux ) ]] || {
    echo "Same-device Console read is restricted to approved disposable Linux CI modes" >&2
    exit 1
}
[[ "$BUSINESS_MODE" == 0 ||
    ( "$BRIDGE_MODE" == 1 && "$LINUX_CSR_MODE" == 1 &&
      ( "$CONSOLE_MODE" == 0 || "$CHAIN_READ_MODE" == 1 ) &&
      "${GITHUB_ACTIONS:-}" == true &&
      "${RUNNER_OS:-}" == Linux ) ]] || {
    echo "Real synthetic Agent POST is restricted to disposable Linux CI only" >&2
    exit 1
}
if [[ "$BUSINESS_MODE" == 1 ]]; then
    for tool in base64 getent; do
        command -v "$tool" >/dev/null || {
            echo "Missing disposable Agent HTTP prerequisite: $tool" >&2
            exit 1
        }
    done
    # Reqwest deliberately has no production DNS override; disposable CI
    # pins the exact canonical Agent hostname to its own loopback only.
    [[ "$(getent ahostsv4 agent.lanveriq.internal | awk 'NR==1 {print $1}')" == 127.0.0.1 ]] || {
        echo "Synthetic Agent DNS is not pinned to CI loopback" >&2
        exit 1
    }
fi
# Spring @ConditionalOnProperty(havingValue="true") requires the canonical
# literal, not the synthetic harness 0/1 switch (which would silently leave
# the opt-in Console/readonly SecurityFilterChains disabled).
CONSOLE_ENABLED=false
if [[ "$CONSOLE_MODE" == 1 ]]; then
    CONSOLE_ENABLED=true
fi
# BEGIN PF01_CLEANUP_CONTRACT
# Only the exact IDs allocated by this hosted session are accepted. A failed
# Docker query is not evidence of absence. Never enumerate and delete by prefix.
pf01_container_absent() {
    local id="$1" rows
    [[ "$id" =~ ^[0-9a-f]{64}$ ]] || return 1
    rows="$(timeout 15 docker container ls --all --no-trunc --filter "id=$id" --format '{{.ID}}')" || return 1
    [[ -z "$rows" ]]
}
pf01_volume_absent() {
    local name="$1" rows
    [[ "$name" =~ ^[0-9a-f]{64}$ ]] || return 1
    rows="$(timeout 15 docker volume ls --filter "name=$name" --format '{{.Name}}')" || return 1
    [[ -z "$rows" ]]
}
pf01_remove_container() {
    local id="$1" rows
    [[ "$id" =~ ^[0-9a-f]{64}$ ]] || return 1
    rows="$(timeout 15 docker container ls --all --no-trunc --filter "id=$id" --format '{{.ID}}')" || return 1
    if [[ -n "$rows" ]]; then
        [[ "$rows" == "$id" ]] || return 1
        timeout 30 docker container rm --force --volumes "$id" >/dev/null 2>&1 || return 1
    fi
    pf01_container_absent "$id"
}
pf01_remove_volume() {
    local name="$1" rows
    [[ "$name" =~ ^[0-9a-f]{64}$ ]] || return 1
    rows="$(timeout 15 docker volume ls --filter "name=$name" --format '{{.Name}}')" || return 1
    if [[ -n "$rows" ]]; then
        [[ "$rows" == "$name" ]] || return 1
        timeout 30 docker volume rm "$name" >/dev/null 2>&1 || return 1
    fi
    pf01_volume_absent "$name"
}
pf01_stop_spring() {
    local pid="$1" i
    [[ "$pid" =~ ^[1-9][0-9]*$ ]] || return 1
    # Signal only the Java child recorded at launch by this shell.
    if kill -0 "$pid" 2>/dev/null; then
        kill "$pid" 2>/dev/null || return 1
        for ((i=0; i<50; i++)); do
            if ! kill -0 "$pid" 2>/dev/null; then break; fi
            sleep 0.1
        done
        if kill -0 "$pid" 2>/dev/null; then
            kill -KILL "$pid" 2>/dev/null || return 1
            for ((i=0; i<50; i++)); do
                if ! kill -0 "$pid" 2>/dev/null; then break; fi
                sleep 0.1
            done
        fi
    fi
    if kill -0 "$pid" 2>/dev/null; then return 1; fi
    wait "$pid" 2>/dev/null || true
    ! kill -0 "$pid" 2>/dev/null
}
pf01_cleanup() {
    local failed=0 volume
    # PF-01 never enters the restore branch. Unexpected restore resources
    # invalidate this cleanup report; do not claim ownership by a prefix.
    if [[ -n "$RESTORE_CID$RESTORE_NET" ]]; then failed=1; fi
    if [[ -n "$CADDY_CID" ]]; then
        pf01_remove_container "$CADDY_CID" || failed=1
    fi
    if [[ -n "$APP_PID" ]]; then
        pf01_stop_spring "$APP_PID" || failed=1
    fi
    if [[ -n "$DB_CID" ]]; then
        pf01_remove_container "$DB_CID" || failed=1
        # Capture the image-created anonymous volume at startup; rm -v must
        # remove it. A missing capture cannot certify database cleanup.
        if [[ -z "$PF01_DB_VOLUME" ]]; then failed=1
        else pf01_volume_absent "$PF01_DB_VOLUME" || failed=1
        fi
    fi
    for volume in "$CADDY_CONFIG_VOLUME" "$CADDY_DATA_VOLUME"; do
        if [[ -n "$volume" ]]; then pf01_remove_volume "$volume" || failed=1; fi
    done
    # TMP is the private mktemp directory allocated by this invocation only.
    if ! timeout 30 rm -rf -- "$TMP" || [[ -e "$TMP" || -L "$TMP" ]]; then failed=1; fi
    if [[ "$failed" != 0 ]]; then
        echo "FAIL: PF-01 owned service cleanup not verified" >&2
        return 1
    fi
    echo "PASS: PF-01 recorded service resources and private workspace absent"
}
# END PF01_CLEANUP_CONTRACT

# BEGIN PF08_BATCH_CLEANUP_CONTRACT
# The full-chain hosted run reuses PF-01's exact recorded-resource helpers,
# but also owns a separate restored database and its private bridge.
pf08_remove_network() {
    local id="$1" rows
    [[ "$id" =~ ^[0-9a-f]{64}$ ]] || return 1
    rows="$(timeout 15 docker network ls --no-trunc --filter "id=$id" --format '{{.ID}}')" || return 1
    if [[ -n "$rows" ]]; then
        [[ "$rows" == "$id" ]] || return 1
        timeout 30 docker network rm "$id" >/dev/null 2>&1 || return 1
    fi
    rows="$(timeout 15 docker network ls --no-trunc --filter "id=$id" --format '{{.ID}}')" || return 1
    [[ -z "$rows" ]]
}
pf08_remove_restore() {
    [[ -n "$RESTORE_CID" && -n "$RESTORE_DB_VOLUME" ]] || return 1
    pf01_remove_container "$RESTORE_CID" || return 1
    pf01_volume_absent "$RESTORE_DB_VOLUME" || return 1
    RESTORE_CID=""
    RESTORE_DB_VOLUME=""
}
pf08_batch_cleanup() {
    local failed=0 volume
    if [[ -n "$CADDY_CID" ]]; then
        pf01_remove_container "$CADDY_CID" || failed=1
    fi
    if [[ -n "$APP_PID" ]]; then
        pf01_stop_spring "$APP_PID" || failed=1
    fi
    if [[ -n "$RESTORE_CID$RESTORE_DB_VOLUME" ]]; then
        pf08_remove_restore || failed=1
    fi
    if [[ -n "$RESTORE_NET" ]]; then
        pf08_remove_network "$RESTORE_NET" || failed=1
    fi
    if [[ -n "$DB_CID" ]]; then
        pf01_remove_container "$DB_CID" || failed=1
        pf01_volume_absent "$PF01_DB_VOLUME" || failed=1
    fi
    for volume in "$CADDY_CONFIG_VOLUME" "$CADDY_DATA_VOLUME"; do
        if [[ -n "$volume" ]]; then pf01_remove_volume "$volume" || failed=1; fi
    done
    if ! timeout 30 rm -rf -- "$TMP" || [[ -e "$TMP" || -L "$TMP" ]]; then failed=1; fi
    if [[ "$failed" != 0 ]]; then
        echo "FAIL: PF-08 recorded Batch A resource cleanup not verified" >&2
        return 1
    fi
    echo "PASS: PF-08 recorded Batch A service resources and private workspace absent"
}
# END PF08_BATCH_CLEANUP_CONTRACT

stop_caddy() {
    if [[ -n "$CADDY_CID" ]]; then
        if [[ "$PAIRING_MODE" == 1 || "$CHAIN_UI_MODE" == 1 ]]; then
            pf01_remove_container "$CADDY_CID" || return 1
        else
            docker rm -f "$CADDY_CID" >/dev/null 2>&1 || true
        fi
        CADDY_CID=""
    fi
}
cleanup() {
    stop_caddy
    if [[ -n "$APP_PID" ]]; then
        kill "$APP_PID" >/dev/null 2>&1 || true
        wait "$APP_PID" >/dev/null 2>&1 || true
    fi
    if [[ -n "$RESTORE_CID" ]]; then
        docker rm -f "$RESTORE_CID" >/dev/null 2>&1 || true
    fi
    if [[ -n "$RESTORE_NET" ]]; then
        docker network rm "$RESTORE_NET" >/dev/null 2>&1 || true
    fi
    if [[ -n "$DB_CID" ]]; then
        docker rm -f "$DB_CID" >/dev/null 2>&1 || true
    fi
    # Do not make the container-owned private Caddy CA world-readable.
    [[ -z "$CADDY_DATA_VOLUME" ]] || docker volume rm "$CADDY_DATA_VOLUME" >/dev/null 2>&1 || true
    [[ -z "$CADDY_CONFIG_VOLUME" ]] || docker volume rm "$CADDY_CONFIG_VOLUME" >/dev/null 2>&1 || true
    rm -rf "$TMP"
}
PF01_DB_VOLUME=""
RESTORE_DB_VOLUME=""
if [[ "$PAIRING_MODE" == 1 ]]; then
    # Preserve the original failure even if teardown succeeds. Cleanup
    # failure also makes an otherwise successful business run fail.
    trap 'rc=$?; trap - EXIT; if ! pf01_cleanup; then exit 1; fi; exit "$rc"' EXIT
elif [[ "$CHAIN_UI_MODE" == 1 ]]; then
    trap 'rc=$?; trap - EXIT; if ! pf08_batch_cleanup; then exit 1; fi; exit "$rc"' EXIT
else
    trap cleanup EXIT
fi
for cmd in java keytool openssl curl docker sha256sum; do
    command -v "$cmd" >/dev/null || {
        echo "Missing required tool: $cmd" >&2
        exit 1
    }
done
docker info >/dev/null
if [[ "$BRIDGE_MODE" == 1 ]]; then
    for tool in jq sed awk grep; do
        command -v "$tool" >/dev/null || {
            echo "Missing synthetic Caddy test tool: $tool" >&2
            exit 1
        }
    done
    [[ "$(curl --version)" == *HTTP2* ]] || {
        echo "HTTP/2 capable curl is required" >&2
        exit 1
    }
    if (echo > /dev/tcp/127.0.0.1/443) >/dev/null 2>&1; then
        echo "Port 443 occupied; refuse unrelated service test" >&2
        exit 1
    fi
fi
[[ "$(java -version 2>&1)" == *'version "25'* ]] || {
    echo "Java 25 is required" >&2
    exit 1
}
if (echo > /dev/tcp/127.0.0.1/8443) >/dev/null 2>&1; then
    echo "Port 8443 is occupied; refuse to probe an unrelated service" >&2
    exit 1
fi
if (echo > /dev/tcp/127.0.0.1/8080) >/dev/null 2>&1; then
    echo "Port 8080 is occupied; cannot prove absence of an alternate listener" >&2
    exit 1
fi
if [[ "$CONSOLE_MODE" == 1 ]]; then
    for tool in script python3 timeout; do
        command -v "$tool" >/dev/null || {
            echo "Missing synthetic browser-auth acceptance tool: $tool" >&2
            exit 1
        }
    done
fi
mkdir -p "$TMP/pki"
make_ca() {
    openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:P-256 \
        -nodes -keyout "$TMP/pki/$1.key" -out "$TMP/pki/$1.crt" \
        -days 2 -sha256 -subj "/CN=$2" \
        -addext "basicConstraints=critical,CA:TRUE" \
        -addext "keyUsage=critical,keyCertSign,cRLSign" >/dev/null 2>&1
}
make_leaf() {
    openssl req -new -newkey ec -pkeyopt ec_paramgen_curve:P-256 \
        -nodes -keyout "$TMP/pki/$1.key" -out "$TMP/pki/$1.csr" \
        -subj "/CN=synthetic-$1" >/dev/null 2>&1
    cat > "$TMP/pki/$1.ext" <<EOF
basicConstraints=critical,CA:FALSE
keyUsage=critical,digitalSignature
extendedKeyUsage=$3
subjectAltName=$4
EOF
    openssl x509 -req -in "$TMP/pki/$1.csr" \
        -CA "$TMP/pki/$2.crt" -CAkey "$TMP/pki/$2.key" \
        -CAcreateserial -out "$TMP/pki/$1.crt" -days 1 -sha256 \
        -extfile "$TMP/pki/$1.ext" >/dev/null 2>&1
}
make_ca backend-ca "Synthetic Spring Backend Server CA"
make_ca proxy-ca "Synthetic Caddy Upstream Client CA"
make_ca untrusted-ca "Synthetic Wrong Client CA"
make_leaf backend backend-ca serverAuth "DNS:spring-backend.lanveriq.internal"
make_leaf proxy proxy-ca clientAuth "DNS:caddy-proxy.lanveriq.internal"
if [[ "$PAIRING_MODE" == 1 ]]; then
    make_leaf enroll-proxy proxy-ca clientAuth "DNS:caddy-enrollment-proxy.lanveriq.internal"
fi
make_leaf untrusted untrusted-ca clientAuth "DNS:wrong-proxy.lanveriq.internal"
if [[ "$BRIDGE_MODE" == 1 ]]; then
    DEVICE_ID="00000000-0000-7000-8000-000000000001"
    make_ca approved-client-ca "Synthetic Agent Client CA"
    make_ca untrusted-agent-ca "Synthetic Wrong Agent Client CA"
    if [[ "$LINUX_CSR_MODE" == 1 ]]; then
        # The compiled, offline-only Rust Agent example is run as the
        # unprivileged GitHub runner. Its PKCS#8 key is confined to TMP.
        # No enrollment API, key upload, real CA, or runtime Agent starts.
        RUST_CSR_EXAMPLE="$ROOT/apps/agent/target/debug/examples/linux_csr_synthetic"
        [[ -x "$RUST_CSR_EXAMPLE" && "$(stat -c %u "$RUST_CSR_EXAMPLE")" == "$(id -u)" ]] || {
            echo "Required native Linux Rust CSR example is missing or untrusted" >&2
            exit 1
        }
        RUST_PARENT="$TMP/lanveriq-linux-csr-ci.bridge"
        install -d -m 0700 "$RUST_PARENT"
        LANVERIQ_SYNTHETIC_CSR_ONLY=yes \
        LANVERIQ_SYNTHETIC_CSR_PARENT="$RUST_PARENT" \
            "$RUST_CSR_EXAMPLE" "$RUST_PARENT/agent"
        RUST_BUNDLE="$RUST_PARENT/agent"
        [[ "$(stat -c %a "$RUST_BUNDLE")" == 700 &&
           "$(stat -c %a "$RUST_BUNDLE/device-p256-private.pem")" == 600 &&
           "$(stat -c %u "$RUST_BUNDLE/device-p256-private.pem")" == "$(id -u)" ]] || {
            echo "Linux offline CSR private key custody is not owner-only" >&2
            exit 1
        }
        # The ONLY duplicate key is a disposable 0600 test credential for
        # curl to authenticate to the local Caddy container. It is never
        # passed to Spring, Java, Docker image layers or GitHub artifacts.
        install -m 0600 "$RUST_BUNDLE/device-p256-private.pem" "$TMP/pki/agent.key"
        install -m 0600 "$RUST_BUNDLE/device-p256-request.pem" "$TMP/pki/agent.csr"
        cat > "$TMP/pki/agent.ext" <<EOF
basicConstraints=critical,CA:FALSE
keyUsage=critical,digitalSignature
extendedKeyUsage=clientAuth
subjectAltName=URI:urn:uuid:$DEVICE_ID
EOF
        openssl x509 -req -in "$TMP/pki/agent.csr" \
            -CA "$TMP/pki/approved-client-ca.crt" -CAkey "$TMP/pki/approved-client-ca.key" \
            -set_serial "0x$(openssl rand -hex 16)" \
            -out "$TMP/pki/agent.crt" -days 1 -sha256 \
            -extfile "$TMP/pki/agent.ext" >/dev/null 2>&1
        openssl req -in "$TMP/pki/agent.csr" -verify -noout >/dev/null 2>&1
        openssl verify -purpose sslclient -CAfile "$TMP/pki/approved-client-ca.crt" \
            "$TMP/pki/agent.crt" >/dev/null 2>&1
        CSR_SPKI="$(openssl req -in "$TMP/pki/agent.csr" -pubkey -noout \
            | openssl pkey -pubin -outform DER 2>/dev/null | sha256sum | cut -d' ' -f1)"
        LEAF_SPKI="$(openssl x509 -in "$TMP/pki/agent.crt" -pubkey -noout \
            | openssl pkey -pubin -outform DER 2>/dev/null | sha256sum | cut -d' ' -f1)"
        [[ "$CSR_SPKI" =~ ^[0-9a-f]{64}$ && "$CSR_SPKI" == "$LEAF_SPKI" ]] || {
            echo "FAIL: issued Agent leaf does not match the real Linux Rust CSR SPKI" >&2
            exit 1
        }
        echo "PASS: real Rust Linux offline CSR/SPKI bound to disposable CA clientAuth-only leaf for live Caddy bridge."
    else
        make_leaf agent approved-client-ca clientAuth "URI:urn:uuid:$DEVICE_ID"
    fi
    make_leaf wrong-agent untrusted-agent-ca clientAuth "URI:urn:uuid:$DEVICE_ID"
    if [[ "$BUSINESS_MODE" == 1 ]]; then
        # Caddy may accept this cert's CA, but PostgreSQL MUST deny it.
        make_leaf other-agent approved-client-ca clientAuth "URI:urn:uuid:$DEVICE_ID"
    fi
    cp "$TMP/pki/approved-client-ca.crt" "$TMP/pki/approved-client-ca.pem"
    cp "$TMP/pki/backend-ca.crt" "$TMP/pki/backend-server-ca.pem"
    cp "$TMP/pki/untrusted-ca.crt" "$TMP/pki/wrong-backend-ca.pem"
    cp "$TMP/pki/proxy.crt" "$TMP/pki/caddy-upstream-client.crt"
    cp "$TMP/pki/proxy.key" "$TMP/pki/caddy-upstream-client.key"
    # Named volumes are allocated only in the opt-in bridge mode.
fi
openssl verify -purpose sslserver -CAfile "$TMP/pki/backend-ca.crt" \
    "$TMP/pki/backend.crt" >/dev/null
openssl verify -purpose sslclient -CAfile "$TMP/pki/proxy-ca.crt" \
    "$TMP/pki/proxy.crt" >/dev/null
TLS_PASS="$(openssl rand -hex 24)"
DB_PASS="$(openssl rand -hex 24)"
export LANVERIQ_CADDY_UPSTREAM_CLIENT_DER_SHA256
LANVERIQ_CADDY_UPSTREAM_CLIENT_DER_SHA256="$(
    openssl x509 -in "$TMP/pki/proxy.crt" -outform DER | sha256sum | cut -d ' ' -f1
)"
openssl pkcs12 -export -inkey "$TMP/pki/backend.key" \
    -in "$TMP/pki/backend.crt" -certfile "$TMP/pki/backend-ca.crt" \
    -name synthetic-backend -out "$TMP/backend.p12" \
    -passout "pass:$TLS_PASS" >/dev/null 2>&1
keytool -importcert -noprompt -alias synthetic-caddy-client-ca \
    -file "$TMP/pki/proxy-ca.crt" -keystore "$TMP/proxy-trust.p12" \
    -storetype PKCS12 -storepass "$TLS_PASS" >/dev/null 2>&1
export LANVERIQ_BACKEND_TLS_KEYSTORE="file:$TMP/backend.p12"
export LANVERIQ_BACKEND_TLS_KEYSTORE_PASSWORD="$TLS_PASS"
export LANVERIQ_BACKEND_TLS_CADDY_CLIENT_TRUSTSTORE="file:$TMP/proxy-trust.p12"
export LANVERIQ_BACKEND_TLS_CADDY_CLIENT_TRUSTSTORE_PASSWORD="$TLS_PASS"
printf '%s' "$DB_PASS" > "$TMP/postgres-password"
chmod 600 "$TMP/postgres-password"

# Ask the kernel for an ephemeral LOOPBACK host port then pin that
# exact number in Docker's publish configuration. An auto-assigned Docker
# mapping is NOT stable across docker start after an unclean stop.
# There is a small bind/release race: Docker fails closed on collision.
PG_PORT="$(python3 - <<'PY'
import socket
with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
    probe.bind(("127.0.0.1", 0))
    print(probe.getsockname()[1])
PY
)"
[[ "$PG_PORT" =~ ^[0-9]+$ && "$PG_PORT" -ge 1024 ]] || {
    echo "Cannot reserve temporary loopback PostgreSQL port" >&2
    exit 1
}
# Preserve the same disposable container for actual SIGKILL/WAL recovery;
# cleanup() always force-removes it. Never expose a non-loopback listener.
DB_CID="$(docker run --detach \
    --publish "127.0.0.1:$PG_PORT:5432" \
    --env POSTGRES_DB=lanveriq \
    --env POSTGRES_USER=lanveriq \
    --env POSTGRES_PASSWORD_FILE=/run/secrets/synthetic-password \
    --volume "$TMP/postgres-password:/run/secrets/synthetic-password:ro" \
    postgres:18.7)"
if [[ "$PAIRING_MODE" == 1 || "$CHAIN_UI_MODE" == 1 ]]; then
    PF01_DB_VOLUME="$(timeout 15 docker inspect --format '{{range .Mounts}}{{if eq .Type "volume"}}{{println .Name}}{{end}}{{end}}' "$DB_CID")"
    [[ "$PF01_DB_VOLUME" =~ ^[0-9a-f]{64}$ ]] || { echo "FAIL: anonymous database volume identity not confirmed" >&2; exit 1; }
fi
[[ "$(docker port "$DB_CID" 5432/tcp | awk -F: 'NR==1 {print $NF}')" == "$PG_PORT" ]] || {
    echo "Isolated Docker PostgreSQL port mapping not pinned" >&2
    exit 1
}
ready=0
for _ in $(seq 1 60); do
    if docker exec "$DB_CID" pg_isready -U lanveriq -d lanveriq >/dev/null 2>&1; then
        ready=1
        break
    fi
    sleep 2
done
[[ "$ready" == 1 ]] || {
    echo "Synthetic PostgreSQL 18 did not start" >&2
    exit 1
}
PG_VERSION="$(docker exec "$DB_CID" psql -U lanveriq -d lanveriq -XAtqc 'SHOW server_version')"
[[ "$PG_VERSION" == 18.7* ]] || {
    echo "Unexpected PostgreSQL version" >&2
    exit 1
}
docker image inspect postgres:18.7 --format \
    'Synthetic PostgreSQL image: {{.Id}}; digests {{json .RepoDigests}}'
(
    cd "$ROOT/apps/server"
    echo '3b8a25775a69158b5ad2b1d17a80a88dc7b40a352a73eb27d06c612a7ce68e98  gradle/wrapper/gradle-wrapper.jar' \
        | sha256sum --check
    ./gradlew bootJar
)
export LANVERIQ_DB_URL="jdbc:postgresql://127.0.0.1:$PG_PORT/lanveriq"
export LANVERIQ_DB_USER="lanveriq"
export LANVERIQ_DB_PASSWORD="$DB_PASS"
# No seeded administrator or stored credential is permitted in the default
# application. Only the disposable manual console acceptance may run the
# REAL local, interactive, one-time bootstrap runner against an empty PG18.
# util-linux 'script' creates the attached PTY required by System.console().
# The generated password travels only via a pipe, never CLI/env/CI logs.
if [[ "$CONSOLE_MODE" == 1 ]]; then
    # First distinguish a non-web Spring/JPA/Flyway context failure from a
    # credential-prompt or first-owner transaction failure. This starts the
    # actual Boot executable with the SAME disposable PG18 and no web
    # listener, but explicitly without any user/password/bootstrap action.
    # The private transcript is never copied to GitHub Actions artifacts.
    if ! timeout --signal=TERM --kill-after=5s 75s \
        java -jar "$ROOT/apps/server/build/libs/lanveriq-server-0.1.0-SNAPSHOT.jar" \
        --spring.profiles.active=default \
        --spring.main.web-application-type=none \
        --lanveriq.bootstrap.enabled=false \
        >"$TMP/console-offline-context.log" 2>&1; then
        echo "FAIL: isolated offline Spring/JPA context preflight failed" >&2
        python3 "$ROOT/apps/server/tools/diagnose-synthetic-bootstrap.py" \
            "$TMP/console-offline-context.log" || true
        exit 1
    fi
    echo "PASS: actual Spring non-web context and isolated PostgreSQL startup."
    SYNTHETIC_LOGIN="synthetic-owner"
    SYNTHETIC_PASSWORD="$(openssl rand -hex 24)"
    # util-linux script defaults to echoing *piped* PTY input before
    # Console.readPassword has disabled echo. Never store the generated
    # password in the private bootstrap transcript either.
    script --help | grep -Fq -- '--echo' || {
        echo "FAIL: util-linux script without private-input echo controls" >&2
        exit 1
    }
    # The child must use the REAL interactive Java Console, with both
    # passwords sent over stdin and neither password in argv/env/CI logs.
    # --echo never ensures PTY input is not reproduced in the captured log.
    if ! (printf '%s\n%s\n' "$SYNTHETIC_PASSWORD" "$SYNTHETIC_PASSWORD" |
        script --quiet --return --echo never --command \
        "java -jar $ROOT/apps/server/build/libs/lanveriq-server-0.1.0-SNAPSHOT.jar --spring.profiles.active=default --spring.main.web-application-type=none --lanveriq.bootstrap.enabled=true --lanveriq.bootstrap.login=$SYNTHETIC_LOGIN --lanveriq.bootstrap.group=SyntheticQA" \
        /dev/null >"$TMP/console-bootstrap.log" 2>&1); then
        echo "FAIL: isolated offline first-admin bootstrap failed" >&2
        # Classify from private runner-only output using a fixed set of
        # public labels; do not print exception text, SQL, logs or secrets.
        python3 "$ROOT/apps/server/tools/diagnose-synthetic-bootstrap.py" \
            "$TMP/console-bootstrap.log" || true
        exit 1
    fi
    # A zero process exit is not enough: verify the real bootstrap runner
    # reached its post-commit success event without exposing the transcript.
    if ! grep -Fq "Initial administrator created." "$TMP/console-bootstrap.log"; then
        echo "FAIL: Java bootstrap exited without its commit confirmation" >&2
        python3 "$ROOT/apps/server/tools/diagnose-synthetic-bootstrap.py" \
            "$TMP/console-bootstrap.log" || true
        exit 1
    fi
    [[ "$(docker exec "$DB_CID" psql -U lanveriq -d lanveriq -XAtqc \
        "SELECT count(*) FROM users WHERE normalized_login = 'synthetic-owner'")" == 1 ]] || {
        echo "FAIL: synthetic bootstrap did not commit exactly one administrator" >&2
        exit 1
    }
fi
# Use the real Tomcat connector. No proxy, fake servlet attributes, HTTP endpoint
# for identity assertions or extra public listener is created.
java -jar "$ROOT/apps/server/build/libs/lanveriq-server-0.1.0-SNAPSHOT.jar" \
    --spring.profiles.active=mtls \
    --lanveriq.console.auth.enabled="$CONSOLE_ENABLED" \
    --lanveriq.console.auth.origin=https://console.lanveriq.internal \
    --lanveriq.device-directory.enabled="$CONSOLE_ENABLED" \
    --lanveriq.device-directory.http-enabled="$CONSOLE_ENABLED" \
    --lanveriq.monitoring.overview-http-enabled="$CONSOLE_ENABLED" \
    --lanveriq.admin-management.http-enabled="$PF06_MANAGEMENT_ENABLED" \
    --lanveriq.admin-management.member-admission-enabled="$EQ04_ADMISSION_ENABLED" \
    --lanveriq.admin-management.member-admission-http-enabled="$EQ04_ADMISSION_ENABLED" \
    --spring.flyway.target="$EQ04_CONSOLE_FLYWAY_TARGET" \
    --lanveriq.device-revocation.enabled="$PF06_MANAGEMENT_ENABLED" \
    --lanveriq.device-revocation.http-enabled="$PF06_MANAGEMENT_ENABLED" \
    --logging.level.com.lanveriq.server.security.ConsoleRequestGuardFilter=DEBUG \
    --logging.level.org.springframework.security.web.DefaultSecurityFilterChain=DEBUG \
    >"$TMP/spring.log" 2>&1 &
APP_PID=$!

URL="https://spring-backend.lanveriq.internal:8443"
HOST_RESOLVE="spring-backend.lanveriq.internal:8443:127.0.0.1"
HEALTH_READY=0
for _ in $(seq 1 90); do
    if curl --silent --fail --noproxy '*' --max-time 3 \
        --cacert "$TMP/pki/backend-ca.crt" --resolve "$HOST_RESOLVE" \
        --cert "$TMP/pki/proxy.crt" --key "$TMP/pki/proxy.key" \
        "$URL/actuator/health" | grep -q '"status":"UP"'; then
        HEALTH_READY=1
        break
    fi
    if ! kill -0 "$APP_PID" >/dev/null 2>&1; then
        break
    fi
    sleep 2
done
if [[ "$HEALTH_READY" != 1 ]]; then
    echo "Actual Spring/Tomcat mTLS health check failed" >&2
    tail -n 80 "$TMP/spring.log" >&2
    exit 1
fi
echo "PASS: actual Spring/Tomcat TLSv1.3 accepts dedicated synthetic proxy leaf."

# A TLS failure is meaningful only if the SAME real Tomcat listener still
# accepts the trusted proxy leaf immediately afterwards. Otherwise a crash,
# unreachable service or unrelated local listener could falsely pass a
# negative-certificate test. Do not use --insecure or synthetic HTTP stubs.
assert_trusted_upstream_healthy() {
    if ! kill -0 "$APP_PID" >/dev/null 2>&1; then
        echo "FAIL: real Spring/Tomcat process stopped during TLS tests" >&2
        exit 1
    fi
    local body
    body="$(curl --silent --fail --noproxy '*' --max-time 8 \
        --tlsv1.3 --tls-max 1.3 \
        --cacert "$TMP/pki/backend-ca.crt" --resolve "$HOST_RESOLVE" \
        --cert "$TMP/pki/proxy.crt" --key "$TMP/pki/proxy.key" \
        "$URL/actuator/health")" || {
        echo "FAIL: trusted mTLS health probe failed after negative check" >&2
        exit 1
    }
    if [[ "$body" != *'"status":"UP"'* ]]; then
        echo "FAIL: trusted mTLS health probe did not return UP" >&2
        exit 1
    fi
}

# A correct response requires the real client cert; never use --insecure.
tls_denied() {
    local label="$1"
    shift
    local code="none"
    local exit_code=0
    code="$(curl --silent --show-error --noproxy '*' --max-time 8 \
        --cacert "$TMP/pki/backend-ca.crt" --resolve "$HOST_RESOLVE" \
        "$@" -o "$TMP/denied-body" -w '%{http_code}' \
        "$URL/actuator/health" 2>"$TMP/denied-stderr")" || exit_code=$?
    if [[ "$exit_code" == 0 || "$code" != 000 ]]; then
        echo "FAIL: $label was not rejected during TLS handshake (HTTP $code)" >&2
        exit 1
    fi
    assert_trusted_upstream_healthy
    echo "PASS: $label failed TLS handshake; valid TLSv1.3 peer still healthy."
}
tls_denied "missing upstream client certificate"
tls_denied "untrusted upstream client certificate" \
    --cert "$TMP/pki/untrusted.crt" --key "$TMP/pki/untrusted.key"
tls_denied "forged identity header without upstream certificate" \
    -H "X-Lanveriq-Verified-Client-Fingerprint: $LANVERIQ_CADDY_UPSTREAM_CLIENT_DER_SHA256"
# Even with an otherwise trusted client certificate, TLSv1.2 must be
# negotiated at neither the connector nor a second fallback listener.
tls_denied "forced TLSv1.2 despite valid proxy certificate" \
    --tlsv1.2 --tls-max 1.2 \
    --cert "$TMP/pki/proxy.crt" --key "$TMP/pki/proxy.key"

# Wrong server DNS must fail verification even with a valid client credential.
wrong_code=0
curl --silent --show-error --noproxy '*' --max-time 8 \
    --cacert "$TMP/pki/backend-ca.crt" \
    --resolve "wrong-backend.lanveriq.internal:8443:127.0.0.1" \
    --cert "$TMP/pki/proxy.crt" --key "$TMP/pki/proxy.key" \
    "https://wrong-backend.lanveriq.internal:8443/actuator/health" \
    -o "$TMP/wrong-host" 2>"$TMP/wrong-host-error" || wrong_code=$?
[[ "$wrong_code" == 60 ]] || {
    echo "FAIL: wrong backend DNS name did not fail peer verification (curl $wrong_code)" >&2
    exit 1
}
assert_trusted_upstream_healthy
echo "PASS: backend certificate DNS/SNI verification rejects wrong hostname."

# A fully trusted upstream connection must still deny *all* Agent business
# routes. The policy parser is internal and never an HTTP authorization bypass.
status="$(curl --silent --noproxy '*' --max-time 8 \
    --cacert "$TMP/pki/backend-ca.crt" --resolve "$HOST_RESOLVE" \
    --cert "$TMP/pki/proxy.crt" --key "$TMP/pki/proxy.key" \
    -H "Host: agent.lanveriq.internal" \
    -H "X-Lanveriq-Verified-Client-Fingerprint: $LANVERIQ_CADDY_UPSTREAM_CLIENT_DER_SHA256" \
    -X POST -o "$TMP/denied-route" -w '%{http_code}' \
    "$URL/api/v1/devices/00000000-0000-7000-8000-000000000001/activate")"
[[ "$status" == 403 ]] || {
    echo "FAIL: Agent business route with trusted upstream returned $status, not 403" >&2
    exit 1
}
echo "PASS: even the authentic proxy TLS peer cannot open disabled Agent APIs."
plaintext_code="$(curl --silent --noproxy '*' --max-time 4 \
    -o "$TMP/plaintext" -w '%{http_code}' \
    "http://127.0.0.1:8443/actuator/health" 2>/dev/null || true)"
[[ "$plaintext_code" != 200 ]] || {
    echo "FAIL: plaintext HTTP health was exposed on 8443" >&2
    exit 1
}
if (echo > /dev/tcp/127.0.0.1/8080) >/dev/null 2>&1; then
    echo "FAIL: default plaintext 8080 listener is available" >&2
    exit 1
fi
echo "PASS: no plaintext service is available on the tested connector/port 8080."

if [[ "$BRIDGE_MODE" == 1 ]]; then
    IMAGE="caddy:2.11.7"
    docker pull "$IMAGE" >/dev/null
    docker image inspect "$IMAGE" --format \
        'Synthetic Caddy image ID {{.Id}}; digests {{json .RepoDigests}}'
    CADDY_DATA_VOLUME="$(docker volume create)"
    CADDY_CONFIG_VOLUME="$(docker volume create)"
    [[ -n "$CADDY_DATA_VOLUME" && -n "$CADDY_CONFIG_VOLUME" ]] || {
        echo "Could not allocate isolated Caddy bridge volumes" >&2
        exit 1
    }
    # Make the Caddy reference loopback-only during this synthetic test.
    # Extend ONLY this throwaway Caddyfile with a read-only Tomcat health
    # path routed through the exact same double-mTLS reverse_proxy block.
    # No Agent business API or real reference config is changed. A 200/UP
    # response now positively proves a request traversed Caddy->Tomcat,
    # whereas a 403 business denial on its own could not prove transit.
    sed -e 's/servers :443 {/servers 127.0.0.1:443 {/' \
        -e '/^console\.lanveriq\.internal {/a\    bind 127.0.0.1' \
        -e '/^enroll\.lanveriq\.internal {/a\    bind 127.0.0.1' \
        -e '/^agent\.lanveriq\.internal {/a\    bind 127.0.0.1' \
        -e 's|@agentRoutes path |@agentRoutes path /actuator/health |' \
        "$ROOT/deploy/caddy/Caddyfile.reference" > "$TMP/Caddyfile.synthetic"
    CADDY_REFERENCE="$TMP/Caddyfile.synthetic"
    if [[ "$NEXTJS_MODE" == 1 ]]; then
        # NXT-10: a disposable 256-bit internal edge proof must be shared
        # only between this synthetic Caddy process and the isolated Next
        # server. Never print it, hardcode it, or copy into the browser.
        [[ "${LANVERIQ_SYNTHETIC_EDGE_SECRET:-}" =~ ^[a-f0-9]{64}$ ]] || {
            echo "FAIL: synthetic Next.js edge proof is absent or malformed" >&2
            exit 1
        }
    fi
    if [[ "$CONSOLE_MODE" == 1 ]]; then
        # Replace exactly one 503 response in the disposable config.
        # Caddy's checked-in deploy reference is NEVER touched; enrollment
        # and unknown Agent endpoints remain denied.
        python3 - "$CADDY_REFERENCE" "$BROWSER_MODE" "$NEXTJS_MODE" "$OWNER_WEB_MODE" "$PF05_WSS_MODE" <<'PY'
from pathlib import Path
import sys
path = Path(sys.argv[1])
text = path.read_text(encoding="utf-8")
marker = '    respond "Console not enabled in this reference configuration" 503'
proxy = """    # TEST-ONLY canonical console host; never copy to deployed Caddyfile.
    reverse_proxy https://127.0.0.1:8443 {
        transport http {
            tls
            tls_client_auth /etc/lanveriq/pki/caddy-upstream-client.crt /etc/lanveriq/pki/caddy-upstream-client.key
            tls_trust_pool file /etc/lanveriq/pki/backend-server-ca.pem
            tls_server_name spring-backend.lanveriq.internal
            versions 1.1 2
        }
        header_up -X-Forwarded-Client-Cert
        header_up -SSL-Client-Cert
        header_up -X-Lanveriq-Verified-Client-*
        # Preserve the exact browser Console :authority over upstream H2;
        # the public HTTPS origin is port 443 even though Tomcat binds 8443.
        header_up Host console.lanveriq.internal:443
    }"""
ws_proxy = ""
if sys.argv[5] == "1":
    # Exact isolated /ws route; native upgrade over pinned upstream TLS.
    ws_proxy = ("    handle /ws {\n" + proxy.replace("versions 1.1 2", "versions 1.1")
                + "\n    }\n")
if sys.argv[2] == "1":
    # Browser-only disposable same-origin HTML. No backend proxy, credentials,
    # login JS, Next.js activation, or persistent Caddyfile change.
    probe = """    handle /__synthetic_browser_probe {
        header Cache-Control "no-store"
        header Content-Type "text/html; charset=utf-8"
        respond "<!doctype html><html><head><title>Lanveriq synthetic browser gate</title></head><body>Isolated browser acceptance only</body></html>" 200
    }
"""
    if sys.argv[3] == "1":
        # Test-only same-origin boundary: keep /api/v1/* on the real Spring
        # mTLS backend and send all other Console pages to loopback Next.js.
        # Never add this routing to deploy/caddy/Caddyfile.reference.
        # NXT-09: HTML route is protected AT THE EDGE before Next.js.
        # This uses Caddy's native forward_auth over the very same trusted
        # TLS/mTLS hop and Spring Security /auth/session endpoint. An anonymous
        # request gets Spring's direct 401; no HTML/SSR/React route is served.
        # The isolated synthetic login candidate remains accessible so tests
        # can establish a valid one-time session via Spring CSRF/login.
        protected_pages = """    handle /synthetic-console-route/* {
        header Cache-Control "no-store"
        route {
            # Drop any caller-supplied attestation before Spring verification.
            request_header -X-Lanveriq-Synthetic-Edge-*
            forward_auth https://127.0.0.1:8443 {
                uri /api/v1/auth/session
                transport http {
                    tls
                    tls_client_auth /etc/lanveriq/pki/caddy-upstream-client.crt /etc/lanveriq/pki/caddy-upstream-client.key
                    tls_trust_pool file /etc/lanveriq/pki/backend-server-ca.pem
                    tls_server_name spring-backend.lanveriq.internal
                    versions 1.1 2
                }
                header_up -X-Forwarded-Client-Cert
                header_up -SSL-Client-Cert
                header_up -X-Lanveriq-Verified-Client-*
                header_up -X-Lanveriq-Synthetic-Edge-*
                header_up Host console.lanveriq.internal:443
            }
            reverse_proxy http://127.0.0.1:3100 {
                header_up Host 127.0.0.1:3100
                # This per-run proof is attached only AFTER the Spring
                # forward_auth allows the request. Direct Next access cannot
                # forge it merely by reusing a valid browser session cookie.
                header_up X-Lanveriq-Synthetic-Edge-Token {$LANVERIQ_SYNTHETIC_EDGE_SECRET}
            }
        }
    }
"""
        if sys.argv[4] == "1":
            # Exact owner product paths: generated archive, native edge auth.
            protected_pages = protected_pages.replace(
                "/synthetic-console-route/*", "/devices").replace(
                "X-Lanveriq-Synthetic-Edge-*", "X-Lanveriq-Local-Probe-Edge").replace(
                "X-Lanveriq-Synthetic-Edge-Token", "X-Lanveriq-Local-Probe-Edge")
            protected_pages = protected_pages.replace(
                "uri /api/v1/auth/session", """uri /api/v1/auth/session
                @ownerSignedOut status 401
                handle_response @ownerSignedOut {
                    @ownerDocument {
                        method GET
                        header Sec-Fetch-Mode navigate
                        header Sec-Fetch-Dest document
                        not header RSC *
                    }
                    redir @ownerDocument /login 303
                    copy_response
                }""", 1)
            login_page = """    handle /login {
        header Cache-Control "no-store"
        route {
            request_header -X-Lanveriq-Local-Probe-Edge
            reverse_proxy http://127.0.0.1:3100 {
                header_up Host 127.0.0.1:3100
                header_up X-Lanveriq-Local-Probe-Edge {$LANVERIQ_SYNTHETIC_EDGE_SECRET}
            }
        }
    }
"""
            proxy = (probe + "    handle /api/v1/* {\n" + proxy
                     + "\n    }\n" + login_page + protected_pages
                     + """    handle /_next/static/* {
        reverse_proxy http://127.0.0.1:3100 {
            header_up Host 127.0.0.1:3100
            header_up -X-Lanveriq-Local-Probe-Edge
        }
    }
    handle {
        respond "Not found" 404
    }
""")
            # Reuse the actual daily renderer's exact HMR matcher in native CI.
            import os
            if os.environ.get("LANVERIQ_SYNTHETIC_OWNER_NATIVE") == "1":
                import runpy
                daily = runpy.run_path(str(Path(os.environ["GITHUB_WORKSPACE"]) /
                                           "apps/web/tools/local-owner-web.py"))["DAILY_HMR"]
                proxy = proxy.replace("    handle /_next/static/* {",
                                      daily + "    handle /_next/static/* {", 1)
        else:
            proxy = (probe + ws_proxy + "    handle /api/v1/* {\n" + proxy
                     + "\n    }\n" + protected_pages
                     + """    handle {
        reverse_proxy http://127.0.0.1:3100 {
            header_up Host 127.0.0.1:3100
        }
    }
""")
    else:
        proxy = probe + proxy
if text.count(marker) != 1 or "TEST-ONLY canonical console host" in text:
    raise SystemExit("Refusing unexpected console Caddyfile template")
path.write_text(text.replace(marker, proxy), encoding="utf-8")
PY
    fi
    grep -Fq '@agentRoutes path /actuator/health ' "$CADDY_REFERENCE" || {
        echo "Synthetic bridge health route was not inserted; abort before Caddy" >&2
        exit 1
    }
    run_caddy_command() {
        local config="$1"
        shift
        docker run --rm \
            -e LANVERIQ_SYNTHETIC_EDGE_SECRET \
            -v "$config:/etc/caddy/Caddyfile:ro" \
            -v "$TMP/pki:/etc/lanveriq/pki:ro" \
            -v "$CADDY_DATA_VOLUME:/data" \
            -v "$CADDY_CONFIG_VOLUME:/config" \
            "$IMAGE" caddy "$@"
    }
    run_caddy_command "$CADDY_REFERENCE" adapt \
        --config /etc/caddy/Caddyfile --pretty > "$TMP/caddy-adapted.json"
    # Fail before Docker can bind a public interface if Caddy adaptation
    # unexpectedly introduces any listener other than loopback TCP 443.
    jq -e '[.apps.http.servers[] | .listen[]] |
        (length > 0) and (all(.[]; . == "127.0.0.1:443"))' \
        "$TMP/caddy-adapted.json" >/dev/null
    jq -e '[.apps.http.servers[] | select(.strict_sni_host == true and
        ((.protocols // []) | index("h1") != null) and
        ((.protocols // []) | index("h2") != null) and
        ((.protocols // []) | index("h3") == null))] | length > 0' \
        "$TMP/caddy-adapted.json" >/dev/null
    jq -e '[.. | objects | select(.client_authentication?.mode? == "require_and_verify")]
        | length > 0' "$TMP/caddy-adapted.json" >/dev/null
    run_caddy_command "$CADDY_REFERENCE" validate \
        --config /etc/caddy/Caddyfile >/dev/null
    start_caddy() {
        local config="$1"
        stop_caddy
        local port_released=0
        for _ in $(seq 1 20); do
            if ! (echo > /dev/tcp/127.0.0.1/443) >/dev/null 2>&1; then
                port_released=1
                break
            fi
            sleep 1
        done
        [[ "$port_released" == 1 ]] || {
            echo "Prior synthetic Caddy still occupies TCP 443" >&2
            exit 1
        }
        CADDY_CID="$(docker run --detach --rm --network host \
            -e LANVERIQ_SYNTHETIC_EDGE_SECRET \
            -v "$config:/etc/caddy/Caddyfile:ro" \
            -v "$TMP/pki:/etc/lanveriq/pki:ro" \
            -v "$CADDY_DATA_VOLUME:/data" \
            -v "$CADDY_CONFIG_VOLUME:/config" \
            "$IMAGE" caddy run --config /etc/caddy/Caddyfile)"
        local ready=0
        for _ in $(seq 1 30); do
            if (echo > /dev/tcp/127.0.0.1/443) >/dev/null 2>&1; then
                ready=1
                break
            fi
            docker inspect --format '{{.State.Running}}' "$CADDY_CID" | grep -qx true || {
                echo "Synthetic Caddy startup failed" >&2
                exit 1
            }
            sleep 1
        done
        [[ "$ready" == 1 ]] || {
            echo "Synthetic Caddy failed to listen on loopback TCP 443" >&2
            exit 1
        }
    }
    start_caddy "$CADDY_REFERENCE"
    ROOT_CA="$TMP/public-caddy-root.crt"
    for _ in $(seq 1 30); do
        docker inspect -f '{{.State.Running}}' "$CADDY_CID" | grep -qx true || {
            echo "Synthetic Caddy bridge stopped before CA readiness" >&2
            docker logs "$CADDY_CID" >&2 || true
            exit 1
        }
        if docker cp "$CADDY_CID:/data/caddy/pki/authorities/local/root.crt" \
            "$ROOT_CA" >/dev/null 2>"$TMP/ca-copy-error" && [[ -s "$ROOT_CA" ]]; then
            break
        fi
        # Bootstrap ONLY: the next real curl requests verify this public root.
        openssl s_client -connect 127.0.0.1:443 \
            -servername console.lanveriq.internal </dev/null \
            >"$TMP/ca-bootstrap" 2>&1 || true
        sleep 1
    done
    [[ -s "$ROOT_CA" ]] || {
        echo "Caddy bridge public CA missing; cannot verify HTTPS" >&2
        docker logs "$CADDY_CID" >&2 || true
        exit 1
    }
    openssl x509 -in "$ROOT_CA" -noout >/dev/null || {
        echo "Bridge root is not an X.509 certificate" >&2
        exit 1
    }
    EDGE_URL="https://agent.lanveriq.internal/api/v1/devices/$DEVICE_ID/activate"
    # Test-only: this GET path is appended to @agentRoutes exclusively in
    # $TMP/Caddyfile.synthetic. A CA-verified UP is mandatory independent
    # proof of successful two-way TLS on BOTH proxy and real Tomcat.
    bridge_health_request() {
        curl --silent --show-error --noproxy '*' --http2 --max-time 12 \
            --cacert "$ROOT_CA" \
            --resolve agent.lanveriq.internal:443:127.0.0.1 \
            --cert "$TMP/pki/agent.crt" --key "$TMP/pki/agent.key" \
            -o "$TMP/bridge-health-response" -w '%{http_code}' \
            "https://agent.lanveriq.internal/actuator/health"
    }
    assert_bridge_up() {
        local code
        code="$(bridge_health_request)" || {
            echo "FAIL: double-mTLS bridge health TLS request failed" >&2
            exit 1
        }
        [[ "$code" == 200 ]] && grep -Fq '"status":"UP"' "$TMP/bridge-health-response" || {
            echo "FAIL: Caddy->real Spring/Tomcat did not return strict 200/UP (HTTP $code)" >&2
            exit 1
        }
        assert_trusted_upstream_healthy
    }
    assert_bridge_up
    echo "PASS: Agent mTLS -> Caddy -> real Spring/Tomcat mTLS -> PG18 health 200/UP."
    edge_request() {
        curl --silent --show-error --noproxy '*' --http2 --max-time 12 \
            --cacert "$ROOT_CA" \
            --resolve agent.lanveriq.internal:443:127.0.0.1 \
            --cert "$TMP/pki/agent.crt" --key "$TMP/pki/agent.key" \
            -X POST -o "$TMP/edge-response" -w '%{http_code}' "$EDGE_URL"
    }
    status="$(edge_request)"
    [[ "$status" == 403 ]] || {
        echo "FAIL: legitimate Agent and proxy chain must reach default-deny Tomcat (got $status)" >&2
        exit 1
    }
    echo "PASS: Agent->Caddy mTLS and Caddy->real Spring/Tomcat mTLS, HTTP business deny 403."
    EPOCH_URL="https://agent.lanveriq.internal/api/v1/devices/$DEVICE_ID/heartbeats/credential-epoch"
    EVENT_URL="https://agent.lanveriq.internal/api/v1/devices/$DEVICE_ID/event-batches"
    if [[ "$PF08_EVENT_MODE" == 1 ]]; then
        event_off="$(curl --silent --show-error --noproxy '*' --http2 --max-time 12 \
            --cacert "$ROOT_CA" --resolve agent.lanveriq.internal:443:127.0.0.1 \
            --cert "$TMP/pki/agent.crt" --key "$TMP/pki/agent.key" \
            -H 'Content-Type: application/json' --data-binary '{}' \
            -o "$TMP/pf08-event-off" -w '%{http_code}' "$EVENT_URL")"
        [[ "$event_off" == 403 ]] || {
            echo "FAIL: event batch is not default denied" >&2
            exit 1
        }
    fi
    epoch_off="$(curl --silent --show-error --noproxy '*' --http2 --max-time 12 \
        --cacert "$ROOT_CA" --resolve agent.lanveriq.internal:443:127.0.0.1 \
        --cert "$TMP/pki/agent.crt" --key "$TMP/pki/agent.key" \
        -o "$TMP/epoch-off-body" -w '%{http_code}' "$EPOCH_URL")"
    [[ "$epoch_off" == 403 ]] || {
        echo "FAIL: canonical credential epoch is not default denied" >&2
        exit 1
    }

    deny_agent_handshake() {
        local label="$1"
        shift
        local code=000
        local rc=0
        code="$(curl --silent --noproxy '*' --http2 --max-time 10 \
            --cacert "$ROOT_CA" \
            --resolve agent.lanveriq.internal:443:127.0.0.1 \
            "$@" -X POST -o "$TMP/agent-denied" -w '%{http_code}' \
            "$EDGE_URL" 2>"$TMP/agent-error")" || rc=$?
        if [[ "$rc" == 0 || "$code" != 000 ]]; then
            echo "FAIL: $label was not denied at TLS boundary (HTTP $code)" >&2
            exit 1
        fi
        assert_bridge_up
        echo "PASS: $label denied at Caddy TLS boundary; trusted double-mTLS still UP."
    }
    # TLS 1.2 must fail at the public Agent ingress, even with a valid
    # Rust-origin client key and approved client certificate. A negotiated
    # HTTP error (403/404/421/502) is NOT an acceptable TLS-version denial.
    tls12_code=000
    tls12_rc=0
    tls12_code="$(curl --silent --noproxy '*' --http2 --max-time 10 \
        --tlsv1.2 --tls-max 1.2 --cacert "$ROOT_CA" \
        --resolve agent.lanveriq.internal:443:127.0.0.1 \
        --cert "$TMP/pki/agent.crt" --key "$TMP/pki/agent.key" \
        -o "$TMP/tls12-response" -w '%{http_code}' \
        "$EDGE_URL" 2>"$TMP/tls12-error")" || tls12_rc=$?
    [[ "$tls12_rc" != 0 && "$tls12_code" == 000 ]] || {
        echo "FAIL: TLS 1.2 reached Agent HTTP boundary (status $tls12_code)" >&2
        exit 1
    }
    assert_bridge_up
    echo "PASS: TLS 1.2-only Agent rejected before HTTP; TLS 1.3 double-mTLS health remains UP."
    deny_agent_handshake "no Agent client certificate"
    deny_agent_handshake "Agent client signed by untrusted CA" \
        --cert "$TMP/pki/wrong-agent.crt" --key "$TMP/pki/wrong-agent.key"
    host_mismatch="$(curl --silent --show-error --noproxy '*' --http2 --max-time 10 \
        --cacert "$ROOT_CA" \
        --resolve agent.lanveriq.internal:443:127.0.0.1 \
        --cert "$TMP/pki/agent.crt" --key "$TMP/pki/agent.key" \
        -H 'Host: console.lanveriq.internal' -X POST \
        -o "$TMP/mismatch" -w '%{http_code}' "$EDGE_URL")"
    [[ "$host_mismatch" == 421 ]] || {
        echo "FAIL: cross-SNI HTTP/2 Host request not rejected (HTTP $host_mismatch)" >&2
        exit 1
    }
    assert_bridge_up
    echo "PASS: cross-host HTTP/2 coalescing rejected with 421."

    cp "$CADDY_REFERENCE" "$TMP/Caddyfile.wrong-proxy"
    sed -i \
        -e 's@caddy-upstream-client.crt@untrusted.crt@g' \
        -e 's@caddy-upstream-client.key@untrusted.key@g' \
        "$TMP/Caddyfile.wrong-proxy"
    start_caddy "$TMP/Caddyfile.wrong-proxy"
    status="$(edge_request)"
    [[ "$status" == 502 ]] || {
        echo "FAIL: wrong Caddy upstream client certificate did not fail closed (HTTP $status)" >&2
        exit 1
    }
    status="$(bridge_health_request)"
    [[ "$status" == 502 ]] || {
        echo "FAIL: wrong proxy certificate unexpectedly reached real Tomcat health (HTTP $status)" >&2
        exit 1
    }
    assert_trusted_upstream_healthy
    echo "PASS: real Tomcat rejects wrong-CA Caddy upstream leaf (edge 502), healthy Tomcat remains UP."

    cp "$CADDY_REFERENCE" "$TMP/Caddyfile.wrong-backend-ca"
    sed -i 's@backend-server-ca.pem@wrong-backend-ca.pem@g' \
        "$TMP/Caddyfile.wrong-backend-ca"
    start_caddy "$TMP/Caddyfile.wrong-backend-ca"
    status="$(edge_request)"
    [[ "$status" == 502 ]] || {
        echo "FAIL: Caddy accepted wrong Spring backend CA (HTTP $status)" >&2
        exit 1
    }
    status="$(bridge_health_request)"
    [[ "$status" == 502 ]] || {
        echo "FAIL: wrong Spring CA unexpectedly returned health through Caddy (HTTP $status)" >&2
        exit 1
    }
    assert_trusted_upstream_healthy
    echo "PASS: Caddy rejects wrong Spring backend CA (edge 502), healthy Tomcat remains UP."

    start_caddy "$CADDY_REFERENCE"
    assert_bridge_up
    status="$(edge_request)"
    [[ "$status" == 403 ]] || {
        echo "FAIL: restoring authentic upstream chain did not restore default-deny (HTTP $status)" >&2
        exit 1
    }
    echo "MANUAL SYNTHETIC BRIDGE PASS: Caddy->real Tomcat health 200/UP, business default-deny 403, PostgreSQL 18.7 Flyway."
    if [[ "$PAIRING_MODE" == 1 ]]; then
        # A separate opt-in run, after the original default-deny/TLS negatives.
        # Only the temporary Caddyfile is edited; the deployed reference remains inert.
        python3 - "$CADDY_REFERENCE" <<'PY'
from pathlib import Path
import sys
path = Path(sys.argv[1])
text = path.read_text()
old = '''enroll.lanveriq.internal {
    bind 127.0.0.1
    tls internal
    respond "Pairing not enabled in this reference configuration" 503
}'''
new = '''enroll.lanveriq.internal {
    bind 127.0.0.1
    tls internal {
        protocols tls1.3
    }
    @pair {
        method POST
        path /api/v1/devices/enroll
    }
    handle @pair {
        reverse_proxy https://127.0.0.1:8443 {
            transport http {
                tls
                tls_client_auth /etc/lanveriq/pki/enroll-proxy.crt /etc/lanveriq/pki/enroll-proxy.key
                tls_trust_pool file /etc/lanveriq/pki/backend-server-ca.pem
                tls_server_name spring-backend.lanveriq.internal
                versions 1.1
            }
            header_up Host enroll.lanveriq.internal
            header_up -X-Forwarded-*
            header_up -Forwarded
        }
    }
    handle {
        respond "Unavailable" 404
    }
}'''
if text.count(old) != 1:
    raise SystemExit("FAIL: unexpected disabled enrollment host template")
path.write_text(text.replace(old, new))
PY
        run_caddy_command "$CADDY_REFERENCE" adapt --config /etc/caddy/Caddyfile --pretty > "$TMP/pairing-adapted.json"
        jq -e '[.apps.http.servers[] | .listen[]] |
            (length > 0) and (all(.[]; . == "127.0.0.1:443"))' "$TMP/pairing-adapted.json" >/dev/null
        run_caddy_command "$CADDY_REFERENCE" validate --config /etc/caddy/Caddyfile >/dev/null
        pf01_stop_spring "$APP_PID"
        APP_PID=""
        ENROLL_PROXY_PIN="$(openssl x509 -in "$TMP/pki/enroll-proxy.crt" -outform DER | sha256sum | cut -d ' ' -f1)"
        [[ "$ENROLL_PROXY_PIN" != "$LANVERIQ_CADDY_UPSTREAM_CLIENT_DER_SHA256" ]] || exit 1
        SINGLE_OWNER_ID="$(docker exec "$DB_CID" psql -U lanveriq -d lanveriq -XAtqc \
            "SELECT id FROM users WHERE normalized_login='synthetic-owner'")"
        [[ "$SINGLE_OWNER_ID" =~ ^[0-9a-f-]{36}$ ]] || exit 1
        java -jar "$ROOT/apps/server/build/libs/lanveriq-server-0.1.0-SNAPSHOT.jar" \
            --spring.profiles.active=singleowner,mtls \
            --lanveriq.console.auth.enabled="$CONSOLE_ENABLED" \
            --lanveriq.console.auth.origin=https://console.lanveriq.internal \
            --lanveriq.device-directory.enabled="$PAIRING_READ_ENABLED" \
            --lanveriq.device-directory.http-enabled="$PAIRING_READ_ENABLED" \
            --lanveriq.monitoring.overview-http-enabled="$PAIRING_READ_ENABLED" \
            --lanveriq.enrollment.console-http-enabled=true \
            --lanveriq.enrollment.registration-http-enabled=true \
            --lanveriq.enrollment.single-owner-id="$SINGLE_OWNER_ID" \
            --lanveriq.enrollment.single-owner-console-peer-sha256="$LANVERIQ_CADDY_UPSTREAM_CLIENT_DER_SHA256" \
            --lanveriq.enrollment.pairing-http-enabled=true \
            --lanveriq.enrollment.notice-version=1 \
            --lanveriq.enrollment.expected-host=enroll.lanveriq.internal \
            --lanveriq.enrollment.trusted-proxy-cert-sha256="$ENROLL_PROXY_PIN" \
            --lanveriq.client-cert-registration.enabled=true \
            --lanveriq.client-cert-registration.trusted-ca-file="$TMP/pki/approved-client-ca.crt" \
            --lanveriq.agent.heartbeat.http-enabled=true \
            --lanveriq.agent.credential-epoch.http-enabled=true \
            --lanveriq.agent.activation.http-enabled=true \
            >"$TMP/spring-pairing.log" 2>&1 &
        APP_PID=$!
        PAIRING_READY=0
        for _ in $(seq 1 90); do
            if curl --silent --fail --noproxy '*' --max-time 3 \
                --cacert "$TMP/pki/backend-ca.crt" --resolve "$HOST_RESOLVE" \
                --cert "$TMP/pki/proxy.crt" --key "$TMP/pki/proxy.key" \
                "$URL/actuator/health" | grep -q '"status":"UP"'; then
                PAIRING_READY=1
                break
            fi
            kill -0 "$APP_PID" >/dev/null 2>&1 || break
            sleep 2
        done
        [[ "$PAIRING_READY" == 1 ]] || { echo "FAIL: pairing Spring context not ready"; exit 1; }
        start_caddy "$CADDY_REFERENCE"
        assert_bridge_up
        PAIRING_PYTHON=python3
        if [[ "$PAIRING_BROWSER_MODE" == 1 ]]; then
            BROWSER_HOME="$TMP/pf01-browser-home"
            mkdir -p "$BROWSER_HOME/.pki/nssdb"
            chmod 700 "$BROWSER_HOME" "$BROWSER_HOME/.pki" "$BROWSER_HOME/.pki/nssdb"
            certutil -d "sql:$BROWSER_HOME/.pki/nssdb" -N --empty-password
            certutil -d "sql:$BROWSER_HOME/.pki/nssdb" -A \
                -n "PF01 disposable Caddy root" -t "C,," -i "$ROOT_CA"
            PAIRING_PYTHON="$LANVERIQ_BROWSER_PYTHON"
        else
            BROWSER_HOME="$HOME"
        fi
        HOME="$BROWSER_HOME" "$PAIRING_PYTHON" "$ROOT/apps/server/tools/verify-pf01-pairing.py" \
            "$TMP" "$DB_CID" "$ROOT_CA" "$ROOT/apps/agent/target/debug/examples/linux_pairing_synthetic" \
            3<<< "$SYNTHETIC_PASSWORD"
        unset SYNTHETIC_PASSWORD
        echo "PASS: disposable PF-01 HTTP pairing and activation probe; no production/GPUI/browser approval."
        exit 0
    fi
    if [[ "$BUSINESS_MODE" == 1 ]]; then
        # Only after DEFAULT-OFF 403, TLS1.2, no-cert, wrong-CA, SNI and
        # wrong-Caddy-upstream checks pass may this throwaway Boot process
        # mount both Agent business routes. Production config stays OFF.
        RUST_AGENT_HTTP="$ROOT/apps/agent/target/debug/examples/linux_batch_a_http_synthetic"
        [[ -x "$RUST_AGENT_HTTP" &&
           "$(stat -c %u "$RUST_AGENT_HTTP")" == "$(id -u)" ]] || {
            echo "Missing trusted compiled Rust single-shot CI Agent probe" >&2
            exit 1
        }
        CLIENT_FP="$(openssl x509 -in "$TMP/pki/agent.crt" -outform DER |
            sha256sum | cut -d' ' -f1)"
        CSR_SHA="$(sha256sum "$TMP/pki/agent.csr" | cut -d' ' -f1)"
        CSR_B64="$(base64 -w0 "$TMP/pki/agent.csr")"
        [[ "$CLIENT_FP" =~ ^[0-9a-f]{64}$ &&
           "$CSR_SHA" =~ ^[0-9a-f]{64}$ &&
           "$CSR_SPKI" =~ ^[0-9a-f]{64}$ &&
           "$CSR_B64" =~ ^[A-Za-z0-9+/=]+$ ]] || {
            echo "Synthetic Rust CSR, leaf fingerprint or public PEM is malformed" >&2
            exit 1
        }
        # Create one reviewed-only synthetic fixture; no real endpoint,
        # admin, CA signing service, identity upload or employee data.
        # The actual public CSR and matching leaf SPKI are persisted.
        docker exec -i "$DB_CID" psql -U lanveriq -d lanveriq -Xq \
            -v ON_ERROR_STOP=1 >/dev/null <<SQL
INSERT INTO device_groups(name) VALUES ('synthetic-batch-a-http');
INSERT INTO devices(id, group_id, enrollment_state)
VALUES ('$DEVICE_ID',
        (SELECT id FROM device_groups WHERE name='synthetic-batch-a-http'),
        'pending_certificate');
INSERT INTO device_enrollment_csrs
    (device_id, csr_pem_public, csr_sha256_digest, csr_spki_digest,
     pending_expires_at, reviewed_by, reviewed_at)
VALUES ('$DEVICE_ID',
        convert_from(decode('$CSR_B64','base64'),'UTF8'),
        '$CSR_SHA', '$CSR_SPKI',
        clock_timestamp() + INTERVAL '1 hour',
        '00000000-0000-7000-8000-000000000042', clock_timestamp());
INSERT INTO device_credentials
    (device_id, client_cert_sha256_fingerprint, issuer_id, serial_number,
     csr_spki_digest, status, issued_at, expires_at)
VALUES ('$DEVICE_ID', '$CLIENT_FP', 'synthetic-approved-agent-ca',
        'synthetic-single-shot', '$CSR_SPKI', 'pending',
        clock_timestamp() - INTERVAL '1 hour',
        clock_timestamp() + INTERVAL '1 hour');
SQL
        if [[ "$CHAIN_READ_MODE" == 1 ]]; then
            # This temporary scope is not a global owner bypass. The real
            # SQL-backed Console guard must honor the CURRENT admin/group.
            # A separate unscoped device proves list/detail cannot leak it.
            docker exec -i "$DB_CID" psql -U lanveriq -d lanveriq -Xq \
                -v ON_ERROR_STOP=1 >/dev/null <<SQL
UPDATE devices SET device_label='RustToConsoleSynthetic' WHERE id='$DEVICE_ID';
INSERT INTO user_role_scopes(user_id, role_id, device_group_id)
 SELECT u.id, r.id, g.id FROM users u
 CROSS JOIN roles r CROSS JOIN device_groups g
 WHERE u.normalized_login='synthetic-owner'
   AND r.code='it_operator' AND g.name='synthetic-batch-a-http';
INSERT INTO device_groups(name) VALUES ('synthetic-out-of-scope');
INSERT INTO devices(id, group_id, device_label, enrollment_state)
 VALUES ('00000000-0000-7000-8000-000000000099',
         (SELECT id FROM device_groups WHERE name='synthetic-out-of-scope'),
         'NeverAuthorizedSynthetic', 'active');
SQL
            [[ "$(docker exec "$DB_CID" psql -U lanveriq -d lanveriq -XAtqc "
                SELECT count(*) FROM user_role_scopes s
                JOIN users u ON u.id=s.user_id
                JOIN roles r ON r.id=s.role_id
                JOIN device_groups g ON g.id=s.device_group_id
                WHERE u.normalized_login='synthetic-owner'
                  AND r.code='it_operator' AND g.name='synthetic-batch-a-http'")" == 1 ]] || {
                echo "FAIL: temporary operator scope was not granted exactly once" >&2
                exit 1
            }
        fi
        # Restart the SAME disposable TLS connector against the SAME PG18
        # database with TWO explicit flags. Never modify application.yml
        # or start the installed Agent service.
        kill "$APP_PID"
        wait "$APP_PID" >/dev/null 2>&1 || true
        APP_PID=""
        java -jar "$ROOT/apps/server/build/libs/lanveriq-server-0.1.0-SNAPSHOT.jar" \
            --spring.profiles.active=mtls \
            --lanveriq.agent.activation.http-enabled=true \
            --lanveriq.agent.heartbeat.http-enabled=true \
            --lanveriq.agent.inventory.http-enabled="$INVENTORY_ENABLED" \
            --lanveriq.agent.credential-epoch.http-enabled=true \
            --lanveriq.agent.event-batches.http-enabled="$EVENTS_ENABLED" \
            --spring.flyway.target="$BUSINESS_FLYWAY_TARGET" \
            --lanveriq.agent.host-metrics.enabled="$METRICS_ENABLED" \
            --lanveriq.console.auth.enabled="$CONSOLE_ENABLED" \
            --lanveriq.console.auth.origin=https://console.lanveriq.internal \
            --lanveriq.device-directory.enabled="$CONSOLE_ENABLED" \
            --lanveriq.device-directory.http-enabled="$CONSOLE_ENABLED" \
            --lanveriq.monitoring.overview-http-enabled="$CONSOLE_ENABLED" \
            --lanveriq.monitoring.websocket-enabled="$PF05_WSS_ENABLED" \
            >"$TMP/spring-business.log" 2>&1 &
        APP_PID=$!
        BUSINESS_READY=0
        for _ in $(seq 1 90); do
            if curl --silent --fail --noproxy '*' --max-time 3 \
                --tlsv1.3 --tls-max 1.3 \
                --cacert "$TMP/pki/backend-ca.crt" --resolve "$HOST_RESOLVE" \
                --cert "$TMP/pki/proxy.crt" --key "$TMP/pki/proxy.key" \
                "$URL/actuator/health" | grep -q '"status":"UP"'; then
                BUSINESS_READY=1
                break
            fi
            kill -0 "$APP_PID" >/dev/null 2>&1 || break
            sleep 2
        done
        [[ "$BUSINESS_READY" == 1 ]] || {
            echo "FAIL: throwaway Boot business acceptance process failed" >&2
            exit 1
        }
        assert_bridge_up
        export LANVERIQ_SYNTHETIC_AGENT_HTTP_ONLY=yes
        export LANVERIQ_SYNTHETIC_AGENT_HTTP_PKI="$TMP/pki"
        export LANVERIQ_SYNTHETIC_AGENT_HTTP_CA="$ROOT_CA"
        export LANVERIQ_SYNTHETIC_FIRST_HEARTBEAT_FILE="$TMP/first-heartbeat.json"
        if [[ "$INVENTORY_CHAIN_MODE" == 1 ]]; then
            export LANVERIQ_SYNTHETIC_INVENTORY_BODY_FILE="$TMP/synthetic-inventory-request.json"
            export LANVERIQ_SYNTHETIC_INVENTORY_RECOVERED_BODY_FILE="$TMP/synthetic-inventory-recovered.json"
        fi
        "$RUST_AGENT_HTTP" accepted "$DEVICE_ID" || {
            # The real failing Rust path must stay FAIL. A private CI-only
            # comparison tells us whether Tomcat's H1/H2 request metadata
            # or the reviewed PG18 credential binding caused this 403.
            # Do not log PEM, fingerprint, SQL, headers or response bodies.
            cat > "$TMP/activation-diagnostic.json" <<JSON
{"schema_version":1,"device_id":"$DEVICE_ID","agent_version":"0.1.0","request_id":"00000000-0000-7000-8000-000000000043"}
JSON
            direct_activation_code() {
                local protocol="$1"
                curl --silent --show-error --noproxy '*' --max-time 12 \
                    "$protocol" --tlsv1.3 --tls-max 1.3 \
                    --cacert "$TMP/pki/backend-ca.crt" --resolve "$HOST_RESOLVE" \
                    --cert "$TMP/pki/proxy.crt" --key "$TMP/pki/proxy.key" \
                    -H 'Host: agent.lanveriq.internal' \
                    -H "X-Lanveriq-Verified-Client-Fingerprint: $CLIENT_FP" \
                    -H 'Content-Type: application/json' \
                    --data-binary @"$TMP/activation-diagnostic.json" \
                    -o "$TMP/direct-activation-response" -w '%{http_code}' \
                    "$URL/api/v1/devices/$DEVICE_ID/activate"
            }
            # H2 first: an unsuccessful H2 must not be concealed by a
            # preceding successful idempotent H1 activation.
            direct_h2="$(direct_activation_code --http2 || true)"
            direct_h1="$(direct_activation_code --http1.1 || true)"
            reviewed_count="$(docker exec "$DB_CID" psql -U lanveriq -d lanveriq -XAtqc "
                SELECT COUNT(*) FROM devices d
                JOIN device_credentials c ON c.device_id=d.id
                JOIN device_enrollment_csrs r ON r.device_id=d.id
                WHERE d.id='$DEVICE_ID'
                  AND c.client_cert_sha256_fingerprint='$CLIENT_FP'
                  AND c.csr_spki_digest=r.csr_spki_digest
                  AND r.reviewed_by IS NOT NULL AND r.reviewed_at IS NOT NULL
                  AND c.revoked_at IS NULL AND d.revoked_at IS NULL
                  AND c.expires_at>clock_timestamp()")"
            echo "SYNTHETIC DIAGNOSTIC: direct trusted Tomcat activation h2=$direct_h2 h1=$direct_h1 reviewed_binding=$([[ "$reviewed_count" == 1 ]] && echo true || echo false)." >&2
            echo "FAIL: real Rust Agent request/strict ACK chain rejected" >&2
            exit 1
        }
        [[ -s "$TMP/first-heartbeat.json" ]] || {
            echo "FAIL: Rust Agent did not retain its first synthetic outbound body" >&2
            exit 1
        }
        if [[ "$INVENTORY_CHAIN_MODE" == 1 ]]; then
            [[ -s "$TMP/synthetic-inventory-request.json" ]] || {
                echo "FAIL: Rust did not retain synthetic inventory wire body" >&2
                exit 1
            }
            if [[ "$LINUX_SAMPLE_MODE" == 1 ]]; then
                python3 "$ROOT/apps/server/tools/verify-linux-readonly-inventory-sample.py" \
                    "$TMP/synthetic-inventory-request.json"
            fi
            # Same physical PostgreSQL row; source payload is checked again
            # against authorized Spring JSON and actual Chromium DOM.
            inventory_count="$(docker exec "$DB_CID" psql -U lanveriq -d lanveriq -XAtqc "
                SELECT count(*) FROM device_inventory_current
                WHERE device_id='$DEVICE_ID'
                  AND inventory_revision=1
                  AND snapshot_id IS NOT NULL
                  AND received_at IS NOT NULL
                  AND os_family='linux'
                  AND os_name IS NOT NULL
                  AND cpu_model IS NOT NULL
                  AND memory_total_bytes > 0")"
            [[ "$inventory_count" == 1 ]] || {
                echo "FAIL: actual Rust inventory did not persist as exact PG18 current snapshot" >&2
                exit 1
            }
            # Strict server idempotency: duplicate identical durable JSON
            # may return 200/duplicate, but must not advance revision or time.
            inventory_before="$(docker exec "$DB_CID" psql -U lanveriq -d lanveriq -XAtqc "
                SELECT concat_ws('|', snapshot_id::text, inventory_revision::text,
                    received_at::text, content_digest)
                FROM device_inventory_current WHERE device_id='$DEVICE_ID'")"
            inventory_duplicate="$(curl --silent --show-error --noproxy '*' --http2 \
                --tlsv1.3 --tls-max 1.3 --max-time 12 \
                --cacert "$ROOT_CA" --resolve agent.lanveriq.internal:443:127.0.0.1 \
                --cert "$TMP/pki/agent.crt" --key "$TMP/pki/agent.key" \
                -H 'Content-Type: application/json' \
                --data-binary @"$TMP/synthetic-inventory-request.json" \
                -D "$TMP/inventory-duplicate-headers" -o "$TMP/inventory-duplicate.json" \
                -w '%{http_code}' \
                "https://agent.lanveriq.internal/api/v1/devices/$DEVICE_ID/inventory")"
            [[ "$inventory_duplicate" == 200 ]] &&
                grep -iq '^cache-control:.*no-store' "$TMP/inventory-duplicate-headers" || {
                echo "FAIL: idempotent same-inventory request not accepted with no-store" >&2
                exit 1
            }
            python3 - "$TMP/inventory-duplicate.json" "$DEVICE_ID" <<'PY'
import json,sys
from pathlib import Path
receipt=json.loads(Path(sys.argv[1]).read_text())
assert receipt.get("schema_version")==1
assert receipt.get("device_id")==sys.argv[2]
assert receipt.get("inventory_revision")==1
assert receipt.get("outcome")=="duplicate"
PY
            [[ "$(docker exec "$DB_CID" psql -U lanveriq -d lanveriq -XAtqc "
                SELECT concat_ws('|', snapshot_id::text, inventory_revision::text,
                    received_at::text, content_digest)
                FROM device_inventory_current WHERE device_id='$DEVICE_ID'")" == "$inventory_before" ]] || {
                echo "FAIL: duplicate inventory unexpectedly rewrote PG18 current row" >&2
                exit 1
            }
            # Same approved CA is NOT enough: unrelated leaf must fail JPA
            # active credential guard and leave the committed row intact.
            inventory_unregistered="$(curl --silent --show-error --noproxy '*' --http2 \
                --tlsv1.3 --tls-max 1.3 --max-time 12 \
                --cacert "$ROOT_CA" --resolve agent.lanveriq.internal:443:127.0.0.1 \
                --cert "$TMP/pki/other-agent.crt" --key "$TMP/pki/other-agent.key" \
                -H 'Content-Type: application/json' \
                --data-binary @"$TMP/synthetic-inventory-request.json" \
                -o "$TMP/inventory-unregistered" -w '%{http_code}' \
                "https://agent.lanveriq.internal/api/v1/devices/$DEVICE_ID/inventory")"
            [[ "$inventory_unregistered" == 403 && ! -s "$TMP/inventory-unregistered" ]] || {
                echo "FAIL: unrelated Agent leaf accepted inventory" >&2
                exit 1
            }
            # Reuse exactly the persisted bytes but forge the SAME revision
            # with a different snapshot UUID: JPA must reject conflict and
            # preserve the last committed row. No fabricated DB insertion.
            python3 - "$TMP/synthetic-inventory-request.json" \
                "$TMP/inventory-conflicting.json" <<'PY'
import json,sys
from pathlib import Path
doc=json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
assert doc["inventory_revision"]==1
doc["snapshot_id"]="00000000-0000-7000-8000-000000000077"
Path(sys.argv[2]).write_text(json.dumps(doc),encoding="utf-8")
PY
            inventory_conflict="$(curl --silent --show-error --noproxy '*' --http2 \
                --tlsv1.3 --tls-max 1.3 --max-time 12 \
                --cacert "$ROOT_CA" --resolve agent.lanveriq.internal:443:127.0.0.1 \
                --cert "$TMP/pki/agent.crt" --key "$TMP/pki/agent.key" \
                -H 'Content-Type: application/json' \
                --data-binary @"$TMP/inventory-conflicting.json" \
                -D "$TMP/inventory-conflict-headers" -o "$TMP/inventory-conflict-body" \
                -w '%{http_code}' \
                "https://agent.lanveriq.internal/api/v1/devices/$DEVICE_ID/inventory")"
            [[ "$inventory_conflict" == 409 && ! -s "$TMP/inventory-conflict-body" ]] &&
                grep -iq '^cache-control:.*no-store' "$TMP/inventory-conflict-headers" || {
                echo "FAIL: conflicting inventory revision not denied by actual JPA" >&2
                exit 1
            }
            [[ "$(docker exec "$DB_CID" psql -U lanveriq -d lanveriq -XAtqc "
                SELECT concat_ws('|', snapshot_id::text, inventory_revision::text,
                    received_at::text, content_digest)
                FROM device_inventory_current WHERE device_id='$DEVICE_ID'")" == "$inventory_before" ]] || {
                echo "FAIL: denied conflicting inventory mutated canonical PG18 row" >&2
                exit 1
            }
            if [[ "$LINUX_SAMPLE_MODE" == 1 ]]; then
                # Deliberate real network outage on disposable Caddy; do not
                # enable retries or touch an actual endpoint. The second
                # pending Rust snapshot must remain unchanged across reopen.
                stop_caddy
                "$RUST_AGENT_HTTP" offline "$DEVICE_ID" || {
                    echo "FAIL: disconnected inventory attempt did not retain SQLite pending" >&2
                    exit 1
                }
                # Same isolated runner and port: a TCP listener deliberately
                # never answers TLS. No private material is passed to it.
                # The Rust probe runs as the ordinary runner user; only bind
                # to privileged port 443 may need sudo on this disposable VM.
                python3 - "$RUST_AGENT_HTTP" "$DEVICE_ID" <<'PY'
import select
import socket
import subprocess
import sys

listener_code = """
import socket, time
with socket.socket() as listener:
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listener.bind(('127.0.0.1', 443))
    listener.listen(1)
    listener.settimeout(10)
    print('READY', flush=True)
    conn, _ = listener.accept()
    with conn:
        time.sleep(14)
"""
with socket.socket() as check:
    try:
        check.bind(('127.0.0.1', 443))
        prefix = []
    except PermissionError:
        prefix = ['sudo', '-n']
# No automatic retry; fail if the isolated port is unexpectedly occupied.
with subprocess.Popen(
    [*prefix, '/usr/bin/python3', '-u', '-c', listener_code],
    stdout=subprocess.PIPE, text=True,
) as listener:
    try:
        if not select.select([listener.stdout], [], [], 5)[0]:
            raise RuntimeError('stalled TLS fixture did not become ready')
        if listener.stdout.readline().strip() != 'READY':
            raise RuntimeError('stalled TLS fixture failed to bind')
        subprocess.run([sys.argv[1], 'probe-timeout', sys.argv[2]],
                       check=True, timeout=16)
    finally:
        # The fixture is self-limiting (accept 10s / hold 14s).
        # Wait for it to close before restoring the disposable Caddy.
        listener.wait(timeout=27)
PY
                start_caddy "$CADDY_REFERENCE"
                assert_bridge_up
                [[ -s "$TMP/synthetic-inventory-recovered.json" ]] || {
                    echo "FAIL: offline Rust did not export private exact pending JSON" >&2
                    exit 1
                }
                recovered_snapshot="$(python3 - "$TMP/synthetic-inventory-recovered.json" "$PF03_ASSET_MODE" <<'PY'
import json,sys,uuid
from pathlib import Path
doc=json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
assert doc["schema_version"]==1
assert doc["device_id"]=="00000000-0000-7000-8000-000000000001"
assert doc["inventory_revision"]==2
if sys.argv[2] == "1":
    assert doc["interfaces"] == [
        {"key":"pf03-nic-a","name":"SyntheticEth0","kind":"ethernet",
         "mac_address":"02:00:00:00:00:03","link_state":"up","is_virtual":False,
         "addresses":[{"ip":"192.0.2.31","prefix_length":24,"family":"ipv4","scope":"global"},
                      {"ip":"2001:db8::31","prefix_length":64,"family":"ipv6","scope":"global"}]},
        {"key":"pf03-nic-b","name":"SyntheticVirtual1","kind":None,
         "mac_address":None,"link_state":None,"is_virtual":True,"addresses":[]},
    ]
    assert doc["volumes"] == [
        {"key":"pf03-root","mount_point":"/","filesystem":"ext4",
         "total_bytes":500000000000,"free_bytes":0,"is_system":True},
    ]
    assert doc["capabilities"]["network_interfaces"] == "available"
    assert doc["capabilities"]["mounted_volumes"] == "available"
    assert doc["capabilities"]["manufacturer_model"] == "unsupported"
    assert doc["capabilities"]["desktop_session"] == "permission_denied"
else:
    assert doc["interfaces"]==[] and doc["volumes"]==[]
print(uuid.UUID(doc["snapshot_id"]))
PY
)"
                # Synthetic UNKNOWN-ACK window: the harness delivers the
                # ORIGINAL SQLite wire bytes to real Spring via mTLS, but
                # deliberately does NOT deliver the resulting ACK to Rust.
                # This is an ACK-withheld simulation, NOT proof of a TCP
                # connection being severed after the database commit.
                withheld_ack_code="$(curl --silent --show-error --noproxy '*' --http2 \
                    --tlsv1.3 --tls-max 1.3 --max-time 12 \
                    --cacert "$ROOT_CA" --resolve agent.lanveriq.internal:443:127.0.0.1 \
                    --cert "$TMP/pki/agent.crt" --key "$TMP/pki/agent.key" \
                    -H 'Content-Type: application/json' \
                    --data-binary @"$TMP/synthetic-inventory-recovered.json" \
                    -D "$TMP/withheld-ack-headers" -o "$TMP/withheld-ack.json" \
                    -w '%{http_code}' \
                    "https://agent.lanveriq.internal/api/v1/devices/$DEVICE_ID/inventory")"
                [[ "$withheld_ack_code" == 200 ]] &&
                    grep -iq '^cache-control:.*no-store' "$TMP/withheld-ack-headers" || {
                    echo "FAIL: first server commit in ACK-withheld test failed mTLS/HTTP" >&2
                    exit 1
                }
                python3 - "$TMP/withheld-ack.json" "$DEVICE_ID" "$recovered_snapshot" <<'PY'
import json,sys
from pathlib import Path
receipt=json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
assert receipt.get("schema_version")==1
assert receipt.get("device_id")==sys.argv[2]
assert receipt.get("snapshot_id")==sys.argv[3]
assert receipt.get("inventory_revision")==2
assert receipt.get("outcome")=="applied"
PY
                inventory_withheld_commit="$(docker exec "$DB_CID" psql -U lanveriq -d lanveriq -XAtqc "
                    SELECT concat_ws('|', snapshot_id::text, inventory_revision::text,
                        received_at::text, content_digest)
                    FROM device_inventory_current WHERE device_id='$DEVICE_ID'")"
                [[ -n "$inventory_withheld_commit" && "$inventory_withheld_commit" != "$inventory_before" ]] || {
                    echo "FAIL: ACK-withheld mTLS request did not commit a new PG18 revision" >&2
                    exit 1
                }
                # G-06: prove that the ACK-withheld commit survives a REAL
                # abrupt PostgreSQL container SIGKILL + WAL recovery before
                # the original Rust pending outbox is sent again. This runs
                # only on the disposable GitHub Linux full-chain fixture.
                [[ "${GITHUB_ACTIONS:-}" == true && "${RUNNER_OS:-}" == Linux &&
                   "$LINUX_SAMPLE_MODE" == 1 && "$INVENTORY_CHAIN_MODE" == 1 ]] || {
                    echo "FAIL: PG18 crash-recovery probe lacks isolated Linux CI consent" >&2
                    exit 1
                }
                docker kill --signal=KILL "$DB_CID" >/dev/null
                [[ "$(docker inspect -f '{{.State.Running}}' "$DB_CID")" == false ]] || {
                    echo "FAIL: PostgreSQL container did not actually stop on SIGKILL" >&2
                    exit 1
                }
                docker start "$DB_CID" >/dev/null
                pg_recovered=0
                for _ in $(seq 1 60); do
                    if docker exec "$DB_CID" pg_isready -U lanveriq -d lanveriq >/dev/null 2>&1; then
                        pg_recovered=1
                        break
                    fi
                    sleep 2
                done
                [[ "$pg_recovered" == 1 ]] || {
                    echo "FAIL: killed PostgreSQL did not recover WAL within bounded CI time" >&2
                    exit 1
                }
                [[ "$(docker port "$DB_CID" 5432/tcp | awk -F: 'NR==1 {print $NF}')" == "$PG_PORT" ]] || {
                    echo "FAIL: PostgreSQL restart unexpectedly changed isolated host port" >&2
                    exit 1
                }
                [[ "$(docker exec "$DB_CID" psql -U lanveriq -d lanveriq -XAtqc "
                    SELECT concat_ws('|', snapshot_id::text, inventory_revision::text,
                        received_at::text, content_digest)
                    FROM device_inventory_current WHERE device_id='$DEVICE_ID'")" == "$inventory_withheld_commit" ]] || {
                    echo "FAIL: PG18 SIGKILL/WAL recovery lost or changed committed inventory" >&2
                    exit 1
                }
                echo "PASS: real PostgreSQL18 SIGKILL/WAL recovery preserves ACK-withheld committed revision 2."
                # G-08 synthetic disaster-recovery evidence: do not trust
                # pg_dump exit=0 alone. Restore a private custom-format dump
                # into a SECOND fresh PG18.7 OCI database with no published
                # ports and verify the committed snapshot and Flyway schema.
                # Only opted-in disposable CI can transfer this synthetic archive.
                backup_archive="$TMP/synthetic-pg18-recovery.dump"
                umask 077
                # Monotonic, CI-only measurements of actual pg_dump and a
                # fresh restored database including an independent restart.
                # Do NOT present these timings as production RPO/RTO.
                backup_started_ns="$(python3 -c 'import time; print(time.monotonic_ns())')"
                docker exec "$DB_CID" pg_dump -U lanveriq -d lanveriq \
                    --format=custom --no-owner --no-acl > "$backup_archive"
                backup_finished_ns="$(python3 -c 'import time; print(time.monotonic_ns())')"
                [[ -s "$backup_archive" && ! -L "$backup_archive" ]] || {
                    echo "FAIL: disposable PG18 custom-format backup empty/linked" >&2
                    exit 1
                }
                chmod 600 "$backup_archive"
                # G-08 reusable, local-only archive evidence: the custom
                # pg_dump must match its private same-admin JSON before any
                # pg_restore; this is NOT independent custody or a signature.
                backup_evidence="$TMP/synthetic-pg18-recovery.evidence.json"
                python3 "$ROOT/tools/pg_backup_evidence.py" create "$backup_archive" "$backup_evidence"
                python3 "$ROOT/tools/pg_backup_evidence.py" verify "$backup_archive" "$backup_evidence"
                docker exec -i "$DB_CID" pg_restore --list < "$backup_archive" > "$TMP/synthetic-pg18-recovery.toc"
                grep -F 'device_inventory_current' "$TMP/synthetic-pg18-recovery.toc" >/dev/null || {
                    echo "FAIL: disposable PG18 archive omitted current inventory table" >&2
                    exit 1
                }
                # Docker network=none cannot be attached to a bridge later.
                # Create a dedicated internal-only bridge BEFORE the restore container.
                # No published port or outbound route; CI-only, destroyed on exit.
                [[ "${GITHUB_ACTIONS:-}" == true && "${RUNNER_OS:-}" == Linux ]] || {
                    echo "FAIL: recovered PG18 verification bridge requires disposable Linux CI" >&2
                    exit 1
                }
                recovery_net_name="lanveriq-restored-pg18-$(openssl rand -hex 8)"
                RESTORE_NET="$(docker network create --internal --driver bridge \
                    --label lanveriq.synthetic=postgres-recovery "$recovery_net_name")"
                [[ -n "$RESTORE_NET" ]] || {
                    echo "FAIL: isolated internal restored-DB network unavailable" >&2
                    exit 1
                }
                restore_started_ns="$(python3 -c 'import time; print(time.monotonic_ns())')"
                RESTORE_CID="$(docker run --detach --network "$RESTORE_NET" \
                    --env POSTGRES_DB=lanveriq \
                    --env POSTGRES_USER=lanveriq \
                    --env POSTGRES_PASSWORD_FILE=/run/secrets/synthetic-password \
                    --volume "$TMP/postgres-password:/run/secrets/synthetic-password:ro" \
                    postgres:18.7)"
                [[ -n "$RESTORE_CID" ]] || {
                    echo "FAIL: no isolated restore container" >&2
                    exit 1
                }
                if [[ "$CHAIN_UI_MODE" == 1 ]]; then
                    RESTORE_DB_VOLUME="$(timeout 15 docker inspect --format '{{range .Mounts}}{{if eq .Type "volume"}}{{println .Name}}{{end}}{{end}}' "$RESTORE_CID")"
                    [[ "$RESTORE_DB_VOLUME" =~ ^[0-9a-f]{64}$ ]] || { echo "FAIL: restore database volume identity not confirmed" >&2; exit 1; }
                fi
                restore_ready=0
                for _ in $(seq 1 60); do
                    if docker exec "$RESTORE_CID" pg_isready -U lanveriq -d lanveriq >/dev/null 2>&1; then
                        restore_ready=1
                        break
                    fi
                    sleep 2
                done
                [[ "$restore_ready" == 1 ]] || {
                    echo "FAIL: fresh isolated PG18 restore container not ready" >&2
                    exit 1
                }
                # pg_restore consumes stdin (no archive persisted in the
                # restore container). Stop at the first SQL/constraint error.
                docker exec -i "$RESTORE_CID" pg_restore -U lanveriq -d lanveriq \
                    --exit-on-error --single-transaction --no-owner --no-acl \
                    < "$backup_archive" > "$TMP/synthetic-pg18-restore.log" 2>&1 || {
                    echo "FAIL: PG18 restore into fresh isolated database failed" >&2
                    exit 1
                }
                restored_inventory="$(docker exec "$RESTORE_CID" psql -U lanveriq -d lanveriq -XAtqc "
                    SELECT concat_ws('|', snapshot_id::text, inventory_revision::text,
                        received_at::text, content_digest)
                    FROM device_inventory_current WHERE device_id='$DEVICE_ID'")"
                [[ -n "$restored_inventory" && "$restored_inventory" == "$inventory_withheld_commit" ]] || {
                    echo "FAIL: restored PG18 snapshot differs from durable WAL recovered source" >&2
                    exit 1
                }
                source_counts="$(docker exec "$DB_CID" psql -U lanveriq -d lanveriq -XAtqc "
                    SELECT concat_ws('|',
                        (SELECT count(*) FROM device_inventory_current),
                        (SELECT count(*) FROM device_inventory_interfaces),
                        (SELECT count(*) FROM device_inventory_volumes),
                        (SELECT count(*) FROM flyway_schema_history))")"
                restore_counts="$(docker exec "$RESTORE_CID" psql -U lanveriq -d lanveriq -XAtqc "
                    SELECT concat_ws('|',
                        (SELECT count(*) FROM device_inventory_current),
                        (SELECT count(*) FROM device_inventory_interfaces),
                        (SELECT count(*) FROM device_inventory_volumes),
                        (SELECT count(*) FROM flyway_schema_history))")"
                [[ -n "$source_counts" && "$source_counts" == "$restore_counts" ]] || {
                    echo "FAIL: restored PG18 schema/inventory counts differ" >&2
                    exit 1
                }
                # Compare WHOLE source/restored rows, not just counts or the
                # canonical device snapshot 4-tuple. Use PostgreSQL's JSONB
                # serialization to normalize each table in deterministic PK
                # order; sha256sum is local CI transport comparison only.
                # No pgcrypto/cloud SDK; optional short-lived CI synthetic artifact only.
                pg18_full_restore_fingerprint() {
                    local database_container="$1"
                    docker exec -i "$database_container" psql -U lanveriq -d lanveriq \
                        -XAt -v ON_ERROR_STOP=1 \
                        < "$ROOT/apps/server/tools/pg18-inventory-canonical-fingerprint.sql" \
                        | sha256sum | awk '{print $1}'
                }
                original_full_fingerprint="$(pg18_full_restore_fingerprint "$DB_CID")"
                restored_full_fingerprint="$(pg18_full_restore_fingerprint "$RESTORE_CID")"
                [[ "$original_full_fingerprint" =~ ^[a-f0-9]{64}$ &&
                   "$restored_full_fingerprint" == "$original_full_fingerprint" ]] || {
                    echo "FAIL: restored PG18 full inventory child rows/Flyway differ from WAL source" >&2
                    exit 1
                }
                echo "PASS: full-row canonical content matches WAL source across current inventory, interfaces, addresses, volumes and Flyway (CI-only)."
                # A first successful pg_restore is not enough to prove that
                # the recovered instance survives a clean independent reboot.
                # The source PG18 and running Spring connection remain intact.
                docker restart --time 3 "$RESTORE_CID" > /dev/null || {
                    echo "FAIL: isolated restored PG18 could not restart" >&2
                    exit 1
                }
                restored_reboot_ready=0
                for _ in $(seq 1 60); do
                    if docker exec "$RESTORE_CID" pg_isready -U lanveriq -d lanveriq >/dev/null 2>&1; then
                        restored_reboot_ready=1
                        break
                    fi
                    sleep 1
                done
                [[ "$restored_reboot_ready" == 1 ]] || {
                    echo "FAIL: restored PG18 did not become queryable after restart" >&2
                    exit 1
                }
                [[ "$(pg18_full_restore_fingerprint "$RESTORE_CID")" == "$original_full_fingerprint" ]] || {
                    echo "FAIL: restored PG18 restart changed inventory or Flyway content" >&2
                    exit 1
                }
                restore_verified_ns="$(python3 -c 'import time; print(time.monotonic_ns())')"
                # Keep a local-only machine-readable drill summary. Only
                # monotonic wall intervals and environment flags are recorded
                # (no employee identifiers, database rows or secrets).
                python3 - "$TMP/pg18-recovery-drill-metrics.json" \
                    "$backup_started_ns" "$backup_finished_ns" \
                    "$restore_started_ns" "$restore_verified_ns" <<'PY'
import datetime
import json
import os
from pathlib import Path
import sys

path = Path(sys.argv[1])
backup_start, backup_end, restore_start, restore_end = (
    int(value) for value in sys.argv[2:]
)
if not (0 < backup_start < backup_end < restore_start < restore_end):
    raise SystemExit("FAIL: synthetic PG18 drill monotonic timing order invalid")
if os.environ.get("GITHUB_ACTIONS") != "true":
    raise SystemExit("FAIL: PG18 synthetic drill metrics restricted to CI")
record = {
    "schema": "lanveriq.pg18.synthetic-recovery-drill.v1",
    "scope": "DISPOSABLE_CI_SAME_ADMIN",
    "source_commit": os.environ.get("GITHUB_SHA", ""),
    "recorded_at_untrusted_utc": datetime.datetime.now(
        datetime.timezone.utc
    ).isoformat(),
    "pg_dump_seconds": round((backup_end - backup_start) / 1e9, 3),
    "fresh_restore_restart_verify_seconds": round(
        (restore_end - restore_start) / 1e9, 3
    ),
    "cold_restarted_pg18_queryable": True,
    "full_inventory_and_flyway_match": True,
    "production_rpo_measured": False,
    "production_rto_measured": False,
    "external_custody_verified": False,
    "production_restore_authorized": False,
}
if len(record["source_commit"]) != 40:
    raise SystemExit("FAIL: no exact CI source commit in synthetic drill record")
path.write_text(json.dumps(record, sort_keys=True, indent=2) + "\n", encoding="utf-8")
path.chmod(0o600)
print("PASS: isolated PG18 recovery/restart drill measured; "
      f"dump={record['pg_dump_seconds']}s, "
      f"fresh-restore/restart/verify={record['fresh_restore_restart_verify_seconds']}s; "
      "NOT production RPO/RTO or independent DR.")
PY
                echo "PASS: independently restarted recovered PG18 remains queryable with unchanged full inventory and Flyway content (CI-only)."
                # G-06/G-08: PostgreSQL itself being queryable is not enough.
                # Start the ACTUAL Spring Boot 4/JPA/Hibernate application
                # against the RESTORED PG18 database, with NO web connector,
                # NO bootstrap, NO Flyway migration, NO Agent ingress.
                # Same restored database has been on its CI-only internal bridge
                # since container creation. No published ports, no user/device collection.
                [[ -n "$RESTORE_NET" && -n "$RESTORE_CID" ]] || {
                    echo "FAIL: isolated restored-DB bridge or container missing" >&2
                    exit 1
                }
                restored_pg_ip="$(docker inspect --format \
                    '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' "$RESTORE_CID")"
                python3 - "$restored_pg_ip" <<'PY'
import ipaddress
import sys
try:
    address = ipaddress.IPv4Address(sys.argv[1])
except ipaddress.AddressValueError as exc:
    raise SystemExit("FAIL: restored PostgreSQL no private IPv4 address") from exc
if not (address.is_private and not address.is_link_local
        and not address.is_loopback and not address.is_multicast):
    raise SystemExit("FAIL: restored PostgreSQL verification bridge not private")
PY
                if ! LANVERIQ_DB_URL="jdbc:postgresql://$restored_pg_ip:5432/lanveriq" \
                    LANVERIQ_DB_USER=lanveriq LANVERIQ_DB_PASSWORD="$DB_PASS" \
                    timeout --signal=TERM --kill-after=5s 90s \
                    java -jar "$ROOT/apps/server/build/libs/lanveriq-server-0.1.0-SNAPSHOT.jar" \
                    --spring.profiles.active=default \
                    --spring.main.web-application-type=none \
                    --spring.flyway.enabled=false \
                    --lanveriq.bootstrap.enabled=false \
                    > "$TMP/restored-spring-jpa-context.log" 2>&1; then
                    echo "FAIL: real Spring Boot/Hibernate cannot start against recovered PG18" >&2
                    python3 "$ROOT/apps/server/tools/diagnose-synthetic-bootstrap.py" \
                        "$TMP/restored-spring-jpa-context.log" || true
                    exit 1
                fi
                [[ "$(pg18_full_restore_fingerprint "$RESTORE_CID")" == "$original_full_fingerprint" ]] || {
                    echo "FAIL: restored Spring/JPA preflight modified canonical PG18 rows" >&2
                    exit 1
                }
                docker network disconnect "$RESTORE_NET" "$RESTORE_CID"
                if [[ "$CHAIN_UI_MODE" == 1 ]]; then
                    pf08_remove_network "$RESTORE_NET"
                else
                    docker network rm "$RESTORE_NET" >/dev/null
                fi
                RESTORE_NET=""
                echo "PASS: actual non-web Spring Boot/Hibernate started on recovered PG18 after independent restart; full rows unchanged, no exposed DB port (CI-only)."
                # Optional actual cross-runner handoff: CI-only synthetic
                # database bytes leave the FIRST runner for a second ephemeral VM,
                # but remain in the SAME GitHub administrator's control plane.
                if [[ -v LANVERIQ_SYNTHETIC_CROSS_RUNNER_HANDOFF &&
                      "$LANVERIQ_SYNTHETIC_CROSS_RUNNER_HANDOFF" == 1 ]]; then
                    [[ "$GITHUB_ACTIONS" == true && "$RUNNER_OS" == Linux &&
                       -n "$GITHUB_SHA" && -n "$GITHUB_RUN_ID" && -d "$RUNNER_TEMP" ]] || {
                        echo "FAIL: cross-runner backup requires disposable GitHub Linux CI" >&2
                        exit 1
                    }
                    handoff_dir="$RUNNER_TEMP/lanveriq-g08-handoff"
                    [[ ! -e "$handoff_dir" && ! -L "$handoff_dir" ]] || {
                        echo "FAIL: refusing to overwrite earlier CI handoff" >&2
                        exit 1
                    }
                    install -d -m 700 "$handoff_dir"
                    install -m 600 "$backup_archive" "$handoff_dir/synthetic-pg18-recovery.dump"
                    install -m 600 "$backup_evidence" "$handoff_dir/synthetic-pg18-recovery.evidence.json"
                    printf '%s\n' "$original_full_fingerprint" > "$handoff_dir/source-fingerprint.sha256"
                    printf '%s\n' "$GITHUB_SHA" > "$handoff_dir/source-commit.txt"
                    printf '%s\n' "$GITHUB_RUN_ID" > "$handoff_dir/source-run.txt"
                    hostname > "$handoff_dir/source-host.txt"
                    source_boot_id="$(cat /proc/sys/kernel/random/boot_id)"
                    [[ "$source_boot_id" =~ ^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$ && -s "$handoff_dir/source-host.txt" ]] || {
                        echo "FAIL: source runner boot identity unavailable" >&2
                        exit 1
                    }
                    printf '%s' "$source_boot_id" | sha256sum | awk '{print $1}' > "$handoff_dir/source-boot-id.sha256"
                    chmod 600 "$handoff_dir"/*
                    echo "PASS: disposable PG18 archive staged for second CI runner; same GitHub admin, NOT independent custody."
                fi
                # G-08 integrity/atomicity negative tests: never treat a
                # corrupt or incomplete dump as a successful disaster restore.
                # Everything stays in this CI runner's private temporary dir.
                # The SHA256 is SAME-ADMIN synthetic evidence, not an
                # independently administered checksum or WORM witness.
                backup_sha256="$(sha256sum "$backup_archive" | awk '{print $1}')"
                [[ "$backup_sha256" =~ ^[0-9a-f]{64}$ ]] || {
                    echo "FAIL: no valid CI-only backup digest" >&2
                    exit 1
                }
                python3 - "$backup_archive" "$TMP/invalid-pg18-magic.dump" "$TMP/truncated-pg18.dump" <<'PY'
from pathlib import Path
import sys
source, invalid_header, truncated = map(Path, sys.argv[1:])
data = source.read_bytes()
if len(data) < 2048 or not data.startswith(b"PGDMP"):
    raise SystemExit("FAIL: valid custom-format dump fixture not present")
invalid_header.write_bytes(b"NOTPG" + data[5:])
truncated.write_bytes(data[:len(data) // 2])
for path in (invalid_header, truncated):
    path.chmod(0o600)
    if path.read_bytes() == data:
        raise SystemExit("FAIL: corrupt archive fixture identical to original")
PY
                [[ "$(sha256sum "$backup_archive" | awk '{print $1}')" == "$backup_sha256" ]] || {
                    echo "FAIL: valid CI backup changed during recovery checks" >&2
                    exit 1
                }
                for bad_archive in "$TMP/invalid-pg18-magic.dump" "$TMP/truncated-pg18.dump"; do
                    [[ "$(sha256sum "$bad_archive" | awk '{print $1}')" != "$backup_sha256" ]] || {
                        echo "FAIL: deliberately corrupted backup still equals approved CI digest" >&2
                        exit 1
                    }
                    if python3 "$ROOT/tools/pg_backup_evidence.py" verify \
                        "$bad_archive" "$backup_evidence" > "$TMP/bad-backup-evidence.log" 2>&1; then
                        echo "FAIL: local-only evidence verifier accepted a corrupted archive" >&2
                        exit 1
                    fi
                    grep -Fq 'INCOMPLETE: local PG18 archive evidence refused' \
                        "$TMP/bad-backup-evidence.log" || {
                        echo "FAIL: corrupted archive refusal was not the evidence verifier" >&2
                        exit 1
                    }
                done
                # An attacker can alter both local dump and manifest under
                # shared admin authority. At least refuse any synthetic
                # manifest that claims a production trust/restore approval.
                python3 - "$backup_evidence" "$TMP/forged-pg18-evidence.json" <<'PY'
import json,sys
from pathlib import Path
good, forged = map(Path, sys.argv[1:])
data = json.loads(good.read_text(encoding="utf-8"))
data["production_restore_authorized"] = True
forged.write_text(json.dumps(data, sort_keys=True), encoding="utf-8")
forged.chmod(0o600)
PY
                if python3 "$ROOT/tools/pg_backup_evidence.py" verify \
                    "$backup_archive" "$TMP/forged-pg18-evidence.json" > "$TMP/forged-backup-evidence.log" 2>&1; then
                    echo "FAIL: local-only verifier accepted forged production restore authorization" >&2
                    exit 1
                fi
                grep -Fq 'INCOMPLETE: local PG18 archive evidence refused' \
                    "$TMP/forged-backup-evidence.log" || {
                    echo "FAIL: forged-authorization refusal was not the evidence verifier" >&2
                    exit 1
                }
                python3 "$ROOT/tools/pg_backup_evidence.py" verify "$backup_archive" "$backup_evidence"
                echo "PASS: actual PG18 custom archive matched private same-admin evidence; corrupted dumps and forged restore permission refused (CI-only)."
                if docker exec -i "$RESTORE_CID" pg_restore --list \
                    < "$TMP/invalid-pg18-magic.dump" > "$TMP/invalid-pg18-magic.log" 2>&1; then
                    echo "FAIL: pg_restore accepted invalid backup archive header" >&2
                    exit 1
                fi
                # pg_restore may identify damaged custom input as SQL/text
                # in different minor versions; do not pin the English words.
                # --list has no DB connection and must itself report the error.
                grep -Eiq 'pg_restore: error:' "$TMP/invalid-pg18-magic.log" || {
                    echo "FAIL: corrupt archive refusal did not come from native pg_restore" >&2
                    sed -n '1,10p' "$TMP/invalid-pg18-magic.log" >&2
                    exit 1
                }

                # Use a THIRD, empty database within the same internal-only
                # disposable PG18 OCI for a real, intentionally incomplete
                # archive restore. pg_restore must reject it with a nonzero
                # exit, and --single-transaction must leave no partial schema.
                docker exec "$RESTORE_CID" psql -U lanveriq -d postgres \
                    -X -v ON_ERROR_STOP=1 -c 'CREATE DATABASE lanveriq_corrupt_probe' \
                    > /dev/null
                [[ "$(docker exec "$RESTORE_CID" psql -U lanveriq -d lanveriq_corrupt_probe \
                    -XAtqc 'SELECT current_database()')" == lanveriq_corrupt_probe ]] || {
                    echo "FAIL: separate empty corrupt-restore database unavailable" >&2
                    exit 1
                }
                if docker exec -i "$RESTORE_CID" pg_restore -U lanveriq -d lanveriq_corrupt_probe \
                    --exit-on-error --single-transaction --no-owner --no-acl \
                    < "$TMP/truncated-pg18.dump" > "$TMP/truncated-pg18-restore.log" 2>&1; then
                    echo "FAIL: truncated custom PG18 archive was accepted as complete" >&2
                    exit 1
                fi
                grep -Eiq 'pg_restore: error:|unexpected EOF|end of file|could not read' \
                    "$TMP/truncated-pg18-restore.log" || {
                    echo "FAIL: incomplete archive refusal lacked a pg_restore error" >&2
                    exit 1
                }
                [[ "$(docker exec "$RESTORE_CID" psql -U lanveriq -d lanveriq_corrupt_probe -XAtqc "
                    SELECT to_regclass('public.device_inventory_current') IS NULL")" == t ]] || {
                    echo "FAIL: truncated archive left an imported inventory schema" >&2
                    exit 1
                }
                [[ "$(docker exec "$RESTORE_CID" psql -U lanveriq -d lanveriq -XAtqc "
                    SELECT concat_ws('|', snapshot_id::text, inventory_revision::text,
                        received_at::text, content_digest)
                    FROM device_inventory_current WHERE device_id='$DEVICE_ID'")" == "$inventory_withheld_commit" ]] || {
                    echo "FAIL: corrupt-restore probes modified the verified good restore" >&2
                    exit 1
                }
                echo "PASS: pg_restore rejects corrupt header and truncated custom dump; atomic failed restore leaves no inventory schema, verified restore stays intact (CI-only)."
                # A count-only, snapshot-4-field-only check must NOT pass
                # a modified restore. Mutate a safe synthetic JSONB field in
                # the DISPOSABLE RESTORE COPY after all positive assertions.
                # The original PG18, original Rust outbox and mTLS remain
                # untouched and continue their existing acceptance afterwards.
                changed_restore_rows="$(docker exec "$RESTORE_CID" psql -U lanveriq -d lanveriq -XAt \
                    -v ON_ERROR_STOP=1 -c "
                    WITH changed AS (
                        UPDATE device_inventory_current
                        SET capabilities_json = capabilities_json ||
                        '{\"lanveriq_synthetic_restore_tamper_probe\":true}'::jsonb
                        WHERE device_id = '$DEVICE_ID'
                        RETURNING device_id
                    )
                    SELECT count(*) FROM changed")"
                [[ "$changed_restore_rows" == 1 ]] || {
                    echo "FAIL: synthetic one-row restore-copy tamper did not execute" >&2
                    exit 1
                }
                [[ "$(pg18_full_restore_fingerprint "$RESTORE_CID")" != "$original_full_fingerprint" ]] || {
                    echo "FAIL: full-row restore integrity missed equal-count capabilities tamper" >&2
                    exit 1
                }
                [[ "$(docker exec "$RESTORE_CID" psql -U lanveriq -d lanveriq -XAtqc "
                    SELECT concat_ws('|', snapshot_id::text, inventory_revision::text,
                        received_at::text, content_digest)
                    FROM device_inventory_current WHERE device_id='$DEVICE_ID'")" == "$inventory_withheld_commit" ]] || {
                    echo "FAIL: test modified canonical snapshot tuple instead of only child/detail payload" >&2
                    exit 1
                }
                [[ "$(pg18_full_restore_fingerprint "$DB_CID")" == "$original_full_fingerprint" ]] || {
                    echo "FAIL: synthetic restored-copy tamper changed original WAL database" >&2
                    exit 1
                }
                echo "PASS: full-row restore verification rejects equal-count, unchanged-snapshot-tuple JSONB tamper; source unaffected (CI-only)."
                if [[ "$CHAIN_UI_MODE" == 1 ]]; then
                    pf08_remove_restore
                else
                    docker rm -f "$RESTORE_CID" >/dev/null
                    RESTORE_CID=""
                fi
                echo "PASS: custom pg_dump from WAL recovered PG18 -> fresh internal-only PG18 restore has identical inventory, child counts and Flyway history; CI-only, not independent DR."

                # Rust never saw that first HTTP ACK. The original verified
                # revision 2 must still be pending in SQLite after reopen.
                # Real Rust Reqwest sends the same bytes, receives the
                # backend's idempotent duplicate receipt, then CAS-clears
                # only its exact local snapshot. No automatic retry.
                "$RUST_AGENT_HTTP" recovered "$DEVICE_ID" || {
                    echo "FAIL: original Rust SQLite pending was not reconciled by mTLS duplicate ACK" >&2
                    exit 1
                }
                [[ "$(docker exec "$DB_CID" psql -U lanveriq -d lanveriq -XAtqc "
                    SELECT concat_ws('|', snapshot_id::text, inventory_revision::text,
                        received_at::text, content_digest)
                    FROM device_inventory_current WHERE device_id='$DEVICE_ID'")" == "$inventory_withheld_commit" ]] || {
                    echo "FAIL: Rust duplicate after withheld ACK rewrote durable PG18 state" >&2
                    exit 1
                }
                echo "PASS: synthetic ACK withheld from Rust after actual mTLS PG18 commit; original SQLite replay reconciled duplicate without mutation."
                [[ "$(docker exec "$DB_CID" psql -U lanveriq -d lanveriq -XAtqc "
                    SELECT count(*) FROM device_inventory_current
                    WHERE device_id='$DEVICE_ID' AND inventory_revision=2
                      AND snapshot_id='$recovered_snapshot'
                      AND os_family='linux'
                      AND os_name IS NOT NULL AND cpu_model IS NOT NULL
                      AND memory_total_bytes>0 AND received_at IS NOT NULL")" == 1 ]] || {
                    echo "FAIL: restored Rust revision 2 not committed as PG18 current inventory" >&2
                    exit 1
                }
                inventory_recovered="$(docker exec "$DB_CID" psql -U lanveriq -d lanveriq -XAtqc "
                    SELECT concat_ws('|', snapshot_id::text, inventory_revision::text,
                        received_at::text, content_digest)
                    FROM device_inventory_current WHERE device_id='$DEVICE_ID'")"
                [[ -n "$inventory_recovered" && "$inventory_recovered" != "$inventory_before" ]] || {
                    echo "FAIL: recovered inventory did not advance PG18 current row" >&2
                    exit 1
                }
                # A delayed retry AFTER the Rust outbox was ACKed must be
                # idempotent against the newest durable PostgreSQL snapshot.
                # The initial revision-1 request may also arrive late, but
                # must never roll back the canonical revision 2 or its time.
                recovered_duplicate_code="$(curl --silent --show-error --noproxy '*' --http2 \
                    --tlsv1.3 --tls-max 1.3 --max-time 12 \
                    --cacert "$ROOT_CA" --resolve agent.lanveriq.internal:443:127.0.0.1 \
                    --cert "$TMP/pki/agent.crt" --key "$TMP/pki/agent.key" \
                    -H 'Content-Type: application/json' \
                    --data-binary @"$TMP/synthetic-inventory-recovered.json" \
                    -D "$TMP/recovered-duplicate-headers" -o "$TMP/recovered-duplicate.json" \
                    -w '%{http_code}' \
                    "https://agent.lanveriq.internal/api/v1/devices/$DEVICE_ID/inventory")"
                [[ "$recovered_duplicate_code" == 200 ]] &&
                    grep -iq '^cache-control:.*no-store' "$TMP/recovered-duplicate-headers" || {
                    echo "FAIL: recovered revision 2 delayed duplicate not accepted with no-store" >&2
                    exit 1
                }
                python3 - "$TMP/recovered-duplicate.json" "$DEVICE_ID" "$recovered_snapshot" <<'PY'
import json,sys
from pathlib import Path
receipt=json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
assert receipt.get("schema_version")==1
assert receipt.get("device_id")==sys.argv[2]
assert receipt.get("snapshot_id")==sys.argv[3]
assert receipt.get("inventory_revision")==2
assert receipt.get("outcome")=="duplicate"
PY
                [[ "$(docker exec "$DB_CID" psql -U lanveriq -d lanveriq -XAtqc "
                    SELECT concat_ws('|', snapshot_id::text, inventory_revision::text,
                        received_at::text, content_digest)
                    FROM device_inventory_current WHERE device_id='$DEVICE_ID'")" == "$inventory_recovered" ]] || {
                    echo "FAIL: delayed revision 2 duplicate rewrote committed PG18 state" >&2
                    exit 1
                }

                # Deliver exactly the old real Rust revision-1 wire JSON after
                # revision 2. The backend must acknowledge a stale_ignored
                # receipt referencing the CURRENT revision, not the old one.
                stale_code="$(curl --silent --show-error --noproxy '*' --http2 \
                    --tlsv1.3 --tls-max 1.3 --max-time 12 \
                    --cacert "$ROOT_CA" --resolve agent.lanveriq.internal:443:127.0.0.1 \
                    --cert "$TMP/pki/agent.crt" --key "$TMP/pki/agent.key" \
                    -H 'Content-Type: application/json' \
                    --data-binary @"$TMP/synthetic-inventory-request.json" \
                    -D "$TMP/late-stale-headers" -o "$TMP/late-stale.json" \
                    -w '%{http_code}' \
                    "https://agent.lanveriq.internal/api/v1/devices/$DEVICE_ID/inventory")"
                [[ "$stale_code" == 200 ]] &&
                    grep -iq '^cache-control:.*no-store' "$TMP/late-stale-headers" || {
                    echo "FAIL: delayed old revision not handled as no-store stale response" >&2
                    exit 1
                }
                python3 - "$TMP/late-stale.json" "$DEVICE_ID" "$recovered_snapshot" <<'PY'
import json,sys
from pathlib import Path
receipt=json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
assert receipt.get("schema_version")==1
assert receipt.get("device_id")==sys.argv[2]
assert receipt.get("snapshot_id")==sys.argv[3]
assert receipt.get("inventory_revision")==2
assert receipt.get("outcome")=="stale_ignored"
PY
                [[ "$(docker exec "$DB_CID" psql -U lanveriq -d lanveriq -XAtqc "
                    SELECT concat_ws('|', snapshot_id::text, inventory_revision::text,
                        received_at::text, content_digest)
                    FROM device_inventory_current WHERE device_id='$DEVICE_ID'")" == "$inventory_recovered" ]] || {
                    echo "FAIL: late revision 1 rolled back committed PG18 revision 2" >&2
                    exit 1
                }

                # Same revision, conflicting snapshot UUID must be a real
                # fail-closed 409 even after an outage and an Agent restart.
                python3 - "$TMP/synthetic-inventory-recovered.json" \
                    "$TMP/recovered-conflict.json" <<'PY'
import json,sys
from pathlib import Path
doc=json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
assert doc["inventory_revision"]==2
doc["snapshot_id"]="00000000-0000-7000-8000-000000000077"
Path(sys.argv[2]).write_text(json.dumps(doc),encoding="utf-8")
PY
                recovered_conflict_code="$(curl --silent --show-error --noproxy '*' --http2 \
                    --tlsv1.3 --tls-max 1.3 --max-time 12 \
                    --cacert "$ROOT_CA" --resolve agent.lanveriq.internal:443:127.0.0.1 \
                    --cert "$TMP/pki/agent.crt" --key "$TMP/pki/agent.key" \
                    -H 'Content-Type: application/json' \
                    --data-binary @"$TMP/recovered-conflict.json" \
                    -D "$TMP/recovered-conflict-headers" -o "$TMP/recovered-conflict-body" \
                    -w '%{http_code}' \
                    "https://agent.lanveriq.internal/api/v1/devices/$DEVICE_ID/inventory")"
                [[ "$recovered_conflict_code" == 409 && ! -s "$TMP/recovered-conflict-body" ]] &&
                    grep -iq '^cache-control:.*no-store' "$TMP/recovered-conflict-headers" || {
                    echo "FAIL: conflicting recovered revision 2 did not fail closed" >&2
                    exit 1
                }
                [[ "$(docker exec "$DB_CID" psql -U lanveriq -d lanveriq -XAtqc "
                    SELECT concat_ws('|', snapshot_id::text, inventory_revision::text,
                        received_at::text, content_digest)
                    FROM device_inventory_current WHERE device_id='$DEVICE_ID'")" == "$inventory_recovered" ]] || {
                    echo "FAIL: conflicting recovered revision changed PG18 current state" >&2
                    exit 1
                }
                echo "PASS: recovered delayed duplicate / late old revision / conflicting same revision preserve exact PG18 row."

                # All later expiration/revocation probes must compare to the
                # NEW committed revision 2; revision 3 stays pending in SQLite.
                inventory_before="$inventory_recovered"
                echo "PASS: post-outage real Rust revision 2 -> mTLS ACK -> PG18 current; pending revision 3 remains for credential refusal."
            fi
            echo "PASS: real Rust inventory SQLite -> double-mTLS Spring -> PG18 current, strict ACK, duplicate no-change, revision conflict 409 and unregistered-leaf denial."
        fi
        db_latest() {
            docker exec "$DB_CID" psql -U lanveriq -d lanveriq -XAtqc "
                SELECT concat_ws('|', h.agent_status, h.policy_version,
                    h.integrity_degraded, h.received_at, d.last_seen_at,
                    h.queue_count, h.queue_bytes, h.dropped_count, h.collection_errors_json,
                    (SELECT COUNT(*) FROM device_heartbeat_request_ids r
                        WHERE r.device_id=d.id))
                FROM device_heartbeat_latest h
                JOIN devices d ON d.id=h.device_id
                WHERE d.id='$DEVICE_ID'"
        }
        DB_BEFORE="$(db_latest)"
        # Assert typed PostgreSQL columns, not shell-formatted boolean or
        # timestamptz text (psql renders boolean values differently depending
        # on whether the value is cast explicitly).
        expected_heartbeat_count=3
        expected_heartbeat_status=degraded
        expected_heartbeat_integrity=TRUE
        if [[ "$INVENTORY_CHAIN_MODE" == 1 ]]; then
            expected_heartbeat_count=4
            expected_heartbeat_status=running
            expected_heartbeat_integrity=FALSE
        fi
        expected_latest="$(docker exec "$DB_CID" psql -U lanveriq -d lanveriq -XAtqc "
            SELECT COUNT(*) FROM device_heartbeat_latest h
            JOIN devices d ON d.id=h.device_id
            WHERE d.id='$DEVICE_ID'
              AND h.agent_status='$expected_heartbeat_status'
              AND h.policy_version=2
              AND h.integrity_degraded IS $expected_heartbeat_integrity
              AND h.received_at IS NOT NULL
              AND d.last_seen_at IS NOT NULL
              AND (SELECT COUNT(*) FROM device_heartbeat_request_ids r
                   WHERE r.device_id=d.id)=$expected_heartbeat_count")"
        if [[ "$expected_latest" != 1 ]]; then
            # Only fixed synthetic status/counters are eligible for logs.
            state_diagnostic="$(docker exec "$DB_CID" psql -U lanveriq -d lanveriq -XAtqc "
                SELECT concat_ws(',', h.agent_status, h.policy_version,
                    h.integrity_degraded::text,
                    (SELECT COUNT(*) FROM device_heartbeat_request_ids r
                     WHERE r.device_id=d.id))
                FROM device_heartbeat_latest h
                JOIN devices d ON d.id=h.device_id
                WHERE d.id='$DEVICE_ID'")"
            echo "SYNTHETIC PG18 DIAGNOSTIC latest_status,policy,integrity,accepted_ids=$state_diagnostic" >&2
            echo "FAIL: real Rust Agent did not commit the exact expected PG18 heartbeat set" >&2
            exit 1
        fi
        # PF-02: reuse the same live TLS/PG18 fixture and the closed synthetic
        # Plan A checkpoint. The real product binary requires a non-root TTY.
        # Never run on a maintainer host or persist the disposable profile.
        pf02_session() {
            local executable="$ROOT/apps/agent/target/debug/lanveriq-agent"
            if [[ "$1" == eq01-active ]]; then
                [[ "$EQ01_ACTIVE_MODE" == 1 ]] || return 1
                executable="$ROOT/apps/agent/target/release/lanveriq-agent"
                [[ -x "$executable" && "$(stat -c %u "$executable")" == "$(id -u)" ]] || return 1
                printf 'EQ01_ACTIVE_BINARY_SHA256='
                sha256sum "$executable" | cut -d ' ' -f1
                printf 'EQ01_ACTIVE_ENV sha=%s image=%s kernel=%s logical_cpus=%s clk_tck=%s\n' \
                    "$GITHUB_SHA" "${ImageVersion:-unknown}" "$(uname -r)" "$(nproc)" "$(getconf CLK_TCK)"
            fi
            if [[ "$1" == eq01-inflight ]]; then
                [[ "$EQ01_QUEUE_MODE" == 1 ]] || return 1
                executable="$ROOT/apps/agent/target/release/lanveriq-agent"
            elif [[ "$1" == eq01-queue-fill || "$1" == eq01-queue-drain ]]; then
                [[ "$EQ01_QUEUE_MODE" == 1 ]] || return 1
                executable="$ROOT/apps/agent/target/release/examples/linux_batch_a_http_synthetic"
                printf 'EQ01_QUEUE_RESOURCE_BINARY_SHA256='
                sha256sum "$executable" | cut -d ' ' -f1
                printf 'EQ01_QUEUE_RESOURCE_ENV sha=%s image=%s kernel=%s logical_cpus=%s clk_tck=%s\n' \
                    "$GITHUB_SHA" "${ImageVersion:-unknown}" "$(uname -r)" "$(nproc)" "$(getconf CLK_TCK)"
            fi
            [[ -x "$executable" && "$(stat -c %u "$executable")" == "$(id -u)" ]] || return 1
            python3 - "$executable" "$TMP" "$1" "$DB_CID" "$DEVICE_ID" <<'PY'
import json
import os
import pathlib
import pty
import re
import selectors
import signal
import sqlite3
import subprocess
import sys
import time

agent, root, phase, db_cid, device = sys.argv[1:]
root = pathlib.Path(root).resolve(strict=True)
state = root / "pf02-heartbeat.sqlite"
profile = root / "pf02-heartbeat.toml"
assert state.is_file() and state.stat().st_uid == os.getuid()
assert state.stat().st_mode & 0o077 == 0 and state.stat().st_nlink == 1

def snapshot():
    assert all(not pathlib.Path(str(state) + suffix).exists()
               for suffix in ("-wal", "-shm", "-journal"))
    with sqlite3.connect(state.as_uri() + "?mode=ro&immutable=1", uri=True) as db:
        row = db.execute(
            "SELECT device_id,credential_epoch_id,cert_sha256_fingerprint,"
            "ca_sha256,state_json,generation FROM local_development_heartbeat "
            "WHERE singleton=1"
        ).fetchone()
        assert row is not None
        saved = json.loads(row[4])
        assert saved["pending_request_id"] is None and saved["halted"] is None
        assert saved["last_acknowledged_at"] is not None
        return row

def resource_sample(child, started, previous):
    # Sample only the child we launched, not the runner's other processes.
    # Log numeric aggregates only: no PID, paths, keys, commands or payloads.
    assert child.poll() is None
    proc = pathlib.Path("/proc") / str(child.pid)
    stat = (proc / "stat").read_text().rsplit(")", 1)[1].split()
    cpu_ticks = int(stat[11]) + int(stat[12])
    start_ticks = int(stat[19])

    def numbers(path, keys):
        result = {}
        for line in path.read_text().splitlines():
            key, sep, value = line.partition(":")
            if sep and key in keys:
                result[key] = int(value.split()[0])
        assert set(result) == keys
        return result

    mem = numbers(proc / "smaps_rollup", {"Rss", "Pss"})
    status = numbers(proc / "status", {"VmHWM", "Threads"})
    children = 0
    for entry in (proc / "task").glob("*/children"):
        try:
            children += len(entry.read_text().split())
        except FileNotFoundError:
            # A runtime thread may exit between enumeration and sampling.
            continue
    elapsed = time.monotonic() - started
    sample = (elapsed, cpu_ticks, mem["Rss"], mem["Pss"], status["VmHWM"],
              status["Threads"], children, start_ticks)
    if previous:
        assert sample[0] > previous[0] and sample[1] >= previous[1]
        assert sample[7] == previous[7]
    assert min(sample[2:6]) > 0 and children == 0
    return sample

def session(expected, resource_round=None, stop_barrier=None):
    # Only the exact hosted fixture command, never shell interpolation.
    master, slave = pty.openpty()
    try:
        child = subprocess.Popen(
            [agent, "heartbeat-session", "--approve-local-session", "--profile", str(profile)],
            stdin=slave, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        )
    finally:
        os.close(slave)
    try:
        if expected is None:
            output = child.communicate(timeout=80)[0]
            assert child.returncode != 0
            assert b"SESSION_REFUSED_OR_UNCERTAIN" in output
            assert b"ACKNOWLEDGED\n" not in output
            return
        if stop_barrier is not None:
            stop_barrier(child)
            output = child.communicate(timeout=25)[0]
            assert child.returncode == 0 and len(output) <= 65536
            assert output.count(b"ACKNOWLEDGED\n") == 1
            assert re.findall(rb"^ACKNOWLEDGED_COUNT=(\d+)$", output, re.M) == [b"1"]
            assert b"SESSION_END=STOPPED\n" in output
            return
        marker = b"SESSION: foreground only;" if expected == 0 else b"ACKNOWLEDGED\n"
        output = b""
        started = time.monotonic()
        deadline = started + (380 if resource_round is not None else 90)
        samples = []
        next_sample = started

        def sample():
            nonlocal next_sample
            row = resource_sample(child, started, samples[-1] if samples else None)
            samples.append(row)
            print(f"EQ01_ACTIVE_SAMPLE round={resource_round} sample={len(samples)} "
                  f"elapsed={row[0]:.3f} cpu_ticks={row[1]} rss_kib={row[2]} "
                  f"pss_kib={row[3]} hwm_kib={row[4]} threads={row[5]} "
                  f"sampled_children={row[6]}", flush=True)
            next_sample = time.monotonic() + 10

        with selectors.DefaultSelector() as selector:
            selector.register(child.stdout, selectors.EVENT_READ)
            while True:
                now = time.monotonic()
                if resource_round is not None and now >= next_sample:
                    sample()
                    now = time.monotonic()
                enough_acks = output.count(marker) >= max(expected, 1)
                if resource_round is not None:
                    assert output.count(marker) <= expected, "EQ-01 excess ACK"
                    if enough_acks and now - (started + samples[0][0]) >= 300:
                        break
                elif enough_acks:
                    break
                remaining = deadline - now
                assert remaining > 0, "PF-02 session deadline"
                timeout = min(remaining, max(0, next_sample - now)) if resource_round is not None else remaining
                if not selector.select(timeout):
                    assert resource_round is not None, "PF-02 session deadline"
                    continue
                chunk = os.read(child.stdout.fileno(), 4096)
                assert chunk and len(output) + len(chunk) <= 65536, "PF-02 unexpected process exit"
                output += chunk
        if resource_round is not None:
            sample()
        child.send_signal(signal.SIGTERM)
        output += child.communicate(timeout=25)[0]
        assert child.returncode == 0
        assert output.count(b"ACKNOWLEDGED\n") == expected
        assert re.findall(rb"^ACKNOWLEDGED_COUNT=(\d+)$", output, re.M) == [str(expected).encode()]
        assert b"SESSION_END=STOPPED\n" in output
        if resource_round is not None:
            duration = samples[-1][0] - samples[0][0]
            assert duration >= 300 and len(samples) >= 31
            cpu_pct = 100 * (samples[-1][1] - samples[0][1]) / os.sysconf("SC_CLK_TCK") / duration
            print(f"EQ01_ACTIVE_RESULT round={resource_round} seconds={duration:.3f} "
                  f"cpu_one_core_pct={cpu_pct:.6f} max_rss_bytes={max(s[2] for s in samples)*1024} "
                  f"max_pss_bytes={max(s[3] for s in samples)*1024} "
                  f"max_observed_hwm_bytes={max(s[4] for s in samples)*1024} "
                  f"samples={len(samples)} exact_acks={expected} stop=PASS", flush=True)
    finally:
        if child.poll() is None:
            child.terminate()
            try:
                child.wait(timeout=25)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait(timeout=5)
        os.close(master)

# The remaining EQ-01 probes use only the already-authorized disposable
# fixture. This is a single Release example, not installed Agent telemetry.
def queue_resource():
    import resource
    mode = {"eq01-queue-fill": "eq01-events-fill",
            "eq01-queue-drain": "eq01-events-drain"}[phase]
    start_usage = resource.getrusage(resource.RUSAGE_CHILDREN)
    started = time.monotonic()
    child = subprocess.Popen([agent, mode, device], stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT)
    samples = []
    try:
        while child.poll() is None:
            assert time.monotonic() - started < 180, "EQ-01 queue resource deadline"
            try:
                row = resource_sample(child, started, samples[-1] if samples else None)
            except (FileNotFoundError, ProcessLookupError, AssertionError):
                if child.poll() is not None:
                    break
                raise
            samples.append(row)
            print(f"EQ01_QUEUE_RESOURCE_SAMPLE phase={mode} sample={len(samples)} "
                  f"elapsed={row[0]:.6f} cpu_ticks={row[1]} rss_kib={row[2]} "
                  f"pss_kib={row[3]} hwm_kib={row[4]} threads={row[5]} "
                  f"sampled_children={row[6]}", flush=True)
            time.sleep(0.05)
        output = child.communicate(timeout=5)[0]
        duration = time.monotonic() - started
        usage = resource.getrusage(resource.RUSAGE_CHILDREN)
        assert child.returncode == 0 and 0 < len(output) <= 65536
        assert len(samples) >= 2, "EQ-01 missing active queue samples"
        expected = (b"EQ01_QUEUE full=2048 rejected=1 next_sequence=2050 PASS" if mode.endswith("fill")
                    else b"EQ01_QUEUE drained=1949 reopened_empty=PASS")
        assert expected in output
        # Only fixed probe result markers, not raw process output on failure.
        for line in output.decode().splitlines():
            if line.startswith("EQ01_QUEUE "):
                print(line, flush=True)
        cpu = usage.ru_utime + usage.ru_stime - start_usage.ru_utime - start_usage.ru_stime
        assert cpu >= 0 and duration > 0
        print(f"EQ01_QUEUE_RESOURCE_RESULT phase={mode} seconds={duration:.6f} "
              f"cpu_seconds={cpu:.6f} cpu_one_core_pct={100*cpu/duration:.6f} "
              f"max_rss_bytes={max(s[2] for s in samples)*1024} "
              f"max_pss_bytes={max(s[3] for s in samples)*1024} "
              f"max_observed_hwm_bytes={max(s[4] for s in samples)*1024} "
              f"reaped_peak_rss_bytes={usage.ru_maxrss*1024} "
              f"samples={len(samples)} max_threads={max(s[5] for s in samples)} PASS", flush=True)
    finally:
        if child.poll() is None:
            child.kill()
            child.wait(timeout=5)

def inflight_stop(before):
    import uuid
    assert str(uuid.UUID(device)) == "00000000-0000-7000-8000-000000000001"
    psql = ["docker", "exec", "-i", "-e", "PGOPTIONS=-c statement_timeout=2000",
            db_cid, "psql", "-U", "lanveriq", "-d", "lanveriq", "-XqAt",
            "-v", "ON_ERROR_STOP=1"]

    def query(sql):
        result = subprocess.run(psql + ["-c", sql], capture_output=True,
                                text=True, check=True, timeout=4)
        return result.stdout.strip()

    def receipts():
        return set(query("SELECT request_id::text FROM device_heartbeat_request_ids "
                         f"WHERE device_id='{device}' ORDER BY request_id").splitlines())

    assert query("SELECT count(*) FROM pg_stat_activity "
                 "WHERE application_name='lanveriq-eq01-stop-barrier'") == "0"
    prior = receipts()
    blocker = subprocess.Popen(psql, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                               stderr=subprocess.STDOUT)
    released = False
    pending = None

    def release():
        nonlocal released
        if not released:
            blocker.stdin.write(b"ROLLBACK;\n\\q\n")
            blocker.stdin.flush()
            blocker.stdin.close()
            assert blocker.wait(timeout=5) == 0
            released = True

    try:
        blocker.stdin.write(
            b"SET application_name='lanveriq-eq01-stop-barrier';\n"
            b"BEGIN; SET LOCAL lock_timeout='2s'; "
            b"SET LOCAL idle_in_transaction_session_timeout='45s';\n"
            b"LOCK TABLE device_heartbeat_request_ids IN SHARE MODE;\n"
            b"SELECT pg_backend_pid();\n")
        blocker.stdin.flush()
        with selectors.DefaultSelector() as selector:
            selector.register(blocker.stdout, selectors.EVENT_READ)
            assert selector.select(5), "EQ-01 lock acquisition timeout"
            pid = int(blocker.stdout.readline().strip())
        assert pid > 0
        assert query(f"SELECT count(*) FROM pg_locks WHERE pid={pid} AND granted "
                     "AND relation='device_heartbeat_request_ids'::regclass "
                     "AND mode='ShareLock'") == "1"

        def stop_while_blocked(child):
            nonlocal pending
            deadline = time.monotonic() + 38
            sql = ("SELECT count(*) FROM pg_stat_activity "
                   f"WHERE {pid}=ANY(pg_blocking_pids(pid)) "
                   "AND wait_event_type='Lock' "
                   "AND strpos(query,'INSERT INTO device_heartbeat_request_ids')>0")
            while True:
                assert child.poll() is None and blocker.poll() is None
                count = query(sql)
                if count == "1":
                    break
                assert count == "0" and time.monotonic() < deadline, "EQ-01 request barrier absent"
                time.sleep(0.1)
            # Read only the already persisted request ID, without immutable
            # mode (the live writer has a WAL). No ID is printed.
            # A sqlite3 Connection context manager commits/rolls back but
            # does not close. Close the live reader before releasing the
            # blocker so the Agent remains the last WAL connection.
            from contextlib import closing
            with closing(sqlite3.connect(state.as_uri() + "?mode=ro", uri=True, timeout=1)) as db:
                row = db.execute("SELECT state_json,generation FROM local_development_heartbeat "
                                 "WHERE singleton=1").fetchone()
            assert row and row[1] == before[5] + 1
            checkpoint = json.loads(row[0])
            pending = str(uuid.UUID(checkpoint["pending_request_id"]))
            assert pending not in prior and checkpoint["halted"] is None
            assert receipts() == prior
            assert query(sql) == "1", "EQ-01 barrier lost before stop"
            child.send_signal(signal.SIGTERM)
            release()
            print("EQ01_INFLIGHT observed_blocked_insert=1 durable_pending=1 signal=SIGTERM released=1", flush=True)

        session(1, stop_barrier=stop_while_blocked)
        after = snapshot()
        assert pending is not None and after[:4] == before[:4] and after[5] == before[5] + 2
        assert receipts() == prior | {pending}
    finally:
        if blocker.poll() is None:
            try:
                release()
            finally:
                if blocker.poll() is None:
                    blocker.kill()
                    blocker.wait(timeout=5)
        assert query("SELECT count(*) FROM pg_stat_activity "
                     "WHERE application_name='lanveriq-eq01-stop-barrier'") == "0"
    print("EQ01_INFLIGHT exact_receipt=1 generation_delta=2 stop=PASS cleanup=PASS", flush=True)

if phase.startswith("eq01-") and phase != "eq01-active":
    assert os.environ.get("LANVERIQ_SYNTHETIC_EQ01_QUEUE") == "1"
    assert os.environ.get("GITHUB_ACTIONS") == "true"
    assert os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted"
    assert os.environ.get("GITHUB_REF") == "refs/heads/main"
    assert os.getuid() != 0

if phase in ("eq01-queue-fill", "eq01-queue-drain"):
    queue_resource()
    sys.exit(0)

before = snapshot()
if phase == "eq01-inflight":
    inflight_stop(before)
elif phase == "accepted":
    ca = root / "public-caddy-root.crt"
    identity = root / "pf02-heartbeat-identity.pem"
    assert not profile.exists() and not identity.exists()
    identity.write_bytes((root / "pki/agent.crt").read_bytes() + b"\n" +
                         (root / "pki/agent.key").read_bytes())
    identity.chmod(0o600)
    # CA digest is already independently established in this synthetic
    # checkpoint; the runtime must still verify the actual DER against it.
    profile.write_text(
        "schema_version=2\npolicy_version=2\n" +
        "\n".join(f"{name}={json.dumps(str(value))}" for name, value in (
            ("device_id", before[0]), ("state_file", state), ("ca_pem", ca),
            ("approved_ca_sha256", before[3]), ("identity_pem", identity),
        )) + "\n"
    )
    profile.chmod(0o600)
    session(2)
    first = snapshot()
    assert first[:4] == before[:4] and first[5] == before[5] + 4
    # Immediate explicit restart, then cancel during the persisted cadence
    # wait: no new ACK, no durable checkpoint mutation.
    session(0)
    assert snapshot() == first
    session(1)
    resumed = snapshot()
    assert resumed[:4] == first[:4] and resumed[5] == first[5] + 2
    print("PASS: formal Agent TTY CLI continuous ACK, stop, cancelled restart, durable resume.")
elif phase == "eq01-active":
    assert os.environ.get("LANVERIQ_SYNTHETIC_EQ01_ACTIVE") == "1"
    assert os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted"
    assert os.environ.get("GITHUB_REF") == "refs/heads/main"
    assert profile.is_file() and profile.stat().st_uid == os.getuid()
    assert profile.stat().st_mode & 0o077 == 0 and profile.stat().st_nlink == 1
    for round_number in range(1, 4):
        session(11, resource_round=round_number)
        after = snapshot()
        assert after[:4] == before[:4] and after[5] == before[5] + 22
        before = after
        print(f"EQ01_ACTIVE_CHECKPOINT round={round_number} exact_generation_delta=22 PASS", flush=True)
elif phase == "native":
    desktop_tool = pathlib.Path(agent).resolve().parents[3] / "desktop/tools/probe_interaction_smoke.py"
    for scenario in ("stop", "leave"):
        subprocess.run(
            ["/usr/bin/xvfb-run", "-a", "-s", "-screen 0 1280x1024x24 -nolisten tcp",
             "/usr/bin/dbus-run-session", "--", "/usr/bin/python3", str(desktop_tool),
             "live-heartbeat", str(profile), scenario],
            check=True, timeout=110,
        )
        after = snapshot()
        assert after[:4] == before[:4] and after[5] == before[5] + 2
        before = after
    print("PASS: two actual Agent-parent GPUI sessions persist exact ACK and stop without extra writes.")
elif phase == "pressure":
    import hashlib
    import tomllib
    pressure = root / "pf04-pressure.sqlite"
    pressure_profile = root / "pf04-heartbeat.toml"
    assert pressure.is_file() and pressure.stat().st_uid == os.getuid()
    assert pressure.stat().st_mode & 0o077 == 0 and pressure.stat().st_nlink == 1
    assert not pressure_profile.exists()
    source_text = profile.read_text(encoding="utf-8")
    exact = json.dumps(str(state))
    assert source_text.count(exact) == 1
    pressure_text = source_text.replace(exact, json.dumps(str(pressure)))
    assert tomllib.loads(pressure_text)["state_file"] == str(pressure)
    pressure_profile.write_text(pressure_text, encoding="utf-8")
    pressure_profile.chmod(0o600)

    def pressure_digest():
        assert all(not pathlib.Path(str(pressure) + suffix).exists()
                   for suffix in ("-wal", "-shm", "-journal"))
        with sqlite3.connect(pressure.as_uri() + "?mode=ro&immutable=1", uri=True) as db:
            assert db.execute("SELECT count(*) FROM outbox_events").fetchone() == (2048,)
            assert db.execute("SELECT count(*) FROM collection_gaps").fetchone() == (1,)
            return hashlib.sha256("\n".join(db.iterdump()).encode()).digest()

    original_pressure = pressure_digest()
    desktop_tool = pathlib.Path(agent).resolve().parents[3] / "desktop/tools/probe_interaction_smoke.py"
    subprocess.run(
        ["/usr/bin/xvfb-run", "-a", "-s", "-screen 0 1280x1024x24 -nolisten tcp",
         "/usr/bin/dbus-run-session", "--", "/usr/bin/python3", str(desktop_tool),
         "live-heartbeat", str(pressure_profile), "refused"],
        check=True, timeout=110,
    )
    assert pressure_digest() == original_pressure and snapshot() == before
    print("PASS: PF-04 same owner-bound SQLite queue observed by GPUI, no ACK or state change.")
elif phase in ("expired", "revoked"):
    session(None)
    assert snapshot() == before
    print(f"PASS: formal Agent session {phase} refusal preserves exact SQLite checkpoint.")
else:
    raise AssertionError("unknown PF-02 phase")
PY
        }
        if [[ "$PF02_RUNTIME_MODE" == 1 ]]; then
            pf02_session accepted
            [[ "$(docker exec "$DB_CID" psql -U lanveriq -d lanveriq -XAtqc "
                SELECT COUNT(*) FROM device_heartbeat_request_ids WHERE device_id='$DEVICE_ID'")" == "$((expected_heartbeat_count + 3))" ]] || {
                echo "FAIL: formal CLI did not commit exactly three additional heartbeats" >&2
                exit 1
            }
            pf02_session native
            [[ "$(docker exec "$DB_CID" psql -U lanveriq -d lanveriq -XAtqc "
                SELECT COUNT(*) FROM device_heartbeat_request_ids WHERE device_id='$DEVICE_ID'")" == "$((expected_heartbeat_count + 5))" ]] || {
                echo "FAIL: two native sessions did not commit exactly two more heartbeats" >&2
                exit 1
            }
            eq01_receipts=0
            if [[ "$EQ01_ACTIVE_MODE" == 1 ]]; then
                pf02_session eq01-active
                eq01_receipts=33
                [[ "$(docker exec "$DB_CID" psql -U lanveriq -d lanveriq -XAtqc "
                    SELECT COUNT(*) FROM device_heartbeat_request_ids WHERE device_id='$DEVICE_ID'")" == "$((expected_heartbeat_count + 5 + eq01_receipts))" ]] || {
                    echo "FAIL: EQ-01 exact durable receipt count" >&2
                    exit 1
                }
                echo "EQ01_ACTIVE_PG18 exact_count_delta=33 PASS"
            fi
            if [[ "$EQ01_QUEUE_MODE" == 1 ]]; then
                pf02_session eq01-inflight
                eq01_receipts=$((eq01_receipts + 1))
                [[ "$(docker exec "$DB_CID" psql -U lanveriq -d lanveriq -XAtqc "
                    SELECT COUNT(*) FROM device_heartbeat_request_ids WHERE device_id='$DEVICE_ID'")" == "$((expected_heartbeat_count + 5 + eq01_receipts))" ]] || exit 1
            fi
            # One explicit hosted-only pressure report AFTER idle-session proofs.
            # The same copied owner-bound SQLite is used by the native refusal
            # and the scoped browser; no modification of the PF-02 source DB.
            if [[ "$PF03_ASSET_MODE" == 1 ]]; then
                "$RUST_AGENT_HTTP" pf04-pressure "$DEVICE_ID"
                [[ "$(docker exec "$DB_CID" psql -U lanveriq -d lanveriq -XAtqc "
                    SELECT COUNT(*) FROM device_heartbeat_request_ids WHERE device_id='$DEVICE_ID'")" == "$((expected_heartbeat_count + 6 + eq01_receipts))" ]] || {
                    echo "FAIL: PF-04 did not commit exactly one pressure report" >&2
                    exit 1
                }
                DB_BEFORE="$(db_latest)"
                pf02_session pressure
                [[ "$(db_latest)" == "$DB_BEFORE" ]] || {
                    echo "FAIL: GPUI non-idle refusal changed remote receipt" >&2
                    exit 1
                }
            else
                DB_BEFORE="$(db_latest)"
            fi
        fi
        if [[ "$PF08_METRIC_MODE" == 1 ]]; then
            metric_state() {
                docker exec "$DB_CID" psql -U lanveriq -d lanveriq -XAtqc "
                    SELECT concat_ws('|',cpu_usage_percent,memory_used_bytes,
                        uptime_seconds,system_volume_free_bytes,sampled_at,received_at)
                    FROM device_host_metrics_latest WHERE device_id='$DEVICE_ID'"
            }
            METRIC_BEFORE="$(metric_state)"
            [[ "$METRIC_BEFORE" == 17\|4096\|0\|0\|* ]] || {
                echo "FAIL: fixed Rust session metric did not persist" >&2
                exit 1
            }
            echo "PASS: PF-08 actual Rust foreground fixed metric -> PG18; ordinary heartbeat preserves sample."
        fi
        if [[ "$PF08_EVENT_MODE" == 1 ]]; then
            event_state() {
                docker exec "$DB_CID" psql -U lanveriq -d lanveriq -XAtqc "
                    SELECT concat_ws('|',count(*),
                        coalesce(string_agg(concat_ws(':',device_sequence,event_id,
                            source,event_type,content_digest,received_at),',' ORDER BY device_sequence),''))
                    FROM endpoint_events WHERE device_id='$DEVICE_ID'"
            }
            [[ "$(event_state)" == '0|' ]] || {
                echo "FAIL: PF-08 fixture already has event history" >&2
                exit 1
            }
            "$RUST_AGENT_HTTP" pf08-events-stage "$DEVICE_ID"
            stop_caddy
            "$RUST_AGENT_HTTP" pf08-events-offline "$DEVICE_ID"
            [[ "$(event_state)" == '0|' ]] || exit 1
            # Export only this fixed disposable prepared envelope for the
            # independent HTTP revoked/unregistered credential negatives.
            python3 - "$TMP" "$DEVICE_ID" <<'PY'
import json, pathlib, sqlite3, sys
root, device = pathlib.Path(sys.argv[1]), sys.argv[2]
def snapshot(name):
    path = root / name
    assert all(not pathlib.Path(str(path) + s).exists()
               for s in ('-wal', '-shm', '-journal'))
    with sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True) as db:
        batch = db.execute("SELECT batch_id,last_sequence,content_fingerprint FROM upload_batches").fetchone()
        rows = db.execute("SELECT event_id,device_sequence,schema_version,source,event_type,"
                          "policy_version,occurred_at_utc,payload_json FROM outbox_events").fetchall()
    assert batch and batch[1] == 1 and len(rows) == 1
    assert rows[0][1:5] == (1, 1, "agent_transport", "collection_gap")
    return batch, rows
batch, rows = snapshot("pf08-events.sqlite")
assert snapshot("pf08-events-replay.sqlite") == (batch, rows)
assert snapshot("pf08-events-revoked.sqlite") == (batch, rows)
fields = ("event_id", "device_sequence", "schema_version", "source", "event_type",
          "policy_version", "occurred_at", "payload")
event = dict(zip(fields, rows[0]))
event["payload"] = json.loads(event["payload"])
(root / "pf08-event-wire.json").write_text(json.dumps({
    "schema_version": 1, "device_id": device, "batch_id": batch[0], "events": [event]
}))
PY
            start_caddy "$CADDY_REFERENCE"
            assert_bridge_up
            "$RUST_AGENT_HTTP" pf08-events-accepted "$DEVICE_ID"
            EVENT_BEFORE="$(event_state)"
            [[ "$EVENT_BEFORE" == 1\|1:*:agent_transport:collection_gap:* ]] || {
                echo "FAIL: event ACK/replay/conflict did not leave exactly one immutable PG18 row" >&2
                exit 1
            }
            event_post_code() {
                curl --silent --show-error --noproxy '*' --http2 \
                    --tlsv1.3 --tls-max 1.3 --max-time 12 \
                    --cacert "$ROOT_CA" --resolve agent.lanveriq.internal:443:127.0.0.1 \
                    --cert "$TMP/pki/$1.crt" --key "$TMP/pki/$1.key" \
                    -H 'Content-Type: application/json' \
                    --data-binary @"$TMP/pf08-event-wire.json" \
                    -o "$TMP/pf08-event-response" -w '%{http_code}' "$EVENT_URL"
            }
            [[ "$(event_post_code other-agent)" == 403 &&
                ! -s "$TMP/pf08-event-response" && "$(event_state)" == "$EVENT_BEFORE" ]] || {
                echo "FAIL: unregistered leaf event write was not denied" >&2
                exit 1
            }
            echo "PASS: PF-08 exact PG18 event count, replay, conflict and unregistered leaf denial."
            if [[ "$EQ01_QUEUE_MODE" == 1 ]]; then
                eq01_example="$ROOT/apps/agent/target/release/examples/linux_batch_a_http_synthetic"
                [[ -x "$eq01_example" && "$(stat -c %u "$eq01_example")" == "$(id -u)" ]] || exit 1
                pf02_session eq01-queue-fill
                stop_caddy
                "$eq01_example" eq01-events-offline "$DEVICE_ID"
                [[ "$(event_state)" == "$EVENT_BEFORE" ]] || exit 1
                # Export the exact already-prepared first 100 events, not a new
                # batch. All files are disposable, private and never uploaded.
                python3 - "$TMP" "$DEVICE_ID" <<'PY'
import json, pathlib, sqlite3, sys
root, device = pathlib.Path(sys.argv[1]), sys.argv[2]
path = root / "pf08-events.sqlite"
assert all(not pathlib.Path(str(path) + s).exists()
           for s in ("-wal", "-shm", "-journal"))
with sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True) as db:
    batches = db.execute("SELECT batch_id,last_sequence,content_fingerprint FROM upload_batches").fetchall()
    rows = db.execute("SELECT event_id,device_sequence,schema_version,source,event_type,"
                      "policy_version,occurred_at_utc,payload_json FROM outbox_events "
                      "ORDER BY device_sequence").fetchall()
    assert len(batches) == 1 and batches[0][1] == 101
    assert [row[1] for row in rows] == list(range(2, 2050))
    assert len({row[0] for row in rows}) == 2048
    assert all(row[2:5] == (1, "agent_transport", "collection_gap") for row in rows)
    assert db.execute("SELECT next_sequence FROM agent_state WHERE singleton=1").fetchone() == (2050,)
fields = ("event_id", "device_sequence", "schema_version", "source", "event_type",
          "policy_version", "occurred_at", "payload")
events = [dict(zip(fields, row)) for row in rows[:100]]
for event in events:
    event["payload"] = json.loads(event["payload"])
(root / "eq01-event-wire.json").write_text(json.dumps({
    "schema_version": 1, "device_id": device, "batch_id": batches[0][0], "events": events
}))
(root / "eq01-event-ids").write_text("".join(f"{row[1]}:{row[0]}\n" for row in rows))
PY
                eq01_pending_digest="$(sha256sum "$TMP/pf08-events.sqlite" | cut -d ' ' -f1)"
                start_caddy "$CADDY_REFERENCE"
                assert_bridge_up
                # Same explicit ACK-withheld simulation as inventory: curl
                # commits the exact Rust-prepared envelope, Rust never reads
                # its response. This is not a claimed TCP disconnect.
                eq01_code="$(curl --silent --show-error --noproxy '*' --http2 \
                    --tlsv1.3 --tls-max 1.3 --max-time 12 \
                    --cacert "$ROOT_CA" --resolve agent.lanveriq.internal:443:127.0.0.1 \
                    --cert "$TMP/pki/agent.crt" --key "$TMP/pki/agent.key" \
                    -H 'Content-Type: application/json' \
                    --data-binary @"$TMP/eq01-event-wire.json" \
                    -o "$TMP/eq01-event-ack.json" -w '%{http_code}' "$EVENT_URL")"
                [[ "$eq01_code" == 200 ]] || exit 1
                python3 - "$TMP/eq01-event-ack.json" <<'PY'
import json, pathlib, sys, uuid
ack = json.loads(pathlib.Path(sys.argv[1]).read_text())
assert ack["schema_version"] == 1 and uuid.UUID(ack["request_id"]).int != 0
assert len(ack["accepted_sequences"]) == 100
assert sorted(ack["accepted_sequences"]) == list(range(2, 102))
PY
                [[ "$(sha256sum "$TMP/pf08-events.sqlite" | cut -d ' ' -f1)" == "$eq01_pending_digest" ]] || exit 1
                eq01_first_commit="$(event_state)"
                [[ "$eq01_first_commit" == 101\|* ]] || exit 1
                "$eq01_example" eq01-events-first "$DEVICE_ID"
                [[ "$(event_state)" == "$eq01_first_commit" ]] || {
                    echo "FAIL: EQ-01 replay changed committed PG18 event state" >&2
                    exit 1
                }
                echo "EQ01_QUEUE withheld_ack_replay immutable_pg18=PASS"
                # Separate invocation/reopen; no implicit retry or background
                # drain. Continue only after the explicit first-batch check.
                pf02_session eq01-queue-drain
                docker exec "$DB_CID" psql -U lanveriq -d lanveriq -XAtqc "
                    SELECT concat_ws(':',device_sequence,event_id)
                    FROM endpoint_events WHERE device_id='$DEVICE_ID' AND device_sequence>1
                    ORDER BY device_sequence" > "$TMP/eq01-pg-event-ids"
                cmp -s "$TMP/eq01-event-ids" "$TMP/eq01-pg-event-ids" || {
                    echo "FAIL: EQ-01 exact event membership differs" >&2
                    exit 1
                }
                EVENT_BEFORE="$(event_state)"
                [[ "$EVENT_BEFORE" == 2050\|* ]] || exit 1
                echo "EQ01_QUEUE exact_pg18_membership=2049 total=2050 PASS"
            fi
        fi
        # Actual TLS1.3 double-hop CURRENT-epoch read, after Rust activated
        # the exact reviewed certificate and committed the expected heartbeat set.
        epoch_ok="$(curl --silent --show-error --noproxy '*' --http2 \
            --tlsv1.3 --tls-max 1.3 --max-time 12 \
            --cacert "$ROOT_CA" --resolve agent.lanveriq.internal:443:127.0.0.1 \
            --cert "$TMP/pki/agent.crt" --key "$TMP/pki/agent.key" \
            -D "$TMP/epoch-response-headers" -o "$TMP/epoch-ok" -w '%{http_code}' "$EPOCH_URL")"
        [[ "$epoch_ok" == 200 ]] &&
            grep -iq '^cache-control:.*no-store' "$TMP/epoch-response-headers" || {
            echo "FAIL: exact live epoch GET did not produce no-store 200" >&2
            exit 1
        }
        db_epoch="$(docker exec "$DB_CID" psql -U lanveriq -d lanveriq -XAtqc "
            SELECT credential_epoch_id FROM device_credentials
            WHERE device_id='$DEVICE_ID' AND
                  client_cert_sha256_fingerprint='$CLIENT_FP'
                  AND status='active' AND revoked_at IS NULL")"
        python3 - "$TMP/epoch-ok" "$DEVICE_ID" "$CLIENT_FP" "$db_epoch" <<'PY'
import json
import sys
from pathlib import Path
from uuid import UUID
payload = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
assert set(payload) == {
    "schema_version", "device_id", "credential_epoch_id",
    "client_cert_sha256_fingerprint", "server_time"
}
assert payload["schema_version"] == 1
assert payload["device_id"] == sys.argv[2]
assert payload["client_cert_sha256_fingerprint"] == sys.argv[3]
assert payload["credential_epoch_id"] == sys.argv[4]
assert UUID(payload["credential_epoch_id"]).version == 7
assert payload["server_time"].endswith("Z")
PY
        [[ "$(db_latest)" == "$DB_BEFORE" ]] || {
            echo "FAIL: read-only epoch GET modified device heartbeat state" >&2
            exit 1
        }
        epoch_unknown="$(curl --silent --show-error --noproxy '*' --http2 \
            --tlsv1.3 --tls-max 1.3 --max-time 12 \
            --cacert "$ROOT_CA" --resolve agent.lanveriq.internal:443:127.0.0.1 \
            --cert "$TMP/pki/other-agent.crt" --key "$TMP/pki/other-agent.key" \
             -o "$TMP/epoch-unregistered" -w '%{http_code}' "$EPOCH_URL")"
        [[ "$epoch_unknown" == 403 && ! -s "$TMP/epoch-unregistered" ]] || {
            echo "FAIL: unrelated same-CA client retrieved credential epoch" >&2
            exit 1
        }
        # Forged asserted fingerprint MUST be replaced by Caddy's actual
        # verified peer fingerprint, never forwarded as caller authority.
        epoch_header="$(curl --silent --show-error --noproxy '*' --http2 \
            --tlsv1.3 --tls-max 1.3 --max-time 12 \
            --cacert "$ROOT_CA" --resolve agent.lanveriq.internal:443:127.0.0.1 \
            --cert "$TMP/pki/agent.crt" --key "$TMP/pki/agent.key" \
            -H "X-Lanveriq-Verified-Client-Fingerprint: $(printf '%064d' 0)" -o "$TMP/epoch-header" -w '%{http_code}' "$EPOCH_URL")"
        [[ "$epoch_header" == 200 ]] || {
            echo "FAIL: Caddy did not replace forged epoch GET identity header" >&2
            exit 1
        }
        [[ "$(db_latest)" == "$DB_BEFORE" ]] || {
            echo "FAIL: epoch identity negative changed heartbeat state" >&2
            exit 1
        }
        echo "PASS: real mTLS current-credential epoch matches PG18; unregistered leaf denied."
        # Rust deliberately quarantines non-200; independently require the
        # exact 409 status, zero body and no-store from the same real route.
        replay_code="$(curl --silent --show-error --noproxy '*' --http2 \
            --tlsv1.3 --tls-max 1.3 --max-time 12 \
            --cacert "$ROOT_CA" \
            --resolve agent.lanveriq.internal:443:127.0.0.1 \
            --cert "$TMP/pki/agent.crt" --key "$TMP/pki/agent.key" \
            -H 'Content-Type: application/json' \
            --data-binary @"$TMP/first-heartbeat.json" \
            -D "$TMP/replay-headers" -o "$TMP/replay-response" \
            -w '%{http_code}' \
            "https://agent.lanveriq.internal/api/v1/devices/$DEVICE_ID/heartbeats")"
        [[ "$replay_code" == 409 && ! -s "$TMP/replay-response" ]] &&
            grep -iq '^cache-control:.*no-store' "$TMP/replay-headers" || {
            echo "FAIL: real replay did not produce empty no-store HTTP 409" >&2
            exit 1
        }
        [[ "$(db_latest)" == "$DB_BEFORE" ]] || {
            echo "FAIL: replay changed latest heartbeat, last-seen or durable ID count" >&2
            exit 1
        }
        # Different client key signed by the *approved* CA passes TLS but
        # must fail at the real device credential SQL lock (403, no mutation).
        unknown_code="$(curl --silent --show-error --noproxy '*' --http2 \
            --tlsv1.3 --tls-max 1.3 --max-time 12 \
            --cacert "$ROOT_CA" \
            --resolve agent.lanveriq.internal:443:127.0.0.1 \
            --cert "$TMP/pki/other-agent.crt" --key "$TMP/pki/other-agent.key" \
            -H 'Content-Type: application/json' \
            --data-binary @"$TMP/first-heartbeat.json" \
            -o "$TMP/unregistered-response" -w '%{http_code}' \
            "https://agent.lanveriq.internal/api/v1/devices/$DEVICE_ID/heartbeats")"
        [[ "$unknown_code" == 403 && "$(db_latest)" == "$DB_BEFORE" ]] || {
            echo "FAIL: trusted-CA but unregistered client leaf bypassed PG18 identity" >&2
            exit 1
        }
        # PF-05 must observe a genuine commit while the same Agent leaf is
        # still valid. Preserve all previously accepted telemetry values;
        # the new unique receipt is explicitly counted by the late browser.
        if [[ "$PF05_WSS_MODE" == 1 ]]; then
            prepare_browser_trust
            HOME="$BROWSER_HOME" \
                LANVERIQ_SYNTHETIC_CHAIN_DB_CID="$DB_CID" \
                "$LANVERIQ_BROWSER_PYTHON" "$ROOT/tools/verify-synthetic-rust-chain-browser.py" \
                --pf05-commit "$TMP" 3<<< "$SYNTHETIC_PASSWORD"
            DB_BEFORE="$(db_latest)"
        fi
        # Expire the otherwise matching registered leaf; JPA validates
        # clock_timestamp() while holding the canonical credential lock.
        docker exec "$DB_CID" psql -U lanveriq -d lanveriq -Xq -v ON_ERROR_STOP=1 \
            -c "UPDATE device_credentials
                SET issued_at=clock_timestamp() - INTERVAL '2 hours',
                    expires_at=clock_timestamp() - INTERVAL '1 hour'
                WHERE device_id='$DEVICE_ID' AND status='active'" >/dev/null
        epoch_expired="$(curl --silent --show-error --noproxy '*' --http2 \
            --tlsv1.3 --tls-max 1.3 --max-time 12 \
            --cacert "$ROOT_CA" --resolve agent.lanveriq.internal:443:127.0.0.1 \
            --cert "$TMP/pki/agent.crt" --key "$TMP/pki/agent.key" \
             -o "$TMP/epoch-expired" -w '%{http_code}' "$EPOCH_URL")"
        [[ "$epoch_expired" == 403 && ! -s "$TMP/epoch-expired" ]] || {
            echo "FAIL: expired client read server credential epoch" >&2
            exit 1
        }
        if [[ "$PF08_EVENT_MODE" == 1 ]]; then
            [[ "$(event_post_code agent)" == 403 &&
                ! -s "$TMP/pf08-event-response" && "$(event_state)" == "$EVENT_BEFORE" ]] || {
                echo "FAIL: expired credential accepted event POST" >&2
                exit 1
            }
        fi
        if [[ "$PF02_RUNTIME_MODE" == 1 ]]; then pf02_session expired; fi
        "$RUST_AGENT_HTTP" expired "$DEVICE_ID" || {
            echo "FAIL: expired client credential accepted a heartbeat" >&2
            exit 1
        }
        [[ "$(db_latest)" == "$DB_BEFORE" ]] || {
            echo "FAIL: expired credential changed committed PG18 state" >&2
            exit 1
        }
        docker exec "$DB_CID" psql -U lanveriq -d lanveriq -Xq -v ON_ERROR_STOP=1 \
            -c "UPDATE device_credentials
                SET issued_at=clock_timestamp() - INTERVAL '1 hour',
                    expires_at=clock_timestamp() + INTERVAL '1 hour',
                    status='revoked', revoked_at=clock_timestamp()
                WHERE device_id='$DEVICE_ID'" >/dev/null
        epoch_revoked="$(curl --silent --show-error --noproxy '*' --http2 \
            --tlsv1.3 --tls-max 1.3 --max-time 12 \
            --cacert "$ROOT_CA" --resolve agent.lanveriq.internal:443:127.0.0.1 \
            --cert "$TMP/pki/agent.crt" --key "$TMP/pki/agent.key" \
             -o "$TMP/epoch-revoked" -w '%{http_code}' "$EPOCH_URL")"
        [[ "$epoch_revoked" == 403 && ! -s "$TMP/epoch-revoked" ]] || {
            echo "FAIL: revoked client read server credential epoch" >&2
            exit 1
        }
        if [[ "$PF08_EVENT_MODE" == 1 ]]; then
            "$RUST_AGENT_HTTP" pf08-events-revoked "$DEVICE_ID"
            [[ "$(event_post_code agent)" == 403 &&
                ! -s "$TMP/pf08-event-response" && "$(event_state)" == "$EVENT_BEFORE" ]] || {
                echo "FAIL: revoked credential accepted event POST or changed event row" >&2
                exit 1
            }
            echo "PASS: PF-08 expired/revoked event POST denied and exact pending batch retained."
        fi
        if [[ "$PF02_RUNTIME_MODE" == 1 ]]; then pf02_session revoked; fi
        "$RUST_AGENT_HTTP" revoked "$DEVICE_ID" || {
            echo "FAIL: revoked client credential accepted a heartbeat" >&2
            exit 1
        }
        [[ "$(db_latest)" == "$DB_BEFORE" ]] || {
            echo "FAIL: revoked credential changed committed PG18 state" >&2
            exit 1
        }
        if [[ "$LINUX_SAMPLE_MODE" == 1 ]]; then
            [[ "$(docker exec "$DB_CID" psql -U lanveriq -d lanveriq -XAtqc "
                SELECT concat_ws('|', snapshot_id::text, inventory_revision::text,
                    received_at::text, content_digest)
                FROM device_inventory_current WHERE device_id='$DEVICE_ID'")" == "$inventory_before" ]] || {
                echo "FAIL: inventory changed after expired/revoked identity was refused" >&2
                exit 1
            }
            echo "PASS: actual inventory expired/revoked certificate POST denied; exact pending SQLite revision retained after restart."
        fi
        if [[ "$PF08_METRIC_MODE" == 1 ]]; then
            [[ "$(metric_state)" == "$METRIC_BEFORE" ]] || {
                echo "FAIL: plain/replay/denied heartbeats mutated the metric sample" >&2
                exit 1
            }
        fi
        echo "PASS: one real Rust Reqwest TLS1.3 Agent->Caddy->Tomcat->PG18 activation/heartbeat/strict ACK chain, 409 replay and three credential negatives."
    else
        echo "NOT PROVEN: enabled Agent controller/revocation or live OS."
    fi
    if [[ "$CONSOLE_MODE" == 1 ]]; then
        # Diagnose the actual first-request 403 without exposing headers,
        # cookies, SQL, credentials or exception messages. Use the dedicated
        # Caddy->Tomcat client TLS certificate, never an open HTTP connector.
        # Compare HTTP/1.1 vs HTTP/2 on the SAME authenticated backend first,
        # then the separate Caddy-edge verifier below. Preserve the 401 gate.
        direct_console_status() {
            local protocol="$1"
            curl --silent --show-error --noproxy '*' --max-time 10 \
                "$protocol" --cacert "$TMP/pki/backend-ca.crt" \
                --resolve "$HOST_RESOLVE" \
                --cert "$TMP/pki/proxy.crt" --key "$TMP/pki/proxy.key" \
                -H 'Host: console.lanveriq.internal:443' \
                -o "$TMP/console-direct-status-body" -w '%{http_code} %{http_version}' \
                "$URL/api/v1/auth/session"
        }
        direct_h1="$(direct_console_status --http1.1)" || {
            echo "FAIL: direct Tomcat synthetic console HTTP/1.1 TLS request" >&2
            exit 1
        }
        direct_h2="$(direct_console_status --http2)" || {
            echo "FAIL: direct Tomcat synthetic console HTTP/2 TLS request" >&2
            exit 1
        }
        direct_h1_protocol="${direct_h1##* }"
        direct_h2_protocol="${direct_h2##* }"
        direct_h1="${direct_h1%% *}"
        direct_h2="${direct_h2%% *}"
        echo "SYNTHETIC CONSOLE DIAGNOSTIC: trusted direct Tomcat h1=$direct_h1, h2=$direct_h2 (expected 401/401)."
        # Inspect both endpoints even when the direct backend rejects:
        # otherwise we lose the H1/H2/Host differential evidence again.
        # Differential check at Caddy's public Console virtual host. A
        # double-mTLS Agent health 200 alone does not exercise Console Host
        # forwarding. Compare edge H1/H2 independently against the direct
        # Tomcat H1/H2 status codes above; never capture response body in logs.
        edge_console_status() {
            local protocol="$1"
            curl --silent --show-error --noproxy '*' --max-time 10 \
                "$protocol" --cacert "$ROOT_CA" \
                --resolve console.lanveriq.internal:443:127.0.0.1 \
                -o "$TMP/console-edge-status-body" -w '%{http_code} %{http_version}' \
                "https://console.lanveriq.internal/api/v1/auth/session"
        }
        edge_h1="$(edge_console_status --http1.1)" || {
            echo "FAIL: Caddy Console HTTP/1.1 TLS request failed" >&2
            exit 1
        }
        edge_h2="$(edge_console_status --http2)" || {
            echo "FAIL: Caddy Console HTTP/2 TLS request failed" >&2
            exit 1
        }
        edge_h1_protocol="${edge_h1##* }"
        edge_h2_protocol="${edge_h2##* }"
        edge_h1="${edge_h1%% *}"
        edge_h2="${edge_h2%% *}"
        [[ "$direct_h1_protocol" == 1.1 && "$direct_h2_protocol" == 2 &&
           "$edge_h1_protocol" == 1.1 && "$edge_h2_protocol" == 2 ]] || {
            echo "FAIL: Console protocol differential did not negotiate the requested HTTP/1.1 and HTTP/2; no fallback accepted." >&2
            exit 1
        }
        echo "SYNTHETIC CONSOLE DIAGNOSTIC: Caddy edge h1=$edge_h1, h2=$edge_h2 (expected 401/401)."
        # The real Spring log never leaves this disposable runner. Publish
        # only fixed booleans from its DEBUG-only guard/chain decisions,
        # never raw URL, Host, Origin, cookies, credentials or exceptions.
        python3 - "$TMP/spring.log" <<'PY'
from pathlib import Path
import re
import sys

log = Path(sys.argv[1]).read_text(encoding="utf-8", errors="replace")
results = re.findall(
    r"LANVERIQ_CONSOLE_GUARD_RESULT host=(true|false) origin=(true|false)"
    r" fetch=(true|false) allowed=(true|false)", log
)
print("SYNTHETIC CONSOLE FILTER DIAGNOSTIC: "
      f"guard_seen={len(results) > 0}, "
      f"host_rejected={any(row[0] == 'false' for row in results)}, "
      f"origin_rejected={any(row[1] == 'false' for row in results)}, "
      f"fetch_rejected={any(row[2] == 'false' for row in results)}, "
      f"guard_allowed={any(row[3] == 'true' for row in results)}.")
chain_lines = [
    line for line in log.splitlines()
    if "Will secure" in line and "DefaultSecurityFilterChain" in line
]
print("SYNTHETIC CONSOLE CHAIN DIAGNOSTIC: "
      f"security_chains_seen={len(chain_lines) > 0}, "
      f"console_matcher_seen={any('/api/v1/auth' in line for line in chain_lines)}.")
details = re.findall(
    r"LANVERIQ_CONSOLE_HOST_DETAIL h2=(true|false) one_host=(true|false)"
    r" header_ok=(true|false) authority_ok=(true|false) port443=(true|false)"
    r" secure=(true|false) https=(true|false)", log
)
print("SYNTHETIC CONSOLE HOST DIAGNOSTIC: "
      f"observed={len(details) > 0}, "
      f"http1_missing_or_multiple_host={any(row[0] == 'false' and row[1] == 'false' for row in details)}, "
      f"http1_header_mismatch={any(row[0] == 'false' and row[2] == 'false' for row in details)}, "
      f"http2_no_ordinary_host={any(row[0] == 'true' and row[1] == 'false' for row in details)}, "
      f"http2_explicit_host_mismatch={any(row[0] == 'true' and row[1] == 'true' and row[2] == 'false' for row in details)}, "
      f"http2_authority_mismatch={any(row[0] == 'true' and row[3] == 'false' for row in details)}, "
      f"http2_wrong_public_port={any(row[0] == 'true' and row[4] == 'false' for row in details)}, "
      f"http2_insecure={any(row[0] == 'true' and (row[5] == 'false' or row[6] == 'false') for row in details)}.")
PY
        if [[ "$direct_h1" != 401 || "$direct_h2" != 401 || "$edge_h1" != 401 || "$edge_h2" != 401 ]]; then
            echo "FAIL: isolated Console session gate denied a trusted anonymous request; inspect H1/H2 direct/edge status codes above." >&2
            exit 1
        fi
        # Keep even disposable credentials out of the process argv and
        # environment. FD 3 is a one-shot private stdin channel to the
        # verifier, not an exposed CLI option or runner log.
        if [[ "$CHAIN_READ_MODE" == 1 ]]; then
            bash "$ROOT/tools/verify-synthetic-console-session.sh" \
                "$ROOT_CA" "$TMP" "$DB_CID" "$SYNTHETIC_LOGIN" "$DEVICE_ID" \
                3<<< "$SYNTHETIC_PASSWORD"
        else
            bash "$ROOT/tools/verify-synthetic-console-session.sh" \
                "$ROOT_CA" "$TMP" "$DB_CID" "$SYNTHETIC_LOGIN" \
                3<<< "$SYNTHETIC_PASSWORD"
        fi
        if [[ "$BROWSER_MODE" == 1 ]]; then
            prepare_browser_trust
            if [[ "$CHAIN_UI_MODE" == 1 ]]; then
                # Full-chain browser mode cannot borrow the separate seeded
                # multi-admin fixture: it must render THIS Rust/PG18 device.
                HOME="$BROWSER_HOME" \
                    LANVERIQ_SYNTHETIC_CADDY_BRIDGE="$BRIDGE_MODE" \
                    LANVERIQ_SYNTHETIC_LINUX_CSR="$LINUX_CSR_MODE" \
                    LANVERIQ_SYNTHETIC_AGENT_BUSINESS_LOOP="$BUSINESS_MODE" \
                    LANVERIQ_SYNTHETIC_CONSOLE_SESSION="$CONSOLE_MODE" \
                    LANVERIQ_SYNTHETIC_CHAIN_READ="$CHAIN_READ_MODE" \
                    LANVERIQ_SYNTHETIC_CHAIN_UI="$CHAIN_UI_MODE" \
                    LANVERIQ_SYNTHETIC_INVENTORY_CHAIN="$INVENTORY_CHAIN_MODE" \
                    LANVERIQ_SYNTHETIC_LINUX_READONLY_SAMPLE="$LINUX_SAMPLE_MODE" \
                    LANVERIQ_SYNTHETIC_INVENTORY_BODY_FILE="${LANVERIQ_SYNTHETIC_INVENTORY_BODY_FILE:-}" \
                    LANVERIQ_SYNTHETIC_INVENTORY_RECOVERED_BODY_FILE="${LANVERIQ_SYNTHETIC_INVENTORY_RECOVERED_BODY_FILE:-}" \
                    LANVERIQ_SYNTHETIC_BROWSER_PROBE="$BROWSER_MODE" \
                    LANVERIQ_SYNTHETIC_NEXTJS_PROBE="$NEXTJS_MODE" \
                    LANVERIQ_SYNTHETIC_AUTH_UI_PROBE="$AUTH_UI_MODE" \
                    LANVERIQ_SYNTHETIC_MULTI_ADMIN_PROBE="$MULTI_ADMIN_MODE" \
                    LANVERIQ_SYNTHETIC_CHAIN_DB_CID="$DB_CID" \
                    "$LANVERIQ_BROWSER_PYTHON" \
                    "$ROOT/tools/verify-synthetic-rust-chain-browser.py" \
                    3<<< "$SYNTHETIC_PASSWORD"
            else
                HOME="$BROWSER_HOME" \
                    LANVERIQ_SYNTHETIC_AUTH_UI_PROBE="$AUTH_UI_MODE" \
                    LANVERIQ_SYNTHETIC_MULTI_ADMIN_PROBE="$MULTI_ADMIN_MODE" \
                    LANVERIQ_SYNTHETIC_MULTI_ADMIN_DB_CID="${DB_CID}" \
                    "$LANVERIQ_BROWSER_PYTHON" \
                    "$ROOT/tools/verify-synthetic-console-browser.py" \
                    3<<< "$SYNTHETIC_PASSWORD"
            fi
        fi
        # Ordinary single-device/browser/restore evidence is already complete.
        # EQ02 mixed grants are confined to new isolated users/groups after
        # ordinary archive creation. Never add to the original Console scope.
        if [[ "$EQ02_HTTP_MODE" == 1 || "$EQ02_RUST_MODE" == 1 ]]; then
            (
                export -f make_leaf
                export TMP
                HOME="$BROWSER_HOME" timeout --signal=TERM --kill-after=5s 1495s bash -Eeuo pipefail -c '
                    umask 077
                    test ! -e "$TMP/eq02-identities"
                    for i in $(seq 1 32); do
                        device="$(cat /proc/sys/kernel/random/uuid)"
                        name="eq02-$i"
                        make_leaf "$name" approved-client-ca clientAuth "URI:urn:uuid:$device"
                        printf "%s %s\n" "$name" "$device" >> "$TMP/eq02-identities"
                    done
                    exec "$1" "$2" --eq02-http "$TMP" "$3" "$4"
                ' _ "$LANVERIQ_BROWSER_PYTHON" "$ROOT/tools/verify-synthetic-rust-chain-browser.py" \
                    "$DB_CID" "$APP_PID" 3<<< "$SYNTHETIC_PASSWORD"
            )
        fi
        if [[ "$EQ02_QUEUE_MODE" == 1 ]]; then
            # The parent shell owns CADDY_CID and the existing cleanup trap.
            # One monotonic extra-stage deadline includes leaf setup, both
            # Caddy transitions, worker phases and exact PG18 comparison.
            queue_deadline=$((SECONDS + 1490))
            (
                export -f make_leaf
                export TMP
                timeout --signal=TERM --kill-after=5s 120s bash -Eeuo pipefail -c '
                    umask 077
                    test ! -e "$TMP/eq02-identities"
                    for i in $(seq 1 32); do
                        device="$(cat /proc/sys/kernel/random/uuid)"
                        name="eq02-$i"
                        make_leaf "$name" approved-client-ca clientAuth "URI:urn:uuid:$device"
                        printf "%s %s\n" "$name" "$device" >> "$TMP/eq02-identities"
                    done
                '
            )
            run_eq02_queue_phase() {
                local remaining=$((queue_deadline - SECONDS))
                [[ "$remaining" -gt 0 ]] || {
                    echo "FAIL: EQ-02 queue shared time budget exhausted" >&2
                    return 1
                }
                HOME="$BROWSER_HOME" timeout --signal=TERM --kill-after=5s "${remaining}s" \
                    "$LANVERIQ_BROWSER_PYTHON" "$ROOT/tools/verify-synthetic-rust-chain-browser.py" \
                    --eq02-queue "$TMP" "$DB_CID" "$APP_PID" "$1"
            }
            run_eq02_queue_phase fill
            [[ $((queue_deadline - SECONDS)) -gt 60 ]] || exit 1
            stop_caddy
            if (echo > /dev/tcp/127.0.0.1/443) >/dev/null 2>&1; then
                echo "FAIL: EQ-02 queue requires actual loopback edge outage" >&2
                exit 1
            fi
            echo "EQ02_QUEUE_EDGE stopped=PASS"
            run_eq02_queue_phase offline
            [[ $((queue_deadline - SECONDS)) -gt 60 ]] || exit 1
            start_caddy "$CADDY_REFERENCE"
            assert_bridge_up
            echo "EQ02_QUEUE_EDGE restored=PASS"
            run_eq02_queue_phase drain
            [[ "$SECONDS" -le "$queue_deadline" ]] || exit 1
            echo "EQ02_QUEUE shared_budget=PASS"
        fi
        unset SYNTHETIC_PASSWORD
    fi
fi

echo "MANUAL SYNTHETIC PASS: real Spring/Tomcat mTLS, PG18 Flyway startup, default deny."
if [[ "$BUSINESS_MODE" == 1 ]]; then
    echo "PASS: synthetic Rust HTTPS request, exact Spring ACK and PG18 persistence/replay/revocation."
    if [[ "$CHAIN_READ_MODE" == 1 ]]; then
        echo "PASS: same disposable Rust device -> PG18 commit -> real scoped Spring HTTP read, no unscoped row."
        if [[ "$CHAIN_UI_MODE" == 1 ]]; then
            echo "PASS: same source device was rendered in real Next.js/Chromium with Spring group-scoped session."
            if [[ "$INVENTORY_CHAIN_MODE" == 1 ]]; then
                if [[ "$LINUX_SAMPLE_MODE" == 1 ]]; then
                    echo "PASS: real disposable Linux OS/CPU/RAM, disconnected revision 2, restored exact mTLS ACK/PG18 current and authorized Next.js Chromium refresh."
                else
                    echo "PASS: synthetic Rust inventory snapshot persisted in PG18 and appeared in authorized Next.js Chromium device row."
                fi
            fi
            echo "NOT PROVEN: production Next.js login, authorized Pop!_OS installed service, real data or release keys."
        else
            echo "NOT PROVEN: Next.js/Chromium rendering, authorized Pop!_OS service, production CA or real device."
        fi
    else
        echo "NOT PROVEN: authorized Pop!_OS installed service, production CA, retention epoch or live device."
    fi
elif [[ "$BRIDGE_MODE" == 0 ]]; then
    echo "NOT PROVEN: real Caddy-to-Tomcat handshake, Agent business route or live device."
else
    echo "NOT PROVEN: enabled Agent business request/ACK, credential revocation or live device."
fi
