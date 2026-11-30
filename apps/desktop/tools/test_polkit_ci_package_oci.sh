#!/usr/bin/env bash
# Called only after the existing CI-only D-Bus and Polkit setup, in OCI.
set -Eeuo pipefail
umask 077
[[ "$EUID" == 0 && -f /.dockerenv && ! -d /run/systemd/system ]]
[[ "${LANVERIQ_CI_PACKAGE_TRANSACTION_L2:-}" == disposable-oci-only ]]
[[ "${LANVERIQ_LIFECYCLE_AUTH_L2:-}" == disposable-oci-only ]]
src=/mnt/lanveriq-broker-source/polkit-ci-package-lab.py
name=org.lanveriq.CI.LifecycleLab
path=/org/lanveriq/CI/LifecycleLab
pkg=lanveriq-agent-offline-preview
binary=/usr/bin/lanveriq-agent
unit=/usr/lib/systemd/system/lanveriq-agent.service
boot=/etc/systemd/system/multi-user.target.wants/lanveriq-agent.service
cfg=/etc/lanveriq-agent/agent.toml
state=/var/lib/private/lanveriq-agent/ci-state
# Separate clean OCI, same signed artifacts and CI-only policy, no Python broker.
if [[ "${LANVERIQ_RUST_DIRECT_APT:-}" == disposable-only ]]; then
  [[ "${LANVERIQ_RUST_BROKER_OCI:-}" == disposable-only && "${LANVERIQ_CI_PACKAGE_CASE:-}" == upgrade && -x /mnt/rust-broker-test ]]
  [[ ! -e /run/lanveriq-ci-package/transactions.sqlite ]]
  /mnt/rust-broker-test --ignored --exact broker_apt_oci::real_signed_apt_lifecycle_through_rust_coordinator_and_sqlite --nocapture 2>&1 | tee /tmp/lanveriq-rust-direct.log
  grep -F 'PASS: direct Rust APT + single SQLx journal' /tmp/lanveriq-rust-direct.log
  grep -Ei 'lock.*(held|unable|could not)|could not get lock|unable to acquire' /tmp/lanveriq-rust-direct.log
  [[ ! -e "$binary" && ! -e "$unit" && ! -e "$boot" && ! -L "$boot" ]]
  [[ ! -e /run/lanveriq-ci-package/transactions.sqlite ]]
  exit 0
fi
/usr/bin/python3 "$src" init
pid=
lock_pid=
cleanup() {
  local rc=$?
  if [[ -n "$pid" ]]; then kill "$pid" 2>/dev/null || :; wait "$pid" 2>/dev/null || :; fi
  if [[ -n "$lock_pid" ]]; then kill "$lock_pid" 2>/dev/null || :; wait "$lock_pid" 2>/dev/null || :; fi
  if ((rc)); then cat /tmp/lanveriq-ci-package.log >&2 || :; fi
}
trap cleanup EXIT
start_lab() {
  /usr/bin/python3 "$src" > /tmp/lanveriq-ci-package.log 2>&1 &
  pid=$!
  for _ in {1..50}; do
    if grep -Fq CI_PACKAGE_LIFECYCLE_READY /tmp/lanveriq-ci-package.log; then return; fi
    kill -0 "$pid"
    sleep 0.1
  done
  return 1
}
call() {
  local user=$1 method=$2 op=$3 idx=$4 expected=$5 reply nonce
  nonce=$(printf '%032x' "$idx")
  reply=$(runuser -u "$user" -- gdbus call --system --timeout 120 --dest "$name" --object-path "$path" --method "$name.$method" "'$op'" "'$nonce'")
  [[ "$reply" == "('$expected',)" ]] || { echo "FAIL: $method $op expected $expected got $reply" >&2; return 1; }
}
absent() {
  [[ ! -e "$binary" && ! -e "$unit" && ! -e "$boot" && ! -L "$boot" ]]
  if dpkg-query -W "$pkg" >/dev/null 2>&1; then
    echo 'FAIL: unexpected dpkg package' >&2; return 1
  fi
}
start_lab
absent
if [[ "${LANVERIQ_RUST_BROKER_OCI:-}" == disposable-only ]]; then
  [[ "${LANVERIQ_CI_PACKAGE_CASE:-}" == upgrade && -x /mnt/rust-broker-test ]]
  /mnt/rust-broker-test --ignored --exact broker_apt_oci::real_signed_apt_lifecycle_through_rust_coordinator_and_sqlite --nocapture
  absent
  grep -Ei 'lock.*(held|unable|could not)|could not get lock|unable to acquire' /tmp/lanveriq-ci-package.log
  /usr/bin/python3 - <<'PY'
