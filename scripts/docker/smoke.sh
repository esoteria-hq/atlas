#!/bin/bash
# Starts Atlas's image once the way the README's command does and checks what a user relies on.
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

# Atlas's user can't save bytecode in the image, so what it lacks compiles again in every process.
compiled() {
  docker exec "$name" "/opt/atlas/$1/bin/python" -v -c "import $2" 2>&1 |
    grep -E "^# code object from .*\.py'?$" || true
}
compiled=$(
  compiled .venv "atlas.api.app, atlas.api.own_work, atlas.integrations.document_worker, atlas.integrations.file_parse, atlas.integrations.page_render"
  compiled cloud_computer/.venv cloud_computer.app
)
[ -z "$compiled" ] ||
  fail "the image lacks bytecode for $(wc -l <<<"$compiled") modules, such as $(head -n 1 <<<"$compiled")."

docker exec "$name" atlas connect | grep -q '^atlas1_' ||
  fail "atlas connect didn't print the app's connect code."
docker exec "$name" /opt/atlas/.venv/bin/python -c \
  'import asyncio; from atlas.integrations.canvas_compiler import compile_canvas; r = asyncio.run(compile_canvas("import { Metrics } from \"atlas/canvas\"; export default function C() { return <Metrics metrics={[{ value: \"1\", label: \"Ready\" }]} />; }")); assert r.module and not r.errors, r' ||
  fail "the Canvas compiler didn't compile a Canvas."
docker exec "$name" test -f /opt/atlas/desktop/out/canvas/runtime.js ||
  fail "Canvas runtime.js is missing from the image."
docker exec "$name" test -d /opt/atlas/cloud_computer/run_code/node_modules/playwright-core ||
  fail "playwright-core is missing from the image."

root_status=$(curl -s -o /dev/null -w '%{http_code}' "http://127.0.0.1:$port/")
[ "$root_status" = 302 ] || fail "GET / returned $root_status instead of 302 redirect to /app."

cookies=$(mktemp)
sign_in_status=$(curl -s -o /dev/null -w '%{http_code}' -c "$cookies" \
  -X POST --data-urlencode "token=$token" --data-urlencode "next=/app" \
  "http://127.0.0.1:$port/sign-in")
[ "$sign_in_status" = 303 ] || { rm -f "$cookies"; fail "web /sign-in returned $sign_in_status."; }
app_html=$(curl -s -b "$cookies" "http://127.0.0.1:$port/app")
echo "$app_html" | grep -q 'meta name="atlas-self-hosted" content="1"' || {
  rm -f "$cookies"
  fail "web /app did not serve the self-hosted web UI."
}
asset_path=$(echo "$app_html" | grep -oE '/web/assets/[^"]+\.js' | head -n 1)
[ -n "$asset_path" ] || { rm -f "$cookies"; fail "web /app had no built JS asset link."; }
asset_status=$(curl -s -o /dev/null -w '%{http_code}' -b "$cookies" "http://127.0.0.1:$port$asset_path")
rm -f "$cookies"
[ "$asset_status" = 200 ] || fail "web asset $asset_path returned $asset_status."

echo "smoke: $image answers with its token, its Chrome runs, Canvases compile, /app serves the web UI and atlas connect prints the connect code."
