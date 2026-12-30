#!/usr/bin/env bash
# Time the user's deletes on `up --fixture switched-off-computer` (features/cloud-computer.md,
# Deletes while it is switched off). From the repo root, on a fresh run each round:
#
#   infra/verify-linux/verify up --fixture switched-off-computer
#   .claude/skills/verify-atlas/switched-off-deletes.sh <round> [chats] [deletes]
#   infra/verify-linux/verify down
#
# It seeds `chats` (40) finished chats, deletes the newest `deletes` (2; 0 for none) from the rail
# one after the other (right-click, Delete, Delete chat), then runs Settings › Privacy and vault › Forget
# everything. For each it prints the seconds from the press to what the user sees end it (a
# chat's row gone and its `Chat deleted.` toast; Forget everything's dialog done, with the toast
# it left), and the engine's own seconds for the call with the cloud computer contacts made
# inside it.
# With IDLE_SECONDS set, it then waits that long and prints the contacts the engine made after
# Forget everything ended (its upkeep retrying the cleanups still owed).
# Evidence: the run's evidence/switched-off/<round>-*.{png,aria.txt,json}.
set -euo pipefail
round=${1:?a round name, e.g. r1}
chats=${2:-40}
deletes=${3:-2}
V=${V:-infra/verify-linux/verify}
here=$(dirname "$0")
now() { python3 -c 'import time; print(f"{time.time():.3f}")'; }
since() { python3 -c "print(f'{$2 - $1:.1f}')"; }
evidence() { $V fixture evidence "switched-off/$round-$1"; }
# Waits until the engine's latest `what` call has ended, then prints that call's line.
engine_done() {
  local file
  for _ in $(seq 1 600); do
    file=$(evidence "$1")
    if python3 "$here/switched-off-summary.py" --ended "$2" "$file"; then return; fi
    sleep 2
  done
  echo "the engine's $2 didn't end in 20 minutes" >&2
  return 1
}

$V exec uv run python "$here/seed-finished-chats.py" "$chats"
$V reload
evidence 0-seeded >/dev/null

for ((number = chats; number > chats - deletes; number--)); do
  chat=$(printf 'Finished chat %02d' "$number")
  $V click button "$chat" --exact --in navigation:Atlas --right
  $V click menuitem Delete --exact
  $V screenshot "switched-off/$round-delete-$number-asked" >/dev/null
  pressed=$(now)
  $V click button "Delete chat" --exact
  # The toast shows for about three seconds, so it is looked for first: a quick delete's would
  # be gone while the row was still being waited on.
  $V see "Chat deleted." --timeout 600000
  toast=$(now)
  $V screenshot "switched-off/$round-delete-$number-deleted" >/dev/null
  $V wait button "$chat" --exact --in navigation:Atlas --gone --timeout 600000
  echo "RESULT $round delete $chat: toast $(since "$pressed" "$toast") s, row gone"
  engine_done "delete-$number-deleted" session.delete
done

$V click button "account and settings" --in navigation:Atlas
$V click menuitem Settings --exact
$V click button "Privacy and vault" --exact --in navigation:Settings
$V click button "Forget everything" --exact
$V screenshot "switched-off/$round-forget-asked" >/dev/null
pressed=$(now)
$V click button "Forget everything" --exact --in "dialog:Forget everything?"
$V wait button Forgetting --exact --gone --timeout 900000
ended=$(now)
tree=$($V snapshot "switched-off/$round-forget-ended")
$V screenshot "switched-off/$round-forget-ended" >/dev/null
said=$(grep -E 'Forgotten:|could not forget|in time' "$tree" | tr -s ' \n' ' ' || true)
echo "RESULT $round forget everything: dialog ended $(since "$pressed" "$ended") s; toast: $said"
engine_done forget-done "forget everything"
$V screenshot "switched-off/$round-forget-done" >/dev/null
if [ "${IDLE_SECONDS:-0}" -gt 0 ]; then
  sleep "$IDLE_SECONDS"
  python3 "$here/switched-off-summary.py" --after "forget everything" "$(evidence forget-idle)"
fi
