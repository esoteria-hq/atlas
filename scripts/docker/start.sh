#!/bin/bash
# Starts a Self-hosted Atlas in its Docker container: the image's command (Dockerfile,
# docs/adr/2026-12-03-a-self-hosted-atlas-runs-in-docker.md).

here=$(dirname "$(readlink -f "$0")")
# shellcheck source=scripts/install.sh
. "$here/../install.sh"

ENGINE_PORT=${ENGINE_PORT:-8700}
# The README's command to start the container again with the setting Chrome's sandbox needs.
CONTAINER_AGAIN="docker rm -f atlas && docker run -d --name atlas --restart unless-stopped --cap-add=SYS_ADMIN --stop-timeout 120 -p 127.0.0.1:8700:8700 -v atlas-data:/data ghcr.io/esoteria-hq/atlas"

# The installer's steps read these.
atlas_home=${ATLAS_HOME:?ATLAS_HOME names the profile in the volume}
client="$atlas_home/client.json"
port=$ENGINE_PORT
atlas=$(command -v atlas)
python=$(command -v python3)
log=$(mktemp "${TMPDIR:-/tmp}/atlas-start.XXXXXX")
app_elsewhere=""
chrome_said=""

# Atlas runs as the image's own user (uid 1000): a uid given with --user has no name.
if ! id -un >/dev/null 2>&1; then
  echo "Atlas start: Atlas runs as the image's own user, uid 1000, and this container runs as uid $(id -u), which has no name here. Start it without --user; give a folder you mount to uid 1000 (sudo chown -R 1000:1000 <folder>)." >&2
  exit 1
fi
# The volume is the user's data: one Docker made is the image user's, a host folder may not be.
data=$(dirname "$atlas_home")
mkdir -p "$data" 2>/dev/null
if ! [ -w "$data" ]; then
  echo "Atlas start: can't write $data, where Atlas keeps your data. Give the container a volume of its own (-v atlas-data:/data), or give the folder you mounted to the container's user, uid 1000 (sudo chown -R 1000:1000 <folder>)." >&2
  exit 1
fi
# A folder mounted inside the volume makes Docker create the folders above it as root.
if [ -e "$atlas_home" ] && ! { [ -O "$atlas_home" ] && [ -w "$atlas_home" ]; }; then
  echo "Atlas start: can't write $atlas_home, where Atlas keeps your profile. Docker makes it as root when a folder is mounted inside it: mount your documents at /documents instead, never inside $data. Then give the folder to the container's user, uid 1000: docker run --rm --user 0 -v atlas-data:$data --entrypoint chown ghcr.io/esoteria-hq/atlas -R 1000:1000 $atlas_home" >&2
  exit 1
fi

# Headless virtual audio sink for unmuted Chromium playback and capture; non-fatal if absent.
start_virtual_audio_sink() {
  local sink="atlas_sink"
  local pa pactl_bin
  pa=$(command -v pulseaudio 2>/dev/null) || return 0
  pactl_bin=$(command -v pactl 2>/dev/null) || return 0
  if ! "$pa" --check >/dev/null 2>&1; then
    "$pa" --start --exit-idle-time=-1 --disable-shm=yes >/dev/null 2>&1 || return 0
  fi
  if ! "$pactl_bin" list short sinks 2>/dev/null | grep -qw "$sink"; then
    "$pactl_bin" load-module module-null-sink "sink_name=$sink" >/dev/null 2>&1 || return 0
  fi
  "$pactl_bin" set-default-sink "$sink" >/dev/null 2>&1 || true
  export PULSE_SINK="$sink"
  export ATLAS_AUDIO_SINK="$sink"
}

# Atlas's Chrome: started once to check its sandbox, then restarted two seconds after it stops.
run_atlas_chrome() {
  chrome=$(command -v chromium) || chrome=""
  if [ -n "$chrome" ] && chrome_starts "$chrome"; then
    (cd "$atlas_home" && quietly "$atlas" chrome set-up --port "$CHROME_PORT") ||
      fail 1 "couldn't set up Atlas's Chrome (atlas chrome set-up failed)."
    mkdir -p "$atlas_home/atlas-chrome"
    (
      cd "$atlas_home/atlas-chrome" || exit 1
      umask 077
      while :; do
        cloud-computer serve --this-computer --data-dir "$atlas_home/atlas-chrome" \
          --key-hash-file "$atlas_home/atlas-chrome/key.sha256" --port "$CHROME_PORT" \
          --chrome "$chrome"
        sleep 2
      done
    ) </dev/null &
    say_note "Atlas's Chrome runs hidden in this container, with its own profile in $atlas_home/atlas-chrome."
    return 0
  fi
  if sandbox_stopped_it; then
    why="its container stops Chrome's sandbox"
    fix="Atlas never browses without Chrome's sandbox, and this container doesn't let it start. Start Atlas's container again with --cap-add=SYS_ADMIN: Copy command does it for a container named atlas on the volume atlas-data, and your data stays."
    command=$CONTAINER_AGAIN
    words="Atlas can't browse the web: this container stops Chrome from using its sandbox, and Atlas never browses without one. Start the container with --cap-add=SYS_ADMIN (or --security-opt seccomp=unconfined)."
  else
    why="its Chrome can't start. Chrome said: ${chrome_said:-nothing}"
    fix="Restart Atlas's container to try again."
    command="docker restart atlas"
    words="Atlas can't browse the web: Atlas's Chrome can't start in this container. Chrome said: ${chrome_said:-nothing}"
  fi
  (cd "$atlas_home" && quietly "$atlas" chrome off)
  note_chrome_cant_start "$why" "$fix" "$command"
  say_note "$words"
}

set_up_profile
# A profile holding what a Vault key sealed, with no key in keys.env, gets no new one: the engine
# then stops and says why in Docker's words (docker logs atlas), where the installer's would say to
# run it again. If ATLAS_VAULT_KEY was passed via `docker run -e`, preserve it in keys.env.
if [ -n "${ATLAS_VAULT_KEY:-}" ] && ! grep -q '^ATLAS_VAULT_KEY=.' "$atlas_home/keys.env" 2>/dev/null; then
  (umask 077 && printf 'ATLAS_VAULT_KEY=%s\n' "$ATLAS_VAULT_KEY" >>"$atlas_home/keys.env") ||
    fail 1 "couldn't write $atlas_home/keys.env."
elif grep -q '^ATLAS_VAULT_KEY=.' "$atlas_home/keys.env" 2>/dev/null || ! holds_sealed; then
  make_vault_key
else
  (umask 077 && : >>"$atlas_home/keys.env") || fail 1 "couldn't make $atlas_home/keys.env."
fi
start_virtual_audio_sink
run_atlas_chrome

cd "$atlas_home" || exit 1
umask 077
set -a
. "$atlas_home/keys.env"
set +a
rm -f "$log"
say_note "The engine listens on port $ENGINE_PORT (Web UI at /app). For the connect code the Atlas app or browser takes, run: docker exec atlas atlas connect"
exec "$atlas" serve --host 0.0.0.0 --port "$ENGINE_PORT"
