#!/usr/bin/env bash
# Runs as root while the cloud computer boots, before its service starts: takes the server's release
# (docs/adr/2026-10-10-a-cloud-computer-takes-its-release-from-the-server.md).
set -euo pipefail

ETC=/etc/cloud-computer
[ -s "$ETC/server" ] || { echo "no server named in $ETC/server: nothing to take"; exit 0; }
endpoint="http://$(cat "$ETC/server"):8791"
here="$(cat /opt/cloud-computer/current/RELEASE 2>/dev/null || echo none)"

answer=""
for _ in $(seq 1 30); do
  answer="$(curl -fsS --max-time 5 "$endpoint/machine")" && break
  answer=""
  sleep 2
done
if [ -z "$answer" ]; then
  echo "the server's release endpoint didn't answer; keeping release $here" >&2
  if [ "${1:-}" = --strict ] || [ -f /opt/cloud-computer/hibernation ]; then exit 1; fi
  exit 0
fi

hash="$(jq -r .key_sha256 <<<"$answer")"
if [[ "$hash" =~ ^[0-9a-f]{64}$ ]] && [ "$(cat "$ETC/key.sha256" 2>/dev/null)" != "$hash" ]; then
  install -m 0640 -g cc-browser /dev/null "$ETC/key.sha256"
  printf '%s\n' "$hash" >"$ETC/key.sha256"
fi

# Web Bot Auth (docs/adr/2026-10-29-the-cloud-browser-signs-its-requests-with-atlass-key.md).
signing="$(jq -c '.web_bot_auth // empty' <<<"$answer")"
if [ -n "$signing" ]; then
  install -m 0640 -g cc-browser /dev/null "$ETC/web-bot-auth.json.next"
  printf '%s\n' "$signing" >"$ETC/web-bot-auth.json.next"
  mv "$ETC/web-bot-auth.json.next" "$ETC/web-bot-auth.json"
else
  rm -f "$ETC/web-bot-auth.json"
fi

release="$(jq -r .release <<<"$answer")"
[[ "$release" =~ ^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$ ]] || { echo "invalid required release" >&2; exit 1; }
work=""
plan=""
trap 'rm -rf "$work" "$plan"' EXIT

if [ "$release" != "$here" ]; then
  work="$(mktemp -d)"
  curl -fsS --max-time 120 "$endpoint/bundle.tar.gz" | tar -xzf - -C "$work"
  "$work/cloud-computer/infra/verify-hibernation.sh"
  "$work/cloud-computer/infra/provision.sh" update "$work/cloud-computer/cloud_computer"
  [ "$(cat /opt/cloud-computer/current/RELEASE)" = "$release" ] || exit 1
  echo "took release $release (was $here)"
fi

if jq -e '.restore_plan != null' <<<"$answer" >/dev/null; then
  plan="$(mktemp)"
  jq '.restore_plan' <<<"$answer" >"$plan"
  /opt/cloud-computer/current/.venv/bin/python -m cloud_computer.restore_data "$plan"
  rm -f "$plan"
  plan=""
fi
