#!/usr/bin/env bash
# Provisions a stand-in cloud computer in Docker (Debian 13, systemd) from this checkout and runs
# the conformance suite in it. Needs Docker; the container runs privileged, for systemd and
# nftables. Leaves nothing behind, unless KEEP=1 (the container stays for a look inside).
#
#   in-docker.sh [--use-built-image] [--system | --only <script> [its options]]
#
# `--only coding_job.py --agent atlas` runs that one script of the suite instead of all of it, as
# the nightly try of OpenCode's next build does (.github/workflows/opencode-next.yml).
set -euo pipefail
cd "$(dirname "$0")/../../.."

build=true
run_coding=true
only=()
while [ $# -gt 0 ]; do
  case "$1" in
    --use-built-image) build=false; shift ;;
    --system) run_coding=false; shift ;;
    --only) shift; only=("$@"); break ;;
    *) echo "usage: $0 [--use-built-image] [--system | --only <script> [its options]]" >&2; exit 2 ;;
  esac
done

image=atlas-cloud-computer-test
name="atlas-cloud-computer-$$"
# Given as --key=<key>: a key beginning "-" would otherwise read as an option.
key="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
hash="$(printf %s "$key" | python3 -c 'import hashlib, sys; print(hashlib.sha256(sys.stdin.buffer.read()).hexdigest())')"

if $build; then
  docker build -q -t "$image" infra/cloud-computer/conformance >/dev/null
fi
docker run -d --name "$name" --privileged --cgroupns=host \
  -v /sys/fs/cgroup:/sys/fs/cgroup:rw --tmpfs /run --tmpfs /run/lock "$image" >/dev/null
[ "${KEEP:-}" = 1 ] && echo "keeping container $name" || trap 'docker rm -f "$name" >/dev/null' EXIT

# A container can't load kernel modules, so on Debian 13 systemd-modules-load fails and the system
# reads "degraded", for which is-system-running exits non-zero: test its words, not its status.
until [[ "$(docker exec "$name" systemctl is-system-running 2>/dev/null || true)" =~ ^(running|degraded)$ ]]; do
  sleep 1
done
docker exec "$name" mkdir -p /src
COPYFILE_DISABLE=1 tar --exclude .venv --exclude __pycache__ --exclude .pytest_cache -cf - cloud_computer infra/cloud-computer \
  | docker exec -i "$name" tar -xf - -C /src
docker exec "$name" /src/infra/cloud-computer/provision.sh install /src/cloud_computer --project-bytes 536870912
docker exec "$name" /src/infra/cloud-computer/provision.sh set-key-hash "$hash"
docker exec "$name" touch /etc/cloud-computer/conformance
if [ ${#only[@]} -gt 0 ]; then
  if ! docker exec "$name" python3 "/src/infra/cloud-computer/conformance/${only[0]}" --key="$key" "${only[@]:1}"; then
    docker exec "$name" journalctl -u cloud-computer.service -u cloud-computer-terminal.service --no-pager -n 120
    exit 1
  fi
  exit 0
fi
if ! docker exec "$name" python3 /src/infra/cloud-computer/conformance/run.py --key="$key"; then
  docker exec "$name" journalctl -u cloud-computer.service -u cloud-computer-terminal.service --no-pager -n 120
  exit 1
fi
docker exec "$name" python3 /src/infra/cloud-computer/conformance/startup.py --key="$key"
docker exec "$name" python3 /src/infra/cloud-computer/conformance/network.py --key="$key"
docker exec "$name" python3 /src/infra/cloud-computer/conformance/browsing.py --key="$key"
# The Mac route's suite runs with the service's own environment (websockets, the tunnel frames).
docker exec "$name" /opt/cloud-computer/current/.venv/bin/python \
  /src/infra/cloud-computer/conformance/mac_route.py --key="$key"
# The password managers' suite imports the service's Chrome launcher, so it runs in its environment.
docker exec "$name" /opt/cloud-computer/current/.venv/bin/python \
  /src/infra/cloud-computer/conformance/password_managers.py --key="$key"
docker exec "$name" python3 /src/infra/cloud-computer/conformance/boot.py --key="$key"
docker exec "$name" python3 /src/infra/cloud-computer/conformance/data_analysis.py --key="$key"
if $run_coding; then
  docker exec "$name" python3 /src/infra/cloud-computer/conformance/coding_job.py --key="$key"
fi
if [ "$(docker exec "$name" uname -m)" = x86_64 ]; then
  docker exec "$name" systemctl stop cloud-computer cloud-computer-terminal
  docker exec "$name" python3 /src/infra/cloud-computer/conformance/chrome_update.py \
    --provision /src/infra/cloud-computer/provision.sh --source /src/cloud_computer
  docker exec "$name" systemctl start cloud-computer-terminal cloud-computer
fi
docker exec "$name" python3 /src/infra/cloud-computer/conformance/office_copy.py --key="$key"
docker exec "$name" python3 /src/infra/cloud-computer/conformance/native_desktop.py --key="$key"
docker exec "$name" python3 /src/infra/cloud-computer/conformance/time_sync.py
docker exec "$name" python3 /src/infra/cloud-computer/conformance/hibernation.py --key="$key"
docker exec "$name" python3 /src/infra/cloud-computer/conformance/recovery.py --key="$key"
