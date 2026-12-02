#!/usr/bin/env bash
# The container's first process: the virtual screen the app's window opens on, and the container's
# end once nobody uses it. `verify` touches /tmp/atlas-verify-used with each command; after
# ATLAS_VERIFY_IDLE_MINUTES (60) minutes with none, and no driver command running, this exits and
# the container stops (`verify` starts it with --rm, so it goes too, the run's profile with it).
Xvfb :99 -screen 0 1920x1200x24 -nolisten tcp &
touch /tmp/atlas-verify-used
minutes=${ATLAS_VERIFY_IDLE_MINUTES:-60}
while sleep 30; do
  # The bracket keeps pgrep from matching a shell whose command line carries the pattern.
  pgrep -f '[a]tlas-verify.mjs' >/dev/null && continue
  [ $(( $(date +%s) - $(stat -c %Y /tmp/atlas-verify-used) )) -lt $(( minutes * 60 )) ] && continue
  echo "atlas-verify: no command for $minutes minutes; stopping" >&2
  atlas-verify-hand-back
  exit 0
done
