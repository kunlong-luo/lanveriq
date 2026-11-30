#!/usr/bin/env bash
# Disposable OCI only; no host policy or bus socket mounts.
set -Eeuo pipefail
[[ "$EUID" == 0 && -f /.dockerenv && ! -d /run/systemd/system ]]
[[ "${LANVERIQ_SYSTEM_REVIEW_OCI:-}" == disposable-only ]]
test ! -e /usr/bin/lanveriq-agent
mkdir -p /run/dbus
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
  </policy>
</busconfig>
XML
dbus-daemon --system --fork --nopidfile
/mnt/lanveriq-ipc-tests --ignored --exact tests::isolated_system_bus_rejects_missing_logind_and_root --nocapture
test ! -e /usr/bin/lanveriq-agent
