#!/usr/bin/env bash
# Disposable OCI only; no host policy or bus socket mounts.
set -Eeuo pipefail
[[ "$EUID" == 0 && -f /.dockerenv && ! -d /run/systemd/system ]]
[[ "${LANVERIQ_SYSTEM_REVIEW_OCI:-}" == disposable-only ]]
test ! -e /usr/bin/lanveriq-agent
mkdir -p /run/dbus
install -m 0644 /mnt/inert-policy /usr/share/polkit-1/actions/org.lanveriq.agent.package.policy
cat >/etc/dbus-1/system.d/lanveriq-system-review-ci.conf <<'XML'
<!DOCTYPE busconfig PUBLIC "-//freedesktop//DTD D-Bus Bus Configuration 1.0//EN"
 "http://www.freedesktop.org/standards/dbus/1.0/busconfig.dtd">
<busconfig>
  <policy user="root">
    <allow own="org.lanveriq.Agent.Package1"/>
  </policy>
  <policy context="default">
    <allow send_destination="org.lanveriq.Agent.Package1"
           send_interface="org.lanveriq.Agent.Package1"/>
    <allow send_destination="org.lanveriq.Agent.Package1"
           send_interface="org.lanveriq.Agent.Package1.PolicyTest"/>
  </policy>
</busconfig>
XML
dbus-daemon --system --fork --nopidfile
pkaction --action-id org.lanveriq.agent.package.install --verbose |
    grep -E 'implicit active:[[:space:]]*no[[:space:]]*
/mnt/lanveriq-ipc-tests --ignored --exact tests::isolated_system_bus_rejects_missing_logind_and_root --nocapture
test ! -e /usr/bin/lanveriq-agent

/mnt/lanveriq-ipc-tests --ignored --exact tests::isolated_system_bus_rejects_missing_logind_and_root --nocapture
test ! -e /usr/bin/lanveriq-agent
