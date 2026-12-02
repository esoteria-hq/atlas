#!/usr/bin/env bash
# Time how a queue of owed cleanups drains once the machine wakes, on `up --fixture
# switched-off-computer` (features/cloud-computer.md, A queue of cleanups after a wake). From the
# repo root, on a fresh run:
#
#   infra/verify-linux/verify up --fixture switched-off-computer
#   .claude/skills/verify-atlas/switched-off-drain.sh <round> [chats] [seconds] [minutes]
#   infra/verify-linux/verify down
#
# It runs switched-off-deletes.sh with `chats` (400) and no single deletes, so Forget everything
# leaves a Stop and a cleanup owed for each, then seeds three chats more, wakes the machine
# (`fixture wake <seconds>`, 0.3: each request answered after that long), deletes the newest of
# the three from the rail at once, and reads the drain every 10 s until neither is owed or
# `minutes` (60) pass. Evidence: the run's evidence/switched-off/<round>-*.
set -euo pipefail
round=${1:?a round name, e.g. d1}
chats=${2:-400}
seconds=${3:-0.3}
minutes=${4:-60}
V=${V:-infra/verify-linux/verify}
here=$(dirname "$0")

"$here/switched-off-deletes.sh" "$round" "$chats" 0
$V exec uv run python "$here/seed-finished-chats.py" 3
$V reload
$V fixture wake "$seconds"
$V click button "Finished chat 03" --exact --in navigation:Atlas --right
$V click menuitem Delete --exact
$V click button "Delete chat" --exact
$V see "Chat deleted." --timeout 600000
$V screenshot "switched-off/$round-woken-delete" >/dev/null
for ((tick = 0; tick < minutes * 6; tick++)); do
  file=$($V fixture evidence "switched-off/$round-drain")
  if python3 "$here/switched-off-summary.py" --drain "$file" >/dev/null; then break; fi
  sleep 10
done
python3 "$here/switched-off-summary.py" --drain "$file" | sed "s/^/RESULT $round /"
