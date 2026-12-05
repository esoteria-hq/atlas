#!/bin/bash
# Starts Atlas's image once the way the README's command does, on a throwaway volume with a
# documents folder mounted at /documents, and checks what a user relies on: the engine answers
# /health with 401 without its token and 200 with it, Atlas's Chrome answers its key, and
# atlas connect prints the app's connect code. Removes what it made.
# CI runs it on each chip's build (.github/workflows/docker-image.yml, docker-release.yml).
#
#   scripts/docker/smoke.sh <image>

set -euo pipefail
image=${1:?usage: smoke.sh <image>}
name=atlas-smoke-$$
port=${ATLAS_SMOKE_PORT:-18700}
documents=$(mktemp -d)
chmod 755 "$documents"
echo "Acme renews in March." >"$documents/acme.md"

finish() {
  status=$?
  if [ "$status" -ne 0 ]; then
    echo "--- the container's output" >&2
    docker logs "$name" 2>&1 | tail -n 40 >&2 || true
  fi
  docker rm -f "$name" >/dev/null 2>&1 || true
  docker volume rm "$name" >/dev/null 2>&1 || true
  rm -rf "$documents"
  exit "$status"
}
trap finish EXIT
fail() {
  echo "smoke: $1" >&2
  exit 1
}

docker run -d --name "$name" --cap-add=SYS_ADMIN --stop-timeout 120 \
  -p "127.0.0.1:$port:8700" -v "$name:/data" -v "$documents:/documents:ro" "$image" >/dev/null

health() { curl -s -o /dev/null -w '%{http_code}' "$@" "http://127.0.0.1:$port/health" || true; }
for _ in $(seq 1 180); do
  [ "$(health)" = 000 ] || break
  sleep 1
done
[ "$(health)" = 401 ] || fail "the engine didn't refuse a request without its token (got $(health))."
token=$(docker exec "$name" python3 -c \
  'import json, os; print(json.load(open(os.environ["ATLAS_HOME"] + "/client.json"))["token"])')
[ "$(health -H "Authorization: Bearer $token")" = 200 ] || fail "the engine didn't take its token."

chrome() {
  docker exec "$name" sh -c 'curl -s -o /dev/null -w "%{http_code}" \
    -H "Authorization: Bearer $(cat "$ATLAS_HOME/credentials/atlas-chrome.key")" \
    http://127.0.0.1:8791/activity' || true
}
for _ in $(seq 1 60); do
  [ "$(chrome)" = 200 ] && break
  sleep 1
done
[ "$(chrome)" = 200 ] || fail "Atlas's Chrome didn't answer its key."

docker exec "$name" atlas connect | grep -q '^atlas1_' ||
  fail "atlas connect didn't print the app's connect code."
echo "smoke: $image answers with its token, its Chrome runs and atlas connect prints the connect code."
