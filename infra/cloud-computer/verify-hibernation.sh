#!/usr/bin/env bash
# Retired: the hibernation image is no longer built and hibernation stays off
# (docs/adr/2026-10-29-fast-wake-is-a-firecracker-trial-not-ec2-hibernation.md). Without the marker below
# (no image has it now) it does nothing.
# A hibernation image must prove the local kernel/agent prerequisites before serving work.
set -euo pipefail
[ -f /opt/cloud-computer/hibernation ] || exit 0
. /etc/os-release
if [ ! -f /etc/cloud-computer/conformance ]; then
  [ "$ID:$VERSION_ID:$(uname -m)" = ubuntu:22.04:x86_64 ] || exit 1
  [ -f /var/lib/hibinit-agent/hibernation-enabled ] || exit 1
  grep -qw disk /sys/power/state
  grep -qw nokaslr /proc/cmdline
  [ -s /etc/cloud-computer/server ]
  ram="$(awk '/MemTotal:/ {print $2 * 1024}' /proc/meminfo)"
  [ "$(stat -c %s /swap-hibinit)" -ge "${ram%.*}" ] || exit 1
fi
[ -f /sys/fs/cgroup/cgroup.controllers ]
group="/sys/fs/cgroup/atlas-cloud-workloads-$(cat /etc/machine-id)"
mkdir -p "$group"
[ -f "$group/cgroup.freeze" ] && [ -f "$group/cgroup.kill" ]