import sqlite3
with sqlite3.connect("/run/lanveriq-ci-package/transactions.sqlite") as conn:
    rows = dict(conn.execute("SELECT nonce,status FROM grants"))
    expected = {f"{n:032x}": status for n, status in
                [(1, "committed"), (2, "committed"), (3, "pending"),
                 (4, "committed"), (5, "executing"), (6, "pending")]}
    if rows != expected:
        raise SystemExit("FAIL: unexpected fixture grant lifecycle")
PY
  exit 0
fi
case "${LANVERIQ_CI_PACKAGE_CASE:-}" in
  tampered-deb|wrong-signer)
    expected=ARTIFACT_DENIED
    if [[ "$LANVERIQ_CI_PACKAGE_CASE" == wrong-signer ]]; then
      expected=UNVERIFIED
    fi
    call nobody Execute install 1 "$expected"
    absent
    call nobody Execute install 1 REPLAY_DENIED
    absent
    if [[ "$LANVERIQ_CI_PACKAGE_CASE" == wrong-signer ]]; then
      # Do not mistake a timeout/command failure for native signature refusal.
      grep -E 'NO_PUBKEY|The following signatures couldn.t be verified|Missing key|not signed' /tmp/lanveriq-ci-package.log
    fi
    /usr/bin/python3 - <<'PY'
import sqlite3
with sqlite3.connect("/run/lanveriq-ci-package/transactions.sqlite") as conn:
    counts = dict(conn.execute("SELECT status,count(*) FROM grants GROUP BY status"))
    if counts != {"failed": 1, "pending": 6}:
        raise SystemExit(f"FAIL: unexpected rejected transaction counts {counts}")
PY
    echo "PASS: $LANVERIQ_CI_PACKAGE_CASE denied despite real OS grant; no package installed; failed grant cannot replay"
    exit 0
    ;;
  upgrade)
    call nobody Execute upgrade 1 NO_GRANT
    call daemon Execute upgrade 2 NO_GRANT
    call nobody Execute install 1 PACKAGE_COMMITTED
    [[ "$(dpkg-query -W -f='${Status}|${Version}' "$pkg")" == 'install ok installed|0.1.0~dev0' ]]
    [[ ! -e "$boot" && ! -L "$boot" ]]
    install -d -m 0700 "$(dirname "$cfg")" "$(dirname "$state")"
    printf '%s\n' 'schema_version = 1' '[runtime]' 'cycle_seconds = 30' > "$cfg"
    printf '%s\n' 'CI synthetic state keep' > "$state"
    before=$(sha256sum "$cfg" "$state")
    call nobody Execute upgrade 2 PACKAGE_COMMITTED
    [[ "$(dpkg-query -W -f='${Status}|${Version}' "$pkg")" == 'install ok installed|0.1.0~dev1' ]]
    call nobody Execute upgrade 2 REPLAY_DENIED
    call nobody Execute upgrade 3 STATE_DENIED
    [[ ! -e "$boot" && ! -L "$boot" && "$(sha256sum "$cfg" "$state")" == "$before" ]]
    call nobody Execute remove 4 PACKAGE_COMMITTED
    absent
    [[ "$(sha256sum "$cfg" "$state")" == "$before" ]]
    # Real POSIX dpkg frontend lock causes the native APT install to fail.
    # This proves error handling after invoking APT, not a mid-dpkg crash.
    /usr/bin/python3 -u - <<'PY' > /tmp/lanveriq-ci-lock-ready &
