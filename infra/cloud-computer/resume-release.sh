#!/usr/bin/env bash
# Root's retryable post-resume check. Workload cgroups remain frozen until engine reconciliation.
set -euo pipefail
ETC=/etc/cloud-computer
OPT=/opt/cloud-computer
READY=/run/cloud-computer-control/release-ready
[ -f "$OPT/hibernation" ] || exit 0
state=/var/lib/cloud-computer-control/state.json
[ -f "$state" ] && jq -e '.held == true' "$state" >/dev/null || exit 0
exec 9>/run/cloud-computer-control/release.lock
flock -n 9 || exit 0
gate() { "$OPT/current/.venv/bin/python" -m cloud_computer.resume_gate "$1"; }
if [ "${1:-}" = --retry ]; then gate retry; fi
gate begin || exit 0
trap 'gate failed' ERR
rm -f "$READY"
before="$(cat "$OPT/current/RELEASE")"
"$OPT/infra/verify-hibernation.sh"
"$OPT/infra/take-release.sh" --strict
after="$(cat "$OPT/current/RELEASE")"
if [ "$before" != "$after" ]; then
  # Retained processes use the old release. Kill them before restarting the trusted services.
  for group in "/sys/fs/cgroup/atlas-cloud-workloads-$(cat /etc/machine-id)"/*; do
    [ -d "$group" ] || continue
    echo 1 >"$group/cgroup.kill"
    echo 0 >"$group/cgroup.freeze"
  done
  systemctl restart cloud-computer-control cloud-computer-terminal cloud-computer
fi
if [ -f /var/run/reboot-required ]; then
  # A kernel/security restart takes the ordinary startup recovery path, with saved data only.
  systemctl reboot --no-block
  exit 1
fi
gate time
install -m 0600 /dev/null "$READY.next"
"$OPT/current/.venv/bin/python" - "$after" >"$READY.next" <<'MARKER'
import json, sys, time
print(json.dumps({'release': sys.argv[1], 'suspend_offset': time.clock_gettime(7) - time.monotonic()}))
MARKER
mv "$READY.next" "$READY"
gate complete
