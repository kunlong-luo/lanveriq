#!/usr/bin/env bash
# CI-only cross-runner PG18 recovery. GitHub artifact transport is SAME-ADMIN.
# This never authorizes production restore, independent WORM or RPO/RTO.
set -Eeuo pipefail
umask 077
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
if [[ $# -ne 1 || "$GITHUB_ACTIONS" != true || "$RUNNER_OS" != Linux ||
      "$LANVERIQ_SYNTHETIC_CROSS_RUNNER_RECOVERY" != 1 ||
      "$1" != "$RUNNER_TEMP/lanveriq-g08-received" ]]; then
    echo "FAIL: separate-runner restore requires disposable CI scope" >&2
    exit 1
fi
dir="$1"
[[ -d "$dir" && ! -L "$dir" ]] || {
    echo "FAIL: disposable handoff directory missing or linked" >&2
    exit 1
}
[[ "$(find "$dir" -mindepth 1 -maxdepth 1 -print | wc -l)" -eq 7 ]] || {
    echo "FAIL: CI handoff contains extra or missing files" >&2
    exit 1
}
for name in synthetic-pg18-recovery.dump synthetic-pg18-recovery.evidence.json \
            source-fingerprint.sha256 source-commit.txt source-run.txt source-host.txt source-boot-id.sha256; do
    file="$dir/$name"
    [[ -f "$file" && ! -L "$file" && "$(stat -c %h "$file")" == 1 ]] || {
        echo "FAIL: missing, linked or multiply-linked CI handoff file" >&2
        exit 1
    }
    chmod 600 "$file"
done
source_sha="$(cat "$dir/source-commit.txt")"
source_run="$(cat "$dir/source-run.txt")"
source_host="$(cat "$dir/source-host.txt")"
source_boot_digest="$(cat "$dir/source-boot-id.sha256")"
expected="$(cat "$dir/source-fingerprint.sha256")"
# Keep source/run binding and require distinct kernel boot identity. Report only the failing field, never
# its value (including host identifiers or archive/row digests).
[[ "$source_sha" =~ ^[a-f0-9]{40}$ && "$source_sha" == "$GITHUB_SHA" ]] || {
    echo "FAIL: source commit binding mismatch" >&2
    exit 1
}
[[ "$source_run" =~ ^[0-9]+$ && "$source_run" == "$GITHUB_RUN_ID" ]] || {
    echo "FAIL: source workflow run binding mismatch" >&2
    exit 1
}
receiver_host="$(hostname)"
[[ -n "$source_host" && -n "$receiver_host" ]] || {
    echo "FAIL: source/receiver hostname metadata missing" >&2
    exit 1
}
# Hostnames may be reused across disposable runner instances. A distinct
# kernel boot ID is required even when hostnames differ. This is not
# independent physical-host attestation or custody.
receiver_boot_id="$(cat /proc/sys/kernel/random/boot_id)"
[[ "$receiver_boot_id" =~ ^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$ &&
   "$source_boot_digest" =~ ^[a-f0-9]{64}$ ]] || {
    echo "FAIL: source/receiver boot identity format mismatch" >&2
    exit 1
}
receiver_boot_digest="$(printf '%s' "$receiver_boot_id" | sha256sum | awk '{print $1}')"
[[ "$source_boot_digest" != "$receiver_boot_digest" ]] || {
    echo "FAIL: source/receiver boot identity separation mismatch" >&2
    exit 1
}
[[ "$expected" =~ ^[a-f0-9]{64}$ ]] || {
    echo "FAIL: source row fingerprint format mismatch" >&2
    exit 1
}
python3 "$ROOT/tools/pg_backup_evidence.py" verify \
    "$dir/synthetic-pg18-recovery.dump" \
    "$dir/synthetic-pg18-recovery.evidence.json"