import fcntl
import signal
with open("/var/lib/dpkg/lock-frontend", "a") as lock:
    fcntl.lockf(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    print("LOCKED", flush=True)
    signal.pause()
PY
    lock_pid=$!
    for _ in {1..50}; do
      if grep -Fxq LOCKED /tmp/lanveriq-ci-lock-ready; then break; fi
      kill -0 "$lock_pid"
      sleep 0.1
    done
    grep -Fxq LOCKED /tmp/lanveriq-ci-lock-ready
    call nobody Execute install 5 RECOVERY_REQUIRED
    grep -Ei 'lock.*(held|unable|could not)|could not get lock|unable to acquire' /tmp/lanveriq-ci-package.log
    kill "$lock_pid"; wait "$lock_pid" || :; lock_pid=
    kill "$pid"; wait "$pid" || :; pid=
    start_lab
    call nobody Execute install 5 REPLAY_DENIED
    call nobody Execute install 6 RECOVERY_REQUIRED
    absent
    [[ "$(sha256sum "$cfg" "$state")" == "$before" ]]
    /usr/bin/python3 - <<'PY'
import sqlite3
with sqlite3.connect("/run/lanveriq-ci-package/transactions.sqlite") as conn:
    counts = dict(conn.execute("SELECT status,count(*) FROM grants GROUP BY status"))
    if counts != {"committed": 3, "failed": 1, "executing": 1, "pending": 1}:
        raise SystemExit(f"FAIL: unexpected upgrade transaction counts {counts}")
PY
    echo 'PASS: two-version signed APT upgrade (same ELF control), no boot link, retained data, actual lock failure blocks all fresh grants after broker restart; OCI only'
    exit 0
    ;;
  approved) ;;
  *) echo 'FAIL: unknown CI package case' >&2; exit 2 ;;
esac
call daemon Execute install 1 NO_GRANT
call nobody Execute remove 1 NO_GRANT
call nobody Execute start 1 INVALID
call nobody Cancel install 2 CANCELLED
call nobody Execute install 2 REPLAY_DENIED
absent
# Actual OS grant + separate fixture grant + fixed signed APT source.
call nobody Execute install 1 PACKAGE_COMMITTED
[[ "$(dpkg-query -W -f='${Status}|${Version}' "$pkg")" == 'install ok installed|0.1.0~dev1' ]]
[[ -x "$binary" && -f "$unit" && ! -e "$boot" && ! -L "$boot" ]]
[[ ! -e "$cfg" && ! -e "$state" && ! -d /run/systemd/system ]]
call nobody Execute install 1 REPLAY_DENIED
call nobody Execute install 5 STATE_DENIED
call nobody Execute install 5 REPLAY_DENIED
install -d -m 0700 "$(dirname "$cfg")" "$(dirname "$state")"
printf '%s\n' 'schema_version = 1' '[runtime]' 'cycle_seconds = 30' > "$cfg"
printf '%s\n' 'CI synthetic state keep' > "$state"
before=$(sha256sum "$cfg" "$state")
call nobody Cancel remove 4 CANCELLED
call nobody Execute remove 4 REPLAY_DENIED
[[ -x "$binary" ]]
# Restart the test service: package and spent/cancelled grants must survive.
kill "$pid"; wait "$pid" || :; pid=
start_lab
call nobody Execute install 1 REPLAY_DENIED
call nobody Execute remove 4 REPLAY_DENIED
call nobody Execute remove 3 PACKAGE_COMMITTED
absent
[[ "$(sha256sum "$cfg" "$state")" == "$before" ]]
call nobody Execute remove 3 REPLAY_DENIED
# Fixture simulates a durable reservation left by an interrupted OS operation.
# This is deliberately NOT an actual kill during dpkg or crash recovery proof.
kill "$pid"; wait "$pid" || :; pid=
/usr/bin/python3 - <<'PY'
import sqlite3
with sqlite3.connect("/run/lanveriq-ci-package/transactions.sqlite") as conn:
    updated = conn.execute("UPDATE grants SET status='executing' WHERE nonce=? AND status='pending'", (f"{6:032x}",))
    if updated.rowcount != 1:
        raise SystemExit("FAIL: interrupted reservation fixture missing")
PY
start_lab
call nobody Execute install 6 REPLAY_DENIED
call nobody Execute install 7 RECOVERY_REQUIRED
absent
[[ "$(sha256sum "$cfg" "$state")" == "$before" ]]
echo 'PASS: simulated interrupted reservation blocks same and fresh grant across service restart; no automatic recovery'
/usr/bin/python3 - <<'PY'
import sqlite3
with sqlite3.connect("/run/lanveriq-ci-package/transactions.sqlite") as conn:
    counts = dict(conn.execute("SELECT status,count(*) FROM grants GROUP BY status"))
    if counts != {"committed": 2, "cancelled": 2, "failed": 1, "executing": 1, "pending": 1}:
        raise SystemExit(f"FAIL: unexpected transaction counts {counts}")
PY
echo 'PASS: native D-Bus/Polkit fixed grants drove actual signed APT install/remove; no auto-start/boot link; cancellation, UID/action mismatch, restart replay and state retention; disposable OCI only'
