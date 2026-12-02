#!/usr/bin/env bash
# systemd-sleep calls post only after the kernel returns; never thaw workloads in a sleep hook.
set -euo pipefail
if [ "${1:-}" = post ] && [ -f /opt/cloud-computer/hibernation ]; then
  rm -f /run/cloud-computer-control/release-ready
  systemctl start --no-block cloud-computer-resume.service
fi