tmp="$(mktemp -d)"
cid=""
db_volume=""
# BEGIN PF08_RECEIVER_CLEANUP_CONTRACT
cleanup() {
    local failed=0 rows
    if [[ -n "$cid" ]]; then
        if [[ "$cid" =~ ^[0-9a-f]{64}$ ]]; then
            if rows="$(timeout 15 docker container ls --all --no-trunc --filter "id=$cid" --format '{{.ID}}')"; then
                if [[ -n "$rows" ]]; then
                    if [[ "$rows" == "$cid" ]]; then
                        timeout 30 docker container rm --force --volumes "$cid" >/dev/null 2>&1 || failed=1
                    else
                        failed=1
                    fi
                fi
                rows="$(timeout 15 docker container ls --all --no-trunc --filter "id=$cid" --format '{{.ID}}')" || failed=1
                [[ -z "$rows" ]] || failed=1
            else
                failed=1
            fi
        else
            failed=1
        fi
        if [[ "$db_volume" =~ ^[0-9a-f]{64}$ ]]; then
            rows="$(timeout 15 docker volume ls --filter "name=$db_volume" --format '{{.Name}}')" || failed=1
            [[ -z "$rows" ]] || failed=1
        else
            failed=1
        fi
    fi
    if ! timeout 30 rm -rf -- "$tmp" || [[ -e "$tmp" || -L "$tmp" ]]; then failed=1; fi
    if [[ "$failed" != 0 ]]; then
        echo "FAIL: PF-08 receiver resource cleanup not verified" >&2
        return 1
    fi
    echo "PASS: PF-08 receiver recorded container, anonymous volume and private workspace absent"
}
# END PF08_RECEIVER_CLEANUP_CONTRACT
trap 'rc=$?; trap - EXIT; if ! cleanup; then exit 1; fi; exit "$rc"' EXIT
openssl rand -hex 32 > "$tmp/postgres-password"
chmod 600 "$tmp/postgres-password"
cid="$(docker run --detach --network none \
    --env POSTGRES_DB=lanveriq \
    --env POSTGRES_USER=lanveriq \
    --env POSTGRES_PASSWORD_FILE=/run/secrets/synthetic-password \
    --volume "$tmp/postgres-password:/run/secrets/synthetic-password:ro" \
    postgres:18.7)"
db_volume="$(timeout 15 docker inspect --format '{{range .Mounts}}{{if eq .Type "volume"}}{{println .Name}}{{end}}{{end}}' "$cid")"
[[ "$db_volume" =~ ^[0-9a-f]{64}$ ]] || { echo "FAIL: receiver anonymous volume identity not confirmed" >&2; exit 1; }
[[ -n "$cid" && "$(docker inspect --format '{{.HostConfig.NetworkMode}}' "$cid")" == none &&
   -z "$(docker port "$cid")" ]] || {
    echo "FAIL: receiver PostgreSQL network or published-port boundary violated" >&2
    exit 1
}
ready=0
for _ in $(seq 1 60); do
    if docker exec "$cid" pg_isready -U lanveriq -d lanveriq >/dev/null 2>&1; then
        ready=1
        break
    fi
    sleep 2
done
[[ "$ready" == 1 ]] || { echo "FAIL: receiver PG18 not ready" >&2; exit 1; }
docker exec -i "$cid" pg_restore -U lanveriq -d lanveriq \
    --exit-on-error --single-transaction --no-owner --no-acl \
    < "$dir/synthetic-pg18-recovery.dump" > "$tmp/restore.log" 2>&1 || {
    echo "FAIL: native PG18 receiver rejected backup archive" >&2
    exit 1
}
fingerprint() {
    docker exec -i "$cid" psql -U lanveriq -d lanveriq -XAt -v ON_ERROR_STOP=1 \
        < "$ROOT/apps/server/tools/pg18-inventory-canonical-fingerprint.sql" \
        | sha256sum | awk '{print $1}'
}
[[ "$(fingerprint)" == "$expected" ]] || {
    echo "FAIL: cross-runner full-row inventory/Flyway content changed" >&2
    exit 1
}
[[ "$(docker exec "$cid" psql -U lanveriq -d lanveriq -XAtqc \
    'SELECT (SELECT count(*) FROM device_inventory_current) > 0 AND (SELECT count(*) FROM flyway_schema_history) > 0')" == t ]] || {
    echo "FAIL: receiver lacks actual inventory or Flyway history" >&2
    exit 1
}
docker restart --time 3 "$cid" >/dev/null
ready=0
for _ in $(seq 1 60); do
    if docker exec "$cid" pg_isready -U lanveriq -d lanveriq >/dev/null 2>&1; then
        ready=1
        break
    fi
    sleep 1
done
[[ "$ready" == 1 && "$(fingerprint)" == "$expected" ]] || {
    echo "FAIL: receiver PG18 restart or content comparison failed" >&2
    exit 1
}
echo "PASS: PG18.7 restored and restarted on a DIFFERENT disposable GitHub runner; full inventory/Flyway content matches; no host ports."
echo "NOT PROVEN: physical host custody, separate admin/KMS/WORM, SRE signoff, production RPO/RTO or failover. G-02/G-08 OPEN."
