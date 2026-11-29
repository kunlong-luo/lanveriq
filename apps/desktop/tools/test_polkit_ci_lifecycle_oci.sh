#!/usr/bin/env bash
# Test-only namespace, no product policy or root package/service commands.
set -Eeuo pipefail
umask 077
test "$EUID" -eq 0
test -f /.dockerenv
test "${LANVERIQ_LIFECYCLE_AUTH_L2:-}" = disposable-oci-only
test ! -d /run/systemd/system
test ! -e /usr/bin/lanveriq-agent
src=/mnt/lanveriq-broker-source/polkit-ci-lifecycle-lab.py
name=org.lanveriq.CI.LifecycleLab
path=/org/lanveriq/CI/LifecycleLab
ops=(install start enable stop disable upgrade remove)
# Distinct CI action IDs; all default deny. Only this disposable overlay
# gets a synthetic policy grant. Never load the product ReviewLab.
{
  echo '<?xml version="1.0" encoding="UTF-8"?>'
  echo '<!DOCTYPE policyconfig PUBLIC "-//freedesktop//DTD PolicyKit Policy Configuration 1.0//EN" "http://www.freedesktop.org/standards/PolicyKit/1/policyconfig.dtd">'
  echo '<policyconfig>'
  for op in "${ops[@]}"; do
    printf '<action id="org.lanveriq.ci.lifecycle.%s"><description>CI synthetic %s</description><message>CI synthetic only</message><defaults><allow_any>no</allow_any><allow_inactive>no</allow_inactive><allow_active>no</allow_active></defaults></action>\n' "$op" "$op"
  done
  echo '</policyconfig>'
} > /usr/share/polkit-1/actions/org.lanveriq.ci.lifecycle.policy
chmod 0644 /usr/share/polkit-1/actions/org.lanveriq.ci.lifecycle.policy
cat > /etc/polkit-1/rules.d/00-lanveriq-ci-lifecycle.rules <<'RULE'
/* Disposable CI fixture, no product action IDs. */
polkit.addRule(function(action, subject) {
  var ids = ["install", "start", "enable", "stop", "disable", "upgrade", "remove"];
  for (var i = 0; i < ids.length; i++) {
    if (action.id === "org.lanveriq.ci.lifecycle." + ids[i] &&
        subject.user === "nobody") return polkit.Result.YES;
  }
});
RULE
chmod 0644 /etc/polkit-1/rules.d/00-lanveriq-ci-lifecycle.rules
cat > /etc/dbus-1/system.d/org.lanveriq.CI.LifecycleLab.conf <<'CONF'
<!DOCTYPE busconfig PUBLIC "-//freedesktop//DTD D-BUS Bus Configuration 1.0//EN" "http://www.freedesktop.org/standards/dbus/1.0/busconfig.dtd">
<busconfig>
  <policy user="root"><allow own="org.lanveriq.CI.LifecycleLab"/></policy>
  <policy context="default"><allow send_destination="org.lanveriq.CI.LifecycleLab" send_interface="org.lanveriq.CI.LifecycleLab"/></policy>
</busconfig>
CONF
chmod 0644 /etc/dbus-1/system.d/org.lanveriq.CI.LifecycleLab.conf
mkdir -p /run/dbus
dbus-daemon --system --fork --nopidfile
# Explicit separate CI package transaction fixture; default remains marker-only.
if [[ "${LANVERIQ_CI_PACKAGE_TRANSACTION_L2:-}" == disposable-oci-only ]]; then
  exec /bin/bash /mnt/lanveriq-broker-source/test_polkit_ci_package_oci.sh
fi
/usr/bin/python3 "$src" init
pid=
cleanup() {
  local rc=$?
  if [[ -n "$pid" ]]; then kill "$pid" 2>/dev/null || :; wait "$pid" 2>/dev/null || :; fi
  if ((rc)); then cat /tmp/lanveriq-ci-lifecycle.log >&2 || :; fi
}
trap cleanup EXIT
start_lab() {
  /usr/bin/python3 "$src" > /tmp/lanveriq-ci-lifecycle.log 2>&1 &
  pid=$!
  for _ in {1..50}; do
    if grep -Fq SYNTHETIC_LIFECYCLE_READY /tmp/lanveriq-ci-lifecycle.log; then return; fi
    kill -0 "$pid"
    sleep 0.1
  done
  return 1
}
call() {
  local user=$1 method=$2 op=$3 idx=$4 expected=$5 reply nonce
  nonce=$(printf '%032x' "$idx")
  reply=$(runuser -u "$user" -- gdbus call --system --dest "$name" --object-path "$path" --method "$name.$method" "'$op'" "'$nonce'")
  [[ "$reply" == "('$expected',)" ]] || { echo "FAIL: $method $op expected $expected got $reply" >&2; return 1; }
}
start_lab
# A different operation or peer cannot spend an otherwise valid grant.
call nobody Execute start 1 NO_GRANT
call daemon Execute install 1 NO_GRANT
call nobody Execute install 99 NO_GRANT
call nobody Execute invalid 1 INVALID
for i in "${!ops[@]}"; do
  call nobody Execute "${ops[$i]}" "$((i+1))" SYNTHETIC_COMMITTED
done
call nobody Execute install 1 REPLAY_DENIED
call nobody Cancel install 8 CANCELLED
call nobody Execute install 8 REPLAY_DENIED
printf '%s\n' 'tampered synthetic content' > /run/lanveriq-ci-lifecycle/synthetic-artifact
call nobody Execute install 9 ARTIFACT_DENIED
printf '%s\n' 'lanveriq-ci-only synthetic artifact v1' > /run/lanveriq-ci-lifecycle/synthetic-artifact
call nobody Execute install 9 SYNTHETIC_COMMITTED
# Remove the test YES rule and await native polkitd reloading it.
rm /etc/polkit-1/rules.d/00-lanveriq-ci-lifecycle.rules
# Wait for actual native denial using an unrelated process (no grant spent).
ready=0
for _ in {1..50}; do
  rc=0
  runuser -u nobody -- /bin/bash -c '
    start=$(awk "{print \$22}" "/proc/$$/stat")
    pkcheck --action-id org.lanveriq.ci.lifecycle.install --process "$$,$start,$(id -u)" </dev/null >/dev/null 2>&1
  ' || rc=$?
  if [[ "$rc" -eq 1 ]]; then ready=1; break; fi
  [[ "$rc" -eq 0 ]]
  sleep 0.2
done
[[ "$ready" -eq 1 ]]
call nobody Execute install 10 POLKIT_DENIED
kill "$pid"; wait "$pid" || :; pid=
start_lab
call nobody Execute install 1 REPLAY_DENIED
call nobody Execute install 8 REPLAY_DENIED
/usr/bin/python3 - <<'PY'
import sqlite3
with sqlite3.connect("/run/lanveriq-ci-lifecycle/synthetic.sqlite") as conn:
    counts = dict(conn.execute("SELECT status, count(*) FROM grants GROUP BY status"))
    if counts != {"committed": 8, "cancelled": 1, "pending": 1}:
        raise SystemExit(f"FAIL: wrong synthetic transaction counts {counts}")
PY
test ! -e /usr/bin/lanveriq-agent
test ! -e /etc/lanveriq-agent/agent.toml
test ! -d /run/systemd/system
echo 'PASS: real D-Bus/Polkit fixed actions, independent synthetic grants, cancellation, digest tamper, durable replay across broker restart; SQLite marker only, no package or service transaction'
