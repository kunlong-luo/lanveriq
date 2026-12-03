#!/usr/bin/env bash
# Manual, read-only localhost Spring Boot smoke probe.
# Does NOT query PostgreSQL directly or modify any data/services.
# Default port matches application.yml; pass 18081 when configured explicitly.
set -euo pipefail

die() {
  printf 'FAIL: %s\n' "$*" >&2
  exit 1
}

port="${1:-8080}"
[[ "$#" -le 1 && "$port" =~ ^[0-9]{1,5}$ ]] ||
  die 'Usage: bash apps/server/tools/verify-local-server.sh [8080|18081|other-local-port]'
(( 10#$port >= 1024 && 10#$port <= 65535 )) ||
  die 'Port must be an unprivileged TCP port in range 1024..65535.'
command -v curl >/dev/null || die 'curl is required.'
command -v python3 >/dev/null || die 'python3 is required.'
# No inherited curlrc, proxy, redirects or alternate protocols. Never print bodies.
umask 077
probe() {
  curl --disable --noproxy '*' --proto '=http' --silent --show-error \
    --max-time 5 --max-filesize 65536 "$@"
}

tmp="$(mktemp -d)" || die 'Failed to create a private temporary directory.'
chmod 700 "$tmp"
trap 'rm -rf "$tmp"' EXIT

base="http://127.0.0.1:${port}"
echo "Checking local-only Spring Boot at ${base} (no writes)..."
health_meta="$(probe --output "$tmp/health.json" --write-out '%{http_code}\n%{content_type}' \
  "${base}/actuator/health")" ||
  die "Cannot connect to ${base}; keep the IDEA Java process running and verify its actual port."
health_code="${health_meta%%
  die "Health endpoint returned HTTP ${health_code}, expected 200."

python3 - "$tmp/health.json" "$health_type" <<'PY' || die 'Health response was not a private JSON object with status UP and no details.'
import json
from pathlib import Path
import sys

def unique_fields(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate field")
        result[key] = value
    return result

try:
    media = sys.argv[2].split(";", 1)[0].strip().lower()
    if media not in {"application/json", "application/vnd.spring-boot.actuator.v3+json",
                     "application/vnd.spring-boot.actuator.v2+json"}:
        sys.exit(1)
    body = Path(sys.argv[1]).read_bytes()
    if len(body) > 65536:
        sys.exit(1)
    payload = json.loads(body.decode("utf-8"), object_pairs_hook=unique_fields)
    if (not isinstance(payload, dict) or payload.get("status") != "UP"
            or not set(payload) <= {"status", "groups"}):
        sys.exit(1)
    groups = payload.get("groups", [])
    if (not isinstance(groups, list)
            or not all(isinstance(g, str) and g in {"liveness", "readiness"} for g in groups)
            or len(groups) != len(set(groups))):
        sys.exit(1)
except (ValueError, OSError, UnicodeError, RecursionError):
    sys.exit(1)
PY

# No redirects are followed. The default-deny business route must not leak
# device records even if a future controller or a default security rule changes.
device_code="$(probe \
  --output "$tmp/device-response" --write-out '%{http_code}' \
  "${base}/api/v1/devices")" ||
  die 'Could not query the default-denied device endpoint.'
[[ "$device_code" == '403' ]] ||
  die "Default-deny device endpoint returned HTTP ${device_code}, expected 403."

echo 'PASS: health HTTP 200/UP; unauthenticated device listing HTTP 403.'
echo 'Flyway/PostgreSQL acceptance still requires the independent isolated PG18 Testcontainers suite.'
\n'*}"
health_type="${health_meta#*
  die "Health endpoint returned HTTP ${health_code}, expected 200."

python3 - "$tmp/health.json" "$health_type" <<'PY' || die 'Health response was not a private JSON object with status UP and no details.'
import json
from pathlib import Path
import sys

def unique_fields(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate field")
        result[key] = value
    return result

try:
    media = sys.argv[2].split(";", 1)[0].strip().lower()
    if media not in {"application/json", "application/vnd.spring-boot.actuator.v3+json",
                     "application/vnd.spring-boot.actuator.v2+json"}:
        sys.exit(1)
    body = Path(sys.argv[1]).read_bytes()
    if len(body) > 65536:
        sys.exit(1)
    payload = json.loads(body.decode("utf-8"), object_pairs_hook=unique_fields)
    if (not isinstance(payload, dict) or payload.get("status") != "UP"
            or not set(payload) <= {"status", "groups"}):
        sys.exit(1)
    groups = payload.get("groups", [])
    if (not isinstance(groups, list)
            or not all(isinstance(g, str) and g in {"liveness", "readiness"} for g in groups)
            or len(groups) != len(set(groups))):
        sys.exit(1)
except (ValueError, OSError, UnicodeError, RecursionError):
    sys.exit(1)
PY

# No redirects are followed. The default-deny business route must not leak
# device records even if a future controller or a default security rule changes.
device_code="$(probe \
  --output "$tmp/device-response" --write-out '%{http_code}' \
  "${base}/api/v1/devices")" ||
  die 'Could not query the default-denied device endpoint.'
[[ "$device_code" == '403' ]] ||
  die "Default-deny device endpoint returned HTTP ${device_code}, expected 403."

echo 'PASS: health HTTP 200/UP; unauthenticated device listing HTTP 403.'
echo 'Flyway/PostgreSQL acceptance still requires the independent isolated PG18 Testcontainers suite.'
\n'}"
[[ "$health_code" == '200' ]] ||
  die "Health endpoint returned HTTP ${health_code}, expected 200."

python3 - "$tmp/health.json" "$health_type" <<'PY' || die 'Health response was not a private JSON object with status UP and no details.'
import json
from pathlib import Path
import sys

def unique_fields(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate field")
        result[key] = value
    return result

try:
    media = sys.argv[2].split(";", 1)[0].strip().lower()
    if media not in {"application/json", "application/vnd.spring-boot.actuator.v3+json",
                     "application/vnd.spring-boot.actuator.v2+json"}:
        sys.exit(1)
    body = Path(sys.argv[1]).read_bytes()
    if len(body) > 65536:
        sys.exit(1)
    payload = json.loads(body.decode("utf-8"), object_pairs_hook=unique_fields)
    if (not isinstance(payload, dict) or payload.get("status") != "UP"
            or not set(payload) <= {"status", "groups"}):
        sys.exit(1)
    groups = payload.get("groups", [])
    if (not isinstance(groups, list)
            or not all(isinstance(g, str) and g in {"liveness", "readiness"} for g in groups)
            or len(groups) != len(set(groups))):
        sys.exit(1)
except (ValueError, OSError, UnicodeError, RecursionError):
    sys.exit(1)
PY

# No redirects are followed. The default-deny business route must not leak
# device records even if a future controller or a default security rule changes.
device_code="$(probe \
  --output "$tmp/device-response" --write-out '%{http_code}' \
  "${base}/api/v1/devices")" ||
  die 'Could not query the default-denied device endpoint.'
[[ "$device_code" == '403' ]] ||
  die "Default-deny device endpoint returned HTTP ${device_code}, expected 403."

echo 'PASS: health HTTP 200/UP; unauthenticated device listing HTTP 403.'
echo 'Flyway/PostgreSQL acceptance still requires the independent isolated PG18 Testcontainers suite.'
