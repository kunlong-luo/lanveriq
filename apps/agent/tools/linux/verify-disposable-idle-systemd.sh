#!/usr/bin/env bash
# MVP-11 Plan A: disposable GitHub-hosted runner ONLY.
# No installed package/unit, boot enable, real host, device data or network.
set -Eeuo pipefail
# Preserve failure semantics in the command substitutions capturing invocation IDs.
shopt -s inherit_errexit
if [[ ${EUID} -ne 0 || ${GITHUB_ACTIONS:-} != true || ${RUNNER_ENVIRONMENT:-} != github-hosted || ${LANVERIQ_IDLE_SYSTEMD_L2:-} != 1 || $# -ne 0 ]]; then
  echo 'NOT_APPROVED: requires explicitly authorized disposable GitHub-hosted CI' >&2
  exit 2
fi
root=$(cd -- "$(dirname -- "$0")/../../../.." && pwd -P)
unit_source="$root/apps/agent/deploy/systemd/lanveriq-agent.service"
binary="$root/apps/agent/target/release/lanveriq-agent"
[[ -d /run/systemd/system && -f "$binary" && -x "$binary" && ! -L "$binary" ]]
python3 "$root/apps/agent/tools/linux/verify-systemd-popos24.py" "$unit_source"
# Require an explicit not-found result (some systemd versions return nonzero).
load_state() { systemctl show -p LoadState --value "$1" || :; }
# Refuse any runner that already has the real service.
[[ "$(load_state lanveriq-agent.service)" == not-found ]]
[[ ! -e /etc/lanveriq-agent/agent.toml && ! -e /usr/bin/lanveriq-agent ]]
nonce=$(od -An -N8 -tx1 /dev/urandom | tr -d ' \n')
[[ "$nonce" =~ ^[0-9a-f]{16}$ ]]
unit="lanveriq-idle-ci-$nonce.service"
state="lanveriq-idle-ci-$nonce"
[[ "$(load_state "$unit")" == not-found ]]
[[ ! -e "/var/lib/$state" && ! -L "/var/lib/$state" && ! -e "/var/lib/private/$state" ]]
staging=$(mktemp -d -p /opt "lanveriq-idle-ci-$nonce.XXXXXXXX")
cleanup() {
  local status=$?
  trap - EXIT
  systemctl stop "$unit" >/dev/null 2>&1 || :
  systemctl reset-failed "$unit" >/dev/null 2>&1 || :
  if systemctl is-active --quiet "$unit"; then
    echo 'FAIL: isolated unit still active after cleanup' >&2
    exit 1
  fi
  if [[ -L "/var/lib/$state" ]]; then rm -f -- "/var/lib/$state"; fi
  if [[ -d "/var/lib/private/$state" && ! -L "/var/lib/private/$state" ]]; then
    rm -rf --one-file-system -- "/var/lib/private/$state"
  fi
  if [[ -d "$staging" && "$staging" == /opt/lanveriq-idle-ci-* ]]; then
    rm -rf --one-file-system -- "$staging"
  fi
  exit "$status"
}
trap cleanup EXIT
chmod 0755 "$staging"
install -m 0755 "$binary" "$staging/agent"
printf '%s\n' 'schema_version = 1' '[runtime]' 'cycle_seconds = 30' > "$staging/agent.toml"
chmod 0644 "$staging/agent.toml"
# Reuse the exact audited service directives; only replace lab-owned paths
# and omit the installed unit's ExecStart (passed to systemd-run directly).
props=()
while IFS= read -r line; do
  case "$line" in
    ExecStart=*) ;;
    StateDirectory=*) props+=("-p" "StateDirectory=$state") ;;
    RuntimeDirectory=*) props+=("-p" "RuntimeDirectory=$state") ;;
    *) props+=("-p" "$line") ;;
  esac
done < <(awk '/^\[Service\]$/{s=1;next} /^\[/{s=0} s && /^[A-Za-z][A-Za-z0-9]*=/{print}' "$unit_source")
[[ ${#props[@]} -gt 20 ]]
start_and_verify() {
  systemd-run --quiet --collect --unit="$unit" "${props[@]}" "$staging/agent" --config "$staging/agent.toml"
  local pid invocation
  for _ in {1..50}; do
    pid=$(systemctl show -p MainPID --value "$unit")
    invocation=$(systemctl show -p InvocationID --value "$unit")
    if [[ "$pid" =~ ^[1-9][0-9]*$ && -n "$invocation" ]] &&
        journalctl --no-pager -o cat "_SYSTEMD_INVOCATION_ID=$invocation" | grep -F 'AGT-01 lifecycle started; inventory and network disabled' >/dev/null; then
      break
    fi
    sleep 0.2
  done
  systemctl is-active --quiet "$unit"
  [[ "$pid" =~ ^[1-9][0-9]*$ && "$invocation" =~ ^[0-9a-f]{32}$ ]]
  journalctl --no-pager -o cat "_SYSTEMD_INVOCATION_ID=$invocation" | grep -F 'AGT-01 lifecycle started; inventory and network disabled' >/dev/null
  awk '/^Uid:/{ok=($2>0 && $2==$3)} END{exit !ok}' "/proc/$pid/status"
  grep -Eq '^NoNewPrivs:[[:space:]]+1$' "/proc/$pid/status"
  grep -Eq '^CapEff:[[:space:]]+0+$' "/proc/$pid/status"
  [[ "$(readlink "/proc/$pid/ns/net")" != "$(readlink /proc/1/ns/net)" ]]
  [[ "$(stat -c %a "/var/lib/private/$state")" == 700 ]]
  [[ "$(systemctl show -p UnitFileState --value "$unit")" == transient ]]
  echo "$invocation"
}
stop_and_verify() {
  local invocation=$1
  systemctl stop "$unit"
  if systemctl is-active --quiet "$unit"; then
    echo 'FAIL: Agent remained active after explicit stop' >&2
    exit 1
  fi
  for _ in {1..50}; do
    if [[ "$(load_state "$unit")" == not-found ]] &&
        journalctl --no-pager -o cat "_SYSTEMD_INVOCATION_ID=$invocation" | grep -F 'agent stopping' >/dev/null; then
      return
    fi
    sleep 0.2
  done
  echo 'FAIL: transient unit not unloaded' >&2
  exit 1
}
first=$(start_and_verify)
stop_and_verify "$first"
second=$(start_and_verify)
[[ "$first" != "$second" ]]
stop_and_verify "$second"
[[ "$(load_state lanveriq-agent.service)" == not-found ]]
echo 'PASS: actual Rust idle Agent in two distinct transient systemd invocations, nonroot, zero capabilities, no-new-privileges, separate network namespace, explicit graceful stops; no installed service or boot enable'
