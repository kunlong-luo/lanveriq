#!/usr/bin/env bash
# MVP-11 Plan A: native systemctl unit-file transactions on an extracted
# audited package, in an unprivileged disposable CI root only.
# Never connect to a live system manager, enable a host service or start Agent.
set -Eeuo pipefail
umask 077
if [[ ${EUID} -eq 0 || ${GITHUB_ACTIONS:-} != true || ${RUNNER_ENVIRONMENT:-} != github-hosted || ${LANVERIQ_BOOT_POLICY_L2:-} != 1 || $# -ne 1 ]]; then
  echo 'NOT_APPROVED: requires unprivileged authorized disposable GitHub-hosted CI' >&2
  exit 2
fi
repo=$(cd -- "$(dirname -- "$0")/../../../.." && pwd -P)
[[ -f "$1" && ! -L "$1" ]]
archive=$(realpath -e -- "$1")
python3 "$repo/apps/agent/tools/linux/verify-offline-agent-deb.py" "$archive"
work=$(mktemp -d -t lanveriq-boot-policy-ci.XXXXXXXX)
trap 'rm -rf --one-file-system -- "$work"' EXIT
root="$work/root"
mkdir -m 0700 "$root"
dpkg-deb --extract "$archive" "$root"
unit=lanveriq-agent.service
unit_path="$root/usr/lib/systemd/system/$unit"
link="$root/etc/systemd/system/multi-user.target.wants/$unit"
[[ -f "$unit_path" && ! -L "$unit_path" ]]
cmp -- "$unit_path" "$repo/apps/agent/deploy/systemd/$unit"
# No action or root parameter comes from the caller. --root uses only local
# unit-file operations; no --now, start, preset or daemon-reload.
ctl() { /usr/bin/systemctl --root="$root" --no-reload "$@"; }
assert_disabled() {
  local out rc=0
  out=$(ctl is-enabled "$unit") || rc=$?
  [[ "$out" == disabled && "$rc" -eq 1 && ! -e "$link" && ! -L "$link" ]]
}
assert_enabled() {
  [[ "$(ctl is-enabled "$unit")" == enabled && -L "$link" ]]
  # Resolve absolute symlinks relative to the disposable root, never host.
  local target
  target=$(readlink -- "$link")
  case "$target" in
    /usr/lib/systemd/system/lanveriq-agent.service|/lib/systemd/system/lanveriq-agent.service) ;;
    *) [[ "$target" != /* && "$(realpath -m -- "$(dirname -- "$link")/$target")" == "$unit_path" ]] ;;
  esac
}
assert_disabled
echo 'PASS: actual extracted package initially disabled; no install hook/boot link'
# Fixture data is outside package ownership, checked after each change.
cfg="$root/etc/lanveriq-agent/agent.toml"
state="$root/var/lib/private/lanveriq-agent/local-state"
mkdir -p -- "$(dirname -- "$cfg")" "$(dirname -- "$state")"
printf '%s\n' 'schema_version = 1' '[runtime]' 'cycle_seconds = 30' > "$cfg"
printf '%s\n' 'synthetic-operator-state-only' > "$state"
before=$(sha256sum "$cfg" "$state")
# Separate CI-approved operation steps, not a real operator Polkit grant.
ctl enable "$unit"
assert_enabled
[[ "$(sha256sum "$cfg" "$state")" == "$before" ]]
echo 'PASS: explicit native systemctl enable affects only disposable root'
ctl disable "$unit"
assert_disabled
[[ "$(sha256sum "$cfg" "$state")" == "$before" ]]
echo 'PASS: explicit native systemctl disable removes boot link and retains synthetic config/state'
# Repeat to prove independent actions are reversible and idempotent.
ctl disable "$unit"
assert_disabled
ctl enable "$unit"
assert_enabled
ctl disable "$unit"
assert_disabled
[[ "$(sha256sum "$cfg" "$state")" == "$before" ]]
[[ ! -e "$root/run/systemd/system" ]]
echo 'PASS: native offline unit-file lifecycle; no live manager, reboot, Polkit grant or actual host enable'
